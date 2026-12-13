"""Brutal end-to-end: 4 live clients, lossy links, mid-combat reconnects, FPS."""

from __future__ import annotations

import math
import random
import socket
import statistics
import time
from typing import Any

import pytest

from massacre_rush.constants import GameSettings, InputState
from massacre_rush.network import Ev, NetClient, start_server_thread
from massacre_rush.network.server import ServerHandle
from massacre_rush.render import AssetStore, Renderer
from massacre_rush.render.hud import HUD
from massacre_rush.simulation import Simulation
from massacre_rush.world import World


def free_tcp_port() -> int:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


class Recorder:
    def __init__(self, client: NetClient) -> None:
        self.client = client
        self.events: list[tuple[str, Any]] = []
        self.dropped = 0

    def drain(self, loss: float = 0.0, rng: random.Random | None = None) -> None:
        for event, data in self.client.poll():
            if rng is not None and loss and rng.random() < loss:
                self.dropped += 1
                continue
            self.events.append((event, data))

    def latest(self, event: str) -> Any:
        for name, data in reversed(self.events):
            if name == event:
                return data
        return None

    def has(self, event: str) -> bool:
        return any(name == event for name, _ in self.events)


def wait_for(recorders: list[Recorder], predicate, timeout: float = 12.0,
             loss: float = 0.0, rng: random.Random | None = None) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for recorder in recorders:
            recorder.drain(loss, rng)
        if predicate():
            return True
        time.sleep(0.03)
    return False


def connect_all(url: str, count: int) -> tuple[list[NetClient], list[Recorder]]:
    clients = [NetClient() for _ in range(count)]
    recorders = [Recorder(client) for client in clients]
    for index, client in enumerate(clients):
        client.connect(url, name=f"Player {index + 1}")
    assert wait_for(recorders,
                    lambda: all(client.connected for client in clients)), \
        "one or more clients failed to connect"
    return clients, recorders


def disconnect_all(*clients: NetClient) -> None:
    for client in clients:
        client.disconnect()


@pytest.fixture
def server():
    port = free_tcp_port()
    handle = start_server_thread(port=port, host="127.0.0.1",
                                 name="Brutal CI", discovery=False)
    yield port, handle
    handle.stop()


def make_snapshot(count: int = 4) -> dict[str, Any]:
    settings = GameSettings(mode="2v2" if count == 4 else "1v1",
                            zone_enabled=False)
    members = [
        {"id": f"p{i}", "name": f"Player {i + 1}",
         "team": i % 2, "is_bot": i > 0}
        for i in range(count)
    ]
    sim = Simulation(settings, members, match_seed=9)
    sim.begin_fighting()
    for player in sim.players.values():
        player.hp = max(1.0, 160.0 - player.team * 27.0)
        player.kills = player.slot if hasattr(player, "slot") else 0
        player.deaths = 0
        player.assists = 2
        player.damage_dealt = 420.0
    snapshot = sim.snapshot()
    snapshot["kf"] = [
        {"id": 1, "k": "Player 1", "v": "Player 2", "i": "crosshair",
         "w": "bullet", "kt": 0, "vt": 1, "t": 10.0, "r": 1},
    ]
    return snapshot


