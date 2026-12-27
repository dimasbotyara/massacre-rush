"""World renderer: cached static layer + per-frame dynamic layer.

Static (floor, walls, props) is baked into ONE surface when a new map arrives
and never touched again that round.  Dynamic entities (players, bullets,
pickups, particles, dead zone) are drawn every frame on top.  That split —
plus cached sprites/text in :mod:`render.assets` — is what keeps a 30 Hz
networked round smooth even on modest laptops.
"""

from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass
from typing import Any, Iterable

import pygame

from ..constants import PLAYER_RADIUS, TILE_SIZE, WORLD_H, WORLD_W
from ..world import PROP_ART, World
from . import theme
from .assets import AssetStore
from .theme import CATEGORY_COLORS, TEAM_COLORS

# The arena copies Sample.png: white paper, hand-drawn black outlines, no
# recolouring of the pack art at all.
PAPER = (255, 255, 255)
INK = (24, 26, 34)
PROP_NAMES = set(PROP_ART)


@dataclass
class Particle:
    x: float
    y: float
    vx: float
    vy: float
    life: float
    max_life: float
    color: tuple[int, int, int]
    size: float
    kind: str = "dot"


@dataclass
class FloatingText:
    x: float
    y: float
    text: str
    life: float
    color: tuple[int, int, int]
    vy: float = -38.0


