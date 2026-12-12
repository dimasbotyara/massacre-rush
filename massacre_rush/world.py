"""Arena generation and collision.

The map is a grid of **static** cells (floor art + wall/prop art + solid flag).
It is generated once per round from a seed, serialised to clients once, and
baked into a single pygame surface there.  Nothing static is ever re-sent in
the 15 Hz snapshots — only dynamic entities (players, bullets, orbs, zone) are.
The generator uses 180-degree rotational symmetry so neither team gets a
better side, and verifies connectivity with a flood fill.
"""

from __future__ import annotations

import math
import random
from collections import deque
from dataclasses import dataclass
from typing import Any, Iterable

from .constants import (
    TILE_SIZE,
    WORLD_COLS,
    WORLD_H,
    WORLD_ROWS,
    WORLD_W,
    normalize_biome,
)

FLOOR_ART = (
    "tile", "tiles", "tiles_center", "tiles_corner", "tiles_cracked",
    "tiles_decorative", "planks", "wood", "carpet", "path", "grass",
    "puddle", "water",
)
WALL_ART = ("wall", "wall_damaged", "wall_demolished", "wall_edge", "wall_half")
PROP_ART = (
    "crate", "crate_small", "barrel", "barrels", "barrels_stacked", "chest",
    "table", "chair", "campfire", "coffin", "tree", "plants", "cart",
    "door_closed", "door_open",
)
SOLID_PROPS = frozenset(PROP_ART) - frozenset(("campfire", "plants"))
DECOR_ART = ("trapdoor_round", "trapdoor_square", "arrow", "arrow_circle",
             "arrow_head", "doorway", "dragon")
OVERLAY_ART = ("",) + WALL_ART + PROP_ART + DECOR_ART
ART_INDEX = {name: index for index, name in enumerate(OVERLAY_ART)}

# Four visual themes built from the *same* individual Kenney PNGs.  Only the
# subsets of art and the tint palette change; map generation and collision stay
# identical, so every biome remains fair and rotationally symmetric.
BIOME_PALETTES: dict[str, dict[str, Any]] = {
    "dungeon": {
        "floors": FLOOR_ART[:8],
        "accents": ("carpet", "planks", "wood", "puddle", "water"),
        "walls": WALL_ART,
        "props": ("crate", "crate_small", "barrel", "barrels", "chest",
                  "table", "chair", "coffin", "cart", "door_closed"),
        "decor": ("campfire", "plants", "trapdoor_round", "trapdoor_square"),
        "bg": (22, 26, 40),
        "floor_tint": (58, 68, 94),
        "wall_tint": (128, 141, 178),
        "prop_tint": (188, 143, 96),
        "decor_tint": (110, 126, 160),
    },
    "meadow": {
        "floors": ("grass", "path", "tile", "tiles", "planks", "wood", "puddle", "water"),
        "accents": ("grass", "path", "puddle", "water", "carpet"),
        "walls": ("wall", "wall_half", "wall_damaged"),
        "props": ("tree", "crate", "crate_small", "barrel", "cart", "door_closed"),
        "decor": ("plants", "campfire", "trapdoor_square"),
        "bg": (18, 34, 28),
        "floor_tint": (92, 132, 86),
        "wall_tint": (132, 156, 118),
        "prop_tint": (150, 190, 104),
        "decor_tint": (120, 190, 130),
    },
    "frost": {
        "floors": ("tile", "tiles", "tiles_center", "tiles_cracked", "water",
                   "puddle", "path", "planks"),
        "accents": ("water", "puddle", "tiles_cracked", "carpet", "path"),
        "walls": ("wall", "wall_edge", "wall_half", "wall_damaged"),
        "props": ("crate", "crate_small", "barrel", "barrels", "chest", "coffin"),
        "decor": ("campfire", "plants", "trapdoor_round"),
        "bg": (18, 30, 46),
        "floor_tint": (126, 166, 202),
        "wall_tint": (170, 208, 236),
        "prop_tint": (138, 190, 224),
        "decor_tint": (150, 220, 244),
    },
    "ember": {
        "floors": ("tiles_cracked", "tiles_decorative", "path", "wood", "planks",
                   "carpet", "water", "puddle"),
        "accents": ("tiles_cracked", "path", "puddle", "water", "wood"),
        "walls": ("wall", "wall_damaged", "wall_demolished", "wall_half"),
        "props": ("barrel", "barrels", "barrels_stacked", "crate", "crate_small",
                  "cart", "coffin"),
        "decor": ("campfire", "dragon", "trapdoor_round"),
        "bg": (38, 20, 22),
        "floor_tint": (128, 78, 68),
        "wall_tint": (188, 112, 92),
        "prop_tint": (220, 142, 88),
        "decor_tint": (238, 154, 92),
    },
}


