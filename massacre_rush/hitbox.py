"""Pixel-accurate collision masks for overlay sprites (Pillow-backed).

The scribble art draws a wall as a thin band inside its 64×64 tile — the
``wall`` sprite only covers the top third — so a full-block hitbox would
collide with empty air and stop shots the player can clearly see flying
past.  Every solid overlay therefore gets a 1-bit occupancy grid baked
once from the PNG's alpha channel and rotated with the cell.

The grid is stored per row as opaque x-intervals, so the circle test is
exact (each pixel is a little square) and costs one short loop instead of
scanning the tile.  A missing art file yields ``None`` and callers fall
back to the full cell, which keeps unknown art conservatively solid.
"""

from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path

from PIL import Image

from .constants import TILE_SIZE
from .paths import asset_root

PACK = Path("kenney_scribble-dungeons") / "PNG" / "Default (64px)"
# Anti-aliased edge pixels count as empty so hitboxes stay player-friendly.
ALPHA_CUTOFF = 64
# PIL's transpose ops rotate counter-clockwise, exactly like
# ``pygame.transform.rotate(surface, rot * 90)`` used at bake time.
_ROTATIONS = {
    1: Image.Transpose.ROTATE_90,
    2: Image.Transpose.ROTATE_180,
    3: Image.Transpose.ROTATE_270,
}


@lru_cache(maxsize=512)
def overlay_mask(name: str, rot: int = 0) -> bytes | None:
    """A ``TILE_SIZE²`` occupancy grid (1 = solid pixel) for an overlay.

    ``rot`` is the cell's quarter-turn count (0-3).  Returns ``None`` when
    the art has no file — the caller then treats the whole cell as solid.
    """
    if not name:
        return None
    path = asset_root() / PACK / f"{name}.png"
    if not path.is_file():
        return None
    with Image.open(path) as source:
        alpha = source.convert("RGBA").getchannel("A")
    transpose = _ROTATIONS.get(int(rot) & 3)
    if transpose is not None:
        alpha = alpha.transpose(transpose)
    if alpha.size != (TILE_SIZE, TILE_SIZE):
        alpha = alpha.resize((TILE_SIZE, TILE_SIZE))
    return bytes(1 if value > ALPHA_CUTOFF else 0 for value in alpha.tobytes())


@lru_cache(maxsize=512)
def mask_runs(name: str, rot: int = 0) -> tuple[tuple[tuple[int, int], ...], ...] | None:
    """The same mask as per-row opaque x-intervals ``(start, end)`` inclusive.

    Derived from :func:`overlay_mask`; ``None`` means "no file, full block".
    """
    mask = overlay_mask(name, rot)
    if mask is None:
        return None
    rows: list[tuple[tuple[int, int], ...]] = []
    for y in range(TILE_SIZE):
        runs: list[tuple[int, int]] = []
        start: int | None = None
        base = y * TILE_SIZE
        for x in range(TILE_SIZE):
            if mask[base + x]:
                if start is None:
                    start = x
            elif start is not None:
                runs.append((start, x - 1))
                start = None
        if start is not None:
            runs.append((start, TILE_SIZE - 1))
        rows.append(tuple(runs))
    return tuple(rows)


def circle_hits_mask(runs: tuple[tuple[tuple[int, int], ...], ...],
                     x: float, y: float, radius: float,
                     left: int, top: int) -> bool:
    """Exact overlap test between the circle and one masked cell.

    Each opaque pixel counts as a 1×1 square; for every row the circle
    spans, the chord is taken at the row's nearest edge so a thin band can
    never slip between the samples.
    """
    local_x = x - left
    local_y = y - top
    y0 = max(0, math.floor(local_y - radius))
    y1 = min(TILE_SIZE - 1, math.floor(local_y + radius))
    squared = radius * radius
    for row in range(y0, y1 + 1):
        # distance from the centre to this row's vertical interval
        dy = max(0.0, row - local_y, local_y - (row + 1))
        if dy >= radius:
            continue
        half = math.sqrt(squared - dy * dy)
        lo, hi = local_x - half, local_x + half
        for start, end in runs[row]:
            if start < hi and end + 1 > lo:
                return True
    return False