def test_four_live_clients_draft_and_spectate_mid_combat(server) -> None:
    port, _ = server
    url = f"http://127.0.0.1:{port}"
    clients, recorders = connect_all(url, 4)
    watcher = NetClient()
    watcher_rec = Recorder(watcher)
    watcher.connect(url, name="Voyeur")
    assert wait_for([watcher_rec], lambda: watcher.connected)

    clients[0].create_room(GameSettings(mode="2v2", rounds=3,
                                        draft_time=30).to_dict(),
                           "Four player chaos")
    assert wait_for(recorders[:1],
                    lambda: (recorders[0].latest(Ev.ROOM_STATE) or {}).get("code"))
    code = recorders[0].latest(Ev.ROOM_STATE)["code"]
    for index, client in enumerate(clients[1:], 1):
        client.join_room(code, name=f"Player {index + 1}")
    assert wait_for(recorders,
                    lambda: all(len((rec.latest(Ev.ROOM_STATE) or {})
                                    .get("players", [])) == 4 for rec in recorders)), \
        "all four clients did not see the full lobby"
    for client in clients:
        client.set_ready(True)
    time.sleep(0.3)
    clients[0].start_match()
    assert wait_for(recorders,
                    lambda: all(rec.has(Ev.GAME_DRAFT) for rec in recorders)), \
        "not every player received a draft"

    all_cards: list[str] = []
    for client, rec in zip(clients, recorders):
        cards = rec.latest(Ev.GAME_DRAFT)["cards"]
        assert len(cards) == 3
        all_cards.extend(card["id"] for card in cards)
        client.pick_upgrade(cards[0]["id"])
    assert len(set(all_cards)) == 12, "four drafts must not share upgrade cards"
    assert wait_for(recorders,
                    lambda: all((rec.latest(Ev.GAME_SNAPSHOT) or {}).get("p")
                                == "fighting" for rec in recorders)), \
        "2v2 round did not start for every client"
    assert wait_for(recorders, lambda: all(rec.has(Ev.GAME_MAP) for rec in recorders))

    # Combat inputs are flowing; join a fifth client as a mid-match spectator.
    for index, client in enumerate(clients):
        client.send_input(InputState(mx=math.cos(index), my=math.sin(index),
                                     ax=1.0, ay=0.0, shoot=True, seq=index))
    watcher.spectate_room(code)
    assert watcher.is_spectator
    assert wait_for([watcher_rec],
                    lambda: (watcher_rec.latest(Ev.ROOM_STATE) or {})
                    .get("spectating") is True), "spectator join was rejected"
    assert wait_for([watcher_rec], lambda: watcher_rec.has(Ev.GAME_FULL_STATE)), \
        "spectator did not receive a live full state"
    assert wait_for([watcher_rec],
                    lambda: (watcher_rec.latest(Ev.GAME_SNAPSHOT) or {})
                    .get("p") == "fighting"), "spectator is not receiving snapshots"
    assert len((watcher_rec.latest(Ev.GAME_FULL_STATE) or {})
               .get("snapshot", {}).get("pl", [])) == 4
    assert wait_for(recorders[:1],
                    lambda: len((recorders[0].latest(Ev.ROOM_STATE) or {})
                                .get("spectators", [])) == 1), \
        "players were not told about the spectator"

    disconnect_all(*clients, watcher)


def test_packet_loss_still_delivers_authoritative_snapshots(server) -> None:
    port, _ = server
    url = f"http://127.0.0.1:{port}"
    clients, recorders = connect_all(url, 4)
    clients[0].create_room(GameSettings(mode="2v2", training=True,
                                        bot_difficulty="easy",
                                        zone_enabled=False).to_dict(),
                           "Lossy training")
    assert wait_for(recorders[:1],
                    lambda: (recorders[0].latest(Ev.ROOM_STATE) or {}).get("code"))
    code = recorders[0].latest(Ev.ROOM_STATE)["code"]
    for index, client in enumerate(clients[1:], 1):
        client.join_room(code, name=f"Lossy {index + 1}")
    assert wait_for(recorders,
                    lambda: all(len((rec.latest(Ev.ROOM_STATE) or {})
                                    .get("players", [])) == 4 for rec in recorders))
    clients[0].start_match()
    assert wait_for(recorders, lambda: all(rec.has(Ev.GAME_DRAFT) for rec in recorders))
    for client, rec in zip(clients, recorders):
        cards = rec.latest(Ev.GAME_DRAFT)["cards"]
        if cards:
            client.pick_upgrade(cards[0]["id"])

    # Drop a third of snapshots at the application boundary; server keeps running.
    rng = random.Random(1337)
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        for rec in recorders:
            rec.drain(loss=0.33, rng=rng)
        time.sleep(0.02)
    delivered = sum(1 for name, _ in recorders[0].events
                    if name == Ev.GAME_SNAPSHOT)
    assert delivered >= 8, f"only {delivered} snapshots survived packet loss"
    assert sum(rec.dropped for rec in recorders) > 0
    assert all((rec.latest(Ev.GAME_SNAPSHOT) or {}).get("p") == "fighting"
               for rec in recorders), "interpolation state broke under loss"
    assert all(len((rec.latest(Ev.GAME_SNAPSHOT) or {}).get("pl", [])) == 4
               for rec in recorders)
    disconnect_all(*clients)


