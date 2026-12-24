#!/usr/bin/env python3
"""Build a standalone HiPIMS Controller GUI executable into scripts/releases/.

Run from the scripts directory with the virtual environment Python:

    .venv/Scripts/python build_release.py   # Windows
    .venv/bin/python build_release.py       # Linux
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
import subprocess
import sys

SCRIPTS_DIR = Path(__file__).resolve().parent
SPEC = SCRIPTS_DIR / "packaging" / "hipims-gui.spec"
RELEASES_DIR = SCRIPTS_DIR / "releases"
BUILD_DIR = SCRIPTS_DIR / "build" / "pyinstaller"


def main() -> int:
    if importlib.util.find_spec("PyInstaller") is None:
        print(
            "PyInstaller is not installed; run: pip install -e .[gui,build]",
            file=sys.stderr,
        )
        return 1
    RELEASES_DIR.mkdir(parents=True, exist_ok=True)
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--distpath",
        str(RELEASES_DIR),
        "--workpath",
        str(BUILD_DIR),
        str(SPEC),
    ]
    print("Build command:", " ".join(command))
    result = subprocess.run(command, cwd=SCRIPTS_DIR)
    if result.returncode != 0:
        print("Build failed", file=sys.stderr)
        return result.returncode
    print(f"Release directory: {RELEASES_DIR}")
    for path in sorted(RELEASES_DIR.iterdir()):
        if path.is_file():
            print(f"  {path.name}  ({path.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
