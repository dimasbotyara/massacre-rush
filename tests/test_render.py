"""Assets, font/Cyrillic rendering, static-layer caching and the world renderer."""

from __future__ import annotations

from pathlib import Path

import pygame

from massacre_rush.constants import WORLD_H, WORLD_W
from massacre_rush.network.protocol import decode_snapshot
from massacre_rush.render import HUD, AssetStore, Renderer
from massacre_rush.render.assets import FONTS
from massacre_rush.world import World


def test_all_fonts_render_cyrillic(headless_display) -> None:
    assets = AssetStore()
    for key in FONTS:
        font = assets.font(key, 20)
        assert font is not None
        surface = assets.text("Привет, мир! 123", key, 20)
        assert surface.get_width() > 40, f"{key} did not render Cyrillic"
    assert assets.text("cached", "ui", 18) is assets.text("cached", "ui", 18)


def test_pixel_fonts_have_cyrillic_glyphs() -> None:
    try:
        from fontTools.ttLib import TTFont
    except ImportError:
        return  # fontTools is a dev-only convenience
    assets = AssetStore()
    for key in ("title", "ui", "wide"):
        font = TTFont(str(assets.root / "fonts" / FONTS[key]))
        cmap = font.getBestCmap()
        cyrillic = [ord(c) for c in "ПриветМир"]
        assert all(code in cmap for code in cyrillic), f"{key} lacks Cyrillic"


UI_ICONS = (
    "activity arrow-left arrow-right bolt bomb bug check chevron-left chevron-right "
    "circle-alert circle-help circle-play clock copy crosshair crown dices door-open "
    "eye flame footprints gamepad-2 gauge ghost globe hammer heart-pulse heart info "
    "keyboard languages link log-in medal minus monitor mouse network orbit package "
    "palette play plus radio refresh-cw rotate-ccw server settings shield shield-plus "
    "skull sliders-horizontal snowflake sparkle sparkles star swords target timer "
    "trophy unplug users volume-2 volume-x wifi wind wrench x zap"
).split()


def test_every_lucide_svg_has_a_cached_png() -> None:
    root = Path(__file__).resolve().parents[1] / "assets" / "ui"
    svgs = {path.stem for path in (root / "lucide").glob("*.svg")}
    pngs = {path.stem for path in (root / "icons").glob("*.png")}
    assert len(svgs) >= 60
    assert svgs == pngs, f"SVG/PNG cache mismatch: {sorted(svgs ^ pngs)}"
    assert set(UI_ICONS) <= pngs, "a UI icon is missing from the PNG cache"


def test_icons_and_sprites_load(headless_display) -> None:
    assets = AssetStore()
    icon = assets.icon("swords", 28, (255, 0, 0))
    assert icon.get_size() == (28, 28)
    assert assets.icon("swords", 28, (255, 0, 0)) is icon
    assert assets.character(0, 48).get_size() == (48, 48)
    assert assets.tile("tile", 64).get_size() == (64, 64)
    assert assets.crosshair(0, 32).get_size() == (32, 32)
    assert assets.available_crosshairs() >= 4
    for name in UI_ICONS:
        assert assets.icon(name, 20).get_size() == (20, 20)
    # missing icons fall back to a placeholder instead of crashing
    assert assets.icon("definitely-not-an-icon", 24).get_size() == (24, 24)


def test_static_layer_is_baked_once_per_map(headless_display) -> None:
    assets = AssetStore()
    renderer = Renderer(assets)
    world = World(seed=9182)
    renderer.set_map(world.to_dict())
    assert renderer.static is not None
    assert renderer.static.get_size() == (WORLD_W, WORLD_H)
    first = renderer.static
    renderer.set_map(world.to_dict())
    assert renderer.static is first, "identical maps must reuse the baked surface"
    renderer.set_map(World(seed=111).to_dict())
    assert renderer.static is not first


def test_dynamic_layer_and_hud_render(headless_display) -> None:
    assets = AssetStore()
    renderer = Renderer(assets)
    renderer.set_map(World(seed=17).to_dict())
    snapshot = decode_snapshot({
        "p": "fighting", "r": 2, "t": 120.0, "rt": 300.0, "sc": [1, 1],
        "pl": [
            {"i": "me", "n": "Игрок", "tm": 0, "x": 500, "y": 500, "a": 0.5,
             "h": 60, "mh": 100, "s": 10, "al": 1, "k": 1, "dc": 0,
             "dm": 0, "f": ["aura"], "cn": 1},
            {"i": "foe", "n": "Foe", "tm": 1, "x": 700, "y": 520, "a": 3.0,
             "h": 0, "mh": 100, "s": 0, "al": 0, "k": 0, "dc": 1,
             "dm": 0.3, "f": [], "cn": 1},
        ],
        "b": [[1, 560, 500, 300, 0, 0, 6, "normal", 1]],
        "m": [[1, 600, 500, 10]], "o": [[1, 520, 540, 8]],
        "z": {"x": 960, "y": 640, "r": 250, "a": 1, "s": 1, "d": 5,
              "t0": 105, "next": 195},
    })
    renderer.spawn_events([
        {"t": "hit", "x": 560, "y": 500, "d": 14, "crit": 1},
        {"t": "explosion", "x": 600, "y": 500, "r": 90},
        {"t": "kill", "x": 700, "y": 520},
    ])
    assert renderer.particles
    renderer.update(0.016)
    renderer.draw(headless_display, snapshot, "me", (640, 360))
    assert abs(renderer.camera[0]) < 20  # screen shake may nudge the camera
    hud = HUD(assets)
    hud.draw(headless_display, snapshot, "me",
             {"ping": 24, "fps": 60, "show_fps": True, "rounds": 5,
              "build": {"sharp_rounds": 2}}, 0.016)
    pygame.display.flip()