@dataclass
class World:
    """Static arena state.  ``floors``/``overlays`` hold art names per cell."""

    seed: int
    cols: int = WORLD_COLS
    rows: int = WORLD_ROWS
    biome: str = "dungeon"
    floors: list[str] | None = None
    overlays: list[str] | None = None
    solid: list[bool] | None = None

    def __post_init__(self) -> None:
        self.biome = normalize_biome(self.biome)
        if self.floors is None or self.overlays is None or self.solid is None:
            self.floors, self.overlays, self.solid = generate_grid(
                self.seed, self.cols, self.rows, self.biome)

    # -- indexing ----------------------------------------------------------
    def index(self, cx: int, cy: int) -> int:
        return cy * self.cols + cx

    def in_bounds(self, cx: int, cy: int) -> bool:
        return 0 <= cx < self.cols and 0 <= cy < self.rows

    def is_solid(self, cx: int, cy: int) -> bool:
        if not self.in_bounds(cx, cy):
            return True
        assert self.solid is not None
        return self.solid[self.index(cx, cy)]

    def cell_at(self, x: float, y: float) -> tuple[int, int]:
        return int(x // TILE_SIZE), int(y // TILE_SIZE)

    def floor_at(self, cx: int, cy: int) -> str:
        assert self.floors is not None
        return self.floors[self.index(cx, cy)] if self.in_bounds(cx, cy) else "tile"

    def overlay_at(self, cx: int, cy: int) -> str:
        assert self.overlays is not None
        return self.overlays[self.index(cx, cy)] if self.in_bounds(cx, cy) else "wall"

    def cells(self) -> Iterable[tuple[int, int, str, str, bool]]:
        assert self.floors is not None and self.overlays is not None and self.solid is not None
        for cy in range(self.rows):
            for cx in range(self.cols):
                i = self.index(cx, cy)
                yield cx, cy, self.floors[i], self.overlays[i], self.solid[i]

    # -- collision ---------------------------------------------------------
    def collides(self, x: float, y: float, radius: float) -> bool:
        """Circle vs. solid grid cells (out of bounds counts as solid)."""
        min_cx = int((x - radius) // TILE_SIZE)
        max_cx = int((x + radius) // TILE_SIZE)
        min_cy = int((y - radius) // TILE_SIZE)
        max_cy = int((y + radius) // TILE_SIZE)
        for cy in range(min_cy, max_cy + 1):
            for cx in range(min_cx, max_cx + 1):
                if not self.is_solid(cx, cy):
                    continue
                left, top = cx * TILE_SIZE, cy * TILE_SIZE
                nearest_x = max(left, min(x, left + TILE_SIZE))
                nearest_y = max(top, min(y, top + TILE_SIZE))
                if (x - nearest_x) ** 2 + (y - nearest_y) ** 2 < radius * radius:
                    return True
        return False

    def resolve(self, x: float, y: float, radius: float,
                dx: float, dy: float) -> tuple[float, float]:
        """Move a circle by (dx, dy), sliding along walls.  Returns new pos."""
        x = max(radius, min(WORLD_W - radius, x))
        y = max(radius, min(WORLD_H - radius, y))
        if not self.collides(x + dx, y, radius):
            x += dx
        elif not self.collides(x, y, radius):
            # step along the axis in small increments to hug the wall
            steps = max(1, int(abs(dx) / 4) + 1)
            for _ in range(steps):
                if not self.collides(x + dx / steps, y, radius):
                    x += dx / steps
        if not self.collides(x, y + dy, radius):
            y += dy
        elif not self.collides(x, y, radius):
            steps = max(1, int(abs(dy) / 4) + 1)
            for _ in range(steps):
                if not self.collides(x, y + dy / steps, radius):
                    y += dy / steps
        return (max(radius, min(WORLD_W - radius, x)),
                max(radius, min(WORLD_H - radius, y)))

    def line_blocked(self, x1: float, y1: float, x2: float, y2: float,
                     step: float = 24.0) -> bool:
        distance = math.hypot(x2 - x1, y2 - y1)
        count = max(1, int(distance / step))
        for i in range(1, count):
            t = i / count
            cx, cy = self.cell_at(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t)
            if self.is_solid(cx, cy):
                return True
        return False

    # -- points ------------------------------------------------------------
    def spawn_points(self, team: int, count: int) -> list[tuple[float, float]]:
        """Fair, symmetric spawn positions on the left (A) / right (B) side."""
        points: list[tuple[float, float]] = []
        base_x = TILE_SIZE * 2.6 if team == 0 else WORLD_W - TILE_SIZE * 2.6
        center_y = WORLD_H / 2
        spread = TILE_SIZE * 1.7
        for i in range(max(1, count)):
            offset = (i - (count - 1) / 2.0) * spread
            x, y = base_x, center_y + offset
            if not self.is_solid(*self.cell_at(x, y)) and not self.collides(x, y, 24):
                points.append((x, y))
                continue
            found = False
            for ring in range(1, 7):
                for dx, dy in ((ring, 0), (-ring, 0), (0, ring), (0, -ring),
                               (ring, ring), (-ring, -ring), (ring, -ring), (-ring, ring)):
                    nx = x + dx * TILE_SIZE * 0.5
                    ny = y + dy * TILE_SIZE * 0.5
                    if not self.collides(nx, ny, 24):
                        points.append((nx, ny))
                        found = True
                        break
                if found:
                    break
            if not found:
                points.append((x, y))
        return points

    def random_open_point(self, rng: random.Random, margin: float = 2.0) -> tuple[float, float]:
        """A point in free space (used for the dead zone centre and orbs)."""
        for _ in range(200):
            x = rng.uniform(margin * TILE_SIZE, WORLD_W - margin * TILE_SIZE)
            y = rng.uniform(margin * TILE_SIZE, WORLD_H - margin * TILE_SIZE)
            if not self.collides(x, y, 28):
                return x, y
        return WORLD_W / 2, WORLD_H / 2

    def distance_to_wall(self, x: float, y: float) -> float:
        """Distance from a point to the nearest arena wall (the map border)."""
        return min(x, y, WORLD_W - x, WORLD_H - y)

    def distance_to_farthest_corner(self, x: float, y: float) -> float:
        return max(
            math.hypot(x - px, y - py)
            for px in (0, WORLD_W) for py in (0, WORLD_H)
        )

    # -- network -----------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        assert self.floors is not None and self.overlays is not None and self.solid is not None
        floor_index = {name: i for i, name in enumerate(FLOOR_ART)}
        return {
            "seed": self.seed,
            "cols": self.cols,
            "rows": self.rows,
            "b": self.biome,
            # compact, sent exactly once per round
            "f": [floor_index.get(name, 0) for name in self.floors],
            "o": [ART_INDEX.get(name, 0) for name in self.overlays],
            "s": [1 if flag else 0 for flag in self.solid],
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "World":
        cols = int(raw.get("cols", WORLD_COLS))
        rows = int(raw.get("rows", WORLD_ROWS))
        biome = normalize_biome(raw.get("b", "dungeon"))
        floors = [FLOOR_ART[i] if 0 <= i < len(FLOOR_ART) else "tile"
                  for i in raw.get("f", [])]
        overlays = [OVERLAY_ART[i] if 0 <= i < len(OVERLAY_ART) else ""
                    for i in raw.get("o", [])]
        solid = [bool(v) for v in raw.get("s", [])]
        size = cols * rows
        if len(floors) != size or len(overlays) != size or len(solid) != size:
            return cls(seed=int(raw.get("seed", 0)), biome=biome)
        return cls(seed=int(raw.get("seed", 0)), cols=cols, rows=rows,
                   biome=biome, floors=floors, overlays=overlays, solid=solid)

    def cache_key(self) -> tuple[int, int, int, str]:
        return self.seed, self.cols, self.rows, self.biome


def generate_grid(seed: int, cols: int = WORLD_COLS,
                  rows: int = WORLD_ROWS,
                  biome: str = "dungeon") -> tuple[list[str], list[str], list[bool]]:
    """Build a connected, rotationally symmetric arena from individual tiles."""
    rng = random.Random(seed)
    palette = BIOME_PALETTES[normalize_biome(biome)]
    size = cols * rows
    floors = [rng.choice(palette["floors"]) for _ in range(size)]
    overlays = [""] * size
    solid = [False] * size

    def idx(cx: int, cy: int) -> int:
        return cy * cols + cx

    def place(cx: int, cy: int, art: str, is_solid: bool = True) -> None:
        i = idx(cx, cy)
        overlays[i] = art
        solid[i] = is_solid

    def mirrored(cx: int, cy: int) -> tuple[int, int]:
        return cols - 1 - cx, rows - 1 - cy

    # 1. Indestructible border.
    for cx in range(cols):
        for cy in (0, rows - 1):
            place(cx, cy, "wall")
    for cy in range(rows):
        for cx in (0, cols - 1):
            place(cx, cy, "wall")

    # 2. Rotationally symmetric cover clusters.  Only the upper half is
    #    generated; the mirror is applied automatically.
    protected = _protected_cells(cols, rows)
    clusters = 13 + rng.randint(0, 5)
    for _ in range(clusters):
        ox = rng.randint(3, cols - 4)
        oy = rng.randint(2, rows // 2)
        length = rng.randint(1, 4)
        horizontal = rng.random() < 0.5
        wallish = rng.random() < 0.55
        art = rng.choice(palette["walls"] if wallish else palette["props"])
        for step in range(length):
            cx = ox + (step if horizontal else 0)
            cy = oy + (0 if horizontal else step)
            for px, py in ((cx, cy), mirrored(cx, cy)):
                if (px, py) in protected or not (1 <= px < cols - 1 and 1 <= py < rows - 1):
                    continue
                place(px, py, art, True)

    # 3. A few purely decorative (non-solid) props, mirrored in pairs.
    for _ in range(16):
        cx, cy = rng.randint(2, cols - 3), rng.randint(2, rows - 3)
        decor = rng.choice(palette["decor"])
        for px, py in ((cx, cy), mirrored(cx, cy)):
            i = idx(px, py)
            if not solid[i] and overlays[i] == "":
                overlays[i] = decor

    # 4. Keep a rotationally symmetric middle lane open so fights can happen.
    #    With 20 rows, rows 8..11 map onto 11..8 under a 180-degree rotation.
    lane = range(rows // 2 - 2, rows // 2 + 2)
    for cy in lane:
        for cx in range(1, cols - 1):
            i = idx(cx, cy)
            if (cx, cy) not in protected:
                overlays[i] = ""
                solid[i] = False

    # 5. Guarantee a path between the two spawn areas (flood fill, carve if needed).
    start = (2, rows // 2)
    goal = (cols - 3, rows // 2)
    if not _connected(solid, cols, rows, start, goal):
        for cy in range(rows // 2 - 2, rows // 2 + 2):
            for cx in range(1, cols - 1):
                i = idx(cx, cy)
                overlays[i] = ""
                solid[i] = False

    # 6. Floor decoration variety (a little grass / water / cracked stone).
    for cy in range(1, rows - 1):
        for cx in range(1, cols - 1):
            i = idx(cx, cy)
            if overlays[i] == "" and rng.random() < 0.22:
                floors[i] = rng.choice(palette["accents"])
    return floors, overlays, solid


def _protected_cells(cols: int, rows: int) -> set[tuple[int, int]]:
    """Spawn areas and the centre of the map must stay clear."""
    result: set[tuple[int, int]] = set()
    for cx in range(1, 5):
        for cy in range(rows // 2 - 3, rows // 2 + 4):
            result.add((cx, cy))
            result.add((cols - 1 - cx, rows - 1 - cy))
    for cx in range(cols // 2 - 3, cols // 2 + 4):
        for cy in range(rows // 2 - 3, rows // 2 + 4):
            result.add((cx, cy))
            result.add((cols - 1 - cx, rows - 1 - cy))
    # make the set closed under 180-degree rotation
    return result | {(cols - 1 - cx, rows - 1 - cy) for cx, cy in tuple(result)}


def _connected(solid: list[bool], cols: int, rows: int,
               start: tuple[int, int], goal: tuple[int, int]) -> bool:
    seen = {start}
    queue: deque[tuple[int, int]] = deque([start])
    while queue:
        cx, cy = queue.popleft()
        if (cx, cy) == goal:
            return True
        for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
            if not (0 <= nx < cols and 0 <= ny < rows):
                continue
            i = ny * cols + nx
            if solid[i] or (nx, ny) in seen:
                continue
            seen.add((nx, ny))
            queue.append((nx, ny))
    return False
