"""Tiny immediate-mode widget toolkit for pygame.

A retained widget tree would need a lot of state synchronisation with the
network thread; immediate mode keeps every screen as a plain draw function and
makes localisation trivial.  Text inputs keep their value/focus in the context.
"""

from __future__ import annotations

import math
from typing import Iterable

import pygame

from ..config import AppConfig
from ..render import theme
from ..render.assets import AssetStore

# The mouse must rest on a widget this long before its hint pops up.
TOOLTIP_DELAY = 0.55
TOOLTIP_WIDTH = 380


class UIContext:
    def __init__(self, assets: AssetStore, config: AppConfig) -> None:
        self.assets = assets
        self.config = config
        # The surface screens currently draw into (App's offscreen frame).
        # background() must paint it, not the window — otherwise the frame
        # is never cleared and every screen piles up on top of the last.
        self._target: pygame.Surface | None = None
        self.mouse: tuple[int, int] = (0, 0)
        self.click = False
        self.click_pos: tuple[int, int] = (-1, -1)
        self.pressed = False
        self.right_click = False
        self.right_held = False
        self.wheel = 0
        self.keys: list[pygame.event.Event] = []
        self.typed: list[str] = []
        self.enter = False
        self.escape = False
        self.focus: str | None = None
        self.values: dict[str, str] = {}
        self.time = 0.0
        self.scale = config.ui_scale
        self._hover_id: str | None = None
        self._hover_rect: pygame.Rect | None = None
        self._hover_since: float = 0.0
        self._hover_at: tuple[int, int] = (0, 0)
        self._tooltip: str | None = None

    # -- frame -------------------------------------------------------------
    def begin(self, events: Iterable[pygame.event.Event], dt: float) -> None:
        self.click = False
        self.right_click = False
        self.wheel = 0
        self.keys = []
        self.typed = []
        self.enter = False
        self.escape = False
        self.time += dt
        self.mouse = pygame.mouse.get_pos()
        self.pressed = pygame.mouse.get_pressed()[0]
        self.right_held = pygame.mouse.get_pressed()[2]
        self._tooltip = None
        if self._hover_rect is not None and not self._hover_rect.collidepoint(self.mouse):
            self._hover_id = None
            self._hover_rect = None
        wheel_up_down = 0     # pygame 1 style: buttons 4 / 5
        wheel_modern = 0      # pygame 2: MOUSEWHEEL with a signed y
        for event in events:
            if event.type == pygame.MOUSEMOTION:
                self.mouse = event.pos
            elif event.type == pygame.MOUSEBUTTONDOWN:
                if event.button == 1:
                    self.click = True
                    self.click_pos = event.pos
                    self.pressed = True
                elif event.button == 3:
                    self.right_click = True
                    self.right_held = True
                elif event.button == 4:
                    wheel_up_down += 1
                elif event.button == 5:
                    wheel_up_down -= 1
            elif event.type == pygame.MOUSEWHEEL:
                wheel_modern += int(event.y)
            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                self.pressed = False
            elif event.type == pygame.KEYDOWN:
                self.keys.append(event)
                if event.key == pygame.K_RETURN or event.key == pygame.K_KP_ENTER:
                    self.enter = True
                elif event.key == pygame.K_ESCAPE:
                    self.escape = True
                elif event.key == pygame.K_BACKSPACE:
                    self.typed.append("\b")
                elif event.key == pygame.K_DELETE:
                    self.typed.append("\x7f")
                elif event.unicode and event.unicode.isprintable():
                    self.typed.append(event.unicode)
        # pygame 2 posts BOTH a MOUSEWHEEL and the legacy 4/5 buttons for a
        # single physical notch — prefer the modern event so one flick of the
        # wheel is never counted twice, and fall back to buttons 4/5 otherwise.
        self.wheel = wheel_modern or wheel_up_down

    def pressed_key(self, key: int) -> bool:
        return any(event.key == key for event in self.keys)

    def _clicked(self, rect: pygame.Rect) -> bool:
        return self.click and rect.collidepoint(self.click_pos)

    def _track_hover(self, rect: pygame.Rect, widget_id: str, hint: str) -> None:
        """Hold the mouse still on a widget to pop its hint as a tooltip."""
        if self._hover_id != widget_id:
            self._hover_id = widget_id
            self._hover_rect = rect
            self._hover_since = self.time
            self._hover_at = self.mouse
        if math.hypot(self.mouse[0] - self._hover_at[0],
                      self.mouse[1] - self._hover_at[1]) > 8:
            # wiggling the mouse resets the timer — the user is passing by
            self._hover_since = self.time
            self._hover_at = self.mouse
        if self.time - self._hover_since >= TOOLTIP_DELAY:
            self._tooltip = hint

    # -- primitives --------------------------------------------------------
    def label(self, surface: pygame.Surface, pos: tuple[int, int], value: str,
              size: int = 20, color: tuple[int, int, int] = theme.TEXT,
              font: str = "ui", shadow: bool = False,
              anchor: str = "topleft", max_width: int | None = None) -> pygame.Rect:
        text = self.assets.fit_text(value, max_width, font, size, color) \
            if max_width else self.assets.text(value, font, int(size * self.scale), color, shadow)
        rect = text.get_rect()
        setattr(rect, anchor, pos)
        surface.blit(text, rect.topleft)
        return rect

    def icon(self, surface: pygame.Surface, pos: tuple[int, int], name: str,
             size: int = 24,
             color: tuple[int, int, int] = theme.TEXT) -> pygame.Rect:
        image = self.assets.icon(name, int(size * self.scale), color)
        surface.blit(image, pos)
        return image.get_rect(topleft=pos)

    def panel(self, surface: pygame.Surface, rect: pygame.Rect,
              fill: tuple[int, int, int] = theme.PANEL,
              border: tuple[int, int, int] = theme.BORDER,
              alpha: int = 255, radius: int = 12) -> None:
        theme.panel(surface, rect, fill, border, radius, alpha)

    def button(self, surface: pygame.Surface, rect: pygame.Rect, label: str,
               *, icon: str | None = None, primary: bool = False,
               disabled: bool = False, size: int = 20,
               fill: tuple[int, int, int] | None = None,
               anchor: str = "center", hint: str = "") -> bool:
        hovered = rect.collidepoint(self.mouse) and not disabled
        if hovered and hint:
            self._track_hover(rect, f"{rect.x},{rect.y},{label}", hint)
        base = fill or (theme.ACCENT_DARK if primary else theme.PANEL_LIGHT)
        color = theme.blend(base, (255, 255, 255), 0.14 if hovered else 0.0)
        if disabled:
            color = theme.blend(base, theme.BG, 0.6)
        border = theme.ACCENT if primary else theme.BORDER
        if hovered:
            border = theme.blend(border, (255, 255, 255), 0.3)
        self.panel(surface, rect, color, border, radius=9)
        text_color = theme.BG if primary and not disabled else \
            theme.MUTED if disabled else theme.TEXT
        content: list[pygame.Surface] = []
        if icon:
            content.append(self.assets.icon(icon, int(size * 1.15 * self.scale),
                                            text_color))
        if label:
            content.append(self.assets.text(label, "ui", int(size * self.scale),
                                            text_color))
        spacing = int(10 * self.scale)
        total = sum(item.get_width() for item in content) + spacing * max(0, len(content) - 1)
        x = rect.x + (rect.width - total) // 2 if anchor == "center" else rect.x + 14
        for item in content:
            y = rect.centery - item.get_height() // 2
            surface.blit(item, (x, y))
            x += item.get_width() + spacing
        return self._clicked(rect) and not disabled

    def icon_button(self, surface: pygame.Surface, rect: pygame.Rect, name: str,
                    color: tuple[int, int, int] = theme.TEXT,
                    tooltip: str = "") -> bool:
        hovered = rect.collidepoint(self.mouse)
        self.panel(surface, rect,
                   theme.PANEL_LIGHT if hovered else theme.PANEL,
                   theme.ACCENT if hovered else theme.BORDER, radius=8)
        image = self.assets.icon(name, int(min(rect.width, rect.height) * 0.62), color)
        surface.blit(image, (rect.centerx - image.get_width() // 2,
                             rect.centery - image.get_height() // 2))
        if hovered and tooltip:
            tip = self.assets.text(tooltip, "ui", 14, theme.TEXT)
            tip_rect = pygame.Rect(rect.centerx - tip.get_width() // 2 - 8,
                                   rect.bottom + 6, tip.get_width() + 16, 26)
            self.panel(surface, tip_rect, theme.BG_SOFT, theme.BORDER, radius=6)
            surface.blit(tip, (tip_rect.x + 8, tip_rect.y + 4))
        return self._clicked(rect)

    def toggle(self, surface: pygame.Surface, rect: pygame.Rect,
               value: bool, label: str = "") -> bool:
        hovered = rect.collidepoint(self.mouse)
        self.panel(surface, rect, theme.PANEL_LIGHT if hovered else theme.PANEL,
                   theme.BORDER, radius=8)
        if label:
            # the knob alone communicates the state; this leaves enough room
            # for long translated labels without overlapping text
            text = self.assets.fit_text(label, max(40, rect.width - 90),
                                        "ui", int(18 * self.scale), theme.TEXT)
            surface.blit(text, (rect.x + 12, rect.centery - text.get_height() // 2))
        knob = pygame.Rect(rect.right - 62, rect.y + 7, 48, rect.height - 14)
        pygame.draw.rect(surface, theme.ACCENT if value else (60, 68, 92), knob,
                         border_radius=int(knob.height / 2))
        cx = knob.right - knob.height // 2 if value else knob.x + knob.height // 2
        pygame.draw.circle(surface, (255, 255, 255),
                           (cx, knob.centery), int(knob.height * 0.36))
        if self._clicked(rect):
            return not value
        return value

    def picker(self, surface: pygame.Surface, rect: pygame.Rect,
               options: list[str], index: int, label: str = "",
               disabled: bool = False) -> int:
        if label:
            text = self.assets.text(label, "ui", int(17 * self.scale), theme.MUTED)
            surface.blit(text, (rect.x, rect.y - int(22 * self.scale)))
        arrow = max(28, int(rect.height * 0.8))
        left = pygame.Rect(rect.x, rect.y, arrow, rect.height)
        right = pygame.Rect(rect.right - arrow, rect.y, arrow, rect.height)
        value_rect = pygame.Rect(left.right + 4, rect.y,
                                 rect.width - arrow * 2 - 8, rect.height)
        self.panel(surface, value_rect, theme.PANEL, theme.BORDER, radius=8)
        value = self.assets.fit_text(str(options[index % len(options)]),
                                     value_rect.width - 12, "ui",
                                     int(19 * self.scale), theme.TEXT)
        surface.blit(value, (value_rect.centerx - value.get_width() // 2,
                             value_rect.centery - value.get_height() // 2))
        new = index
        if not disabled:
            if self.button(surface, left, "", icon="chevron-left", size=16):
                new = (index - 1) % len(options)
            if self.button(surface, right, "", icon="chevron-right", size=16):
                new = (index + 1) % len(options)
        return new

    def slider(self, surface: pygame.Surface, rect: pygame.Rect, value: float,
               low: float, high: float, step: float = 1.0,
               label: str = "", suffix: str = "") -> float:
        caption = self.assets.text(f"{value:g}{suffix}", "numbers", 15, theme.TEXT)
        if label:
            text = self.assets.fit_text(label,
                                        max(40, rect.width - caption.get_width() - 16),
                                        "ui", int(17 * self.scale), theme.MUTED)
            surface.blit(text, (rect.x, rect.y - int(22 * self.scale)))
        track = pygame.Rect(rect.x, rect.centery - 5, rect.width, 10)
        pygame.draw.rect(surface, (50, 58, 84), track, border_radius=5)
        fraction = (value - low) / max(1e-6, high - low)
        pygame.draw.rect(surface, theme.ACCENT,
                         pygame.Rect(track.x, track.y, int(track.width * fraction), 10),
                         border_radius=5)
        knob_x = track.x + int(track.width * fraction)
        pygame.draw.circle(surface, (255, 255, 255), (knob_x, track.centery), 10)
        pygame.draw.circle(surface, theme.ACCENT, (knob_x, track.centery), 7)
        surface.blit(caption, (rect.right - caption.get_width(),
                               rect.y - int(22 * self.scale)))
        if rect.collidepoint(self.click_pos) and (self.click or self.pressed):
            raw = (self.mouse[0] - track.x) / max(1, track.width)
            raw = max(0.0, min(1.0, raw))
            value = low + raw * (high - low)
            value = round(value / step) * step
        return max(low, min(high, value))

    def text_input(self, surface: pygame.Surface, rect: pygame.Rect,
                   widget_id: str, default: str = "", placeholder: str = "",
                   max_length: int = 40) -> tuple[str, bool]:
        if widget_id not in self.values:
            self.values[widget_id] = default
        if self._clicked(rect):
            self.focus = widget_id
        elif self.click and not rect.collidepoint(self.click_pos):
            if self.focus == widget_id:
                self.focus = None
        focused = self.focus == widget_id
        if focused:
            for char in self.typed:
                value = self.values[widget_id]
                if char == "\b":
                    self.values[widget_id] = value[:-1]
                elif char == "\x7f":
                    self.values[widget_id] = ""
                elif len(value) < max_length:
                    self.values[widget_id] = value + char
            if self.enter:
                self.focus = None
        self.panel(surface, rect, theme.BG_SOFT,
                   theme.ACCENT if focused else theme.BORDER, radius=8)
        value = self.values[widget_id]
        display = value or placeholder
        color = theme.TEXT if value else theme.MUTED
        text = self.assets.text(display[:max_length], "ui",
                                int(19 * self.scale), color)
        surface.blit(text, (rect.x + 12, rect.centery - text.get_height() // 2))
        if focused and math.sin(self.time * 6) > 0:
            cursor_x = rect.x + 12 + text.get_width() + 2
            pygame.draw.line(surface, theme.ACCENT,
                             (cursor_x, rect.y + 8), (cursor_x, rect.bottom - 8), 2)
        return value, focused

    # -- decorations -------------------------------------------------------
    def set_target(self, surface: pygame.Surface | None) -> None:
        """Tell the UI which surface the current frame is drawn into."""
        self._target = surface

    def background(self, surface: pygame.Surface | None = None,
                   title: str = "") -> None:
        if isinstance(surface, str):       # allow ui.background("Title")
            title, surface = surface, None
        surface = surface or self._target or pygame.display.get_surface()
        width, height = surface.get_size()
        surface.fill(theme.BG)
        # faint pixel grid
        grid = pygame.Surface((width, height), pygame.SRCALPHA)
        for x in range(0, width, 48):
            pygame.draw.line(grid, (255, 255, 255, 7), (x, 0), (x, height))
        for y in range(0, height, 48):
            pygame.draw.line(grid, (255, 255, 255, 7), (0, y), (width, y))
        surface.blit(grid, (0, 0))
        glow = pygame.Surface((width, height), pygame.SRCALPHA)
        pygame.draw.circle(glow, (60, 140, 200, 22),
                           (int(width * 0.2), int(height * 0.15)), int(width * 0.35))
        pygame.draw.circle(glow, (200, 80, 100, 18),
                           (int(width * 0.85), int(height * 0.9)), int(width * 0.3))
        surface.blit(glow, (0, 0))
        if title:
            heading = self.assets.text(title, "title", max(14, int(22 * self.scale)),
                                       theme.ACCENT, shadow=True)
            surface.blit(heading, (width // 2 - heading.get_width() // 2, 28))

    def toast(self, surface: pygame.Surface, messages: list[tuple[str, float]]) -> None:
        width, height = surface.get_size()
        y = height - 40
        for text, life in messages[-4:]:
            alpha = max(0.35, min(1.0, life))
            label = self.assets.text(text, "ui", 17,
                                     theme.blend(theme.BG, theme.TEXT, alpha),
                                     shadow=True)
            rect = pygame.Rect(width // 2 - label.get_width() // 2 - 14, y - 8,
                               label.get_width() + 28, label.get_height() + 12)
            self.panel(surface, rect, theme.PANEL, theme.ACCENT_DARK, radius=8)
            surface.blit(label, (rect.x + 14, rect.y + 5))
            y -= 42

    def tooltip(self, surface: pygame.Surface) -> None:
        """Draw the hover hint earned by holding the mouse still (see button)."""
        hint, self._tooltip = self._tooltip, None
        if not hint:
            return
        width, height = surface.get_size()
        lines = self.assets.wrap(hint, "ui", int(15 * self.scale), theme.TEXT,
                                 TOOLTIP_WIDTH)
        text_w = max((line.get_width() for line in lines), default=0)
        text_h = sum(line.get_height() for line in lines)
        pad = 12
        box = pygame.Rect(0, 0, text_w + pad * 2, text_h + pad * 2)
        box.topleft = (self.mouse[0] + 18, self.mouse[1] + 20)
        if box.right > width - 8:
            box.right = min(self.mouse[0] - 18, width - 8)
        if box.bottom > height - 8:
            box.bottom = self.mouse[1] - 16
        box.x = max(8, min(box.x, width - box.width - 8))
        box.y = max(8, min(box.y, height - box.height - 8))
        self.panel(surface, box, theme.PANEL, theme.ACCENT_DARK, radius=8)
        y = box.y + pad
        for line in lines:
            surface.blit(line, (box.x + pad, y))
            y += line.get_height()
