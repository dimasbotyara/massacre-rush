"""Zero-config LAN discovery over UDP broadcast.

The server binds ``0.0.0.0:45454``, answers probe datagrams unicast and also
emits a passive beacon every 2 seconds.  Clients may either listen for beacons
or actively probe (``probe()``), which is handy when the platform blocks
broadcast reception.  No cloud service, no master server, no configuration.

All inbound payloads are treated as untrusted data: only JSON objects with the
expected magic tag, a bounded size and sane field types are accepted.
"""

from __future__ import annotations

import json
import socket
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from ..constants import BEACON_MAGIC, DISCOVERY_MAGIC, DISCOVERY_PORT, VERSION

MAX_DATAGRAM = 4096
BEACON_INTERVAL = 2.0
SERVER_TTL = 8.0


@dataclass
class LanServer:
    host: str
    port: int
    name: str = "Massacre Rush"
    rooms: list[dict[str, Any]] = field(default_factory=list)
    version: str = ""
    last_seen: float = field(default_factory=time.monotonic)

    @property
    def url(self) -> str:
        host = f"[{self.host}]" if ":" in self.host and not self.host.startswith("[") else self.host
        return f"http://{host}:{self.port}"

    def label(self) -> str:
        games = len(self.rooms)
        suffix = f" • {games} game{'s' if games != 1 else ''}" if games else ""
        return f"{self.name}{suffix}  ({self.host}:{self.port})"


def _encode(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, separators=(",", ":")).encode("utf-8")


def _decode(data: bytes, magic: str) -> dict[str, Any] | None:
    if len(data) > MAX_DATAGRAM:
        return None
    try:
        payload = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
        return None
    if not isinstance(payload, dict) or payload.get("magic") != magic:
        return None
    # Only beacon/reply messages need a usable TCP port.  Probe packets just
    # carry the magic tag, so do not reject them for missing port/host fields.
    if magic == BEACON_MAGIC:
        port = payload.get("port")
        if isinstance(port, bool) or not isinstance(port, int) \
                or not 1 <= port <= 65535:
            return None
        if not isinstance(payload.get("host", ""), str):
            return None
    return payload


def _safe_int(value: Any, default: int = 0) -> int:
    """int() for untrusted datagrams: junk becomes ``default``, never raises.

    A single malformed LAN packet used to kill the listener thread (and
    ``probe()``) because ``int("many")`` raised out of ``_to_server``.
    """
    if isinstance(value, bool):
        return default
    try:
        return int(float(value))
    except (TypeError, ValueError, OverflowError):
        return default


def _make_socket(reuse_port: bool = True) -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    if reuse_port and hasattr(socket, "SO_REUSEPORT"):
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        except OSError:
            pass
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    return sock


def probe(port: int = DISCOVERY_PORT, timeout: float = 1.0,
          bind_port: int = 0) -> list[LanServer]:
    """Actively ask servers on the local network to identify themselves."""
    found: dict[str, LanServer] = {}
    try:
        sock = _make_socket(reuse_port=False)
    except OSError:
        return []
    try:
        sock.bind(("", bind_port))
        sock.settimeout(0.2)
        message = _encode({"magic": DISCOVERY_MAGIC, "version": VERSION})
        # 127.0.0.1 also covers "host and play on the same machine" and CI
        # sandboxes where broadcast packets are not looped back.
        for target in ("255.255.255.255", "127.0.0.1"):
            try:
                sock.sendto(message, (target, port))
            except OSError:
                pass
        deadline = time.monotonic() + max(0.1, timeout)
        while time.monotonic() < deadline:
            try:
                data, addr = sock.recvfrom(MAX_DATAGRAM)
            except (socket.timeout, TimeoutError):
                continue
            except OSError:
                break
            payload = _decode(data, BEACON_MAGIC)
            if payload is None:
                continue
            server = _to_server(payload, addr[0])
            found[server.url] = server
    finally:
        sock.close()
    return list(found.values())


def _to_server(payload: dict[str, Any], fallback_host: str) -> LanServer:
    host = str(payload.get("host") or fallback_host)[:120]
    rooms = payload.get("rooms") or []
    if not isinstance(rooms, list):
        rooms = []
    clean_rooms = []
    for room in rooms[:32]:
        if isinstance(room, dict):
            clean_rooms.append({
                "code": str(room.get("code", ""))[:8],
                "name": str(room.get("name", ""))[:40],
                "mode": str(room.get("mode", ""))[:8],
                "players": _safe_int(room.get("players", 0)),
                "max": _safe_int(room.get("max", 0)),
                "private": bool(room.get("private", False)),
                "phase": str(room.get("phase", "lobby"))[:16],
            })
    return LanServer(
        host=host,
        port=int(payload["port"]),
        name=str(payload.get("name") or "Massacre Rush")[:48],
        rooms=clean_rooms,
        version=str(payload.get("version", ""))[:16],
    )


