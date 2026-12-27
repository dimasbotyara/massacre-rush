"""Authoritative simulation: drafts, combat, zone damage, scoring, match flow."""

from __future__ import annotations

import math

from test_world import _grid_world

from massacre_rush.constants import DT, PLAYER_RADIUS, TEAM_A, TEAM_B, GameSettings, InputState
from massacre_rush.simulation import BOT_STYLES, Simulation
from massacre_rush.upgrades import BY_ID, apply_upgrade

MEMBERS_1V1 = [
    {"id": "a", "name": "Alpha", "team": TEAM_A},
    {"id": "b", "name": "Bravo", "team": TEAM_B},
]
MEMBERS_1V2 = [
    {"id": "solo", "name": "Solo", "team": TEAM_A},
    {"id": "d1", "name": "Duo1", "team": TEAM_B},
    {"id": "d2", "name": "Duo2", "team": TEAM_B},
]


def make_sim(members=None, **settings_kwargs) -> Simulation:
    return Simulation(GameSettings(**settings_kwargs), members or MEMBERS_1V1,
                      match_seed=4242)


def finish_draft(sim: Simulation) -> None:
    for pid in list(sim.players):
        while sim.phase == "draft" and sim.offers.get(pid):
            card = sim.offers[pid][0]["id"]
            assert sim.pick(pid, card)
    assert sim.phase == "fighting"


def test_draft_offers_are_unique_for_every_player() -> None:
    sim = make_sim(MEMBERS_1V2)
    seen: set[str] = set()
    for pid, cards in sim.offers.items():
        ids = {card["id"] for card in cards}
        assert len(ids) == 3
        assert not (ids & seen)
        seen |= ids
    assert sim.phase == "draft"
    assert set(sim.picks_total) == {"solo", "d1", "d2"}


def test_solo_player_gets_extra_pick_every_second_round() -> None:
    sim = make_sim(MEMBERS_1V2, rounds=5)
    assert sim.picks_total == {"solo": 1, "d1": 1, "d2": 1}
    finish_draft(sim)
    sim.finish_round(TEAM_B, "elimination")
    sim.advance()
    assert sim.round_no == 2
    assert sim.phase == "draft"
    assert sim.picks_total == {"solo": 2, "d1": 1, "d2": 1}
    assert sim.draft_state("solo")["solo"] is True
    finish_draft(sim)
    sim.finish_round(TEAM_A, "elimination")
    sim.advance()
    assert sim.round_no == 3
    assert sim.picks_total["solo"] == 1


def test_upgrade_build_persists_between_rounds() -> None:
    sim = make_sim(rounds=3)
    player = sim.players["a"]
    assert apply_upgrade(player.build, player.stats, player.flags, "sharp_rounds")
    boosted = player.stats.damage
    finish_draft(sim)
    assert player.stats.damage >= boosted
    sim.finish_round(TEAM_A, "elimination")
    sim.advance()
    assert "sharp_rounds" in player.build
    assert player.stats.damage >= boosted


def test_invalid_pick_is_rejected() -> None:
    sim = make_sim()
    assert not sim.pick("a", "does-not-exist")
    assert not sim.pick("ghost", "sharp_rounds")
    offered = sim.offers["a"][0]["id"]
    assert sim.pick("a", offered)


def test_auto_pick_finishes_draft_for_absent_players() -> None:
    sim = make_sim(MEMBERS_1V2, draft_time=5.0)
    sim.disconnect("solo")
    sim.disconnect("d1")
    sim.step(6.0)  # clamped internally, so step repeatedly instead
    for _ in range(200):
        if sim.phase != "draft":
            break
        sim.step(DT)
    assert sim.phase == "fighting"
    assert all(build for build in (p.build for p in sim.players.values()))


def test_elimination_ends_round_and_scores() -> None:
    sim = make_sim(rounds=3)
    finish_draft(sim)
    sim.players["b"].alive = False
    sim.players["b"].hp = 0
    sim.step(DT)
    assert sim.phase == "round_end"
    assert sim.scores == [1, 0]
    assert sim.round_result["winner"] == TEAM_A
    assert sim.round_result["reason"] == "elimination"


def _zero_regen(sim: Simulation) -> None:
    """Draft picks are random; remove passive healing for exact HP assertions."""
    for player in sim.players.values():
        player.stats.regen = 0.0
        player.stats.shield_regen = 0.0


