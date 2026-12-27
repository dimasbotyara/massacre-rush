"""End-to-end networking: lobby, draft, snapshots, HTTP API and reconnects."""

from __future__ import annotations

import socket
import time
import urllib.request
from typing import Any

import pytest

from massacre_rush.constants import GameSettings
from massacre_rush.network import Ev, NetClient, start_server_thread


def free_tcp_port() -> int:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


class Recorder:
    """Collects every event so assertions do not depend on drain timing."""

    def __init__(self, client: NetClient) -> None:
        self.client = client
        self.events: list[tuple[str, Any]] = []

    def drain(self) -> None:
        self.events.extend(self.client.poll())

    def latest(self, event: str) -> Any:
        for name, data in reversed(self.events):
            if name == event:
                return data
        return None

    def has(self, event: str) -> bool:
        return any(name == event for name, _ in self.events)


def wait_for(recorders: list[Recorder], predicate, timeout: float = 8.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for recorder in recorders:
            recorder.drain()
        if predicate():
            return True
        time.sleep(0.04)
    return False


@pytest.fixture
def server():
    port = free_tcp_port()
    handle = start_server_thread(port=port, host="127.0.0.1",
                                 name="CI server", discovery=False)
    yield port, handle
    handle.stop()


def test_http_endpoints(server) -> None:
    port, _ = server
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=5) as response:
        assert response.read() == b"ok"
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/info", timeout=5) as response:
        import json

        info = json.load(response)
        assert info["app"] == "massacre-rush"
        assert info["port"] == port
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as response:
        assert b"Massacre Rush" in response.read()


def test_full_lobby_draft_and_reconnect_flow(server) -> None:
    port, _ = server
    url = f"http://127.0.0.1:{port}"
    host = NetClient()
    guest = NetClient()
    host_rec, guest_rec = Recorder(host), Recorder(guest)
    host.connect(url, name="Host")
    guest.connect(url, name="Guest")
    assert wait_for([host_rec, guest_rec],
                    lambda: host.connected and guest.connected), "clients did not connect"

    settings = GameSettings(mode="1v1", rounds=3, draft_time=20).to_dict()
    host.create_room(settings, "CI room")
    assert wait_for([host_rec], lambda: host_rec.latest(Ev.ROOM_STATE)), "no room state"
    code = host_rec.latest(Ev.ROOM_STATE)["code"]
    assert len(code) == 5
    token = host.token
    assert token

    guest.join_room(code, name="Guest")
    assert wait_for([host_rec, guest_rec],
                    lambda: len((guest_rec.latest(Ev.ROOM_STATE) or {}).get("players", [])) == 2), \
        "guest did not join"
    host.set_ready(True)
    guest.set_ready(True)
    time.sleep(0.25)
    host.start_match()
    assert wait_for([host_rec, guest_rec],
                    lambda: host_rec.has(Ev.GAME_DRAFT) and guest_rec.has(Ev.GAME_DRAFT)), \
        "draft offers were not delivered"

    host_cards = host_rec.latest(Ev.GAME_DRAFT)["cards"]
    guest_cards = guest_rec.latest(Ev.GAME_DRAFT)["cards"]
    assert len(host_cards) == len(guest_cards) == 3
    assert not ({c["id"] for c in host_cards} & {c["id"] for c in guest_cards})
    host.pick_upgrade(host_cards[0]["id"])
    guest.pick_upgrade(guest_cards[0]["id"])
    assert wait_for([host_rec],
                    lambda: (host_rec.latest(Ev.GAME_SNAPSHOT) or {}).get("p") == "fighting"), \
        "round did not start"
    assert wait_for([host_rec], lambda: host_rec.has(Ev.GAME_MAP)), "static map not sent"
    snapshot = host_rec.latest(Ev.GAME_SNAPSHOT)
    assert len(snapshot["pl"]) == 2
    assert snapshot["r"] == 1
    assert snapshot["z"]["t0"] == 105

    # ---- reconnect with the saved resume token --------------------------
    guest_id = guest.player_id
    guest_token = guest.token
    guest.disconnect()
    time.sleep(0.3)
    returned = NetClient()
    returned_rec = Recorder(returned)
    returned.connect(url, name="Guest", room=code, token=guest_token)
    assert wait_for([returned_rec],
                    lambda: (returned_rec.latest(Ev.WELCOME) or {}).get("resumed")), \
        "server did not restore the reconnecting player"
    assert returned.player_id == guest_id
    assert wait_for([returned_rec], lambda: returned_rec.has(Ev.GAME_FULL_STATE)), \
        "full state missing after reconnect"
    state = returned_rec.latest(Ev.GAME_FULL_STATE)
    assert state["snapshot"]["p"] == "fighting"
    assert state["map"] is not None
    assert state["settings"]["mode"] == "1v1"
    assert returned_rec.latest(Ev.ROOM_STATE)["you"] == guest_id

    for client in (host, guest, returned):
        client.disconnect()


