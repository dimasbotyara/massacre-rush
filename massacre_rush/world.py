"""Arena generation and collision.

The map is a grid of **static** cells (floor art + wall/prop art + solid flag).
It is generated once per round from a seed, serialised to clients once, and
baked into a single pygame surface there.  Nothing static is ever re-sent in
the 15 Hz snapshots — only dynamic entities (players, bullets, orbs, zone) are.

Maps are HAND-DESIGNED village layouts — a real street with paths (тропинки),
four houses with doors and furniture, a plaza with campfires, a pond with a
bridge, trees along the lanes — not random scatter.  Every placement goes
through a mirroring helper, so the arena is always rotationally symmetric
between the two team sides.  Art comes from the Kenney "Scribble Dungeons"
pack and is never tinted; pieces are rotated at bake time and the wire format
stores ``index * 4 + quarter-turns`` per cell.
"""

from __future__ import annotations

import heapq
import math
import random
from collections import deque
from dataclasses import dataclass
from typing import Any, Iterable

from .constants import (
    BULLET_RADIUS,
    TILE_SIZE,
    WORLD_COLS,
    WORLD_ROWS,
)
from .hitbox import circle_hits_mask, mask_runs

# --- art vocabulary (names = files in the scribble pack root) ---------------
# Flat, full-bleed ground textures — the only thing allowed on the floor
# layer.  Object-like pieces that carry their own shadow (planks, carpet,
# puddle) belong to DECOR_ART; the pack ships their flat twins (floor_planks,
# floor_puddle) which are what belongs here instead.
FLOOR_ART = (
    "tile", "tiles", "tiles_center", "tiles_corner", "tiles_cracked",
    "tiles_decorative", "wood", "floor_planks", "grass", "water",
    "floor_puddle", "floor_path", "floor_path_crossing", "floor_door_open",
    "floor_arrow_head", "floor_path_curve", "floor_arrow", "floor_arrow_circle",
    "floor_arrow_curve", "floor_track", "floor_track_crossing",
    "floor_track_curve", "floor_track_cart", "floor_trap",
    "floor_trapdoor_round", "floor_trapdoor_square",
)
WALL_ART = (
    "wall", "wall_corner", "wall_edge", "wall_half", "inner_round",
    "wall_curve", "wall_damaged", "wall_demolished", "wall_diagonal",
    "wall_secret", "wall_trap", "inner_diagonal", "inner_long_diagonal",
    "inner_long_round",
)
PROP_ART = (
    "bed", "bed_luxurious", "chest", "coffin", "crate", "crate_small",
    "barrel", "barrels", "barrels_stacked", "chair", "tree",
    "cart", "table", "door_closed", "door_open", "stairs_down",
    "stairs_down_detail", "trap", "trap_door", "trapdoor_round",
    "trapdoor_square",
)
DECOR_ART = (
    "campfire", "plants", "bridge", "doorway", "dragon", "bridge_end",
    "arrow", "arrow_circle", "arrow_curve", "arrow_head",
    # ground clutter you lay ON a floor — never auto-solid, you walk over it
    "carpet", "planks", "puddle",
)
SOLID_PROPS = frozenset(PROP_ART) | frozenset(WALL_ART)
# Spikes and hatch traps: solid blocks that also hurt on contact (see
# Simulation).  Removing them from PASSABLE_ART puts them in AUTO_SOLID, so
# the editor paints them solid by default too.
TRAP_ART = frozenset(("trap", "trap_door", "trapdoor_round",
                      "trapdoor_square", "wall_trap"))
# overlays you can walk through even though they live in PROP/WALL groups.
# ``wall_damaged`` is deliberately absent: it is a solid half-block until a
# shot crumbles it into the passable ``wall_demolished`` (see Simulation).
PASSABLE_ART = frozenset((
    "door_open", "stairs_down", "stairs_down_detail", "bridge_end",
    "arrow", "arrow_circle", "arrow_curve", "arrow_head",
    "wall_edge", "wall_secret", "wall_demolished",
))
AUTO_SOLID = SOLID_PROPS - PASSABLE_ART
OVERLAY_ART = ("",) + WALL_ART + PROP_ART + DECOR_ART
ART_INDEX = {name: index for index, name in enumerate(OVERLAY_ART)}
FLOOR_INDEX = {name: index for index, name in enumerate(FLOOR_ART)}

# One arena style — the scribble-dungeon look of ``Sample.png``: white paper,
# hand-drawn black outlines, sparse colour.  Art comes straight from the
# individual PNGs of ``assets/kenney_scribble-dungeons/PNG/Default (64px)`` and
# is never tinted or recoloured.
ARENA_ART: dict[str, tuple[str, ...]] = {
    "floors": FLOOR_ART[:6],
    "accents": FLOOR_ART[6:],
    "walls": WALL_ART,
    "props": PROP_ART,
    "decor": DECOR_ART,
}


