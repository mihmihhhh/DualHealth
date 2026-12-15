"""Which edition this is: the full app, or DualHealth Lite (the same features without the 3D controller).

ONE place decides, and everything else asks `lite()`:
- a packaged build carries `edition.txt` ("lite" or "full") beside this file, written by the build (the PyInstaller
  specs; `packaging/bundle_data.py` holds the one list of what each edition ships). A frozen app ignores the
  environment: a build is what it was built as.
- from source (development, tests) `DSH_EDITION=lite` selects Lite; anything else is the full app.

Lite has no Overview page and never imports QtWebEngine or the 3D viewer, so the bundle can leave them out. Only one
edition is meant to be installed (owner, 2026-12-15; the Windows setup replaces the other one). Both read the same data
folder, history and settings, so switching edition carries on where the other left off. The tracker and login-entry
code still copes with both being present (a Mac with both apps dragged in, or a copied folder): docs/RELEASE_LITE.md.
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
    """The sibling edition's name (only one is meant to be installed; the other is the one it replaces)."""
    return "DualHealth" if lite() else "DualHealth Lite"


def taskbar_id() -> str:
    """Windows AppUserModelID: each edition is its own taskbar group, so two open windows never merge."""
    return "DualHealth.Lite.App" if lite() else "DualHealth.App"
