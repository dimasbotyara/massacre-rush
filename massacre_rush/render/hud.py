"""In-match HUD: timer, score, health, kill feed, Tab scoreboard, ping.

Everything here is drawn from the newest authoritative snapshot.  The kill
feed and scoreboard are intentionally part of the HUD (not the world renderer):
they are screen-space UI, stay crisp while the camera shakes, and work for
spectators who have no local player entity.
"""

from __future__ import annotations

import math
from typing import Any

import pygame

from ..constants import ZONE_DAMAGE_LABELS
from ..i18n import format_time, t
from ..upgrades import BY_ID
from . import theme
from .assets import AssetStore
from .theme import CATEGORY_COLORS, TEAM_COLORS

FEED_LIFETIME = 7.0


class HUD:
    def __init__(self, assets: AssetStore) -> None:
        self.assets = assets
        self.pulse = 0.0
        self._bar_shade: pygame.Surface | None = None
        self._bar_shade_size: tuple[int, int] = (0, 0)

    def _label(self, key: str, size: int = 18,
               color: tuple[int, int, int] = theme.TEXT,
               **kwargs: Any) -> pygame.Surface:
        return self.assets.text(t(key, **kwargs), "ui", size, color, shadow=True)

    def draw(self, surface: pygame.Surface, snapshot: dict[str, Any],
             local_id: str, info: dict[str, Any], dt: float) -> None:
        self.pulse += dt
        width, height = surface.get_size()
        scale = max(0.85, min(1.4, width / 1280))
        margin = int(18 * scale)
        elapsed = float(snapshot.get("t", 0))
        limit = float(snapshot.get("rt", 300))
        remaining = max(0.0, limit - elapsed)
        zone = snapshot.get("z") or {}
        round_no = int(snapshot.get("r", 1))
        scores = snapshot.get("sc") or [0, 0]

        # ---- top bar -----------------------------------------------------
        bar_rect = pygame.Rect(0, 0, width, int(76 * scale))
        # The translucent top-bar backing is static per window size — cache
        # it instead of allocating+filling a fresh Surface every frame.
        if self._bar_shade is None or self._bar_shade_size != bar_rect.size:
            self._bar_shade = pygame.Surface(bar_rect.size, pygame.SRCALPHA)
            self._bar_shade.fill((12, 15, 26, 190))
            self._bar_shade_size = bar_rect.size
        surface.blit(self._bar_shade, bar_rect.topleft)

        round_label = self._label("game.round", int(16 * scale),
                                  theme.MUTED, round=round_no,
                                  total=info.get("rounds", 5))
        surface.blit(round_label, (margin, margin))
        time_color = theme.RED if zone.get("a") or remaining < 30 else theme.TEXT
        timer = self.assets.text(format_time(remaining), "numbers",
                                 int(34 * scale), time_color, shadow=True)
        surface.blit(timer, (width // 2 - timer.get_width() // 2, int(8 * scale)))

        score_y = int(margin + 26 * scale)
        score_a = self.assets.text(str(scores[0]), "numbers", int(22 * scale),
                                   TEAM_COLORS[0], shadow=True)
        colon = self.assets.text(":", "numbers", int(18 * scale), theme.MUTED)
        score_b = self.assets.text(str(scores[1]), "numbers", int(22 * scale),
                                   TEAM_COLORS[1], shadow=True)
        surface.blit(score_a, (margin, score_y))
        surface.blit(colon, (margin + 26 * scale, score_y + 3))
        surface.blit(score_b, (margin + 44 * scale, score_y))
        score_label = self._label("common.score", int(14 * scale), theme.MUTED)
        surface.blit(score_label, (margin + 76 * scale, score_y + 5))

        ping = int(info.get("ping", 0) or 0)
        ping_color = (theme.MUTED if ping <= 0 else theme.GREEN if ping < 60
                      else theme.GOLD if ping < 130 else theme.RED)
        right_text = f"{t('common.ping')} {ping} ms"
        if info.get("show_fps"):
            right_text += f"  •  {info.get('fps', 0)} FPS"
        right = self.assets.text(right_text, "ui", int(15 * scale), ping_color)
        surface.blit(right, (width - right.get_width() - margin, margin + 4))

        if info.get("training"):
            badge = self._label("game.training", int(13 * scale), theme.GOLD)
            surface.blit(badge, (width // 2 - badge.get_width() // 2,
                                 int(48 * scale)))

        # ---- dead zone banner -------------------------------------------
        if zone.get("t0") is not None:
            if not zone.get("a"):
                until = max(0.0, float(zone.get("t0", 105)) - elapsed)
                if until <= 30:
                    banner = self._label("game.zone_in", int(20 * scale),
                                         theme.GOLD, time=format_time(until))
                    surface.blit(banner, (width // 2 - banner.get_width() // 2,
                                          int(78 * scale)))
            else:
                dps = zone.get("d", 2)
                stage = int(zone.get("s", 0))
                phase = int(zone.get("ph", 1))
                next_time = float(zone.get("next", 0) or 0)
                if phase == 2:      # shrinking right now
                    banner_key, color = "game.zone_shrinking", theme.RED
                    banner = self._label(banner_key, int(20 * scale), color)
                elif phase == 3:    # final circle
                    banner = self._label("game.zone_final", int(20 * scale),
                                         theme.RED)
                elif phase == 1 and next_time:
                    banner = self._label(
                        "game.zone_next", int(20 * scale), theme.GOLD,
                        time=format_time(max(0.0, next_time - elapsed)))
                else:
                    banner = self._label("game.zone_active", int(20 * scale),
                                         theme.GOLD)
                surface.blit(banner, (width // 2 - banner.get_width() // 2,
                                      int(78 * scale)))
                stage_text = self.assets.text(
                    f"{t('game.zone_outside', dps=dps)}   "
                    + "  ".join(ZONE_DAMAGE_LABELS[:stage + 1]) or "2",
                    "numbers", int(13 * scale), theme.MUTED)
                surface.blit(stage_text, (width // 2 - stage_text.get_width() // 2,
                                          int(104 * scale)))

        # ---- local player panel -----------------------------------------
        local = next((p for p in snapshot.get("pl", [])
                      if p.get("i") == local_id), None)
        if local:
            hp = float(local.get("h", 0))
            max_hp = max(1.0, float(local.get("mh", 100)))
            panel_rect = pygame.Rect(margin, height - int(104 * scale),
                                     int(310 * scale), int(86 * scale))
            theme.panel(surface, panel_rect, alpha=215)
            heart = self.assets.icon("heart", int(20 * scale), theme.RED)
            surface.blit(heart, (panel_rect.x + 14, panel_rect.y + 12))
            hp_text = self.assets.text(f"{int(hp)} / {int(max_hp)}", "numbers",
                                       int(18 * scale), theme.TEXT)
            surface.blit(hp_text, (panel_rect.x + 42 * scale, panel_rect.y + 10))
            theme.bar(surface, pygame.Rect(panel_rect.x + 14,
                                           panel_rect.y + int(38 * scale),
                                           panel_rect.width - 28, int(14 * scale)),
                      hp / max_hp,
                      theme.GREEN if hp / max_hp > 0.5 else theme.GOLD
                      if hp / max_hp > 0.25 else theme.RED)
            shield = float(local.get("s", 0))
            if shield > 0:
                theme.bar(surface, pygame.Rect(panel_rect.x + 14,
                                               panel_rect.y + int(55 * scale),
                                               panel_rect.width - 28, 6),
                          min(1.0, shield / max(1.0, max_hp * 0.4)), theme.ACCENT)
            dash = float(local.get("dm", 0))
            dash_icon = self.assets.icon("wind", int(18 * scale),
                                         theme.ACCENT if dash <= 0 else theme.MUTED)
            surface.blit(dash_icon, (panel_rect.x + 14,
                                     panel_rect.y + int(64 * scale)))
            dash_label = self.assets.text(
                t("game.dash_ready") if dash <= 0
                else f"{float(local.get('dc', 0) or 0):.1f}s",
                "ui", int(14 * scale),
                theme.ACCENT if dash <= 0 else theme.MUTED)
            surface.blit(dash_label, (panel_rect.x + 38 * scale,
                                      panel_rect.y + int(63 * scale)))

            # build icons
            build: dict[str, int] = info.get("build", {}) or {}
            x = panel_rect.right + 12
            for upgrade_id, level in list(build.items())[:8]:
                upgrade = BY_ID.get(upgrade_id)
                if not upgrade:
                    continue
                icon = self.assets.icon(upgrade.icon, int(22 * scale),
                                        CATEGORY_COLORS.get(upgrade.category, theme.TEXT))
                surface.blit(icon, (x, height - int(40 * scale)))
                if level > 1:
                    num = self.assets.text(str(level), "numbers", 12, theme.GOLD)
                    surface.blit(num, (x + 14, height - int(24 * scale)))
                x += int(27 * scale)

            if not local.get("al", 1):
                dead = self._label("game.you_died", int(34 * scale), theme.RED)
                surface.blit(dead, (width // 2 - dead.get_width() // 2,
                                    height // 2 - 70))
                spectating = self._label("game.spectating", int(18 * scale),
                                         theme.MUTED)
                surface.blit(spectating, (width // 2 - spectating.get_width() // 2,
                                          height // 2 - 24))
            elif hp / max_hp < 0.25:
                overlay = pygame.Surface((width, height), pygame.SRCALPHA)
                alpha = int(30 + 22 * (1 + math.sin(self.pulse * 5)))
                pygame.draw.rect(overlay, (180, 20, 40, alpha),
                                 overlay.get_rect(), 14)
                surface.blit(overlay, (0, 0))

        # ---- late-round team health, kill feed, spectator UI --------------
        if elapsed > limit * 0.65 or zone.get("a"):
            self._draw_team_health(surface, snapshot, width, height, scale)
        self.draw_kill_feed(surface, snapshot, elapsed, round_no, width, scale)
        self.draw_spectator(surface, info, width, height, scale)

        # ---- first-round hint -------------------------------------------
        if round_no == 1 and elapsed < 9 and not info.get("spectating"):
            hint = self._label("game.controls_hint", int(16 * scale), theme.MUTED)
            surface.blit(hint, (width // 2 - hint.get_width() // 2,
                                height - int(48 * scale)))

        if info.get("scoreboard"):
            self.draw_scoreboard(surface, snapshot, local_id, info,
                                 width, height, scale)

    # -- kill feed ---------------------------------------------------------
    def draw_kill_feed(self, surface: pygame.Surface,
                       snapshot: dict[str, Any], elapsed: float,
                       round_no: int, width: int, scale: float) -> None:
        entries = [
            entry for entry in snapshot.get("kf", [])
            if isinstance(entry, dict)
            and int(entry.get("r", 0)) == round_no
            and 0 <= elapsed - float(entry.get("t", 0)) < FEED_LIFETIME
        ]
        if not entries:
            return
        margin = int(18 * scale)
        feed_w = int(380 * scale)
        row_h = int(34 * scale)
        x = width - margin - feed_w
        y = int(86 * scale)
        for entry in entries[-5:]:
            age = max(0.0, elapsed - float(entry.get("t", 0)))
            fade = max(0.32, 1.0 - age / FEED_LIFETIME)
            alpha = int(220 * fade)
            rect = pygame.Rect(x, y, feed_w, row_h - 4)
            theme.panel(surface, rect, theme.PANEL, theme.BORDER,
                        radius=7, alpha=alpha)
            killer = str(entry.get("k") or t("game.feed_zone"))
            victim = str(entry.get("v") or "?")
            kt = int(entry.get("kt", -1))
            vt = int(entry.get("vt", 0))
            killer_color = TEAM_COLORS[kt] if kt in (0, 1) else theme.GOLD
            victim_color = TEAM_COLORS[vt % 2] if vt in (0, 1) else theme.TEXT
            name_w = int(126 * scale)
            ktext = self.assets.fit_text(killer, name_w, "ui",
                                         int(15 * scale), killer_color)
            vtext = self.assets.fit_text(victim, name_w, "ui",
                                         int(15 * scale), victim_color)
            icon_size = int(20 * scale)
            icon = self.assets.icon(str(entry.get("i") or "swords"),
                                    icon_size, theme.GOLD)
            cx = rect.x + int(10 * scale)
            surface.blit(ktext, (cx, rect.centery - ktext.get_height() // 2))
            cx += ktext.get_width() + int(8 * scale)
            surface.blit(icon, (cx, rect.centery - icon_size // 2))
            cx += icon_size + int(8 * scale)
            surface.blit(vtext, (cx, rect.centery - vtext.get_height() // 2))
            y += row_h

    # -- Tab scoreboard ----------------------------------------------------
    def draw_scoreboard(self, surface: pygame.Surface,
                        snapshot: dict[str, Any], local_id: str,
                        info: dict[str, Any], width: int, height: int,
                        scale: float) -> None:
        shade = pygame.Surface((width, height), pygame.SRCALPHA)
        shade.fill((8, 10, 20, 195))
        surface.blit(shade, (0, 0))
        panel = pygame.Rect(width // 2 - int(460 * scale),
                            height // 2 - int(250 * scale),
                            int(920 * scale), int(500 * scale))
        theme.panel(surface, panel, theme.BG_SOFT, theme.ACCENT,
                    radius=14, alpha=248)
        title = self._label("game.scoreboard", int(26 * scale), theme.ACCENT)
        surface.blit(title, (panel.x + int(28 * scale), panel.y + int(20 * scale)))
        hint = self._label("game.tab_hint", int(14 * scale), theme.MUTED)
        surface.blit(hint, (panel.right - hint.get_width() - int(28 * scale),
                            panel.y + int(26 * scale)))

        columns = (
            ("game.player", panel.x + int(30 * scale)),
            ("game.kills", panel.x + int(430 * scale)),
            ("game.deaths", panel.x + int(510 * scale)),
            ("game.assists", panel.x + int(590 * scale)),
            ("game.damage", panel.x + int(670 * scale)),
            ("common.ping", panel.x + int(790 * scale)),
        )
        header_y = panel.y + int(72 * scale)
        for key, cx in columns:
            label = self._label(key, int(14 * scale), theme.MUTED)
            surface.blit(label, (cx, header_y))

        players = [p for p in snapshot.get("pl", []) if isinstance(p, dict)]
        players.sort(key=lambda p: (int(p.get("tm", 0)), -int(p.get("k", 0))))
        y = header_y + int(34 * scale)
        for team in (0, 1):
            team_label = self.assets.text(
                t("game.score_a") if team == 0 else t("game.score_b"),
                "ui", int(18 * scale), TEAM_COLORS[team], shadow=True)
            surface.blit(team_label, (panel.x + int(30 * scale), y))
            y += int(30 * scale)
            for player in players:
                if int(player.get("tm", 0)) != team:
                    continue
                name = str(player.get("n", "?"))[:16]
                if player.get("bt"):
                    name += f" [{t('game.bot')}]"
                if str(player.get("i")) == local_id:
                    row = pygame.Rect(panel.x + int(20 * scale), y - 4,
                                      panel.width - int(40 * scale), int(28 * scale))
                    theme.panel(surface, row, theme.PANEL_LIGHT,
                                theme.ACCENT, radius=6, alpha=170)
                values = (
                    name,
                    str(int(player.get("k", 0))),
                    str(int(player.get("d", 0))),
                    str(int(player.get("as", 0))),
                    str(int(float(player.get("dd", 0)))),
                    f"{int(info.get('ping', 0))} ms" if str(player.get("i")) == local_id
                    else t("common.empty"),
                )
                for (key, cx), value in zip(columns, values):
                    color = theme.TEXT if key == "game.player" else theme.MUTED
                    text = self.assets.fit_text(value, int(150 * scale), "ui",
                                                int(16 * scale), color)
                    surface.blit(text, (cx, y))
                y += int(32 * scale)
            y += int(10 * scale)
        spectators = int(info.get("spectators", 0) or 0)
        footer = self._label("game.spectators", int(14 * scale),
                             theme.MUTED, n=spectators)
        surface.blit(footer, (panel.centerx - footer.get_width() // 2,
                              panel.bottom - int(38 * scale)))

    # -- spectator ---------------------------------------------------------
    def draw_spectator(self, surface: pygame.Surface, info: dict[str, Any],
                       width: int, height: int, scale: float) -> None:
        if not info.get("spectating"):
            return
        target = str(info.get("spectate_target") or "")
        label_text = (t("game.spectating_target", name=target)
                      if target else t("game.spectating"))
        label = self.assets.text(label_text, "ui", int(20 * scale),
                                 theme.ACCENT, shadow=True)
        hint = self._label("game.spectator_hint", int(14 * scale), theme.MUTED)
        rect = pygame.Rect(width // 2 - int(220 * scale),
                           height - int(150 * scale),
                           int(440 * scale), int(64 * scale))
        theme.panel(surface, rect, theme.PANEL, theme.ACCENT,
                    radius=10, alpha=220)
        surface.blit(label, (rect.centerx - label.get_width() // 2,
                             rect.y + int(10 * scale)))
        surface.blit(hint, (rect.centerx - hint.get_width() // 2,
                            rect.y + int(38 * scale)))

    # -- team health -------------------------------------------------------
    def _draw_team_health(self, surface: pygame.Surface,
                          snapshot: dict[str, Any], width: int, height: int,
                          scale: float) -> None:
        totals = [0.0, 0.0]
        counts = [0, 0]
        for player in snapshot.get("pl", []):
            team = int(player.get("tm", 0)) % 2
            totals[team] += max(0.0, float(player.get("h", 0)))
            counts[team] += 1
        averages = [totals[i] / max(1, counts[i]) for i in (0, 1)]
        rect = pygame.Rect(width - int(228 * scale), height - int(230 * scale),
                           int(210 * scale), int(72 * scale))
        theme.panel(surface, rect, alpha=210)
        title = self.assets.text(t("game.team_health"), "ui",
                                 int(15 * scale), theme.MUTED)
        surface.blit(title, (rect.x + 12, rect.y + 8))
        for i in range(2):
            team_key = "game.score_a" if i == 0 else "game.score_b"
            label = self.assets.text(f"{t(team_key)}  {int(averages[i])}",
                                     "ui", int(14 * scale), TEAM_COLORS[i])
            y = rect.y + 28 + i * 20
            surface.blit(label, (rect.x + 12, y))
            theme.bar(surface, pygame.Rect(rect.x + 108, y + 3, 84, 9),
                      averages[i] / 100.0, TEAM_COLORS[i])
