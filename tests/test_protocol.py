"""Address parsing, URL builders, settings validation, wire payloads."""

from __future__ import annotations

import pytest

from massacre_rush.constants import GameSettings, InputState, seed_from_text
from massacre_rush.network.protocol import (
    Ev,
    build_url,
    decode_snapshot,
    invite_url,
    normalize_room_code,
    parse_address,
    server_info,
)


@pytest.mark.parametrize("text,expected", [
    ("192.168.1.10:8765", ("192.168.1.10", 8765, "")),
    ("localhost", ("127.0.0.1", 8765, "")),
    ("my-pc", ("my-pc", 8765, "")),
    ("http://192.168.0.5:9000/ABCDE", ("192.168.0.5", 9000, "ABCDE")),
    ("http://host:8765/ROOMCODE/", ("host", 8765, "ROOMC")),
    ("ABCDE@192.168.0.5:9000", ("192.168.0.5", 9000, "ABCDE")),
    ("ws://example.com:1234", ("example.com", 1234, "")),
    ("[::1]:9000", ("[::1]", 9000, "")),
])
def test_parse_address(text: str, expected: tuple) -> None:
    assert parse_address(text) == expected


@pytest.mark.parametrize("text", ["", "::::", "host:99999", "http://", "a b c"])
def test_parse_address_rejects_junk(text: str) -> None:
    with pytest.raises(ValueError):
        parse_address(text)


def test_url_helpers() -> None:
    assert build_url("127.0.0.1", 8765) == "http://127.0.0.1:8765"
    assert build_url("::1", 9000) == "http://[::1]:9000"
    assert invite_url("192.168.0.5", 8765, "ABCDE") == \
        "http://192.168.0.5:8765/ABCDE"
    assert normalize_room_code(" ab12x ") == "AB12X"
    info = server_info("Test", 2, 3, 8765)
    assert info["rooms"] == 2 and info["players"] == 3
    assert Ev.GAME_SNAPSHOT == "game:snapshot"


def test_extra_content_settings_and_wire_payloads() -> None:
    settings = GameSettings(training=True, bot_difficulty="hard")
    payload = settings.to_dict()
    assert "biome" not in payload, "biomes were removed from the settings"
    assert payload["training"] is True
    assert payload["bot_difficulty"] == "hard"
    restored = GameSettings.from_dict({
        **payload, "biome": "not-a-biome", "bot_difficulty": "impossible"})
    assert not hasattr(restored, "biome"), "legacy biome keys must be ignored"
    assert restored.bot_difficulty == "normal"
    assert Ev.ROOM_SPECTATE == "room:spectate"
    assert decode_snapshot({"kf": "junk"})["kf"] == []


def test_settings_validation_and_updates() -> None:
    settings = GameSettings()
    assert settings.team_sizes == (1, 1)
    assert settings.max_players == 2
    assert GameSettings(mode="1v2").team_sizes == (1, 2)
    assert GameSettings(mode="2v2").max_players == 4
    # hand-built village by default; custom seeds accept letters and stay put
    assert GameSettings().map_mode == "fixed"
    assert GameSettings(map_mode="fixed").resolve_match_seed() == 0
    custom = GameSettings(map_mode="custom", map_seed="лесная тропа")
    assert custom.resolve_match_seed() == seed_from_text("лесная тропа")
    assert GameSettings.from_dict({"map_mode": "bogus"}).map_mode == "fixed"
    assert GameSettings.from_dict({"map_mode": "file"}).map_mode == "file"
    custom_map = GameSettings(map_mode="file", map_name="моя карта")
    assert custom_map.map_name == "моя карта"
    assert custom_map.resolve_match_seed() == 0

    updated = settings.sanitized_update({
        "rounds": 999, "mode": "bogus", "upgrade_choices": 1,
        "zone_speed": -5, "round_time": 42, "unknown_key": "ignored",
    })
    assert updated.rounds == 21
    assert updated.mode == "1v1"
    assert updated.upgrade_choices == 2
    assert updated.zone_speed == 0.25
    assert updated.round_time == 120.0
    assert "unknown_key" not in updated.to_dict()
    assert GameSettings.from_dict(None).mode == "1v1"


