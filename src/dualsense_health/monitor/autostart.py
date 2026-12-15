"""Start the background tracker at login, so tracking survives a restart without opening the app.

Created and removed by the same Settings switch as the tracker itself (control.start / control.stop):
- macOS: a user LaunchAgent plist in ~/Library/LaunchAgents (no admin rights, visible in System Settings → Login
  Items). It is only written, not loaded: the switch already starts the tracker now; launchd runs it at next login.
- Windows: a value under HKCU\\...\\Run (per user, no admin), using pythonw.exe so no console window appears.
- Linux: an XDG autostart .desktop file.

The tracker is single-instance (tracker.claim_single_instance), so a login start and an app start never both run.
DualHealth and DualHealth Lite share this ONE entry (same label / value name) and the same data folder: with both
installed there is still one tracker, and `repair` leaves an entry that points at the other edition alone.
Never registered for the simulator: a login item pointing at simulated data would track the real controller there.
"""

from __future__ import annotations

import os
import plistlib
import shlex
import sys
from pathlib import Path

from .. import edition, launch

LABEL = "com.dualsensehealth.tracker"
WIN_VALUE = "DualSenseHealthTracker"
WIN_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _command() -> list[str]:
    """The frozen app is a windowed DualHealth.exe (`--tracker`); from source, pythonw.exe so no console appears.
    On the Mac the frozen app is DualHealth.app: the login item runs its own executable with `--tracker`."""
    exe = launch.bundle_executable() if sys.platform == "darwin" else sys.executable
    if sys.platform == "win32" and not launch.frozen():
        w = Path(exe).with_name("pythonw.exe")
        if w.exists():
            exe = str(w)
    return launch.child_command(launch.TRACKER, executable=exe)


def _env() -> dict[str, str]:
    """Carry a custom data folder over to the login start, so it reads the same settings and history."""
    return {"DSH_DATA_DIR": os.environ["DSH_DATA_DIR"]} if os.environ.get("DSH_DATA_DIR") else {}


def _plist_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def _desktop_path() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "autostart" / "dualsense-health-tracker.desktop"


def _simulated() -> bool:
    return os.environ.get("DSH_SIMULATED") == "1"


def enable() -> bool:
    """Register the login start. Returns False when it could not be registered (never raises)."""
    if _simulated():
        return False
    if sys.platform == "darwin" and launch.in_transient_location():
        return False  # run from the disk image: the entry would point at a volume that is gone after eject
    try:
        if sys.platform == "darwin":
            p = _plist_path()
            p.parent.mkdir(parents=True, exist_ok=True)
            # ProcessType must be Interactive: measured under launchd over 150 s, "Background" dropped 0.7-13 % of
            # reports (worsening as macOS throttled it) and "Standard" 0.3-1.4 %; Interactive dropped 0 %, same as
            # a terminal start. The tracker sleeps in blocking HID reads, so the priority costs no extra CPU.
            plist = {"Label": LABEL, "ProgramArguments": _command(), "RunAtLoad": True, "KeepAlive": False,
                     "ProcessType": "Interactive", "LowPriorityIO": True}
            if env := _env():
                plist["EnvironmentVariables"] = env
            tmp = p.with_suffix(".tmp")
            tmp.write_bytes(plistlib.dumps(plist))
            os.replace(tmp, p)
        elif sys.platform == "win32":
            import winreg

            cmd = _win_command()
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, WIN_RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
                winreg.SetValueEx(k, WIN_VALUE, 0, winreg.REG_SZ, cmd)
        else:
            p = _desktop_path()
            p.parent.mkdir(parents=True, exist_ok=True)
            cmd = shlex.join(_command())
            if env := _env():
                cmd = f"env DSH_DATA_DIR={shlex.quote(env['DSH_DATA_DIR'])} {cmd}"
            p.write_text("[Desktop Entry]\nType=Application\nName=DualSense Health tracker\n"
                         f"Exec={cmd}\nX-GNOME-Autostart-enabled=true\nNoDisplay=true\n")
    except OSError:
        return False
    return True


def disable() -> None:
    """Remove the login start. Safe to call when it was never registered."""
    try:
        if sys.platform == "darwin":
            _plist_path().unlink(missing_ok=True)
        elif sys.platform == "win32":
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, WIN_RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
                try:
                    winreg.DeleteValue(k, WIN_VALUE)
                except FileNotFoundError:
                    pass
        else:
            _desktop_path().unlink(missing_ok=True)
    except OSError:
        pass


def _win_command() -> str:
    cmd = " ".join(f'"{a}"' if " " in a else a for a in _command())
    if env := _env():  # Run entries have no env; the tracker accepts the folder as an argument instead
        cmd += f' --data-dir "{env["DSH_DATA_DIR"]}"'
    return cmd


def registered() -> list[str] | str | None:
    """What the login entry runs now (Windows: the command line; macOS: the arguments), None if there is none."""
    try:
        if sys.platform == "darwin":
            p = _plist_path()
            return plistlib.loads(p.read_bytes()).get("ProgramArguments") if p.exists() else None
        if sys.platform == "win32":
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, WIN_RUN_KEY) as k:
                return winreg.QueryValueEx(k, WIN_VALUE)[0]
    except (OSError, ValueError, plistlib.InvalidFileException):
        return None
    return None


def repair() -> bool:
    """The app moved or was updated: an existing login entry still points at the old program (it would fail at login
    without a word). Point it at this one. Only touches an entry that already exists, never creates one, and never
    for the simulator. True if it was rewritten."""
    if _simulated() or sys.platform not in ("darwin", "win32"):
        return False
    now = registered()
    if now is None:
        return False
    want = _command() if sys.platform == "darwin" else _win_command()
    if now == want:
        return False
    if launch.entry_belongs_to_other_edition(now, edition.name()):
        return False  # DualHealth and DualHealth Lite share ONE login entry; whichever turned tracking on owns it
    return enable()


def is_enabled() -> bool:
    if sys.platform == "darwin":
        return _plist_path().exists()
    if sys.platform == "win32":
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, WIN_RUN_KEY) as k:
                winreg.QueryValueEx(k, WIN_VALUE)
            return True
        except OSError:
            return False
    return _desktop_path().exists()