def test_hud_killfeed_scoreboard_and_spectator(headless_display) -> None:
    assets = AssetStore()
    hud = HUD(assets)
    snapshot = decode_snapshot({
        "p": "fighting", "r": 2, "t": 109.0, "rt": 300.0, "sc": [1, 1],
        "pl": [
            {"i": "me", "n": "Nova", "tm": 0, "x": 500, "y": 500,
             "h": 80, "mh": 100, "al": 1, "k": 3, "d": 1, "as": 2,
             "dd": 940.5, "bt": 0, "dm": 0},
            {"i": "bot", "n": "BOT Vex", "tm": 1, "x": 700, "y": 520,
             "h": 0, "mh": 100, "al": 0, "k": 1, "d": 3, "as": 0,
             "dd": 610.0, "bt": 1, "dm": 0},
        ],
        "kf": [
            {"id": 1, "k": "Nova", "v": "BOT Vex", "i": "crosshair",
             "w": "bullet", "kt": 0, "vt": 1, "t": 108.2, "r": 2},
            {"id": 2, "k": "", "v": "BOT Vex", "i": "skull",
             "w": "zone", "kt": -1, "vt": 1, "t": 108.8, "r": 2},
        ],
        "z": {"x": 960, "y": 640, "r": 300, "a": 1, "s": 1,
              "d": 5, "t0": 105, "next": 150},
    })
    assert len(snapshot["kf"]) == 2
    info = {
        "ping": 31, "fps": 60, "show_fps": True, "rounds": 5,
        "build": {"sharp_rounds": 2}, "scoreboard": True,
        "spectating": True, "spectate_target": "Nova",
        "spectators": 2, "training": True,
    }
    hud.draw(headless_display, snapshot, "me", info, 0.016)
    assert hud.pulse > 0
    width, height = headless_display.get_size()
    hud.draw_scoreboard(headless_display, snapshot, "me", info,
                        width, height, 1.0)
    hud.draw_spectator(headless_display, info, width, height, 1.0)
    pygame.display.flip()


def test_wall_break_repaints_the_cell_and_a_fresh_map_restores_it(
        headless_display) -> None:
    """A crumbled wall is repainted in place; the next round's map payload
    (pristine from disk) must rebake and bring the wall back."""
    from massacre_rush.constants import TILE_SIZE
    from massacre_rush.mapstore import default_map_world

    assets = AssetStore()
    renderer = Renderer(assets)
    world = default_map_world()
    assert world is not None, "the bundled official map must load"
    payload = world.to_dict()
    renderer.set_map(payload)
    baked = renderer.static
    assert baked is not None
    hit = next((i for i, name in enumerate(world.overlays)
                if name == "wall_damaged"), None)
    assert hit is not None, "the official map ships damaged walls"
    cx, cy = hit % world.cols, hit // world.cols
    rect = pygame.Rect(cx * TILE_SIZE, cy * TILE_SIZE, TILE_SIZE, TILE_SIZE)
    before = pygame.image.tobytes(baked.subsurface(rect), "RGB")

    renderer.spawn_events([{"t": "wall_break", "cx": cx, "cy": cy}], "p0")
    assert renderer.world is not None
    i = renderer.world.index(cx, cy)
    assert renderer.world.overlays[i] == "wall_demolished"
    assert not renderer.world.solid[i]
    after = pygame.image.tobytes(baked.subsurface(rect), "RGB")
    assert before != after, "the cell must be repainted"
    assert renderer.static_key is None, "the bake cache must be invalidated"

    # the next round sends the pristine map again: the wall comes back
    renderer.set_map(payload)
    assert renderer.world is not None
    assert renderer.world.overlays[i] == "wall_damaged"
    assert renderer.world.solid[i]
    assert renderer.static_key is not None, "the fresh map must be rebaked"


def test_drawn_ui_keeps_alpha(headless_display) -> None:
    """Regression guard for the "black box" report: nothing may bake an
    opaque background into the crosshair, character sprites or icons —
    they must stay cut-outs over the game world."""
    assets = AssetStore()

    def assert_cut_out(surface: pygame.Surface, label: str) -> None:
        width, height = surface.get_size()
        corners = [surface.get_at(point) for point in
                   ((0, 0), (width - 1, 0), (0, height - 1),
                    (width - 1, height - 1))]
        opaque_corners = sum(1 for color in corners if color.a > 0)
        assert opaque_corners <= 2, f"{label} baked an opaque corner"
        visible = pygame.mask.from_surface(surface).count()
        assert visible < width * height * 0.75, \
            f"{label} looks like a solid rectangle, not a drawing"

    assert_cut_out(assets.crosshair(0, 34), "crosshair")
    assert_cut_out(assets.character(0, 46), "character")
    assert_cut_out(assets.icon("swords"), "icon")
