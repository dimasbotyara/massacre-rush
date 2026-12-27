"""Authoritative Socket.IO game server (aiohttp).

Features
--------
* Lobby system with room codes, teams, ready checks and host-only settings.
* 1v1 / 1v2 / 2v2, configurable rounds, round length, cards, dead zone, etc.
* Authoritative 30 Hz simulation, 15 Hz compact snapshots, event batches.
* Reconnect tokens: a dropped player keeps their slot, build and team for
  ``RECONNECT_GRACE`` seconds and receives a full state on return.
* LAN auto-discovery via UDP beacons (see :mod:`network.discovery`).
* Small HTTP status page + JSON API for debugging / headless clients.

Can be run standalone (``python -m massacre_rush server``) or embedded in the
game process with :func:`start_server_thread` ("Host a game" in the menu).
"""

from __future__ import annotations

import asyncio
import secrets
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

import socketio
from aiohttp import web

from ..constants import (
    DEFAULT_PORT,
    MAX_NAME_LENGTH,
    MAX_ROOMS,
    MAX_SPECTATORS,
    RECONNECT_GRACE,
    ROOM_CODE_LENGTH,
    SNAPSHOT_RATE,
    TEAM_A,
    TEAM_B,
    TICK_RATE,
    VERSION,
    GameSettings,
    InputState,
)
from ..simulation import Simulation
from .discovery import DiscoveryBeacon
from .protocol import Ev, normalize_room_code, server_info

CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _clean_name(raw: Any) -> str:
    return str(raw or "Player").strip()[:MAX_NAME_LENGTH] or "Player"


def _as_dict(data: Any) -> dict[str, Any]:
    """Socket payloads are untrusted JSON: a client sending a list/string
    where an object belongs must not crash the handler, it just means
    "no fields"."""
    return data if isinstance(data, dict) else {}


@dataclass
class Member:
    id: str
    name: str
    team: int
    slot: int
    token: str
    sid: str | None = None
    ready: bool = False
    connected: bool = True
    disconnected_at: float = 0.0
    is_host: bool = False
    is_bot: bool = False
    is_spectator: bool = False
    joined_at: float = field(default_factory=time.monotonic)

    def public(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "team": self.team,
            "slot": self.slot,
            "ready": self.ready,
            "connected": self.connected,
            "host": self.is_host,
            "bot": self.is_bot,
            "spectator": self.is_spectator,
        }


@dataclass
class Session:
    sid: str
    client_id: str
    name: str
    token: str = ""
    room: str = ""
    pid: str = ""
    authed: bool = False


