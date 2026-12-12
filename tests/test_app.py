"""Application-level smoke test: every screen + HUD under pytest coverage."""

from __future__ import annotations

import time

import pygame

from massacre_rush.app import App
from massacre_rush.constants import BIOME_ORDER, BOT_DIFFICULTIES


def test_extra_content_state_defaults(headless_display) -> None:
    app = App()
    try:
        assert app.scoreboard_open is False
        assert app.spectating is False
        assert app.spectate_index == 0
        assert app.training_settings["biome"] in BIOME_ORDER
        assert app.training_settings["bot_difficulty"] in BOT_DIFFICULTIES
        assert app.training_settings["training"] is True
        assert app.renderer.follow_id is None
    finally:
        app.shutdown()


def test_smoke_renders_every_screen(headless_display) -> None:
    app = App()
    try:
        app.smoke_test()
        assert app.renderer.static is not None
        assert app.screen.get_size() == headless_display.get_size()
        pygame.display.flip()
    finally:
        app.shutdown()


def test_snapshot_interpolation_smooths_positions(headless_display) -> None:
    app = App()
    try:
        def snap(x: float, bx: float, radius: float) -> dict:
            return {
                "p": "fighting", "r": 1, "t": 10.0, "rt": 300.0, "sc": [0, 0],
                "pl": [{"i": "p", "n": "P", "tm": 0, "x": x, "y": 100.0,
                        "a": 0.0, "h": 100, "mh": 100, "s": 0, "al": 1,
                        "k": 0, "dc": 0, "dm": 0, "f": [], "cn": 1}],
                "b": [[7, bx, 100.0, 300, 0, 0, 6, "normal", 0]],
                "m": [], "o": [],
                "z": {"x": 960, "y": 640, "r": radius, "a": 1, "s": 0,
                      "d": 2, "t0": 105, "next": 150},
            }

        app._prev_snapshot = snap(100.0, 200.0, 100.0)
        app.snapshot = snap(120.0, 240.0, 140.0)
        app._snapshot_at = time.monotonic()
        mid = app._interpolated_snapshot(app._snapshot_at
                                         + app._snapshot_interval * 0.5)
        assert 109 < mid["pl"][0]["x"] < 111
        assert 219 < mid["b"][0][1] < 221
        assert 119 < mid["z"]["r"] < 121
        # health/score are never interpolated
        assert mid["sc"] == app.snapshot["sc"]

        # a respawn / teleport snaps instead of sliding across the arena
        app._prev_snapshot = snap(100.0, 200.0, 140.0)
        app.snapshot = snap(900.0, 240.0, 140.0)
        far = app._interpolated_snapshot(app._snapshot_at
                                         + app._snapshot_interval * 0.5)
        assert far["pl"][0]["x"] == 900.0

        # a new round or phase disables interpolation
        app.snapshot = {**snap(120.0, 240.0, 140.0), "r": 2}
        assert app._interpolated_snapshot(time.monotonic()) is app.snapshot
    finally:
        app.shutdown()


def test_quick_host_creates_a_lobby(headless_display) -> None:
    """The one-click HOST button starts an embedded server and joins a room."""
    app = App()
    try:
        app.quick_host()
        deadline = pygame.time.get_ticks() + 6000
        while not app.room and pygame.time.get_ticks() < deadline:
            app._poll_network()
            pygame.time.wait(40)
        assert app.room is not None, "embedded host did not create a room"
        assert len(app.room["code"]) == 5
        assert app.net.connected
        assert app.host_handle is not None
        assert app.lan_active is False  # beacon owns UDP 45454 while hosting
    finally:
        app.shutdown()