def test_mid_combat_reconnect_restores_killfeed_and_live_round(server) -> None:
    port, _ = server
    url = f"http://127.0.0.1:{port}"
    clients, recorders = connect_all(url, 4)
    clients[0].create_room(GameSettings(mode="2v2", rounds=5,
                                        zone_enabled=False).to_dict(),
                           "Reconnect in the fire")
    assert wait_for(recorders[:1],
                    lambda: (recorders[0].latest(Ev.ROOM_STATE) or {}).get("code"))
    code = recorders[0].latest(Ev.ROOM_STATE)["code"]
    for index, client in enumerate(clients[1:], 1):
        client.join_room(code, name=f"Player {index + 1}")
    assert wait_for(recorders,
                    lambda: all(len((rec.latest(Ev.ROOM_STATE) or {})
                                    .get("players", [])) == 4 for rec in recorders))
    for client in clients:
        client.set_ready(True)
    time.sleep(0.3)
    clients[0].start_match()
    assert wait_for(recorders, lambda: all(rec.has(Ev.GAME_DRAFT) for rec in recorders))
    for client, rec in zip(clients, recorders):
        cards = rec.latest(Ev.GAME_DRAFT)["cards"]
        client.pick_upgrade(cards[0]["id"])
    assert wait_for(recorders,
                    lambda: (recorders[0].latest(Ev.GAME_SNAPSHOT) or {})
                    .get("p") == "fighting")

    # Produce an actual kill while bullets are flying, then sever a combatant.
    with handle_lock(server[1]):
        room = next(iter(server[1].server.rooms.values()))
        sim = room.sim
        assert sim is not None
        attacker = next(p for p in sim.players.values() if p.team == 0)
        victim = next(p for p in sim.players.values() if p.team == 1)
        victim.stats.armor = 0.0
        victim.stats.dodge = 0.0
        victim.stats.damage_taken = 1.0
        sim.damage(victim, 10000.0, attacker, kind="bullet")
    assert wait_for(recorders,
                    lambda: any((rec.latest(Ev.GAME_SNAPSHOT) or {}).get("kf")
                                for rec in recorders)), \
        "kill feed was not broadcast during combat"

    departing = clients[3]
    old_id, old_token = departing.player_id, departing.token
    departing.disconnect()
    time.sleep(0.4)
    returned = NetClient()
    returned_rec = Recorder(returned)
    returned.connect(url, name="Player 4", room=code, token=old_token)
    assert wait_for([returned_rec],
                    lambda: (returned_rec.latest(Ev.WELCOME) or {}).get("resumed")), \
        "mid-combat reconnect did not resume the slot"
    assert returned.player_id == old_id
    assert wait_for([returned_rec], lambda: returned_rec.has(Ev.GAME_FULL_STATE))
    full = returned_rec.latest(Ev.GAME_FULL_STATE)
    assert full["snapshot"]["p"] == "fighting"
    assert full["snapshot"]["kf"], "kill feed lost in the reconnect snapshot"
    assert any(not player.get("a", True)
               for player in full["snapshot"]["pl"]), "dead victim state was lost"
    assert wait_for([returned_rec],
                    lambda: len([name for name, _ in returned_rec.events
                                 if name == Ev.GAME_SNAPSHOT]) >= 2), \
        "resumed client stopped receiving live snapshots"
    assert wait_for(recorders[:3],
                    lambda: all(member.get("connected", True)
                                for member in (recorders[0].latest(Ev.ROOM_STATE)
                                               or {}).get("players", []))), \
        "lobby still shows the resumed player as offline"

    disconnect_all(*clients[:3], returned)


