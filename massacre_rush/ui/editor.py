"""In-game map editor — paint unofficial maps and play them in lobbies.

The editor paints a 30×20 grid (the same arena the game uses) with the
scribble-dungeon tiles: one layer for floors and one for objects, per-brush
quarter turns, a solid flag for cover, right-click to erase.  Maps are saved
as JSON through :mod:`mapstore` and can be picked in the lobby (``Map: My
map``) — the host's server then streams the grid to every player, so custom
maps work in multiplayer without sharing files.  Official maps are read-only
curated files in ``assets/maps``; the editor is for *unofficial* maps.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pygame

from ..mapstore import list_maps, load_map_data, save_map, user_maps_dir
from ..render import theme
from ..world import FLOOR_ART, OVERLAY_ART, TILE_SIZE, World, _connected
from .widgets import UIContext

CELL = 30  # canvas pixels per grid cell at the base 1280x720 layout
PAPER = (255, 255, 255)
INK = (24, 26, 34)
TEAM_BLUE = (80, 140, 255)


@dataclass
class EditorState:
    """Everything the editor needs between frames."""

    name: str = "my map"
    cols: int = 30
    rows: int = 20
    floors: list[str] = field(default_factory=list)
    overlays: list[str] = field(default_factory=list)
    solid: list[bool] = field(default_factory=list)
    frot: list[int] = field(default_factory=list)
    orot: list[int] = field(default_factory=list)
    spawns: list[int] = field(default_factory=list)  # 0 none, 1 A, 2 B
    layer: str = "floor"          # "floor" | "object" | "spawn"
    brush: str = "tiles"
    rotation: int = 0
    solid_brush: bool = True
    message: str = ""
    show_load: bool = False

    # -- grid helpers -----------------------------------------------------
    def index(self, cx: int, cy: int) -> int:
        return cy * self.cols + cx

    def in_canvas(self, cx: int, cy: int) -> bool:
        return 0 <= cx < self.cols and 0 <= cy < self.rows

    def paint(self, cx: int, cy: int) -> None:
        if not self.in_canvas(cx, cy):
            return
        i = self.index(cx, cy)
        if self.layer == "spawn":
            self.spawns[i] = 1 if self.brush == "spawn_a" else 2
        elif self.layer == "floor":
            self.floors[i] = self.brush
            self.frot[i] = self.rotation & 3
        else:
            self.overlays[i] = self.brush
            self.orot[i] = self.rotation & 3
            self.solid[i] = self.solid_brush if self.brush else False

    def erase(self, cx: int, cy: int) -> None:
        """Erase the topmost thing at the cell: object first, then the spawn
        trigger, then the floor (back to blank paper). Always makes progress
        on every click, regardless of the active layer."""
        if not self.in_canvas(cx, cy):
            return
        i = self.index(cx, cy)
        if self.overlays[i]:
            self.overlays[i] = ""
            self.orot[i] = 0
            self.solid[i] = False
        elif self.spawns[i]:
            self.spawns[i] = 0
        else:
            self.floors[i] = "tile"
            self.frot[i] = 0

    def to_world(self) -> World:
        return World(seed=0, cols=self.cols, rows=self.rows, fixed=True,
                     floors=list(self.floors), overlays=list(self.overlays),
                     solid=list(self.solid), frot=list(self.frot),
                     orot=list(self.orot), spawns=list(self.spawns))

    def load_world(self, world: World) -> None:
        self.cols, self.rows = world.cols, world.rows
        self.floors = list(world.floors)
        self.overlays = list(world.overlays)
        self.solid = list(world.solid)
        self.frot = list(world.frot)
        self.orot = list(world.orot)
        self.spawns = list(world.spawns or [0] * (world.cols * world.rows))


def _blank_grid(cols: int, rows: int) -> EditorState:
    """A fresh canvas: blank paper floor plus the framed border walls."""
    state = EditorState(cols=cols, rows=rows)
    size = cols * rows
    state.floors = ["tile"] * size
    state.overlays = [""] * size
    state.solid = [False] * size
    state.frot = [0] * size
    state.orot = [0] * size
    state.spawns = [0] * size

    def put(px: int, py: int, art: str, rot: int) -> None:
        for qx, qy, dr in ((px, py, 0), (cols - 1 - px, rows - 1 - py, 2)):
            i = state.index(qx, qy)
            state.overlays[i] = art
            state.orot[i] = (rot + dr) & 3
            state.solid[i] = True

    for cx in range(cols):
        for cy in (0, rows - 1):
            i = state.index(cx, cy)
            state.overlays[i] = "wall"
            state.orot[i] = 0 if cy == 0 else 2
            state.solid[i] = True
    for cy in range(rows):
        for cx in (0, cols - 1):
            i = state.index(cx, cy)
            state.overlays[i] = "wall"
            state.orot[i] = 1 if cx == 0 else 3
            state.solid[i] = True
    put(0, 0, "wall_corner", 0)
    put(cols - 1, 0, "wall_corner", 3)
    return state


def _from_map_data(data: dict[str, Any]) -> EditorState | None:
    world = World.from_map_data(data)
    if world is None:
        return None
    state = EditorState(cols=world.cols, rows=world.rows)
    state.load_world(world)
    state.name = str(data.get("name", "my map"))[:48] or "my map"
    return state


def _warnings(state: EditorState) -> list[str]:
    """Problems worth mentioning before the map is played."""
    from ..i18n import t
    world = state.to_world()
    out: list[str] = []
    team_cells: dict[int, list[tuple[int, int]]] = {1: [], 2: []}
    blocked = False
    for cy in range(world.rows):
        for cx in range(world.cols):
            mark = state.spawns[world.index(cx, cy)]
            if not mark:
                continue
            team_cells[mark].append((cx, cy))
            if world.collides((cx + 0.5) * TILE_SIZE,
                              (cy + 0.5) * TILE_SIZE, 19):
                blocked = True
    if blocked:
        out.append(t("editor.warn_spawns"))
    if bool(team_cells[1]) != bool(team_cells[2]):
        out.append(t("editor.warn_spawns_missing"))
    if team_cells[1] and team_cells[2]:
        start = team_cells[1][0]
        goal = team_cells[2][0]
    else:
        start = (2, world.rows // 2)
        goal = (world.cols - 3, world.rows // 2)
    if not _connected(world.solid, world.cols, world.rows, start, goal):
        out.append(t("editor.warn_connected"))
    return out


def draw_editor(ui: UIContext, app: Any) -> None:
    from ..i18n import t

    surface = app.screen
    width, height = surface.get_size()
    scale = min(width / 1280.0, height / 720.0)
    state: EditorState = getattr(app, "editor", None)
    if state is None:
        state = EditorState()
        state.load_world(World(seed=0, fixed=True))
        state.name = "my map"
        app.editor = state

    def sx(x: float) -> int:
        return int(x * scale)

    ui.background()

    if ui.escape and not ui.focus:
        app.set_screen("menu")
        return
    if ui.wheel:
        state.rotation = (state.rotation + ui.wheel) & 3
    if ui.pressed_key(pygame.K_r):
        state.rotation = (state.rotation + 1) & 3

    # -- top bar ----------------------------------------------------------
    bar = pygame.Rect(sx(16), sx(10), sx(width / scale - 32), sx(52))
    ui.panel(surface, bar)
    ui.icon(surface, (bar.x + sx(12), bar.y + sx(10)), "palette", sx(30),
            theme.ACCENT)
    ui.label(surface, (bar.x + sx(52), bar.y + sx(12)), t("editor.title"),
             22, theme.TEXT)
    name_rect = pygame.Rect(bar.x + sx(300), bar.y + sx(8), sx(260), sx(36))
    if ui.focus != "editor_name":
        ui.values["editor_name"] = state.name
    new_name, _ = ui.text_input(surface, name_rect, "editor_name",
                                state.name, t("editor.name_hint"),
                                max_length=32)
    if new_name.strip() and new_name.strip() != state.name:
        state.name = new_name.strip()
    bx = bar.right - sx(430)
    if ui.button(surface, pygame.Rect(bx, bar.y + sx(8), sx(96), sx(36)),
                 t("editor.new"), icon="sparkle", size=14):
        app.editor = _blank_grid(30, 20)
        state = app.editor
        state.name = new_name.strip() or "my map"
        state.message = t("editor.new_map")
    if ui.button(surface, pygame.Rect(bx + sx(104), bar.y + sx(8), sx(110),
                                      sx(36)),
                 t("editor.save"), icon="check", primary=True, size=14):
        save_map(state.name, state.to_world().to_map_data(state.name))
        state.message = t("editor.saved_to", path=str(user_maps_dir()))
    if ui.button(surface, pygame.Rect(bx + sx(222), bar.y + sx(8), sx(110),
                                      sx(36)),
                 t("editor.load"), icon="package", size=14):
        state.show_load = not state.show_load
    if ui.button(surface, pygame.Rect(bx + sx(340), bar.y + sx(8), sx(90),
                                      sx(36)),
                 t("common.back"), icon="arrow-left", size=14):
        app.set_screen("menu")
        return

    # -- left palette -----------------------------------------------------
    panel = pygame.Rect(sx(16), sx(72), sx(288), sx(632))
    ui.panel(surface, panel)
    half = (panel.width - sx(24)) // 2
    third = (panel.width - sx(20)) // 3
    if ui.button(surface, pygame.Rect(panel.x + sx(8), panel.y + sx(8),
                                      third, sx(36)),
                 t("editor.layer_floor"), size=12,
                 primary=state.layer == "floor"):
        state.layer = "floor"
        state.brush = state.brush if state.brush in FLOOR_ART else "tiles"
    if ui.button(surface, pygame.Rect(panel.x + sx(10) + third, panel.y + sx(8),
                                      third, sx(36)),
                 t("editor.layer_object"), size=12,
                 primary=state.layer == "object"):
        state.layer = "object"
        if state.brush not in OVERLAY_ART or state.brush == "":
            state.brush = "wall"
    if ui.button(surface, pygame.Rect(panel.x + sx(12) + 2 * third,
                                      panel.y + sx(8), third, sx(36)),
                 t("editor.layer_spawn"), size=12,
                 primary=state.layer == "spawn"):
        state.layer = "spawn"
        if state.brush not in ("spawn_a", "spawn_b"):
            state.brush = "spawn_a"

    top = panel.y + sx(52)
    if state.layer == "spawn":
        items: tuple[str, ...] = ()
        for n, (key, label, color) in enumerate((
                ("spawn_a", t("editor.spawn_a"), TEAM_BLUE),
                ("spawn_b", t("editor.spawn_b"), theme.RED))):
            cell = pygame.Rect(panel.x + sx(8), top + n * sx(66),
                               panel.width - sx(16), sx(58))
            selected = state.brush == key
            ui.panel(surface, cell,
                     theme.PANEL_LIGHT if selected
                     or cell.collidepoint(ui.mouse) else theme.PANEL,
                     color if selected else theme.BORDER, radius=7)
            ui.icon(surface, (cell.x + sx(14), cell.y + sx(16)), "footprints",
                    sx(26), color)
            label_img = app.assets.fit_text(label, cell.width - sx(62), "ui",
                                            15,
                                            theme.TEXT if selected
                                            else theme.MUTED)
            surface.blit(label_img, (cell.x + sx(50), cell.y + sx(20)))
            if cell.collidepoint(ui.mouse) and ui.click:
                state.brush = key
    else:
        items = (FLOOR_ART if state.layer == "floor" else OVERLAY_ART[1:])
    cols_n = 3
    cell_w = (panel.width - sx(16)) // cols_n
    cell_h = sx(58)
    top = panel.y + sx(52)
    for n, art in enumerate(items):
        gx, gy = n % cols_n, n // cols_n
        cell = pygame.Rect(panel.x + sx(8) + gx * cell_w, top + gy * cell_h,
                           cell_w - sx(4), cell_h - sx(4))
        selected = state.brush == art
        ui.panel(surface, cell,
                 theme.PANEL_LIGHT if selected or cell.collidepoint(ui.mouse)
                 else theme.PANEL,
                 theme.ACCENT if selected else theme.BORDER, radius=7)
        try:
            if state.layer == "floor":
                icon_img = ui.assets.tile(art, sx(30))
            else:
                icon_img = ui.assets.image("tiles", art, sx(30))
        except Exception:
            icon_img = None
        if icon_img is not None:
            surface.blit(icon_img, (cell.centerx - icon_img.get_width() // 2,
                                    cell.y + sx(4)))
        label = app.assets.fit_text(art, cell.width - sx(8), "ui",
                                    11, theme.TEXT if selected else theme.MUTED)
        surface.blit(label, (cell.centerx - label.get_width() // 2,
                             cell.bottom - sx(18)))
        if cell.collidepoint(ui.mouse) and ui.click:
            state.brush = art
            if state.layer == "object":
                state.solid_brush = art not in ("campfire", "plants",
                                                "bridge", "doorway",
                                                "dragon", "wall_edge")

    # brush tools at the bottom of the palette
    tools_y = panel.bottom - sx(64)
    if ui.button(surface, pygame.Rect(panel.x + sx(8), tools_y, half, sx(34)),
                 t("editor.rotate", deg=state.rotation * 90), size=13):
        state.rotation = (state.rotation + 1) & 3
    state.solid_brush = ui.toggle(
        surface, pygame.Rect(panel.x + sx(16) + half, tools_y, half, sx(34)),
        state.solid_brush, t("editor.solid"))
    hint = app.assets.fit_text(t("editor.erase_hint"), panel.width - sx(20),
                               "ui", 12, theme.MUTED)
    surface.blit(hint, (panel.x + sx(10), panel.bottom - sx(24)))

    # -- canvas -----------------------------------------------------------
    canvas = pygame.Rect(sx(316), sx(72), sx(900), sx(600))
    canvas.w = state.cols * sx(CELL)
    canvas.h = state.rows * sx(CELL)
    canvas_rect = pygame.Rect(canvas.x - sx(3), canvas.y - sx(3),
                              canvas.w + sx(6), canvas.h + sx(6))
    ui.panel(surface, canvas_rect, PAPER, INK, radius=4)
    surface.fill(PAPER, canvas)
    sprite_cache: dict[tuple[str, int, int], pygame.Surface] = {}

    def sprite(art: str, rot: int, size: int) -> pygame.Surface:
        key = (art, rot, size)
        if key not in sprite_cache:
            base = (ui.assets.tile(art, size) if art in FLOOR_ART
                    else ui.assets.image("tiles", art, size))
            sprite_cache[key] = (pygame.transform.rotate(base, rot * 90)
                                 if rot else base)
        return sprite_cache[key]

    size = sx(CELL)
    for cy in range(state.rows):
        for cx in range(state.cols):
            i = state.index(cx, cy)
            pos = (canvas.x + cx * size, canvas.y + cy * size)
            surface.blit(sprite(state.floors[i], state.frot[i], size), pos)
            if state.spawns[i]:
                marker = pygame.Surface((size, size), pygame.SRCALPHA)
                marker.fill((80, 140, 255, 80) if state.spawns[i] == 1
                            else (255, 95, 109, 80))
                surface.blit(marker, pos)
                pygame.draw.rect(surface, TEAM_BLUE if state.spawns[i] == 1
                                 else theme.RED, (*pos, size, size), 1)
            if state.overlays[i]:
                surface.blit(sprite(state.overlays[i], state.orot[i], size),
                             pos)
            if state.solid[i]:
                pygame.draw.rect(surface, INK, (*pos, sx(4), sx(4)))
    # grid lines
    grid_color = (214, 218, 228)
    for cx in range(state.cols + 1):
        pygame.draw.line(surface, grid_color, (canvas.x + cx * size, canvas.y),
                         (canvas.x + cx * size, canvas.bottom), 1)
    for cy in range(state.rows + 1):
        pygame.draw.line(surface, grid_color, (canvas.x, canvas.y + cy * size),
                         (canvas.right, canvas.y + cy * size), 1)

    # hover + painting
    if canvas.collidepoint(ui.mouse):
        cx = (ui.mouse[0] - canvas.x) // size
        cy = (ui.mouse[1] - canvas.y) // size
        if state.in_canvas(cx, cy):
            hover = pygame.Rect(canvas.x + cx * size, canvas.y + cy * size,
                                size, size)
            pygame.draw.rect(surface, theme.ACCENT, hover, 2)
            if ui.pressed:
                state.paint(cx, cy)
            if ui.right_held:
                state.erase(cx, cy)

    # -- load overlay -----------------------------------------------------
    if state.show_load:
        shade = pygame.Surface((width, height), pygame.SRCALPHA)
        shade.fill((8, 10, 20, 200))
        surface.blit(shade, (0, 0))
        box = pygame.Rect(sx(340), sx(90), sx(600), sx(560))
        ui.panel(surface, box)
        ui.label(surface, (box.x + sx(20), box.y + sx(14)), t("editor.load"),
                 22, theme.ACCENT)
        official, mine = list_maps()
        y = box.y + sx(56)
        ui.label(surface, (box.x + sx(20), y), t("editor.official"), 15,
                 theme.MUTED)
        y += sx(24)
        for map_name in official:
            rect = pygame.Rect(box.x + sx(20), y, box.width - sx(140), sx(34))
            if ui.button(surface, rect, map_name, icon="star", size=14):
                _load_into(state, map_name)
                state.show_load = False
                state.message = t("editor.loaded")
            y += sx(38)
            if y > box.bottom - sx(170):
                break
        y += sx(6)
        ui.label(surface, (box.x + sx(20), y), t("editor.mine"), 15,
                 theme.MUTED)
        y += sx(24)
        for map_name in mine:
            rect = pygame.Rect(box.x + sx(20), y, box.width - sx(140), sx(34))
            if ui.button(surface, rect, map_name, icon="package", size=14):
                _load_into(state, map_name)
                state.show_load = False
                state.message = t("editor.loaded")
            del_rect = pygame.Rect(box.right - sx(104), y, sx(34), sx(34))
            if ui.button(surface, del_rect, "x", size=14):
                path = user_maps_dir() / f"{map_name}.json"
                try:
                    path.unlink()
                except OSError:
                    pass
                state.message = t("editor.deleted")
            y += sx(38)
            if y > box.bottom - sx(60):
                break
        if not mine:
            ui.label(surface, (box.x + sx(20), y), t("editor.no_maps"), 14,
                     theme.MUTED)
        hint = app.assets.fit_text(
            t("editor.maps_folder", path=str(user_maps_dir())),
            box.width - sx(40), "ui", 13, theme.MUTED)
        surface.blit(hint, (box.x + sx(20), box.bottom - sx(88)))
        if ui.button(surface, pygame.Rect(box.centerx - sx(80),
                                          box.bottom - sx(54), sx(160),
                                          sx(38)),
                     t("common.cancel"), icon="x", size=15):
            state.show_load = False

    # -- status line ------------------------------------------------------
    warnings = _warnings(state)
    status_x = sx(316)
    if state.message:
        msg = app.assets.fit_text(state.message, width - status_x - sx(16),
                                  "ui", int(15 * ui.scale), theme.GOLD)
        surface.blit(msg, (status_x, height - sx(30)))
        status_x += msg.get_width() + sx(16)
    for warning in warnings:
        text = app.assets.text(warning, "ui", int(15 * ui.scale), theme.RED)
        surface.blit(text, (status_x, height - sx(30)))
        status_x += text.get_width() + sx(16)
    ui.toast(surface, app.notifications)


def _load_into(state: EditorState, map_name: str) -> None:
    data = load_map_data(map_name)
    if data is None:
        return
    loaded = _from_map_data(data)
    if loaded is None:
        return
    state.name = loaded.name or map_name
    state.cols, state.rows = loaded.cols, loaded.rows
    state.floors = loaded.floors
    state.overlays = loaded.overlays
    state.solid = loaded.solid
    state.frot = loaded.frot
    state.orot = loaded.orot