class Room:
    def __init__(self, code: str, settings: GameSettings, host: Member,
                 server_name: str, port: int) -> None:
        self.code = code
        self.settings = settings
        self.members: dict[str, Member] = {host.id: host}
        self.host_id = host.id
        self.phase = "lobby"
        self.sim: Simulation | None = None
        self.server_name = server_name
        self.port = port
        self.created_at = time.monotonic()
        self.last_active = time.monotonic()
        self.empty_since: float | None = None

    # -- members -----------------------------------------------------------
    def capacity(self, team: int) -> int:
        sizes = self.settings.team_sizes
        return sizes[team] if team in (TEAM_A, TEAM_B) else 0

    def players(self) -> list[Member]:
        """Real participants (humans + bots); spectators never take a slot."""
        return [m for m in self.members.values() if not m.is_spectator]

    def spectators(self) -> list[Member]:
        return [m for m in self.members.values() if m.is_spectator]

    def slots(self, team: int) -> list[Member | None]:
        return [next((m for m in self.players()
                      if m.team == team and m.slot == slot), None)
                for slot in range(self.capacity(team))]

    def free_slot(self) -> tuple[int, int] | None:
        for team in (TEAM_A, TEAM_B):
            for slot, member in enumerate(self.slots(team)):
                if member is None:
                    return team, slot
        return None

    def auto_assign(self) -> tuple[int, int]:
        """Pick the team with more free space (keeps 1v2 balanced)."""
        free_a = self.slots(TEAM_A).count(None)
        free_b = self.slots(TEAM_B).count(None)
        if free_a == 0 and free_b == 0:
            return TEAM_A, 0
        team = TEAM_A if free_a > free_b else TEAM_B if free_b > free_a else \
            (TEAM_A if sum(1 for m in self.players() if m.team == TEAM_A)
             <= sum(1 for m in self.players() if m.team == TEAM_B) else TEAM_B)
        for slot, member in enumerate(self.slots(team)):
            if member is None:
                return team, slot
        other = TEAM_B if team == TEAM_A else TEAM_A
        for slot, member in enumerate(self.slots(other)):
            if member is None:
                return other, slot
        return TEAM_A, 0

    def member_by_token(self, token: str) -> Member | None:
        return next((m for m in self.members.values()
                     if m.token == token and token), None)

    def member_by_sid(self, sid: str) -> Member | None:
        return next((m for m in self.members.values() if m.sid == sid), None)

    def is_full(self) -> bool:
        return self.free_slot() is None

    def all_ready(self) -> bool:
        return self.is_full() and all(m.ready for m in self.players())

    def both_teams_have_players(self) -> bool:
        return (any(m.team == TEAM_A for m in self.players())
                and any(m.team == TEAM_B for m in self.players()))

    def rebalance(self) -> None:
        """After a mode change, place everyone into valid slots deterministically."""
        ordered = sorted(self.players(), key=lambda m: m.joined_at)
        # The anchor (earliest member, normally the host) keeps the side
        # picked at creation: training hosts may have chosen BRAVO.
        anchor_team = self.settings.player_team if self.settings.training \
            else TEAM_A
        for member in ordered:
            member.team = anchor_team
            member.slot = 0
        for member in ordered[1:]:
            used = {(m.team, m.slot) for m in self.players() if m is not member}
            candidates = [(t, s) for t in (TEAM_A, TEAM_B)
                          for s in range(self.capacity(t)) if (t, s) not in used]
            if candidates:
                # keep teams balanced first
                counts = {t: sum(1 for m in self.players()
                                 if m is not member and m.team == t)
                          for t in (TEAM_A, TEAM_B)}
                candidates.sort(key=lambda ts: (counts[ts[0]] / max(1, self.capacity(ts[0])),
                                                ts[0], ts[1]))
                member.team, member.slot = candidates[0]

    def fill_with_bots(self) -> int:
        """Training mode: fill every empty team slot with a server-side bot."""
        added = 0
        while True:
            free = self.free_slot()
            if free is None:
                break
            team, slot = free
            number = sum(1 for m in self.players() if m.is_bot) + 1
            member = Member(
                id=f"bot-{self.code}-{number}", name=f"BOT {number}",
                team=team, slot=slot, token="", sid=None,
                ready=True, connected=True, is_bot=True,
            )
            self.members[member.id] = member
            added += 1
        return added

    def add_spectator(self, sid: str, client_id: str, name: str) -> Member:
        member = Member(
            id=client_id, name=_clean_name(name), team=-1, slot=-1,
            token=secrets.token_urlsafe(24), sid=sid,
            ready=True, connected=True, is_spectator=True,
        )
        self.members[member.id] = member
        return member

    # -- state -------------------------------------------------------------
    def summary(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "name": self.settings.room_name or f"{self.server_name}'s room",
            "mode": self.settings.mode,
            "players": sum(1 for m in self.players() if m.connected),
            "max": self.settings.max_players,
            "private": self.settings.private,
            "phase": self.phase,
            "round": self.sim.round_no if self.sim else 0,
            "rounds": self.settings.rounds,
            "training": self.settings.training,
            "spectators": len(self.spectators()),
        }

    def state(self, viewer: str = "") -> dict[str, Any]:
        member = self.members.get(viewer)
        return {
            "code": self.code,
            "name": self.settings.room_name or f"{self.server_name}'s room",
            "settings": self.settings.to_dict(),
            "phase": self.phase,
            "host": self.host_id,
            "players": [m.public() for m in sorted(self.players(),
                                                   key=lambda m: (m.team, m.slot))],
            "spectators": [m.public() for m in self.spectators()],
            "spectating": bool(member and member.is_spectator),
            "training": self.settings.training,
            "round": self.sim.round_no if self.sim else 0,
            "scores": list(self.sim.scores) if self.sim else [0, 0],
            "you": viewer,
            "token": member.token if member else "",
            "port": self.port,
            "version": VERSION,
            "max_players": self.settings.max_players,
        }


