"""Persistent config: platform paths, atomic saves, validation, tokens."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from massacre_rush.config import AppConfig, config_dir, config_path
from massacre_rush.constants import GameSettings


def test_default_platform_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MASSACRE_RUSH_CONFIG_DIR", raising=False)
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.setattr(sys, "platform", "linux")
    # as_posix() keeps this assertion valid on Windows runners too (where a
    # monkeypatched sys.platform still leaves pathlib using WindowsPath).
    assert config_dir().as_posix().endswith(".config/massacre-rush")

    monkeypatch.setenv("XDG_CONFIG_HOME", "/tmp/xdg-test")
    assert config_dir() == Path("/tmp/xdg-test/massacre-rush")

    monkeypatch.setattr(sys, "platform", "darwin")
    assert "Library/Application Support/massacre-rush" in config_dir().as_posix()

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("APPDATA", "C:/Users/Test/AppData/Roaming")
    assert "massacre-rush" in config_dir().as_posix()

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("MASSACRE_RUSH_CONFIG_DIR", "/tmp/override")
    assert config_dir() == Path("/tmp/override")
    assert config_path() == Path("/tmp/override/config.json")


def test_save_load_roundtrip(config_dir: Path) -> None:
    cfg = AppConfig(language="ru", player_name="Бро", resolution=[1600, 900],
                    sfx_volume=0.25, show_fps=True)
    cfg.remember_token("abcde", "secret-token")
    cfg.remember_server("192.168.1.5:8765")
    path = cfg.save()
    assert path.is_file()
    assert path == config_path()

    loaded = AppConfig.load()
    assert loaded.language == "ru"
    assert loaded.player_name == "Бро"
    assert loaded.resolution == [1600, 900]
    assert loaded.sfx_volume == 0.25
    assert loaded.show_fps is True
    assert loaded.resume_token("ABCDE") == "secret-token"
    assert loaded.recent_servers == ["192.168.1.5:8765"]
    assert not list(config_dir.glob(".config-*")), "atomic write left temp files"


def test_corrupt_or_partial_config_is_safe(config_dir: Path) -> None:
    config_dir.mkdir(parents=True, exist_ok=True)
    config_path().write_text("{not json", encoding="utf-8")
    assert AppConfig.load().language == "en"

    config_path().write_text('{"language": "de", "resolution": "nope", '
                             '"sfx_volume": 99, "unknown": 123}', encoding="utf-8")
    cfg = AppConfig.load()
    assert cfg.language == "en"
    assert cfg.resolution == [1280, 720]
    assert cfg.sfx_volume == 1.0

    config_path().write_text('["array"]', encoding="utf-8")
    assert AppConfig.load().player_name == "Player"


def test_validation_and_tokens() -> None:
    cfg = AppConfig.from_dict({
        "language": "klingon", "player_name": "   ", "ui_scale": 99,
        "crosshair": 500, "resolution": [10, 10], "host_settings": {"rounds": 999},
    })
    assert cfg.language == "en"
    assert cfg.player_name == "Player"
    assert cfg.ui_scale == 2.0
    assert cfg.crosshair == 7
    assert cfg.resolution == [960, 540]
    assert GameSettings.from_dict(cfg.host_settings).rounds == 21

    for i in range(20):
        cfg.remember_token(f"R{i:04d}", f"t{i}")
    assert len(cfg.resume_tokens) <= 16
    cfg.forget_token("R0001")
    assert cfg.resume_token("R0001") == ""


def test_recent_servers_are_unique_and_bounded() -> None:
    cfg = AppConfig()
    for i in range(20):
        cfg.remember_server(f"host{i}:8765")
    assert len(cfg.recent_servers) == 8
    assert cfg.last_server == "host19:8765"
    cfg.remember_server("host19:8765")
    assert cfg.recent_servers.count("host19:8765") == 1


def test_config_json_is_utf8(config_dir: Path) -> None:
    AppConfig(player_name="Привет").save()
    payload = config_path().read_text(encoding="utf-8")
    assert "Привет" in payload
    assert json.loads(payload)["version"] == 1
