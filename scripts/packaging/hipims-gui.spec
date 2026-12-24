# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller configuration for the HiPIMS Controller v099 GUI.

Build on Windows for a .exe or on Linux for an ELF executable. The output
name includes the host OS and CPU architecture; use scripts/build_release.py
so the artifact is placed in scripts/releases/.
"""

from pathlib import Path
import platform
import sys

PACKAGING_DIR = Path(SPECPATH).resolve()
SCRIPTS_DIR = PACKAGING_DIR.parent

if sys.platform.startswith("win"):
    OS_TAG = "windows"
elif sys.platform.startswith("linux"):
    OS_TAG = "linux"
elif sys.platform == "darwin":
    OS_TAG = "macos"
else:
    OS_TAG = sys.platform

MACHINE = platform.machine().lower()
ARCH_TAG = {
    "amd64": "x64",
    "x86_64": "x64",
    "arm64": "arm64",
    "aarch64": "arm64",
    "i386": "x86",
    "i686": "x86",
}.get(MACHINE, MACHINE or "unknown")

APP_NAME = f"HiPIMS-Controller-v099-{OS_TAG}-{ARCH_TAG}"

ICON_ICO = SCRIPTS_DIR / "gui" / "icons" / "app.ico"
ICON_PNG = SCRIPTS_DIR / "gui" / "icons" / "app.png"
if sys.platform.startswith("win") and ICON_ICO.exists():
    APP_ICON = str(ICON_ICO)
elif ICON_PNG.exists():
    APP_ICON = str(ICON_PNG)
else:
    APP_ICON = None

a = Analysis(
    [str(PACKAGING_DIR / "launcher.py")],
    pathex=[str(SCRIPTS_DIR)],
    binaries=[],
    datas=[(str(SCRIPTS_DIR / "gui" / "icons"), "gui/icons")],
    hiddenimports=["PyQt6.QtSvg", "tomlkit"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name=APP_NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=APP_ICON,
)
