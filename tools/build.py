"""Build a standalone Massacre Rush executable + release archive.

Uses PyInstaller.  Only the asset folders the game actually reads are bundled
(``assets/kenney_scribble-dungeons``, ``assets/ui``, ``assets/fonts``,
``assets/licenses``, ``assets/maps``) — the other original Kenney packs stay
in the repository for reference and are not shipped.  ``assets/maps`` matters:
it holds the official maps, including the default map ``map_mode="fixed"``
plays.

    python tools/build.py                       # onefile for this platform
    python tools/build.py --onedir              # faster startup, folder build
    python tools/build.py --out /tmp/dist       # custom output folder

The produced executable is a *combined client + server*: run it with no
arguments for the game, or with ``server`` for a headless dedicated host.
"""

from __future__ import annotations

import argparse
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENTRY = ROOT / "run_game.py"
BUNDLED = ("kenney_scribble-dungeons", "ui", "fonts", "licenses", "maps")
HIDDEN_IMPORTS = (
    "aiohttp", "socketio", "engineio", "engineio.async_drivers.aiohttp",
    "engineio.async_drivers.threading", "websocket", "requests",
    "pygame", "queue", "json", "asyncio",
)


def platform_slug() -> str:
    system = platform.system().lower()
    machine = platform.machine().lower()
    arch = {"x86_64": "x64", "amd64": "x64", "arm64": "arm64",
            "aarch64": "arm64"}.get(machine, machine or "unknown")
    return f"{system}-{arch}"


def build(onefile: bool, out: Path, clean: bool, name: str) -> Path:
    try:
        import PyInstaller  # noqa: F401
    except ImportError as exc:
        raise SystemExit("PyInstaller is required: pip install -r requirements-dev.txt") from exc

    work = ROOT / "build" / "pyinstaller"
    if clean and work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean",
        "--onefile" if onefile else "--onedir",
        "--console",
        "--name", name,
        "--distpath", str(out),
        "--workpath", str(work),
        "--specpath", str(work),
    ]
    for folder in BUNDLED:
        source = ROOT / "assets" / folder
        if not source.is_dir():
            raise SystemExit(f"missing asset folder: {source}")
        cmd += [f"--add-data={source}{os.pathsep}assets/{folder}"]
    for module in ("engineio", "socketio"):
        cmd += [f"--collect-submodules={module}"]
    for module in HIDDEN_IMPORTS:
        cmd += [f"--hidden-import={module}"]
    cmd.append(str(ENTRY))
    print(">>>", " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=str(ROOT), check=True)

    if onefile:
        exe = out / (name + (".exe" if os.name == "nt" else ""))
        if not exe.is_file():
            raise SystemExit(f"expected executable not found: {exe}")
        return exe
    folder = out / name
    exe = folder / (name + (".exe" if os.name == "nt" else ""))
    if not exe.is_file():
        raise SystemExit(f"expected executable not found: {exe}")
    return folder


def archive(path: Path, out: Path, onefile: bool, name: str) -> Path:
    slug = platform_slug()
    if os.name == "nt":
        target = out / f"massacre-rush-{slug}.zip"
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive_file:
            if onefile:
                archive_file.write(path, path.name)
            else:
                for item in sorted(path.rglob("*")):
                    if item.is_file():
                        archive_file.write(item, str(Path(path.name) / item.relative_to(path)))
            archive_file.write(ROOT / "README.md", "README.md")
            archive_file.write(ROOT / "LICENSE", "LICENSE")
    else:
        target = out / f"massacre-rush-{slug}.tar.gz"
        with tarfile.open(target, "w:gz") as archive_file:
            if onefile:
                archive_file.add(path, arcname=path.name)
            else:
                archive_file.add(path, arcname=path.name)
            archive_file.add(ROOT / "README.md", arcname="README.md")
            archive_file.add(ROOT / "LICENSE", arcname="LICENSE")
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "dist")
    parser.add_argument("--name", default="MassacreRush")
    parser.add_argument("--onedir", action="store_true")
    parser.add_argument("--no-archive", action="store_true")
    parser.add_argument("--no-clean", action="store_true")
    args = parser.parse_args()

    onefile = not args.onedir
    exe = build(onefile, args.out, not args.no_clean, args.name)
    print(f"built: {exe if onefile else exe / (args.name + ('.exe' if os.name == 'nt' else ''))}")
    if not args.no_archive:
        bundle = archive(exe, args.out, onefile, args.name)
        print(f"archive: {bundle}")


if __name__ == "__main__":
    main()
