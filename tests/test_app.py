"""Application-level smoke test: every screen + HUD under pytest coverage."""

from __future__ import annotations

import time

import pygame

from massacre_rush.app import App
from massacre_rush.constants import BOT_DIFFICULTIES


def test_extra_content_state_defaults(headless_display) -> None:
    app = App()
    try:
        assert app.scoreboard_open is False
        assert app.spectating is False
        assert app.spectate_index == 0
        assert "biome" not in app.training_settings
        assert app.training_settings["bot_difficulty"] in BOT_DIFFICULTIES
        assert app.training_settings["training"] is True
        assert app.renderer.follow_id is None
    finally:
        app.shutdown()


def test_language_toggle_notifies_with_the_real_language_name(headless_display) -> None:
    app = App()
    try:
        app.notifications.clear()
        app.toggle_language()
        message = app.notifications[-1][0]
        assert "{" not in message, f"raw placeholder leaked: {message}"
        assert app.config.language in message or message.endswith(
            ("English", "Русский"))
        app.toggle_language()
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


def test_snapshot_interpolation_survives_junk_values(headless_display) -> None:
    """Interpolation runs every frame: junk coordinates/ids from a broken
    or hostile server must blend to safe numbers, never raise."""
    app = App()
    try:
        app._prev_snapshot = {
            "p": "fighting", "r": 1,
            "pl": [{"i": "p", "x": "east", "y": None, "a": float("nan")}],
            "b": [[["unhashable"], "x", None]],
            "z": {"a": 1, "r": "wide", "x": None, "y": {}},
        }
        app.snapshot = {
            "p": "fighting", "r": 1,
            "pl": [{"i": "p", "x": {}, "y": float("inf"), "a": "turn"}],
            "b": [[["unhashable"], {}, float("nan")]],
            "z": {"a": 1, "r": [], "x": "here", "y": float("inf")},
        }
        app._snapshot_at = time.monotonic()
        mid = app._interpolated_snapshot(
            app._snapshot_at + app._snapshot_interval * 0.5)
        assert mid["pl"][0]["x"] == 0.0 and mid["pl"][0]["y"] == 0.0
        assert mid["z"]["r"] == 0.0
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


def test_menu_hint_appears_as_tooltip_after_holding_still(headless_display) -> None:
    app = App()
    try:
        ui, surface = app.ui, app.screen
        rect = pygame.Rect(100, 100, 240, 48)
        ui.begin([], 0.016)
        ui.mouse = rect.center
        ui.button(surface, rect, "HOST", hint="start a local server")
        assert ui._tooltip is None, "tooltip must not appear instantly"
        # the mouse stays still: after the delay the hint pops up
        ui.time += 1.0
        ui.button(surface, rect, "HOST", hint="start a local server")
        assert ui._tooltip == "start a local server"
        ui.tooltip(surface)
        assert ui._tooltip is None
        # moving the mouse resets the timer
        ui.mouse = (600, 400)
        ui.begin([], 0.016)
        ui.mouse = rect.center
        ui.button(surface, rect, "HOST", hint="start a local server")
        assert ui._tooltip is None
    finally:
        app.shutdown()


def test_credits_list_the_promised_projects_and_links(headless_display) -> None:
    from massacre_rush.ui.screens import CREDITS_SECTIONS

    urls = [url for _, _, entries in CREDITS_SECTIONS for _, url in entries]
    for expected in ("kenney.nl", "lucide.dev", "python.org",
                     "pygame.org", "socket.io", "fonts.google.com"):
        assert any(expected in url for url in urls), f"credits missing {expected}"
    assert sum(len(entries) for _, _, entries in CREDITS_SECTIONS) >= 10


def test_frames_composite_into_an_offscreen_surface(headless_display) -> None:
    """Every screen draws into a regular offscreen frame that reaches the
    window through a single opaque blit.

    On some Windows setups per-pixel alpha blends correctly only into
    regular surfaces — alpha sprites blitted straight into the window
    surface come out as opaque black boxes (behind the crosshair,
    players and name labels), while the identical blends of the static
    map bake render fine.  Compositing offscreen and copying once needs
    no blending at all, so the frame must be a plain opaque surface and
    the window handle must be restored afterwards.
    """
    app = App()
    try:
        window = app.screen
        app._draw(0.016)
        assert app.screen is window, "the window handle must be restored"
        assert app._frame is not None, "drawing must go through a frame"
        assert not (app._frame.get_flags() & pygame.SRCALPHA), \
            "the frame must be a plain opaque surface"
        assert app._frame.get_size() == window.get_size()
        # _present_frame copied the frame over — spot-check a pixel
        assert app._frame.get_at((7, 9)) == window.get_at((7, 9))
    finally:
        app.shutdown()


def test_background_paints_the_offscreen_frame(headless_display) -> None:
    """ui.background() must clear the frame that screens draw into.

    It used to fall through to pygame.display.get_surface() — the window
    — so the offscreen frame was never cleared and every screen piled
    up on top of the last one (lobby + draft + settings all visible at
    once after the offscreen-compositing change).
    """
    from massacre_rush.render import theme

    app = App()
    try:
        app._begin_frame()
        app.ui.background()
        frame = app._frame
        assert frame is not None
        # A spot far from any widget: the background fill plus the blue
        # glow circle background() blends in (tolerance covers both).
        # An unpainted frame would read (0, 0, 0) — 27 off theme.BG.
        pixel = frame.get_at((frame.get_width() // 2 + 8, 4))[:3]
        bg = theme.BG[:3]
        assert max(abs(pixel[i] - bg[i]) for i in range(3)) <= 20, \
            f"background landed outside the frame: {pixel} vs {bg}"
        app._present_frame()
        assert app.screen is not frame, "the window handle must be restored"
    finally:
        app.shutdown()
