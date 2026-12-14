"""One executable, three roles (§71). A frozen app (PyInstaller, Windows) has no `python -m`, so the background
tracker and the games checker run as switches on the same DualHealth.exe:

    DualHealth.exe                 the app
    DualHealth.exe --tracker       the background tracker (control.start, the login item)
    DualHealth.exe --games-check   the "Will games see it?" layer check (a child process of the Games page)
    DualHealth.exe --uninstall     clean-up for an uninstaller (add --remove-data to delete the history too)

From source they stay `python -m dualsense_health.monitor` / `… .diagnostics.system_detect`.
"""

from __future__ import annotations

import sys

TRACKER = "--tracker"
GAMES_CHECK = "--games-check"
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
    elif args[:1] == [GAMES_CHECK]:
        from .diagnostics.system_detect import main as games_main

        games_main(args[1:])
    else:
        from .ui.main_window import main as app_main

        app_main()
