"""Asset loading with aggressive caching.

* Every individual PNG is loaded once and cached (optionally scaled/tinted).
* Text surfaces are cached by ``(text, font, size, colour)`` — this matters a
  lot for Cyrillic pixel fonts, which are slow to rasterise every frame.
* Lucide icons ship as SVG **and** as a pre-rasterised white PNG cache.  A
  missing PNG can be rasterised at runtime with optional CairoSVG, otherwise a
  neutral placeholder is used so the UI never crashes.
* Static map art is baked once per round into one surface by ``renderer``.

Asset paths work both from a source checkout and from a PyInstaller bundle
(``sys._MEIPASS``).
"""

from __future__ import annotations

import functools
import math
import sys
from pathlib import Path

import pygame

FONTS = {
    # Press Start 2P, Rubik Pixels and Dot Gothic 16 cover the complete
    # Cyrillic range.  Press Start 2P renders Cyrillic cleanly and matches the
    # title style, so text() routes every Cyrillic string to it; Latin UI text
    # keeps the friendlier Pixelify Sans look.
    "title": "PressStart2P-Regular.ttf",
    "ui": "DotGothic16-Regular.ttf",
    # Pixelify Sans is lovely for Latin but its upstream TTF lacks О and П;
    # it is used automatically for Latin-only UI strings instead.
    "soft": "PixelifySans-Variable.ttf",
    "wide": "RubikPixels-Regular.ttf",
    # Latin/numbers only — never used for translated strings (see text()).
    "numbers": "Silkscreen-Regular.ttf",
}

# The one and only art source: individual PNGs of Kenney's Scribble Dungeons
# (``Default (64px)``).  Nothing is ever sliced out of composite sheets and no
# sprite is tinted or recoloured — see Sample.png for the intended look.
PACK = "kenney_scribble-dungeons/PNG/Default (64px)"
CHARACTER_COLORS = ("green", "yellow", "red", "purple")
# Cosmetic held weapon per character, straight from the pack's Items folder.
CHARACTER_WEAPONS = ("weapon_sword", "weapon_bow", "weapon_staff", "weapon_axe")


def _has_cyrillic(value: str) -> bool:
    return any("\u0400" <= char <= "\u052f" for char in value)


def asset_root() -> Path:
    bundled = getattr(sys, "_MEIPASS", None)
    if bundled:
        return Path(bundled) / "assets"
    return Path(__file__).resolve().parents[2] / "assets"


def _has_display() -> bool:
    try:
        return bool(pygame.display.get_init())
    except pygame.error:
        return False


