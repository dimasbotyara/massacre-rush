"""Authoritative, headless game simulation.

The server runs one :class:`Simulation` per room at a fixed 30 Hz.  Clients
only send input samples and receive compact snapshots — they never decide
damage, collisions or round outcomes.  This module has **no pygame import**,
which keeps it fast, deterministic and easy to unit-test.

Phases: ``draft -> fighting -> round_end -> (draft | game_over)``.
Builds (upgrades) persist for the whole match; health, positions and the map
reset every round.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping

from .constants import (
    BOT_SKILL,
    BULLET_RADIUS,
    DT,
    KILL_ICONS,
    MAX_BULLETS,
    PICKUP_RADIUS,
    PLAYER_RADIUS,
    ROUND_BREAK_TIME,
    TEAM_A,
    TEAM_B,
    TILE_SIZE,
    GameSettings,
    InputState,
    PlayerStats,
)
from .deadzone import PH_SHRINK, DeadZone
from .upgrades import apply_upgrade, build_offers, picks_for_round
from .world import World

BULLET_LIFETIME = 1.35
ORB_LIFETIME = 16.0
MINE_LIFETIME = 14.0


def _unit(x: float, y: float) -> tuple[float, float]:
    length = math.hypot(x, y)
    if length < 1e-6:
        return 1.0, 0.0
    return x / length, y / length


def _unit_or_zero(x: float, y: float) -> tuple[float, float]:
    """Like :func:`_unit` but a zero vector stays zero — a bot that wants to
    stand still must not suddenly walk east (``_unit``'s fallback)."""
    length = math.hypot(x, y)
    if length < 1e-6:
        return 0.0, 0.0
    return x / length, y / length


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


# Bot playstyles, rolled fresh every round (harder bots lean rusher/
# flanker, easier ones defender/wild).  Ranges are (approach-above,
# back-off-below) fighting distances in px.
BOT_STYLES = ("rusher", "defender", "zoner", "holder", "flanker", "wild")
BOT_STYLE_RANGES: dict[str, tuple[float, float]] = {
    "rusher": (250.0, 150.0),     # get in their face
    "defender": (480.0, 300.0),   # shoot from range, never close in
    "zoner": (400.0, 250.0),      # lives on the safe-zone edge
    "holder": (360.0, 185.0),     # guards a post (map centre / zone heart)
    "flanker": (340.0, 165.0),    # swings wide, attacks from the side
    "wild": (340.0, 165.0),       # wanders off to random corners
}


@dataclass
class Player:
    id: str
    name: str
    team: int
    slot: int = 0
    connected: bool = True
    ready: bool = False
    is_bot: bool = False
    bot_skill: float = 0.84

    x: float = 0.0
    y: float = 0.0
    kx: float = 0.0                     # knockback velocity
    ky: float = 0.0
    angle: float = 0.0
    hp: float = 100.0
    shield: float = 0.0
    alive: bool = True
    stats: PlayerStats = field(default_factory=PlayerStats)
    flags: set[str] = field(default_factory=set)
    build: dict[str, int] = field(default_factory=dict)

    inp: InputState = field(default_factory=InputState)
    prev_dash: bool = False
    shoot_cd: float = 0.0
    dash_cd: float = 0.0
    dash_time: float = 0.0
    dash_dir: tuple[float, float] = (1.0, 0.0)
    invuln: float = 0.0
    drone_cd: float = 0.0
    trap_cd: float = 0.0
    echo_queue: list[float] = field(default_factory=list)

    burn_time: float = 0.0
    burn_dps: float = 0.0
    poison_time: float = 0.0
    poison_dps: float = 0.0
    slow_time: float = 0.0
    slow_factor: float = 1.0
    combo_target: str = ""
    combo_hits: int = 0
    combo_time: float = 0.0
    used_second_wind: bool = False
    last_hit_by: str = ""

    kills: int = 0
    deaths: int = 0
    assists: int = 0
    damage_dealt: float = 0.0
    last_seq: int = 0
    recent_attackers: list[tuple[str, float]] = field(default_factory=list)
    bot_timer: float = 0.0
    bot_strafe: float = 1.0
    bot_target: str = ""
    # Pathfinding memory: bot waypoints are world points (cell centres),
    # recomputed on a timer / when the goal cell changes.  The anchor pair
    # detects a bot that is being commanded to move but is not getting
    # anywhere (the old AI could push a wall forever) so it can escape.
    bot_path: list[tuple[float, float]] = field(default_factory=list)
    bot_path_goal: tuple[int, int] = (-1, -1)
    bot_path_timer: float = 0.0
    bot_anchor_x: float = 0.0
    bot_anchor_y: float = 0.0
    bot_stuck_timer: float = 0.0
    bot_wanted_move: bool = False
    bot_escape: tuple[float, float] | None = None
    bot_escape_timer: float = 0.0
    # Playstyle rolled every round (see Simulation._assign_bot_style):
    # rusher / defender / zoner / holder / flanker / wild.  Different bots
    # fight differently — some push, some camp the zone edge, some hold the
    # map centre, flankers swing wide (teammates from opposite sides), and
    # wilds wander off to random corners until they spot someone.
    bot_style: str = ""
    bot_flank_side: float = 1.0
    bot_goal_x: float = 0.0
    bot_goal_y: float = 0.0
    bot_goal_timer: float = 0.0
    # LOS/body-fit cache: recomputing pixel line-of-sight against every
    # enemy every tick dominated the server profile; 0.12 s is plenty fresh.
    bot_los_timer: float = 0.0
    bot_los_id: str = ""
    bot_body_clear: bool = False
    # Waypoint-smoothing cache (see _bot_path_move): the smoothed target is
    # recomputed at most ~4x/second instead of probing up to 8 segments
    # every single tick.
    bot_smooth_x: float = 0.0
    bot_smooth_y: float = 0.0
    bot_smooth_timer: float = 0.0

    @property
    def max_hp(self) -> float:
        return self.stats.max_hp

    @property
    def max_shield(self) -> float:
        return self.stats.shield

    def reset_for_round(self, x: float, y: float) -> None:
        self.x, self.y = x, y
        self.kx = self.ky = 0.0
        self.hp = self.max_hp
        self.shield = self.max_shield
        self.alive = True
        self.inp = InputState()
        self.prev_dash = False
        self.shoot_cd = self.dash_cd = self.dash_time = self.invuln = 0.0
        self.echo_queue.clear()
        self.burn_time = self.poison_time = self.slow_time = 0.0
        self.burn_dps = self.poison_dps = 0.0
        self.slow_factor = 1.0
        self.combo_hits = 0
        self.combo_time = 0.0
        self.combo_target = ""
        self.used_second_wind = False
        self.last_hit_by = ""
        self.drone_cd = 0.0
        # K/D/A and damage are *match* totals, not per-round totals, so the
        # Tab scoreboard keeps accumulating between rounds.
        self.recent_attackers.clear()
        self.bot_timer = 0.0
        self.bot_strafe = 1.0
        self.bot_target = ""
        self.bot_path = []
        self.bot_path_goal = (-1, -1)
        self.bot_path_timer = 0.0
        self.bot_anchor_x, self.bot_anchor_y = x, y
        self.bot_stuck_timer = 0.0
        self.bot_wanted_move = False
        self.bot_escape = None
        self.bot_escape_timer = 0.0
        self.bot_style = ""
        self.bot_flank_side = 1.0
        self.bot_goal_x = self.bot_goal_y = 0.0
        self.bot_goal_timer = 0.0
        self.bot_los_timer = 0.0
        self.bot_los_id = ""
        self.bot_body_clear = False
        self.bot_smooth_x = self.bot_smooth_y = 0.0
        self.bot_smooth_timer = 0.0
        self.angle = 0.0 if self.team == TEAM_A else math.pi

    def note_attack(self, attacker_id: str, now: float) -> None:
        """Remember recent enemies for assist credit (last 6 seconds)."""
        self.recent_attackers.append((attacker_id, now))
        self.recent_attackers = [(pid, at) for pid, at in self.recent_attackers
                                 if now - at <= 6.0][-12:]

    def effective_speed(self) -> float:
        speed = self.stats.speed * self.slow_factor
        if "adrenaline" in self.flags and self.hp < 0.4 * self.max_hp:
            speed *= 1.4
        return speed

    def effective_damage(self, base: float, target: "Player | None" = None) -> float:
        damage = base
        if "berserk" in self.flags:
            damage *= 1.0 + 0.55 * (1.0 - max(0.0, self.hp) / self.max_hp)
        if target is not None and "executioner" in self.flags \
                and target.hp < 0.35 * target.max_hp:
            damage *= 1.45
        return damage


@dataclass
class Bullet:
    id: int
    owner: str
    team: int
    x: float
    y: float
    vx: float
    vy: float
    damage: float
    radius: float = BULLET_RADIUS
    ttl: float = BULLET_LIFETIME
    max_ttl: float = BULLET_LIFETIME
    pierce: int = 0
    bounce: int = 0
    crit: bool = False
    burn: float = 0.0
    slow: float = 0.0
    poison: float = 0.0
    knockback: float = 0.0
    area: float = 1.0
    lifesteal: float = 0.0
    flags: set[str] = field(default_factory=set)
    hit_ids: set[str] = field(default_factory=set)
    split_done: bool = False
    boomerang_done: bool = False
    kind: str = "normal"


@dataclass
class Mine:
    id: int
    owner: str
    team: int
    x: float
    y: float
    damage: float
    radius: float
    ttl: float = MINE_LIFETIME
    arm: float = 0.45


@dataclass
class Orb:
    id: int
    x: float
    y: float
    amount: float = 18.0
    ttl: float = ORB_LIFETIME


class Simulation:
    """One complete match: rounds, drafts, entities, scoring."""

    def __init__(self, settings: GameSettings,
                 members: Iterable[Mapping[str, Any]],
                 match_seed: int | None = None) -> None:
        self.settings = settings
        self.match_seed = int(match_seed if match_seed is not None
                              else self.settings.resolve_match_seed())
        self.rng = random.Random(self.match_seed)
        self.players: dict[str, Player] = {}
        for info in members:
            pid = str(info["id"])
            self.players[pid] = Player(
                id=pid,
                name=str(info.get("name", "Player"))[:18],
                team=int(info.get("team", TEAM_A)),
                slot=int(info.get("slot", 0)),
                connected=bool(info.get("connected", True)),
                is_bot=bool(info.get("is_bot", False)),
                bot_skill=BOT_SKILL.get(self.settings.bot_difficulty, 0.84),
            )
        self.phase: str = "draft"
        self.phase_time: float = 0.0
        self.round_no: int = 1
        self.round_time: float = 0.0
        self.scores: list[int] = [0, 0]
        self.round_result: dict[str, Any] | None = None
        self.match_winner: int | None = None
        self.world: World | None = None
        self.zone: DeadZone | None = None

        self.bullets: list[Bullet] = []
        self.mines: list[Mine] = []
        self.orbs: list[Orb] = []
        self.events: list[dict[str, Any]] = []
        self.kill_feed: list[dict[str, Any]] = []
        self._next_id = 1

        self.offers: dict[str, list[dict[str, Any]]] = {}
        self.picks_total: dict[str, int] = {}
        self.picks_done: dict[str, int] = {}
        self.history: dict[str, set[str]] = {pid: set() for pid in self.players}
        self.used_cards: set[str] = set()
        self.last_stage: int = -1
        self.last_zone_phase: int = -1

        self.begin_draft()

    # -- helpers -----------------------------------------------------------
    def new_id(self) -> int:
        value = self._next_id
        self._next_id += 1
        return value

    def emit(self, kind: str, **data: Any) -> None:
        if len(self.events) < 120:
            self.events.append({"t": kind, **data})

    def team_players(self, team: int) -> list[Player]:
        return [p for p in self.players.values() if p.team == team]

    def team_size(self, pid: str) -> int:
        player = self.players.get(pid)
        return len(self.team_players(player.team)) if player else 1

    def enemies_of(self, player: Player) -> list[Player]:
        return [p for p in self.players.values()
                if p.alive and p.id != player.id
                and (p.team != player.team or self.settings.friendly_fire)]

    def emit_phase(self) -> None:
        self.emit("phase", phase=self.phase, round=self.round_no)

    # -- draft -------------------------------------------------------------
    def begin_draft(self) -> None:
        self.phase = "draft"
        self.phase_time = 0.0
        # Round-scoped state must never leak into the next draft: the round
        # timer, the dead zone and everyone's HP belong to the fight that just
        # ended, not to the upgrade screen that follows it.
        self.round_time = 0.0
        self.zone = None
        self.round_result = None
        self.offers = {}
        self.used_cards = set()
        self.picks_total = {}
        self.picks_done = {}
        # Humans draft first; bots take whatever is left and pick immediately.
        order = sorted(self.players, key=lambda pid: self.players[pid].is_bot)
        for pid in order:
            player = self.players[pid]
            total = picks_for_round(self.settings, self.round_no,
                                    self.team_size(pid), player.stats)
            self.picks_total[pid] = total
            self.picks_done[pid] = 0
            self._offer_for(pid)
        self.emit_phase()
        self.emit("draft_begin", round=self.round_no,
                  picks=dict(self.picks_total), solo=[
                      pid for pid, p in self.players.items()
                      if self.team_size(pid) == 1 and self.settings.solo_bonus
                      and self.round_no % 2 == 0
                  ])
        self._auto_pick_bots()

    def _offer_for(self, pid: str) -> None:
        player = self.players[pid]
        index = self.picks_done[pid]
        if index >= self.picks_total[pid]:
            self.offers.pop(pid, None)
            return
        result = build_offers(
            [pid], self.round_no, index, self.match_seed,
            self.settings.upgrade_choices,
            builds={pid: player.build},
            luck={pid: player.stats.luck},
            history=self.history,
            exclude=self.used_cards,
        )
        cards = result.get(pid, [])
        self.offers[pid] = cards
        self.used_cards.update(card["id"] for card in cards)
        self.history.setdefault(pid, set()).update(card["id"] for card in cards)
        # keep only the last ~24 offered cards in the "recently seen" window
        if len(self.history[pid]) > 24:
            self.history[pid] = set(list(self.history[pid])[-24:])

    def _auto_pick_bots(self) -> None:
        """Bots never wait at the draft screen — they choose immediately."""
        for pid, player in self.players.items():
            if not player.is_bot or self.phase != "draft":
                continue
            while self.picks_done.get(pid, 0) < self.picks_total.get(pid, 0):
                cards = self.offers.get(pid) or []
                if not cards:
                    self._offer_for(pid)
                    cards = self.offers.get(pid) or []
                if not cards:
                    self.picks_done[pid] = self.picks_total[pid]
                    break
                chosen = self.rng.choice(cards)["id"]
                if not self.pick(pid, chosen):
                    self.picks_done[pid] = self.picks_total[pid]
                if self.phase != "draft":
                    return
        if self.phase == "draft" and self.all_picked():
            self.begin_fighting()

    def pick(self, pid: str, upgrade_id: str) -> bool:
        if self.phase != "draft" or pid not in self.players:
            return False
        cards = self.offers.get(pid, [])
        if not any(card["id"] == upgrade_id for card in cards):
            return False
        player = self.players[pid]
        if not apply_upgrade(player.build, player.stats, player.flags, upgrade_id):
            return False
        # max_hp upgrades also heal the difference so the card feels immediate
        player.hp = min(player.max_hp, player.hp + 20)
        self.picks_done[pid] += 1
        self.emit("pick", p=pid, u=upgrade_id, round=self.round_no)
        if self.picks_done[pid] >= self.picks_total[pid]:
            self.offers.pop(pid, None)
        else:
            self._offer_for(pid)
        if self.all_picked():
            self.begin_fighting()
        return True

    def all_picked(self) -> bool:
        return all(self.picks_done.get(pid, 0) >= total
                   for pid, total in self.picks_total.items())

    def auto_pick_remaining(self) -> None:
        """Called when the draft timer expires (also covers disconnected users)."""
        for pid, player in self.players.items():
            while self.picks_done.get(pid, 0) < self.picks_total.get(pid, 0):
                cards = self.offers.get(pid)
                if not cards:
                    self._offer_for(pid)
                    cards = self.offers.get(pid, [])
                if not cards:
                    self.picks_done[pid] = self.picks_total[pid]
                    break
                chosen = self.rng.choice(cards)["id"]
                if not self.pick(pid, chosen):
                    self.picks_done[pid] = self.picks_total[pid]
                if self.phase != "draft":
                    return
        if self.phase == "draft" and self.all_picked():
            self.begin_fighting()

    # -- rounds ------------------------------------------------------------
    def begin_fighting(self) -> None:
        if self.settings.map_mode == "file":
            # a map file made in the editor (or bundled): the host streams
            # the grid to everyone via game:map, no one else needs the file
            from .mapstore import load_map_world
            seed = 0
            self.world = (load_map_world(self.settings.map_name)
                          or World(seed=0, fixed=True))
        elif self.settings.map_mode == "fixed":
            # the bundled official map (assets/maps): identical in every
            # round, every match — swap that file to swap the default map.
            # random/custom keep the procedural generator instead.
            from .mapstore import default_map_world
            seed = 0
            self.world = default_map_world() or World(seed=0, fixed=True)
        elif self.settings.map_mode == "custom":
            # one custom-seeded map for the whole match (seed text -> hash)
            seed = self.match_seed
            self.world = World(seed=seed)
        else:
            # random maps: a fresh seed every round
            seed = (self.match_seed + self.round_no * 7919) & 0x7FFFFFFF
            self.world = World(seed=seed)
        # The zone seed must vary per round: fixed/file/custom maps reuse
        # the same world seed every round, which used to replay the exact
        # same zone centre and drift in every round of the match.
        zone_seed = (seed + self.round_no * 7919) & 0x7FFFFFFF
        self.zone = DeadZone.create(self.settings, self.world, zone_seed)
        self.bullets.clear()
        self.mines.clear()
        self.orbs.clear()
        for team in (TEAM_A, TEAM_B):
            members = self.team_players(team)
            points = self.world.spawn_points(team, max(1, len(members)))
            for player, (x, y) in zip(members, points):
                player.reset_for_round(x, y)
        # Fresh playstyles every round: one bot rushes, another camps the
        # zone edge, a third wanders off — no two rounds play the same.
        for player in self.players.values():
            if player.is_bot:
                self._assign_bot_style(player)
        self.round_time = 0.0
        self.phase_time = 0.0
        self.phase = "fighting"
        self.last_stage = -1
        self.last_zone_phase = -1
        self.emit("round_start", n=self.round_no, seed=seed,
                  zone=list(self.zone.center))
        self.emit_phase()

    def finish_round(self, winner: int | None, reason: str) -> None:
        if self.phase != "fighting":
            return
        if winner in (TEAM_A, TEAM_B):
            self.scores[winner] += 1
        health = self.team_average_health()
        self.round_result = {
            "winner": winner,
            "reason": reason,
            "round": self.round_no,
            "scores": list(self.scores),
            "health": [round(health[0], 1), round(health[1], 1)],
            # every scheduled round is played out — losing early never
            # forfeits the remaining rounds (it's a shooter, not a Bo2)
            "over": self.round_no >= self.settings.rounds,
        }
        self.phase = "round_end"
        self.phase_time = 0.0
        self.emit("round_end", winner=winner, reason=reason,
                  scores=list(self.scores), health=self.round_result["health"])
        self.emit_phase()

    def advance(self) -> None:
        """Leave the round-result screen: next draft, or the match podium."""
        if self.phase != "round_end":
            return
        if self.round_result and self.round_result.get("over"):
            a, b = self.scores
            self.match_winner = TEAM_A if a > b else TEAM_B if b > a else None
            self.phase = "game_over"
            self.emit("game_over", winner=self.match_winner, scores=list(self.scores))
            self.emit_phase()
            return
        self.round_no += 1
        self.begin_draft()

    def rematch(self) -> None:
        self.scores = [0, 0]
        self.round_no = 1
        self.match_winner = None
        self.round_result = None
        for player in self.players.values():
            player.stats, player.flags = PlayerStats(), set()
            player.build.clear()
            player.kills = 0
            player.deaths = 0
            player.assists = 0
            player.damage_dealt = 0.0
            player.recent_attackers.clear()
        self.kill_feed.clear()
        self.history = {pid: set() for pid in self.players}
        self.match_seed = self.settings.resolve_match_seed()
        self.begin_draft()

    def team_average_health(self) -> tuple[float, float]:
        """Sum of HP divided by team size (1v2 -> the duo's HP / 2)."""
        result = []
        for team in (TEAM_A, TEAM_B):
            members = self.team_players(team)
            result.append(sum(max(0.0, p.hp) for p in members) / max(1, len(members)))
        return result[0], result[1]

    # -- input -------------------------------------------------------------
    def set_input(self, pid: str, state: InputState) -> None:
        player = self.players.get(pid)
        if player is None or state.seq < player.last_seq:
            return
        player.last_seq = state.seq
        player.inp = state

    def disconnect(self, pid: str) -> None:
        player = self.players.get(pid)
        if player:
            player.connected = False
            player.inp = InputState()
            player.ready = False

    def reconnect(self, pid: str) -> None:
        player = self.players.get(pid)
        if player:
            player.connected = True
            player.inp = InputState()

    # -- main tick ---------------------------------------------------------
    def step(self, dt: float = DT) -> list[dict[str, Any]]:
        self.events = []
        dt = _clamp(dt, 0.0, 0.1)
        self.phase_time += dt
        if self.phase == "draft":
            if self.phase_time >= self.settings.draft_time:
                self.auto_pick_remaining()
        elif self.phase == "fighting":
            self._step_fighting(dt)
        elif self.phase == "round_end":
            if self.phase_time >= ROUND_BREAK_TIME:
                self.advance()
        return self.events

    def _step_fighting(self, dt: float) -> None:
        assert self.world is not None and self.zone is not None
        self.round_time += dt
        self.zone.update(self.round_time)
        stage = self.zone.stage_index(self.round_time)
        if self.zone.active:
            if self.last_stage < 0:
                self.last_stage = stage
                self.emit("zone_start", x=self.zone.center[0], y=self.zone.center[1])
            elif stage != self.last_stage:
                self.last_stage = stage
                self.emit("zone_stage", stage=stage, dps=self.zone.dps(self.round_time))
            if self.zone.phase == PH_SHRINK and self.last_zone_phase != PH_SHRINK:
                self.emit("zone_shrink", x=self.zone.target_center[0],
                          y=self.zone.target_center[1],
                          r=self.zone.target_radius)
            self.last_zone_phase = self.zone.phase

        for player in self.players.values():
            self._step_player(player, dt)

        self._step_bullets(dt)
        self._step_mines(dt)
        self._step_orbs(dt)

        alive_a = any(p.alive for p in self.team_players(TEAM_A))
        alive_b = any(p.alive for p in self.team_players(TEAM_B))
        if not alive_a or not alive_b:
            winner = TEAM_B if alive_b and not alive_a else TEAM_A if alive_a else None
            self.finish_round(winner, "elimination")
            return
        if self.round_time >= self.settings.round_time:
            a, b = self.team_average_health()
            winner = TEAM_A if a > b else TEAM_B if b > a else None
            self.emit("health_decider", a=round(a, 1), b=round(b, 1))
            self.finish_round(winner, "timeout")

    # -- bot brain ---------------------------------------------------------
    def _assign_bot_style(self, player: Player) -> None:
        """Roll a fresh playstyle for this round.

        Difficulty only reweights the dice (hard bots rush/flank more,
        easy ones camp/wander); stats and aim stay difficulty-only too.
        Flankers on one team take opposite sides so a bot duo naturally
        pincer-attacks from both directions.
        """
        skill = max(0.4, min(1.2, player.bot_skill))
        weights = {"rusher": 3.0, "defender": 2.0, "zoner": 2.0,
                   "holder": 1.5, "flanker": 2.0, "wild": 1.5}
        if skill >= 0.95:
            weights["rusher"] *= 2.0
            weights["flanker"] *= 1.6
            weights["wild"] *= 0.5
            weights["defender"] *= 0.7
        elif skill <= 0.65:
            weights["defender"] *= 1.8
            weights["wild"] *= 1.6
            weights["rusher"] *= 0.4
        player.bot_style = self.rng.choices(
            BOT_STYLES, weights=[weights[s] for s in BOT_STYLES], k=1)[0]
        player.bot_goal_timer = 0.0
        player.bot_path = []
        player.bot_path_timer = 0.0
        if player.bot_style == "flanker":
            mate_side = next(
                (m.bot_flank_side for m in self.players.values()
                 if m is not player and m.team == player.team
                 and m.is_bot and m.bot_style == "flanker"), None)
            player.bot_flank_side = -mate_side if mate_side else \
                self.rng.choice((-1.0, 1.0))

    def _zone_inside_point(self, player: Player, center: tuple[float, float],
                           radius: float, frac: float = 0.55) -> tuple[float, float]:
        """A point inside a circle, on the side nearest the bot — the spot
        a battle-royale player rotates to when the ring is closing."""
        ux, uy = _unit(player.x - center[0], player.y - center[1])
        return (center[0] + ux * radius * frac,
                center[1] + uy * radius * frac)

    def _bot_goal_point(self, player: Player, target: Player, distance: float,
                        has_los: bool) -> tuple[float, float]:
        """Where this bot actually wants to *walk* this tick — usually the
        enemy, but playstyles (and a closing zone) override the destination.
        Fighting/aiming still happens wherever the bot ends up standing."""
        assert self.world is not None
        world = self.world
        style = player.bot_style or "rusher"
        zone = self.zone

        # Emergency rotation beats everything (unless already trading
        # blows right at the edge): outside the live circle, get inside
        # the anchor — the *target* circle while waiting/shrinking, so
        # bots pre-rotate like BR players instead of waiting for damage.
        if zone is not None and zone.active and not zone.contains(player.x, player.y):
            if not (has_los and distance < 300):
                center, radius = zone.bot_anchor()
                return self._zone_inside_point(player, center, radius)

        if style == "flanker" and not (has_los and distance < 430):
            # Swing wide: aim for a point beside the target, offset to
            # this bot's flank side, so teammates converge from both sides.
            dx, dy = target.x - player.x, target.y - player.y
            length = max(1.0, math.hypot(dx, dy))
            px, py = -dy / length, dx / length
            side = player.bot_flank_side or 1.0
            gx = _clamp(target.x + px * side * 300.0, 30.0, world.width_px - 30.0)
            gy = _clamp(target.y + py * side * 300.0, 30.0, world.height_px - 30.0)
            if math.hypot(gx - player.x, gy - player.y) > 130:
                return (gx, gy)

        if style == "holder":
            if has_los and distance < 700:
                return (target.x, target.y)
            if zone is not None and zone.active:
                center, _radius = zone.bot_anchor()
                return center
            return (world.width_px / 2, world.height_px / 2)

        if style == "zoner":
            if has_los and distance < 380:
                return (target.x, target.y)
            if zone is not None:
                center, radius = zone.bot_anchor()
                if not zone.active or not zone.contains_circle(
                        target.x, target.y, *center, radius):
                    return self._zone_inside_point(player, center, radius)
                return (target.x, target.y)

        if style == "wild":
            if has_los and distance < 560:
                return (target.x, target.y)
            reached = math.hypot(player.bot_goal_x - player.x,
                                 player.bot_goal_y - player.y) < 90
            if player.bot_goal_timer <= 0 or reached \
                    or (player.bot_goal_x == 0.0 and player.bot_goal_y == 0.0):
                gx, gy = world.random_open_point(self.rng, margin=3.0)
                player.bot_goal_x, player.bot_goal_y = gx, gy
                player.bot_goal_timer = self.rng.uniform(6.0, 11.0)
                player.bot_path = []
                player.bot_path_timer = 0.0
            return (player.bot_goal_x, player.bot_goal_y)

        return (target.x, target.y)

    def _bot_engaged(self, player: Player, target: Player, distance: float,
                     has_los: bool) -> bool:
        """Is this bot fighting where it stands (vs walking to its goal)?"""
        if not has_los:
            return False
        style = player.bot_style or "rusher"
        if style == "flanker":
            return distance < 430
        if style == "holder":
            return distance < 700
        if style == "wild":
            return distance < 560
        if style == "zoner":
            if distance < 380:
                return True
            zone = self.zone
            return bool(zone is not None and zone.active
                        and zone.contains(target.x, target.y))
        return True  # rusher / defender: any firing solution is a fight

    def _bot_wall_range(self, player: Player) -> float:
        """How far a bot's bullets reliably reach a wall worth shooting."""
        travel = (player.stats.bullet_speed * BULLET_LIFETIME
                  * player.stats.bullet_range)
        return min(820.0, travel * 0.92)

    def _bot_avoid(self, player: Player, mx: float, my: float) -> tuple[float, float]:
        """Turn ``(mx, my)`` away from a wall directly ahead.

        The old probe only tried turns of up to ~97 degrees, so a bot wedged
        in a corner — where every forward-hemisphere probe touched pixels —
        pushed the wall forever.  The turn list now ends with a full
        reversal, and the bot's strafe side is only a tie-break preference.
        """
        assert self.world is not None
        if not mx and not my:
            return mx, my
        probe = PLAYER_RADIUS + 14.0
        if not self.world.collides(player.x + mx * probe,
                                   player.y + my * probe, PLAYER_RADIUS):
            return mx, my
        side = 1.0 if player.bot_strafe >= 0 else -1.0
        for turn in (0.55, -0.55, 1.1, -1.1, 1.7, -1.7, 2.35, -2.35, math.pi):
            angle = turn * side
            ux = mx * math.cos(angle) - my * math.sin(angle)
            uy = mx * math.sin(angle) + my * math.cos(angle)
            if not self.world.collides(player.x + ux * probe,
                                       player.y + uy * probe, PLAYER_RADIUS):
                return ux, uy
        return mx, my

    def _bot_escape_direction(self, player: Player,
                              blocked: tuple[float, float]) -> tuple[float, float]:
        """Pick the roomiest open direction when a bot is wedged in place.

        Every compass direction is scored by how far the bot could travel
        before touching pixels, with a bonus for heading away from the
        direction it was uselessly pushing in — and a stronger bonus for
        heading toward the current route waypoint, so escaping a corner
        pocket next to a doorway takes the bot *through* the doorway
        instead of back down the corridor it came from (which looped).
        """
        assert self.world is not None
        bx, by = _unit(*blocked) if (blocked[0] or blocked[1]) else (1.0, 0.0)
        gx, gy = 0.0, 0.0
        if player.bot_path:
            gx, gy = _unit(player.bot_path[0][0] - player.x,
                           player.bot_path[0][1] - player.y)
        elif player.bot_target in self.players:
            goal = self.players[player.bot_target]
            if goal.alive:
                gx, gy = _unit(goal.x - player.x, goal.y - player.y)
        best: tuple[float, float] | None = None
        best_score = -1e18
        for index in range(16):
            angle = math.tau * index / 16
            ux, uy = math.cos(angle), math.sin(angle)
            if self.world.collides(player.x + ux * (PLAYER_RADIUS + 20),
                                   player.y + uy * (PLAYER_RADIUS + 20),
                                   PLAYER_RADIUS):
                continue
            clearance = 96.0
            for step in range(24, 97, 12):
                if self.world.collides(player.x + ux * step,
                                       player.y + uy * step, PLAYER_RADIUS):
                    clearance = float(step)
                    break
            away = -(ux * bx + uy * by)
            toward = ux * gx + uy * gy
            score = clearance + 40.0 * away + 90.0 * toward
            if score > best_score:
                best_score = score
                best = (ux, uy)
        return best if best is not None else (-bx, -by)

    def _bot_path_move(self, player: Player, goal_pos: tuple[float, float],
                       dt: float, bullet_radius: float) -> tuple[tuple[float, float],
                                                      tuple[float, float] | None]:
        """Follow an A* route to ``goal_pos``; returns ``(move, wall_point)``.

        ``wall_point`` is set when the route's next leg is blocked by a
        crumbleable wall the bot is already in range of — the caller then
        shoots that wall instead of walking.  Routes that need a damaged
        wall removed are only used when no intact route exists, so bots go
        round through doors when a door is reasonably close.

        Repath policy (the profiler showed the old one re-running A* on
        every cell change plus probing up to 12 smoothed segments per tick
        — 77% of server time): routes are rebuilt only when the *goal*
        cell changes or a ~1 s timer expires, and the smoothed shortcut
        target is cached for a quarter second between recomputes.
        """
        assert self.world is not None
        world = self.world
        goal_cell = world.cell_at(goal_pos[0], goal_pos[1])
        start_cell = world.cell_at(player.x, player.y)
        if (not player.bot_path or player.bot_path_goal != goal_cell
                or player.bot_path_timer <= 0):
            cells = world.find_path(start_cell, goal_cell, allow_damaged=False)
            if cells is None:
                cells = world.find_path(start_cell, goal_cell, allow_damaged=True)
            player.bot_path = [((cx + 0.5) * TILE_SIZE, (cy + 0.5) * TILE_SIZE)
                               for cx, cy in (cells or [])]
            player.bot_path_goal = goal_cell
            player.bot_path_timer = 0.9 + self.rng.random() * 0.5
            player.bot_smooth_timer = 0.0

        path = player.bot_path
        # Drop reached waypoints.
        while path and math.hypot(path[0][0] - player.x,
                                  path[0][1] - player.y) < 30:
            path.pop(0)
        if not path:
            return _unit_or_zero(goal_pos[0] - player.x,
                                 goal_pos[1] - player.y), None

        # Smooth (cached): head for the farthest waypoint within a small
        # lookahead that the bot itself fits towards.  Recomputed at most
        # ~4x/second — between recomputes we simply walk at the cached
        # target, which is exactly what the per-tick version mostly did.
        player.bot_smooth_timer -= dt
        smooth_reached = math.hypot(player.bot_smooth_x - player.x,
                                    player.bot_smooth_y - player.y) < 40
        if player.bot_smooth_timer <= 0 or smooth_reached \
                or (player.bot_smooth_x, player.bot_smooth_y) not in path:
            chosen = 0
            for index in range(min(len(path), 8) - 1, 0, -1):
                wx, wy = path[index]
                if world.segment_clear(player.x, player.y, wx, wy,
                                       PLAYER_RADIUS, step=12.0):
                    chosen = index
                    break
            if chosen:
                del path[:chosen]
            player.bot_smooth_x, player.bot_smooth_y = path[0]
            player.bot_smooth_timer = 0.25

        wx, wy = player.bot_smooth_x, player.bot_smooth_y
        wcx, wcy = world.cell_at(wx, wy)
        wi = world.index(wcx, wcy)
        if world.solid[wi] and world.overlays[wi] == "wall_damaged":
            blocker = world.first_blocker(player.x, player.y, wx, wy,
                                          radius=bullet_radius, step=8.0)
            if blocker is not None:
                bx, by, bcx, bcy = blocker
                if world.overlays[world.index(bcx, bcy)] == "wall_damaged" \
                        and math.hypot(bx - player.x, by - player.y) \
                        <= self._bot_wall_range(player):
                    return (0.0, 0.0), (bx, by)
        return _unit(wx - player.x, wy - player.y), None

    def _bot_input(self, player: Player, dt: float) -> None:
        """Authoritative AI for training bots.

        * Pixel-accurate line of sight: a bot shoots through the open gap
          of a wall band just like a human, and *at* a crumbleable
          ``wall_damaged`` block in its way until the shot knocks it down.
        * A* pathfinding around indestructible walls (the previous
          "probe ahead and turn <=97 degrees" steering wedged bots in
          corners for the whole round), with a stuck detector that picks a
          roomy escape direction and forces a repath.
        * a playstyle rolled each round (rusher / defender / zoner /
          holder / flanker / wild — see ``_assign_bot_style``) picks the
          fighting range and, until the enemy is in engagement range,
          where to walk: flankers swing wide, holders take a post, zoners
          live on the safe-zone edge, wilds wander.  Everyone rotates
          into the safe zone when caught outside it, and dash (never into
          a wall unless the dash phases through them).
          Difficulty only changes aim jitter / lead accuracy and the style
          dice weights, never base stats — a bot always plays by the same
          rules as a human.
        """
        assert self.world is not None
        world = self.world
        skill = max(0.4, min(1.2, player.bot_skill))
        player.bot_timer -= dt
        if player.bot_timer <= 0:
            player.bot_timer = 0.45 + self.rng.random() * 0.9
            player.bot_strafe = self.rng.choice((-1.0, 1.0))
        player.bot_path_timer -= dt
        player.bot_goal_timer -= dt
        if not player.bot_style:
            self._assign_bot_style(player)
        if player.bot_escape_timer > 0:
            player.bot_escape_timer -= dt
            if player.bot_escape_timer <= 0:
                player.bot_escape = None

        # Stuck detector: commanded to move for most of a second but barely
        # displaced?  Wedged against pixels — escape sideways/backwards to
        # the roomiest open direction and forget the current route.
        player.bot_stuck_timer += dt
        if player.bot_stuck_timer >= 0.9:
            if player.bot_wanted_move and player.bot_escape is None \
                    and math.hypot(player.x - player.bot_anchor_x,
                                   player.y - player.bot_anchor_y) < 22.0:
                player.bot_escape = self._bot_escape_direction(
                    player, (player.inp.mx, player.inp.my))
                player.bot_escape_timer = 0.55
                player.bot_strafe *= -1.0
                player.bot_path = []
                player.bot_path_timer = 0.0
            player.bot_anchor_x, player.bot_anchor_y = player.x, player.y
            player.bot_stuck_timer = 0.0
            player.bot_wanted_move = False

        bullet_radius = BULLET_RADIUS * player.stats.bullet_size
        # Cached firing solution (see bot_los_timer): the pixel LOS tests
        # were the single biggest server cost, and 0.12 s of staleness is
        # invisible.  The target *object* is reused, so positions stay live.
        player.bot_los_timer -= dt
        target = None
        has_los = False
        body_clear = False
        if player.bot_los_timer > 0 and player.bot_los_id:
            cand = self.players.get(player.bot_los_id)
            if cand is not None and cand.alive and cand.id != player.id \
                    and (cand.team != player.team or self.settings.friendly_fire):
                target, has_los, body_clear = cand, True, player.bot_body_clear
        if target is None:
            target = self._nearest_enemy(player, 1200)
            has_los = target is not None
            body_clear = has_los and world.segment_clear(
                player.x, player.y, target.x, target.y,
                PLAYER_RADIUS, step=10.0)
            player.bot_los_id = target.id if target is not None else ""
            player.bot_body_clear = body_clear
            player.bot_los_timer = 0.12
        engaged = False
        if target is None:
            target = self._nearest_enemy_from(player.x, player.y, player, 1e9)

        ax, ay = 1.0, 0.0
        mx, my = 0.0, 0.0
        shoot = False
        wall_point: tuple[float, float] | None = None

        if target is None:
            mx, my = _unit(world.width_px / 2 - player.x,
                           world.height_px / 2 - player.y)
        else:
            player.bot_target = target.id
            dx, dy = target.x - player.x, target.y - player.y
            distance = max(1.0, math.hypot(dx, dy))
            tox, toy = dx / distance, dy / distance

            # A crumbleable wall on the firing line is a door waiting to be
            # shot open: engage it directly instead of pushing against it.
            blocker = None if has_los else world.first_blocker(
                player.x, player.y, target.x, target.y,
                radius=bullet_radius, step=8.0)
            if blocker is not None:
                bx, by, bcx, bcy = blocker
                if world.overlays[world.index(bcx, bcy)] == "wall_damaged" \
                        and math.hypot(bx - player.x, by - player.y) \
                        <= self._bot_wall_range(player):
                    wall_point = (bx, by)

            # A bullet can fit through gaps a whole body cannot.  Combat
            # positioning (strafe/backoff) assumes the bot can also walk
            # the firing line, so when the bot itself does not fit along
            # it — e.g. the enemy is visible through a shot-open hole —
            # keep walking the A* route through the hole while shooting.
            # Playstyles bend the destination further: flankers swing wide,
            # zoners/holders rotate to their post, wilds wander — until the
            # enemy is close enough that "engaged" takes over.
            engaged = self._bot_engaged(player, target, distance, has_los)
            goal_pos = self._bot_goal_point(player, target, distance, has_los)
            at_goal = not engaged and math.hypot(
                goal_pos[0] - player.x, goal_pos[1] - player.y) < 80

            if wall_point is None and not at_goal \
                    and (not body_clear or not engaged):
                # No body-sized firing line (or the playstyle wants to be
                # somewhere else first): walk a real route to the goal
                # (the route may itself end at a wall worth shooting).
                (mx, my), wall_point = self._bot_path_move(
                    player, goal_pos, dt, bullet_radius)

            if wall_point is not None:
                player.bot_escape = None
                player.bot_escape_timer = 0.0
                player.bot_path = []
                player.bot_path_timer = 0.0
                wx, wy = wall_point
                wdx, wdy = wx - player.x, wy - player.y
                wdist = max(1.0, math.hypot(wdx, wdy))
                wux, wuy = wdx / wdist, wdy / wdist
                # Aim a touch past the first pixel touched, along the same
                # line, so the bullet crosses the middle of the band.
                jitter = (1.2 - skill) * 10.0
                ax, ay = _unit(wdx + wux * 24.0 + self.rng.uniform(-jitter, jitter),
                               wdy + wuy * 24.0 + self.rng.uniform(-jitter, jitter))
                shoot = True
                if wdist > 320:
                    mx, my = wux, wuy
                elif wdist < 150:
                    mx, my = -wux * 0.7, -wuy * 0.7
                else:
                    mx, my = -wuy * player.bot_strafe * 0.45, \
                        wux * player.bot_strafe * 0.45
            else:
                # Lead the target by roughly the bullet's flight time.
                tof = distance / max(1.0, player.stats.bullet_speed)
                lead = 0.75 * skill
                px = target.x + target.inp.mx * target.effective_speed() * tof * lead
                py = target.y + target.inp.my * target.effective_speed() * tof * lead
                jitter = (1.2 - skill) * 70.0
                ax, ay = _unit(px - player.x + self.rng.uniform(-jitter, jitter),
                               py - player.y + self.rng.uniform(-jitter, jitter))
                if has_los:
                    shoot_range = min(900.0, max(720.0, self._bot_wall_range(player)))
                    shoot = distance < shoot_range
                    if engaged and body_clear:
                        far, close = BOT_STYLE_RANGES.get(
                            player.bot_style or "rusher", (340.0, 165.0))
                        if distance > far:
                            mx, my = tox, toy
                        elif distance < close:
                            mx, my = -tox * 0.85, -toy * 0.85
                        else:
                            mx, my = -toy * player.bot_strafe, tox * player.bot_strafe
                # (not engaged / no body-sized firing line: the path move
                # above stands — the bot keeps shooting while it walks)

        if self.zone is not None and self.zone.active:
            zone = self.zone
            zdist = math.hypot(player.x - zone.center[0],
                               player.y - zone.center[1])
            anchor_center, anchor_radius = zone.bot_anchor()
            if zdist > zone.radius:
                # Outside the live circle: rotate inside the anchor (the
                # target circle while a shrink is pending).  A bot already
                # trading blows at the edge only half-commits.
                gx, gy = self._zone_inside_point(player, anchor_center,
                                                 anchor_radius)
                ux, uy = _unit(gx - player.x, gy - player.y)
                weight = 0.45 if engaged else 1.25
                mx += ux * weight
                my += uy * weight
            elif (player.bot_style or "") in ("zoner", "holder") \
                    and zdist > zone.radius * 0.78:
                # Edge-sitters drift back toward the heart of the anchor.
                ux, uy = _unit(anchor_center[0] - player.x,
                               anchor_center[1] - player.y)
                mx += ux * 0.7
                my += uy * 0.7
        mx, my = _unit_or_zero(mx, my)
        if player.bot_escape is not None and wall_point is None:
            mx, my = player.bot_escape
        else:
            mx, my = self._bot_avoid(player, mx, my)

        dash = False
        if player.dash_cd <= 0 and target is not None \
                and 200 < math.hypot(target.x - player.x,
                                     target.y - player.y) < 460 \
                and self.rng.random() < 0.035 * skill:
            if "ghost_dash" in player.flags or not (mx or my) \
                    or world.segment_clear(
                        player.x, player.y,
                        player.x + mx * 110, player.y + my * 110,
                        PLAYER_RADIUS, step=12.0):
                dash = True
        player.bot_wanted_move = bool(mx or my)
        player.inp = InputState(mx=mx, my=my, ax=ax, ay=ay,
                                shoot=shoot, dash=dash)

    def _step_player(self, player: Player, dt: float) -> None:
        if player.is_bot and self.phase == "fighting":
            self._bot_input(player, dt)
        stats = player.stats
        # cooldowns / statuses
        player.shoot_cd = max(0.0, player.shoot_cd - dt)
        player.dash_cd = max(0.0, player.dash_cd - dt)
        player.invuln = max(0.0, player.invuln - dt)
        player.trap_cd = max(0.0, player.trap_cd - dt)
        player.combo_time = max(0.0, player.combo_time - dt)
        if player.combo_time <= 0:
            player.combo_target = ""
            player.combo_hits = 0
        player.slow_time = max(0.0, player.slow_time - dt)
        if player.slow_time <= 0:
            player.slow_factor = 1.0
        if player.burn_time > 0:
            player.burn_time -= dt
            self.raw_damage(player, player.burn_dps * dt, "burn")
        if player.poison_time > 0:
            player.poison_time -= dt
            self.raw_damage(player, player.poison_dps * dt, "poison")
        if player.alive:
            self.heal(player, stats.regen * dt)
            if player.shield < player.max_shield:
                player.shield = min(player.max_shield, player.shield + stats.shield_regen * dt)

        # safe-zone damage: outside the circle hurts (not dodgeable,
        # reduced by zone_resist); inside is where you want to be
        if player.alive and self.zone is not None and self.zone.active \
                and not self.zone.contains(player.x, player.y):
            dps = self.zone.dps(self.round_time)
            if dps > 0:
                self.raw_damage(player, dps * dt * (1.0 - stats.zone_resist), "zone")

        if not player.alive:
            return

        inp = player.inp
        ax, ay = _unit(inp.ax, inp.ay)
        player.angle = math.atan2(ay, ax)

        # dash (edge-triggered so holding the key does not spam it)
        dash_pressed = inp.dash and not player.prev_dash
        player.prev_dash = inp.dash
        if dash_pressed and player.dash_cd <= 0:
            dx, dy = _unit(inp.mx, inp.my) if (inp.mx or inp.my) else (ax, ay)
            player.dash_dir = (dx, dy)
            player.dash_time = 0.18
            player.dash_cd = stats.dash_cd
            if "ghost_dash" in player.flags:
                player.invuln = max(player.invuln, 0.28)
            self.emit("dash", x=player.x, y=player.y, p=player.id)
            if "dash_blast" in player.flags:
                self._dash_blast(player)
            if "mines" in player.flags:
                self.mines.append(Mine(self.new_id(), player.id, player.team,
                                       player.x, player.y, 26.0, 95 * stats.area))

        if player.dash_time > 0:
            player.dash_time -= dt
            dx, dy = player.dash_dir
            speed = stats.dash_power
        else:
            dx, dy = inp.mx, inp.my
            speed = player.effective_speed()

        vx = dx * speed + player.kx
        vy = dy * speed + player.ky
        player.kx *= 0.86
        player.ky *= 0.86
        if abs(player.kx) < 1:
            player.kx = 0.0
        if abs(player.ky) < 1:
            player.ky = 0.0
        ghost = "ghost_dash" in player.flags and player.dash_time > 0
        if ghost:
            player.x = _clamp(player.x + vx * dt, PLAYER_RADIUS,
                              self.world.width_px - PLAYER_RADIUS)
            player.y = _clamp(player.y + vy * dt, PLAYER_RADIUS,
                              self.world.height_px - PLAYER_RADIUS)
        else:
            player.x, player.y = self.world.resolve(player.x, player.y, PLAYER_RADIUS,
                                                    vx * dt, vy * dt)

        # traps are solid AND spiky: brushing against one hurts, on a short
        # cadence so standing on it doesn't melt a full bar in one tick
        if player.trap_cd <= 0 and self.world.touching_trap(
                player.x, player.y, PLAYER_RADIUS):
            player.trap_cd = 0.6
            self.damage(player, 12.0, None, kind="trap")

        # shooting
        if inp.shoot and player.shoot_cd <= 0:
            self._fire(player)
            player.shoot_cd = 1.0 / max(0.4, stats.fire_rate)
        for i in range(len(player.echo_queue) - 1, -1, -1):
            player.echo_queue[i] -= dt
            if player.echo_queue[i] <= 0:
                player.echo_queue.pop(i)
                self._fire(player, damage_mult=0.7, kind="echo")

        # drone / aura
        if "orbital" in player.flags:
            player.drone_cd -= dt
            if player.drone_cd <= 0:
                player.drone_cd = 0.9
                target = self._nearest_enemy(player, 520)
                if target is not None:
                    angle = math.atan2(target.y - player.y, target.x - player.x)
                    self._spawn_bullet(player, angle, damage_mult=0.65, kind="drone")
        if "aura" in player.flags:
            radius = 95 * stats.area
            for enemy in self.enemies_of(player):
                if math.hypot(enemy.x - player.x, enemy.y - player.y) <= radius:
                    dealt = 10.0 * dt
                    self.raw_damage(enemy, dealt, "aura", source=player)
                    if "vampiric_aura" in player.flags:
                        self.heal(player, dealt * 0.35)

    def _dash_blast(self, player: Player) -> None:
        radius = 105 * player.stats.area
        for enemy in self.enemies_of(player):
            if math.hypot(enemy.x - player.x, enemy.y - player.y) <= radius:
                self.damage(enemy, 14.0, player, kind="blast")
        self.emit("explosion", x=player.x, y=player.y, r=radius, p=player.id)

    # -- damage ------------------------------------------------------------
    def raw_damage(self, target: Player, amount: float, kind: str,
                   source: Player | None = None) -> None:
        """Unavoidable damage (zone, burns, aura)."""
        if amount <= 0 or not target.alive:
            return
        if target.shield > 0:
            absorbed = min(target.shield, amount)
            target.shield -= absorbed
            amount -= absorbed
        target.hp -= amount
        if source is not None:
            source.damage_dealt += amount
            if source.id != target.id and source.team != target.team:
                target.note_attack(source.id, self.round_time)
        if target.hp <= 0:
            self._kill(target, source, kind)

    def damage(self, target: Player, amount: float, source: Player | None,
               kind: str = "bullet", crit: bool = False,
               bullet: Bullet | None = None) -> float:
        """Dodgeable, armour-mitigated damage from an attack."""
        if not target.alive or amount <= 0:
            return 0.0
        if source is not None and source.id != target.id:
            if self.rng.random() < target.stats.dodge:
                self.emit("dodge", x=target.x, y=target.y, p=target.id)
                return 0.0
        if source is not None:
            amount = source.effective_damage(amount, target)
            if source.combo_target == target.id and source.stats.combo > 0:
                amount += min(15.0, source.combo_hits * source.stats.combo)
            source.combo_target = target.id
            source.combo_hits = min(10, source.combo_hits + 1)
            source.combo_time = 2.0
        amount = max(1.0, amount - target.stats.armor) * target.stats.damage_taken
        if "last_stand" in target.flags and target.hp < 0.3 * target.max_hp:
            amount *= 0.75
        if target.invuln > 0:
            return 0.0
        if target.shield > 0:
            absorbed = min(target.shield, amount)
            target.shield -= absorbed
            amount -= absorbed
        target.hp -= amount
        if source is not None:
            source.damage_dealt += amount
            if source.stats.lifesteal > 0:
                self.heal(source, amount * source.stats.lifesteal)
            if source.id != target.id and source.team != target.team:
                target.note_attack(source.id, self.round_time)
        target.last_hit_by = source.id if source else ""
        self.emit("hit", x=target.x, y=target.y, d=round(amount, 1),
                  crit=1 if crit else 0, p=target.id, by=source.id if source else "")

        if bullet is not None:
            if bullet.burn > 0:
                target.burn_time = 3.0
                target.burn_dps = max(target.burn_dps, bullet.burn)
            if bullet.poison > 0:
                target.poison_time = 4.0
                target.poison_dps = max(target.poison_dps, bullet.poison)
            if bullet.slow > 0:
                target.slow_time = 1.5
                target.slow_factor = min(target.slow_factor, max(0.3, 1.0 - bullet.slow))
            if bullet.knockback > 0:
                dx, dy = _unit(bullet.vx, bullet.vy)
                target.kx += dx * bullet.knockback
                target.ky += dy * bullet.knockback
            if "explosive" in bullet.flags:
                self._explode(bullet, target)
            if "chain" in bullet.flags:
                self._chain(bullet, target)
        if "thorns" in target.flags and source is not None and target.stats.thorns > 0:
            if math.hypot(source.x - target.x, source.y - target.y) < 320:
                self.raw_damage(source, target.stats.thorns, "thorns")
        if "static" in target.flags and source is not None:
            if math.hypot(source.x - target.x, source.y - target.y) < 240:
                self.raw_damage(source, 7.0, "static")
        if target.hp <= 0:
            weapon = kind
            if bullet is not None:
                if "explosive" in bullet.flags:
                    weapon = "explosion"
                elif "chain" in bullet.flags:
                    weapon = "chain"
                elif bullet.kind in KILL_ICONS:
                    weapon = bullet.kind
            self._kill(target, source, weapon)
        return amount

    def heal(self, player: Player, amount: float) -> None:
        if amount <= 0 or not player.alive:
            return
        amount *= player.stats.healing
        room = player.max_hp - player.hp
        if room >= amount:
            player.hp += amount
        else:
            player.hp = player.max_hp
            if "overheal" in player.flags:
                player.shield = min(player.max_shield + 40,
                                    player.shield + (amount - max(0.0, room)))

    def _kill(self, target: Player, source: Player | None,
              weapon: str = "default") -> None:
        if "second_wind" in target.flags and not target.used_second_wind:
            target.used_second_wind = True
            target.hp = target.max_hp * 0.4
            target.shield = target.max_shield
            target.invuln = 0.6
            self.emit("revive", x=target.x, y=target.y, p=target.id)
            return
        target.hp = 0.0
        target.alive = False
        target.deaths += 1

        killer_id = source.id if source and source.id != target.id else ""
        killer_name = source.name if source and source.id != target.id else ""
        killer_team = source.team if source and source.id != target.id else -1
        icon = KILL_ICONS.get(weapon, KILL_ICONS["default"])

        # Assist credit: unique enemies who damaged the victim in the last 6 s.
        now = self.round_time
        helpers = dict.fromkeys(
            pid for pid, at in target.recent_attackers
            if now - at <= 6.0 and pid != killer_id
        )
        for pid in helpers:
            helper = self.players.get(pid)
            if helper is not None and helper.team != target.team:
                helper.assists += 1
        target.recent_attackers.clear()

        self.kill_feed.append({
            "id": self.new_id(),
            "k": killer_name,
            "v": target.name,
            "i": icon,
            "w": weapon,
            "kt": killer_team,
            "vt": target.team,
            "t": round(now, 2),
            "r": self.round_no,
        })
        self.kill_feed = self.kill_feed[-8:]
        self.emit("kill", x=target.x, y=target.y, p=target.id,
                  by=killer_id, w=weapon, i=icon,
                  k=killer_name, v=target.name)
        self.orbs.append(Orb(self.new_id(), target.x, target.y))
        if "revenge" in target.flags:
            self.emit("explosion", x=target.x, y=target.y, r=140, p=target.id)
            for enemy in self.enemies_of(target):
                if math.hypot(enemy.x - target.x, enemy.y - target.y) <= 140:
                    self.raw_damage(enemy, 35.0, "revenge", source=target)
        if source is not None and source.id != target.id:
            source.kills += 1
            if "heal_on_kill" in source.flags:
                self.heal(source, 18.0)
            if "team_heal" in source.flags:
                for mate in self.team_players(source.team):
                    if mate.id != source.id:
                        self.heal(mate, 12.0)

    # -- shooting ----------------------------------------------------------
    def _fire(self, player: Player, damage_mult: float = 1.0,
              kind: str = "normal") -> None:
        stats = player.stats
        count = max(1, int(stats.projectiles))
        for i in range(count):
            offset = (i - (count - 1) / 2.0) * stats.spread
            self._spawn_bullet(player, player.angle + offset,
                               damage_mult=damage_mult, kind=kind)
        if "echo" in player.flags and kind == "normal" and self.rng.random() < 0.30:
            player.echo_queue.append(0.12)
        self.emit("shot", x=player.x, y=player.y, a=round(player.angle, 3), p=player.id)

    def _spawn_bullet(self, player: Player, angle: float,
                      damage_mult: float = 1.0, kind: str = "normal",
                      x: float | None = None, y: float | None = None,
                      speed_mult: float = 1.0,
                      flags: set[str] | None = None,
                      bounce: int | None = None,
                      ttl: float | None = None) -> Bullet | None:
        if len(self.bullets) >= MAX_BULLETS:
            return None
        stats = player.stats
        crit = self.rng.random() < stats.crit_chance
        damage = stats.damage * damage_mult * (stats.crit_mult if crit else 1.0)
        vx = math.cos(angle) * stats.bullet_speed * speed_mult
        vy = math.sin(angle) * stats.bullet_speed * speed_mult
        lifetime = ttl if ttl is not None else BULLET_LIFETIME * stats.bullet_range
        bullet = Bullet(
            id=self.new_id(), owner=player.id, team=player.team,
            x=player.x if x is None else x,
            y=player.y if y is None else y,
            vx=vx, vy=vy, damage=damage,
            radius=BULLET_RADIUS * stats.bullet_size,
            ttl=lifetime, max_ttl=lifetime,
            pierce=stats.pierce, bounce=stats.bounce if bounce is None else bounce,
            crit=crit, burn=stats.burn, slow=stats.slow,
            poison=stats.poison_dot, knockback=stats.knockback,
            area=stats.area, lifesteal=stats.lifesteal,
            flags=set(player.flags) if flags is None else set(flags),
            kind=kind,
        )
        self.bullets.append(bullet)
        return bullet

    def _nearest_enemy(self, player: Player, max_distance: float = 1e9) -> Player | None:
        best: Player | None = None
        best_d = max_distance
        bullet_radius = BULLET_RADIUS * player.stats.bullet_size
        for enemy in self.enemies_of(player):
            d = math.hypot(enemy.x - player.x, enemy.y - player.y)
            if d < best_d and (self.world is None or
                               not self.world.line_blocked(
                                   player.x, player.y, enemy.x, enemy.y,
                                   radius=bullet_radius)):
                best, best_d = enemy, d
        return best

    def _crumble_wall(self, x: float, y: float, radius: float) -> bool:
        """A shot clips a solid ``wall_damaged`` cell: it becomes the
        passable ``wall_demolished`` texture and the bullet flies on.

        The hole lives for the round only — ``begin_fighting`` rebuilds the
        world from the map file, so every round starts with the walls back.
        """
        assert self.world is not None
        # same cell sweep as World.collides, so we break exactly the cell
        # the projectile actually touched
        min_cx = int((x - radius) // TILE_SIZE)
        max_cx = int((x + radius) // TILE_SIZE)
        min_cy = int((y - radius) // TILE_SIZE)
        max_cy = int((y + radius) // TILE_SIZE)
        for cy in range(min_cy, max_cy + 1):
            for cx in range(min_cx, max_cx + 1):
                if not self.world.in_bounds(cx, cy):
                    continue
                i = self.world.index(cx, cy)
                if self.world.overlays[i] != "wall_damaged":
                    continue
                if not self.world.cell_hit(cx, cy, x, y, radius):
                    continue
                self.world.overlays[i] = "wall_demolished"
                self.world.solid[i] = False
                self.emit("wall_break", cx=cx, cy=cy)
                return True
        return False

    def _step_bullets(self, dt: float) -> None:
        assert self.world is not None
        # Newly spawned bullets (split / explosions) go into a fresh list so
        # they are not processed twice in the same tick.
        current = self.bullets
        self.bullets = []
        remaining: list[Bullet] = []
        for bullet in current:
            bullet.ttl -= dt
            if bullet.ttl <= 0:
                continue
            if "boomerang" in bullet.flags and not bullet.boomerang_done \
                    and bullet.ttl <= bullet.max_ttl * 0.5:
                bullet.vx, bullet.vy = -bullet.vx, -bullet.vy
                bullet.hit_ids.clear()
                bullet.boomerang_done = True
            if "homing" in bullet.flags:
                owner = self.players.get(bullet.owner)
                if owner is not None:
                    target = self._nearest_enemy_from(bullet.x, bullet.y, owner, 420)
                    if target is not None:
                        dx, dy = _unit(target.x - bullet.x, target.y - bullet.y)
                        speed = math.hypot(bullet.vx, bullet.vy)
                        blend = min(1.0, 3.4 * dt)
                        vx, vy = _unit(bullet.vx + dx * speed * blend,
                                       bullet.vy + dy * speed * blend)
                        bullet.vx, bullet.vy = vx * speed, vy * speed
            nx = bullet.x + bullet.vx * dt
            ny = bullet.y + bullet.vy * dt

            # Pixel walls are thin bands — sample the whole flight path so a
            # fast shot cannot jump over one in a single tick.  A damaged
            # wall crumbles on contact and the shot flies through the hole.
            impact: tuple[float, float] | None = None
            travel = math.hypot(nx - bullet.x, ny - bullet.y)
            steps = 1 if travel <= 16.0 else math.ceil(travel / 16.0)
            for step in range(1, steps + 1):
                px = bullet.x + (nx - bullet.x) * step / steps
                py = bullet.y + (ny - bullet.y) * step / steps
                if not self.world.collides(px, py, bullet.radius):
                    continue
                if self._crumble_wall(px, py, bullet.radius):
                    continue          # hole punched — keep flying
                impact = (px, py)
                break
            if impact is not None:
                nx, ny = impact
                if bullet.bounce > 0:
                    bullet.bounce -= 1
                    if self.world.collides(nx + bullet.vx * dt, ny,
                                           bullet.radius):
                        bullet.vx = -bullet.vx
                    if self.world.collides(nx, ny + bullet.vy * dt,
                                           bullet.radius):
                        bullet.vy = -bullet.vy
                    self.emit("ricochet", x=bullet.x, y=bullet.y)
                    remaining.append(bullet)
                    continue
                if "split" in bullet.flags and not bullet.split_done:
                    bullet.split_done = True
                    base = math.atan2(bullet.vy, bullet.vx)
                    for delta in (-0.45, 0.45):
                        child = self._spawn_bullet(
                            self.players[bullet.owner], base + delta,
                            damage_mult=0.55, kind="split",
                            x=nx, y=ny,
                            flags=bullet.flags - {"split"},
                            bounce=0, ttl=bullet.ttl * 0.7,
                        ) if bullet.owner in self.players else None
                        if child:
                            child.flags.discard("split")
                            child.split_done = True
                            child.damage = bullet.damage * 0.55
                    self.emit("split", x=nx, y=ny)
                    continue
                self.emit("wall_hit", x=nx, y=ny)
                continue
            bullet.x, bullet.y = nx, ny

            # players
            consumed = False
            for player in self.players.values():
                if not player.alive or player.id in bullet.hit_ids:
                    continue
                if player.id == bullet.owner or (player.team == bullet.team
                                                 and not self.settings.friendly_fire):
                    continue
                if math.hypot(player.x - bullet.x, player.y - bullet.y) \
                        > PLAYER_RADIUS + bullet.radius:
                    continue
                bullet.hit_ids.add(player.id)
                source = self.players.get(bullet.owner)
                self.damage(player, bullet.damage, source, kind="bullet",
                            crit=bullet.crit, bullet=bullet)
                if bullet.pierce > 0:
                    bullet.pierce -= 1
                else:
                    consumed = True
                    break
            if not consumed:
                remaining.append(bullet)
        self.bullets = remaining + self.bullets

    def _nearest_enemy_from(self, x: float, y: float, owner: Player,
                            max_distance: float) -> Player | None:
        best, best_d = None, max_distance
        for enemy in self.enemies_of(owner):
            d = math.hypot(enemy.x - x, enemy.y - y)
            if d < best_d:
                best, best_d = enemy, d
        return best

    def _explode(self, bullet: Bullet, hit: Player) -> None:
        radius = 80 * bullet.area
        source = self.players.get(bullet.owner)
        for enemy in self.players.values():
            if enemy.id == hit.id or not enemy.alive or enemy.id == bullet.owner:
                continue
            if enemy.team == bullet.team and not self.settings.friendly_fire:
                continue
            if math.hypot(enemy.x - bullet.x, enemy.y - bullet.y) <= radius:
                self.damage(enemy, bullet.damage * 0.55, source, kind="explosion")
        self.emit("explosion", x=bullet.x, y=bullet.y, r=radius)

    def _chain(self, bullet: Bullet, hit: Player) -> None:
        source = self.players.get(bullet.owner)
        best, best_d = None, 240.0
        for enemy in self.players.values():
            if enemy.id in (hit.id, bullet.owner) or not enemy.alive:
                continue
            if enemy.team == bullet.team and not self.settings.friendly_fire:
                continue
            d = math.hypot(enemy.x - hit.x, enemy.y - hit.y)
            if d < best_d:
                best, best_d = enemy, d
        if best is not None:
            self.damage(best, 8.0, source, kind="chain")
            self.emit("chain", x1=hit.x, y1=hit.y, x2=best.x, y2=best.y)

    def _step_mines(self, dt: float) -> None:
        remaining: list[Mine] = []
        for mine in self.mines:
            mine.ttl -= dt
            mine.arm -= dt
            if mine.ttl <= 0:
                continue
            triggered = mine.arm <= 0 and any(
                p.alive and p.team != mine.team
                and math.hypot(p.x - mine.x, p.y - mine.y) < 46
                for p in self.players.values()
            )
            if triggered:
                source = self.players.get(mine.owner)
                for enemy in self.players.values():
                    if enemy.alive and enemy.team != mine.team \
                            and math.hypot(enemy.x - mine.x, enemy.y - mine.y) <= mine.radius:
                        self.damage(enemy, mine.damage, source, kind="mine")
                self.emit("explosion", x=mine.x, y=mine.y, r=mine.radius)
            else:
                remaining.append(mine)
        self.mines = remaining

    def _step_orbs(self, dt: float) -> None:
        remaining: list[Orb] = []
        for orb in self.orbs:
            orb.ttl -= dt
            if orb.ttl <= 0:
                continue
            taker = next((p for p in self.players.values()
                          if p.alive and math.hypot(p.x - orb.x, p.y - orb.y)
                          < PICKUP_RADIUS + p.stats.pickup_radius * 0.35), None)
            if taker is not None:
                self.heal(taker, orb.amount)
                self.emit("orb", x=orb.x, y=orb.y, p=taker.id)
            else:
                remaining.append(orb)
        self.orbs = remaining

    # -- snapshots ---------------------------------------------------------
    def snapshot(self) -> dict[str, Any]:
        """Compact dynamic state.  Static map data is sent separately."""
        # Only a live fight carries combat state.  Draft / round-end / game-over
        # snapshots report everyone at full health with no round timer and no
        # dead zone — so nobody is told they "lost on health" while an upgrade
        # screen is up (the real numbers live in ``res``).
        live = self.phase == "fighting"
        return {
            "p": self.phase,
            "pt": round(self.phase_time, 2),
            "r": self.round_no,
            "t": round(self.round_time, 2) if live else 0.0,
            "rt": self.settings.round_time,
            "sc": list(self.scores),
            "pl": [
                {
                    "i": p.id, "n": p.name, "tm": p.team, "sl": p.slot,
                    "x": round(p.x, 1), "y": round(p.y, 1),
                    "a": round(p.angle, 2),
                    "h": round(max(0.0, p.hp if live else p.max_hp), 1),
                    "mh": round(p.max_hp, 1), "s": round(p.shield, 1),
                    "al": 1 if (p.alive or not live) else 0, "k": p.kills,
                    "d": p.deaths, "as": p.assists,
                    "dd": round(p.damage_dealt, 1),
                    "bt": 1 if p.is_bot else 0,
                    "dc": round(p.dash_cd, 2), "dm": round(p.dash_cd / max(0.1, p.stats.dash_cd), 2),
                    "f": sorted(p.flags), "cn": 1 if p.connected else 0,
                }
                for p in self.players.values()
            ],
            "b": [
                [b.id, round(b.x, 1), round(b.y, 1), round(b.vx, 1), round(b.vy, 1),
                 b.team, round(b.radius, 1), b.kind, 1 if b.crit else 0]
                for b in self.bullets
            ],
            "m": [[m.id, round(m.x, 1), round(m.y, 1), round(m.ttl, 1)] for m in self.mines],
            "o": [[o.id, round(o.x, 1), round(o.y, 1), round(o.ttl, 1)] for o in self.orbs],
            "kf": list(self.kill_feed[-6:]),
            "z": (self.zone.snapshot(self.round_time)
                  if self.zone and live else {}),
            "res": self.round_result,
            "mw": self.match_winner,
        }

    def draft_state(self, pid: str) -> dict[str, Any]:
        return {
            "round": self.round_no,
            "cards": self.offers.get(pid, []),
            "done": self.picks_done.get(pid, 0),
            "total": self.picks_total.get(pid, 0),
            "remaining": round(max(0.0, self.settings.draft_time - self.phase_time), 1),
            "build": dict(self.players[pid].build) if pid in self.players else {},
            "flags": sorted(self.players[pid].flags) if pid in self.players else [],
            "solo": self.team_size(pid) == 1 and self.settings.solo_bonus
                    and self.round_no % 2 == 0,
        }

    def full_state(self, pid: str) -> dict[str, Any]:
        """Everything a reconnecting client needs in one message."""
        return {
            "snapshot": self.snapshot(),
            "map": self.world.to_dict() if self.world else None,
            "draft": self.draft_state(pid) if self.phase == "draft" else None,
            "seed": self.match_seed,
            "settings": self.settings.to_dict(),
            "phase": self.phase,
            "spectating": pid not in self.players,
        }
