"""Where the bundled assets live — source checkout or PyInstaller build."""

from __future__ import annotations

import sys
from pathlib import Path


def asset_root() -> Path:
    bundled = getattr(sys, "_MEIPASS", None)
    if bundled:
        return Path(bundled) / "assets"
    return Path(__file__).resolve().parents[1] / "assets"