class AssetStore:
    """Loads and caches every visual resource used by the game."""

    def __init__(self) -> None:
        self.root = asset_root()
        if not pygame.font.get_init():
            pygame.font.init()

    # -- raw images --------------------------------------------------------
    @functools.lru_cache(maxsize=512)
    def image(self, category: str, name: str,
              size: int | tuple[int, int] | None = None) -> pygame.Surface:
        pack = self.root / PACK
        base = {"characters": pack / "Characters",
                "items": pack / "Items"}.get(category, pack)
        path = base / f"{name}.png"
        if not path.is_file():
            # some names live at the pack root regardless of category
            path = pack / f"{name}.png"
        if not path.is_file():
            return self.placeholder(size or 32)
        surface = pygame.image.load(str(path))
        if _has_display():
            surface = surface.convert_alpha()
        if size is not None:
            target = (size, size) if isinstance(size, int) else size
            surface = pygame.transform.smoothscale(surface, target)
        return surface

    @functools.lru_cache(maxsize=64)
    def placeholder(self, size: int | tuple[int, int] = 32) -> pygame.Surface:
        target = (size, size) if isinstance(size, int) else size
        surface = pygame.Surface(target, pygame.SRCALPHA)
        pygame.draw.rect(surface, (120, 130, 165, 90), surface.get_rect(), 2)
        pygame.draw.line(surface, (120, 130, 165, 90), (0, 0), target, 2)
        return surface

    def tile(self, name: str, size: int = 64) -> pygame.Surface:
        return self.image("tiles", name, size)

    def character(self, index: int, size: int = 48) -> pygame.Surface:
        name = f"{CHARACTER_COLORS[index % len(CHARACTER_COLORS)]}_character"
        return self.image("characters", name, size)

    def hand(self, index: int, size: int = 20) -> pygame.Surface:
        name = f"{CHARACTER_COLORS[index % len(CHARACTER_COLORS)]}_hand"
        return self.image("characters", name, size)

    def weapon(self, index: int, size: int = 36) -> pygame.Surface:
        name = CHARACTER_WEAPONS[index % len(CHARACTER_WEAPONS)]
        return self.image("items", name, size)

    def crosshair(self, index: int = 0, size: int = 36,
                  color: tuple[int, int, int] = (255, 255, 255)) -> pygame.Surface:
        """Procedurally drawn aim reticles (kept out of the art pack so they
        can be coloured per player without tinting any Kenney sprite)."""
        surface = pygame.Surface((size, size), pygame.SRCALPHA)
        cx = cy = size / 2
        style = index % 4
        radius = size * 0.38
        if style == 0:                      # open circle + ticks
            pygame.draw.circle(surface, color, (cx, cy), radius, max(2, size // 16))
            for angle in (0, math.pi / 2, math.pi, 3 * math.pi / 2):
                x2, y2 = cx + math.cos(angle) * radius * 1.35, cy + math.sin(angle) * radius * 1.35
                x1, y1 = cx + math.cos(angle) * radius * 1.1, cy + math.sin(angle) * radius * 1.1
                pygame.draw.line(surface, color, (x1, y1), (x2, y2), max(2, size // 16))
        elif style == 1:                    # cross with a gap
            gap = radius * 0.45
            length = radius * 1.35
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                pygame.draw.line(surface, color,
                                 (cx + dx * gap, cy + dy * gap),
                                 (cx + dx * length, cy + dy * length),
                                 max(2, size // 14))
        elif style == 2:                    # diamond
            pygame.draw.polygon(surface, color, [
                (cx, cy - radius), (cx + radius, cy),
                (cx, cy + radius), (cx - radius, cy)], max(2, size // 16))
            pygame.draw.circle(surface, color, (cx, cy), max(1, size // 12))
        else:                               # corner brackets
            arm = radius * 0.55
            for sx, sy in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
                x, y = cx + sx * radius, cy + sy * radius
                pygame.draw.line(surface, color, (x - sx * arm, y), (x, y), max(2, size // 14))
                pygame.draw.line(surface, color, (x, y - sy * arm), (x, y), max(2, size // 14))
            pygame.draw.circle(surface, color, (cx, cy), max(1, size // 12))
        return surface

    # -- icons -------------------------------------------------------------
    @functools.lru_cache(maxsize=256)
    def _icon_base(self, name: str, size: int) -> pygame.Surface:
        path = self.root / "ui" / "icons" / f"{name}.png"
        if not path.is_file():
            svg = self.root / "ui" / "lucide" / f"{name}.svg"
            surface = self._rasterise_svg(svg, size) if svg.is_file() else None
            return surface if surface is not None else self.placeholder(size)
        surface = pygame.image.load(str(path)).convert_alpha()
        return pygame.transform.smoothscale(surface, (size, size))

    @staticmethod
    def _rasterise_svg(path: Path, size: int) -> pygame.Surface | None:
        """Optional runtime fallback when an SVG has no PNG cache yet."""
        try:
            import io

            import cairosvg  # type: ignore

            markup = path.read_text(encoding="utf-8").replace("currentColor", "#ffffff")
            png = cairosvg.svg2png(bytestring=markup.encode("utf-8"),
                                   output_width=size, output_height=size)
            return pygame.image.load(io.BytesIO(png)).convert_alpha()
        except Exception:
            return None

    @staticmethod
    def tint(surface: pygame.Surface,
             color: tuple[int, int, int]) -> pygame.Surface:
        tinted = surface.copy()
        tinted.fill((color[0], color[1], color[2], 255),
                    special_flags=pygame.BLEND_RGBA_MULT)
        return tinted

    @functools.lru_cache(maxsize=512)
    def icon(self, name: str, size: int = 24,
             color: tuple[int, int, int] = (232, 236, 255)) -> pygame.Surface:
        base = self._icon_base(name, max(8, min(128, int(size * 2))))
        scaled = pygame.transform.smoothscale(base, (size, size))
        return self.tint(scaled, color)

    # -- fonts / text ------------------------------------------------------
    @functools.lru_cache(maxsize=32)
    def font(self, key: str, size: int) -> pygame.font.Font:
        filename = FONTS.get(key, FONTS["ui"])
        path = self.root / "fonts" / filename
        if not path.is_file():
            return pygame.font.SysFont("monospace", size)
        return pygame.font.Font(str(path), max(8, int(size)))

    @functools.lru_cache(maxsize=4096)
    def text(self, value: str, key: str = "ui", size: int = 20,
             color: tuple[int, int, int] = (232, 236, 255),
             shadow: bool = False) -> pygame.Surface:
        # Font fallback: never draw Cyrillic with a Latin-only font.  Cyrillic
        # goes to Press Start 2P (crisp, complete, title-like); Latin-only UI
        # text keeps the prettier Pixelify Sans.
        cyrillic = _has_cyrillic(value)
        if key == "numbers" and cyrillic:
            key = "title"
        elif key in ("ui", "soft") and cyrillic:
            key = "title"
        elif key == "ui":
            key = "soft"
        font = self.font(key, size)
        surface = font.render(value, True, color)
        if shadow:
            padded = pygame.Surface((surface.get_width() + 4,
                                    surface.get_height() + 4), pygame.SRCALPHA)
            back = font.render(value, True, (8, 10, 18))
            for dx, dy in ((0, 2), (2, 0), (2, 2), (4, 2)):
                padded.blit(back, (dx, dy))
            padded.blit(surface, (2, 0))
            return padded
        return surface

    def fit_text(self, value: str, max_width: int, key: str = "ui",
                 size: int = 20,
                 color: tuple[int, int, int] = (232, 236, 255)) -> pygame.Surface:
        """Render text, shrinking the font until it fits ``max_width``."""
        for candidate in range(size, 9, -1):
            surface = self.text(value, key, candidate, color)
            if surface.get_width() <= max_width:
                return surface
        return self.text(value[:max(1, max_width // max(9, size))], key, 10, color)

    @functools.lru_cache(maxsize=64)
    def wrap(self, value: str, key: str, size: int,
             color: tuple[int, int, int], width: int) -> tuple[pygame.Surface, ...]:
        lines: list[pygame.Surface] = []
        for paragraph in value.split("\n"):
            words = paragraph.split(" ")
            current = ""
            for word in words:
                trial = f"{current} {word}".strip()
                if self.text(trial, key, size, color).get_width() <= width or not current:
                    current = trial
                else:
                    lines.append(self.text(current, key, size, color))
                    current = word
            lines.append(self.text(current, key, size, color))
        return tuple(lines)

    # -- misc --------------------------------------------------------------
    def available_crosshairs(self) -> int:
        return 4

    def clear_caches(self) -> None:
        for name in ("image", "placeholder", "_icon_base", "icon", "text", "wrap"):
            method = getattr(self, name, None)
            if method is not None and hasattr(method, "cache_clear"):
                method.cache_clear()