class DiscoveryBeacon:
    """Server side: answer probes and broadcast a passive beacon."""

    def __init__(self, port: int, http_port: int, name: str,
                 rooms_provider: Callable[[], list[dict[str, Any]]],
                 discovery_port: int = DISCOVERY_PORT) -> None:
        self.http_port = port
        self.discovery_port = discovery_port
        self.name = name
        self.rooms_provider = rooms_provider
        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    def _payload(self, kind: str) -> bytes:
        return _encode({
            "magic": BEACON_MAGIC,
            "type": kind,
            "version": VERSION,
            "name": self.name,
            "host": "",  # filled in by the receiver from the datagram source
            "port": self.http_port,
            "rooms": self.rooms_provider(),
            "time": time.time(),
        })

    def start(self) -> bool:
        try:
            sock = _make_socket()
            sock.bind(("", self.discovery_port))
            sock.settimeout(0.4)
        except OSError:
            return False
        self._sock = sock
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="mr-beacon", daemon=True)
        self._thread.start()
        return True

    def _run(self) -> None:
        assert self._sock is not None
        next_beacon = 0.0
        while not self._stop.is_set():
            now = time.monotonic()
            if now >= next_beacon:
                next_beacon = now + BEACON_INTERVAL
                for target in ("255.255.255.255", "127.0.0.1"):
                    try:
                        self._sock.sendto(self._payload("beacon"),
                                          (target, self.discovery_port))
                    except OSError:
                        pass
            try:
                data, addr = self._sock.recvfrom(MAX_DATAGRAM)
            except (socket.timeout, TimeoutError):
                continue
            except OSError:
                break
            payload = _decode(data, DISCOVERY_MAGIC)
            if payload is None:
                continue
            try:
                self._sock.sendto(self._payload("reply"), addr)
            except OSError:
                pass

    def stop(self) -> None:
        self._stop.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        self._sock = None
        self._thread = None


class LanListener:
    """Client side: keep a live list of servers seen on the LAN."""

    def __init__(self, discovery_port: int = DISCOVERY_PORT,
                 active_probe: bool = True) -> None:
        self.discovery_port = discovery_port
        self.active_probe = active_probe
        self._servers: dict[str, LanServer] = {}
        self._lock = threading.Lock()
        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    def start(self) -> bool:
        try:
            sock = _make_socket()
            sock.bind(("", self.discovery_port))
            sock.settimeout(0.4)
        except OSError:
            # Another local client already owns the port: fall back to probing
            # from an ephemeral port (still works, just needs active probes).
            try:
                sock = _make_socket(reuse_port=False)
                sock.bind(("", 0))
                sock.settimeout(0.4)
            except OSError:
                return False
        self._sock = sock
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="mr-lan-listener", daemon=True)
        self._thread.start()
        if self.active_probe:
            self.refresh()
        return True

    def refresh(self) -> None:
        if self._sock is None:
            return
        message = _encode({"magic": DISCOVERY_MAGIC, "version": VERSION})
        for target in ("255.255.255.255", "127.0.0.1"):
            try:
                self._sock.sendto(message, (target, self.discovery_port))
            except OSError:
                pass

    def _run(self) -> None:
        assert self._sock is not None
        next_probe = time.monotonic() + 4.0
        while not self._stop.is_set():
            if self.active_probe and time.monotonic() >= next_probe:
                next_probe = time.monotonic() + 4.0
                self.refresh()
            try:
                data, addr = self._sock.recvfrom(MAX_DATAGRAM)
            except (socket.timeout, TimeoutError):
                continue
            except OSError:
                break
            payload = _decode(data, BEACON_MAGIC)
            if payload is None:
                continue
            server = _to_server(payload, addr[0])
            with self._lock:
                self._servers[server.url] = server
        return

    def servers(self, max_age: float = SERVER_TTL) -> list[LanServer]:
        now = time.monotonic()
        with self._lock:
            return [s for s in self._servers.values()
                    if now - s.last_seen <= max_age]

    def stop(self) -> None:
        self._stop.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        self._sock = None
        self._thread = None
