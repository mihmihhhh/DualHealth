"""Opened from its installer (owner, 2026-12-15): on a Mac, double-clicking DualHealth inside the mounted .dmg runs it
from a read-only, temporary copy (macOS "translocation"). The first start there is slow while macOS checks it, the Dock
icon just bounces, and it can't start with the Mac. So before anything heavy loads, say so in plain words and show
where to drag it. "Open it anyway" starts the app again (the 3D view must be set up before the first QApplication)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from .. import launch
from ..i18n import tr

OK_ENV = "DSH_FROM_INSTALLER_OK"  # set by "Open it anyway": the restarted app doesn't ask again


def from_installer() -> bool:
    """The frozen Mac app is running from its disk image or a translocated copy, and nobody chose to carry on."""
    return sys.platform == "darwin" and os.environ.get(OK_ENV) != "1" and launch.in_transient_location()


def installer_copy() -> Path | None:
    """The app as it sits in the mounted installer (/Volumes/<name>/<App>.app), to show it in Finder. A translocated
    copy has the same name as the original, so look for that name on the mounted volumes."""
    bundle = launch.app_bundle()
    if bundle is None:
        return None
    if str(bundle).startswith("/Volumes/"):
        return bundle
    volumes = Path("/Volumes")
    try:
        found = [v / bundle.name for v in volumes.iterdir() if (v / bundle.name).is_dir()]
    except OSError:
        return None
    return found[0] if found else None


def show_applications() -> None:
    """Finder: the Applications folder, and the app in its installer window, side by side, ready to drag."""
    subprocess.run(["open", "/Applications"], check=False)
    copy = installer_copy()
    if copy is not None:
        subprocess.run(["open", "-R", str(copy)], check=False)


def offer() -> None:
    """Ask, then either open Finder and quit, or start the app again with the question answered."""
    from PySide6.QtWidgets import QApplication

    from ..edition import app_name
    from . import design, theme

    app = QApplication.instance() or QApplication(sys.argv)
    theme.apply(app)
    name = app_name()
    move = design.ask(
        None,
        tr("Move {app} to Applications first", app=name),
        tr("You're opening {app} from its installer. From there, macOS runs a temporary copy: it starts slowly and "
           "can't start with your Mac. Drag {app} onto the Applications shortcut, eject the installer, then open {app} "
           "from Applications.", app=name),
        tr("Show Applications"),
        tr("Open it anyway"),
        yes_is_safe=True,  # moving it is the answer we recommend: Enter does that
    )
    if move:
        show_applications()
        sys.exit(0)
    os.environ[OK_ENV] = "1"
    os.execv(sys.executable, [sys.executable, *sys.orig_argv[1:]])
