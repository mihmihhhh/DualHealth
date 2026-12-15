"""One executable, three roles (§71). A frozen app (PyInstaller: DualHealth.exe on Windows, DualHealth.app on the
Mac) has no `python -m`, so the background tracker and the games checker run as switches on the same executable:

    DualHealth.exe                 the app (Mac: DualHealth.app/Contents/MacOS/DualHealth, same switches)
    DualHealth.exe --tracker       the background tracker (control.start, the login item)
    DualHealth.exe --games-check   the "Will games see it?" layer check (a child process of the Games page)
    DualHealth.exe --smoke-test    self-check on the simulator for a build or CI (DSH_DATA_DIR required)
    DualHealth.exe --uninstall     clean-up for an uninstaller (add --remove-data to delete the history too)
    DualHealth.exe --simulate NAME the app on a simulated controller (the "Try a demo" button: demo_command)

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


DEMO_SCENARIO = "healthy"


def demo_command(executable: str | None = None) -> list[str]:
    """The app again, on a simulated healthy controller: the "Try a demo" button on the no-controller screen."""
    exe = executable or sys.executable
    if frozen():
        return [exe, "--simulate", DEMO_SCENARIO]
    return [exe, "-m", "dualsense_health", "--simulate", DEMO_SCENARIO]


def open_demo(popen=None) -> bool:
    """Start the demo window: its own process, its own throwaway data folder (the person's history is never touched)
    and no console window. True when it was started."""
    import os
    import subprocess
    import tempfile

    env = {k: v for k, v in os.environ.items() if k not in ("DSH_SIMULATE", "DSH_DATA_DIR")}
    env["DSH_DATA_DIR"] = tempfile.mkdtemp(prefix="dualhealth-demo-")
    flags = 0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW: no console behind a source run
    try:
        (popen or subprocess.Popen)(demo_command(), env=env, creationflags=flags, close_fds=True)
    except OSError:
        return False
    return True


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


def program_edition(path: str | Path) -> str:
    """"lite" or "full": which edition's program a path belongs to. Each is installed under its own name (macOS
    "DualHealth Lite.app" / "DualHealth.app", Windows a "DualHealth Lite" / "DualHealth" folder): the name says it.
    Spaces don't count: the Windows exe is DualHealthLite.exe, and run from its build folder (dist\\DualHealthLite) or
    copied elsewhere, that's the only place the name appears."""
    squashed = str(path).lower().replace("_", "").replace("-", "").replace(" ", "")
    return "lite" if "dualhealthlite" in squashed else "full"


def entry_program(entry) -> str | None:
    """The program a login entry starts: the first argument (macOS list) or the first word of the command line
    (Windows, quoted when it has spaces). None when it can't be told."""
    if isinstance(entry, (list, tuple)):
        return str(entry[0]) if entry else None
    if isinstance(entry, str) and entry.strip():
        text = entry.strip()
        if text[0] == '"':
            end = text.find('"', 1)
            return text[1:end] if end > 0 else None
        return text.split(" --")[0].strip()
    return None


def entry_belongs_to_other_edition(entry, edition_name: str) -> bool:
    """A login entry that still points at the OTHER edition's program, which is still there: it starts the same
    tracker (one shared entry, one shared data folder), so the edition that is open now must leave it alone instead
    of the two rewriting it back and forth every time either opens."""
    program = entry_program(entry)
    return bool(program and program_edition(program) != edition_name and Path(program).exists())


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
        from .ui import move_to_apps

        if move_to_apps.from_installer():  # opened inside the .dmg: say so before anything heavy loads
            move_to_apps.offer()
        from .ui.main_window import main as app_main

        app_main()