def test_five_minute_health_comparison_uses_team_average() -> None:
    sim = make_sim(MEMBERS_1V2, rounds=3, zone_enabled=False)
    finish_draft(sim)
    _zero_regen(sim)
    sim.players["solo"].hp = 45.0
    sim.players["d1"].hp = 60.0
    sim.players["d2"].hp = 40.0
    assert sim.team_average_health() == (45.0, 50.0)
    sim.round_time = sim.settings.round_time - DT / 2
    sim.step(DT)
    assert sim.phase == "round_end"
    assert sim.round_result["winner"] == TEAM_B
    assert sim.round_result["reason"] == "timeout"
    assert sim.round_result["health"] == [45.0, 50.0]


def test_equal_average_health_is_a_draw() -> None:
    sim = make_sim(MEMBERS_1V2, zone_enabled=False)
    finish_draft(sim)
    _zero_regen(sim)
    sim.players["solo"].hp = 50.0
    sim.players["d1"].hp = 60.0
    sim.players["d2"].hp = 40.0
    sim.round_time = sim.settings.round_time - DT / 2
    sim.step(DT)
    assert sim.round_result["winner"] is None
    assert sim.scores == [0, 0]


def test_match_ends_after_configured_rounds() -> None:
    sim = make_sim(rounds=1)
    finish_draft(sim)
    sim.finish_round(TEAM_A, "elimination")
    assert sim.round_result["over"] is True
    sim.advance()
    assert sim.phase == "game_over"
    assert sim.match_winner == TEAM_A
    sim.rematch()
    assert sim.phase == "draft"
    assert sim.round_no == 1
    assert sim.scores == [0, 0]
    assert all(not p.build for p in sim.players.values())


def test_match_plays_every_round_even_after_early_losses() -> None:
    # a shooter like CS: losing 0:2 never forfeits the third round
    sim = make_sim(rounds=3)
    finish_draft(sim)
    sim.finish_round(TEAM_B, "elimination")
    sim.advance()
    finish_draft(sim)
    sim.finish_round(TEAM_B, "elimination")
    assert sim.scores == [0, 2]
    assert sim.round_result["over"] is False, "the third round must still play"
    assert sim.match_winner is None
    sim.advance()
    assert sim.phase == "draft" and sim.round_no == 3
    finish_draft(sim)
    sim.finish_round(TEAM_A, "elimination")
    assert sim.round_result["over"] is True
    sim.advance()
    assert sim.phase == "game_over"
    assert sim.match_winner == TEAM_B
    assert sim.scores == [1, 2]


def test_bullets_damage_the_enemy() -> None:
    sim = make_sim(rounds=3, zone_enabled=False)
    finish_draft(sim)
    a, b = sim.players["a"], sim.players["b"]
    a.x, a.y = 900, 640
    b.x, b.y = 1040, 640
    for tick in range(90):
        sim.set_input("a", InputState(ax=1, ay=0, shoot=True, seq=tick))
        sim.step(DT)
    assert b.hp < b.max_hp or not b.alive
    assert a.damage_dealt > 0


def test_dead_zone_damages_players_outside() -> None:
    sim = make_sim(rounds=3, zone_start=15.0, draft_time=10.0)
    finish_draft(sim)
    player = sim.players["a"]
    _zero_regen(sim)
    sim.round_time = sim.zone.start_time + 0.2
    sim.zone.update(sim.round_time)
    assert sim.zone.active
    # park the player far outside the safe circle, then tick the sim
    cx, cy = sim.zone.center
    player.x, player.y = (30.0, 30.0) if cx > 100 else (sim.world.width_px - 30.0, 30.0)
    assert not sim.zone.contains(player.x, player.y)
    before = player.hp
    sim.step(DT)
    assert player.hp < before


def test_disconnect_and_reconnect_keep_the_slot() -> None:
    sim = make_sim()
    finish_draft(sim)
    sim.disconnect("b")
    assert any(p["i"] == "b" and p["cn"] == 0 for p in sim.snapshot()["pl"])
    assert "b" in sim.players
    sim.reconnect("b")
    assert sim.players["b"].connected
    assert all(p["cn"] == 1 for p in sim.snapshot()["pl"])


def test_snapshot_is_compact_and_complete() -> None:
    sim = make_sim()
    finish_draft(sim)
    snapshot = sim.snapshot()
    assert set(("p", "pt", "r", "t", "sc", "pl", "b", "m", "o", "z")) <= set(snapshot)
    assert snapshot["p"] == "fighting"
    assert len(snapshot["pl"]) == 2
    assert snapshot["pl"][0]["mh"] > 0
    state = sim.full_state("a")
    assert state["map"] is not None
    assert state["settings"]["mode"] == "1v1"


