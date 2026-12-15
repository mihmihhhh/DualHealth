"""One edition at a time on the Mac (owner, 2026-12-15; brief item 19).

DualHealth and DualHealth Lite are never meant to be installed together. On Windows the installer enforces that; a Mac
`.app` is simply dragged in, so nothing can stop both being there. At launch the app looks for the OTHER edition's
`.app` (by bundle id, not by name) in /Applications and ~/Applications, asks, and on a yes moves it to the Bin.

What moving it involves, in order, and what it never touches:
- the other app is open: nothing is moved; the person is told to quit it first (`running`).
- the shared background tracker, if the OTHER edition's program started it, is stopped (it runs from that app);
- the start-at-login entry (the LaunchAgent), if it points at the other app, is removed (it would dead-end);
- the `.app` goes to the Bin with NSWorkspace (`recycleURLs`), never `rm`, so the person can still put it back.
The history, settings, calibrations and logs live in the shared data folder and are never touched. Only a packaged Mac
app does any of this; from source, on Windows and on Linux nothing happens (tests set DSH_OTHER_EDITION_CHECK=1 and
DSH_APPS_DIRS to a scratch folder). The sheet is `ui/other_edition_sheet.py`; this module has no Qt.
"""

from __future__ import annotations

import os
import plistlib
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import psutil

from . import edition, launch
from .i18n import tr

BUNDLE_IDS = {edition.FULL: "app.dualhealth.DualHealth", edition.LITE: "app.dualhealth.DualHealthLite"}
FORCE_ENV = "DSH_OTHER_EDITION_CHECK"  # "1": look even from source (tests)
DIRS_ENV = "DSH_APPS_DIRS"  # os.pathsep-separated folders to search instead of the two real ones (tests)
BIN_WAIT_S = 5.0  # how long to wait for the system to take the app away

# Outcomes of `move_to_bin`
MOVED, RUNNING, FAILED = "moved", "running", "failed"

# What a person reads (words are looked up when shown, so the language chosen in Settings applies; the first two are
# the Windows setup's words, for the Mac)
def title(other: str) -> str:
    return tr("{other} is also on this Mac", other=other)


def lead(other: str) -> str:
    return tr("Only one of the two should be installed. Move {other} to the Bin? "
              "Your history, settings and calibrations are kept: both use them.", other=other)


def move_label() -> str:
    return tr("Move to the Bin")


def not_now_label() -> str:
    return tr("Not now")


def ok_label() -> str:
    return tr("OK")


def is_open_note(other: str) -> str:
    return tr("{other} is open. Quit it first, then try again.", other=other)


def done_note(other: str) -> str:
    return tr("{other} is in the Bin. If background tracking was on, switch it on again in Settings.", other=other)


def could_not_note(other: str) -> str:
    return tr("{other} could not be moved to the Bin. You can drag it there yourself.", other=other)


def other_name() -> str:
    return edition.other_app_name()


def other_bundle_id() -> str:
    return BUNDLE_IDS[edition.FULL if edition.lite() else edition.LITE]


def eligible() -> bool:
    """Only a packaged Mac app does this (or a test that asks)."""
    if sys.platform != "darwin":
        return False
    return launch.app_bundle() is not None or os.environ.get(FORCE_ENV) == "1"


def search_dirs() -> list[Path]:
    override = os.environ.get(DIRS_ENV)
    if override:
        return [Path(p) for p in override.split(os.pathsep) if p]
    return [Path("/Applications"), Path.home() / "Applications"]


def bundle_id_of(app: Path) -> str | None:
    try:
        with open(app / "Contents" / "Info.plist", "rb") as f:
            return plistlib.load(f).get("CFBundleIdentifier")
    except (OSError, ValueError, plistlib.InvalidFileException):
        return None