class GameServer:
    """Owns the aiohttp app, all rooms and the authoritative tick loop."""

    def __init__(self, host: str = "0.0.0.0", port: int = DEFAULT_PORT,
                 name: str = "Massacre Rush", discovery: bool = True,
                 tick_rate: int = TICK_RATE) -> None:
        self.host = host
        self.port = port
        self.name = name
        self.discovery_enabled = discovery
        self.tick_rate = max(10, min(60, tick_rate))
        self.sio = socketio.AsyncServer(async_mode="aiohttp",
                                        cors_allowed_origins="*", logger=False,
                                        async_handlers=False)
        self.app = web.Application()
        self.sio.attach(self.app)
        self.rooms: dict[str, Room] = {}
        self.sessions: dict[str, Session] = {}
        self.token_index: dict[str, tuple[str, str]] = {}
        self.lock = threading.RLock()
        self.started_at = time.monotonic()
        self._loop_task: asyncio.Task | None = None
        self._beacon: DiscoveryBeacon | None = None
        self._started = False
        self._snapshot_acc = 0.0
        self._register()
        self._routes()
        self.app.on_startup.append(self._on_startup)
        self.app.on_cleanup.append(self._on_cleanup)

    # -- lifecycle ---------------------------------------------------------
    async def start_background(self) -> None:
        if self._started:
            return
        self._started = True
        self._loop_task = asyncio.create_task(self._game_loop())
        if self.discovery_enabled:
            self._beacon = DiscoveryBeacon(
                self.port, self.port, self.name, self.room_summaries)
            self._beacon.start()

    async def stop_background(self) -> None:
        if self._beacon:
            self._beacon.stop()
            self._beacon = None
        if self._loop_task:
            self._loop_task.cancel()
            try:
                await self._loop_task
            except asyncio.CancelledError:
                pass
            self._loop_task = None
        self._started = False

    async def _on_startup(self, app: web.Application) -> None:
        await self.start_background()

    async def _on_cleanup(self, app: web.Application) -> None:
        await self.stop_background()

    def room_summaries(self) -> list[dict[str, Any]]:
        with self.lock:
            return [room.summary() for room in self.rooms.values()
                    if not room.settings.private]

    def player_count(self) -> int:
        with self.lock:
            return sum(len(room.players()) for room in self.rooms.values())

    # -- helpers -----------------------------------------------------------
    def _new_code(self) -> str:
        for _ in range(100):
            code = "".join(secrets.choice(CODE_ALPHABET)
                           for _ in range(ROOM_CODE_LENGTH))
            if code not in self.rooms:
                return code
        return uuid.uuid4().hex[:ROOM_CODE_LENGTH].upper()

    def _room_of(self, sid: str) -> tuple[Room | None, Member | None, Session | None]:
        session = self.sessions.get(sid)
        if not session or not session.room:
            return None, None, session
        room = self.rooms.get(session.room)
        if not room:
            return None, None, session
        return room, room.members.get(session.pid), session

    async def _error(self, sid: str, key: str, detail: str = "") -> None:
        await self.sio.emit(Ev.ROOM_ERROR, {"key": key, "detail": detail}, to=sid)

    async def _broadcast_state(self, room: Room) -> None:
        for member in list(room.members.values()):
            if member.sid:
                await self.sio.emit(Ev.ROOM_STATE, room.state(member.id), to=member.sid)

    async def _send_draft(self, room: Room) -> None:
        if not room.sim:
            return
        for member in list(room.players()):
            if member.sid:
                await self.sio.emit(Ev.GAME_DRAFT,
                                    room.sim.draft_state(member.id), to=member.sid)

    async def _send_full_state(self, sid: str, room: Room, member: Member) -> None:
        if not room.sim:
            return
        await self.sio.emit(Ev.GAME_MAP, room.sim.world.to_dict()
                            if room.sim.world else None, to=sid)
        await self.sio.emit(Ev.GAME_FULL_STATE, room.sim.full_state(member.id), to=sid)
        if room.sim.phase == "draft":
            await self.sio.emit(Ev.GAME_DRAFT, room.sim.draft_state(member.id), to=sid)

    def _drop_token(self, member: Member) -> None:
        self.token_index.pop(member.token, None)

    # -- socket.io events --------------------------------------------------
    def _register(self) -> None:
        self.sio.on("connect", self.on_connect)
        self.sio.on("disconnect", self.on_disconnect)
        self.sio.on(Ev.AUTH, self.on_auth)
        self.sio.on(Ev.PING, self.on_ping)
        self.sio.on(Ev.ROOM_LIST, self.on_room_list)
        self.sio.on(Ev.ROOM_CREATE, self.on_room_create)
        self.sio.on(Ev.ROOM_JOIN, self.on_room_join)
        self.sio.on(Ev.ROOM_LEAVE, self.on_room_leave)
        self.sio.on(Ev.ROOM_SETTINGS, self.on_room_settings)
        self.sio.on(Ev.ROOM_TEAM, self.on_room_team)
        self.sio.on(Ev.ROOM_READY, self.on_room_ready)
        self.sio.on(Ev.ROOM_START, self.on_room_start)
        self.sio.on(Ev.ROOM_LOBBY, self.on_room_lobby)
        self.sio.on(Ev.ROOM_SPECTATE, self.on_room_spectate)
        self.sio.on(Ev.GAME_INPUT, self.on_game_input)
        self.sio.on(Ev.GAME_PICK, self.on_game_pick)
        self.sio.on(Ev.GAME_REMATCH, self.on_game_rematch)

    async def on_connect(self, sid: str, environ: dict, auth: Any = None) -> None:
        self.sessions[sid] = Session(sid=sid, client_id=uuid.uuid4().hex[:12],
                                     name="Player")

    async def on_disconnect(self, sid: str, *args: Any) -> None:
        session = self.sessions.get(sid)
        if not session:
            return
        room = self.rooms.get(session.room)
        member = room.members.get(session.pid) if room else None
        if room and member and member.is_spectator:
            room.members.pop(member.id, None)
            self._drop_token(member)
            await self._broadcast_state(room)
            self.sessions.pop(sid, None)
            return
        if room and member and member.sid == sid:
            member.sid = None
            member.connected = False
            member.ready = False
            member.disconnected_at = time.monotonic()
            if room.sim:
                room.sim.disconnect(member.id)
            if member.is_host:
                replacement = next((m for m in room.members.values()
                                    if m.connected and m.sid), None)
                if replacement:
                    replacement.is_host = True
                    member.is_host = False
                    room.host_id = replacement.id
            await self._broadcast_state(room)
        self.sessions.pop(sid, None)

    async def on_auth(self, sid: str, data: dict[str, Any] | None = None) -> None:
        data = _as_dict(data)
        session = self.sessions.setdefault(
            sid, Session(sid=sid, client_id=uuid.uuid4().hex[:12], name="Player"))
        session.name = _clean_name(data.get("name") or session.name)
        session.token = str(data.get("token") or "")
        session.authed = True
        code = normalize_room_code(data.get("room"))
        if session.token and code:
            room = self.rooms.get(code)
            member = room.member_by_token(session.token) if room else None
            if room and member:
                await self._resume(sid, session, room, member)
                return
        await self.sio.emit(Ev.WELCOME, {
            "id": session.client_id,
            "token": "",
            "room": "",
            "version": VERSION,
            "server": self.name,
            "time": time.time(),
        }, to=sid)

    async def _resume(self, sid: str, session: Session, room: Room,
                      member: Member) -> None:
        old_sid = member.sid
        if old_sid and old_sid != sid:
            await self.sio.leave_room(old_sid, room.code)
        member.sid = sid
        member.connected = True
        member.disconnected_at = 0.0
        member.name = session.name or member.name
        await self.sio.enter_room(sid, room.code)
        session.room = room.code
        session.pid = member.id
        session.token = member.token
        session.client_id = member.id
        if room.sim:
            room.sim.reconnect(member.id)
        await self.sio.emit(Ev.WELCOME, {
            "id": member.id, "token": member.token, "room": room.code,
            "version": VERSION, "server": self.name, "time": time.time(),
            "resumed": True,
        }, to=sid)
        await self.sio.emit(Ev.ROOM_STATE, room.state(member.id), to=sid)
        await self._send_full_state(sid, room, member)
        await self.sio.emit(Ev.NOTIFY, {"key": "notify.reconnected"}, to=sid)
        await self._broadcast_state(room)

    async def on_ping(self, sid: str, data: Any = None) -> None:
        await self.sio.emit(Ev.PONG, {"t": data, "server": time.time()}, to=sid)

    async def on_room_list(self, sid: str, data: Any = None) -> None:
        await self.sio.emit(Ev.ROOM_LIST, {"rooms": self.room_summaries(),
                                           "server": self.name,
                                           "version": VERSION}, to=sid)

    async def on_room_create(self, sid: str, data: dict[str, Any] | None = None) -> None:
        data = _as_dict(data)
        session = self.sessions.get(sid)
        if not session:
            return
        with self.lock:
            if len(self.rooms) >= MAX_ROOMS:
                await self._error(sid, "error.generic", "too many rooms")
                return
            settings = GameSettings.from_dict(data.get("settings"))
            settings.room_name = str(data.get("name") or settings.room_name)[:40]
            code = self._new_code()
            # Training hosts pick their side up front (e.g. the two-man
            # BRAVO side of a 1v2); normal hosts start on ALPHA and can
            # still switch in the lobby.  Slot 0 exists on both teams in
            # every mode, and ``player_team`` is validated to 0/1.
            host_team = settings.player_team if settings.training else TEAM_A
            member = Member(
                id=session.client_id, name=_clean_name(data.get("name") or session.name),
                team=host_team, slot=0, token=secrets.token_urlsafe(24),
                sid=sid, is_host=True,
            )
            room = Room(code, settings, member, self.name, self.port)
            self.rooms[code] = room
            self.token_index[member.token] = (code, member.id)
            session.room, session.pid, session.token = code, member.id, member.token
            await self.sio.enter_room(sid, code)
        await self.sio.emit(Ev.WELCOME, {
            "id": member.id, "token": member.token, "room": code,
            "version": VERSION, "server": self.name, "time": time.time(),
        }, to=sid)
        await self.sio.emit(Ev.ROOM_STATE, room.state(member.id), to=sid)
        await self.sio.emit(Ev.NOTIFY, {"key": "notify.room_created", "code": code}, to=sid)
        await self._broadcast_room_list()

    async def on_room_join(self, sid: str, data: dict[str, Any] | None = None) -> None:
        data = _as_dict(data)
        session = self.sessions.get(sid)
        if not session:
            return
        code = normalize_room_code(data.get("code") or data.get("room"))
        room = self.rooms.get(code)
        if not room:
            await self._error(sid, "error.room_not_found")
            return
        token = str(data.get("token") or "")
        existing = room.member_by_token(token) if token else None
        if existing:
            await self._resume(sid, session, room, existing)
            return
        with self.lock:
            if room.is_full() or room.phase != "lobby":
                await self._error(sid, "error.room_full" if room.is_full()
                                  else "error.game_started")
                return
            name = _clean_name(data.get("name") or session.name)
            if any(m.name.lower() == name.lower() for m in room.players()):
                await self._error(sid, "error.name_taken")
                return
            team, slot = room.auto_assign()
            member = Member(
                id=session.client_id, name=name, team=team, slot=slot,
                token=secrets.token_urlsafe(24), sid=sid,
            )
            room.members[member.id] = member
            self.token_index[member.token] = (code, member.id)
            session.room, session.pid, session.token = code, member.id, member.token
            await self.sio.enter_room(sid, code)
        await self.sio.emit(Ev.WELCOME, {
            "id": member.id, "token": member.token, "room": code,
            "version": VERSION, "server": self.name, "time": time.time(),
        }, to=sid)
        await self.sio.emit(Ev.ROOM_STATE, room.state(member.id), to=sid)
        await self.sio.emit(Ev.NOTIFY, {"key": "notify.player_joined", "name": member.name},
                            room=code)
        await self._broadcast_state(room)
        await self._broadcast_room_list()

    async def on_room_spectate(self, sid: str, data: dict[str, Any] | None = None) -> None:
        """Join any room as a camera-only spectator, even mid-match."""
        session = self.sessions.get(sid)
        if not session:
            return
        payload = _as_dict(data)
        code = normalize_room_code(payload.get("code") or payload.get("room"))
        room = self.rooms.get(code)
        if not room:
            await self._error(sid, "error.room_not_found")
            return
        if session.room:
            await self._error(sid, "error.generic", "already in a room")
            return
        if len(room.spectators()) >= MAX_SPECTATORS:
            await self._error(sid, "error.spectators_full")
            return
        with self.lock:
            member = room.add_spectator(
                sid, session.client_id,
                _clean_name(payload.get("name") or session.name))
            self.token_index[member.token] = (code, member.id)
            session.room, session.pid, session.token = code, member.id, member.token
            await self.sio.enter_room(sid, code)
        await self.sio.emit(Ev.WELCOME, {
            "id": member.id, "token": member.token, "room": code,
            "version": VERSION, "server": self.name, "time": time.time(),
            "spectating": True,
        }, to=sid)
        await self.sio.emit(Ev.ROOM_STATE, room.state(member.id), to=sid)
        if room.sim:
            await self._send_full_state(sid, room, member)
        await self.sio.emit(Ev.NOTIFY, {"key": "notify.spectating", "name": member.name},
                            room=code)
        await self._broadcast_state(room)
        await self._broadcast_room_list()

    async def on_room_leave(self, sid: str, data: Any = None) -> None:
        room, member, session = self._room_of(sid)
        if not room or not member:
            return
        if member.is_spectator:
            await self.sio.leave_room(sid, room.code)
            with self.lock:
                room.members.pop(member.id, None)
                self._drop_token(member)
                if session:
                    session.room, session.pid, session.token = "", "", ""
            await self._broadcast_state(room)
            await self._broadcast_room_list()
            return
        with self.lock:
            await self.sio.leave_room(sid, room.code)
            if room.phase == "lobby":
                room.members.pop(member.id, None)
                self._drop_token(member)
                if member.is_host:
                    replacement = next((m for m in room.members.values() if m.connected), None)
                    if replacement:
                        replacement.is_host = True
                        room.host_id = replacement.id
                if not room.members:
                    self.rooms.pop(room.code, None)
            else:
                member.connected = False
                member.disconnected_at = time.monotonic()
                member.sid = None
                if room.sim:
                    room.sim.disconnect(member.id)
            if session:
                session.room, session.pid, session.token = "", "", ""
        await self._broadcast_state(room)
        await self._broadcast_room_list()

    async def on_room_settings(self, sid: str, data: dict[str, Any] | None = None) -> None:
        room, member, _ = self._room_of(sid)
        if not room or not member or not member.is_host or room.phase != "lobby":
            await self._error(sid, "error.not_host")
            return
        changes = _as_dict(data).get("settings")
        if not isinstance(changes, dict):
            await self._error(sid, "error.invalid_settings")
            return
        with self.lock:
            updated = room.settings.sanitized_update(changes)
            mode_changed = updated.mode != room.settings.mode
            team_changed = updated.training \
                and updated.player_team != room.settings.player_team
            room.settings = updated
            if mode_changed:
                # rebalance anchors the host on player_team for training
                room.rebalance()
            elif team_changed:
                host = room.members.get(room.host_id)
                if host is not None and not host.is_spectator:
                    occupied = any(
                        m.team == updated.player_team and m.slot == 0
                        and m is not host for m in room.players())
                    if not occupied:
                        host.team, host.slot = updated.player_team, 0
        await self.sio.emit(Ev.NOTIFY, {"key": "notify.settings_updated"}, room=room.code)
        await self._broadcast_state(room)
        await self._broadcast_room_list()

    async def on_room_team(self, sid: str, data: dict[str, Any] | None = None) -> None:
        room, member, _ = self._room_of(sid)
        # Spectators watch only: they must never be able to claim a team
        # slot by sending this event directly.
        if not room or not member or member.is_spectator or room.phase != "lobby":
            return
        data = _as_dict(data)
        try:
            team, slot = int(data.get("team")), int(data.get("slot"))
        except (TypeError, ValueError):
            return
        if team not in (TEAM_A, TEAM_B) or not (0 <= slot < room.capacity(team)):
            return
        with self.lock:
            occupant = next((m for m in room.members.values()
                             if m.team == team and m.slot == slot and m.id != member.id), None)
            if occupant:
                return
            member.team, member.slot = team, slot
        await self._broadcast_state(room)

    async def on_room_ready(self, sid: str, data: Any = None) -> None:
        room, member, _ = self._room_of(sid)
        if not room or not member or room.phase != "lobby":
            return
        value = data.get("ready") if isinstance(data, dict) else True
        member.ready = bool(value)
        await self._broadcast_state(room)

    async def on_room_start(self, sid: str, data: Any = None) -> None:
        room, member, _ = self._room_of(sid)
        if not room or not member or not member.is_host or room.phase != "lobby":
            await self._error(sid, "error.not_host")
            return
        if room.settings.training:
            with self.lock:
                room.fill_with_bots()
        if not room.is_full():
            await self._error(sid, "error.need_players")
            return
        if not room.settings.training and \
                (not room.all_ready() or not room.both_teams_have_players()):
            await self._error(sid, "error.not_ready")
            return
        if room.settings.map_mode == "file":
            from ..mapstore import load_map_world
            if load_map_world(room.settings.map_name) is None:
                await self._error(sid, "error.map_not_found")
                return
        seed = room.settings.resolve_match_seed()
        with self.lock:
            room.sim = Simulation(room.settings, [
                {"id": m.id, "name": m.name, "team": m.team, "slot": m.slot,
                 "connected": m.connected, "is_bot": m.is_bot}
                for m in room.players()
            ], match_seed=seed)
            room.phase = room.sim.phase
        await self.sio.emit(Ev.NOTIFY, {"key": "notify.game_starting"}, room=room.code)
        await self._broadcast_state(room)
        await self._send_draft(room)

    async def on_room_lobby(self, sid: str, data: Any = None) -> None:
        """Return a finished match's room to the lobby (the results
        screen's BACK TO LOBBY button — it used to leave the room
        entirely, despite the label).  Any participant may ask once the
        match is over; bots are removed and everyone readies up again."""
        room, member, _ = self._room_of(sid)
        if not room or not member or member.is_spectator or not room.sim \
                or room.sim.phase != "game_over":
            return
        with self.lock:
            room.sim = None
            room.phase = "lobby"
            for bot in [m for m in room.members.values() if m.is_bot]:
                room.members.pop(bot.id, None)
                self._drop_token(bot)
            for player in room.players():
                player.ready = False
        await self._broadcast_state(room)
        await self._broadcast_room_list()

    async def on_game_input(self, sid: str, data: dict[str, Any] | None = None) -> None:
        room, member, _ = self._room_of(sid)
        if (not room or not member or member.is_spectator or not room.sim
                or room.sim.phase != "fighting"):
            return
        room.sim.set_input(member.id, InputState.from_dict(data))

    async def on_game_pick(self, sid: str, data: dict[str, Any] | None = None) -> None:
        room, member, _ = self._room_of(sid)
        if not room or not member or member.is_spectator or not room.sim:
            return
        card = str(_as_dict(data).get("id") or "")
        if not room.sim.pick(member.id, card):
            await self._error(sid, "error.invalid_pick")
            return
        if room.sim.phase == "draft":
            await self.sio.emit(Ev.GAME_DRAFT, room.sim.draft_state(member.id), to=sid)

    async def on_game_rematch(self, sid: str, data: Any = None) -> None:
        room, member, _ = self._room_of(sid)
        if not room or not member or not member.is_host or not room.sim \
                or room.sim.phase != "game_over":
            return
        room.sim.rematch()
        room.phase = room.sim.phase
        await self._broadcast_state(room)
        await self._send_draft(room)

    async def _broadcast_room_list(self) -> None:
        await self.sio.emit(Ev.ROOM_LIST, {"rooms": self.room_summaries(),
                                           "server": self.name,
                                           "version": VERSION})

    # -- tick loop ---------------------------------------------------------
    async def _game_loop(self) -> None:
        period = 1.0 / self.tick_rate
        last = time.monotonic()
        snapshot_period = 1.0 / SNAPSHOT_RATE
        snapshot_acc = 0.0
        try:
            while True:
                await asyncio.sleep(period)
                now = time.monotonic()
                dt = min(0.1, max(0.0, now - last))
                last = now
                snapshot_acc += dt
                send_snapshot = snapshot_acc >= snapshot_period
                if send_snapshot:
                    snapshot_acc = 0.0
                for room in list(self.rooms.values()):
                    await self._tick_room(room, dt, now, send_snapshot)
        except asyncio.CancelledError:
            return

    async def _tick_room(self, room: Room, dt: float, now: float,
                         send_snapshot: bool) -> None:
        # expire disconnected lobby slots after the grace period
        for member in list(room.members.values()):
            if not member.connected and room.phase == "lobby" \
                    and member.disconnected_at \
                    and now - member.disconnected_at > RECONNECT_GRACE:
                with self.lock:
                    room.members.pop(member.id, None)
                    self._drop_token(member)
                    if member.is_host:
                        replacement = next((m for m in room.members.values() if m.connected), None)
                        if replacement:
                            replacement.is_host = True
                            room.host_id = replacement.id
                await self._broadcast_state(room)
                continue
            if not member.connected and member.disconnected_at \
                    and now - member.disconnected_at > RECONNECT_GRACE:
                self._drop_token(member)  # no more resumes, but keep the match slot
                member.disconnected_at = 0.0

        if not room.sim:
            return
        previous_phase = room.phase
        events = room.sim.step(dt)
        room.last_active = now
        if room.phase != room.sim.phase:
            room.phase = room.sim.phase
            await self._on_phase_change(room, previous_phase)
        if events:
            await self.sio.emit(Ev.GAME_EVENT, {"e": events, "t": round(now, 3)},
                                room=room.code)
        if send_snapshot or previous_phase != room.phase:
            await self.sio.emit(Ev.GAME_SNAPSHOT, room.sim.snapshot(), room=room.code)

    async def _on_phase_change(self, room: Room, previous: str) -> None:
        assert room.sim is not None
        phase = room.sim.phase
        await self.sio.emit(Ev.GAME_PHASE, {
            "phase": phase, "round": room.sim.round_no,
            "scores": list(room.sim.scores),
        }, room=room.code)
        if phase == "fighting" and room.sim.world:
            await self.sio.emit(Ev.GAME_MAP, room.sim.world.to_dict(), room=room.code)
            await self.sio.emit(Ev.NOTIFY, {"key": "notify.round_started",
                                            "n": room.sim.round_no}, room=room.code)
        elif phase == "draft":
            await self._send_draft(room)
        elif phase in ("round_end", "game_over"):
            await self.sio.emit(Ev.GAME_SNAPSHOT, room.sim.snapshot(), room=room.code)
        await self._broadcast_state(room)

    # -- HTTP --------------------------------------------------------------
    def _routes(self) -> None:
        self.app.router.add_get("/", self.http_index)
        self.app.router.add_get("/health", self.http_health)
        self.app.router.add_get("/api/info", self.http_info)
        self.app.router.add_get("/api/rooms", self.http_rooms)
        self.app.router.add_get("/{code}", self.http_invite)

    async def http_health(self, request: web.Request) -> web.Response:
        return web.Response(text="ok")

    async def http_info(self, request: web.Request) -> web.Response:
        return web.json_response(server_info(self.name, len(self.rooms),
                                             self.player_count(), self.port))

    async def http_rooms(self, request: web.Request) -> web.Response:
        return web.json_response({"rooms": self.room_summaries()})

    async def http_index(self, request: web.Request) -> web.Response:
        rows = "".join(
            f"<tr><td><code>{r['code']}</code></td><td>{r['name']}</td>"
            f"<td>{r['mode']}</td><td>{r['players']}/{r['max']}</td>"
            f"<td>{r['phase']}</td></tr>"
            for r in self.room_summaries()
        ) or "<tr><td colspan='5'>No open games yet.</td></tr>"
        html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>Massacre Rush — server</title>