def test_catalog_cards_can_all_be_applied() -> None:
    """No upgrade may crash the simulation when applied."""
    sim = make_sim()
    player = sim.players["a"]
    for upgrade in BY_ID.values():
        for _ in range(upgrade.max_stack):
            apply_upgrade(player.build, player.stats, player.flags, upgrade.id)
    player.stats.clamp()
    assert player.max_hp > 0
    assert player.stats.fire_rate > 0


def test_draft_and_result_snapshots_never_leak_round_state() -> None:
    """Regression: before a round starts nobody may see the previous round's
    timer, dead zone or 0 HP team (the "lost by health while drafting" bug)."""
    sim = make_sim(MEMBERS_1V2)
    finish_draft(sim)
    for player in sim.players.values():
        player.hp = 0.0
        player.alive = False
    sim.step(DT)                                    # elimination -> round_end
    assert sim.phase == "round_end"
    snap = sim.snapshot()
    assert snap["t"] == 0.0
    assert snap["z"] == {}
    for entry in snap["pl"]:
        assert entry["al"] == 1 and entry["h"] == entry["mh"]
    sim.phase_time = 10.0
    sim.step(DT)                                    # round break -> draft
    assert sim.phase == "draft"
    assert sim.round_time == 0.0 and sim.zone is None
    snap = sim.snapshot()
    assert snap["t"] == 0.0 and snap["z"] == {}
    for entry in snap["pl"]:
        assert entry["al"] == 1 and entry["h"] == entry["mh"]


def test_health_decider_awards_only_the_round_not_the_match() -> None:
    sim = make_sim(MEMBERS_1V2, rounds=5, zone_enabled=False)
    finish_draft(sim)
    _zero_regen(sim)
    sim.players["solo"].hp = 10.0
    sim.players["d1"].hp = 90.0
    sim.players["d2"].hp = 90.0
    sim.round_time = sim.settings.round_time - DT / 2
    sim.step(DT)
    assert sim.phase == "round_end"
    assert sim.scores == [0, 1], "health may only score the round"
    assert sim.round_result["reason"] == "timeout"
    assert sim.round_result["over"] is False
    assert sim.match_winner is None


def test_match_never_ends_while_players_are_drafting() -> None:
    sim = make_sim(MEMBERS_1V2, rounds=3, draft_time=30.0)
    for _ in range(500):
        sim.step(0.1)
    # the draft timer auto-picked and started the round; the match is intact
    assert sim.phase == "fighting"
    assert sim.match_winner is None
    assert sim.scores == [0, 0]


def test_village_is_the_default_fixed_map() -> None:
    sim = make_sim(rounds=1)
    finish_draft(sim)
    floors = sim.world.floors
    assert any(name == "grass" for name in floors), "grass field must exist"
    assert any(name == "floor_path" for name in floors), "streets must exist"
    assert any(name == "wood" for name in floors), "house floors must exist"
    assert any(name == "carpet" for name in sim.world.overlays), \
        "house rugs must exist as objects"
    assert any(name == "bridge" for name in sim.world.overlays), "the bridge"
    assert any(name == "" for name in sim.world.overlays), "walls missing"
    assert sum(1 for s in sim.world.solid if s) > 100, "solid props missing"
    assert len(sim.world.spawn_points(TEAM_A, 4)) == 4
    assert len(sim.world.spawn_points(TEAM_B, 4)) == 4
    # the official map ships the destructible-wall feature: every damaged
    # wall is a solid half-block waiting for a shot
    damaged = [i for i, name in enumerate(sim.world.overlays)
               if name == "wall_damaged"]
    assert damaged, "the official map must have damaged walls"
    assert all(sim.world.solid[i] for i in damaged), \
        "damaged walls must be solid until shot"
    # beds and traps are drawn objects too: they must block movement the
    # same way (the old map listed plain beds as walk-through decor)
    from massacre_rush.world import TRAP_ART
    furniture = [i for i, name in enumerate(sim.world.overlays)
                 if name in TRAP_ART | {"bed", "bed_luxurious"}]
    assert furniture, "the village must keep its beds and traps"
    assert all(sim.world.solid[i] for i in furniture), \
        "every piece of furniture must be solid"


