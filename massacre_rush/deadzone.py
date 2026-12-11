"""The escalating dead zone.

A round that drags on spawns a *growing* circle of death at a random point on
the map; its centre slowly drifts toward a second random point while it grows.
Timeline (for the default 5:00 round):

==========  ===========================================================
Time        What happens
==========  ===========================================================
0:00-1:45   No zone.
1:45        Circle appears at a random point and grows slowly.
2:00        Circle first touches the arena walls.
2:30        Damage escalates 2 -> 5 HP/s.
3:15        Damage escalates 5 -> 10 HP/s.
3:50        Circle covers the entire arena; 25 HP/s from 4:00.
5:00        Round is decided by average team health.
==========  ===========================================================

For 1v2 the two players' health is added and divided by two before comparing
with the solo player (generalised here as the average health of each team).
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Any

from .constants import ZONE_DAMAGE_STAGES, GameSettings
from .world import World


def _smoothstep(p: float) -> float:
    p = max(0.0, min(1.0, p))
    return p * p * (3.0 - 2.0 * p)


@dataclass
class DeadZone:
    settings: GameSettings
    center: tuple[float, float] = (0.0, 0.0)
    start_center: tuple[float, float] = (0.0, 0.0)
    target_center: tuple[float, float] = (0.0, 0.0)
    r_wall: float = 0.0
    r_full: float = 0.0
    start_time: float = 0.0
    wall_time: float = 0.0
    full_time: float = 0.0
    stages: tuple[tuple[float, float], ...] = field(default_factory=tuple)
    radius: float = 0.0
    active: bool = False

    @classmethod
    def create(cls, settings: GameSettings, world: World, seed: int) -> "DeadZone":
        rng = random.Random(seed ^ 0x5EED)
        start_center = world.random_open_point(rng)
        target_center = world.random_open_point(rng)
        start, wall, full = settings.zone_timeline()
        # The centre moves along the segment between two random points.  The
        # nearest-wall distance of any point on that segment is at least the
        # minimum of the endpoints, and the farthest-corner distance is at
        # most the maximum of the endpoints (both are min/max of linear or
        # convex functions).  These two envelopes keep the promised timeline
        # exact while the circle drifts.
        r_wall = min(world.distance_to_wall(*start_center),
                     world.distance_to_wall(*target_center))
        r_full = max(world.distance_to_farthest_corner(*start_center),
                     world.distance_to_farthest_corner(*target_center))
        return cls(
            settings=settings,
            center=start_center,
            start_center=start_center,
            target_center=target_center,
            r_wall=r_wall,
            r_full=r_full,
            start_time=start,
            wall_time=wall,
            full_time=full,
            stages=settings.damage_stages(),
        )

    def update(self, elapsed: float) -> None:
        """Recompute the drifting circle for the current round time."""
        if not self.settings.zone_enabled or elapsed < self.start_time:
            self.active = False
            self.radius = 0.0
            self.center = self.start_center
            return
        self.active = True
        journey = _smoothstep((elapsed - self.start_time) /
                              max(0.001, self.full_time - self.start_time))
        sx, sy = self.start_center
        tx, ty = self.target_center
        self.center = (sx + (tx - sx) * journey, sy + (ty - sy) * journey)
        if elapsed <= self.wall_time:
            span = max(0.001, self.wall_time - self.start_time)
            self.radius = self.r_wall * _smoothstep((elapsed - self.start_time) / span)
        elif elapsed < self.full_time:
            span = max(0.001, self.full_time - self.wall_time)
            p = (elapsed - self.wall_time) / span
            self.radius = self.r_wall + (self.r_full - self.r_wall) * p
        else:
            self.radius = self.r_full

    # -- damage ------------------------------------------------------------
    def dps(self, elapsed: float) -> float:
        if not self.settings.zone_enabled or elapsed < self.start_time:
            return 0.0
        result = self.stages[0][1] if self.stages else ZONE_DAMAGE_STAGES[0][1]
        for time, damage in self.stages:
            if elapsed >= time:
                result = damage
            else:
                break
        return result

    def stage_index(self, elapsed: float) -> int:
        index = 0
        for i, (time, _) in enumerate(self.stages):
            if elapsed >= time:
                index = i
        return index

    def next_stage_time(self, elapsed: float) -> float | None:
        for time, _ in self.stages:
            if time > elapsed:
                return time
        return None

    def contains(self, x: float, y: float) -> bool:
        if not self.active:
            return False
        return math.hypot(x - self.center[0], y - self.center[1]) <= self.radius

    def coverage(self) -> float:
        """Approximate fraction of the arena covered (0..1)."""
        if not self.active or self.r_full <= 0:
            return 0.0
        return min(1.0, (self.radius / self.r_full) ** 2)

    def to_dict(self) -> dict[str, Any]:
        return {
            "x": round(self.center[0], 1),
            "y": round(self.center[1], 1),
            "r": round(self.radius, 1),
            "rf": round(self.r_full, 1),
            "a": 1 if self.active else 0,
            "t0": round(self.start_time, 1),
            "t1": round(self.wall_time, 1),
            "t2": round(self.full_time, 1),
        }

    def snapshot(self, elapsed: float) -> dict[str, Any]:
        data = self.to_dict()
        data["s"] = self.stage_index(elapsed)
        data["d"] = self.dps(elapsed)
        data["next"] = round(self.next_stage_time(elapsed) or 0, 1)
        return data
