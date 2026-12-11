"""Pytest fixtures: force SDL into headless mode before anything imports pygame."""

from __future__ import annotations

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

from pathlib import Path  # noqa: E402

import pytest  # noqa: E402


@pytest.fixture
def config_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    directory = tmp_path / "config"
    monkeypatch.setenv("MASSACRE_RUSH_CONFIG_DIR", str(directory))
    return directory


@pytest.fixture
def headless_display():
    import pygame

    pygame.init()
    pygame.display.init()
    surface = pygame.display.set_mode((1280, 720))
    pygame.font.init()
    yield surface
    pygame.quit()