def test_shot_crumbles_a_damaged_wall_and_the_next_round_restores_it() -> None:
    import math

    from massacre_rush.constants import TILE_SIZE

    sim = make_sim(rounds=1)
    finish_draft(sim)
    world = sim.world
    # a real damaged wall of the official map with an open approach lane,
    # so the shot flies in from a free neighbour cell
    dirs = (((1, 0), 0.0), ((-1, 0), math.pi),
            ((0, 1), math.pi / 2), ((0, -1), -math.pi / 2))
    enemies = [p for p in sim.players.values() if p.team != TEAM_A]
    shot: tuple[int, int, int, int, float] | None = None
    aim = (0.0, 0.0)
    for i, name in enumerate(world.overlays):
        if name != "wall_damaged":
            continue
        cx, cy = i % world.cols, i // world.cols
        # keep the lane away from the enemies, who never move in this test
        if any(math.hypot((cx + 0.5) * TILE_SIZE - e.x,
                          (cy + 0.5) * TILE_SIZE - e.y) < 4 * TILE_SIZE
               for e in enemies):
            continue
        for (dx, dy), angle in dirs:
            nx, ny = cx + dx, cy + dy
            rx, ry = cx - dx, cy - dy     # where the shot spawns
            if not (0 <= nx < world.cols and 0 <= ny < world.rows
                    and 0 <= rx < world.cols and 0 <= ry < world.rows):
                continue
            if world.solid[world.index(nx, ny)] or world.solid[world.index(rx, ry)]:
                continue
            # aim at the first opaque pixel along the flight line, so the
            # shot really crosses the drawing instead of a texture hole
            from massacre_rush.hitbox import overlay_mask
            mask = overlay_mask(name, world.orot[i])
            assert mask is not None
            if dx == 1:
                col = next(c for c in range(64)
                           if any(mask[r * 64 + c] for r in range(64)))
                row = next(r for r in range(64) if mask[r * 64 + col])
            elif dx == -1:
                col = next(c for c in range(63, -1, -1)
                           if any(mask[r * 64 + c] for r in range(64)))
                row = next(r for r in range(64) if mask[r * 64 + col])
            elif dy == 1:
                row = next(r for r in range(64)
                           if any(mask[r * 64 + c] for c in range(64)))
                col = next(c for c in range(64) if mask[row * 64 + c])
            else:
                row = next(r for r in range(63, -1, -1)
                           if any(mask[r * 64 + c] for c in range(64)))
                col = next(c for c in range(64) if mask[row * 64 + c])
            shot = (cx, cy, i, dx or dy, angle)
            # spawn behind the wall (opposite the free neighbour) on the
            # flight line that crosses that first opaque pixel
            aim = (cx * TILE_SIZE + col + 0.5 - dx * (TILE_SIZE / 2 + 8),
                   cy * TILE_SIZE + row + 0.5 - dy * (TILE_SIZE / 2 + 8))
            break
        if shot:
            break
    assert shot is not None, "the official map needs an approachable wall"
    cx, cy, i, _, angle = shot
    assert world.solid[i], "a damaged wall must be solid before the shot"

    shooter = next(p for p in sim.players.values() if p.team == TEAM_A)
    bullet = sim._spawn_bullet(shooter, angle, x=aim[0], y=aim[1], ttl=2.0)
    assert bullet is not None
    spawn_x, spawn_y = aim
    for _ in range(60):
        sim.step()
        if world.overlays[i] == "wall_demolished":
            break
    assert world.overlays[i] == "wall_demolished", "the wall never crumbled"
    assert not world.solid[i], "the hole must be walkable"
    assert any(e["t"] == "wall_break" and e["cx"] == cx and e["cy"] == cy
               for e in sim.events), "the clients were never told"
    assert bullet.id in {b.id for b in sim.bullets}, \
        "the shot must fly on through the hole it just opened"
    assert math.hypot(bullet.x - spawn_x, bullet.y - spawn_y) > 0, \
        "the bullet kept moving instead of stopping on the wall"

    # a fresh round rebuilds the map from disk: the wall is solid again
    sim.begin_fighting()
    fresh = sim.world
    assert fresh is not world, "the round must start from a pristine map"
    assert fresh.overlays[i] == "wall_damaged"
    assert fresh.solid[i]


def test_same_seed_builds_the_same_world() -> None:
    from massacre_rush.world import World

    a = World(seed=123, fixed=False)
    b = World(seed=123, fixed=False)
    assert a.floors == b.floors
    assert a.overlays == b.overlays
    assert a.solid == b.solid
    c = World(seed=124, fixed=False)
    assert c.floors != a.floors or c.overlays != a.overlays


