"""UDP LAN discovery: validation, probe/response and beacon payloads."""

from __future__ import annotations

import json
import socket
import time

import pytest

from massacre_rush.network import discovery
from massacre_rush.network.discovery import (
    BEACON_MAGIC,
    DISCOVERY_MAGIC,
    DiscoveryBeacon,
    LanListener,
    _decode,
)


def free_udp_port() -> int:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def test_decode_rejects_untrusted_payloads() -> None:
    assert _decode(b"garbage", BEACON_MAGIC) is None
    assert _decode(b"{}", BEACON_MAGIC) is None
    assert _decode(b"x" * 9000, BEACON_MAGIC) is None
    assert _decode(json.dumps({"magic": DISCOVERY_MAGIC, "port": 1}).encode(),
                   BEACON_MAGIC) is None
    assert _decode(json.dumps({"magic": BEACON_MAGIC, "port": "abc"}).encode(),
                   BEACON_MAGIC) is None
    payload = _decode(json.dumps({"magic": BEACON_MAGIC, "port": 8765,
                                  "host": "127.0.0.1"}).encode(), BEACON_MAGIC)
    assert payload is not None and payload["port"] == 8765


def test_probe_gets_a_reply_from_the_beacon() -> None:
    port = free_udp_port()
    beacon = DiscoveryBeacon(8765, port, "Test arena",
                             lambda: [{"code": "ABCDE", "name": "room",
                                       "mode": "1v1", "players": 1, "max": 2}],
                             discovery_port=port)
    if not beacon.start():
        beacon.stop()
        pytest.skip("UDP bind not available in this environment")
    try:
        time.sleep(0.15)
        found = discovery.probe(port=port, timeout=1.2, bind_port=0)
        assert found, "server did not answer the discovery probe"
        server = found[0]
        assert server.port == 8765
        assert server.name == "Test arena"
        assert server.rooms and server.rooms[0]["code"] == "ABCDE"
        assert server.url.startswith("http://")
    finally:
        beacon.stop()


def test_lan_listener_collects_beacons() -> None:
    port = free_udp_port()
    listener = LanListener(discovery_port=port, active_probe=False)
    beacon = DiscoveryBeacon(9999, port, "Beacon host", lambda: [],
                             discovery_port=port)
    if not listener.start() or not beacon.start():
        listener.stop()
        beacon.stop()
        pytest.skip("UDP bind not available in this environment")
    try:
        deadline = time.monotonic() + 4.0
        while time.monotonic() < deadline and not listener.servers():
            time.sleep(0.1)
        servers = listener.servers()
        assert servers
        assert servers[0].port == 9999
        assert servers[0].name == "Beacon host"
        assert listener.servers(max_age=-1) == []
    finally:
        beacon.stop()
        listener.stop()


def test_to_server_survives_malformed_room_fields() -> None:
    """One junk LAN datagram must not kill the listener thread."""
    from massacre_rush.network.discovery import _to_server

    server = _to_server({
        "port": 8765, "name": "x",
        "rooms": [{"players": "many", "max": None}, {"players": True},
                  "junk", {"players": 2, "max": 4}],
    }, "192.168.1.9")
    assert server.port == 8765
    assert [r["players"] for r in server.rooms] == [0, 0, 2]
    assert _decode(json.dumps({"magic": BEACON_MAGIC, "port": True}).encode(),
                   BEACON_MAGIC) is None


def test_lan_server_label() -> None:
    server = discovery.LanServer("192.168.1.4", 8765, "Bro's arena",
                                 [{"code": "A"}, {"code": "B"}])
    assert "2 games" in server.label()
    assert server.url == "http://192.168.1.4:8765"
