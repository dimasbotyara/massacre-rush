"""Dead-zone timeline and escalating damage."""

from __future__ import annotations

import math

from massacre_rush.constants import (
    WORLD_H,
    WORLD_W,
    ZONE_DAMAGE_STAGES,
    ZONE_FULL_TIME,
    ZONE_START,
    ZONE_WALL_TIME,
    GameSettings,
)
from massacre_rush.deadzone import DeadZone
from massacre_rush.world import World


def make_zone(settings: GameSettings | None = None, seed: int = 77) -> DeadZone:
    settings = settings or GameSettings()
    world = World(seed=seed)
    return DeadZone.create(settings, world, seed)


def test_zone_is_dormant_until_145() -> None:
    zone = make_zone()
    for moment in (0, 30, 60, 104.9):
        zone.update(moment)
        assert zone.active is False
        assert zone.radius == 0.0
        assert zone.dps(moment) == 0.0


def test_zone_touches_walls_at_200_and_covers_arena_at_350() -> None:
    zone = make_zone()
    zone.update(ZONE_START)
    assert zone.radius == 0.0 and zone.active
    zone.update(ZONE_WALL_TIME)
    assert math.isclose(zone.radius, zone.r_wall, rel_tol=1e-6)
    zone.update(ZONE_FULL_TIME)
    assert math.isclose(zone.radius, zone.r_full, rel_tol=1e-6)
    assert zone.radius >= zone.r_full
    assert zone.coverage() >= 0.999
    # covers all four corners
    for corner in ((0, 0), (1920, 0), (0, 1280), (1920, 1280)):
        assert math.hypot(corner[0] - zone.center[0],
                          corner[1] - zone.center[1]) <= zone.r_full + 1e-6


def test_zone_center_drifts_toward_a_random_point() -> None:
    zone = make_zone()
    assert zone.start_center != zone.target_center
    assert 0 < zone.start_center[0] < WORLD_W
    assert 0 < zone.start_center[1] < WORLD_H
    zone.update(ZONE_START)
    assert zone.center == zone.start_center
    zone.update(180)
    assert zone.center != zone.start_center
    assert zone.center != zone.target_center
    assert 0 < zone.center[0] < WORLD_W
    assert 0 < zone.center[1] < WORLD_H
    zone.update(ZONE_FULL_TIME)
    assert zone.center == zone.target_center
    zone.update(299)
    assert zone.center == zone.target_center  # stays put once the map is covered


def test_radius_grows_monotonically() -> None:
    zone = make_zone()
    previous = -1.0
    for moment in [x / 2 for x in range(0, 620)]:
        zone.update(moment)
        assert zone.radius >= previous
        previous = zone.radius
    assert previous == zone.r_full


def test_damage_stages_are_2_5_10_25() -> None:
    zone = make_zone()
    expected = [damage for _, damage in ZONE_DAMAGE_STAGES]
    assert expected == [2.0, 5.0, 10.0, 25.0]
    for (moment, damage), index in zip(ZONE_DAMAGE_STAGES, range(4)):
        assert zone.dps(moment) == damage
        assert zone.dps(moment - 0.01) == (expected[index - 1] if index else 0)
        assert zone.stage_index(moment) == index
    assert zone.dps(299.9) == 25.0


def test_contains_only_inside_circle() -> None:
    zone = make_zone()
    zone.update(180)
    assert zone.contains(*zone.center)
    assert not zone.contains(zone.center[0] + zone.radius + 50, zone.center[1])


def test_disabled_zone_and_scaling() -> None:
    zone = make_zone(GameSettings(zone_enabled=False))
    zone.update(200)
    assert not zone.active and zone.radius == 0 and zone.dps(200) == 0

    fast = make_zone(GameSettings(zone_speed=2.0))
    assert fast.wall_time < ZONE_WALL_TIME
    assert fast.full_time < ZONE_FULL_TIME

    long_round = make_zone(GameSettings(round_time=600))
    assert long_round.start_time > ZONE_START
    assert long_round.stages[-1][0] > ZONE_DAMAGE_STAGES[-1][0]


def test_snapshot_is_compact_and_numeric() -> None:
    zone = make_zone()
    zone.update(200)
    snap = zone.snapshot(200)
    assert snap["a"] == 1
    assert snap["d"] == 10.0
    assert snap["s"] == 2
    assert isinstance(snap["r"], float)
    assert set(("x", "y", "r", "t0", "t1", "t2")) <= set(snap)
