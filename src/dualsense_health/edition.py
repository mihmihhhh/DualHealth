"""Which edition this is: the full app, or DualHealth Lite (the same features without the 3D controller).

ONE place decides, and everything else asks `lite()`:
- a packaged build carries `edition.txt` ("lite" or "full") beside this file, written by the build (the PyInstaller
  specs; `packaging/bundle_data.py` holds the one list of what each edition ships). A frozen app ignores the
  environment: a build is what it was built as.
- from source (development, tests) `DSH_EDITION=lite` selects Lite; anything else is the full app.

Lite has no Overview page and never imports QtWebEngine or the 3D viewer, so the bundle can leave them out. Both
editions can be installed together: they share the data folder, the history, the settings, the background tracker and
the login entry (see docs/RELEASE_LITE.md), and tell each other apart only by name, bundle id / AppId and taskbar group.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

FILE = "edition.txt"  # written into the package folder of a packaged build
FULL, LITE = "full", "lite"


def _frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def name() -> str:
    """"lite" or "full"."""
    marker = Path(__file__).resolve().parent / FILE
    if _frozen():
        try:
            return LITE if marker.read_text(encoding="utf-8").strip().lower() == LITE else FULL
        except OSError:
            return FULL
    return LITE if os.environ.get("DSH_EDITION", "").strip().lower() == LITE else FULL


def lite() -> bool:
    return name() == LITE


def app_name() -> str:
    """What a person reads: the window title, the brand, About."""
    return "DualHealth Lite" if lite() else "DualHealth"


def other_app_name() -> str:
    """The sibling edition's name (they can be installed side by side)."""
    return "DualHealth" if lite() else "DualHealth Lite"


def taskbar_id() -> str:
    """Windows AppUserModelID: each edition is its own taskbar group, so two open windows never merge."""
    return "DualHealth.Lite.App" if lite() else "DualHealth.App"
