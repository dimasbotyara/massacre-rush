"""Persistent user configuration.

Config is stored as a single JSON file in the platform's standard user config
directory:

* Linux / other Unix : ``$XDG_CONFIG_HOME/massacre-rush/config.json``
                       (default ``~/.config/massacre-rush/config.json``)
* macOS              : ``~/Library/Application Support/massacre-rush/config.json``
* Windows            : ``%APPDATA%\\massacre-rush\\config.json``

``MASSACRE_RUSH_CONFIG_DIR`` overrides the directory (used by tests and by
portable installs).  Writes are atomic so a crash can never corrupt settings,
and a corrupt/unknown field simply falls back to its default.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .constants import APP_ID, GameSettings

CONFIG_FILENAME = "config.json"
CONFIG_VERSION = 1
OVERRIDE_ENV = "MASSACRE_RUSH_CONFIG_DIR"


def config_dir() -> Path:
    """Return (but do not create) the platform-specific config directory."""
    override = os.environ.get(OVERRIDE_ENV)
    if override:
        return Path(override).expanduser()
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / APP_ID
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_ID
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / APP_ID


def config_path() -> Path:
    return config_dir() / CONFIG_FILENAME


@dataclass
class AppConfig:
    """User preferences.  All fields must be JSON-serialisable."""

    version: int = CONFIG_VERSION
    language: str = "en"
    player_name: str = "Player"
    resolution: list[int] = field(default_factory=lambda: [1280, 720])
    fullscreen: bool = False
    ui_scale: float = 1.0
    sfx_volume: float = 0.6
    music_volume: float = 0.35
    show_fps: bool = False
    show_damage_numbers: bool = True
    screen_shake: bool = True
    crosshair: int = 0
    last_server: str = "127.0.0.1:8765"
    recent_servers: list[str] = field(default_factory=list)
    # room code -> secret resume token, used for automatic reconnects
    resume_tokens: dict[str, str] = field(default_factory=dict)
    host_settings: dict[str, Any] = field(default_factory=lambda: GameSettings().to_dict())
    keybindings: dict[str, str] = field(default_factory=lambda: {
        "up": "w", "down": "s", "left": "a", "right": "d",
        "dash": "space", "shoot": "mouse0", "pause": "escape",
    })

    # -- serialisation -----------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> "AppConfig":
        raw = raw or {}
        defaults = cls()
        known = {f: defaults.__dict__[f] for f in defaults.__dict__}
        for key in known:
            if key in raw and raw[key] is not None:
                value = raw[key]
                expected = known[key]
                if isinstance(expected, bool):
                    value = bool(value)
                elif isinstance(expected, int) and not isinstance(expected, bool):
                    try:
                        value = int(value)
                    except (TypeError, ValueError):
                        value = expected
                elif isinstance(expected, float):
                    try:
                        value = float(value)
                    except (TypeError, ValueError):
                        value = expected
                elif isinstance(expected, str):
                    value = str(value)
                elif isinstance(expected, list) and not isinstance(value, list):
                    value = expected
                elif isinstance(expected, dict) and not isinstance(value, dict):
                    value = expected
                known[key] = value
        cfg = cls(**known)
        cfg.validate()
        return cfg

    def validate(self) -> None:
        if self.language not in ("en", "ru"):
            self.language = "en"
        self.player_name = (self.player_name or "Player").strip()[:18] or "Player"
        if len(self.resolution) != 2:
            self.resolution = [1280, 720]
        self.resolution = [max(960, min(3840, int(self.resolution[0]))),
                           max(540, min(2160, int(self.resolution[1])))]
        self.ui_scale = max(0.75, min(2.0, float(self.ui_scale)))
        self.sfx_volume = max(0.0, min(1.0, float(self.sfx_volume)))
        self.music_volume = max(0.0, min(1.0, float(self.music_volume)))
        self.crosshair = max(0, min(7, int(self.crosshair)))
        self.version = CONFIG_VERSION
        self.host_settings = GameSettings.from_dict(self.host_settings).to_dict()

    # -- persistence -------------------------------------------------------
    @classmethod
    def load(cls, path: Path | None = None) -> "AppConfig":
        path = Path(path) if path else config_path()
        try:
            with path.open("r", encoding="utf-8") as handle:
                data = json.load(handle)
            if not isinstance(data, dict):
                raise ValueError("config root is not an object")
            return cls.from_dict(data)
        except (OSError, ValueError, json.JSONDecodeError):
            return cls()

    def save(self, path: Path | None = None) -> Path:
        """Atomically write the config; returns the path written."""
        path = Path(path) if path else config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(self.to_dict(), ensure_ascii=False, indent=2, sort_keys=True)
        fd, tmp = tempfile.mkstemp(prefix=".config-", suffix=".json", dir=str(path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        return path

    # -- convenience -------------------------------------------------------
    def resume_token(self, room_code: str) -> str:
        return self.resume_tokens.get(room_code.upper(), "")

    def remember_token(self, room_code: str, token: str) -> None:
        self.resume_tokens[room_code.upper()] = token
        # keep only the last 16 rooms so the file cannot grow forever
        if len(self.resume_tokens) > 16:
            for key in list(self.resume_tokens)[:-16]:
                del self.resume_tokens[key]

    def forget_token(self, room_code: str) -> None:
        self.resume_tokens.pop(room_code.upper(), None)

    def remember_server(self, address: str) -> None:
        address = address.strip()
        if not address:
            return
        self.last_server = address
        self.recent_servers = [s for s in self.recent_servers if s != address]
        self.recent_servers.insert(0, address)
        self.recent_servers = self.recent_servers[:8]

    def settings(self) -> GameSettings:
        return GameSettings.from_dict(self.host_settings)

    def set_settings(self, settings: GameSettings) -> None:
        self.host_settings = settings.to_dict()