def test_file_map_is_played(tmp_path, monkeypatch) -> None:
    from massacre_rush import mapstore
    from massacre_rush.world import World

    monkeypatch.setenv("MASSACRE_RUSH_CONFIG_DIR", str(tmp_path))
    world = World(seed=0, fixed=True)
    mapstore.save_map("sim map", world.to_map_data("sim map"))
    sim = make_sim(rounds=1, map_mode="file", map_name="sim map")
    finish_draft(sim)
    assert sim.world.floors == world.floors, "match must play the saved map"
    assert sim.world.solid == world.solid

    # a missing file falls back to the hand-built village instead of crashing
    missing = make_sim(rounds=1, map_mode="file", map_name="gone")
    finish_draft(missing)
    assert any(name == "grass" for name in missing.world.floors)


def test_small_custom_map_is_playable(tmp_path, monkeypatch) -> None:
    from massacre_rush import mapstore
    from massacre_rush.ui.editor import _blank_grid

    monkeypatch.setenv("MASSACRE_RUSH_CONFIG_DIR", str(tmp_path))
    state = _blank_grid(20, 12)
    mapstore.save_map("small", state.to_world().to_map_data("small"))
    sim = make_sim(rounds=1, map_mode="file", map_name="small")
    finish_draft(sim)
    assert sim.world.cols == 20 and sim.world.rows == 12
    assert sim.world.width_px == 20 * 64 and sim.world.height_px == 12 * 64
    for team in (0, 1):
        for x, y in sim.world.spawn_points(team, 2):
            assert 0 < x < sim.world.width_px
            assert 0 < y < sim.world.height_px


def test_fixed_mode_plays_the_bundled_official_map(tmp_path, monkeypatch) -> None:
    """Swapping the file in assets/maps swaps the game's default map."""
    import json

    from massacre_rush import mapstore
    from massacre_rush.world import World

    bundle = tmp_path / "official"
    bundle.mkdir()
    world = World(seed=0, fixed=True)
    world.floors = ["grass"] * len(world.floors)   # unmistakable marker
    (bundle / "party map.json").write_text(
        json.dumps(world.to_map_data("party map")), encoding="utf-8")
    monkeypatch.setattr(mapstore, "official_maps_dir", lambda: bundle)

    sim = make_sim(rounds=1)
    finish_draft(sim)
    assert all(name == "grass" for name in sim.world.floors)


def test_fixed_mode_falls_back_to_the_generator_without_a_bundle(
        tmp_path, monkeypatch) -> None:
    from massacre_rush import mapstore
    from massacre_rush.world import World

    monkeypatch.setattr(mapstore, "official_maps_dir", lambda: tmp_path)
    sim = make_sim(rounds=1)
    finish_draft(sim)
    assert sim.world.floors == World(seed=0, fixed=True).floors, \
        "no bundled map -> the procedural village keeps the game playable"


def test_trap_contact_damage_and_cooldown() -> None:
    sim = make_sim(rounds=1)
    finish_draft(sim)
    sim.world = _grid_world({(3, 3): ("trap", True, 0)}, cols=8, rows=8)
    victim = next(p for p in sim.players.values() if p.team == TEAM_A)
    foe = next(p for p in sim.players.values() if p.team == TEAM_B)
    foe.x, foe.y = 7 * 64 + 32, 7 * 64 + 32    # a spectator far from trouble
    victim.alive, victim.hp, victim.trap_cd = True, victim.max_hp, 0.0
    victim.x, victim.y = 3 * 64 + 32, 3 * 64 + 53 + 19   # against the spikes

    hp = victim.hp
    sim.step()
    assert victim.hp == hp - 12.0, "standing on a trap must hurt"
    assert victim.trap_cd > 0.0, "the cooldown must be armed"
    assert any(e["t"] == "hit" for e in sim.events), "the hit needs feedback"
    sim.step()
    assert victim.hp == hp - 12.0, "the cooldown must suppress repeats"
    for _ in range(21):          # 0.7 s > the 0.6 s cooldown
        sim.step()
    assert victim.hp == hp - 24.0, "after the cooldown it hurts again"


def test_bots_steer_around_a_wall() -> None:
    from massacre_rush.simulation import Player

    # a full-height wall column between the bot and its prey
    cells = {(10, cy): ("wall", True, 0) for cy in range(10)}
    world = _grid_world(cells, cols=16, rows=10)
    sim = make_sim(rounds=1)
    finish_draft(sim)
    sim.world = world
    prey = next(p for p in sim.players.values() if p.team == TEAM_A)
    prey.x, prey.y = 15 * 64 + 34, 100     # right of the wall, 380 px away
    bot = Player(id="bot", name="Bot", team=TEAM_B, is_bot=True,
                 bot_skill=0.84, x=610.0, y=100.0)
    sim.players = {"prey": prey, "bot": bot}

    # walking straight in would shove the bot into the drawn band
    assert world.collides(bot.x + 33, bot.y, PLAYER_RADIUS), \
        "the setup must put the wall inside the probe distance"
    sim._bot_input(bot, 1 / 30)
    inp = bot.inp
    assert not world.collides(bot.x + inp.mx * 33, bot.y + inp.my * 33,
                              PLAYER_RADIUS), "the chosen way must be open"
    assert abs(inp.mx - 1.0) > 0.05 or abs(inp.my) > 0.05, \
        "the bot must turn instead of walking straight at the wall"


