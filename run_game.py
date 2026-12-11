#!/usr/bin/env python3
"""Standalone entry point used by PyInstaller and for running from a checkout.

    python run_game.py                 client
    python run_game.py server          dedicated server
    python run_game.py --connect URL   client auto-connected to a server
"""

from massacre_rush.__main__ import main

if __name__ == "__main__":
    main()
