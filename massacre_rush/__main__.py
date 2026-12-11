"""``python -m massacre_rush`` — client by default, ``server`` for a headless host."""

from __future__ import annotations

import sys


def main() -> None:
    args = sys.argv[1:]
    if args and args[0] in ("server", "serve", "--server"):
        from .network.server import main as server_main

        server_main(args[1:])
        return
    if args and args[0] in ("-h", "--help", "help"):
        print("Massacre Rush\n"
              "  python -m massacre_rush                     launch the game\n"
              "  python -m massacre_rush --connect HOST:PORT connect to a server\n"
              "  python -m massacre_rush server [options]    run a dedicated server\n"
              "  python -m massacre_rush server --help       server options\n")
        return
    from .app import main as app_main

    app_main(args)


if __name__ == "__main__":
    main()
