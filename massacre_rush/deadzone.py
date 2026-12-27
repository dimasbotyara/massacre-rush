"""The safe zone (battle-royale style).

A round that drags on is ended by a shrinking *safe* circle: inside it you
are fine, outside it you take escalating damage.  Timeline for the default
5:00 round (all scaled by round length and ``zone_speed``):

==========  ===========================================================
Time        What happens
==========  ===========================================================
0:00-1:45   No zone yet (the first circle is previewed on the map).
1:45        The first big circle appears; outside now hurts (2 HP/s).
then        Repeated stages: a calm *wait* (the next, smaller circle is
            shown as the white target), then a *shrink* toward it while
            the damage tier rises 5 -> 10 -> 16 -> 25 -> 40 HP/s.
~3:50       The final circle (``ZONE_MIN_RADIUS``) is reached and stays.
5:00        Round is decided by average team health.
==========  ===========================================================

Each stage's target centre is sampled inside the current circle, offset by
at most ~75% of the radius drop, so circles overlap generously and a player
guarding the current edge is never teleported into instant death — they
just have to rotate a little.  Smart bots pre-rotate during the wait.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Any

from .constants import (
    ZONE_DPS,
    ZONE_MIN_RADIUS,
    ZONE_SHRINK_FACTOR,
    GameSettings,
)
from .world import World

# Snapshot phase codes (``ph`` on the wire).
PH_IDLE, PH_WAIT, PH_SHRINK, PH_DONE = 0, 1, 2, 3

# Raw stage pacing at the default 5:00 round (scaled afterwards).
_WAITS = (42.0, 34.0, 27.0, 21.0, 16.0, 12.0)
_SHRINK_PX_PER_SEC = 30.0         # how fast the ring itself contracts
_SHRINK_MIN, _SHRINK_MAX = 9.0, 26.0


def _smoothstep(p: float) -> float:
    p = max(0.0, min(1.0, p))
    return p * p * (3.0 - 2.0 * p)


@dataclass
class _Segment:
    """One wait or shrink leg between two circles."""
    t_begin: float
    t_end: float
    shrinking: bool
    stage: int                    # damage tier (shrinks started so far)
    from_circle: tuple[float, float, float]
    to_circle: tuple[float, float, float]


@dataclass
class DeadZone:
    settings: GameSettings
    circles: tuple[tuple[float, float, float], ...] = ()
    segments: tuple[_Segment, ...] = field(default_factory=tuple)
    start_time: float = 0.0
    end_time: float = 0.0
    center: tuple[float, float] = (0.0, 0.0)
    radius: float = 0.0
    target_center: tuple[float, float] = (0.0, 0.0)
    target_radius: float = 0.0
    phase: int = PH_IDLE
    stage: int = 0
    active: bool = False

    @classmethod
    def create(cls, settings: GameSettings, world: World, seed: int) -> "DeadZone":
        rng = random.Random(seed ^ 0x5EED)
        start, final = settings.zone_window()
        scale = final - start  # seconds budgeted for all waits + shrinks

        half_diag = 0.5 * math.hypot(world.width_px, world.height_px)
        min_radius = max(90.0, min(ZONE_MIN_RADIUS, half_diag * 0.16))
        map_cx, map_cy = world.width_px / 2, world.height_px / 2
        # First circle: huge, roughly central (blending a random open point
        # toward the middle keeps spawns mostly inside while still varying
        # from round to round).
        rx, ry = world.random_open_point(rng)
        c0 = (rx + (map_cx - rx) * 0.45, ry + (map_cy - ry) * 0.45)
        circles: list[tuple[float, float, float]] = [(c0[0], c0[1], half_diag * 0.9)]
        while circles[-1][2] > min_radius and len(circles) <= len(ZONE_DPS):
            cx, cy, r = circles[-1]
            next_r = max(min_radius, r * ZONE_SHRINK_FACTOR)
            reach = max(0.0, (r - next_r) * 0.75)
            angle = rng.uniform(0.0, math.tau)
            dist = reach * math.sqrt(rng.random())
            nx = min(max(cx + math.cos(angle) * dist, 40.0), world.width_px - 40.0)
            ny = min(max(cy + math.sin(angle) * dist, 40.0), world.height_px - 40.0)
            circles.append((nx, ny, next_r))
            if next_r <= min_radius:
                break

        # Stage pacing: wait, then shrink, ... Fit the raw pacing into the
        # budgeted window by scaling every leg by the same factor.
        legs: list[tuple[bool, float]] = []  # (shrinking, raw seconds)
        for i in range(len(circles) - 1):
            legs.append((False, _WAITS[min(i, len(_WAITS) - 1)]))
            delta = circles[i][2] - circles[i + 1][2]
            legs.append((True, min(_SHRINK_MAX,
                                   max(_SHRINK_MIN, delta / _SHRINK_PX_PER_SEC))))
        raw_total = sum(d for _, d in legs) or 1.0
        factor = scale / raw_total if scale > 0 else 1.0

        segments: list[_Segment] = []
        t = start
        stage = 0
        for i, (shrinking, raw) in enumerate(legs):
            duration = max(3.0, raw * factor)
            if shrinking:
                stage += 1
                segments.append(_Segment(t, t + duration, True, stage,
                                         circles[i // 2], circles[i // 2 + 1]))
            else:
                segments.append(_Segment(t, t + duration, False, stage,
                                         circles[i // 2], circles[i // 2 + 1]))
            t += duration
        zone = cls(settings=settings, circles=tuple(circles),
                   segments=tuple(segments), start_time=start, end_time=t)
        zone.update(0.0)
        return zone

    # -- state -------------------------------------------------------------
    def _state_at(self, elapsed: float) -> tuple[int, tuple[float, float, float],
                                                 tuple[float, float, float], int]:
        """Pure (phase, current circle, target circle, stage) at a time."""
        if not self.circles:
            return PH_IDLE, (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), 0
        first, last = self.circles[0], self.circles[-1]
        if not self.settings.zone_enabled or elapsed < self.start_time:
            nxt = self.circles[1] if len(self.circles) > 1 else first
            return PH_IDLE, first, nxt, 0
        if elapsed >= self.end_time:
            return PH_DONE, last, last, self._final_stage()
        for seg in self.segments:
            if seg.t_begin <= elapsed < seg.t_end:
                if not seg.shrinking:
                    return PH_WAIT, seg.from_circle, seg.to_circle, seg.stage
                p = _smoothstep((elapsed - seg.t_begin)
                                / max(0.001, seg.t_end - seg.t_begin))
                cx = seg.from_circle[0] + (seg.to_circle[0] - seg.from_circle[0]) * p
                cy = seg.from_circle[1] + (seg.to_circle[1] - seg.from_circle[1]) * p
                r = seg.from_circle[2] + (seg.to_circle[2] - seg.from_circle[2]) * p
                return PH_SHRINK, (cx, cy, r), seg.to_circle, seg.stage
        return PH_DONE, last, last, self._final_stage()

    def _final_stage(self) -> int:
        return len(self.circles) - 1 if self.circles else 0

    def update(self, elapsed: float) -> None:
        """Apply the circle/phase for the current round time."""
        phase, (cx, cy, r), (tx, ty, tr), stage = self._state_at(elapsed)
        self.phase = phase
        self.stage = stage
        self.center = (cx, cy)
        self.radius = r
        self.target_center = (tx, ty)
        self.target_radius = tr
        self.active = bool(self.settings.zone_enabled and phase != PH_IDLE)

    # -- damage ------------------------------------------------------------
    def dps(self, elapsed: float) -> float:
        """Damage per second taken *outside* the circle at this time."""
        if not self.settings.zone_enabled or elapsed < self.start_time:
            return 0.0
        _, _, _, stage = self._state_at(elapsed)
        return ZONE_DPS[min(stage, len(ZONE_DPS) - 1)]

    def stage_index(self, elapsed: float) -> int:
        if not self.settings.zone_enabled or elapsed < self.start_time:
            return 0
        return self._state_at(elapsed)[3]

    def next_stage_time(self, elapsed: float) -> float | None:
        """Absolute round time of the next phase boundary (or start)."""
        if not self.settings.zone_enabled:
            return None
        if elapsed < self.start_time:
            return self.start_time
        for seg in self.segments:
            if seg.t_end > elapsed:
                return seg.t_end
        return None

    def contains(self, x: float, y: float) -> bool:
        """True when the point is inside the *current* circle."""
        if not self.active:
            return False
        return math.hypot(x - self.center[0], y - self.center[1]) <= self.radius

    def contains_circle(self, x: float, y: float,
                        cx: float, cy: float, r: float) -> bool:
        return math.hypot(x - cx, y - cy) <= r

    def bot_anchor(self) -> tuple[tuple[float, float], float]:
        """The circle bots should rotate into: the target while waiting or
        shrinking (so they pre-position), the current one when idle/final."""
        if self.phase in (PH_WAIT, PH_SHRINK):
            return self.target_center, self.target_radius
        return self.center, self.radius

    def coverage(self) -> float:
        """Current circle area as a fraction of the first circle's (0..1)."""
        if not self.circles or self.circles[0][2] <= 0:
            return 0.0
        return min(1.0, (self.radius / self.circles[0][2]) ** 2)

    # -- wire --------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {
            "x": round(self.center[0], 1),
            "y": round(self.center[1], 1),
            "r": round(self.radius, 1),
            "tx": round(self.target_center[0], 1),
            "ty": round(self.target_center[1], 1),
            "tr": round(self.target_radius, 1),
            "a": 1 if self.active else 0,
            "ph": self.phase,
            "t0": round(self.start_time, 1),
        }

    def snapshot(self, elapsed: float) -> dict[str, Any]:
        data = self.to_dict()
        data["s"] = self.stage_index(elapsed)
        data["d"] = self.dps(elapsed)
        nxt = self.next_stage_time(elapsed)
        data["next"] = round(nxt, 1) if nxt else 0.0
        return data
