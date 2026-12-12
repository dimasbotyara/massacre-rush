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


def test_eraser_scopes_erase_exactly_the_chosen_layers() -> None:
    state = _blank_grid(10, 8)
    state.layer, state.brush = "floor", "grass"
    state.paint(2, 2)
    state.layer, state.brush = "object", "chair"
    state.paint(2, 2)
    state.layer, state.brush = "spawn", "spawn_a"
    state.paint(2, 2)
    i = state.index(2, 2)

    state.erase(2, 2, "object")
    assert state.overlays[i] == "" and state.floors[i] == "grass"
    assert state.spawns[i] == 1
    state.erase(2, 2, "spawn")
    assert state.spawns[i] == 0 and state.floors[i] == "grass"
    state.erase(2, 2, "floor")
    assert state.floors[i] == BLANK_FLOOR

    state.paint(2, 2)  # grass again
    state.layer, state.brush = "object", "chair"
    state.paint(2, 2)
    state.erase(2, 2, "all")   # one click clears the whole cell
    assert (state.floors[i], state.overlays[i], state.spawns[i]) \
        == (BLANK_FLOOR, "", 0)


def test_fill_floods_the_active_layer() -> None:
    state = _blank_grid(12, 8)
    state.layer, state.brush, state.rotation = "floor", "water", 1
    state.fill(4, 4)            # blank paper everywhere -> fill the map
    assert all(name == "water" for name in state.floors)
    assert all(rot == 1 for rot in state.frot)

    state.layer, state.brush = "object", "chair"
    state.solid_brush = True
    state.fill(0, 0)            # fills only the empty-overlay region
    assert state.overlays[state.index(0, 0)] == "chair"
    assert state.overlays[state.index(1, 0)] == "wall"  # frame untouched

    state.layer, state.brush = "spawn", "spawn_b"
    state.fill(6, 3)            # blank marks everywhere -> whole map is B
    assert all(mark == 2 for mark in state.spawns)


def test_fill_respects_existing_boundaries() -> None:
    state = _blank_grid(12, 8)
    state.layer, state.brush = "floor", "wood"
    for cy in range(8):
        state.paint(6, cy)      # a full vertical barrier of wood floors
    state.brush = "carpet"
    state.fill(3, 3)
    assert state.floors[state.index(3, 3)] == "carpet"
    assert state.floors[state.index(5, 3)] == "carpet"
    assert state.floors[state.index(6, 3)] == "wood"
    assert state.floors[state.index(8, 3)] != "carpet"


def test_rect_outline_and_filled() -> None:
    state = _blank_grid(12, 8)
    state.layer, state.brush = "floor", "wood"
    state.rect_filled = False
    state.drag_start, state.drag_end = (2, 2), (5, 4)
    state.apply_rect()
    assert state.floors[state.index(2, 2)] == "wood"
    assert state.floors[state.index(5, 4)] == "wood"
    assert state.floors[state.index(3, 3)] == BLANK_FLOOR, "inside stays blank"

    state.rect_filled = True
    state.brush = "carpet"
    state.drag_start, state.drag_end = (2, 2), (5, 4)
    state.apply_rect()
    assert state.floors[state.index(3, 3)] == "carpet"
    assert state.floors[state.index(6, 4)] == BLANK_FLOOR


def test_picker_takes_art_rotation_and_solid() -> None:
    state = _blank_grid(12, 8)
    state.layer, state.brush, state.rotation = "floor", "wood", 2
    state.paint(3, 3)
    state.layer, state.brush = "object", "chair"
    state.solid_brush = False
    state.rotation = 1
    state.paint(4, 4)
    state.solid[4 * 12 + 4] = True

    state.layer = "floor"
    state.pick(3, 3)
    assert state.brush == "wood" and state.rotation == 2
    state.layer = "object"
    state.pick(4, 4)
    assert state.brush == "chair" and state.rotation == 1
    assert state.solid_brush is True
    state.layer = "spawn"
    state.spawns[state.index(5, 5)] = 1
    state.pick(5, 5)
    assert state.brush == "spawn_a"


def test_resize_keeps_content_and_frames_new_edges() -> None:
    state = _blank_grid(20, 12)
    state.layer, state.brush = "floor", "grass"
    state.paint(1, 1)
    state.resize(30, 20)
    assert (state.cols, state.rows) == (30, 20)
    assert state.floors[state.index(1, 1)] == "grass"
    assert state.overlays[state.index(0, 0)] == "wall_corner"
    assert state.overlays[state.index(29, 0)] == "wall_corner"
    assert state.overlays[state.index(15, 10)] == "", "new area is blank"
    assert state.overlays[state.index(19, 5)] == "", "old frame is cleaned up"
    assert state.overlays[state.index(29, 19)] == "wall_corner"

    state.resize(20, 12)        # crop back
    assert (state.cols, state.rows) == (20, 12)
    assert state.floors[state.index(1, 1)] == "grass"


def test_new_palette_art_names_exist_as_files() -> None:
    """Every palette entry must resolve to a real scribble-pack PNG."""
    from pathlib import Path

    from massacre_rush.world import FLOOR_ART, OVERLAY_ART

    pack = Path("assets/kenney_scribble-dungeons/PNG/Default (64px)")
    missing = [name for name in (*FLOOR_ART, *OVERLAY_ART[1:])
               if not (pack / f"{name}.png").is_file()]
    assert not missing, f"missing art: {missing}"
