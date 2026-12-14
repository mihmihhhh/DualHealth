"""One executable, three roles (§71). A frozen app (PyInstaller: DualHealth.exe on Windows, DualHealth.app on the
Mac) has no `python -m`, so the background tracker and the games checker run as switches on the same executable:

    DualHealth.exe                 the app (Mac: DualHealth.app/Contents/MacOS/DualHealth, same switches)
    DualHealth.exe --tracker       the background tracker (control.start, the login item)
    DualHealth.exe --games-check   the "Will games see it?" layer check (a child process of the Games page)
    DualHealth.exe --smoke-test    self-check on the simulator for a build or CI (DSH_DATA_DIR required)
    DualHealth.exe --uninstall     clean-up for an uninstaller (add --remove-data to delete the history too)

From source they stay `python -m dualsense_health.monitor` / `… .diagnostics.system_detect`.
"""

from __future__ import annotations

import sys
from pathlib import Path

TRACKER = "--tracker"
GAMES_CHECK = "--games-check"
SMOKE = "--smoke-test"  # a packaged build checks itself on the simulator (ui/smoke.py); needs DSH_DATA_DIR
UNINSTALL = "--uninstall"  # for an uninstaller: stop tracking, remove the login entry (monitor/uninstall.py, §84)
MODULES = {TRACKER: "dualsense_health.monitor", GAMES_CHECK: "dualsense_health.diagnostics.system_detect"}


def frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def child_command(role: str, *args: str, executable: str | None = None) -> list[str]:
    """The command that starts `role` (TRACKER or GAMES_CHECK) as its own process."""
    exe = executable or sys.executable
    if frozen():
        return [exe, role, *args]
    return [exe, "-m", MODULES[role], *args]


def app_bundle() -> Path | None:
    """The DualHealth.app folder this frozen process runs from (macOS), or None: from source, on Windows, or when the
    executable is not inside a bundle. The path as launched (e.g. /Applications/DualHealth.app), symlinks not resolved,
    so a login item keeps pointing at the app's real home, not at some resolved volume path."""
    if not frozen():
        return None
    exe = Path(sys.executable)
    for parent in exe.parents:
        if parent.suffix == ".app" and exe.parent.name == "MacOS" and exe.parent.parent == parent / "Contents":
            return parent
    return None


def bundle_executable() -> str:
    """The program a login item or a child process should run: the bundle's own executable inside a DualHealth.app,
    else sys.executable. In a PyInstaller .app those are the same file; this names the bundle explicitly so the
    login item never points at a helper or at python."""
    bundle = app_bundle()
    return str(bundle / "Contents" / "MacOS" / Path(sys.executable).name) if bundle else sys.executable


# Where a Mac app may be run from without being installed: a mounted disk image, or macOS's quarantine "translocation"
# (a random read-only copy it makes the first time an app is opened from Downloads). A login item pointing there
# would dead-end at the next restart.
TRANSIENT_PARTS = ("/Volumes/", "/AppTranslocation/")


def in_transient_location() -> bool:
    """True when this frozen Mac app runs from a disk image or a translocated copy, so it must not register a
    start-at-login entry (it would point at a path that vanishes). Move DualHealth to Applications first."""
    bundle = app_bundle()
    if bundle is None:
        return False
    here = str(bundle) + "/"
    return any(part in here for part in TRANSIENT_PARTS)


def is_tracker_cmdline(cmdline: list[str]) -> bool:
    """Is this process a background tracker, started either way?"""
    return MODULES[TRACKER] in cmdline or TRACKER in cmdline[1:]


def run(argv: list[str] | None = None) -> None:
    """The frozen executable's entry point: pick the role from the first argument."""
    args = sys.argv[1:] if argv is None else argv
    if args[:1] == [TRACKER]:
        from .monitor.tracker import main as tracker_main

        tracker_main(args[1:])
    elif args[:1] == [UNINSTALL]:
        from .monitor.uninstall import main as uninstall_main

        sys.exit(uninstall_main(args[1:]))
    elif args[:1] == [SMOKE]:
        from .ui.smoke import main as smoke_main

        sys.exit(smoke_main(args[1:]))
    elif args[:1] == [GAMES_CHECK]:
        from .diagnostics.system_detect import main as games_main

        games_main(args[1:])
    else:
        from .ui.main_window import main as app_main

        app_main()
