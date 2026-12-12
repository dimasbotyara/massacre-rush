"""Map editor semantics: painting, the universal eraser and spawn triggers."""

from __future__ import annotations

from massacre_rush.ui.editor import _blank_grid

# the blank canvas is white paper ("tile"), never the stone texture
BLANK_FLOOR = "tile"


def test_blank_grid_is_paper_with_a_wall_frame() -> None:
    state = _blank_grid(30, 20)
    assert all(name == BLANK_FLOOR for name in state.floors)
    assert state.overlays[state.index(0, 0)] == "wall_corner"
    assert state.overlays[state.index(5, 0)] == "wall"
    assert state.solid[state.index(0, 0)] is True


def test_eraser_removes_topmost_layer_first() -> None:
    state = _blank_grid(30, 20)
    state.layer, state.brush = "floor", "grass"
    state.paint(3, 3)
    state.layer, state.brush = "object", "doorway"
    state.paint(3, 3)
    state.layer, state.brush = "spawn", "spawn_b"
    state.paint(3, 3)
    i = state.index(3, 3)
    assert (state.floors[i], state.overlays[i], state.spawns[i]) \
        == ("grass", "doorway", 2)

    state.layer = "floor"          # erasing ignores the active layer
    state.erase(3, 3)              # 1st click: the object goes away
    assert state.overlays[i] == "" and not state.solid[i]
    assert state.spawns[i] == 2 and state.floors[i] == "grass"
    state.erase(3, 3)              # 2nd click: the spawn trigger
    assert state.spawns[i] == 0 and state.floors[i] == "grass"
    state.erase(3, 3)              # 3rd click: the floor returns to paper
    assert state.floors[i] == BLANK_FLOOR
    state.erase(3, 3)              # blank cells stay blank
    assert state.floors[i] == BLANK_FLOOR


def test_floor_painting_rotates_and_solid_brush_stays() -> None:
    state = _blank_grid(30, 20)
    state.layer, state.brush, state.rotation = "floor", "wood", 2
    state.paint(5, 5)
    i = state.index(5, 5)
    assert state.floors[i] == "wood" and state.frot[i] == 2
    state.layer, state.brush, state.rotation = "object", "chair", 1
    state.solid_brush = True
    state.paint(5, 5)
    assert state.overlays[i] == "chair" and state.orot[i] == 1
    assert state.solid[i] is True


def test_spawns_survive_map_data_roundtrip() -> None:
    state = _blank_grid(12, 8)
    state.layer, state.brush = "spawn", "spawn_a"
    state.paint(2, 2)
    state.brush = "spawn_b"
    state.paint(9, 5)
    world = state.to_world()
    data = world.to_map_data("spawns")
    restored = type(world).from_map_data(data)
    assert restored is not None
    assert restored.spawns == world.spawns
    assert restored.spawns[restored.index(2, 2)] == 1
    assert restored.spawns[restored.index(9, 5)] == 2
    # maps without the field fall back to no explicit spawns
    data.pop("spawn")
    plain = type(world).from_map_data(data)
    assert plain is not None and not any(plain.spawns)


def test_explicit_spawns_drive_spawn_points() -> None:
    state = _blank_grid(30, 20)
    world = state.to_world()
    for cx in range(2, 5):
        world.spawns[world.index(cx, 10)] = 1
        world.spawns[world.index(cx, 12)] = 2
    team_a = world.spawn_points(0, 3)
    team_b = world.spawn_points(1, 3)
    assert all(abs(y - 10.5 * 64) < 1 for _, y in team_a)
    assert all(abs(y - 12.5 * 64) < 1 for _, y in team_b)
    # without painted spawns the fair symmetric fallback is used
    fallback = state.to_world().spawn_points(0, 2)
    assert len(fallback) == 2 and fallback[0][0] < 15 * 64
