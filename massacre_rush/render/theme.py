"""Palette and small drawing helpers shared by the HUD and the menus."""

from __future__ import annotations

import pygame

BG = (14, 17, 27)
BG_SOFT = (20, 24, 38)
PANEL = (27, 32, 50)
PANEL_LIGHT = (37, 44, 68)
BORDER = (58, 69, 102)
TEXT = (232, 236, 255)
MUTED = (139, 150, 181)
ACCENT = (89, 220, 255)
ACCENT_DARK = (25, 92, 122)
ORANGE = (255, 138, 92)
GREEN = (126, 231, 135)
RED = (255, 95, 109)
GOLD = (255, 209, 102)
PURPLE = (185, 135, 245)
SHADOW = (6, 8, 16)

TEAM_COLORS = ((80, 220, 255), (255, 120, 90))
PLAYER_COLORS = ((110, 235, 150), (245, 225, 105), (245, 115, 110), (190, 135, 245))
RARITY_COLORS = {
    "common": (178, 190, 216),
    "rare": (96, 190, 255),
    "epic": (196, 133, 255),
    "legendary": (255, 199, 84),
}
CATEGORY_COLORS = {
    "offense": (255, 120, 110),
    "defense": (110, 200, 255),
    "mobility": (126, 231, 135),
    "utility": (255, 209, 102),
    "elemental": (185, 135, 245),
    "exotic": (255, 145, 200),
}


def panel(surface: pygame.Surface, rect: pygame.Rect,
          fill: tuple[int, int, int] = PANEL,
          border: tuple[int, int, int] = BORDER,
          radius: int = 10, alpha: int = 255) -> None:
    """Rounded panel with a subtle shadow."""
    shadow = pygame.Surface((rect.width + 8, rect.height + 8), pygame.SRCALPHA)
    pygame.draw.rect(shadow, (*SHADOW, 110), shadow.get_rect(), border_radius=radius + 2)
    surface.blit(shadow, (rect.x + 4, rect.y + 5))
    body = pygame.Surface((rect.width, rect.height), pygame.SRCALPHA)
    pygame.draw.rect(body, (*fill, alpha), body.get_rect(), border_radius=radius)
    if border:
        pygame.draw.rect(body, (*border, min(255, alpha)), body.get_rect(),
                         width=2, border_radius=radius)
    surface.blit(body, rect.topleft)


def bar(surface: pygame.Surface, rect: pygame.Rect, fraction: float,
        color: tuple[int, int, int], background: tuple[int, int, int] = (12, 16, 28),
        radius: int = 4) -> None:
    pygame.draw.rect(surface, background, rect, border_radius=radius)
    width = max(0, min(1.0, fraction)) * rect.width
    if width > 1:
        pygame.draw.rect(surface, color,
                         pygame.Rect(rect.x, rect.y, int(width), rect.height),
                         border_radius=radius)
    pygame.draw.rect(surface, (255, 255, 255, 40), rect, width=1, border_radius=radius)


def glow_circle(surface: pygame.Surface, x: float, y: float, radius: float,
                color: tuple[int, int, int], alpha: int = 70) -> None:
    if radius <= 0:
        return
    glow = pygame.Surface((int(radius * 2) + 4, int(radius * 2) + 4), pygame.SRCALPHA)
    pygame.draw.circle(glow, (*color, alpha), glow.get_rect().center, int(radius))
    surface.blit(glow, (int(x - radius - 2), int(y - radius - 2)))


def blend(a: tuple[int, int, int], b: tuple[int, int, int],
          t: float) -> tuple[int, int, int]:
    return tuple(int(a[i] + (b[i] - a[i]) * max(0.0, min(1.0, t))) for i in range(3))
