"""UIContext input handling — the mouse wheel above all.

pygame 2 posts a modern ``MOUSEWHEEL`` event *and* the pygame 1 style
buttons 4/5 for a single physical notch; ``UIContext`` must accept both
without ever double-counting a flick of the wheel.
"""

from __future__ import annotations

import pygame
import pytest

from massacre_rush.config import AppConfig
from massacre_rush.render.assets import AssetStore
from massacre_rush.ui.widgets import UIContext


@pytest.fixture
def ui(headless_display) -> UIContext:
    return UIContext(AssetStore(), AppConfig())


def _wheel(ui: UIContext, events: list[pygame.event.Event]) -> int:
    ui.begin(events, 1 / 60)
    return ui.wheel


def _mousewheel(y: int) -> pygame.event.Event:
    return pygame.event.Event(pygame.MOUSEWHEEL, {"x": 0, "y": y})


def _button(button: int) -> pygame.event.Event:
    return pygame.event.Event(pygame.MOUSEBUTTONDOWN,
                              {"button": button, "pos": (10, 10)})


def test_wheel_reads_the_modern_mousewheel_event(ui: UIContext) -> None:
    assert _wheel(ui, [_mousewheel(1)]) == 1, "scroll up"
    assert _wheel(ui, [_mousewheel(-1)]) == -1, "scroll down"
    # several notches in one frame add up instead of the last one winning
    assert _wheel(ui, [_mousewheel(1), _mousewheel(1), _mousewheel(-1)]) == 1


def test_wheel_falls_back_to_the_legacy_buttons(ui: UIContext) -> None:
    assert _wheel(ui, [_button(4)]) == 1, "wheel up as a button"
    assert _wheel(ui, [_button(5)]) == -1, "wheel down as a button"


def test_wheel_is_never_counted_twice(ui: UIContext) -> None:
    both = [_mousewheel(-1), _button(5)]
    assert _wheel(ui, both) == -1, "one notch must stay one notch"


def test_wheel_resets_between_frames(ui: UIContext) -> None:
    assert _wheel(ui, [_mousewheel(1)]) == 1
    assert _wheel(ui, []) == 0


def test_clicks_and_typing_are_unaffected_by_the_wheel(ui: UIContext) -> None:
    ui.begin([_button(1), _mousewheel(1)], 1 / 60)
    assert ui.click and ui.wheel == 1
    ui.begin([pygame.event.Event(pygame.KEYDOWN,
                                 {"key": pygame.K_a, "unicode": "a"})], 1 / 60)
    assert ui.typed == ["a"] and ui.wheel == 0
