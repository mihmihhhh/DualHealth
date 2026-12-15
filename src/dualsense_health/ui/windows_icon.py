"""The app's icon on Windows: the window, its taskbar button and Alt+Tab. Without this, run from source, Windows
groups the window under python.exe and shows Python's icon. The Mac takes its icon from the app bundle: untouched.
The icon file is built by tools/make_app_icon.py from the app's own outline (owner's choice, 2026-12-13)."""

from __future__ import annotations

import sys
from pathlib import Path

from .. import edition

ICON = Path(__file__).parent / "assets" / "brand" / "app_icon.ico"
APP_ID = edition.taskbar_id()  # its own taskbar group, separate from other Python programs (and Lite from full)


def apply(app, platform: str = sys.platform) -> bool:
    """Set the icon (Windows only). Never raises: a missing icon must not stop the app."""
    if platform != "win32":
        return False
    try:
        import ctypes

        from PySide6.QtGui import QIcon

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
        app.setWindowIcon(QIcon(str(ICON)))
        return True
    except Exception:  # noqa: BLE001 - cosmetic: never stop the app over its icon
        return False
