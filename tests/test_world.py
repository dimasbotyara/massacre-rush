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


def _grid_world(cells: dict[tuple[int, int], tuple[str, bool, int]],
                cols: int = 6, rows: int = 6) -> World:
    """A tiny map: open tiles with a few hand-placed overlay cells."""
    size = cols * rows
    overlays = [""] * size
    solid = [False] * size
    orot = [0] * size
    for (cx, cy), (name, is_solid, rot) in cells.items():
        i = cy * cols + cx
        overlays[i] = name
        solid[i] = is_solid
        orot[i] = rot
    world = World.from_map_data({"cols": cols, "rows": rows,
                                 "floors": ["tiles"] * size,
                                 "overlays": overlays, "solid": solid,
                                 "orot": orot})
    assert world is not None
    return world


def test_wall_hitbox_follows_the_visible_band() -> None:
    """The wall sprite covers only the top third of its tile, so the
    hitbox must too — no colliding with the empty air below the drawing."""
    from massacre_rush.constants import TILE_SIZE

    world = _grid_world(cells={(2, 2): ("wall", True, 0)})
    left, top = 2 * TILE_SIZE, 2 * TILE_SIZE
    assert world.collides(left + 32, top + 8, 4), "inside the drawn band"
    assert not world.collides(left + 32, top + 50, 4), \
        "the empty part of the tile must stay open"

    # a rotated wall turns the band with it (90° counter-clockwise -> left)
    turned = _grid_world(cells={(2, 2): ("wall", True, 1)})
    assert turned.collides(left + 8, top + 32, 4)
    assert not turned.collides(left + 50, top + 32, 4)

    # solid cells without art (or unknown art) remain full blocks
    blank = _grid_world(cells={(2, 2): ("", True, 0)})
    assert blank.collides(left + 32, top + 50, 4)


def test_official_village_border_is_fully_solid() -> None:
    """Regression: three border cells of the bundled village (top row x2,
    left edge x1) were painted walls but flagged non-solid, so players
    could step into the arena frame."""
    from massacre_rush.mapstore import default_map_world

    world = default_map_world()
    assert world is not None
    for cx in range(world.cols):
        assert world.is_solid(cx, 0), f"top border hole at {cx},0"
        assert world.is_solid(cx, world.rows - 1), f"bottom border hole at {cx}"
    for cy in range(world.rows):
        assert world.is_solid(0, cy), f"left border hole at 0,{cy}"
        assert world.is_solid(world.cols - 1, cy), f"right border hole at {cy}"


def test_line_blocked_follows_pixels_not_cells() -> None:
    """A shot threads the open lower half of a wall tile; bots must know."""
    world = _grid_world({(2, 2): ("wall", True, 0)})
    top = 2 * TILE_SIZE
    assert world.is_solid(2, 2)
    assert not world.line_blocked(0, top + 50, 6 * TILE_SIZE, top + 50), \
        "the empty lower half of the tile is not a blocker"
    assert world.line_blocked(0, top + 8, 6 * TILE_SIZE, top + 8), \
        "the drawn band must block the shot"
    blocker = world.first_blocker(0, top + 8, 6 * TILE_SIZE, top + 8)
    assert blocker is not None and blocker[2:] == (2, 2)
    assert world.first_blocker(0, top + 50, 6 * TILE_SIZE, top + 50) is None
    assert world.segment_clear(0, top + 50, 6 * TILE_SIZE, top + 50, 6)


def test_find_path_detours_and_only_breaks_damaged_as_fallback() -> None:
    # a wall column with a gap at the bottom: route around it
    cells = {(3, cy): ("wall", True, 0) for cy in range(4)}
    world = _grid_world(cells, cols=8, rows=6)
    path = world.find_path((1, 1), (6, 1))
    assert path is not None and path[-1] == (6, 1)
    assert all(world.overlays[world.index(*c)] != "wall" for c in path)

    # a full-height wall of crumbleable blocks, no gap: no intact route,
    # but the damaged fallback finds the way through (at extra cost)
    cells = {(3, cy): ("wall_damaged", True, 0) for cy in range(6)}
    world = _grid_world(cells, cols=8, rows=6)
    assert world.find_path((1, 2), (6, 2)) is None
    broken = world.find_path((1, 2), (6, 2), allow_damaged=True)
    assert broken is not None and (3, 2) in broken
    assert world.find_path((1, 2), (1, 2)) == []


def test_traps_are_solid_and_touching_one_is_registered() -> None:
    from massacre_rush.constants import TILE_SIZE
    from massacre_rush.world import AUTO_SOLID, PASSABLE_ART, TRAP_ART

    assert TRAP_ART <= AUTO_SOLID, "traps must be solid by default"
    assert not (TRAP_ART & PASSABLE_ART), "no trap may stay walk-through"

    world = _grid_world(cells={(2, 2): ("trap", True, 0)})
    left, top = 2 * TILE_SIZE, 2 * TILE_SIZE
    # parked tangent to the spikes, exactly like resolve() leaves you
    touching = (left + 32, top + 53 + 19)
    assert world.touching_trap(*touching, 19)
    assert not world.touching_trap(left + 32, top + 53 + 60, 19), \
        "standing away from the trap must not register"
    # a trap the editor toggled to non-solid is harmless decoration
    loose = _grid_world(cells={(2, 2): ("trap", False, 0)})
    assert not loose.touching_trap(*touching, 19)
