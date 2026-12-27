"""Threaded Socket.IO client for the pygame front-end.

The pygame loop never blocks on the network: a background thread owns the
``socketio.Client``, and every incoming message is pushed onto a queue that the
main loop drains once per frame.  Reconnection is automatic (exponential
backoff) and the resume token saved in ``~/.config/massacre-rush/config.json``
is re-sent on every new connection, so the server can restore the exact same
player slot, team and upgrade build.
"""

from __future__ import annotations

import queue
import threading
import time
from collections import deque
from typing import Any

import socketio

from ..config import AppConfig
from ..constants import InputState
from .protocol import Ev


class NetClient:
    def __init__(self, config: AppConfig | None = None) -> None:
        self.config = config
        self.sio = socketio.Client(
            reconnection=True,
            reconnection_attempts=0,          # retry forever
            reconnection_delay=1,
            reconnection_delay_max=6,
            randomization_factor=0.4,
            logger=False,
        )
        self.queue: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

        self.url = ""
        self.name = "Player"
        self.player_id = ""
        self.token = ""
        self.room_code = ""
        self.connected = False
        self.connecting = False
        self.server_version = ""
        self.ping_ms = 0
        self.ping_samples: deque[int] = deque(maxlen=5)
        self._ping_sent = 0.0
        self.is_spectator = False
        self._register()

    # -- event plumbing ----------------------------------------------------
    def _push(self, event: str, data: Any = None) -> None:
        self.queue.put((event, data if data is not None else {}))

    def _on_disconnect(self) -> None:
        """Socket dropped.  An intentional shutdown (leave room, quit) sets
        ``_stop`` first — don't report our own exit as a lost connection."""
        self.connected = False
        if not self._stop.is_set():
            self._push("disconnected", {})

    def _on_connect_error(self, detail: str) -> None:
        self.connecting = False
        if not self._stop.is_set():
            self._push("connect_error", {"detail": detail})

    def _register(self) -> None:
        sio = self.sio

        @sio.event
        def connect() -> None:
            self.connected = True
            self.connecting = False
            self._push("connected", {})
            # NOTE: ``sio.connected`` is still False inside this handler
            # (python-socketio flips it afterwards), so emit directly instead
            # of going through ``_emit`` — otherwise auth/resume never happens.
            try:
                sio.emit(Ev.AUTH, {
                    "name": self.name,
                    "token": self.token,
                    "room": self.room_code,
                })
            except Exception as exc:  # pragma: no cover - defensive
                self._push("send_error", {"detail": str(exc)})

        @sio.event
        def disconnect() -> None:
            self._on_disconnect()

        @sio.event
        def connect_error(data: Any) -> None:
            self._on_connect_error(str(data))

        @sio.on(Ev.WELCOME)
        def welcome(data: dict) -> None:
            if not isinstance(data, dict):
                return
            self.player_id = str(data.get("id") or self.player_id)
            token = str(data.get("token") or "")
            code = str(data.get("room") or "")
            if token:
                self.token = token
                self.room_code = code or self.room_code
                if self.config and self.room_code:
                    self.config.remember_token(self.room_code, token)
                    self.config.save()
            self.server_version = str(data.get("version") or "")
            self._push(Ev.WELCOME, data)

        @sio.on(Ev.ROOM_STATE)
        def room_state(data: dict) -> None:
            if isinstance(data, dict):
                self.room_code = str(data.get("code") or self.room_code)
                self.is_spectator = bool(data.get("spectating"))
                token = str(data.get("token") or "")
                if token:
                    self.token = token
                    if self.config and self.room_code:
                        self.config.remember_token(self.room_code, token)
            self._push(Ev.ROOM_STATE, data)

        @sio.on(Ev.ROOM_LIST)
        def room_list(data: dict) -> None:
            self._push(Ev.ROOM_LIST, data)

        @sio.on(Ev.ROOM_ERROR)
        def room_error(data: dict) -> None:
            self._push(Ev.ROOM_ERROR, data)

        @sio.on(Ev.NOTIFY)
        def notify(data: dict) -> None:
            self._push(Ev.NOTIFY, data)

        @sio.on(Ev.GAME_SNAPSHOT)
        def snapshot(data: dict) -> None:
            self._push(Ev.GAME_SNAPSHOT, data)

        @sio.on(Ev.GAME_EVENT)
        def game_event(data: dict) -> None:
            self._push(Ev.GAME_EVENT, data)

        @sio.on(Ev.GAME_DRAFT)
        def game_draft(data: dict) -> None:
            self._push(Ev.GAME_DRAFT, data)

        @sio.on(Ev.GAME_MAP)
        def game_map(data: dict) -> None:
            self._push(Ev.GAME_MAP, data)

        @sio.on(Ev.GAME_FULL_STATE)
        def full_state(data: dict) -> None:
            self._push(Ev.GAME_FULL_STATE, data)

        @sio.on(Ev.GAME_PHASE)
        def game_phase(data: dict) -> None:
            self._push(Ev.GAME_PHASE, data)

        @sio.on(Ev.PONG)
        def pong(data: dict) -> None:
            if self._ping_sent:
                rtt = max(0, int((time.time() - self._ping_sent) * 1000))
                self.ping_samples.append(rtt)
                self.ping_ms = int(sum(self.ping_samples) / len(self.ping_samples))
                self._ping_sent = 0.0
            self._push(Ev.PONG, data)

    # -- connection --------------------------------------------------------
    def connect(self, url: str, name: str = "Player", room: str = "",
                token: str = "") -> None:
        """Connect asynchronously.  Results arrive through :meth:`poll`."""
        self.disconnect()
        self.url = url.strip().rstrip("/")
        self.name = name[:18] or "Player"
        self.room_code = room.upper()
        self.token = token or (self.config.resume_token(self.room_code)
                               if self.config and self.room_code else "")
        self.player_id = ""
        self.connecting = True
        self._stop = threading.Event()
        if self.config:
            self.config.remember_server(self.url)
            self.config.save()

        def run() -> None:
            try:
                self.sio.connect(self.url, transports=["websocket", "polling"],
                                 wait_timeout=8, wait=True)
                self.sio.wait()
            except Exception as exc:  # network errors surface through the queue
                self.connecting = False
                self.connected = False
                self._on_connect_error(str(exc))

        self._thread = threading.Thread(target=run, name="mr-client", daemon=True)
        self._thread.start()

    def disconnect(self) -> None:
        self._stop.set()
        try:
            if self.sio.connected:
                self.sio.disconnect()
        except Exception:
            pass
        self.connected = False
        self.connecting = False
        if self._thread is not None and self._thread.is_alive() \
                and threading.current_thread() is not self._thread:
            self._thread.join(timeout=0.5)
        self._thread = None

    def _emit(self, event: str, data: Any = None) -> None:
        try:
            if self.sio.connected:
                self.sio.emit(event, data if data is not None else {})
        except Exception as exc:
            self._push("send_error", {"detail": str(exc)})

    def send(self, event: str, data: Any = None) -> None:
        self._emit(event, data)

    def poll(self, limit: int = 300) -> list[tuple[str, Any]]:
        result: list[tuple[str, Any]] = []
        for _ in range(limit):
            try:
                result.append(self.queue.get_nowait())
            except queue.Empty:
                break
        return result

    # -- high-level API ----------------------------------------------------
    def list_rooms(self) -> None:
        self.send(Ev.ROOM_LIST)

    def create_room(self, settings: dict, name: str = "") -> None:
        self.send(Ev.ROOM_CREATE, {"settings": settings, "name": name})

    def join_room(self, code: str, name: str = "", token: str = "") -> None:
        code = code.strip().upper()
        self.room_code = code
        if not token and self.config:
            token = self.config.resume_token(code)
        self.send(Ev.ROOM_JOIN, {"code": code, "name": name or self.name,
                                 "token": token})

    def spectate_room(self, code: str, name: str = "") -> None:
        """Join a room as a camera-only spectator (even during a match)."""
        code = code.strip().upper()
        self.room_code = code
        self.is_spectator = True
        self.send(Ev.ROOM_SPECTATE, {"code": code, "name": name or self.name})

    def leave_room(self) -> None:
        self.send(Ev.ROOM_LEAVE)
        if self.config and self.room_code:
            self.config.forget_token(self.room_code)
            self.config.save()
        self.room_code = ""
        self.token = ""
        self.is_spectator = False

    def update_settings(self, settings: dict) -> None:
        self.send(Ev.ROOM_SETTINGS, {"settings": settings})

    def choose_team(self, team: int, slot: int) -> None:
        self.send(Ev.ROOM_TEAM, {"team": team, "slot": slot})

    def set_ready(self, ready: bool) -> None:
        self.send(Ev.ROOM_READY, {"ready": ready})

    def start_match(self) -> None:
        self.send(Ev.ROOM_START)

    def to_lobby(self) -> None:
        self.send(Ev.ROOM_LOBBY)

    def pick_upgrade(self, card_id: str) -> None:
        self.send(Ev.GAME_PICK, {"id": card_id})

    def rematch(self) -> None:
        self.send(Ev.GAME_REMATCH)

    def send_input(self, state: InputState) -> None:
        self.send(Ev.GAME_INPUT, state.to_dict())

    def request_ping(self) -> None:
        self._ping_sent = time.time()
        self.send(Ev.PING, {"t": self._ping_sent})