def test_room_settings_and_team_validation(server) -> None:
    port, _ = server
    url = f"http://127.0.0.1:{port}"
    host = NetClient()
    rec = Recorder(host)
    host.connect(url, name="Host")
    assert wait_for([rec], lambda: host.connected)
    host.create_room(GameSettings(mode="1v1", rounds=3).to_dict())
    assert wait_for([rec], lambda: rec.latest(Ev.ROOM_STATE))
    host.update_settings({"mode": "2v2", "rounds": 7, "bogus": 1})
    assert wait_for([rec],
                    lambda: (rec.latest(Ev.ROOM_STATE) or {}).get("settings", {}).get("mode")
                    == "2v2")
    state = rec.latest(Ev.ROOM_STATE)
    assert state["settings"]["rounds"] == 7
    assert state["max_players"] == 4
    assert "bogus" not in state["settings"]
    host.join_room("ZZZZZ")  # a second, invalid join -> error event
    assert wait_for([rec], lambda: rec.latest(Ev.ROOM_ERROR) is not None)
    host.disconnect()


def test_host_custom_file_map_streams_to_everyone(server, tmp_path,
                                                  monkeypatch) -> None:
    """A map created on the host's computer is playable with other players."""
    from massacre_rush import mapstore
    from massacre_rush.world import FLOOR_ART, World

    monkeypatch.setenv("MASSACRE_RUSH_CONFIG_DIR", str(tmp_path))
    world = World(seed=0, fixed=True)
    world.floors = ["grass"] * len(world.floors)  # unmistakable marker
    mapstore.save_map("party", world.to_map_data("party"))

    port, _ = server
    url = f"http://127.0.0.1:{port}"
    host, guest = NetClient(), NetClient()
    host_rec, guest_rec = Recorder(host), Recorder(guest)
    host.connect(url, name="Host")
    guest.connect(url, name="Guest")
    assert wait_for([host_rec, guest_rec],
                    lambda: host.connected and guest.connected), "no connect"

    settings = GameSettings(mode="1v1", rounds=1, draft_time=20,
                            map_mode="file", map_name="party").to_dict()
    host.create_room(settings, "File map room")
    assert wait_for([host_rec], lambda: host_rec.latest(Ev.ROOM_STATE))
    code = host_rec.latest(Ev.ROOM_STATE)["code"]

    guest.join_room(code, name="Guest")
    assert wait_for([host_rec, guest_rec],
                    lambda: len((guest_rec.latest(Ev.ROOM_STATE) or {})
                                .get("players", [])) == 2), "guest did not join"
    host.set_ready(True)
    guest.set_ready(True)
    time.sleep(0.25)
    host.start_match()
    assert wait_for([host_rec, guest_rec],
                    lambda: host_rec.has(Ev.GAME_DRAFT)
                    and guest_rec.has(Ev.GAME_DRAFT)), "no draft"
    host.pick_upgrade(host_rec.latest(Ev.GAME_DRAFT)["cards"][0]["id"])
    guest.pick_upgrade(guest_rec.latest(Ev.GAME_DRAFT)["cards"][0]["id"])

    assert wait_for([host_rec, guest_rec],
                    lambda: host_rec.has(Ev.GAME_MAP)
                    and guest_rec.has(Ev.GAME_MAP)), "map not streamed"
    payload = guest_rec.latest(Ev.GAME_MAP)
    grass_idx = FLOOR_ART.index("grass")
    assert all(value // 4 == grass_idx for value in payload["f"]), \
        "the guest must be playing the host's custom map"

    for client in (host, guest):
        client.disconnect()


def test_training_host_can_play_for_team_b(server) -> None:
    """Regression: training always put the human on ALPHA.  With
    ``player_team=1`` a 1v2 must field the human on BRAVO (the two-man
    side), with bots filling the ALPHA slot and the second BRAVO slot."""
    port, _ = server
    url = f"http://127.0.0.1:{port}"
    host = NetClient()
    rec = Recorder(host)
    host.connect(url, name="Host")
    assert wait_for([rec], lambda: host.connected), "host did not connect"

    settings = GameSettings(mode="1v2", rounds=1, draft_time=20,
                            training=True, player_team=1).to_dict()
    host.create_room(settings, "Training B")
    assert wait_for([rec], lambda: rec.latest(Ev.ROOM_STATE)), "no room state"
    state = rec.latest(Ev.ROOM_STATE)
    me = next(p for p in state["players"] if p["id"] == state["you"])
    assert me["team"] == 1 and me["slot"] == 0, "host did not start on BRAVO"

    host.start_match()
    assert wait_for([rec], lambda: len(
        (rec.latest(Ev.ROOM_STATE) or {}).get("players", [])) == 3), \
        "training bots were not filled in"
    players = rec.latest(Ev.ROOM_STATE)["players"]
    humans = [p for p in players if not p["bot"]]
    bots = [p for p in players if p["bot"]]
    assert len(humans) == 1 and humans[0]["team"] == 1
    assert sorted(b["team"] for b in bots) == [0, 1], \
        "1v2 BRAVO training must field one ALPHA bot and one BRAVO bot"

    host.pick_upgrade(rec.latest(Ev.GAME_DRAFT)["cards"][0]["id"])
    assert wait_for([rec], lambda: (rec.latest(Ev.GAME_SNAPSHOT) or {}).get("p")
                    == "fighting"), "round did not start"
    snapshot = rec.latest(Ev.GAME_SNAPSHOT)
    me = next(p for p in snapshot["pl"] if p["i"] == host.player_id)
    assert me["tm"] == 1, "the human spawned on the wrong side"
    host.disconnect()


def test_room_lobby_resets_a_finished_match(server) -> None:
    """BACK TO LOBBY after game_over returns the room to the lobby
    (bots removed, ready flags cleared) instead of leaving the room."""
    import asyncio

    from massacre_rush.network.server import GameServer, Member, Room, Session
    from massacre_rush.simulation import Simulation

    game_server = GameServer(host="127.0.0.1", port=0, discovery=False)
    emitted: list[tuple] = []

    async def fake_emit(*args: Any, **kwargs: Any) -> None:
        emitted.append(args)

    game_server.sio.emit = fake_emit  # type: ignore[method-assign]

    host = Member(id="host1", name="Host", team=0, slot=0, token="tok",
                  sid="sid-host", ready=True, connected=True, is_host=True)
    room = Room("ABCDE", GameSettings(training=True, mode="1v1"), host,
                "test", 8765)
    bot = Member(id="bot-ABCDE-1", name="BOT 1", team=1, slot=0, token="",
                 ready=True, connected=True, is_bot=True)
    room.members[bot.id] = bot
    sim = Simulation(GameSettings(training=True, mode="1v1"), [
        {"id": "host1", "name": "Host", "team": 0},
        {"id": "bot-ABCDE-1", "name": "BOT 1", "team": 1, "is_bot": True},
    ], match_seed=7)
    sim.phase = "game_over"
    room.sim = sim
    room.phase = "game_over"
    game_server.rooms["ABCDE"] = room
    game_server.sessions["sid-host"] = Session(
        sid="sid-host", client_id="host1", name="Host", room="ABCDE",
        pid="host1")

    asyncio.run(game_server.on_room_lobby("sid-host"))
    assert room.sim is None and room.phase == "lobby"
    assert [m.id for m in room.players()] == ["host1"], "bots must be removed"
    assert room.members["host1"].ready is False
    assert any(args and args[0] == Ev.ROOM_STATE for args in emitted), \
        "clients were never told the room is a lobby again"

    # spectators and mid-match rooms cannot trigger it
    spectator = Member(id="spec1", name="Viewer", team=-1, slot=-1,
                       token="tok2", sid="sid-spec", is_spectator=True)
    room.members[spectator.id] = spectator
    game_server.sessions["sid-spec"] = Session(
        sid="sid-spec", client_id="spec1", name="Viewer", room="ABCDE",
        pid="spec1")
    room.sim = sim
    room.phase = "game_over"
    asyncio.run(game_server.on_room_lobby("sid-spec"))
    assert room.sim is sim, "a spectator reset the match"

    # ...and a spectator still cannot claim a team slot (lobby UI hides
    # the button, but the server must not trust that).
    room.sim = None
    room.phase = "lobby"
    asyncio.run(game_server.on_room_team("sid-spec", {"team": 0, "slot": 0}))
    assert spectator.team == -1 and spectator.slot == -1
    asyncio.run(game_server.on_room_team("sid-host", {"team": 1, "slot": 0}))
    assert host.team == 1 and host.slot == 0, "the host may switch teams"

    # A lobby mode change rebalances slots but must keep the training
    # host on the side they picked, not snap them back to ALPHA.
    room.settings = GameSettings(training=True, mode="1v2", player_team=1)
    host.team, host.slot = 0, 0
    room.rebalance()
    assert (host.team, host.slot) == (1, 0), "rebalance overrode player_team"