@dataclass
class World:
    """Static arena state.  ``floors``/``overlays`` hold art names per cell."""

    seed: int
    cols: int = WORLD_COLS
    rows: int = WORLD_ROWS
    floors: list[str] | None = None
    overlays: list[str] | None = None
    solid: list[bool] | None = None
    frot: list[int] | None = None
    orot: list[int] | None = None
    spawns: list[int] | None = None   # per cell: 0 none, 1 team A, 2 team B
    fixed: bool = False

    def __post_init__(self) -> None:
        if (self.floors is None or self.overlays is None or self.solid is None
                or self.frot is None or self.orot is None):
            maker = generate_fixed_grid if self.fixed else generate_grid
            self.floors, self.overlays, self.solid, self.frot, self.orot = maker(
                self.seed, self.cols, self.rows)
        if self.spawns is None:
            self.spawns = [0] * (self.cols * self.rows)

    @property
    def width_px(self) -> float:
        return self.cols * TILE_SIZE

    @property
    def height_px(self) -> float:
        return self.rows * TILE_SIZE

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

    def cells(self) -> Iterable[tuple[int, int, str, str, bool, int, int]]:
        assert self.floors is not None and self.overlays is not None
        assert self.solid is not None and self.frot is not None
        assert self.orot is not None
        for cy in range(self.rows):
            for cx in range(self.cols):
                i = self.index(cx, cy)
                yield (cx, cy, self.floors[i], self.overlays[i], self.solid[i],
                       self.frot[i], self.orot[i])

    # -- collision ---------------------------------------------------------
    def _cell_blocks(self, cx: int, cy: int, x: float, y: float,
                     radius: float) -> bool:
        """True when the circle touches this cell's blocking pixels.

        Cells that carry an art sprite are tested against its pixel mask —
        a wall drawn as a band only blocks the band, so players and shots
        use the gap the artist left open.  Cells without a known sprite
        (empty solid tiles, unknown art) stay full blocks.
        """
        if not (0 <= cx < self.cols and 0 <= cy < self.rows):
            return True  # outside the map is solid — never index() it
        assert self.overlays is not None and self.orot is not None
        i = self.index(cx, cy)
        left, top = cx * TILE_SIZE, cy * TILE_SIZE
        runs = mask_runs(self.overlays[i], self.orot[i])
        if runs is not None:
            return circle_hits_mask(runs, x, y, radius, left, top)
        nearest_x = max(left, min(x, left + TILE_SIZE))
        nearest_y = max(top, min(y, top + TILE_SIZE))
        return (x - nearest_x) ** 2 + (y - nearest_y) ** 2 < radius * radius

    def collides(self, x: float, y: float, radius: float) -> bool:
        """Circle vs. solid grid cells (out of bounds counts as solid).

        Solid cells are tested through their sprite's pixel mask, so the
        hitbox matches the drawing instead of the whole 64-px tile.

        This is the hottest function on the server (every bot probe, LOS
        sample and bullet step lands here), so the cell range is clamped
        to the grid up front — a circle reaching outside the arena is
        solid by definition — and indexing is inlined instead of calling
        ``is_solid``/``index``/``in_bounds`` per candidate cell.
        """
        cols, rows = self.cols, self.rows
        min_cx = int((x - radius) // TILE_SIZE)
        max_cx = int((x + radius) // TILE_SIZE)
        min_cy = int((y - radius) // TILE_SIZE)
        max_cy = int((y + radius) // TILE_SIZE)
        if min_cx < 0 or min_cy < 0 or max_cx >= cols or max_cy >= rows:
            return True
        solid = self.solid
        assert solid is not None
        for cy in range(min_cy, max_cy + 1):
            base = cy * cols
            for cx in range(min_cx, max_cx + 1):
                if solid[base + cx] and self._cell_blocks(cx, cy, x, y, radius):
                    return True
        return False

    def cell_hit(self, cx: int, cy: int, x: float, y: float,
                 radius: float) -> bool:
        """``collides`` narrowed to a single cell (wall crumbing uses this)."""
        if not self.in_bounds(cx, cy) or not self.is_solid(cx, cy):
            return False
        return self._cell_blocks(cx, cy, x, y, radius)

    def touching_trap(self, x: float, y: float, radius: float) -> bool:
        """True when the circle presses against a solid trap's pixels.

        ``resolve`` walks a circle up to a wall in 4-px steps, so 6 px of
        slack keep contact registered however the step happened to land.
        """
        assert self.overlays is not None and self.solid is not None
        slack = 6.0
        reach = radius + slack
        min_cx = int((x - reach) // TILE_SIZE)
        max_cx = int((x + reach) // TILE_SIZE)
        min_cy = int((y - reach) // TILE_SIZE)
        max_cy = int((y + reach) // TILE_SIZE)
        for cy in range(min_cy, max_cy + 1):
            for cx in range(min_cx, max_cx + 1):
                if not self.in_bounds(cx, cy):
                    continue
                i = self.index(cx, cy)
                if self.overlays[i] not in TRAP_ART or not self.solid[i]:
                    continue
                if self._cell_blocks(cx, cy, x, y, reach):
                    return True
        return False

    def resolve(self, x: float, y: float, radius: float,
                dx: float, dy: float) -> tuple[float, float]:
        """Move a circle by (dx, dy), sliding along walls.  Returns new pos."""
        x = max(radius, min(self.width_px - radius, x))
        y = max(radius, min(self.height_px - radius, y))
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
        return (max(radius, min(self.width_px - radius, x)),
                max(radius, min(self.height_px - radius, y)))

    def segment_clear(self, x1: float, y1: float, x2: float, y2: float,
                      radius: float, step: float = 16.0) -> bool:
        """True when a circle of ``radius`` can travel the segment without
        touching any blocking pixel (sampled along the whole flight path,
        exactly like a bullet).  Used to smooth bot waypoints and to test
        whether the bot itself — not just a bullet — fits through a gap."""
        return self.first_blocker(x1, y1, x2, y2, radius=radius,
                                  step=step) is None

    def line_blocked(self, x1: float, y1: float, x2: float, y2: float,
                     step: float = 12.0, radius: float = BULLET_RADIUS) -> bool:
        """Pixel-accurate line of sight for a shot of ``radius``.

        This used to test whole cells, which called every wall tile a
        blocker even though its drawn band only covers part of the tile —
        bots refused to shoot through the open lower half of a wall that a
        human (and their bullets) pass through freely.  Sampling the
        segment with the same circle test bullets use keeps the simulation
        and the drawing in agreement.
        """
        return not self.segment_clear(x1, y1, x2, y2, radius=radius, step=step)

    def first_blocker(self, x1: float, y1: float, x2: float, y2: float,
                      radius: float = BULLET_RADIUS,
                      step: float = 8.0) -> tuple[float, float, int, int] | None:
        """First point along a segment where a circle hits solid pixels.

        Returns ``(x, y, cx, cy)`` — the impact point and the cell that was
        hit — or ``None`` when the path is clear.  Bots use the cell to tell
        a crumbleable ``wall_damaged`` (shoot it) from an indestructible
        wall (walk around it); a damaged cell wins when several cells touch
        the same sample, mirroring how bullets crumble walls first.
        """
        distance = math.hypot(x2 - x1, y2 - y1)
        if distance <= 1e-6:
            return None
        count = max(1, math.ceil(distance / max(1.0, step)))
        assert self.overlays is not None
        for i in range(1, count):
            t = i / count
            px = x1 + (x2 - x1) * t
            py = y1 + (y2 - y1) * t
            if not self.collides(px, py, radius):
                continue
            hit_cell: tuple[int, int] | None = None
            min_cx = int((px - radius) // TILE_SIZE)
            max_cx = int((px + radius) // TILE_SIZE)
            min_cy = int((py - radius) // TILE_SIZE)
            max_cy = int((py + radius) // TILE_SIZE)
            for cy in range(min_cy, max_cy + 1):
                for cx in range(min_cx, max_cx + 1):
                    if not self.cell_hit(cx, cy, px, py, radius):
                        continue
                    if hit_cell is None:
                        hit_cell = (cx, cy)
                    if self.overlays[self.index(cx, cy)] == "wall_damaged":
                        hit_cell = (cx, cy)
                        break
                if hit_cell is not None and self.overlays[self.index(*hit_cell)] \
                        == "wall_damaged":
                    break
            if hit_cell is None:
                hit_cell = self.cell_at(px, py)
            return px, py, hit_cell[0], hit_cell[1]
        return None

    def find_path(self, start: tuple[int, int], end: tuple[int, int],
                  allow_damaged: bool = False) -> list[tuple[int, int]] | None:
        """A* over the tile grid from ``start`` to ``end`` (cell coords).

        Returns the cells after ``start`` up to and including ``end``, or
        ``None`` when no route exists.  Solid cells are impassable except
        the start/goal cells themselves: a player can legitimately stand in
        the open part of a banded wall cell, and the goal is usually an
        enemy standing in one.  With ``allow_damaged`` a ``wall_damaged``
        cell may be entered at a steep extra cost — the fallback route a
        bot takes when the only way through is a wall it can shoot down.
        Diagonal steps never cut corners through impassable cells.

        Implementation note: enter-costs are precomputed into one flat list
        per call and the search works on raw indices (no per-neighbour
        ``enter_cost``/``heuristic``/``index`` function calls).  Bots repath
        several times a second; the old version spent most of its time in
        those calls (see the server profile in the PR).
        """
        assert self.solid is not None and self.overlays is not None
        cols, rows = self.cols, self.rows
        sx = min(max(start[0], 0), cols - 1)
        sy = min(max(start[1], 0), rows - 1)
        ex = min(max(end[0], 0), cols - 1)
        ey = min(max(end[1], 0), rows - 1)
        if (sx, sy) == (ex, ey):
            return []
        size = cols * rows
        start_i = sy * cols + sx
        goal_i = ey * cols + ex
        solid, overlays = self.solid, self.overlays
        costs = [math.inf] * size
        for i in range(size):
            if i == start_i or i == goal_i or not solid[i]:
                costs[i] = 1.0
            elif allow_damaged and overlays[i] == "wall_damaged":
                costs[i] = 7.0

        diag = math.sqrt(2.0)
        octile_k = diag - 1.0

        def heuristic(cx: int, cy: int) -> float:
            dx = abs(cx - ex)
            dy = abs(cy - ey)
            return max(dx, dy) + octile_k * min(dx, dy)

        g_score = [math.inf] * size
        came_from = [-1] * size
        closed = bytearray(size)
        g_score[start_i] = 0.0
        counter = 0
        heap: list[tuple[float, int, int]] = [
            (heuristic(sx, sy), counter, start_i)]
        # (dx, dy, index delta) in the same order the old version used.
        steps = ((1, 0, 1), (0, 1, cols), (-1, 0, -1), (0, -1, -cols),
                 (1, 1, cols + 1), (1, -1, -cols + 1),
                 (-1, 1, cols - 1), (-1, -1, -cols - 1))
        while heap:
            _, _, cell_i = heapq.heappop(heap)
            if closed[cell_i]:
                continue
            closed[cell_i] = 1
            if cell_i == goal_i:
                path: list[tuple[int, int]] = []
                cursor = cell_i
                while cursor != start_i:
                    path.append((cursor % cols, cursor // cols))
                    cursor = came_from[cursor]
                path.reverse()
                return path
            cx, cy = cell_i % cols, cell_i // cols
            g_here = g_score[cell_i]
            for dx, dy, delta in steps:
                nx, ny = cx + dx, cy + dy
                if not (0 <= nx < cols and 0 <= ny < rows):
                    continue
                nxt_i = cell_i + delta
                cost = costs[nxt_i]
                if cost == math.inf:
                    continue
                if dx and dy:
                    # no corner cutting: both orthogonal neighbours must
                    # also be enterable
                    if costs[cell_i + dx] == math.inf \
                            or costs[cell_i + dy * cols] == math.inf:
                        continue
                    cost *= diag
                tentative = g_here + cost
                if tentative >= g_score[nxt_i]:
                    continue
                g_score[nxt_i] = tentative
                came_from[nxt_i] = cell_i
                counter += 1
                heapq.heappush(heap, (tentative + heuristic(nx, ny),
                                       counter, nxt_i))
        return None

    # -- points ------------------------------------------------------------
    def spawn_points(self, team: int, count: int) -> list[tuple[float, float]]:
        """Spawn positions: painted spawn triggers first, symmetric sides as
        the fallback (left for team A, right for team B)."""
        assert self.spawns is not None
        mark = team + 1
        painted: list[tuple[float, float]] = []
        for cy in range(self.rows):
            for cx in range(self.cols):
                if self.spawns[self.index(cx, cy)] != mark:
                    continue
                x = (cx + 0.5) * TILE_SIZE
                y = (cy + 0.5) * TILE_SIZE
                if not self.collides(x, y, 24):
                    painted.append((x, y))
        if painted:
            n = len(painted)
            return [painted[(i * n) // max(1, count)] for i in range(count)]
        points: list[tuple[float, float]] = []
        base_x = TILE_SIZE * 2.6 if team == 0 else self.width_px - TILE_SIZE * 2.6
        center_y = self.height_px / 2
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
            x = rng.uniform(margin * TILE_SIZE, self.width_px - margin * TILE_SIZE)
            y = rng.uniform(margin * TILE_SIZE, self.height_px - margin * TILE_SIZE)
            if not self.collides(x, y, 28):
                return x, y
        return self.width_px / 2, self.height_px / 2

    def distance_to_wall(self, x: float, y: float) -> float:
        """Distance from a point to the nearest arena wall (the map border)."""
        return min(x, y, self.width_px - x, self.height_px - y)

    def distance_to_farthest_corner(self, x: float, y: float) -> float:
        return max(
            math.hypot(x - px, y - py)
            for px in (0, self.width_px) for py in (0, self.height_px)
        )

    # -- network -----------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        assert self.floors is not None and self.overlays is not None
        assert self.solid is not None and self.frot is not None
        assert self.orot is not None
        return {
            "seed": self.seed,
            "cols": self.cols,
            "rows": self.rows,
            # compact, sent exactly once per round; each index carries two
            # bits of quarter-turn rotation (index * 4 + rot)
            "f": [FLOOR_INDEX.get(name, 0) * 4 + (self.frot[i] & 3)
                  for i, name in enumerate(self.floors)],
            "o": [ART_INDEX.get(name, 0) * 4 + (self.orot[i] & 3)
                  for i, name in enumerate(self.overlays)],
            "s": [1 if flag else 0 for flag in self.solid],
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "World":
        cols = int(raw.get("cols", WORLD_COLS))
        rows = int(raw.get("rows", WORLD_ROWS))
        f_raw = raw.get("f", [])
        o_raw = raw.get("o", [])
        floors = [FLOOR_ART[i // 4] if 0 <= i // 4 < len(FLOOR_ART) else "tile"
                  for i in f_raw]
        overlays = [OVERLAY_ART[i // 4] if 0 <= i // 4 < len(OVERLAY_ART) else ""
                    for i in o_raw]
        frot = [i & 3 for i in f_raw]
        orot = [i & 3 for i in o_raw]
        solid = [bool(v) for v in raw.get("s", [])]
        size = cols * rows
        if len(floors) != size or len(overlays) != size or len(solid) != size:
            return cls(seed=int(raw.get("seed", 0)))
        return cls(seed=int(raw.get("seed", 0)), cols=cols, rows=rows,
                   floors=floors, overlays=overlays, solid=solid,
                   frot=frot, orot=orot)

    def cache_key(self) -> tuple[int, int, int]:
        return self.seed, self.cols, self.rows

    # -- map files (the editor's save format) ------------------------------
    def to_map_data(self, name: str = "") -> dict[str, Any]:
        """Readable JSON-ready map description (art names, not indices)."""
        return {
            "format": 1,
            "name": name,
            "cols": self.cols,
            "rows": self.rows,
            "floors": list(self.floors),
            "overlays": list(self.overlays),
            "solid": [1 if flag else 0 for flag in self.solid],
            "frot": list(self.frot),
            "orot": list(self.orot),
            "spawn": list(self.spawns if self.spawns is not None
                          else [0] * len(self.floors)),
        }

    @classmethod
    def from_map_data(cls, data: dict[str, Any]) -> "World" | None:
        """Build a fixed world from map-file data; ``None`` when invalid."""
        try:
            cols = int(data.get("cols", 0))
            rows = int(data.get("rows", 0))
            floors = list(data.get("floors", []))
            overlays = list(data.get("overlays", []))
            solid = list(data.get("solid", []))
            frot = [int(v) & 3 for v in data.get("frot", [])]
            orot = [int(v) & 3 for v in data.get("orot", [])]
        except (TypeError, ValueError):
            return None
        size = cols * rows
        if cols < 5 or rows < 5 or len(floors) != size \
                or len(overlays) != size or len(solid) != size:
            return None
        if len(frot) != size:
            frot = [0] * size
        if len(orot) != size:
            orot = [0] * size
        try:
            spawn = [int(v) for v in data.get("spawn", [])]
        except (TypeError, ValueError):
            return None
        spawn = [v if v in (1, 2) else 0 for v in spawn]
        if len(spawn) != size:
            spawn = [0] * size
        floor_ok = {name for name in FLOOR_ART}
        overlay_ok = {name for name in OVERLAY_ART}
        overlays = [name if name in overlay_ok else "" for name in overlays]
        solid = [bool(v) for v in solid]
        # Older maps painted object art (carpet/planks/puddle) on the floor
        # layer; re-home those cells on the object layer instead of silently
        # wiping them to plain tiles.
        for i, name in enumerate(floors):
            if name in floor_ok:
                continue
            if name in overlay_ok and not overlays[i]:
                overlays[i] = name
                orot[i] = frot[i]
                solid[i] = solid[i] or name in AUTO_SOLID
            floors[i] = "tiles"
        return cls(seed=0, cols=cols, rows=rows, fixed=True,
                   floors=floors, overlays=overlays,
                   solid=solid, frot=frot, orot=orot,
                   spawns=spawn)


# ---------------------------------------------------------------------------
# Grid generation: a symmetric hand-designed village.
# ---------------------------------------------------------------------------

def generate_grid(seed: int, cols: int = WORLD_COLS,
                  rows: int = WORLD_ROWS) -> tuple[list[str], list[str], list[bool], list[int], list[int]]:
    """Build the village arena: street, paths, houses, plaza, pond.

    Everything is placed through ``put``, which writes the piece and its
    180-degree mirrored twin (with two extra quarter turns), so the map is
    always rotationally symmetric.  ``seed`` only varies the floor textures;
    the layout itself is a fixed, deliberate design.
    """
    rng = random.Random(seed)
    size = cols * rows
    floors = ["tile"] * size
    overlays = [""] * size
    solid = [False] * size
    frot = [0] * size
    orot = [0] * size

    protected = _protected_cells(cols, rows)
    s1, s2 = rows // 2 - 1, rows // 2  # the two street rows (9, 10)

    def idx(cx: int, cy: int) -> int:
        return cy * cols + cx

    def put(px: int, py: int, *, floor: str | None = None, frot_: int = 0,
            overlay: str | None = None, orot_: int = 0,
            solid_: bool | None = None) -> None:
        """Place art at (px, py) and its 180-degree mirror twin.

        The twin gets two extra quarter turns so rotated pieces stay
        consistent under the rotation.  Solid placements are refused in the
        protected spawn/centre cells.
        """
        spots = [(px, py, 0)]
        mx, my = cols - 1 - px, rows - 1 - py
        if (mx, my) != (px, py):
            spots.append((mx, my, 2))
        for qx, qy, dr in spots:
            i = idx(qx, qy)
            if floor is not None:
                floors[i] = floor
                frot[i] = (frot_ + dr) & 3
            if overlay is not None:
                overlays[i] = overlay
                orot[i] = (orot_ + dr) & 3
            if solid_ is not None and (not solid_ or (qx, qy) not in protected):
                solid[i] = solid_

    # 0. Base floor: stone tiling, texture varies per mirrored pair.
    for cy in range(rows):
        for cx in range(cols):
            if (cx, cy) > (cols - 1 - cx, rows - 1 - cy):
                continue
            put(cx, cy, floor=rng.choice(ARENA_ART["floors"]))

    # 1. Indestructible border: straight walls plus oriented corners.
    for cx in range(1, cols - 1):
        put(cx, 0, overlay="wall", orot_=0, solid_=True)
    for cy in range(1, rows - 1):
        put(0, cy, overlay="wall", orot_=1, solid_=True)
    put(0, 0, overlay="wall_corner", orot_=0, solid_=True)            # top-left
    put(cols - 1, 0, overlay="wall_corner", orot_=3, solid_=True)     # top-right

    # 2. The main street: a two-row path strip across the whole map.
    for cx in range(1, cols - 1):
        put(cx, s1, floor="floor_path", frot_=1)  # horizontal strip
        put(cx, s2, floor="floor_path", frot_=1)

    # 3. Vertical lanes (flank routes + the central pair through the plaza).
    lanes = (2, cols // 2 - 1, cols // 2, cols - 3)
    for lx in lanes:
        for cy in range(1, rows - 1):
            put(lx, cy, floor="floor_path", frot_=0)  # vertical strip
        put(lx, s1, floor="floor_path_crossing")
        put(lx, s2, floor="floor_path_crossing")

    # 4. Four houses (two footprints; put() builds the mirrored twins).
    def house(hx: int, hy: int, variant: int) -> None:
        hw, hh = 7, 5
        door_x = hx + 3
        # corners: the corner art is a Γ (top + left arms); rotated 180
        # degrees by put(), it becomes the matching ┘ for the twin house
        put(hx, hy, overlay="wall_corner", orot_=0, solid_=True)
        put(hx + hw - 1, hy, overlay="wall_corner", orot_=0, solid_=True)
        put(hx, hy + hh - 1, overlay="wall_corner", orot_=0, solid_=True)
        put(hx + hw - 1, hy + hh - 1, overlay="wall_corner", orot_=0, solid_=True)
        # straight walls, leaving the door gap on the street side
        for cx in range(hx + 1, hx + hw - 1):
            put(cx, hy, overlay="wall", orot_=0, solid_=True)
            if cx != door_x:
                put(cx, hy + hh - 1, overlay="wall", orot_=0, solid_=True)
        for cy in range(hy + 1, hy + hh - 1):
            put(hx, cy, overlay="wall", orot_=1, solid_=True)
            put(hx + hw - 1, cy, overlay="wall", orot_=1, solid_=True)
        # interior: wooden floor with a rug down the middle (the rug is an
        # object laid on top of the wood, so it lives on the overlay layer)
        for cy in range(hy + 1, hy + hh - 1):
            for cx in range(hx + 1, hx + hw - 1):
                put(cx, cy, floor="wood")
        for cx in (door_x - 1, door_x, door_x + 1):
            put(cx, hy + 2, overlay="carpet")
        # furniture against the walls (solid cover)
        if variant == 0:
            pieces = (("bed", hx + 1, hy + 1), ("chest", hx + 5, hy + 1),
                      ("barrels", hx + 1, hy + 3), ("crate_small", hx + 5, hy + 3))
        else:
            pieces = (("bed_luxurious", hx + 1, hy + 1), ("coffin", hx + 5, hy + 1),
                      ("crate", hx + 1, hy + 3), ("barrel", hx + 5, hy + 3))
        for art, cx, cy in pieces:
            put(cx, cy, overlay=art, orot_=0, solid_=True)
        put(door_x, hy + 2, overlay="chair", orot_=0, solid_=True)
        # open door in the street-side wall + path from door to the street
        put(door_x, hy + hh - 1, floor="floor_door_open", overlay="",
            solid_=False)
        for cy in range(hy + hh, s1):
            put(door_x, cy, floor="floor_path", frot_=0)
        put(door_x, s1, floor="floor_path_crossing")  # T-junction at the street

    house(6, 1, 0)                 # top-left; put() mirrors it to bottom-right
    house(cols - 6 - 7, 1, 1)      # top-right; mirrored to bottom-left

    # 5. Plaza: campfires flank the central crossing.  A rug would need the
    #    overlay slot the campfire itself occupies, so the plaza floor shows.
    for cx in (cols // 2 - 2, cols // 2 + 1):
        put(cx, s1 - 1, overlay="campfire", solid_=False)

    # 6. Trees with plants along the lanes and between the houses.
    for cx, cy in ((5, 3), (5, 16), (cols // 2 - 2, 2), (cols // 2 + 1, 2)):
        put(cx, cy, floor="grass", overlay="tree", solid_=True)
    for cx, cy in ((5, 4), (5, 15), (cols // 2 - 2, 3), (cols // 2 + 1, 3)):
        put(cx, cy, floor="grass", overlay="plants", solid_=False)

    # 7. Pond with a plank bridge in the top-right (mirrored bottom-left).
    for cx, cy in ((cols - 5, 2), (cols - 4, 2), (cols - 5, 3), (cols - 4, 3)):
        put(cx, cy, floor="water", overlay="", solid_=False)
    for cx in (cols - 5, cols - 4):
        put(cx, 3, overlay="bridge", solid_=False)
    put(cols - 4, 4, overlay="puddle")     # object left on the stones

    # 8. Loose planks and direction arrows near the spawn wings.
    for cx, cy in ((6, s1 - 1), (cols - 7, s1 - 1)):
        put(cx, cy, overlay="planks")
    put(1, s1 - 2, floor="floor_arrow_head", frot_=3)   # points at the centre
    put(1, s2 + 2, floor="floor_arrow_head", frot_=3)

    # 9. Guarantee a connected map between the spawn areas (safety net).
    start = (2, rows // 2)
    goal = (cols - 3, rows // 2)
    if not _connected(solid, cols, rows, start, goal):
        for cy in range(rows // 2 - 2, rows // 2 + 2):
            for cx in range(1, cols - 1):
                i = idx(cx, cy)
                overlays[i] = ""
                solid[i] = False
                floors[i] = "floor_path"
                frot[i] = 1
    return floors, overlays, solid, frot, orot


def generate_fixed_grid(seed: int, cols: int = WORLD_COLS,
                        rows: int = WORLD_ROWS) -> tuple[list[str], list[str], list[bool], list[int], list[int]]:
    """The hand-built village — the default map.

    Every tile is placed deliberately and NO randomness is used at all: one
    uniform stone floor, a street with two flank lanes, four identical houses
    with doors and furniture, yard trees and two ponds.  ``seed`` is ignored;
    the map is byte-for-byte the same in every match.  Mirrored pieces keep
    the same art rotation (``flip=False``), so all four houses look identical;
    only the outer frame uses the 180-degree flipped pieces to read as a
    picture frame.  The solid grid stays 180-degree symmetric for fairness.
    """
    size = cols * rows
    floors = ["tiles"] * size
    overlays = [""] * size
    solid = [False] * size
    frot = [0] * size
    orot = [0] * size

    protected = _protected_cells(cols, rows)
    s1, s2 = rows // 2 - 1, rows // 2  # the two street rows (9, 10)

    def idx(cx: int, cy: int) -> int:
        return cy * cols + cx

    def put(px: int, py: int, *, floor: str | None = None, frot_: int = 0,
            overlay: str | None = None, orot_: int = 0,
            solid_: bool | None = None, flip: bool = False) -> None:
        """Place art at (px, py) and its 180-degree mirror twin.

        ``flip=True`` rotates the twin's art by two quarter turns (used by the
        outer frame); otherwise the twin keeps the same orientation so all
        four houses read identically.  Solid placements are refused in the
        protected spawn/centre cells.
        """
        spots = [(px, py, 0)]
        mx, my = cols - 1 - px, rows - 1 - py
        if (mx, my) != (px, py):
            spots.append((mx, my, 2 if flip else 0))
        for qx, qy, dr in spots:
            i = idx(qx, qy)
            if floor is not None:
                floors[i] = floor
                frot[i] = (frot_ + dr) & 3
            if overlay is not None:
                overlays[i] = overlay
                orot[i] = (orot_ + dr) & 3
            if solid_ is not None and (not solid_ or (qx, qy) not in protected):
                solid[i] = solid_

    # 1. Outer frame: walls with oriented corners (flipped twins = a true
    #    picture frame: top bar at the top edge, bottom bar at the bottom).
    for cx in range(1, cols - 1):
        put(cx, 0, overlay="wall", orot_=0, solid_=True, flip=True)
    for cy in range(1, rows - 1):
        put(0, cy, overlay="wall", orot_=1, solid_=True, flip=True)
    put(0, 0, overlay="wall_corner", orot_=0, solid_=True, flip=True)
    put(cols - 1, 0, overlay="wall_corner", orot_=3, solid_=True, flip=True)

    # 2. The main street: a two-row path strip across the whole map.
    for cx in range(1, cols - 1):
        put(cx, s1, floor="floor_path", frot_=1)  # horizontal strip
        put(cx, s2, floor="floor_path", frot_=1)

    # 3. Two flank lanes (the side roads of the village).
    for lx in (2, cols - 3):
        for cy in range(1, rows - 1):
            put(lx, cy, floor="floor_path", frot_=0)  # vertical strip
        put(lx, s1, floor="floor_path_crossing")
        put(lx, s2, floor="floor_path_crossing")

    # 4. Four identical houses (two footprints; put() mirrors each one).
    def house(hx: int, hy: int) -> None:
        hw, hh = 7, 5
        door_x = hx + 3
        # corners: the corner art is a Γ (top + left arms) and the straight
        # walls sit in the top/left band of their cells, so one orientation
        # joins cleanly at every corner
        for cx in (hx, hx + hw - 1):
            for cy in (hy, hy + hh - 1):
                put(cx, cy, overlay="wall_corner", orot_=0, solid_=True)
        # straight walls, leaving the door gap on the street side
        for cx in range(hx + 1, hx + hw - 1):
            put(cx, hy, overlay="wall", orot_=0, solid_=True)
            if cx != door_x:
                put(cx, hy + hh - 1, overlay="wall", orot_=0, solid_=True)
        for cy in range(hy + 1, hy + hh - 1):
            put(hx, cy, overlay="wall", orot_=1, solid_=True)
            put(hx + hw - 1, cy, overlay="wall", orot_=1, solid_=True)
        # interior: wooden floor with a rug down the middle (the rug is an
        # object laid on top of the wood, so it lives on the overlay layer)
        for cy in range(hy + 1, hy + hh - 1):
            for cx in range(hx + 1, hx + hw - 1):
                put(cx, cy, floor="wood")
        for cx in (door_x - 1, door_x, door_x + 1):
            put(cx, hy + 2, overlay="carpet")
        # furniture against the walls (solid cover)
        for art, cx, cy in (("bed", hx + 1, hy + 1), ("chest", hx + 5, hy + 1),
                            ("barrels", hx + 1, hy + 3),
                            ("crate_small", hx + 5, hy + 3),
                            ("chair", door_x, hy + 2)):
            put(cx, cy, overlay=art, orot_=0, solid_=True)
        # open door on the street side + branch path down to the street
        put(door_x, hy + hh - 1, floor="floor_door_open", overlay="",
            solid_=False)
        for cy in range(hy + hh, s1):
            put(door_x, cy, floor="floor_path", frot_=0)
        put(door_x, s1, floor="floor_path_crossing")  # T-junction at the street

    house(6, 1)                 # top-left; put() mirrors it to bottom-right
    house(cols - 6 - 7, 1)      # top-right; mirrored to bottom-left

    # 5. Yard trees with plants beside two houses (mirrored to the others).
    for cx, cy in ((5, 3), (5, 16)):
        put(cx, cy, floor="grass", overlay="tree", solid_=True)
    for cx, cy in ((5, 4), (5, 15)):
        put(cx, cy, floor="grass", overlay="plants", solid_=False)

    # 6. A pond with a plank bridge in the top-right (mirrored bottom-left).
    for cx, cy in ((cols - 5, 2), (cols - 4, 2), (cols - 5, 3), (cols - 4, 3)):
        put(cx, cy, floor="water", overlay="", solid_=False)
    for cx in (cols - 5, cols - 4):
        put(cx, 3, overlay="bridge", solid_=False)

    # 7. Guarantee a connected map between the spawn areas (safety net).
    start = (2, rows // 2)
    goal = (cols - 3, rows // 2)
    if not _connected(solid, cols, rows, start, goal):
        for cy in range(rows // 2 - 2, rows // 2 + 2):
            for cx in range(1, cols - 1):
                i = idx(cx, cy)
                overlays[i] = ""
                solid[i] = False
                floors[i] = "floor_path"
                frot[i] = 1
    return floors, overlays, solid, frot, orot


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
