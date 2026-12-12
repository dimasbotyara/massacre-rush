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


def decode_snapshot(raw: dict[str, Any]) -> dict[str, Any]:
    """Validate a snapshot payload from the network (untrusted data)."""
    if not isinstance(raw, dict):
        return {}
    result: dict[str, Any] = {
        "p": str(raw.get("p", "lobby")),
        "pt": float(raw.get("pt", 0) or 0),
        "r": int(raw.get("r", 1) or 1),
        "t": float(raw.get("t", 0) or 0),
        "rt": float(raw.get("rt", 300) or 300),
        "sc": [int(v) for v in (raw.get("sc") or [0, 0])[:2]],
        "pl": [], "b": [], "m": [], "o": [], "kf": [],
        "z": raw.get("z") if isinstance(raw.get("z"), dict) else {},
        "res": raw.get("res") if isinstance(raw.get("res"), dict) else None,
        "mw": raw.get("mw"),
    }
    for player in raw.get("pl") or []:
        if isinstance(player, dict):
            result["pl"].append(player)
    for entry in raw.get("kf") or []:
        if isinstance(entry, dict):
            result["kf"].append(entry)
    for key in ("b", "m", "o"):
        for item in raw.get(key) or []:
            if isinstance(item, list):
                result[key].append(item)
    return result