def test_bullets_pass_through_the_open_gap_of_a_wall() -> None:
    world = _grid_world({(4, 4): ("wall", True, 0)}, cols=16, rows=10)
    sim = make_sim(rounds=1)
    finish_draft(sim)
    sim.world = world
    shooter = next(p for p in sim.players.values() if p.team == TEAM_A)
    # keep the foe in the match — an empty team would end the round at once
    # straight at the empty lower half of the tile (below row 23) ...
    through = sim._spawn_bullet(shooter, 0.0, x=2 * 64, y=4 * 64 + 50,
                                ttl=2.0)
    # ... and straight at the drawn band (rows 0-23)
    blocked = sim._spawn_bullet(shooter, 0.0, x=2 * 64, y=4 * 64 + 10,
                                ttl=2.0)
    assert through is not None and blocked is not None

    saw_hit = False
    for _ in range(40):
        sim.step()
        if any(e["t"] == "wall_hit" for e in sim.events):
            saw_hit = True
    assert saw_hit, "the shot at the drawn band must impact"
    assert all(b.id != blocked.id for b in sim.bullets), \
        "the band must stop the shot"
    assert through.x > 5 * 64, \
        "the shot aimed at the artist's gap must fly through"
    assert through.ttl > 0.0, "and keep its remaining flight time"


def _bot_vs_prey(sim: Simulation, bot_pos, prey_pos):
    """Swap a bot-vs-stationary-prey duel into a running sim."""
    from massacre_rush.simulation import Player

    prey = next(p for p in sim.players.values() if p.team == TEAM_A)
    prey.x, prey.y = prey_pos
    prey.stats.max_hp = 100000.0
    prey.hp = 100000.0
    bot = Player(id="bot", name="Bot", team=TEAM_B, is_bot=True,
                 bot_skill=0.84, x=bot_pos[0], y=bot_pos[1])
    bot.bot_style = "rusher"  # pin the playstyle: navigation tests only
    sim.players = {"prey": prey, "bot": bot}
    return bot, prey


def test_bot_paths_around_a_wall_instead_of_pushing_it_forever() -> None:
    """Regression: the old probe steering wedged bots against a corner
    for the whole round (their forward-hemisphere probes all touched
    pixels).  A bot must path around a wall column — and never teleport:
    one tick of travel is bounded by its dash speed."""
    from massacre_rush.constants import TILE_SIZE

    cells = {(8, cy): ("wall", True, 0) for cy in range(8)}  # gap at rows 8-9
    world = _grid_world(cells, cols=16, rows=10)
    sim = make_sim(rounds=1, zone_enabled=False)
    finish_draft(sim)
    sim.world = world
    bot, prey = _bot_vs_prey(sim, (6 * TILE_SIZE + 32, 120),
                             (12 * TILE_SIZE + 32, 120))

    wall_right = 9 * TILE_SIZE
    max_jump = 0.0
    previous = (bot.x, bot.y)
    for _ in range(30 * 25):
        sim.step(DT)
        jump = math.hypot(bot.x - previous[0], bot.y - previous[1])
        max_jump = max(max_jump, jump)
        previous = (bot.x, bot.y)
        if bot.x > wall_right:
            break
    assert bot.x > wall_right, "the bot never got around the wall column"
    assert max_jump <= 14.0, f"the bot teleported {max_jump:.1f}px in one tick"


def test_bot_shoots_a_crumbleable_wall_blocking_its_way() -> None:
    """Regression: a bot facing a ``wall_damaged`` block used to push
    against it forever (line of sight was cell-based, so it never fired).
    Now it shoots the block down and walks through the hole."""
    from massacre_rush.hitbox import overlay_mask

    mask = overlay_mask("wall_damaged", 0)
    assert mask is not None
    row = max(range(64), key=lambda r: sum(mask[r * 64:(r + 1) * 64]))
    lane_y = 2 * 64 + row + 0.5

    cells = {(5, cy): ("wall", True, 0) for cy in range(5)}
    cells[(5, 2)] = ("wall_damaged", True, 0)
    world = _grid_world(cells, cols=11, rows=5)
    sim = make_sim(rounds=1, zone_enabled=False)
    finish_draft(sim)
    sim.world = world
    bot, prey = _bot_vs_prey(sim, (2 * 64 + 32, lane_y), (9 * 64 + 32, lane_y))

    damaged_i = world.index(5, 2)
    for _ in range(30 * 20):
        sim.step(DT)
        if world.overlays[damaged_i] == "wall_demolished" and bot.x > 6 * 64:
            break
    assert world.overlays[damaged_i] == "wall_demolished", \
        "the bot never shot the crumbleable wall down"
    assert bot.x > 6 * 64, "the bot never walked through the hole it shot"


