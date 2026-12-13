"""Local custom maps: the editor's save files plus bundled official maps.

Maps are small JSON documents (see :meth:`World.to_map_data`) stored as one
file per map:

* user maps    — ``<config dir>/maps/<name>.json`` (created by the editor);
* official maps — ``assets/maps/<name>.json`` (bundled with the game).

The map-editor produces unofficial maps; official maps are curated by hand
and ship with the game.  When a lobby host picks a map by name, the host's
server loads the file and streams the grid to every client through the
usual ``game:map`` payload — so one player's custom map works in multiplayer
without anyone else having the file.

The bundle also decides the game's DEFAULT map: ``map_mode="fixed"`` plays
:func:`default_map_world`, so replacing the file in ``assets/maps`` replaces
the map every match starts on.  The procedural modes (``random``/``custom``)
keep using the generator in :mod:`massacre_rush.world`.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .config import config_dir
from .world import World

MAP_FORMAT = 1
_BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def user_maps_dir() -> Path:
    """Directory for the editor's saved maps (created on demand)."""
    return config_dir() / "maps"


def official_maps_dir() -> Path:
    """Curated maps shipped with the game."""
    return Path(__file__).resolve().parents[1] / "assets" / "maps"


def map_slug(name: str) -> str:
    """Filesystem-safe version of a map name."""
    slug = _BAD_CHARS.sub("", str(name)).strip().strip(".")
    return slug[:48]


def list_maps() -> tuple[list[str], list[str]]:
    """Return ``(official, user)`` map names, sorted, without extensions."""
    def names(folder: Path) -> list[str]:
        if not folder.is_dir():
            return []
        return sorted(p.stem for p in folder.glob("*.json") if p.is_file())

    return names(official_maps_dir()), names(user_maps_dir())


def save_map(name: str, data: dict[str, Any]) -> Path:
    """Write a map to the user's maps directory; returns the file path."""
    slug = map_slug(name) or "map"
    folder = user_maps_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{slug}.json"
    payload = dict(data)
    payload["format"] = MAP_FORMAT
    payload["name"] = str(name)[:48]
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1),
                    encoding="utf-8")
    return path


def load_map_data(name: str) -> dict[str, Any] | None:
    """Load map JSON by name; user maps shadow official ones."""
    slug = map_slug(name)
    if not slug:
        return None
    for folder in (user_maps_dir(), official_maps_dir()):
        path = folder / f"{slug}.json"
        if path.is_file():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return None
            return data if isinstance(data, dict) else None
    return None


def load_map_world(name: str) -> World | None:
    """Load a map by name as a ready-to-play fixed world."""
    data = load_map_data(name)
    if data is None:
        return None
    return World.from_map_data(data)


def default_map_name() -> str | None:
    """Name of the bundled map the game falls back to (``map_mode="fixed"``).

    The bundle holds the one curated map; swapping that file swaps the
    default map with no code change.  If several official maps ship, the
    first one sorted wins — hosts can still pick any of them by name in
    ``file`` mode.
    """
    official, _ = list_maps()
    return official[0] if official else None


def default_map_world() -> World | None:
    """The default map as a playable world, or ``None`` with an empty bundle."""
    name = default_map_name()
    return load_map_world(name) if name else None
