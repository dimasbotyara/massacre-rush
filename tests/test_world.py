"""Arena generation: symmetry, connectivity, collision and serialisation."""

from __future__ import annotations

import random

from massacre_rush.constants import TILE_SIZE, WORLD_COLS, WORLD_ROWS, WORLD_W
from massacre_rush.world import World, _connected, generate_grid


def test_map_is_rotationally_symmetric_and_connected() -> None:
    for seed in (1, 42, 1337, 99991):
        _, _, solid, _, _ = generate_grid(seed)
        assert len(solid) == WORLD_COLS * WORLD_ROWS
        for cy in range(WORLD_ROWS):
            for cx in range(WORLD_COLS):
                mirror = (WORLD_ROWS - 1 - cy) * WORLD_COLS + (WORLD_COLS - 1 - cx)
                assert solid[cy * WORLD_COLS + cx] == solid[mirror]
        assert _connected(solid, WORLD_COLS, WORLD_ROWS,
                          (2, WORLD_ROWS // 2), (WORLD_COLS - 3, WORLD_ROWS // 2))


def test_fixed_map_uses_no_randomness_and_is_fair() -> None:
    from massacre_rush.world import generate_fixed_grid

    first = generate_fixed_grid(0)
    assert first == generate_fixed_grid(12345), \
        "the hand-built map must ignore the seed entirely"
    _, _, solid, _, _ = first
    assert len(solid) == WORLD_COLS * WORLD_ROWS
    for cy in range(WORLD_ROWS):
        for cx in range(WORLD_COLS):
            mirror = (WORLD_ROWS - 1 - cy) * WORLD_COLS + (WORLD_COLS - 1 - cx)
            assert solid[cy * WORLD_COLS + cx] == solid[mirror]
    assert _connected(solid, WORLD_COLS, WORLD_ROWS,
                      (2, WORLD_ROWS // 2), (WORLD_COLS - 3, WORLD_ROWS // 2))
    world = World(seed=0, fixed=True)
    for team in (0, 1):
        for x, y in world.spawn_points(team, 2):
            assert not world.collides(x, y, 19)


def test_border_is_solid_and_spawns_are_free() -> None:
    world = World(seed=7)
    for cx in range(WORLD_COLS):
        assert world.is_solid(cx, 0) and world.is_solid(cx, WORLD_ROWS - 1)
    assert world.is_solid(100, 100)  # out of bounds counts as solid
    for team in (0, 1):
        for x, y in world.spawn_points(team, 2):
            assert not world.collides(x, y, 19)
            assert 0 < x < WORLD_W


def test_collision_resolution_slides_and_never_escapes() -> None:
    world = World(seed=123)
    x, y = TILE_SIZE * 2.5, TILE_SIZE * 2.5
    for _ in range(200):
        x, y = world.resolve(x, y, 19, random.uniform(-20, 20),
                             random.uniform(-20, 20))
        assert 19 <= x <= WORLD_W - 19
        assert not world.collides(x, y, 18)
    # a huge move must never end inside a wall
    bx, by = world.spawn_points(0, 1)[0]
    nx, ny = world.resolve(bx, by, 19, -1000, -1000)
    assert nx >= 19 and ny >= 19
    assert not world.collides(nx, ny, 18)


def test_serialisation_roundtrip_preserves_every_cell() -> None:
    world = World(seed=2024)
    restored = World.from_dict(world.to_dict())
    assert restored.floors == world.floors
    assert restored.overlays == world.overlays
    assert restored.solid == world.solid
    assert restored.seed == world.seed
    assert restored.cache_key() == world.cache_key()


def test_serialisation_survives_bad_payload() -> None:
    fallback = World.from_dict({"f": [1, 2], "o": [], "s": [], "seed": 5})
    assert len(fallback.solid) == WORLD_COLS * WORLD_ROWS


def test_random_open_point_and_distances() -> None:
    world = World(seed=3)
    point = world.random_open_point(random.Random(1))
    assert not world.collides(point[0], point[1], 28)
    assert world.distance_to_wall(100, 100) == 100
    assert world.distance_to_farthest_corner(*point) > world.distance_to_wall(*point)


def test_damaged_walls_are_solid_until_a_shot_crumbs_them() -> None:
    from massacre_rush.world import AUTO_SOLID, PASSABLE_ART, WALL_ART

    assert "wall_damaged" in WALL_ART
    assert "wall_damaged" in AUTO_SOLID, "a damaged wall still blocks movement"
    assert "wall_damaged" not in PASSABLE_ART, "it only crumbles when shot"
    assert "wall_demolished" in PASSABLE_ART, "the hole must be walkable"
    assert "wall_demolished" not in AUTO_SOLID, "the crumbled wall stays open"
