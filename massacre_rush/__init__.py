"""Massacre Rush — a round-based, networked, top-down roguelite arena shooter.

The package is intentionally import-safe without a display: everything that
needs SDL/pygame lives in :mod:`massacre_rush.render`, :mod:`massacre_rush.ui`
and :mod:`massacre_rush.app`.  The simulation, networking protocol, config and
localisation can all be imported and tested headlessly.
"""

__version__ = "1.0.0"
__all__ = ["__version__"]
