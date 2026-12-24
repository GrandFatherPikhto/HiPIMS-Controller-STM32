"""Entry point: python -m gui"""

from __future__ import annotations

import os
import sys

_WINDOWS_PLATFORMS = {"windows", "offscreen", "minimal"}


def sanitize_qt_platform(env=None, *, os_name=None, verbose: bool = False):
    """Trim QT_QPA_PLATFORM and drop values unusable on Windows.

    A trailing space (common after `set VAR=value &&` in cmd.exe) makes Qt
    abort with "no Qt platform plugin could be initialized". The tests set
    QT_QPA_PLATFORM=offscreen explicitly; a normal desktop launch should not
    set it at all.
    """
    env = os.environ if env is None else env
    os_name = os.name if os_name is None else os_name
    raw = env.get("QT_QPA_PLATFORM")
    if raw is None:
        return None
    value = raw.strip()
    if not value:
        env.pop("QT_QPA_PLATFORM", None)
        if verbose:
            print("gui: пустое значение QT_QPA_PLATFORM убрано", file=sys.stderr)
        return None
    if value != raw:
        env["QT_QPA_PLATFORM"] = value
        if verbose:
            print(f"gui: QT_QPA_PLATFORM нормализован: {raw!r} -> {value!r}",
                  file=sys.stderr)
    if os_name == "nt" and value.lower() not in _WINDOWS_PLATFORMS:
        env.pop("QT_QPA_PLATFORM", None)
        if verbose:
            print(f"gui: платформа Qt {value!r} недоступна в Windows, "
                  "использую платформу по умолчанию", file=sys.stderr)
        return None
    return value


def main() -> int:
    sanitize_qt_platform(verbose=True)
    from PyQt6.QtWidgets import QApplication

    from .main_window import MainWindow

    # Match hipims-gui.desktop in GNOME/Wayland and the X11 WM_CLASS.
    argv = list(sys.argv)
    if sys.platform.startswith("linux"):
        argv[0] = "hipims-gui"
    app = QApplication(argv)
    app.setDesktopFileName("hipims-gui")
    window = MainWindow()
    app.setWindowIcon(window.windowIcon())
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
