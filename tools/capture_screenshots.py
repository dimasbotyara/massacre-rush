"""Regenerate the deterministic README screenshots with a headless pygame app.

Run from the repository root::

    python tools/capture_screenshots.py

The script uses real menus, HUD and baked map surfaces — no mockups.  All
captures are 1280×720 PNGs in ``docs/screenshots/``.
"""

from __future__ import annotations

import math
import os
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"
os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"

import pygame  # noqa: E402

from massacre_rush.app import App  # noqa: E402
from massacre_rush.constants import (  # noqa: E402
    BIOME_ORDER,
    GameSettings,
)
from massacre_rush.i18n import BIOME_LABELS, localised, set_language  # noqa: E402
from massacre_rush.render import Renderer, theme  # noqa: E402
from massacre_rush.simulation import Simulation  # noqa: E402
from massacre_rush.ui import screens  # noqa: E402
from massacre_rush.upgrades import BY_ID  # noqa: E402
from massacre_rush.world import World  # noqa: E402

OUT = ROOT / "docs" / "screenshots"
SIZE = (1280, 720)


def player_entry(pid: str, name: str, team: int, slot: int,
                 *, bot: bool = False, ready: bool = True) -> dict[str, Any]:
    return {
        "id": pid, "name": name, "team": team, "slot": slot,
        "ready": ready, "connected": True, "host": pid == "p0",
        "bot": bot, "spectator": False,
    }


def lobby_room(biome: str = "frost", training: bool = False) -> dict[str, Any]:
    return {
        "code": "FROST",
        "name": "Frostbite 2v2",
        "settings": GameSettings(mode="2v2", rounds=5, biome=biome,
                                 training=training).to_dict(),
        "phase": "lobby",
        "host": "p0",
        "round": 1,
        "scores": [0, 0],
        "you": "p0",
        "token": "screenshot-token",
        "port": 8765,
        "players": [
            player_entry("p0", "Nova", 0, 0),
            player_entry("p1", "Rook", 0, 1),
            player_entry("p2", "BOT Vex", 1, 0, bot=True),
            player_entry("p3", "BOT Ash", 1, 1, bot=True),
        ],
        "spectators": [
            {"id": "s1", "name": "PixelFan", "spectator": True},
            {"id": "s2", "name": "Coach", "spectator": True},
        ],
    }


