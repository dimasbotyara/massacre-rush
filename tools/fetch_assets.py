"""Verify the vendored art pack and (re)download the pixel fonts.

The game loads the individual PNG files of
``assets/kenney_scribble-dungeons/PNG/Default (64px)`` *directly* — tiles,
walls and props from the pack root, characters from ``Characters/``, weapons
from ``Items/``.  Nothing is copied, tinted or recoloured, and the packs'
``Preview.png`` / tilesheet images are **never sliced** (see README).

Fonts can be (re)downloaded from the Google Fonts repository via the GitHub
API when they are missing.  All fonts are OFL, all Kenney art CC0.

Usage::

    python tools/fetch_assets.py            # verify the art pack
    python tools/fetch_assets.py --fonts    # also download missing fonts
"""

from __future__ import annotations

import argparse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
PACK = ASSETS / "kenney_scribble-dungeons" / "PNG" / "Default (64px)"

CHARACTERS = [
    "green_character", "purple_character", "red_character", "yellow_character",
    "green_hand", "purple_hand", "red_hand", "yellow_hand",
]

FONTS = {
    "PressStart2P-Regular.ttf": "ofl/pressstart2p/PressStart2P-Regular.ttf",
    "PixelifySans-Variable.ttf": "ofl/pixelifysans/PixelifySans%5Bwght%5D.ttf",
    "RubikPixels-Regular.ttf": "ofl/rubikpixels/RubikPixels-Regular.ttf",
    "Silkscreen-Regular.ttf": "ofl/silkscreen/Silkscreen-Regular.ttf",
    "DotGothic16-Regular.ttf": "ofl/dotgothic16/DotGothic16-Regular.ttf",
}


def verify_pack() -> int:
    """Make sure every individual PNG the engine needs exists in the pack."""
    if not PACK.is_dir():
        raise FileNotFoundError(f"missing art pack: {PACK}")
    checked = 0
    for name in CHARACTERS:
        path = PACK / "Characters" / f"{name}.png"
        if not path.is_file():
            raise FileNotFoundError(f"missing individual asset: {path}")
        checked += 1
    for name in ("tile", "tiles", "wall", "wall_corner", "crate", "chest",
                 "campfire", "tree", "weapon_sword", "shield_curved"):
        sub = "Items" if name.startswith(("weapon_", "shield_")) else "."
        path = PACK / sub / f"{name}.png"
        if not path.is_file():
            raise FileNotFoundError(f"missing individual asset: {path}")
        checked += 1
    preview = PACK.parent.parent / "Preview.png"
    if not preview.is_file():
        raise FileNotFoundError(f"pack preview missing (must never be sliced): {preview}")
    return checked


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

    total = verify_pack()
    if args.fonts:
        download_fonts()
    print(f"verified {total} individual PNG assets (no previews/tilesheets were sliced)")


if __name__ == "__main__":
    main()
