"""Shared constants, tunables and the serialisable match settings.

Everything time-related is expressed in **seconds** and everything spatial in
**pixels** unless stated otherwise.  The values that define the dead zone are
the ones from the game design brief (1:45 / 2:00 / 3:50 / 5:00) and are kept
in one place so tests, the server and the HUD always agree.
"""

from __future__ import annotations

import math
import random
from dataclasses import asdict, dataclass
from typing import Any

APP_ID = "massacre-rush"
APP_NAME = "MASSACRE RUSH"
VERSION = "1.0.0"

# ---------------------------------------------------------------------------
# Simulation
# ---------------------------------------------------------------------------
TICK_RATE = 30                    # authoritative server ticks per second
DT = 1.0 / TICK_RATE
SNAPSHOT_RATE = 15               # network snapshots per second
INPUT_SEND_RATE = 30
MAX_BULLETS = 400
MAX_PARTICLES = 300

TILE_SIZE = 64
WORLD_COLS = 30
WORLD_ROWS = 20
WORLD_W = WORLD_COLS * TILE_SIZE     # 1920
WORLD_H = WORLD_ROWS * TILE_SIZE     # 1280

PLAYER_RADIUS = 19
BULLET_RADIUS = 6
PICKUP_RADIUS = 14

TEAM_A = 0
TEAM_B = 1
TEAM_NAMES = ("ALPHA", "BRAVO")
TEAM_COLORS = ((80, 220, 255), (255, 120, 90))
TEAM_DARK = ((20, 80, 100), (110, 40, 30))
PLAYER_COLORS = ((110, 235, 150), (245, 225, 105), (245, 115, 110), (190, 135, 245))

MODES: dict[str, tuple[int, int]] = {
    "1v1": (1, 1),
    "1v2": (1, 2),
    "2v2": (2, 2),
}
MODE_ORDER = ("1v1", "1v2", "2v2")

# Extra content beyond the original brief ---------------------------------
BOT_DIFFICULTIES = ("easy", "normal", "hard")
BOT_SKILL = {"easy": 0.62, "normal": 0.84, "hard": 1.05}
MAX_SPECTATORS = 8

# Kill-feed icon for every damage source.  All names exist in the vendored
# Lucide SVG/PNG icon cache.
KILL_ICONS = {
    "bullet": "crosshair",
    "drone": "orbit",
    "echo": "sparkles",
    "split": "swords",
    "explosion": "bomb",
    "mine": "bomb",
    "blast": "wind",
    "chain": "zap",
    "burn": "flame",
    "poison": "bug",
    "aura": "sparkles",
    "zone": "skull",
    "thorns": "shield",
    "static": "zap",
    "revenge": "skull",
    "orb": "heart",
    "dash": "footprints",
    "melee": "hammer",
    "trap": "circle-alert",
    "default": "swords",
}

# ---------------------------------------------------------------------------
# Round / draft timing
# ---------------------------------------------------------------------------
DEFAULT_ROUND_TIME = 300.0        # 5:00 -> health comparison decides the round
MIN_ROUND_TIME = 120.0
MAX_ROUND_TIME = 600.0
DRAFT_TIME = 30.0                 # seconds to pick an upgrade
ROUND_BREAK_TIME = 6.0            # result screen between rounds
UPGRADE_CHOICES = 3               # cards shown per pick
MIN_UPGRADE_CHOICES = 2
MAX_UPGRADE_CHOICES = 5

# A solo player (a team of one, e.g. the lone player in 1v2) gets one extra
# draft pick on every second round: round 1 -> 1, round 2 -> 2, round 3 -> 1...
SOLO_BONUS_EVERY = 2

# ---------------------------------------------------------------------------
# Dead zone ("deadly flood"): a growing circle of damage centred on a random
# point.  It appears at 1:45, touches the walls at ~2:00 and covers the whole
# arena at ~3:50.  Damage escalates 2 -> 5 -> 10 -> 25 HP/second.
# ---------------------------------------------------------------------------
ZONE_START = 105.0                # 1:45
ZONE_WALL_TIME = 120.0            # 2:00
ZONE_FULL_TIME = 230.0            # 3:50
ZONE_DAMAGE_STAGES: tuple[tuple[float, float], ...] = (
    (105.0, 2.0),
    (150.0, 5.0),
    (195.0, 10.0),
    (240.0, 25.0),
)
ZONE_DAMAGE_LABELS = ("2", "5", "10", "25")