class handle_lock:
    """Expose the authoritative game objects without racing the tick loop."""

    def __init__(self, handle: ServerHandle) -> None:
        self.handle = handle

    def __enter__(self):
        self.handle.server.lock.acquire()
        return self.handle.server

    def __exit__(self, *_args) -> None:
        self.handle.server.lock.release()


def test_training_host_auto_fills_bots(server) -> None:
    port, _ = server
    url = f"http://127.0.0.1:{port}"
    client = NetClient()
    rec = Recorder(client)
    client.connect(url, name="Solo")
    assert wait_for([rec], lambda: client.connected)
    client.create_room(GameSettings(mode="1v2", training=True,
                                    bot_difficulty="hard").to_dict(),
                       "Bot arena")
    assert wait_for([rec], lambda: rec.latest(Ev.ROOM_STATE))
    client.start_match()
    assert wait_for([rec], lambda: rec.has(Ev.GAME_DRAFT))
    cards = rec.latest(Ev.GAME_DRAFT)["cards"]
    assert cards
    client.pick_upgrade(cards[0]["id"])
    assert wait_for([rec],
                    lambda: (rec.latest(Ev.GAME_SNAPSHOT) or {}).get("p")
                    == "fighting"), "training match never started"
    assert wait_for([rec], lambda: rec.has(Ev.GAME_MAP))
    assert "b" not in rec.latest(Ev.GAME_MAP)
    snapshot = rec.latest(Ev.GAME_SNAPSHOT)
    assert len(snapshot["pl"]) == 3
    assert sum(1 for p in snapshot["pl"] if p.get("bt")) == 2
    client.disconnect()


def test_fps_benchmark_big_map_dynamic_cache(headless_display) -> None:
    """The 1920×1280 map is baked once; 4 players + bullets must stay fast."""
    import pygame

    surface = headless_display
    assets = AssetStore()
    renderer = Renderer(assets)
    hud = HUD(assets)
    world = World(seed=2026)
    renderer.set_map(world.to_dict())
    baked = renderer.static
    assert baked is not None
    snapshot = make_snapshot(4)
    # wire format: [id, x, y, vx, vy, team, radius, kind, crit]
    snapshot["b"] = [[i, i * 20.0 % 1900, 100 + i * 37 % 1000,
                      math.cos(i * 0.2), math.sin(i * 0.2), i % 2, 3.0,
                      "normal", i % 5 == 0]
                     for i in range(90)]
    snapshot["fx"] = [{"x": 100 + i, "y": 200 + i, "t": "spark"} for i in range(40)]
    clock = pygame.time.Clock()
    samples: list[float] = []
    for frame in range(100):
        snapshot["t"] = 20.0 + frame * 0.016
        started = time.perf_counter()
        renderer.draw(surface, snapshot, "p0",
                      mouse=(640 + frame % 50, 360))
        hud.draw(surface, snapshot, "p0", {
            "ping": 24, "fps": 60, "show_fps": True, "rounds": 5,
            "build": {"sharp_edge": 2, "extra_heart": 1},
            "scoreboard": frame >= 50, "spectating": False,
            "spectate_target": "", "spectators": 1, "training": False,
        }, 0.016)
        pygame.display.flip()
        samples.append((time.perf_counter() - started) * 1000.0)
        clock.tick(0)
    assert renderer.static is baked, "static layer was rebaked every frame"
    median = statistics.median(samples)
    p95 = sorted(samples)[94]
    assert median < 16.6, f"median frame {median:.1f} ms is too slow for 60 FPS"
    assert p95 < 33.0, f"p95 frame {p95:.1f} ms is too slow"
