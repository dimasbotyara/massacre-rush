"""Safe-zone (battle-royale) phases: wait -> shrink -> ... -> final."""

from __future__ import annotations

import math

from massacre_rush.constants import (
    ZONE_DPS,
    ZONE_MIN_RADIUS,
    GameSettings,
)
from massacre_rush.deadzone import PH_DONE, PH_IDLE, PH_SHRINK, PH_WAIT, DeadZone
from massacre_rush.world import World


def make_zone(settings: GameSettings | None = None, seed: int = 77) -> DeadZone:
    settings = settings or GameSettings()
    world = World(seed=seed)
    return DeadZone.create(settings, world, seed)


def test_zone_is_dormant_until_start_with_preview() -> None:
    zone = make_zone()
    for moment in (0, 30, 60, zone.start_time - 0.1):
        zone.update(moment)
        assert zone.active is False
        assert zone.phase == PH_IDLE
        assert zone.dps(moment) == 0.0
        # the upcoming circles are already known (preview/rotation target)
        assert zone.target_radius > 0
        assert zone.radius == zone.circles[0][2]


def test_first_circle_appears_at_zone_start() -> None:
    zone = make_zone()
    zone.update(zone.start_time)
    assert zone.active and zone.phase == PH_WAIT
    assert zone.radius == zone.circles[0][2]
    assert zone.center == zone.circles[0][:2]
    assert zone.target_radius == zone.circles[1][2]
    assert zone.dps(zone.start_time) == ZONE_DPS[0]


def test_wait_then_shrink_with_monotonic_radius() -> None:
    zone = make_zone()
    first_shrink = next(s for s in zone.segments if s.shrinking)
    # during the wait the circle is frozen
    zone.update(first_shrink.t_begin - 1)
    frozen = (zone.center, zone.radius, zone.phase)
    zone.update(first_shrink.t_begin - 0.01)
    assert (zone.center, zone.radius, zone.phase) == frozen
    assert frozen[2] == PH_WAIT

    previous = zone.radius
    moment = first_shrink.t_begin
    while moment < first_shrink.t_end:
        zone.update(moment)
        assert zone.phase == PH_SHRINK
        assert zone.radius <= previous
        previous = zone.radius
        moment += 0.5
    zone.update(first_shrink.t_end)
    assert math.isclose(zone.radius, zone.circles[1][2], rel_tol=1e-6)
    assert math.isclose(zone.center[0], zone.circles[1][0], rel_tol=1e-6)


def test_stages_escalate_damage_and_end_at_final_circle() -> None:
    zone = make_zone()
    assert zone.dps(zone.start_time) == ZONE_DPS[0]
    seen = []
    for seg in zone.segments:
        seen.append(zone.dps(seg.t_begin + 0.01))
    assert seen == sorted(seen), "damage must only escalate"
    assert seen[-1] == ZONE_DPS[min(len(zone.circles) - 1, len(ZONE_DPS) - 1)]

    zone.update(zone.end_time + 100)
    assert zone.phase == PH_DONE
    assert math.isclose(zone.radius, ZONE_MIN_RADIUS
                        if zone.circles[-1][2] == ZONE_MIN_RADIUS
                        else zone.circles[-1][2], rel_tol=1e-6)
    assert zone.radius <= ZONE_MIN_RADIUS * 1.05
    assert zone.dps(zone.end_time + 100) == seen[-1]
    assert zone.next_stage_time(zone.end_time + 100) is None


def test_circles_shrink_and_stay_inside_the_arena() -> None:
    zone = make_zone()
    radii = [c[2] for c in zone.circles]
    assert radii == sorted(radii, reverse=True)
    assert len(radii) >= 4, "multi-stage: several circles before the final"
    for x, y, r in zone.circles:
        assert 0 <= x <= zone.circles[0][2] * 3  # sanity, centers in-arena
        assert r >= ZONE_MIN_RADIUS * 0.99
    world = World(seed=77)
    half_diag = 0.5 * math.hypot(world.width_px, world.height_px)
    assert radii[0] > half_diag * 0.7, "first circle covers most of the arena"
    # successive centers stay close: rotation is a walk, not a teleport
    for a, b in zip(zone.circles, zone.circles[1:]):
        assert math.hypot(b[0] - a[0], b[1] - a[1]) <= (a[2] - b[2]) * 0.8 + 1


def test_contains_current_circle_only() -> None:
    zone = make_zone()
    zone.update(zone.start_time + 1)
    assert zone.contains(*zone.center)
    assert not zone.contains(zone.center[0] + zone.radius + 100,
                             zone.center[1])
    zone.update(0)  # dormant: contains nothing
    assert not zone.contains(*zone.center)


def test_disabled_zone_and_scaling() -> None:
    zone = make_zone(GameSettings(zone_enabled=False))
    zone.update(200)
    assert not zone.active and zone.dps(200) == 0

    default = make_zone()
    fast = make_zone(GameSettings(zone_speed=2.0))
    assert fast.start_time < default.start_time
    assert fast.end_time < default.end_time

    long_round = make_zone(GameSettings(round_time=600))
    assert long_round.start_time > default.start_time
    assert long_round.end_time > default.end_time


def test_snapshot_is_compact_and_numeric() -> None:
    zone = make_zone()
    zone.update(zone.start_time + 1)
    snap = zone.snapshot(zone.start_time + 1)
    assert snap["a"] == 1
    assert snap["d"] == ZONE_DPS[0]
    assert snap["s"] == 0
    assert snap["ph"] == PH_WAIT
    assert isinstance(snap["r"], float) and isinstance(snap["tr"], float)
    assert set(("x", "y", "r", "tx", "ty", "tr", "ph", "t0", "next")) <= set(snap)
    # preview snapshot before activation still carries the target circle
    zone.update(0)
    early = zone.snapshot(0)
    assert early["a"] == 0 and early["tr"] > 0