# ---------------------------------------------------------------------------
# Networking
# ---------------------------------------------------------------------------
DEFAULT_PORT = 8765
DISCOVERY_PORT = 45454
DISCOVERY_MAGIC = "massacre-rush-discover-v1"
BEACON_MAGIC = "massacre-rush-beacon-v1"
RECONNECT_GRACE = 180.0           # how long a disconnected slot is reserved
ROOM_CODE_LENGTH = 5
MAX_ROOMS = 64
MAX_NAME_LENGTH = 18

EVENTS = (
    "auth", "welcome", "room:list", "room:create", "room:join", "room:leave",
    "room:state", "room:settings", "room:team", "room:ready", "room:start",
    "room:lobby", "room:spectate", "room:error", "game:input", "game:snapshot",
    "game:event", "game:pick", "game:draft", "game:phase", "game:rematch",
    "ping", "pong",
)

PHASES = ("lobby", "draft", "fighting", "round_end", "game_over")


def _clamp(value: Any, low: float, high: float, default: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    if not math.isfinite(number):
        return default
    return max(low, min(high, number))


MAP_MODES = ("fixed", "random", "custom", "file")


def seed_from_text(text: str) -> int:
    """Stable 31-bit seed from arbitrary text (letters are fine).

    FNV-1a — deterministic across runs and platforms, unlike ``hash()``.
    """
    h = 2166136261
    for ch in str(text):
        h = ((h ^ ord(ch)) * 16777619) & 0xFFFFFFFF
    return h & 0x7FFFFFFF


@dataclass
class GameSettings:
    """Host-controlled settings for one match.  Safely round-trips over JSON."""

    mode: str = "1v1"
    rounds: int = 5                    # number of rounds in a match
    round_time: float = DEFAULT_ROUND_TIME
    upgrade_choices: int = UPGRADE_CHOICES
    zone_enabled: bool = True
    zone_start: float = ZONE_START     # seconds before the zone appears
    zone_speed: float = 1.0            # <1 slower, >1 faster
    friendly_fire: bool = False
    solo_bonus: bool = True
    draft_time: float = DRAFT_TIME
    map_mode: str = "fixed"            # "fixed" | "random" | "custom" | "file"
    map_seed: str = ""                 # custom seed text (letters fine)
    map_name: str = ""                 # custom map file name ("file" mode)
    private: bool = False
    room_name: str = ""
    training: bool = False             # fill empty slots with server-side bots
    bot_difficulty: str = "normal"
    # Training only: which side the human host plays on (0 = ALPHA, 1 =
    # BRAVO).  Ignored for normal rooms, where the host starts on ALPHA
    # and may still switch teams in the lobby.
    player_team: int = 0

    @property
    def team_sizes(self) -> tuple[int, int]:
        return MODES.get(self.mode, MODES["1v1"])

    @property
    def max_players(self) -> int:
        return sum(self.team_sizes)

    def resolve_match_seed(self) -> int:
        """The seed driving map generation for the whole match.

        * ``fixed``  — 0: the bundled official map (seed ignored);
        * ``file``   — 0: a map file loaded from disk (seed ignored);
        * ``custom`` — stable hash of the host's seed text (letters fine);
        * ``random`` — fresh random seed every match.
        """
        if self.map_mode in ("fixed", "file"):
            return 0
        if self.map_mode == "custom" and self.map_seed.strip():
            return seed_from_text(self.map_seed.strip())
        return random.randrange(1, 2**31 - 1)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> "GameSettings":
        # Settings arrive over the wire and from config files: anything that
        # is not a JSON object is junk and simply means "all defaults".
        if not isinstance(raw, dict):
            raw = {}
        mode = raw.get("mode", "1v1")
        if mode not in MODES:
            mode = "1v1"
        return cls(
            mode=mode,
            rounds=int(_clamp(raw.get("rounds", 5), 1, 21, 5)),
            round_time=_clamp(raw.get("round_time", DEFAULT_ROUND_TIME),
                              MIN_ROUND_TIME, MAX_ROUND_TIME, DEFAULT_ROUND_TIME),
            upgrade_choices=int(_clamp(raw.get("upgrade_choices", UPGRADE_CHOICES),
                                       MIN_UPGRADE_CHOICES, MAX_UPGRADE_CHOICES,
                                       UPGRADE_CHOICES)),
            zone_enabled=bool(raw.get("zone_enabled", True)),
            zone_start=_clamp(raw.get("zone_start", ZONE_START), 15.0, 240.0, ZONE_START),
            zone_speed=_clamp(raw.get("zone_speed", 1.0), 0.25, 4.0, 1.0),
            friendly_fire=bool(raw.get("friendly_fire", False)),
            solo_bonus=bool(raw.get("solo_bonus", True)),
            draft_time=_clamp(raw.get("draft_time", DRAFT_TIME), 5.0, 120.0, DRAFT_TIME),
            map_mode=(str(raw.get("map_mode", "fixed")).lower()
                      if str(raw.get("map_mode", "fixed")).lower() in MAP_MODES
                      else "fixed"),
            map_seed=str(raw.get("map_seed", ""))[:32],
            map_name=str(raw.get("map_name", ""))[:48],
            private=bool(raw.get("private", False)),
            room_name=str(raw.get("room_name", ""))[:40],
            training=bool(raw.get("training", False)),
            bot_difficulty=(str(raw.get("bot_difficulty", "normal")).lower()
                            if str(raw.get("bot_difficulty", "normal")).lower()
                            in BOT_DIFFICULTIES else "normal"),
            player_team=(raw.get("player_team", 0)
                         if raw.get("player_team", 0) in (TEAM_A, TEAM_B)
                         and not isinstance(raw.get("player_team", 0), bool)
                         else TEAM_A),
        )

    def sanitized_update(self, changes: dict[str, Any]) -> "GameSettings":
        """Return new settings with only *known* keys changed (validated)."""
        merged = self.to_dict()
        for key, value in (changes or {}).items():
            if key in merged:
                merged[key] = value
        return GameSettings.from_dict(merged)

    def zone_timeline(self) -> tuple[float, float, float]:
        """Scaled (start, wall, full) times for the configured round length."""
        scale = self.round_time / DEFAULT_ROUND_TIME
        start = self.zone_start * scale / max(0.25, self.zone_speed)
        wall = start + (ZONE_WALL_TIME - ZONE_START) * scale / max(0.25, self.zone_speed)
        full = start + (ZONE_FULL_TIME - ZONE_START) * scale / max(0.25, self.zone_speed)
        return start, wall, full

    def damage_stages(self) -> tuple[tuple[float, float], ...]:
        scale = self.round_time / DEFAULT_ROUND_TIME
        start, _, _ = self.zone_timeline()
        origin = ZONE_DAMAGE_STAGES[0][0]
        return tuple(
            (start + (t - origin) * scale / max(0.25, self.zone_speed), dps)
            for t, dps in ZONE_DAMAGE_STAGES
        )


@dataclass
class PlayerStats:
    """All numeric modifiers a player can accumulate through upgrades."""

    max_hp: float = 100.0
    speed: float = 215.0
    damage: float = 12.0
    fire_rate: float = 3.6          # shots per second
    bullet_speed: float = 620.0
    bullet_size: float = 1.0
    bullet_range: float = 1.0       # multiplier on base lifetime
    projectiles: int = 1
    spread: float = 0.075           # radians between extra projectiles
    pierce: int = 0
    bounce: int = 0
    crit_chance: float = 0.05
    crit_mult: float = 1.8
    lifesteal: float = 0.0
    armor: float = 0.0              # flat damage reduction
    dodge: float = 0.0              # 0..0.75
    regen: float = 0.0              # hp per second
    dash_cd: float = 3.2
    dash_power: float = 390.0
    thorns: float = 0.0
    knockback: float = 0.0
    shield: float = 0.0             # regenerating overshield
    shield_regen: float = 0.0
    area: float = 1.0               # explosion / aura radius multiplier
    burn: float = 0.0               # burning damage per second on hit
    poison_dot: float = 0.0         # poison damage per second on hit
    slow: float = 0.0               # slow factor applied on hit
    luck: float = 0.0               # biases rare upgrades
    pickup_radius: float = 70.0
    damage_taken: float = 1.0       # multiplier (<1 = tanky)
    healing: float = 1.0
    extra_picks: int = 0            # extra upgrade cards per round
    zone_resist: float = 0.0        # 0..0.9 dead-zone damage resistance
    combo: float = 0.0              # bonus damage per consecutive hit

    def copy(self) -> "PlayerStats":
        return PlayerStats(**self.__dict__)

    def clamp(self) -> None:
        """Keep the derived values inside playable limits."""
        self.max_hp = max(20.0, min(600.0, self.max_hp))
        self.speed = max(80.0, min(520.0, self.speed))
        self.damage = max(1.0, min(200.0, self.damage))
        self.fire_rate = max(0.4, min(18.0, self.fire_rate))
        self.bullet_speed = max(200.0, min(1600.0, self.bullet_speed))
        self.bullet_size = max(0.4, min(4.0, self.bullet_size))
        self.projectiles = max(1, min(12, int(self.projectiles)))
        self.pierce = max(0, min(8, int(self.pierce)))
        self.bounce = max(0, min(6, int(self.bounce)))
        self.crit_chance = max(0.0, min(0.95, self.crit_chance))
        self.dodge = max(0.0, min(0.75, self.dodge))
        self.armor = max(0.0, min(18.0, self.armor))
        self.dash_cd = max(0.5, min(8.0, self.dash_cd))
        self.damage_taken = max(0.2, min(3.0, self.damage_taken))
        self.zone_resist = max(0.0, min(0.9, self.zone_resist))
        self.extra_picks = max(0, min(4, int(self.extra_picks)))
        self.luck = max(0.0, min(5.0, self.luck))


@dataclass
class InputState:
    """One client input sample.  Small enough to send 30 times a second."""

    mx: float = 0.0
    my: float = 0.0
    ax: float = 1.0                 # aim direction (unit-ish)
    ay: float = 0.0
    shoot: bool = False
    dash: bool = False
    seq: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "m": [round(self.mx, 3), round(self.my, 3)],
            "a": [round(self.ax, 3), round(self.ay, 3)],
            "f": 1 if self.shoot else 0,
            "d": 1 if self.dash else 0,
            "s": self.seq,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> "InputState":
        # Input arrives 30x/second from untrusted clients: never raise on
        # junk (a list/string/None payload, non-numeric components, NaN or
        # infinities), just fall back to a neutral sample.
        if not isinstance(raw, dict):
            return cls()

        def component(value: Any, default: float) -> float:
            try:
                number = float(value)
            except (TypeError, ValueError, OverflowError):
                return default
            return number if math.isfinite(number) else default

        def pair(key: str, default: tuple[float, float]) -> tuple[float, float]:
            seq = raw.get(key)
            if not isinstance(seq, (list, tuple)) or len(seq) < 2:
                return default
            return (component(seq[0], default[0]),
                    component(seq[1], default[1]))

        mx, my = pair("m", (0.0, 0.0))
        ax, ay = pair("a", (1.0, 0.0))
        mag = max(1e-6, (mx * mx + my * my) ** 0.5)
        if mag > 1.0:
            mx, my = mx / mag, my / mag
        try:
            seq = int(raw.get("s", 0) or 0)
        except (TypeError, ValueError, OverflowError):
            seq = 0
        return cls(mx=mx, my=my, ax=ax, ay=ay,
                   shoot=bool(raw.get("f")), dash=bool(raw.get("d")),
                   seq=seq)
