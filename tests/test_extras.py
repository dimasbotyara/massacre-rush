"""Extra content: scoreboard stats, kill feed, assists, bots and arena art."""

from __future__ import annotations

import math
from pathlib import Path

from massacre_rush.constants import (
    DT,
    KILL_ICONS,
    TEAM_A,
    TEAM_B,
    GameSettings,
)
from massacre_rush.simulation import Simulation
from massacre_rush.world import (
    ARENA_ART,
    FLOOR_ART,
    OVERLAY_ART,
    WORLD_COLS,
    WORLD_ROWS,
    World,
    _connected,
    generate_grid,
)


def make_sim(members, **settings_kwargs) -> Simulation:
    return Simulation(GameSettings(**settings_kwargs), members, match_seed=4242)


def no_mitigation(player) -> None:
    player.stats.dodge = 0.0
    player.stats.armor = 0.0
    player.stats.damage_taken = 1.0
    player.stats.max_hp = 1000.0
    player.hp = 1000.0
    player.invuln = 0.0


def test_kill_feed_and_match_stats_are_in_the_snapshot() -> None:
    sim = make_sim([
        {"id": "a", "name": "Alpha", "team": TEAM_A},
        {"id": "b", "name": "Bravo", "team": TEAM_B},
    ], zone_enabled=False)
    sim.begin_fighting()
    a, b = sim.players["a"], sim.players["b"]
    no_mitigation(b)
    sim.damage(b, 10.0, a, kind="bullet")
    sim.damage(b, 2000.0, a, kind="bullet")

    assert not b.alive
    assert a.kills == 1 and b.deaths == 1
    assert a.damage_dealt > 0
    entry = sim.kill_feed[-1]
    assert entry["k"] == "Alpha"
    assert entry["v"] == "Bravo"
    assert entry["w"] == "bullet"
    assert entry["i"] == KILL_ICONS["bullet"]
    assert entry["r"] == sim.round_no

    snapshot = sim.snapshot()
    assert snapshot["kf"][-1]["id"] == entry["id"]
    player = next(p for p in snapshot["pl"] if p["i"] == "a")
    assert player["k"] == 1
    assert player["d"] == 0
    assert player["as"] == 0
    assert player["dd"] > 0
    assert player["bt"] == 0


def test_assists_go_to_recent_enemy_attackers() -> None:
    sim = make_sim([
        {"id": "a1", "name": "Assist killer", "team": TEAM_A},
        {"id": "a2", "name": "Helper", "team": TEAM_A},
        {"id": "v", "name": "Victim", "team": TEAM_B},
    ], mode="2v2", zone_enabled=False)
    sim.begin_fighting()
    a1, a2, victim = sim.players["a1"], sim.players["a2"], sim.players["v"]
    no_mitigation(victim)
    sim.damage(victim, 10.0, a2, kind="bullet")
    sim.damage(victim, 10.0, a1, kind="bullet")
    sim.damage(victim, 2000.0, a1, kind="bullet")

    assert a1.kills == 1
    assert a2.assists == 1
    assert victim.deaths == 1
    snapshot = sim.snapshot()
    helper = next(p for p in snapshot["pl"] if p["i"] == "a2")
    assert helper["as"] == 1
    assert sim.kill_feed[-1]["k"] == "Assist killer"


def test_bots_auto_pick_and_move_in_training() -> None:
    members = [
        {"id": "human", "name": "Human", "team": TEAM_A},
        {"id": "bot", "name": "BOT 1", "team": TEAM_B, "is_bot": True},
    ]
    sim = make_sim(members, training=True, bot_difficulty="hard",
                   zone_enabled=False)
    bot = sim.players["bot"]
    assert bot.is_bot
    assert bot.build, "bot did not auto-pick its upgrade"
    assert not sim.offers.get("bot")
    assert sim.phase == "draft"
    human_cards = sim.offers["human"]
    assert human_cards
    assert sim.pick("human", human_cards[0]["id"])
    assert sim.phase == "fighting"

    for player in sim.players.values():
        player.stats.max_hp = 10000.0
        player.hp = 10000.0
    start = (bot.x, bot.y)
    for _ in range(90):
        sim.step(DT)
    moved = math.hypot(bot.x - start[0], bot.y - start[1]) > 4.0
    assert moved or sim.bullets or bot.inp.shoot
    assert bot.bot_skill > 0.8


def test_maps_are_symmetric_connected_and_serialisable() -> None:
    for seed in (42, 777, 2026):
        _, _, solid, _, _ = generate_grid(seed)
        assert len(solid) == WORLD_COLS * WORLD_ROWS
        for cy in range(WORLD_ROWS):
            for cx in range(WORLD_COLS):
                mirror = (WORLD_ROWS - 1 - cy) * WORLD_COLS + (WORLD_COLS - 1 - cx)
                assert solid[cy * WORLD_COLS + cx] == solid[mirror]
        assert _connected(solid, WORLD_COLS, WORLD_ROWS,
                          (2, WORLD_ROWS // 2), (WORLD_COLS - 3, WORLD_ROWS // 2))
        world = World(seed=seed)
        payload = world.to_dict()
        assert "b" not in payload, "biomes are gone; the map payload must not carry one"
        restored = World.from_dict(payload)
        assert restored.cache_key() == world.cache_key()
        assert restored.floors == world.floors


def test_arena_art_and_kill_icons_exist() -> None:
    root = Path(__file__).resolve().parents[1] / "assets"
    pack = root / "kenney_scribble-dungeons" / "PNG" / "Default (64px)"
    floor_names = tuple(ARENA_ART["floors"]) + tuple(ARENA_ART["accents"])
    overlay_names = (tuple(ARENA_ART["walls"]) + tuple(ARENA_ART["props"])
                     + tuple(ARENA_ART["decor"]))
    assert all(name in FLOOR_ART for name in floor_names)
    assert all(name in OVERLAY_ART for name in overlay_names)
    for name in floor_names + overlay_names:
        assert (pack / f"{name}.png").is_file(), \
            f"missing individual pack art: {name}"
    for color in ("green", "yellow", "red", "purple"):
        assert (pack / "Characters" / f"{color}_character.png").is_file()
        assert (pack / "Characters" / f"{color}_hand.png").is_file()
    icon_root = root / "ui" / "icons"
    for icon in set(KILL_ICONS.values()):
        assert (icon_root / f"{icon}.png").is_file(), f"missing kill icon {icon}"


def test_audio_assets_and_mixer_are_still_deferred() -> None:
    """The user will supply sound assets later; keep the tree silent."""
    root = Path(__file__).resolve().parents[1]
    sound_files = [
        path for extension in ("*.wav", "*.ogg", "*.mp3", "*.flac")
        for path in (root / "assets").rglob(extension)
    ]
    assert not sound_files, f"unexpected audio assets: {sound_files}"
    for path in (root / "massacre_rush").rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        assert "pygame.mixer" not in source
        assert "Sound(" not in source
        assert "play_music" not in source


def test_static_layer_rebakes_per_map(headless_display) -> None:
    from massacre_rush.render import AssetStore, Renderer

    assets = AssetStore()
    renderer = Renderer(assets)
    renderer.set_map(World(seed=777).to_dict())
    first = renderer.static
    assert first is not None
    renderer.set_map(World(seed=778).to_dict())
    assert renderer.static is not first