def make_game_state(biome: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """A lively 2v2 snapshot with kills, assists, bullets and an active zone."""
    settings = GameSettings(mode="2v2", rounds=5, biome=biome,
                            training=False, zone_enabled=False)
    members = [
        {"id": "p0", "name": "Nova", "team": 0, "slot": 0},
        {"id": "p1", "name": "Rook", "team": 0, "slot": 1},
        {"id": "p2", "name": "BOT Vex", "team": 1, "slot": 0, "is_bot": True},
        {"id": "p3", "name": "BOT Ash", "team": 1, "slot": 1, "is_bot": True},
    ]
    sim = Simulation(settings, members, match_seed=31415)
    sim.begin_fighting()
    sim.round_no = 3
    sim.round_time = 112.0
    sim.phase_time = 112.0
    sim.scores = [2, 1]

    positions = [(960, 640), (875, 585), (1050, 690), (1025, 555)]
    hp = [78.0, 46.0, 92.0, 0.0]
    stats = [
        (4, 1, 2, 1840.0), (2, 2, 3, 1320.0),
        (3, 2, 1, 1580.0), (1, 3, 0, 910.0),
    ]
    for index, player in enumerate(sim.players.values()):
        player.x, player.y = positions[index]
        player.angle = [0.15, -0.4, 2.8, 3.4][index]
        player.stats.max_hp = 120.0
        player.hp = hp[index]
        player.shield = [18.0, 0.0, 12.0, 0.0][index]
        player.alive = hp[index] > 0
        player.kills, player.deaths, player.assists, player.damage_dealt = stats[index]
        player.dash_cd = [0.0, 2.4, 1.1, 0.0][index]
        player.flags = {"aura"} if index == 0 else set()
        player.connected = True

    snapshot = sim.snapshot()
    snapshot.update({
        "p": "fighting", "r": 3, "t": 112.0, "rt": 300.0,
        "sc": [2, 1], "pt": 112.0,
        "z": {"x": 960, "y": 640, "r": 520, "rf": 1100,
              "a": 1, "s": 1, "d": 5, "next": 150,
              "t0": 105, "t1": 120, "t2": 230},
        "kf": [
            {"id": 1, "k": "Nova", "v": "BOT Ash", "i": "crosshair",
             "w": "bullet", "kt": 0, "vt": 1, "t": 109.4, "r": 3},
            {"id": 2, "k": "BOT Vex", "v": "Rook", "i": "bomb",
             "w": "explosion", "kt": 1, "vt": 0, "t": 110.3, "r": 3},
            {"id": 3, "k": "", "v": "BOT Ash", "i": "skull",
             "w": "zone", "kt": -1, "vt": 1, "t": 111.2, "r": 3},
        ],
        "b": [
            [i + 1, 960 + math.cos(i * 0.7) * (90 + i * 14),
             640 + math.sin(i * 0.7) * (70 + i * 10),
             260 * math.cos(i * 0.7), 260 * math.sin(i * 0.7),
             i % 2, 6, "normal", i % 4 == 0]
            for i in range(16)
        ],
        "m": [[1, 890, 720, 8.0], [2, 1080, 580, 6.0]],
        "o": [[1, 1010, 740, 12.0], [2, 820, 610, 9.0]],
        "res": None, "mw": None,
    })
    world = sim.world or World(seed=31415, biome=biome)
    return snapshot, world.to_dict()


def capture_biome_gallery(assets: Any) -> None:
    """Four baked map surfaces, tiled into one content screenshot."""
    set_language("en")
    canvas = pygame.Surface(SIZE)
    canvas.fill(theme.BG)
    title = assets.text("FOUR BIOMES  •  ONE CACHED STATIC LAYER EACH",
                        "title", 26, theme.ACCENT, shadow=True)
    canvas.blit(title, (SIZE[0] // 2 - title.get_width() // 2, 20))
    for index, biome in enumerate(BIOME_ORDER):
        renderer = Renderer(assets)
        renderer.set_map(World(seed=777, biome=biome).to_dict())
        assert renderer.static is not None
        thumb = pygame.transform.smoothscale(renderer.static, (610, 300))
        x = 20 + (index % 2) * 630
        y = 70 + (index // 2) * 320
        rect = pygame.Rect(x - 5, y - 5, 620, 310)
        theme.panel(canvas, rect, theme.PANEL, theme.BORDER, radius=10)
        canvas.blit(thumb, (x, y))
        label = assets.text(localised(BIOME_LABELS[biome]).upper(),
                            "ui", 20, theme.GOLD, shadow=True)
        canvas.blit(label, (x + 12, y + 12))
    pygame.image.save(canvas, str(OUT / "10-biomes.png"))


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["MASSACRE_RUSH_CONFIG_DIR"] = tmp
        app = App()
        try:
            app.lan.stop()
            app.lan_active = False
            app.net.disconnect()
            set_language("en")
            app.config.language = "en"
            app.config.ui_scale = 1.0
            app.config.resolution = list(SIZE)
            app.config.show_fps = True
            app.config.show_damage_numbers = True
            app.screen = pygame.display.set_mode(SIZE)
            app.ui.scale = 1.0
            app.ui.config = app.config
            app.net.url = "http://192.168.1.42:8765"
            app.net.ping_ms = 23
            app.fps = 60
            app.assets.clear_caches()

            def capture(name: str, draw: Callable[[], None],
                        mouse: tuple[int, int] = (640, 360)) -> None:
                app.message = ""
                app.notifications = []
                app.paused = False
                app.ui.focus = None
                app.ui.values = {}
                pygame.mouse.set_pos(mouse)
                app.ui.begin([], 1 / 60)
                draw()
                pygame.display.flip()
                pygame.image.save(app.screen, str(OUT / name))

            # 1. Menu — hover the primary host button.
            app.screen_name = "menu"
            app.room = None
            capture("01-menu.png", lambda: screens.draw_menu(app.ui, app),
                    mouse=(640, 250))

            # 2. Training setup — bots, difficulty, biome, zone.
            app.training_settings = {
                "mode": "1v2", "rounds": 5, "biome": "frost",
                "bot_difficulty": "hard", "zone_enabled": True,
                "training": True,
            }
            app.screen_name = "training"
            capture("02-training.png",
                    lambda: screens.draw_training(app.ui, app),
                    mouse=(640, 555))

            # 3. Lobby — 2v2, bots, spectators, biome badge.
            app.room = lobby_room()
            app.local_id = "p0"
            app.pending_settings = None
            app.screen_name = "lobby"
            capture("03-lobby.png", lambda: screens.draw_lobby(app.ui, app),
                    mouse=(1100, 660))

            # 4. LAN room browser — spectate buttons and biome labels.
            app.room_list = [
                {"code": "FROST", "name": "Frostbite 2v2", "mode": "2v2",
                 "players": 3, "max": 4, "phase": "fighting",
                 "biome": "frost", "training": False, "spectators": 2},
                {"code": "MEADOW", "name": "Bots & Rounds", "mode": "1v2",
                 "players": 1, "max": 3, "phase": "lobby",
                 "biome": "meadow", "training": True, "spectators": 0},
                {"code": "EMBER", "name": "Ember Run", "mode": "2v2",
                 "players": 4, "max": 4, "phase": "draft",
                 "biome": "ember", "training": False, "spectators": 1},
            ]
            app.screen_name = "lan"
            capture("04-room-browser.png",
                    lambda: screens.draw_room_browser(app.ui, app),
                    mouse=(1040, 210))

            # 5. Draft — three distinct upgrade cards, solo bonus.
            card_ids = ("chain_lightning", "orbital_drone", "second_wind")
            app.draft = {
                "round": 2, "total": 2, "done": 1, "remaining": 18.7,
                "cards": [BY_ID[card_id].card() for card_id in card_ids],
                "build": {"sharp_rounds": 1},
                "flags": [], "solo": True,
            }
            app.draft_time = 30.0
            app.snapshot = {"r": 2}
            app.build = {"sharp_rounds": 1}
            app.screen_name = "draft"
            capture("05-draft.png", lambda: screens.draw_draft(app.ui, app),
                    mouse=(640, 380))

            # 6–9. Real baked map + HUD states.
            snapshot, world_data = make_game_state("ember")
            app.world_data = world_data
            app.renderer.set_map(world_data)
            app.room = lobby_room(biome="ember")
            app.room["phase"] = "fighting"
            app.room["round"] = 3
            app.room["scores"] = [2, 1]
            app.room["spectators"] = [
                {"id": "s1", "name": "PixelFan"},
                {"id": "s2", "name": "Coach"},
            ]
            app.build = {
                "sharp_rounds": 2, "chain_lightning": 1,
                "overheal": 1, "blink_step": 1,
                "orbital_drone": 1,
            }
            effects = [
                {"t": "hit", "x": 1000, "y": 620, "d": 34, "crit": 1},
                {"t": "hit", "x": 900, "y": 670, "d": 18},
                {"t": "explosion", "x": 1030, "y": 580, "r": 90},
                {"t": "kill", "x": 1025, "y": 555},
                {"t": "dash", "x": 950, "y": 650},
            ]

            def fresh_game_state() -> None:
                app.snapshot = dict(snapshot)
                app.render_snapshot = app.snapshot
                app.renderer.particles = []
                app.renderer.texts = []
                app.renderer.rings = []
                app.renderer.shake = 0.0
                app.renderer.spawn_events(effects)
                app.hud.pulse = 0.0

            fresh_game_state()
            app.local_id = "p0"
            app.scoreboard_open = False
            app.spectating = False
            app.renderer.follow_id = None
            app.screen_name = "game"
            capture("06-combat-killfeed.png",
                    lambda: screens.draw_game(app.ui, app, 1 / 60),
                    mouse=(820, 390))

            fresh_game_state()
            app.scoreboard_open = True
            capture("07-tab-scoreboard.png",
                    lambda: screens.draw_game(app.ui, app, 1 / 60),
                    mouse=(640, 360))

            fresh_game_state()
            app.scoreboard_open = False
            app.spectating = True
            app.local_id = "spectator"
            app.renderer.follow_id = "p2"
            app.build = {}
            app.net.ping_ms = 18
            capture("08-spectator.png",
                    lambda: screens.draw_game(app.ui, app, 1 / 60),
                    mouse=(640, 360))

            result_snapshot = dict(snapshot)
            result_snapshot.update({
                "p": "game_over", "pt": 5.0, "mw": 0, "sc": [3, 1],
                "res": {"winner": 0, "reason": "elimination",
                        "round": 5, "health": [84.0, 61.5], "over": True},
            })
            app.snapshot = result_snapshot
            app.render_snapshot = result_snapshot
            app.local_id = "p0"
            app.spectating = False
            app.scoreboard_open = False
            app.renderer.follow_id = None
            app.screen_name = "results"
            capture("09-results.png",
                    lambda: screens.draw_results(app.ui, app, 1 / 60),
                    mouse=(640, 500))

            # Russian training screen demonstrates the Cyrillic pixel fonts.
            set_language("ru")
            app.config.language = "ru"
            app.training_settings = {
                "mode": "1v1", "rounds": 3, "biome": "meadow",
                "bot_difficulty": "easy", "zone_enabled": True,
                "training": True,
            }
            app.screen_name = "training"
            capture("11-russian-training.png",
                    lambda: screens.draw_training(app.ui, app),
                    mouse=(640, 555))
            set_language("en")
            app.config.language = "en"

            capture_biome_gallery(app.assets)
            print(f"Wrote {len(list(OUT.glob('*.png')))} screenshots to {OUT}")
        finally:
            app.shutdown()


if __name__ == "__main__":
    main()
