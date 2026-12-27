"""Wire protocol: event names, address parsing and payload helpers.

Snapshots use short keys on purpose (4 players + up to a few hundred bullets
at 15 Hz).  Anything static (the map) is sent once per round, everything else
is dynamic.  See ``docs/PROTOCOL.md`` in the README for the full table.
"""

from __future__ import annotations

import re
from typing import Any

from ..constants import DEFAULT_PORT, ROOM_CODE_LENGTH, VERSION


class Ev:
    # session
    AUTH = "auth"
    WELCOME = "welcome"
    PING = "ping"
    PONG = "pong"
    # lobby
    ROOM_LIST = "room:list"
    ROOM_CREATE = "room:create"
    ROOM_JOIN = "room:join"
    ROOM_LEAVE = "room:leave"
    ROOM_STATE = "room:state"
    ROOM_SETTINGS = "room:settings"
    ROOM_TEAM = "room:team"
    ROOM_READY = "room:ready"
    ROOM_START = "room:start"
    ROOM_LOBBY = "room:lobby"
    ROOM_SPECTATE = "room:spectate"
    ROOM_ERROR = "room:error"
    # game
    GAME_INPUT = "game:input"
    GAME_SNAPSHOT = "game:snapshot"
    GAME_EVENT = "game:event"
    GAME_PICK = "game:pick"
    GAME_DRAFT = "game:draft"
    GAME_MAP = "game:map"
    GAME_FULL_STATE = "game:full_state"
    GAME_PHASE = "game:phase"
    GAME_REMATCH = "game:rematch"
    NOTIFY = "notify"


ADDRESS_RE = re.compile(
    r"^(?:(?:http|https|ws|wss)://)?"
    r"(?P<host>\[[0-9A-Fa-f:]+\]|[A-Za-z0-9._\-]+)"
    r"(?::(?P<port>\d{1,5}))?"
    r"(?:/(?P<code>[A-Za-z0-9]{3,8}))?/?$"
)
CODE_RE = re.compile(rf"^[A-Z0-9]{{{ROOM_CODE_LENGTH}}}$")


def normalize_room_code(raw: Any) -> str:
    return str(raw or "").strip().upper().replace(" ", "")[:ROOM_CODE_LENGTH]


def parse_address(text: str, default_port: int = DEFAULT_PORT) -> tuple[str, int, str]:
    """Parse ``host``, ``host:port``, ``http://host:port/CODE`` or ``CODE@host``.

    Returns ``(host, port, room_code)``.  Raises :class:`ValueError` for junk.
    """
    text = (text or "").strip()
    if not text:
        raise ValueError("empty address")
    code = ""
    if "@" in text and "/" not in text:
        maybe_code, text = text.split("@", 1)
        if CODE_RE.match(maybe_code.upper()):
            code = maybe_code.upper()
    match = ADDRESS_RE.match(text)
    if not match:
        raise ValueError(f"cannot parse address: {text!r}")
    host = match.group("host")
    port = int(match.group("port") or default_port)
    if not 1 <= port <= 65535:
        raise ValueError("port out of range")
    code = code or normalize_room_code(match.group("code"))
    if host.lower() in ("localhost",):
        host = "127.0.0.1"
    return host, port, code


def build_url(host: str, port: int = DEFAULT_PORT) -> str:
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    return f"http://{host}:{port}"


def invite_url(host: str, port: int, code: str) -> str:
    return f"{build_url(host, port)}/{code}"


def local_ip() -> str:
    """Best-effort LAN address of this machine (for invite links)."""
    import socket

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("10.255.255.255", 1))
        return str(sock.getsockname()[0])
    except OSError:
        try:
            return socket.gethostbyname(socket.gethostname())
        except OSError:
            return "127.0.0.1"
    finally:
        sock.close()


def server_info(name: str, rooms: int, players: int, port: int) -> dict[str, Any]:
    return {
        "app": "massacre-rush",
        "version": VERSION,
        "name": name,
        "port": port,
        "rooms": rooms,
        "players": players,
    }


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return number if number == number and abs(number) != float("inf") else default


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(float(value))  # int("3")/int(3.9) ok, int("x") raises
    except (TypeError, ValueError, OverflowError):
        return default


def decode_snapshot(raw: dict[str, Any]) -> dict[str, Any]:
    """Validate a snapshot payload from the network (untrusted data)."""
    if not isinstance(raw, dict):
        return {}
    scores_raw = raw.get("sc")
    if not isinstance(scores_raw, (list, tuple)):
        scores_raw = [0, 0]
    scores = [_safe_int(v) for v in list(scores_raw)[:2]]
    while len(scores) < 2:
        scores.append(0)
    zone = raw.get("z") if isinstance(raw.get("z"), dict) else {}
    if zone:
        # The HUD/renderer float()-cast these; junk must not crash a frame.
        zone = dict(zone)
        for key in ("x", "y", "r", "tx", "ty", "tr", "t0", "next"):
            if key in zone:
                zone[key] = _safe_float(zone[key])
    result: dict[str, Any] = {
        "p": str(raw.get("p", "lobby")),
        "pt": _safe_float(raw.get("pt", 0), 0.0),
        "r": _safe_int(raw.get("r", 1), 1) or 1,
        "t": _safe_float(raw.get("t", 0), 0.0),
        "rt": _safe_float(raw.get("rt", 300), 300.0) or 300.0,
        "sc": scores,
        "pl": [], "b": [], "m": [], "o": [], "kf": [],
        "z": zone,
        "res": raw.get("res") if isinstance(raw.get("res"), dict) else None,
        "mw": raw.get("mw"),
    }
    def entries(key: str) -> list[Any]:
        value = raw.get(key)
        return list(value) if isinstance(value, (list, tuple)) else []

    # Player/bullet fields are float()-cast all over the renderer and HUD;
    # coercing the known numeric ones here, at the trust boundary, keeps a
    # junk value from crashing the frame loop.  Unknown keys pass through.
    for player in entries("pl"):
        if isinstance(player, dict):
            clean = dict(player)
            for key in ("x", "y", "a", "h", "mh", "s", "dd", "dc", "dm"):
                if key in clean:
                    clean[key] = _safe_float(clean[key])
            result["pl"].append(clean)
    for entry in entries("kf"):
        if isinstance(entry, dict):
            clean = dict(entry)
            if "t" in clean:
                clean["t"] = _safe_float(clean["t"])
            result["kf"].append(clean)
    for key in ("b", "m", "o"):
        for item in entries(key):
            if isinstance(item, list):
                clean = list(item)
                if clean and isinstance(clean[0], (list, dict)):
                    clean[0] = 0  # ids double as dict keys when interpolating
                float_indexes = (1, 2, 3, 4, 6) if key == "b" else (1, 2, 3)
                for index in float_indexes:
                    if len(clean) > index:
                        clean[index] = _safe_float(clean[index])
                result[key].append(clean)
    return result