def test_bot_on_the_official_map_reaches_a_stationary_enemy() -> None:
    """End-to-end on the bundled village (the map from the bug report):
    bots used to freeze against a house corner ~2s in and never move
    again.  They must now cross the map and damage the enemy."""
    members = [
        {"id": "human", "name": "Human", "team": TEAM_A},
        {"id": "bot", "name": "BOT", "team": TEAM_B, "is_bot": True},
    ]
    sim = make_sim(members, rounds=1, training=True, zone_enabled=False)
    human_cards = sim.offers["human"]
    assert sim.pick("human", human_cards[0]["id"])
    assert sim.phase == "fighting"
    human = sim.players["human"]
    human.stats.max_hp = 100000.0
    human.hp = 100000.0
    bot = sim.players["bot"]
    bot.bot_style = "rusher"  # pin: this test measures navigation
    start = (bot.x, bot.y)
    for _ in range(30 * 30):
        sim.step(DT)
        if sim.phase != "fighting":
            break
    assert sim.phase == "fighting"
    assert math.hypot(bot.x - start[0], bot.y - start[1]) > 500, \
        "the bot barely left its spawn"
    assert bot.damage_dealt > 0 or math.hypot(
        bot.x - human.x, bot.y - human.y) < 400, \
        "the bot never reached fighting range"


def test_dead_zone_centre_varies_between_rounds_on_fixed_map() -> None:
    """Regression: fixed/file/custom maps reused world seed 0 every
    round, replaying the identical zone centre each round."""
    sim = make_sim(rounds=3)
    centers = []
    for _ in range(3):
        finish_draft(sim)
        centers.append(sim.zone.circles[0][:2])
        sim.finish_round(TEAM_A, "elimination")
        sim.advance()
    assert len(set(centers)) > 1, f"zone replayed every round: {centers}"


def test_zone_damages_outside_the_circle_only() -> None:
    """BR semantics: inside the safe circle is free, outside burns."""
    sim = make_sim(rounds=1, zone_enabled=True, zone_start=15.0)
    finish_draft(sim)
    a, b = sim.players["a"], sim.players["b"]
    for p in (a, b):
        p.stats.max_hp = 100000.0
        p.hp = 100000.0
    for _ in range(30 * 16):  # let the zone appear (starts at 15 s)
        sim.step(DT)
    assert sim.zone.active
    cx, cy = sim.zone.center
    a.x, a.y = cx, cy  # deep inside
    corners = [(40, 40), (sim.world.width_px - 40, 40),
               (40, sim.world.height_px - 40),
               (sim.world.width_px - 40, sim.world.height_px - 40)]
    b.x, b.y = max(corners, key=lambda c: math.hypot(c[0] - cx, c[1] - cy))
    assert math.hypot(b.x - cx, b.y - cy) > sim.zone.radius + 50
    a.hp = b.hp = 50000.0
    for _ in range(30 * 2):
        sim.step(DT)
    assert b.hp < 49998.0, "outside the zone must take damage"
    assert a.hp > 49990.0, "inside the zone must be safe"


def test_bot_styles_assigned_each_round_and_flankers_split_sides() -> None:
    members = [
        {"id": "a1", "name": "A1", "team": TEAM_A},
        {"id": "a2", "name": "A2", "team": TEAM_A, "is_bot": True},
        {"id": "b1", "name": "B1", "team": TEAM_B, "is_bot": True},
        {"id": "b2", "name": "B2", "team": TEAM_B, "is_bot": True},
    ]
    sim = make_sim(members, rounds=1, training=True, zone_enabled=False)
    finish_draft(sim)
    for p in sim.players.values():
        if p.is_bot:
            assert p.bot_style in BOT_STYLES, "begin_fighting rolls a style"

    # two flankers on one team must take opposite swing sides (pincer!)
    from massacre_rush.simulation import Player

    duo = [Player(id=f"f{i}", name="F", team=TEAM_A, is_bot=True,
                  bot_skill=1.05, x=100, y=100) for i in range(2)]
    sim.players.update({p.id: p for p in duo})
    for _ in range(80):
        for p in duo:
            sim._assign_bot_style(p)
        if all(p.bot_style == "flanker" for p in duo):
            break
    assert all(p.bot_style == "flanker" for p in duo)
    assert duo[0].bot_flank_side == -duo[1].bot_flank_side