<style>body{{background:#12151f;color:#e8ecff;font:16px/1.5 system-ui;margin:3rem auto;max-width:52rem}}
h1{{color:#7ee0ff}}code{{color:#ffd166}}table{{border-collapse:collapse;width:100%}}
td,th{{border-bottom:1px solid #2b3350;padding:.5rem;text-align:left}}a{{color:#7ee0ff}}</style></head>
<body><h1>💥 Massacre Rush</h1>
<p>Server <b>{self.name}</b> is online · v{VERSION} · {len(self.rooms)} room(s) ·
{self.player_count()} player(s) · uptime {int(time.monotonic() - self.started_at)}s</p>
<p>Connect from the game client with <code>host:port</code> or open an invite link
like <code>/ROOMCODE</code>. LAN auto-discovery uses UDP port 45454.</p>
<h2>Open games</h2><table><tr><th>Code</th><th>Name</th><th>Mode</th>
<th>Players</th><th>Phase</th></tr>{rows}</table>
<p><a href="/api/info">/api/info</a> · <a href="/api/rooms">/api/rooms</a> ·
<a href="/health">/health</a></p></body></html>"""
        return web.Response(text=html, content_type="text/html")

    async def http_invite(self, request: web.Request) -> web.Response:
        code = normalize_room_code(request.match_info.get("code"))
        room = self.rooms.get(code)
        if not room:
            return web.Response(text=f"Room {code} not found", status=404)
        return web.json_response(room.summary())

    # -- runners -----------------------------------------------------------
    def run(self) -> None:
        """Blocking standalone server (used by the CLI)."""
        # aiohttp's ``print`` argument must be a callable, not a string.
        print(f"💥 Massacre Rush server on http://{self.host}:{self.port}", flush=True)
        web.run_app(self.app, host=self.host, port=self.port)


class ServerHandle:
    """Handle for an in-process server running on a background thread."""

    def __init__(self, server: GameServer) -> None:
        self.server = server
        self.port = server.port
        self._ready = threading.Event()
        self._holder: dict[str, Any] = {}
        self._thread = threading.Thread(target=self._run, name="mr-server", daemon=True)
        self._thread.start()
        if not self._ready.wait(timeout=15):
            raise RuntimeError("server did not start in time")

    def _run(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._holder["loop"] = loop
        try:
            loop.run_until_complete(self._serve(loop))
        finally:
            try:
                loop.run_until_complete(loop.shutdown_asyncgens())
            except Exception:
                pass
            loop.close()

    async def _serve(self, loop: asyncio.AbstractEventLoop) -> None:
        runner = web.AppRunner(self.server.app)
        await runner.setup()
        site = web.TCPSite(runner, self.server.host, self.server.port)
        await site.start()
        self._holder["runner"] = runner
        stop_future: asyncio.Future = loop.create_future()
        self._holder["stop"] = stop_future
        await self.server.start_background()
        self._ready.set()
        await stop_future
        await self.server.stop_background()
        await runner.cleanup()
        # Cancel lingering engine.io ping / service tasks before the loop closes.
        pending = [task for task in asyncio.all_tasks(loop)
                   if task is not asyncio.current_task()]
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)

    def stop(self) -> None:
        loop: asyncio.AbstractEventLoop | None = self._holder.get("loop")
        future: asyncio.Future | None = self._holder.get("stop")
        if loop and future and not future.done():
            def _set() -> None:
                if not future.done():
                    future.set_result(None)
            loop.call_soon_threadsafe(_set)
        self._thread.join(timeout=5)


def start_server_thread(port: int = DEFAULT_PORT, host: str = "0.0.0.0",
                        name: str = "Massacre Rush",
                        discovery: bool = True,
                        tick_rate: int = TICK_RATE) -> ServerHandle:
    """Start an embedded server; return a handle with ``stop()``."""
    server = GameServer(host=host, port=port, name=name,
                        discovery=discovery, tick_rate=tick_rate)
    return ServerHandle(server)


def main(argv: list[str] | None = None) -> None:
    """Console-script entry point: ``massacre-rush-server``."""
    import argparse

    parser = argparse.ArgumentParser(description="Massacre Rush dedicated server")
    parser.add_argument("--host", default="0.0.0.0", help="bind address")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="TCP port")
    parser.add_argument("--name", default="Massacre Rush", help="server name")
    parser.add_argument("--no-discovery", action="store_true",
                        help="disable UDP LAN beacons")
    args = parser.parse_args(argv)
    GameServer(host=args.host, port=args.port, name=args.name,
               discovery=not args.no_discovery).run()