def test_input_state_roundtrip_and_normalisation() -> None:
    state = InputState(mx=0.6, my=-0.8, ax=1, ay=0, shoot=True, dash=True, seq=7)
    restored = InputState.from_dict(state.to_dict())
    assert restored.shoot and restored.dash and restored.seq == 7
    assert abs(restored.mx - 0.6) < 1e-3
    assert abs(restored.ay) < 1e-3
    oversized = InputState.from_dict({"m": [5, 5], "a": [1, 0], "s": 3})
    assert oversized.mx ** 2 + oversized.my ** 2 <= 1.001
    assert InputState.from_dict(None).seq == 0


def test_decode_snapshot_is_defensive() -> None:
    assert decode_snapshot("not a dict") == {}
    snapshot = decode_snapshot({
        "p": "fighting", "pl": [{"i": "a"}, 123],
        "b": [[1, 2, 3], "junk"], "z": [], "res": "junk", "sc": [2, 1],
        "kf": [{"id": 1, "k": "A", "v": "B"}, "junk"],
    })
    assert snapshot["p"] == "fighting"
    assert len(snapshot["pl"]) == 1
    assert len(snapshot["b"]) == 1
    assert len(snapshot["kf"]) == 1
    assert snapshot["z"] == {}
    assert snapshot["res"] is None
    assert snapshot["sc"] == [2, 1]


def test_wire_decoders_survive_malformed_payloads() -> None:
    """Junk over the wire must fall back to defaults, never crash the
    client/server loop (these all raised before)."""
    snapshot = decode_snapshot({
        "p": "fighting", "r": "abc", "pt": "soon", "rt": None,
        "sc": "ab", "pl": 123, "b": "junk", "m": None, "o": {"x": 1},
    })
    assert snapshot["r"] == 1
    assert snapshot["pt"] == 0.0 and snapshot["rt"] == 300.0
    assert snapshot["sc"] == [0, 0]
    assert snapshot["pl"] == [] and snapshot["b"] == []
    # a one-element score list must still pad out (HUD indexes sc[1])
    assert decode_snapshot({"sc": [3]})["sc"] == [3, 0]
    assert decode_snapshot({"sc": ["x", 2.9]})["sc"] == [0, 2]

    for junk in ([1, 2], "junk", 42, {"m": "junk", "a": [None, "y"], "s": "abc"},
                 {"m": [float("nan"), float("inf")], "a": [0, 0]}):
        state = InputState.from_dict(junk)  # must not raise
        assert state.mx == state.mx and abs(state.mx) != float("inf")
        assert state.seq == 0 or isinstance(state.seq, int)
    assert InputState.from_dict({"m": [9, 9], "s": "12"}).seq == 12

    for junk in ([1], "settings", 7, {"rounds": float("inf"), "player_team": 7},
                 {"player_team": True}):
        settings = GameSettings.from_dict(junk)  # must not raise
        assert settings.rounds == 5
        assert settings.player_team == 0
    training = GameSettings.from_dict({"training": True, "player_team": 1})
    assert training.player_team == 1
    assert GameSettings(training=True, player_team=1).to_dict()["player_team"] == 1
    assert Ev.ROOM_LOBBY == "room:lobby"

    # numeric fields the renderer/HUD float()-cast are coerced at the
    # trust boundary, so junk positions/health cannot crash a frame
    snap = decode_snapshot({
        "pl": [{"i": "a", "x": "east", "y": None, "h": float("inf")}],
        "b": [[["unhashable"], "left", None, "vx", "vy", 0, "big"]],
        "m": [[1, {}, "up", "soon"]],
        "z": {"x": "here", "r": None, "a": 1},
        "kf": [{"id": 1, "t": "just now"}],
    })
    assert snap["pl"][0]["x"] == 0.0 and snap["pl"][0]["h"] == 0.0
    assert snap["b"][0][0] == 0 and snap["b"][0][1] == 0.0
    assert snap["b"][0][6] == 0.0 and snap["m"][0][3] == 0.0
    assert snap["z"]["x"] == 0.0 and snap["z"]["r"] == 0.0
    assert snap["kf"][0]["t"] == 0.0
