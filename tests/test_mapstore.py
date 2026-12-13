"""Map files: editor saves, world roundtrips and the bundled official maps."""

from __future__ import annotations

from massacre_rush import mapstore
from massacre_rush.world import World


def test_map_data_roundtrip() -> None:
    world = World(seed=0, fixed=True)
    data = world.to_map_data("моя карта")
    restored = World.from_map_data(data)
    assert restored is not None
    assert restored.floors == world.floors
    assert restored.overlays == world.overlays
    assert restored.solid == world.solid
    assert restored.frot == world.frot
    assert restored.orot == world.orot


def test_from_map_data_rejects_garbage_and_sanitises_art() -> None:
    assert World.from_map_data({}) is None
    assert World.from_map_data({"cols": 30, "rows": 20}) is None
    bad = World(seed=0, fixed=True).to_map_data()
    bad["floors"] = bad["floors"][:-1]
    assert World.from_map_data(bad) is None
    weird = World(seed=0, fixed=True).to_map_data()
    weird["floors"][0] = "no_such_tile"
    weird["overlays"][0] = "no_such_prop"
    fixed = World.from_map_data(weird)
    assert fixed is not None
    assert fixed.floors[0] == "tiles"
    assert fixed.overlays[0] == ""


def test_legacy_object_art_on_the_floor_layer_moves_to_objects() -> None:
    """Saves made before the reclassification kept carpet/planks as floors."""
    world = World(seed=0, fixed=True)
    data = world.to_map_data("old")
    free = [i for i, name in enumerate(data["overlays"]) if not name]
    taken = next(i for i, name in enumerate(data["overlays"]) if name)
    data["floors"][free[0]] = "carpet"
    data["floors"][free[1]] = "planks"
    data["frot"][free[1]] = 2          # the quarter-turn travels with the art
    data["floors"][taken] = "carpet"   # an object owns this cell already
    data["floors"][free[2]] = "wall"   # hand-edited: walls belong on top
    fixed = World.from_map_data(data)
    assert fixed is not None
    assert fixed.overlays[free[0]] == "carpet"
    assert fixed.floors[free[0]] == "tiles"
    assert fixed.overlays[free[1]] == "planks" and fixed.orot[free[1]] == 2
    assert fixed.overlays[taken] == data["overlays"][taken], "keep the object"
    assert fixed.floors[taken] == "tiles", "the buried rug is dropped"
    assert fixed.overlays[free[2]] == "wall" and fixed.solid[free[2]] is True


def test_save_load_and_official_village(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("MASSACRE_RUSH_CONFIG_DIR", str(tmp_path))
    world = World(seed=0, fixed=True)
    mapstore.save_map("Тестовая!", world.to_map_data("Тестовая!"))
    official, mine = mapstore.list_maps()
    assert "village" in official, "the official village ships with the game"
    assert "Тестовая!" in mine
    loaded = mapstore.load_map_world("Тестовая!")
    assert loaded is not None
    assert loaded.floors == world.floors
    assert loaded.overlays == world.overlays
    assert mapstore.load_map_world("village") is not None
    assert mapstore.load_map_world("no-such-map") is None


def test_map_slug_strips_path_characters() -> None:
    assert mapstore.map_slug("a/b\\c:d") == "abcd"
    assert mapstore.map_slug("...") == ""


def test_default_map_is_the_bundled_official_one(tmp_path, monkeypatch) -> None:
    """map_mode="fixed" plays whatever official map ships in assets/maps."""
    from massacre_rush import mapstore

    official, _ = mapstore.list_maps()
    assert official, "the game ships an official map"
    assert mapstore.default_map_name() == official[0]
    world = mapstore.default_map_world()
    assert world is not None and world.cols > 0

    # an empty bundle has no default — the caller falls back to the generator
    monkeypatch.setattr(mapstore, "official_maps_dir", lambda: tmp_path)
    assert mapstore.default_map_name() is None
    assert mapstore.default_map_world() is None


def test_build_bundles_the_official_maps() -> None:
    """A packaged build must ship assets/maps or the default map vanishes."""
    import ast
    from pathlib import Path

    source = Path(__file__).resolve().parents[1] / "tools" / "build.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                getattr(target, "id", "") == "BUNDLED"
                for target in node.targets):
            assert "maps" in ast.literal_eval(node.value), \
                "tools/build.py must bundle assets/maps"
            return
    raise AssertionError("BUNDLED not found in tools/build.py")
