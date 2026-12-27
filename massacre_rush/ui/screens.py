"""All game screens.  Each ``draw_*`` function is called once per frame."""

from __future__ import annotations

import webbrowser
from typing import Any

import pygame

from ..config import config_path
from ..constants import (
    BOT_DIFFICULTIES,
    MAX_ROUND_TIME,
    MAX_UPGRADE_CHOICES,
    MIN_ROUND_TIME,
    MIN_UPGRADE_CHOICES,
    MODE_ORDER,
    GameSettings,
)
from ..i18n import (
    DIFFICULTY_LABELS,
    LANG_NAMES,
    LANGS,
    localised,
    t,
)
from ..render import theme
from ..render.theme import CATEGORY_COLORS, RARITY_COLORS, TEAM_COLORS
from .widgets import UIContext


def _scaled(rect: tuple[int, int, int, int], width: int,
            height: int) -> pygame.Rect:
    """Layout helper: coordinates in a 1280x720 reference space."""
    sx, sy = width / 1280, height / 720
    return pygame.Rect(int(rect[0] * sx), int(rect[1] * sy),
                       int(rect[2] * sx), int(rect[3] * sy))


def _center(surface: pygame.Surface, image: pygame.Surface, x: int, y: int) -> None:
    surface.blit(image, (x - image.get_width() // 2, y - image.get_height() // 2))


# ---------------------------------------------------------------------------
# Main menu
# ---------------------------------------------------------------------------
def draw_menu(ui: UIContext, app: Any) -> None:
    width, height = app.screen.get_size()
    ui.background()
    surface = app.screen
    title = app.assets.text(t("app.title"), "title", max(20, int(38 * ui.scale)),
                            theme.ACCENT, shadow=True)
    _center(surface, title, width // 2, 100)
    subtitle = app.assets.text(t("app.subtitle"), "ui", int(22 * ui.scale), theme.MUTED)
    _center(surface, subtitle, width // 2, 155)
    tagline = app.assets.text(t("menu.tagline"), "ui", int(18 * ui.scale), theme.GOLD)
    _center(surface, tagline, width // 2, 190)

    entries = [
        ("menu.quick", "gamepad-2", app.quick_host, True, "menu.quick_hint"),
        ("menu.training", "bug", lambda: app.set_screen("training"), False,
         "menu.training_hint"),
        ("menu.join", "log-in", lambda: app.set_screen("join"), False,
         "menu.join_hint"),
        ("menu.lan", "wifi", lambda: app.set_screen("lan"), False,
         "menu.lan_hint"),
        ("menu.settings", "settings", lambda: app.set_screen("settings"), False, ""),
        ("menu.howto", "circle-help", lambda: app.set_screen("howto"), False, ""),
        ("menu.editor", "palette", lambda: app.set_screen("editor"), False,
         "menu.editor_hint"),
        ("menu.credits", "star", lambda: app.set_screen("credits"), False, ""),
        ("menu.quit", "x", app.quit, False, ""),
    ]
    button_w, button_h = 380, 48
    x = width // 2 - button_w // 2
    y = 212
    for key, icon, action, primary, hint_key in entries:
        rect = pygame.Rect(x, y, button_w, button_h)
        if ui.button(surface, rect, t(key), icon=icon, primary=primary,
                     size=int(18 * ui.scale),
                     hint=t(hint_key) if hint_key else ""):
            action()
        y += 52

    # language switch
    lang_rect = pygame.Rect(width - 190, 24, 166, 42)
    if ui.button(surface, lang_rect, LANG_NAMES[app.config.language],
                 icon="languages", size=16):
        app.toggle_language()
    ver = app.assets.text(f"v{app.version}", "numbers", 13, theme.MUTED)
    surface.blit(ver, (18, height - 28))
    footer = app.assets.text(t("menu.footer"), "ui", 15, theme.MUTED)
    _center(surface, footer, width // 2, height - 30)
    if app.message:
        msg = app.assets.text(app.message, "ui", 18, theme.GOLD, shadow=True)
        _center(surface, msg, width // 2, height - 70)
    ui.toast(surface, app.notifications)
    ui.tooltip(surface)


# ---------------------------------------------------------------------------
# Join / LAN
# ---------------------------------------------------------------------------
def draw_join(ui: UIContext, app: Any, lan_mode: bool = False) -> None:
    surface = app.screen
    width, height = surface.get_size()
    ui.background(t("join.title") if not lan_mode else t("menu.lan"))
    left = _scaled((90, 110, 620, 520), width, height)
    ui.panel(surface, left)

    if not lan_mode:
        ui.label(surface, (left.x + 24, left.y + 24), t("join.address"),
                 17, theme.MUTED)
        value, _ = ui.text_input(surface,
                                 pygame.Rect(left.x + 24, left.y + 56,
                                             left.width - 48, 46),
                                 "join_address", app.config.last_server)
        if ui.button(surface, pygame.Rect(left.x + 24, left.y + 118,
                                          left.width - 48, 46),
                     t("join.connect"), icon="log-in", primary=True):
            app.connect_to(value)
        ui.label(surface, (left.x + 24, left.y + 182), t("join.hint"),
                 15, theme.MUTED, max_width=left.width - 48)
        ui.label(surface, (left.x + 24, left.y + 226), t("join.recent"),
                 18, theme.ACCENT)
        y = left.y + 258
        for address in app.config.recent_servers[:6]:
            rect = pygame.Rect(left.x + 24, y, left.width - 48, 36)
            if ui.button(surface, rect, address, icon="server", size=16):
                ui.values["join_address"] = address
                app.connect_to(address)
            y += 42
    else:
        ui.label(surface, (left.x + 24, left.y + 24), t("common.searching"),
                 18, theme.MUTED)
        if ui.button(surface, pygame.Rect(left.x + 24, left.y + 60, 220, 44),
                     t("join.refresh"), icon="refresh-cw"):
            app.refresh_lan()
        y = left.y + 126
        servers = app.lan_servers
        if not servers:
            ui.label(surface, (left.x + 24, y), t("join.no_lan"), 16,
                     theme.MUTED, max_width=left.width - 48)
        for server in servers[:6]:
            rect = pygame.Rect(left.x + 24, y, left.width - 48, 50)
            if ui.button(surface, rect, server.label(), icon="wifi", size=16):
                app.connect_to(server.url)
            y += 58

    right = _scaled((740, 110, 450, 520), width, height)
    ui.panel(surface, right)
    ui.icon(surface, (right.centerx - 40, right.y + 30), "network", 80, theme.ACCENT)
    ui.label(surface, (right.centerx, right.y + 140), t("howto.net"),
             22, theme.ACCENT, anchor="center")
    lines = ui.assets.wrap(t("howto.net_text"), "ui", 17,
                           theme.MUTED, right.width - 60)
    y = right.y + 180
    for line in lines:
        surface.blit(line, (right.centerx - line.get_width() // 2, y))
        y += line.get_height() + 6
    ui.label(surface, (right.centerx, right.bottom - 56),
             "UDP 45454", 16, theme.MUTED, font="numbers", anchor="center")

    if ui.button(surface, _scaled((40, 640, 200, 46), width, height),
                 t("common.back"), icon="arrow-left"):
        app.set_screen("menu")
    ui.toast(surface, app.notifications)


# ---------------------------------------------------------------------------
# Public room browser (connected to a server without a room code)
# ---------------------------------------------------------------------------
def draw_room_browser(ui: UIContext, app: Any) -> None:
    surface = app.screen
    width, height = surface.get_size()
    ui.background(t("join.lan"))
    panel = _scaled((180, 110, 920, 500), width, height)
    ui.panel(surface, panel)
    if ui.button(surface, pygame.Rect(panel.x + 20, panel.y + 18, 180, 40),
                 t("join.refresh"), icon="refresh-cw", size=16):
        app.net.list_rooms()
    ui.label(surface, (panel.centerx, panel.y + 34),
             f"{app.net.url}  •  v{app.version}", 16, theme.MUTED,
             anchor="center")
    y = panel.y + 76
    rooms = app.room_list
    if not rooms:
        ui.label(surface, (panel.centerx, panel.y + 160),
                 t("join.no_lan"), 18, theme.MUTED, anchor="center")
    for room in rooms[:7]:
        rect = pygame.Rect(panel.x + 24, y, panel.width - 48, 52)
        ui.panel(surface, rect, theme.PANEL_LIGHT, theme.BORDER, radius=8)
        ui.icon(surface, (rect.x + 12, rect.y + 12),
                "door-open" if not room.get("private") else "eye", 26,
                theme.ACCENT)
        ui.label(surface, (rect.x + 50, rect.y + 6),
                 f"{room.get('name', '?')}  [{room.get('code', '')}]",
                 18, theme.TEXT, max_width=rect.width - 390)
        extras = ""
        if room.get("training"):
            extras += f"  •  {t('training.short')}"
        if room.get("spectators"):
            extras += f"  •  {t('lobby.spectators', n=room.get('spectators', 0))}"
        ui.label(surface, (rect.x + 50, rect.y + 30),
                 f"{room.get('mode', '1v1')}  •  "
                 f"{room.get('players', 0)}/{room.get('max', 2)}  •  "
                 f"{room.get('phase', 'lobby')}{extras}",
                 14, theme.MUTED, max_width=rect.width - 390)
        if ui.button(surface, pygame.Rect(rect.right - 260, rect.y + 8,
                                          118, 36),
                     t("join.spectate"), icon="eye", size=14):
            app.spectate_room(str(room.get("code", "")))
        if ui.button(surface, pygame.Rect(rect.right - 130, rect.y + 8,
                                          118, 36),
                     t("join.connect"), icon="log-in", size=15):
            app.net.join_room(str(room.get("code", "")))
        y += 60
    if ui.button(surface, pygame.Rect(panel.x + 24, panel.bottom - 56, 200, 42),
                 t("lobby.create_room"), icon="plus", size=15):
        app.pending_action = ("create", None)
        app.net.create_room(app.config.settings().to_dict(),
                            f"{app.config.player_name}'s room")
    if ui.button(surface, _scaled((40, 640, 200, 46), width, height),
                 t("common.back"), icon="arrow-left"):
        app.set_screen("join")
    ui.toast(surface, app.notifications)


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
def draw_settings(ui: UIContext, app: Any) -> None:
    surface = app.screen
    width, height = surface.get_size()
    ui.background(t("settings.title"))
    panel = _scaled((140, 92, 1000, 560), width, height)
    ui.panel(surface, panel)
    config = app.config
    col_w = (panel.width - 72) // 2
    x1, x2 = panel.x + 28, panel.x + 44 + col_w
    y = panel.y + 30
    row = 52
    changed = False

    # -- column 1
    ui.label(surface, (x1, y), t("settings.player_name"), 16, theme.MUTED)
    name, _ = ui.text_input(surface, pygame.Rect(x1, y + 22, col_w, 40),
                            "player_name", config.player_name)
    if name.strip() and name.strip() != config.player_name:
        config.player_name = name.strip()
        changed = True
    y += row + 26

    langs = [LANG_NAMES[lang] for lang in LANGS]
    index = LANGS.index(config.language) if config.language in LANGS else 0
    new_index = ui.picker(surface, pygame.Rect(x1, y + 20, col_w, 42),
                          langs, index, t("common.language"))
    if new_index != index:
        config.language = LANGS[new_index]
        from ..i18n import set_language

        set_language(config.language)
        changed = True
    y += row + 26

    resolutions = ["1280 x 720", "1600 x 900", "1920 x 1080", "1024 x 576"]
    current = f"{config.resolution[0]} x {config.resolution[1]}"
    res_index = resolutions.index(current) if current in resolutions else 0
    new_res = ui.picker(surface, pygame.Rect(x1, y + 20, col_w, 42),
                        resolutions, res_index, t("settings.resolution"))
    if new_res != res_index:
        config.resolution = [int(v) for v in resolutions[new_res].split(" x ")]
        changed = True
        app.apply_video_settings()
    y += row + 26

    full = ui.toggle(surface, pygame.Rect(x1, y + 14, col_w, 42),
                     config.fullscreen, t("settings.fullscreen"))
    if full != config.fullscreen:
        config.fullscreen = full
        changed = True
        app.apply_video_settings()
    y += row + 20

    scale = ui.slider(surface, pygame.Rect(x1, y + 26, col_w - 70, 20),
                      config.ui_scale, 0.75, 1.75, 0.05, t("settings.ui_scale"))
    if abs(scale - config.ui_scale) > 1e-6:
        config.ui_scale = scale
        ui.scale = scale
        changed = True
    y += row + 20

    fps = ui.toggle(surface, pygame.Rect(x1, y + 10, col_w, 42),
                    config.show_fps, t("settings.fps"))
    if fps != config.show_fps:
        config.show_fps = fps
        changed = True

    # -- column 2
    y = panel.y + 30
    sfx = ui.slider(surface, pygame.Rect(x2, y + 26, col_w - 70, 20),
                    config.sfx_volume, 0, 1, 0.05, t("settings.sfx"))
    if abs(sfx - config.sfx_volume) > 1e-6:
        config.sfx_volume = sfx
        changed = True
    y += row + 26

    music = ui.slider(surface, pygame.Rect(x2, y + 26, col_w - 70, 20),
                      config.music_volume, 0, 1, 0.05, t("settings.music"))
    if abs(music - config.music_volume) > 1e-6:
        config.music_volume = music
        changed = True
    y += row + 26

    numbers = ui.toggle(surface, pygame.Rect(x2, y + 8, col_w, 42),
                        config.show_damage_numbers, t("settings.damage_numbers"))
    if numbers != config.show_damage_numbers:
        config.show_damage_numbers = numbers
        changed = True
    y += row + 20

    shake = ui.toggle(surface, pygame.Rect(x2, y + 8, col_w, 42),
                      config.screen_shake, t("settings.shake"))
    if shake != config.screen_shake:
        config.screen_shake = shake
        changed = True
    y += row + 20

    crosshairs = [str(i + 1) for i in range(max(1, app.assets.available_crosshairs()))]
    cross = ui.picker(surface, pygame.Rect(x2, y + 20, col_w, 42), crosshairs,
                      min(config.crosshair, len(crosshairs) - 1),
                      t("settings.crosshair"))
    if cross != config.crosshair:
        config.crosshair = cross
        changed = True
    y += row + 26

    ui.label(surface, (x2, y + 6),
             t("settings.config_path", path=str(config_path())), 14,
             theme.MUTED, max_width=col_w)
    ui.label(surface, (x2, y + 34), t("settings.hint"), 14, theme.MUTED)
    if ui.button(surface, pygame.Rect(x2, y + 62, 200, 40),
                 t("settings.reset"), icon="rotate-ccw", size=16):
        app.reset_config()

    if changed:
        config.save()
    if ui.button(surface, _scaled((40, 640, 200, 46), width, height),
                 t("common.back"), icon="arrow-left"):
        app.set_screen("menu")
    ui.toast(surface, app.notifications)


# ---------------------------------------------------------------------------
# Training (bots)
# ---------------------------------------------------------------------------
def draw_training(ui: UIContext, app: Any) -> None:
    surface = app.screen
    width, height = surface.get_size()
    ui.background(t("training.title"))
    panel = _scaled((200, 100, 880, 520), width, height)
    ui.panel(surface, panel)
    title = app.assets.text(t("training.title"), "title",
                            max(18, int(28 * ui.scale)), theme.ACCENT, shadow=True)
    _center(surface, title, width // 2, panel.y + 44)
    subtitle = app.assets.text(t("training.subtitle"), "ui",
                               int(17 * ui.scale), theme.MUTED)
    _center(surface, subtitle, width // 2, panel.y + 84)

    settings = app.training_settings
    col = (panel.width - 140) // 2
    x1, x2 = panel.x + 50, panel.x + 90 + col
    y = panel.y + 122
    step = 68

    ui.icon(surface, (x1 - 34, y + 6), "bug", 26, theme.GREEN)
    modes = list(MODE_ORDER)
    mode_index = MODE_ORDER.index(settings.get("mode", "1v1")) \
        if settings.get("mode") in MODE_ORDER else 0
    new_mode = ui.picker(surface, pygame.Rect(x1, y, col, 40),
                         modes, mode_index, t("training.mode"))
    settings["mode"] = MODE_ORDER[new_mode]

    ui.icon(surface, (x2 - 34, y + 6), "gauge", 26, theme.ACCENT)
    difficulty_labels = [localised(DIFFICULTY_LABELS[name])
                         for name in BOT_DIFFICULTIES]
    diff_index = BOT_DIFFICULTIES.index(settings.get("bot_difficulty", "normal")) \
        if settings.get("bot_difficulty") in BOT_DIFFICULTIES else 1
    new_diff = ui.picker(surface, pygame.Rect(x2, y, col, 40),
                         difficulty_labels, diff_index,
                         t("training.difficulty"))
    settings["bot_difficulty"] = BOT_DIFFICULTIES[new_diff]
    y += step

    ui.icon(surface, (x1 - 34, y + 8), "trophy", 24, theme.GOLD)
    rounds = ui.slider(surface, pygame.Rect(x1, y + 20, col - 70, 18),
                       int(settings.get("rounds", 3)), 1, 7, 1,
                       t("training.rounds"))
    settings["rounds"] = int(rounds)

    ui.icon(surface, (x2 - 34, y + 6), "skull", 26, theme.RED)
    zone = ui.toggle(surface, pygame.Rect(x2, y, col, 40),
                     bool(settings.get("zone_enabled", True)),
                     t("training.zone"))
    settings["zone_enabled"] = zone
    y += step

    ui.icon(surface, (x1 - 34, y + 6), "footprints", 26, theme.ACCENT)
    map_modes = ["fixed", "random", "custom", "file"]
    map_labels = [t("setting.map_fixed"), t("setting.map_random"),
                  t("setting.map_custom"), t("setting.map_file")]
    map_index = (map_modes.index(settings.get("map_mode", "fixed"))
                 if settings.get("map_mode", "fixed") in map_modes else 0)
    new_map = ui.picker(surface, pygame.Rect(x1, y, col, 40),
                        map_labels, map_index, t("setting.map"))
    settings["map_mode"] = map_modes[new_map]
    if settings["map_mode"] == "file":
        name_value, _ = ui.text_input(
            surface, pygame.Rect(x2, y + 4, col, 36), "map_name",
            str(settings.get("map_name", "")), t("setting.map_name_hint"),
            max_length=32)
        settings["map_name"] = name_value.strip()
        settings["map_seed"] = ""
    elif settings["map_mode"] != "fixed":
        warn = app.assets.text(t("setting.map_warn"), "ui", 14, theme.GOLD)
        surface.blit(warn, (x2, y - 4))
        seed_value, _ = ui.text_input(
            surface, pygame.Rect(x2, y + 16, col, 36), "map_seed",
            str(settings.get("map_seed", "")), t("setting.map_seed_hint"),
            max_length=24)
        settings["map_seed"] = seed_value.strip()
        settings["map_name"] = ""
    else:
        settings["map_seed"] = ""
        settings["map_name"] = ""
    y += step

    # Your side: fight for either team — previously training always put
    # the human on ALPHA, even in 1v2 where ALPHA is the lone slot.
    ui.icon(surface, (x1 - 34, y + 6), "users", 26, theme.GREEN)
    team_options = [t("lobby.team_a"), t("lobby.team_b")]
    team_index = 1 if settings.get("player_team") == 1 else 0
    new_team = ui.picker(surface, pygame.Rect(x1, y, col, 40),
                         team_options, team_index, t("training.team"))
    settings["player_team"] = new_team

    ui.icon(surface, (x2 - 34, y + 6), "info", 26, theme.MUTED)
    hint_y = y + 4
    for line in app.assets.wrap(t("training.hint"), "ui", 15,
                                theme.MUTED, col - 10):
        surface.blit(line, (x2, hint_y))
        hint_y += line.get_height() + 4

    if ui.button(surface, pygame.Rect(panel.centerx - 205,
                                      panel.bottom - 88, 410, 52),
                 t("training.start"), icon="play", primary=True):
        app.start_training(settings)
    if ui.button(surface, _scaled((40, 640, 200, 46), width, height),
                 t("common.back"), icon="arrow-left"):
        app.set_screen("menu")
    ui.toast(surface, app.notifications)


# ---------------------------------------------------------------------------
# How to play
# ---------------------------------------------------------------------------
def draw_howto(ui: UIContext, app: Any) -> None:
    surface = app.screen
    width, height = surface.get_size()
    ui.background(t("howto.title"))
    panel = _scaled((120, 90, 1040, 560), width, height)
    ui.panel(surface, panel)
    x = panel.x + 40
    y = panel.y + 30
    blocks = [
        ("swords", "howto.rounds"),
        ("sparkles", "howto.upgrades"),
        ("star", "howto.solo"),
        ("skull", "howto.zone"),
        ("heart-pulse", "howto.zone_damage"),
    ]
    for icon, key in blocks:
        ui.icon(surface, (x, y + 4), icon, 28, theme.ACCENT)
        lines = ui.assets.wrap(t(key), "ui", 18, theme.TEXT, panel.width - 120)
        for line in lines:
            surface.blit(line, (x + 44, y))
            y += line.get_height() + 4
        y += 18

    ui.label(surface, (x, y + 4), t("howto.controls"), 20, theme.GOLD)
    y += 34
    controls = [("keyboard", "howto.move", "howto.wasd"),
                ("mouse", "howto.aim", "howto.mouse"),
                ("crosshair", "howto.shoot", "howto.lmb"),
                ("wind", "howto.dash", "howto.space"),
                ("medal", "howto.scoreboard", "howto.tab"),
                ("eye", "howto.spectate", "howto.qe")]
    for icon, action, key in controls:
        ui.icon(surface, (x, y), icon, 22, theme.MUTED)
        ui.label(surface, (x + 34, y), t(action), 17, theme.TEXT)
        key_label = app.assets.text(t(key), "numbers", 15, theme.ACCENT)
        surface.blit(key_label, (x + 330, y + 2))
        y += 26
    if ui.button(surface, _scaled((40, 640, 200, 46), width, height),
                 t("common.back"), icon="arrow-left"):
        app.set_screen("menu")
    ui.toast(surface, app.notifications)


# ---------------------------------------------------------------------------
# Credits
# ---------------------------------------------------------------------------
CREDITS_SECTIONS: tuple[tuple[str, str, tuple[tuple[str, str], ...]], ...] = (
    ("credits.fonts", "palette", (
        ("credits.press2p", "https://fonts.google.com/specimen/Press+Start+2P"),
        ("credits.dotgothic", "https://fonts.google.com/specimen/DotGothic16"),
        ("credits.pixelify", "https://fonts.google.com/specimen/Pixelify+Sans"),
        ("credits.rubik", "https://fonts.google.com/specimen/Rubik+Pixels"),
        ("credits.silkscreen", "https://fonts.google.com/specimen/Silkscreen"),
    )),
    ("credits.assets", "sparkles", (
        ("credits.kenney", "https://kenney.nl/assets/scribble-dungeons"),
    )),
    ("credits.icons", "star", (
        ("credits.lucide", "https://lucide.dev"),
    )),
    ("credits.tech", "wrench", (
        ("credits.python", "https://www.python.org"),
        ("credits.pygame", "https://www.pygame.org"),
        ("credits.socketio", "https://socket.io"),
        ("credits.aiohttp", "https://docs.aiohttp.org"),
    )),
)


def draw_credits(ui: UIContext, app: Any) -> None:
    surface = app.screen
    width, height = surface.get_size()
    ui.background()
    title = app.assets.text(t("credits.title"), "title",
                            max(18, int(28 * ui.scale)), theme.ACCENT, shadow=True)
    _center(surface, title, width // 2, 52)
    subtitle = app.assets.text(t("credits.subtitle"), "ui",
                               int(16 * ui.scale), theme.MUTED)
    _center(surface, subtitle, width // 2, 94)
    hint = app.assets.text(t("credits.open"), "ui", int(13 * ui.scale), theme.GOLD)
    _center(surface, hint, width // 2, 122)

    panel = _scaled((140, 148, 1000, 470), width, height)
    ui.panel(surface, panel)
    y = panel.y + 10
    for section_key, icon, entries in CREDITS_SECTIONS:
        ui.icon(surface, (panel.x + 28, y + 1), icon, 20, theme.ACCENT)
        ui.label(surface, (panel.x + 58, y), t(section_key), 16, theme.ACCENT)
        y += 26
        for label_key, url in entries:
            rect = pygame.Rect(panel.x + 40, y, panel.width - 80, 28)
            hovered = rect.collidepoint(ui.mouse)
            if hovered:
                ui.panel(surface, rect, theme.PANEL_LIGHT, theme.ACCENT_DARK,
                         radius=7)
            label = app.assets.fit_text(t(label_key), rect.width - 300,
                                        "ui", 15,
                                        theme.blend(theme.TEXT, (255, 255, 255),
                                                    0.2 if hovered else 0.0))
            surface.blit(label, (rect.x + 12, rect.centery - label.get_height() // 2))
            link = app.assets.fit_text(url, 280, "ui", 12, theme.MUTED)
            surface.blit(link, (rect.right - link.get_width() - 12,
                                rect.centery - link.get_height() // 2))
            if ui.click and rect.collidepoint(ui.click_pos):
                webbrowser.open(url)
            y += 30
        y += 4

    if ui.button(surface, _scaled((40, 640, 200, 46), width, height),
                 t("common.back"), icon="arrow-left"):
        app.set_screen("menu")
    ui.toast(surface, app.notifications)


# ---------------------------------------------------------------------------
# Lobby
# ---------------------------------------------------------------------------
def draw_lobby(ui: UIContext, app: Any) -> None:
    surface = app.screen
    width, height = surface.get_size()
    ui.background()
    room = app.room or {}
    settings = GameSettings.from_dict(room.get("settings"))
    is_host = room.get("host") == app.local_id
    players: list[dict[str, Any]] = room.get("players", [])

    header = _scaled((40, 24, 1200, 64), width, height)
    ui.panel(surface, header)
    ui.icon(surface, (header.x + 16, header.y + 14), "users", 34, theme.ACCENT)
    ui.label(surface, (header.x + 66, header.y + 8), t("lobby.title"),
             26, theme.TEXT)
    code = str(room.get("code", "-----"))
    code_label = app.assets.text(f"{t('lobby.code')}: {code}", "numbers", 22, theme.GOLD)
    surface.blit(code_label, (header.centerx - code_label.get_width() // 2,
                              header.y + 18))
    if ui.button(surface, pygame.Rect(header.right - 190, header.y + 12, 82, 40),
                 t("common.copy"), icon="copy", size=14):
        app.copy_to_clipboard(code)
        app.notification(t("common.copied"))
    if ui.button(surface, pygame.Rect(header.right - 100, header.y + 12, 86, 40),
                 t("lobby.copy_invite"), icon="link", size=13):
        app.copy_invite()
    extra = ""
    if settings.training:
        extra += f"  •  {t('training.short')}"
    spectators = room.get("spectators") or []
    if spectators:
        extra += f"  •  {t('lobby.spectators', n=len(spectators))}"
    status = app.assets.text(
        f"{t('lobby.slots', used=len(players), total=settings.max_players)}"
        f"  •  {t('setting.mode')}: {settings.mode}  •  {settings.rounds} "
        f"{t('setting.rounds').lower()}{extra}",
        "ui", 16, theme.MUTED)
    _center(surface, status, width // 2, 104)

    # -- teams -------------------------------------------------------------
    left = _scaled((40, 132, 470, 420), width, height)
    ui.panel(surface, left)
    for team in (0, 1):
        team_rect = pygame.Rect(left.x + 14, left.y + 14 + team * 200,
                                left.width - 28, 188)
        ui.panel(surface, team_rect, theme.BG_SOFT,
                 TEAM_COLORS[team], radius=10)
        ui.label(surface, (team_rect.x + 16, team_rect.y + 10),
                 t("lobby.team_a") if team == 0 else t("lobby.team_b"),
                 18, TEAM_COLORS[team])
        capacity = settings.team_sizes[team]
        for slot in range(capacity):
            member = next((p for p in players
                           if int(p.get("team", 0)) == team
                           and int(p.get("slot", 0)) == slot), None)
            slot_rect = pygame.Rect(team_rect.x + 14,
                                    team_rect.y + 42 + slot * 42,
                                    team_rect.width - 28, 36)
            ui.panel(surface, slot_rect,
                     theme.PANEL_LIGHT if member else theme.PANEL,
                     theme.BORDER if member else (55, 62, 86), radius=7)
            if member:
                color = theme.GREEN if member.get("ready") else theme.GOLD
                ui.icon(surface, (slot_rect.x + 8, slot_rect.y + 8),
                        "check" if member.get("ready") else "clock", 18, color)
                name = str(member.get("name", "?"))
                tags = []
                if member.get("id") == app.local_id:
                    tags.append(t("common.you"))
                if member.get("host"):
                    tags.append(t("common.host"))
                if member.get("bot"):
                    tags.append(t("lobby.bot"))
                if not member.get("connected", True):
                    tags.append(t("lobby.slot_disconnected"))
                label = app.assets.text(
                    f"{name}" + (f"  [{' / '.join(tags)}]" if tags else ""),
                    "ui", 16, theme.TEXT if member.get("connected", True)
                    else theme.MUTED)
                surface.blit(label, (slot_rect.x + 34, slot_rect.y + 7))
            else:
                ui.label(surface, (slot_rect.x + 12, slot_rect.y + 6),
                         t("lobby.empty_slot"), 15, theme.MUTED)
                # Anyone *playing* may take an empty slot — including the
                # host, who used to be stuck on ALPHA forever.  Spectators
                # (no team slot to take) get no button.
                if app.local_id and not getattr(app, "spectating", False):
                    if ui.button(surface, pygame.Rect(slot_rect.right - 84,
                                                      slot_rect.y + 2, 78, 32),
                                 "+", size=16):
                        app.net.choose_team(team, slot)

    # -- settings ----------------------------------------------------------
    right = _scaled((530, 132, 710, 470), width, height)
    ui.panel(surface, right)
    ui.label(surface, (right.x + 20, right.y + 12), t("lobby.settings"),
             20, theme.ACCENT)
    ui.label(surface, (right.right - 20, right.y + 16),
             t("lobby.settings_hint"), 13, theme.MUTED, anchor="topright")
    col = (right.width - 60) // 2
    x1, x2 = right.x + 20, right.x + 40 + col
    y1 = right.y + 62
    step = 52

    def changed(key: str, value: Any) -> None:
        nonlocal_settings = dict(app.pending_settings or settings.to_dict())
        nonlocal_settings[key] = value
        app.update_settings(nonlocal_settings)

    mode_index = MODE_ORDER.index(settings.mode) if settings.mode in MODE_ORDER else 0
    new_mode = ui.picker(surface, pygame.Rect(x1, y1, col, 36),
                         list(MODE_ORDER),
                         mode_index, t("setting.mode"), disabled=not is_host)
    if new_mode != mode_index and is_host:
        changed("mode", MODE_ORDER[new_mode])

    rounds = ui.slider(surface, pygame.Rect(x1, y1 + step + 16, col - 60, 16),
                       settings.rounds, 1, 11, 1, t("setting.rounds"))
    if is_host and int(rounds) != settings.rounds:
        changed("rounds", int(rounds))

    round_time = ui.slider(surface, pygame.Rect(x1, y1 + 2 * step + 16, col - 60, 16),
                           settings.round_time, MIN_ROUND_TIME, MAX_ROUND_TIME, 15,
                           t("setting.round_time"), "s")
    if is_host and int(round_time) != int(settings.round_time):
        changed("round_time", int(round_time))

    choices = ui.picker(surface, pygame.Rect(x1, y1 + 3 * step + 8, col, 36),
                        [str(n) for n in range(MIN_UPGRADE_CHOICES,
                                               MAX_UPGRADE_CHOICES + 1)],
                        settings.upgrade_choices - MIN_UPGRADE_CHOICES,
                        t("setting.upgrade_choices"), disabled=not is_host)
    if is_host and choices + MIN_UPGRADE_CHOICES != settings.upgrade_choices:
        changed("upgrade_choices", choices + MIN_UPGRADE_CHOICES)

    zone = ui.toggle(surface, pygame.Rect(x1, y1 + 4 * step + 6, col, 38),
                     settings.zone_enabled, t("setting.zone_enabled"))
    if is_host and zone != settings.zone_enabled:
        changed("zone_enabled", zone)

    draft_time = ui.slider(surface, pygame.Rect(x1, y1 + 5 * step + 22, col - 60, 16),
                           settings.draft_time, 10, 60, 5, t("setting.draft_time"), "s")
    if is_host and int(draft_time) != int(settings.draft_time):
        changed("draft_time", int(draft_time))

    zone_start = ui.slider(surface, pygame.Rect(x2, y1 + 16, col - 60, 16),
                           settings.zone_start, 30, 210, 15,
                           t("setting.zone_start"), "s")
    if is_host and int(zone_start) != int(settings.zone_start):
        changed("zone_start", int(zone_start))

    zone_speed = ui.slider(surface, pygame.Rect(x2, y1 + step + 16, col - 60, 16),
                           settings.zone_speed, 0.5, 2.0, 0.25,
                           t("setting.zone_speed"), "x")
    if is_host and abs(zone_speed - settings.zone_speed) > 1e-6:
        changed("zone_speed", zone_speed)

    ff = ui.toggle(surface, pygame.Rect(x2, y1 + 2 * step + 6, col, 38),
                   settings.friendly_fire, t("setting.friendly_fire"))
    if is_host and ff != settings.friendly_fire:
        changed("friendly_fire", ff)

    solo = ui.toggle(surface, pygame.Rect(x2, y1 + 3 * step + 6, col, 38),
                     settings.solo_bonus, t("setting.solo_bonus"))
    if is_host and solo != settings.solo_bonus:
        changed("solo_bonus", solo)

    private = ui.toggle(surface, pygame.Rect(x2, y1 + 4 * step + 6, col, 38),
                        settings.private, t("setting.private"))
    if is_host and private != settings.private:
        changed("private", private)

    # -- map: the hand-built village by default; random maps are optional --
    map_modes = ["fixed", "random", "custom", "file"]
    map_labels = [t("setting.map_fixed"), t("setting.map_random"),
                  t("setting.map_custom"), t("setting.map_file")]
    map_index = (map_modes.index(settings.map_mode)
                 if settings.map_mode in map_modes else 0)
    new_map = ui.picker(surface, pygame.Rect(x2, y1 + 5 * step + 6, col, 36),
                        map_labels, map_index, t("setting.map"),
                        disabled=not is_host)
    if is_host and new_map != map_index:
        changed("map_mode", map_modes[new_map])
    if settings.map_mode == "file":
        name_value, _ = ui.text_input(surface,
                                      pygame.Rect(x2, y1 + 5 * step + 50,
                                                  col, 36),
                                      "map_name", str(settings.map_name),
                                      t("setting.map_name_hint"),
                                      max_length=32)
        if is_host and name_value.strip() != settings.map_name:
            changed("map_name", name_value.strip())
    elif settings.map_mode != "fixed":
        warn = app.assets.text(t("setting.map_warn"), "ui", 14, theme.GOLD)
        surface.blit(warn, (x2, y1 + 5 * step + 48))
        seed_value, _ = ui.text_input(surface,
                                      pygame.Rect(x2, y1 + 5 * step + 68, col, 36),
                                      "map_seed", str(settings.map_seed),
                                      t("setting.map_seed_hint"),
                                      max_length=24)
        if is_host and seed_value.strip() != settings.map_seed:
            changed("map_seed", seed_value.strip())

    # -- actions -----------------------------------------------------------
    bottom = _scaled((40, 570, 1200, 110), width, height)
    me = next((p for p in players if p.get("id") == app.local_id), {})
    ready = bool(me.get("ready"))
    if ui.button(surface, pygame.Rect(bottom.x, bottom.y + 20, 220, 52),
                 t("lobby.unready") if ready else t("lobby.ready"),
                 icon="check" if not ready else "rotate-ccw", primary=not ready):
        app.net.set_ready(not ready)
    missing = settings.max_players - len(players)
    if settings.training:
        # Training rooms come back to the lobby empty-handed (after a
        # match): the server fills the bot slots on start, so the host
        # must be able to press START without a full house.
        hint = app.assets.fit_text(t("training.hint"), 330,
                                   "ui", 18, theme.GREEN)
    elif missing > 0:
        hint = app.assets.fit_text(t("lobby.need_players", n=missing), 330,
                                   "ui", 18, theme.GOLD)
    elif not all(p.get("ready") for p in players):
        hint = app.assets.fit_text(t("error.not_ready"), 330, "ui", 18,
                                   theme.GOLD)
    else:
        hint = app.assets.fit_text(t("lobby.all_ready"), 320, "ui", 18,
                                   theme.GREEN)
    _center(surface, hint, width // 2 - 120, bottom.y + 44)

    if is_host:
        if ui.button(surface, pygame.Rect(bottom.right - 470, bottom.y + 20,
                                          260, 52),
                     t("lobby.start"), icon="play", primary=True,
                     disabled=not (settings.training
                                   or (missing <= 0
                                       and all(p.get("ready") for p in players)))):
            app.net.start_match()
    if ui.button(surface, pygame.Rect(bottom.right - 190, bottom.y + 20, 190, 52),
                 t("lobby.leave"), icon="door-open"):
        app.leave_room()
    ui.toast(surface, app.notifications)


# ---------------------------------------------------------------------------
# Upgrade draft
# ---------------------------------------------------------------------------
def draw_draft(ui: UIContext, app: Any) -> None:
    surface = app.screen
    width, height = surface.get_size()
    ui.background()
    draft = app.draft or {}
    cards: list[dict[str, Any]] = draft.get("cards", [])
    total = int(draft.get("total", 1))
    done = int(draft.get("done", 0))
    remaining = float(draft.get("remaining", 0))
    round_no = int(draft.get("round", app.snapshot.get("r", 1) if app.snapshot else 1))

    title = app.assets.text(t("draft.title"), "title",
                            max(16, int(24 * ui.scale)), theme.GOLD, shadow=True)
    _center(surface, title, width // 2, 56)
    subtitle = app.assets.text(
        f"{t('draft.round', round=round_no)}   •   "
        f"{t('draft.pick_of', a=min(done + 1, total), b=total)}",
        "ui", 20, theme.TEXT)
    _center(surface, subtitle, width // 2, 100)
    if draft.get("solo"):
        banner = app.assets.text(t("draft.solo_bonus"), "ui", 19,
                                 theme.GOLD, shadow=True)
        _center(surface, banner, width // 2, 132)

    bar_rect = pygame.Rect(width // 2 - 220, 168, 440, 8)
    theme.bar(surface, bar_rect,
              max(0.0, remaining / max(1.0, app.draft_time)), theme.ACCENT)
    timer = app.assets.text(t("draft.time_left", n=int(remaining)),
                            "ui", 15, theme.MUTED)
    _center(surface, timer, width // 2, 190)

    if not cards:
        waiting = app.assets.text(t("draft.waiting"), "ui", 24, theme.MUTED)
        _center(surface, waiting, width // 2, height // 2)
    else:
        count = len(cards)
        card_w = min(300, (width - 100 - (count - 1) * 20) // count)
        card_h = min(350, height - 320)
        start_x = width // 2 - (count * card_w + (count - 1) * 20) // 2
        for index, card in enumerate(cards):
            rect = pygame.Rect(start_x + index * (card_w + 20), 218,
                               card_w, card_h)
            rarity = str(card.get("rarity", "common"))
            color = RARITY_COLORS.get(rarity, theme.MUTED)
            hovered = rect.collidepoint(ui.mouse)
            ui.panel(surface, rect,
                     theme.blend(theme.PANEL, color, 0.10 if hovered else 0.02),
                     color if hovered else theme.BORDER, radius=14)
            # icon + category
            ui.icon(surface, (rect.centerx - 34, rect.y + 24),
                    str(card.get("icon", "star")), 68, color)
            category = str(card.get("category", "utility"))
            cat = app.assets.text(
                t(f"category.{category}"), "ui", 15,
                CATEGORY_COLORS.get(category, theme.MUTED))
            _center(surface, cat, rect.centerx, rect.y + 108)
            name = app.assets.fit_text(localised(card.get("name", {})),
                                       rect.width - 30, "ui", 23, theme.TEXT)
            _center(surface, name, rect.centerx, rect.y + 142)
            desc_lines = ui.assets.wrap(localised(card.get("desc", {})), "ui", 17,
                                        theme.MUTED, rect.width - 40)
            y = rect.y + 178
            for line in desc_lines[:6]:
                surface.blit(line, (rect.centerx - line.get_width() // 2, y))
                y += line.get_height() + 4
            rarity_label = app.assets.text(t(f"rarity.{rarity}"), "numbers",
                                           13, color)
            _center(surface, rarity_label, rect.centerx, rect.bottom - 56)
            level = int((draft.get("build") or {}).get(card.get("id"), 0))
            stack = app.assets.text(
                t("draft.maxed") if level >= int(card.get("max_stack", 3))
                else t("draft.stack", n=level + 1), "ui", 14, theme.MUTED)
            _center(surface, stack, rect.centerx, rect.bottom - 34)
            key_rect = pygame.Rect(rect.x + 12, rect.y + 12, 32, 24)
            ui.panel(surface, key_rect, theme.BG_SOFT, color, radius=6)
            number = app.assets.text(str(index + 1), "numbers", 15, color)
            _center(surface, number, key_rect.centerx, key_rect.centery)
            if rect.collidepoint(ui.click_pos) and ui.click:
                app.pick(str(card.get("id")))
            if ui.pressed_key(getattr(pygame, f"K_{index + 1}")):
                app.pick(str(card.get("id")))

    ui.label(surface, (width // 2, height - 96), t("draft.instruction"),
             17, theme.MUTED, anchor="center")
    # owned build
    build: dict[str, int] = draft.get("build", {}) or {}
    if build:
        from ..upgrades import BY_ID

        label = app.assets.text(t("draft.owned"), "ui", 16, theme.MUTED)
        surface.blit(label, (24, height - 58))
        x = 24 + label.get_width() + 12
        for upgrade_id, level in list(build.items())[:14]:
            upgrade = BY_ID.get(upgrade_id)
            if not upgrade:
                continue
            ui.icon(surface, (x, height - 60), upgrade.icon, 26,
                    CATEGORY_COLORS.get(upgrade.category, theme.TEXT))
            if level > 1:
                num = app.assets.text(str(level), "numbers", 11, theme.GOLD)
                surface.blit(num, (x + 18, height - 44))
            x += 32
    ui.toast(surface, app.notifications)


# ---------------------------------------------------------------------------
# In-game / results
# ---------------------------------------------------------------------------
def draw_game(ui: UIContext, app: Any, dt: float) -> None:
    surface = app.screen
    width, height = surface.get_size()
    snapshot = getattr(app, "render_snapshot", None) or app.snapshot or {}
    app.renderer.update(dt)
    app.renderer.draw(surface, snapshot, app.local_id, ui.mouse,
                      app.config.crosshair, app.config.show_damage_numbers)
    follow = getattr(app.renderer, "follow_id", None)
    spectate_target = next(
        (str(p.get("n", "")) for p in snapshot.get("pl", [])
         if isinstance(p, dict) and p.get("i") == follow), "")
    room = app.room or {}
    app.hud.draw(surface, snapshot, app.local_id, {
        "ping": app.net.ping_ms,
        "fps": app.fps,
        "show_fps": app.config.show_fps,
        "rounds": room.get("settings", {}).get("rounds", 5),
        "build": app.build,
        "scoreboard": getattr(app, "scoreboard_open", False),
        "spectating": getattr(app, "spectating", False),
        "spectate_target": spectate_target,
        "spectators": len(room.get("spectators") or []),
        "training": bool(room.get("settings", {}).get("training", False)),
    }, dt)

    if app.paused:
        shade = pygame.Surface((width, height), pygame.SRCALPHA)
        # light enough that the arena behind stays readable while paused
        shade.fill((8, 10, 20, 110))
        surface.blit(shade, (0, 0))
        label = app.assets.text(t("game.paused"), "title", 30, theme.ACCENT)
        _center(surface, label, width // 2, height // 2 - 90)
        if ui.button(surface, pygame.Rect(width // 2 - 150, height // 2 - 20,
                                          300, 50),
                     t("game.resume"), icon="play", primary=True):
            app.paused = False
        if ui.button(surface, pygame.Rect(width // 2 - 150, height // 2 + 46,
                                          300, 50),
                     t("game.quit_to_menu"), icon="door-open"):
            app.leave_room()
    ui.toast(surface, app.notifications)


def _local_team(app: Any, snapshot: dict[str, Any]) -> int | None:
    """The team of the player behind this screen, if there is one."""
    local_id = str(getattr(app, "local_id", "") or "")
    for player in snapshot.get("pl", []) or []:
        if isinstance(player, dict) and str(player.get("i", "")) == local_id:
            try:
                return int(player.get("tm", -1))
            except (TypeError, ValueError):
                return None
    return None


def elimination_reason(winner: Any, my_team: int | None,
                       spectating: bool) -> str:
    """Team-relative wording for the elimination line.

    One screen is shared by every viewer, so "enemy team eliminated" may
    only go to the winners — the losers are told their own team fell, and
    spectators get the wiped team named outright.
    """
    if winner is None:
        return t("result.reason_both_wiped")
    if my_team is None or spectating:
        return t("result.reason_team_wiped",
                 team=t("game.score_a") if winner == 0 else t("game.score_b"))
    if winner == my_team:
        return t("result.reason_elimination")
    return t("result.reason_eliminated_us")


def draw_results(ui: UIContext, app: Any, dt: float) -> None:
    surface = app.screen
    width, height = surface.get_size()
    snapshot = getattr(app, "render_snapshot", None) or app.snapshot or {}
    phase = snapshot.get("p", "round_end")
    if phase == "round_end":
        draw_game(ui, app, dt)
    else:
        ui.background()
    shade = pygame.Surface((width, height), pygame.SRCALPHA)
    # dark enough for the verdict to pop, light enough to still see the
    # arena (or the menu grid) behind it
    shade.fill((8, 10, 20, 135 if phase == "round_end" else 220))
    surface.blit(shade, (0, 0))
    result = snapshot.get("res") or {}
    winner = snapshot.get("mw") if phase == "game_over" else result.get("winner")
    scores = snapshot.get("sc") or [0, 0]

    if phase == "game_over":
        heading = (t("result.match_winner", team=t("game.score_a")
                     if winner == 0 else t("game.score_b"))
                   if winner is not None else t("result.match_draw"))
        color = TEAM_COLORS[winner] if winner is not None else theme.GOLD
    else:
        heading = (t("result.round_winner", team=t("game.score_a")
                     if winner == 0 else t("game.score_b"))
                   if winner is not None else t("result.round_draw"))
        color = TEAM_COLORS[winner] if winner is not None else theme.GOLD
    title = app.assets.fit_text(heading, width - 100, "title", 28, color)
    _center(surface, title, width // 2, height // 2 - 130)
    score = app.assets.text(t("result.score", a=scores[0], b=scores[1]),
                            "numbers", 26, theme.TEXT)
    _center(surface, score, width // 2, height // 2 - 66)

    if phase == "round_end":
        # Round verdict: why this round ended.  The health comparison is
        # shown ONLY when the timeout actually decided the round — never for
        # eliminations, and never for the match (health only scores rounds).
        if result.get("reason") == "elimination":
            reason_text = elimination_reason(
                result.get("winner"), _local_team(app, snapshot),
                bool(getattr(app, "spectating", False)))
        else:
            reason_text = t("result.reason_timeout")
        reason = app.assets.text(reason_text, "ui", 19, theme.MUTED)
        _center(surface, reason, width // 2, height // 2 - 22)
        if result.get("reason") != "elimination":
            health = result.get("health") or [0, 0]
            health_label = app.assets.text(
                t("result.reason_health", a=health[0], b=health[1]), "ui", 17, theme.MUTED)
            _center(surface, health_label, width // 2, height // 2 + 10)
    else:
        # Match verdict: only the score and the number of rounds — health
        # never decides the match, so it must not be shown as its reason.
        played = int(result.get("round", snapshot.get("r", 0)) or 0)
        rounds_label = app.assets.text(t("result.rounds_left", n=played),
                                       "ui", 19, theme.MUTED)
        _center(surface, rounds_label, width // 2, height // 2 - 22)

    if phase == "round_end":
        seconds = max(0, int(6 - float(snapshot.get("pt", 0))))
        key = "result.final_in" if result.get("over") else "result.next_round"
        countdown = app.assets.text(t(key, n=seconds), "ui", 17, theme.GOLD)
        _center(surface, countdown, width // 2, height // 2 + 54)
    else:
        is_host = (app.room or {}).get("host") == app.local_id
        if is_host and ui.button(surface,
                                 pygame.Rect(width // 2 - 230, height // 2 + 54,
                                             220, 50),
                                 t("result.rematch"), icon="rotate-ccw",
                                 primary=True):
            app.net.rematch()
        # Participants really return to the lobby (server-side, keeping
        # their slots); spectators have no match slot to return with, so
        # for them the button stays an honest "leave".
        spectating = bool(getattr(app, "spectating", False))
        if ui.button(surface, pygame.Rect(width // 2 + 10, height // 2 + 54,
                                         220, 50),
                     t("game.quit_to_menu") if spectating
                     else t("result.back_to_lobby"), icon="door-open"):
            if spectating:
                app.leave_room()
            else:
                app.net.to_lobby()
    if getattr(app, "scoreboard_open", False):
        scale = max(0.85, min(1.4, width / 1280))
        app.hud.draw_scoreboard(
            surface, snapshot, app.local_id,
            {"ping": app.net.ping_ms,
             "spectators": len((app.room or {}).get("spectators") or [])},
            width, height, scale)
    ui.toast(surface, app.notifications)


def draw_connecting(ui: UIContext, app: Any) -> None:
    surface = app.screen
    width, height = surface.get_size()
    ui.background()
    spinner = "".join("▪" if (int(ui.time * 6) % 4) == i else "▫"
                      for i in range(4))
    label = app.assets.text(spinner, "numbers", 40, theme.ACCENT)
    _center(surface, label, width // 2, height // 2 - 60)
    message = app.assets.text(app.message or t("common.connecting"),
                              "ui", 22, theme.TEXT)
    _center(surface, message, width // 2, height // 2 + 10)
    if ui.button(surface, pygame.Rect(width // 2 - 100, height // 2 + 60,
                                      200, 46),
                 t("common.cancel"), icon="x"):
        app.cancel_connect()
    ui.toast(surface, app.notifications)
