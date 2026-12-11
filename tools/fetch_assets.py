"""Prepare the curated, *separate-file* asset folders used by the game.

The original Kenney packs stay untouched in ``assets/kenney_*``.  This script
copies the individual PNG files the engine actually uses into
``assets/2d/<category>/``.  It never touches the packs' ``Preview.png`` or
tilesheets: those are composite images and slicing them would look bad and
miss most of the art (see README).

It can also (re)download the pixel fonts from the Google Fonts repository via
the GitHub API when they are missing.  All fonts are OFL, all Kenney art CC0.

Usage::

    python tools/fetch_assets.py            # copy curated 2D art
    python tools/fetch_assets.py --fonts   # also download missing fonts
"""

from __future__ import annotations

import argparse
import shutil
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
PACK = ASSETS / "kenney_scribble-dungeons" / "PNG" / "Default (64px)"
CROSSHAIRS = ASSETS / "kenney_crosshair-pack" / "PNG" / "Outline (2×)"
PROMPTS = ASSETS / "kenney_input-prompts-pixel" / "Tiles"
CURSORS = ASSETS / "kenney_cursor-pixel-pack" / "Tiles"

CHARACTERS = [
    "green_character", "purple_character", "red_character", "yellow_character",
    "green_hand", "purple_hand", "red_hand", "yellow_hand",
]
TILES = [
    "tile", "tiles", "tiles_center", "tiles_corner", "tiles_cracked",
    "tiles_decorative", "grass", "path", "path_crossing", "path_curve",
    "planks", "wood", "puddle", "water", "carpet", "trap", "trapdoor_round",
    "trapdoor_square", "stairs_down",
]
WALLS = [
    "wall", "wall_corner", "wall_curve", "wall_damaged", "wall_demolished",
    "wall_diagonal", "wall_edge", "wall_half", "wall_secret", "wall_trap",
    "inner_diagonal", "inner_round", "inner_long_round",
]
PROPS = [
    "crate", "crate_small", "barrel", "barrels", "barrels_stacked", "chest",
    "table", "chair", "campfire", "coffin", "tree", "plants", "cart", "bed",
    "bed_luxurious", "door_closed", "door_open", "doorway", "dragon",
    "arrow", "arrow_circle", "arrow_head",
]
ITEMS = [
    "weapon_sword", "weapon_longsword", "weapon_dagger", "weapon_axe",
    "weapon_axe_double", "weapon_hammer", "weapon_spear", "weapon_pole",
    "weapon_bow", "weapon_bow_arrow", "weapon_arrow", "weapon_staff",
    "shield_curved", "shield_straight",
]

FONTS = {
    "PressStart2P-Regular.ttf": "ofl/pressstart2p/PressStart2P-Regular.ttf",
    "PixelifySans-Variable.ttf": "ofl/pixelifysans/PixelifySans%5Bwght%5D.ttf",
    "RubikPixels-Regular.ttf": "ofl/rubikpixels/RubikPixels-Regular.ttf",
    "Silkscreen-Regular.ttf": "ofl/silkscreen/Silkscreen-Regular.ttf",
    "DotGothic16-Regular.ttf": "ofl/dotgothic16/DotGothic16-Regular.ttf",
}


def copy_group(names: list[str], source: Path, dest: Path, pattern: str = "{}.png") -> int:
    dest.mkdir(parents=True, exist_ok=True)
    copied = 0
    for name in names:
        src = source / pattern.format(name)
        if not src.is_file():
            raise FileNotFoundError(f"missing individual asset: {src}")
        shutil.copy2(src, dest / src.name)
        copied += 1
    return copied


def download_fonts() -> None:
    (ASSETS / "fonts").mkdir(parents=True, exist_ok=True)
    for filename, path in FONTS.items():
        target = ASSETS / "fonts" / filename
        if target.is_file():
            continue
        url = f"https://api.github.com/repos/google/fonts/contents/{path}"
        req = urllib.request.Request(
            url,
            headers={"Accept": "application/vnd.github.raw+json", "User-Agent": "massacre-rush"},
        )
        with urllib.request.urlopen(req, timeout=30) as response:
            data = response.read()
        if not data.startswith((b"\x00\x01\x00\x00", b"OTTO", b"true")):
            raise RuntimeError(f"unexpected payload for {filename}")
        target.write_bytes(data)
        print(f"downloaded {filename} ({len(data)} bytes)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fonts", action="store_true", help="download missing pixel fonts")
    args = parser.parse_args()

    total = 0
    total += copy_group(CHARACTERS, PACK / "Characters", ASSETS / "2d" / "characters")
    total += copy_group(ITEMS, PACK / "Items", ASSETS / "2d" / "items")
    total += copy_group(TILES + WALLS + PROPS, PACK, ASSETS / "2d" / "tiles")
    # props live in the same folder as tiles in the Kenney pack; give them a
    # dedicated folder too so the renderer can address them consistently.
    total += copy_group(PROPS, PACK, ASSETS / "2d" / "props")
    total += copy_group(WALLS, PACK, ASSETS / "2d" / "walls")

    cross = ASSETS / "2d" / "crosshairs"
    cross.mkdir(parents=True, exist_ok=True)
    for index in (8, 18, 29, 38, 49, 62, 78, 92):
        src = CROSSHAIRS / f"crosshair-{index:03d}.png"
        if src.is_file():
            shutil.copy2(src, cross / src.name)
            total += 1

    prompts = ASSETS / "2d" / "prompts"
    prompts.mkdir(parents=True, exist_ok=True)
    for index in (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11):
        src = PROMPTS / f"tile_{index:04d}.png"
        if src.is_file():
            shutil.copy2(src, prompts / src.name)
            total += 1

    cursors = ASSETS / "2d" / "cursors"
    cursors.mkdir(parents=True, exist_ok=True)
    for index in (0, 1, 2, 3, 4, 5):
        src = CURSORS / f"tile_{index:04d}.png"
        if src.is_file():
            shutil.copy2(src, cursors / src.name)
            total += 1

    if args.fonts:
        download_fonts()
    print(f"prepared {total} individual PNG assets (no previews/tilesheets were sliced)")


if __name__ == "__main__":
    main()