def find_other() -> Path | None:
    """The other edition's .app in /Applications or ~/Applications, found by its bundle id (a renamed copy is still
    found; an app that is merely called DualHealth Lite but has another id is not). None when there is none, or when
    this process is not a packaged Mac app."""
    if not eligible():
        return None
    want = other_bundle_id()
    here = launch.app_bundle()
    for folder in search_dirs():
        try:
            apps = sorted(p for p in folder.iterdir() if p.suffix == ".app")
        except OSError:
            continue
        for app in apps:
            if here is not None and app == here:
                continue
            if bundle_id_of(app) == want:
                return app
    return None


def is_running(bundle_id: str | None = None) -> bool:
    """Is that app open now (NSRunningApplication, by bundle id)? False when it can't be told."""
    try:
        from AppKit import NSRunningApplication

        apps = NSRunningApplication.runningApplicationsWithBundleIdentifier_(bundle_id or other_bundle_id())
        return any(not a.isTerminated() for a in apps)
    except Exception:  # noqa: BLE001 - no AppKit, or it refused: treat as not running; the move itself will fail safely
        return False


def recycle(path: Path) -> bool:
    """Move a file to the Bin with NSWorkspace (never a delete). True once the path is gone."""
    from AppKit import NSWorkspace
    from Foundation import NSURL

    NSWorkspace.sharedWorkspace().recycleURLs_completionHandler_([NSURL.fileURLWithPath_(str(path))], None)
    end = time.monotonic() + BIN_WAIT_S
    while path.exists() and time.monotonic() < end:
        time.sleep(0.05)
    return not path.exists()


# ---------------------------------------------------------------------------------------------- what points at it
def _is_other_program(program: str | None, other: Path) -> bool:
    """A program path (a tracker's, a login entry's) that belongs to the other edition's app."""
    if not program:
        return False
    if program == str(other) or program.startswith(str(other) + os.sep):
        return True
    # a renamed or moved copy of the other app: inside some .app, and named for the other edition
    return ".app/" in program and launch.program_edition(program) != edition.name()


def tracker_is_other_edition(other: Path) -> int | None:
    """The pid of the running background tracker when the OTHER edition's program started it, else None."""
    from .monitor import control

    pid = control.running_pid()
    if not pid:
        return None
    try:
        cmd = psutil.Process(pid).cmdline()
    except (psutil.Error, OSError):
        return None
    return pid if cmd and _is_other_program(cmd[0], other) else None


def stop_tracker(pid: int) -> None:
    """Switch background tracking off and let that tracker end (SIGTERM: it saves its minute first). Not
    `control.stop`: that would also remove the login entry, which is only ours to remove when it points at the other
    app (`remove_login_entry`)."""
    from .monitor import settings

    settings.save("background_tracking", False)  # the tracker sees this and exits by itself
    try:
        proc = psutil.Process(pid)
        try:
            proc.wait(timeout=2)
            return
        except psutil.TimeoutExpired:
            pass
        proc.terminate()
        proc.wait(timeout=3)
    except psutil.TimeoutExpired:
        psutil.Process(pid).kill()
    except psutil.Error:
        pass


def login_entry_is_other_edition(other: Path) -> bool:
    from .monitor import autostart

    return _is_other_program(launch.entry_program(autostart.registered()), other)


def remove_login_entry() -> None:
    from .monitor import autostart

    autostart.disable()


@dataclass
class Result:
    status: str
    tracker_stopped: bool = False
    login_entry_removed: bool = False


def move_to_bin(other: Path) -> Result:
    """The yes answer. Checks that the other app is closed (RUNNING: nothing was touched), then ends what depends on
    it, then moves it to the Bin. Data is never touched."""
    if is_running():
        return Result(RUNNING)
    res = Result(FAILED)
    pid = tracker_is_other_edition(other)
    if pid:
        stop_tracker(pid)
        res.tracker_stopped = True
    if login_entry_is_other_edition(other):
        remove_login_entry()
        res.login_entry_removed = True
    try:
        res.status = MOVED if recycle(other) else FAILED
    except Exception:  # noqa: BLE001 - no AppKit, refused, no permission: the app stays where it is
        res.status = FAILED
    return res