class Renderer:
    def __init__(self, assets: AssetStore) -> None:
        self.assets = assets
        self.static: pygame.Surface | None = None
        self.static_key: tuple[int, int, int, int] | None = None
        self.world: World | None = None
        self.camera: tuple[float, float] = (0.0, 0.0)
        # Spectators follow an arbitrary alive player instead of local_id.
        self.follow_id: str | None = None
        self.particles: list[Particle] = []
        self.texts: list[FloatingText] = []
        self.rings: list[dict[str, Any]] = []
        self.shake: float = 0.0
        self._zone_texture: pygame.Surface | None = None
        self._zone_scaled: pygame.Surface | None = None
        self._zone_scaled_radius: int = -1
        self._rng = random.Random(1337)

    # -- static layer ------------------------------------------------------
    def set_map(self, data: dict[str, Any] | None) -> None:
        if not data:
            return
        world = World.from_dict(data)
        key = (int(data.get("seed", 0)), world.cols, world.rows,
               hash(tuple(data.get("o", []))) & 0xFFFF)
        if self.static_key == key and self.static is not None:
            return
        self.world = world
        self.static_key = key
        self.static = self._bake_static(world)

    def _bake_static(self, world: World) -> pygame.Surface:
        width, height = world.cols * TILE_SIZE, world.rows * TILE_SIZE
        surface = pygame.Surface((width, height))
        surface.fill(PAPER)
        cached: dict[tuple[str, int], pygame.Surface] = {}

        def sprite(name: str, rot: int, loader) -> pygame.Surface:
            # Rotated pieces get their own cache slot; rotate() returns a new
            # surface so the base sprite stays untouched.
            key = (name, rot)
            if key not in cached:
                base = loader(name)
                cached[key] = (pygame.transform.rotate(base, rot * 90)
                               if rot else base)
            return cached[key]

        for cx, cy, floor, overlay, solid, frot, orot in world.cells():
            pos = (cx * TILE_SIZE, cy * TILE_SIZE)
            surface.blit(
                sprite(floor, frot, lambda n: self.assets.tile(n, TILE_SIZE)),
                pos,
            )
            if overlay:
                surface.blit(
                    sprite(overlay, orot,
                           lambda n: self.assets.image("tiles", n, TILE_SIZE)),
                    pos,
                )
        # hand-drawn arena frame
        pygame.draw.rect(surface, INK, surface.get_rect(), 3)
        return surface

    def _crumble_wall(self, cx: int, cy: int) -> None:
        """A damaged wall crumbled on the server: repaint that one cell with
        the passable ``wall_demolished`` sprite so the new hole is visible.

        The cache key is dropped, so the next map payload (a fresh round)
        rebakes the pristine grid and the walls come back.
        """
        if self.world is None or self.static is None:
            return
        if not (0 <= cx < self.world.cols and 0 <= cy < self.world.rows):
            return
        i = self.world.index(cx, cy)
        if self.world.overlays[i] != "wall_damaged":
            return
        self.world.overlays[i] = "wall_demolished"
        self.world.solid[i] = False
        pos = (cx * TILE_SIZE, cy * TILE_SIZE)
        floor = self.assets.tile(self.world.floors[i], TILE_SIZE)
        if self.world.frot[i]:
            floor = pygame.transform.rotate(floor, self.world.frot[i] * 90)
        self.static.blit(floor, pos)
        art = self.assets.image("tiles", "wall_demolished", TILE_SIZE)
        if self.world.orot[i]:
            art = pygame.transform.rotate(art, self.world.orot[i] * 90)
        self.static.blit(art, pos)
        # the cell may sit on the border — restore the hand-drawn frame
        pygame.draw.rect(self.static, INK, self.static.get_rect(), 3)
        self.static_key = None
        self._burst(cx * TILE_SIZE + TILE_SIZE / 2,
                    cy * TILE_SIZE + TILE_SIZE / 2,
                    12, (205, 210, 220), 130, 0.45)
        self.shake = max(self.shake, 2.0)

    # -- camera ------------------------------------------------------------
    def compute_camera(self, snapshot: dict[str, Any], local_id: str,
                       view: tuple[int, int]) -> tuple[float, float]:
        world_w, world_h = (self.static.get_size() if self.static
                            else (WORLD_W, WORLD_H))
        target_x, target_y = world_w / 2, world_h / 2
        follow = self.follow_id or local_id
        for player in snapshot.get("pl", []):
            if player.get("i") == follow:
                target_x, target_y = float(player.get("x", 0)), float(player.get("y", 0))
                break
        vw, vh = view
        if vw >= world_w:
            cam_x = -(vw - world_w) / 2
        else:
            cam_x = max(0.0, min(world_w - vw, target_x - vw / 2))
        if vh >= world_h:
            cam_y = -(vh - world_h) / 2
        else:
            cam_y = max(0.0, min(world_h - vh, target_y - vh / 2))
        shake_x = shake_y = 0.0
        if self.shake > 0.01:
            shake_x = self._rng.uniform(-self.shake, self.shake)
            shake_y = self._rng.uniform(-self.shake, self.shake)
        self.camera = (cam_x + shake_x, cam_y + shake_y)
        return self.camera

    def screen_to_world(self, pos: tuple[int, int]) -> tuple[float, float]:
        return pos[0] + self.camera[0], pos[1] + self.camera[1]

    # -- effects -----------------------------------------------------------
    def spawn_events(self, events: Iterable[dict[str, Any]], local_id: str = "") -> None:
        for event in events:
            kind = event.get("t", "")
            x, y = float(event.get("x", 0)), float(event.get("y", 0))
            if kind == "shot":
                self._burst(x, y, 3, (255, 220, 140), 70, 0.18)
            elif kind == "hit":
                amount = event.get("d", 0)
                color = (255, 210, 90) if event.get("crit") else (255, 120, 120)
                self._burst(x, y, 7, color, 150, 0.35)
                if amount:
                    self.texts.append(FloatingText(x, y - 20, str(int(amount)), 0.8, color))
            elif kind == "kill":
                self._burst(x, y, 22, (255, 90, 110), 240, 0.8)
                self.rings.append({"x": x, "y": y, "r": 10, "max": 80,
                                   "life": 0.45, "total": 0.45,
                                   "color": (255, 100, 120)})
                self.shake = max(self.shake, 5.0)
            elif kind == "explosion":
                radius = float(event.get("r", 90))
                self.rings.append({"x": x, "y": y, "r": 8, "max": radius,
                                   "life": 0.4, "total": 0.4,
                                   "color": (255, 170, 80)})
                self._burst(x, y, 16, (255, 170, 80), 220, 0.5)
                self.shake = max(self.shake, 4.0)
            elif kind == "dash":
                self._burst(x, y, 8, (120, 220, 255), 100, 0.3)
            elif kind == "revive":
                self._burst(x, y, 24, (140, 255, 180), 200, 0.9)
            elif kind == "dodge":
                self.texts.append(FloatingText(x, y - 25, "DODGE", 0.8, (140, 220, 255)))
            elif kind == "orb":
                self._burst(x, y, 8, (130, 240, 160), 90, 0.4)
            elif kind == "zone_stage":
                self.shake = max(self.shake, 3.0)
            elif kind == "wall_break":
                self._crumble_wall(int(event.get("cx", -1)),
                                   int(event.get("cy", -1)))
        if len(self.particles) > 300:
            self.particles = self.particles[-300:]
        if len(self.texts) > 40:
            self.texts = self.texts[-40:]

    def _burst(self, x: float, y: float, count: int,
               color: tuple[int, int, int], speed: float, life: float) -> None:
        for _ in range(count):
            angle = self._rng.uniform(0, math.tau)
            velocity = self._rng.uniform(speed * 0.25, speed)
            self.particles.append(Particle(
                x=x, y=y, vx=math.cos(angle) * velocity, vy=math.sin(angle) * velocity,
                life=life * self._rng.uniform(0.6, 1.2), max_life=life,
                color=color, size=self._rng.uniform(2, 4.5)))

    def update(self, dt: float) -> None:
        self.shake = max(0.0, self.shake - dt * 18)
        for particle in self.particles:
            particle.life -= dt
            particle.x += particle.vx * dt
            particle.y += particle.vy * dt
            particle.vx *= 0.92
            particle.vy *= 0.92
        self.particles = [p for p in self.particles if p.life > 0]
        for text in self.texts:
            text.life -= dt
            text.y += text.vy * dt
        self.texts = [t for t in self.texts if t.life > 0]
        for ring in self.rings:
            ring["life"] -= dt
        self.rings = [r for r in self.rings if r["life"] > 0]

    # -- dynamic layer -----------------------------------------------------
    def draw(self, surface: pygame.Surface, snapshot: dict[str, Any],
             local_id: str, mouse: tuple[int, int], crosshair: int = 0,
             show_numbers: bool = True) -> None:
        width, height = surface.get_size()
        cam_x, cam_y = self.compute_camera(snapshot, local_id, (width, height))
        surface.fill(PAPER)
        if self.static is not None:
            surface.blit(self.static, (-int(cam_x), -int(cam_y)))
        else:
            world_w, world_h = (self.static.get_size() if self.static
                                else (WORLD_W, WORLD_H))
            pygame.draw.rect(surface, PAPER,
                             pygame.Rect(-cam_x, -cam_y, world_w, world_h))

        zone = snapshot.get("z") or {}
        self._draw_zone(surface, zone, cam_x, cam_y, width, height)
        self._draw_pickups(surface, snapshot, cam_x, cam_y)
        self._draw_mines(surface, snapshot, cam_x, cam_y)
        self._draw_bullets(surface, snapshot, cam_x, cam_y)
        self._draw_players(surface, snapshot, local_id, cam_x, cam_y)
        self._draw_effects(surface, cam_x, cam_y, show_numbers)
        self._draw_crosshair(surface, mouse, crosshair)

    def _draw_zone(self, surface: pygame.Surface, zone: dict[str, Any],
                   cam_x: float, cam_y: float, width: int, height: int) -> None:
        """Safe-zone rendering: dangerous tint *outside* the circle, the
        current edge as a bright ring, and the next circle dashed white so
        players can pre-rotate (BR-style).  Before the zone activates, the
        upcoming circles are previewed dashed."""
        if not zone:
            return
        tx = float(zone.get("tx", 0)) - cam_x
        ty = float(zone.get("ty", 0)) - cam_y
        tr = float(zone.get("tr", 0))
        target = (tx, ty, tr) if tr > 1 else None

        if not zone.get("a"):
            # Pre-start preview: dashed next circle(s).
            if target is not None and zone.get("t0") is not None:
                self._dashed_circle(surface, (240, 245, 255), target)
            return

        radius = float(zone.get("r", 0))
        if radius <= 1:
            return
        cx = float(zone.get("x", 0)) - cam_x
        cy = float(zone.get("y", 0)) - cam_y
        stage = int(zone.get("s", 0))
        phase = int(zone.get("ph", 1))
        if self._zone_texture is None:
            self._zone_texture = self._make_zone_texture()
        # The texture spans 5.2x the safe radius (its alpha starts at the
        # safe edge, 1/2.6 of the way out).  Bucket by 16 px so the smooth
        # scale is redone at most a few times per second while shrinking.
        bucket = max(16, int(radius // 16) * 16)
        if self._zone_scaled is None or self._zone_scaled_radius != bucket:
            size = min(3600, int(bucket * 5.2))
            self._zone_scaled = pygame.transform.smoothscale(self._zone_texture,
                                                             (size, size))
            self._zone_scaled_radius = bucket
        scaled = self._zone_scaled
        surface.blit(scaled, (int(cx - scaled.get_width() / 2),
                              int(cy - scaled.get_height() / 2)))
        edge = theme.blend((120, 225, 255), (255, 70, 60), min(1.0, stage / 5))
        pygame.draw.circle(surface, edge, (int(cx), int(cy)), int(radius), 3)
        # animated warning ticks around the (dangerous) side of the edge
        ticks = 24
        tick_phase = time.monotonic() * 0.5
        for i in range(ticks):
            angle = math.tau * i / ticks + tick_phase
            x1 = cx + math.cos(angle) * (radius + 3)
            y1 = cy + math.sin(angle) * (radius + 3)
            x2 = cx + math.cos(angle) * (radius + 19)
            y2 = cy + math.sin(angle) * (radius + 19)
            pygame.draw.line(surface, (255, 70, 60), (int(x1), int(y1)),
                             (int(x2), int(y2)), 2)
        # next circle: dashed white target to rotate into
        if phase in (1, 2) and target is not None:
            self._dashed_circle(surface, (245, 250, 255), target)

    def _dashed_circle(self, surface: pygame.Surface,
                       color: tuple[int, int, int],
                       circle: tuple[float, float, float]) -> None:
        cx, cy, r = circle
        if r <= 1:
            return
        rect = pygame.Rect(int(cx - r), int(cy - r), int(r * 2), int(r * 2))
        dashes = 28
        phase = time.monotonic() * 0.15
        step = math.tau / dashes
        for i in range(dashes):
            a0 = phase + step * i
            pygame.draw.arc(surface, color, rect, a0, a0 + step * 0.55, 2)

    def _make_zone_texture(self) -> pygame.Surface:
        """Radial alpha ramp for *outside* the safe edge.

        The texture is blitted scaled to 5.2x the safe radius, so the safe
        edge sits at 1/2.6 of the texture radius: fully transparent inside
        it, ramping to a strong red tint outside.  Built from non-overlapping
        rings (``draw.circle`` outlines) so each ring's alpha is exact.
        """
        size = 512
        surface = pygame.Surface((size, size), pygame.SRCALPHA)
        center = size // 2
        steps = 26
        edge_frac = 1.0 / 2.6
        for i in range(steps):
            frac = (i + 0.5) / steps
            if frac <= edge_frac:
                continue
            t = min(1.0, (frac - edge_frac) / (1.0 - edge_frac))
            alpha = int(150 * (t ** 1.4))
            if alpha <= 0:
                continue
            ring_r = max(1, int(center * frac))
            pygame.draw.circle(surface, (215, 35, 55, alpha), (center, center),
                               ring_r, max(1, int(center / steps) + 1))
        return surface

    def _draw_pickups(self, surface: pygame.Surface, snapshot: dict[str, Any],
                      cam_x: float, cam_y: float) -> None:
        pulse = 1.0 + 0.12 * math.sin(time.monotonic() * 5)
        for orb in snapshot.get("o", []):
            x, y = orb[1] - cam_x, orb[2] - cam_y
            size = int(12 * pulse)
            pygame.draw.rect(surface, theme.GREEN,
                             pygame.Rect(x - size / 2, y - size / 2, size, size), 2)
            pygame.draw.circle(surface, (80, 220, 120, 120), (int(x), int(y)), size)

    def _draw_mines(self, surface: pygame.Surface, snapshot: dict[str, Any],
                    cam_x: float, cam_y: float) -> None:
        blink = 0.5 + 0.5 * math.sin(time.monotonic() * 8)
        for mine in snapshot.get("m", []):
            x, y = mine[1] - cam_x, mine[2] - cam_y
            pygame.draw.circle(surface, (60, 25, 30), (int(x), int(y)), 10)
            pygame.draw.circle(surface, (255, int(70 + 120 * blink), 70),
                               (int(x), int(y)), 6, 2)

    def _draw_bullets(self, surface: pygame.Surface, snapshot: dict[str, Any],
                      cam_x: float, cam_y: float) -> None:
        for bullet in snapshot.get("b", []):
            x, y = bullet[1] - cam_x, bullet[2] - cam_y
            if x < -30 or y < -30 or x > surface.get_width() + 30 \
                    or y > surface.get_height() + 30:
                continue
            radius = max(2.0, float(bullet[6]))
            kind = bullet[7] if len(bullet) > 7 else "normal"
            crit = bullet[8] if len(bullet) > 8 else 0
            color = theme.GOLD if crit else \
                (185, 135, 245) if kind in ("drone", "echo", "split") else \
                TEAM_COLORS[int(bullet[5]) % 2]
            pygame.draw.circle(surface, theme.blend(PAPER, color, 0.35),
                               (int(x), int(y)), int(radius * 2.4))
            pygame.draw.circle(surface, color, (int(x), int(y)), int(radius))

    def _draw_players(self, surface: pygame.Surface, snapshot: dict[str, Any],
                      local_id: str, cam_x: float, cam_y: float) -> None:
        players = snapshot.get("pl", [])
        for index, player in enumerate(players):
            x = float(player.get("x", 0)) - cam_x
            y = float(player.get("y", 0)) - cam_y
            team = int(player.get("tm", 0))
            slot = int(player.get("sl", index))
            alive = bool(player.get("al", 1))
            pid = str(player.get("i", ""))
            hp = float(player.get("h", 0))
            max_hp = max(1.0, float(player.get("mh", 100)))
            # Characters are the four untinted tokens from the art pack:
            # team A -> green/yellow, team B -> red/purple (like Sample.png).
            art_index = (team % 2) * 2 + (slot % 2)
            sprite = self.assets.character(art_index, 46)
            if alive:
                if "aura" in player.get("f", []):
                    pygame.draw.circle(surface, (*CATEGORY_COLORS["elemental"], 45),
                                       (int(x), int(y)), 95, 2)
                ring = theme.blend(INK, TEAM_COLORS[team % 2], 0.55)
                pygame.draw.circle(surface, ring,
                                   (int(x), int(y)), PLAYER_RADIUS + 6, 3)
                if pid == local_id:
                    pygame.draw.circle(surface, INK,
                                       (int(x), int(y)), PLAYER_RADIUS + 10, 2)
                if pid == self.follow_id:
                    pygame.draw.circle(surface, theme.ACCENT_DARK,
                                       (int(x), int(y)), PLAYER_RADIUS + 14, 2)
                surface.blit(sprite, (int(x - 23), int(y - 23)))
                angle = float(player.get("a", 0))
                # hand + weapon held towards the aim direction (Sample.png)
                hand = self.assets.hand(art_index, 18)
                hx = x + math.cos(angle) * 17
                hy = y + math.sin(angle) * 17
                surface.blit(hand, (int(hx - 9), int(hy - 9)))
                weapon = self.assets.weapon(art_index, 38)
                weapon = pygame.transform.rotate(weapon, -math.degrees(angle) - 90)
                surface.blit(weapon,
                             (int(hx - weapon.get_width() / 2),
                              int(hy - weapon.get_height() / 2)))
            else:
                pygame.draw.circle(surface, (120, 124, 142), (int(x), int(y)),
                                   PLAYER_RADIUS, 2)
                cross = self.assets.text("x", "numbers", 18, (120, 125, 150))
                surface.blit(cross, (int(x - cross.get_width() / 2),
                                     int(y - cross.get_height() / 2)))
            # name + health
            name = self.assets.text(str(player.get("n", "?"))[:16], "ui", 16,
                                    (32, 35, 48))
            surface.blit(name, (int(x - name.get_width() / 2), int(y - 48)))
            bar_rect = pygame.Rect(int(x - 24), int(y - 30), 48, 6)
            theme.bar(surface, bar_rect, hp / max_hp,
                      theme.blend(INK, TEAM_COLORS[team % 2], 0.6)
                      if hp / max_hp > 0.3 else theme.RED)
            shield = float(player.get("s", 0))
            if shield > 0:
                theme.bar(surface, pygame.Rect(bar_rect.x, bar_rect.y - 7,
                                               bar_rect.width, 4),
                          min(1.0, shield / max(1.0, max_hp * 0.5)), theme.ACCENT)
            if not player.get("cn", 1):
                off = self.assets.text("!", "numbers", 16, theme.ORANGE)
                surface.blit(off, (int(x + 22), int(y - 48)))

    def _draw_effects(self, surface: pygame.Surface, cam_x: float, cam_y: float,
                      show_numbers: bool) -> None:
        for particle in self.particles:
            alpha = max(0.0, min(1.0, particle.life / particle.max_life))
            size = max(1, int(particle.size * alpha))
            pygame.draw.circle(surface, particle.color,
                               (int(particle.x - cam_x), int(particle.y - cam_y)), size)
        for ring in self.rings:
            progress = 1.0 - ring["life"] / ring["total"]
            radius = int(ring["r"] + (ring["max"] - ring["r"]) * progress)
            pygame.draw.circle(surface, ring["color"],
                               (int(ring["x"] - cam_x), int(ring["y"] - cam_y)),
                               radius, max(1, int(4 * (1 - progress))))
        if show_numbers:
            for text in self.texts:
                alpha = max(0.0, min(1.0, text.life * 2))
                color = theme.blend(PAPER, text.color, alpha)
                label = self.assets.text(text.text, "numbers", 16, color, shadow=True)
                surface.blit(label, (int(text.x - cam_x - label.get_width() / 2),
                                     int(text.y - cam_y)))

    def _draw_crosshair(self, surface: pygame.Surface, mouse: tuple[int, int],
                        index: int) -> None:
        sprite = self.assets.crosshair(index, 34, INK)
        surface.blit(sprite, (mouse[0] - sprite.get_width() // 2,
                              mouse[1] - sprite.get_height() // 2))