def test_flanker_swings_wide_before_engaging() -> None:
    """A flanker must visibly detour sideways instead of beelining."""
    world = _grid_world({}, cols=16, rows=10)
    sim = make_sim(rounds=1, zone_enabled=False)
    finish_draft(sim)
    sim.world = world
    bot, prey = _bot_vs_prey(sim, (160, 352), (832, 352))
    bot.bot_style = "flanker"
    bot.bot_flank_side = 1.0

    max_deviation = 0.0
    for _ in range(30 * 14):
        sim.step(DT)
        if bot.x < prey.x - 260:
            max_deviation = max(max_deviation, abs(bot.y - 352))
        if math.hypot(bot.x - prey.x, bot.y - prey.y) < 300:
            break
    assert max_deviation > 150, "the flanker beelined instead of swinging wide"
    assert math.hypot(bot.x - prey.x, bot.y - prey.y) < 320, "never closed in"


def test_holder_takes_the_map_centre_post() -> None:
    """A holder walks to the centre and stays there while the enemy is far."""
    world = _grid_world({}, cols=24, rows=14)
    sim = make_sim(rounds=1, zone_enabled=False)
    finish_draft(sim)
    sim.world = world
    bot, prey = _bot_vs_prey(sim, (80, 80), (23 * 64, 13 * 64))
    bot.bot_style = "holder"
    center = (world.width_px / 2, world.height_px / 2)
    for _ in range(30 * 14):
        sim.step(DT)
    assert math.hypot(bot.x - center[0], bot.y - center[1]) < 170
    assert math.hypot(bot.x - prey.x, bot.y - prey.y) > 600


def test_wild_bot_wanders_and_rerolls_its_goal() -> None:
    world = _grid_world({}, cols=16, rows=10)
    sim = make_sim(rounds=1, zone_enabled=False)
    finish_draft(sim)
    sim.world = world
    bot, prey = _bot_vs_prey(sim, (128, 128), (14 * 64, 9 * 64))
    bot.bot_style = "wild"
    bot.bot_goal_x, bot.bot_goal_y = 328.0, 128.0
    bot.bot_goal_timer = 30.0
    first_goal = (bot.bot_goal_x, bot.bot_goal_y)
    for _ in range(30 * 6):
        sim.step(DT)
        if (bot.bot_goal_x, bot.bot_goal_y) != first_goal:
            break
    assert math.hypot(bot.x - 328, bot.y - 128) < 160, "never walked to its goal"
    assert (bot.bot_goal_x, bot.bot_goal_y) != first_goal, "goal never rerolled"
    assert 0 < bot.bot_goal_x < world.width_px
    assert 0 < bot.bot_goal_y < world.height_px


def test_rusher_closes_in_and_defender_keeps_range() -> None:
    for style, lo, hi in (("rusher", 0.0, 300.0), ("defender", 230.0, 580.0)):
        world = _grid_world({}, cols=16, rows=10)
        sim = make_sim(rounds=1, zone_enabled=False)
        finish_draft(sim)
        sim.world = world
        bot, prey = _bot_vs_prey(sim, (160, 320), (832, 320))
        bot.bot_style = style
        for _ in range(30 * 10):
            sim.step(DT)
        dist = math.hypot(bot.x - prey.x, bot.y - prey.y)
        assert lo < dist < hi, f"{style} ended {dist:.0f}px from the prey"


def test_zoner_goal_point_is_inside_the_anchor_circle() -> None:
    sim = make_sim(rounds=1, zone_enabled=True)
    finish_draft(sim)
    bot, prey = _bot_vs_prey(sim, (60, 60), (600, 400))
    bot.bot_style = "zoner"
    sim.zone.update(sim.zone.start_time + 2)
    assert sim.zone.active
    center, radius = sim.zone.bot_anchor()
    corners = [(40, 40), (sim.world.width_px - 40, 40)]
    bot.x, bot.y = max(corners, key=lambda c: math.hypot(c[0] - center[0],
                                                         c[1] - center[1]))
    goal = sim._bot_goal_point(bot, prey, 9999.0, False)
    assert math.hypot(goal[0] - center[0], goal[1] - center[1]) <= radius + 1
