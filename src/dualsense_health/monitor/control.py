"""Start/stop the background tracker from the app (detached, survives the app closing)."""

from __future__ import annotations

import os
import subprocess
import sys

import psutil

from .. import launch
from ..storage.paths import data_dir
from ..translator import notice
from . import autostart, lease, settings

GRACE_S = 4.0  # the tracker re-reads the setting every second, saves its minute and exits


def pidfile():
    return data_dir() / "tracker.pid"


def running_pid() -> int | None:
    try:
        pid = int(pidfile().read_text().strip())
    except (OSError, ValueError):
        return None
    try:
        p = psutil.Process(pid)
        if launch.is_tracker_cmdline(p.cmdline()):  # `-m dualsense_health.monitor` or `DualHealth.exe --tracker`
            return pid
    except (psutil.Error, OSError):
        pass
    return None


def windows_flags() -> int:
    """No console window, its own process group. DETACHED_PROCESS left the venv launcher without a console, so the
    real Python it starts got a NEW, visible console window: closing that black window killed the tracker on the spot
    with no trace (owner's PC, twice, §81). CREATE_NO_WINDOW gives a console with no window, inherited by the child."""
    return 0x08000000 | 0x00000200  # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP


def start() -> int:
    settings.save("background_tracking", True)
    return start_for_translator()


def start_for_translator() -> int:
    """Make sure a tracker is running, without switching background tracking on: the translator needs it to carry
    on after the window closes (§99). It starts at login too, so a translator left on comes back after a sign-in."""
    autostart.enable()  # survives a restart: the tracker also starts at login
    pid = running_pid()
    if pid:
        return pid
    kwargs = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "stdin": subprocess.DEVNULL}
    if os.name == "nt":
        kwargs["creationflags"] = windows_flags()
    else:
        kwargs["start_new_session"] = True
    p = subprocess.Popen(launch.child_command(launch.TRACKER), env=dict(os.environ), **kwargs)
    pidfile().write_text(str(p.pid))
    return p.pid


def stop(grace_s: float = GRACE_S, everything: bool = False) -> None:
    """Switch tracking off. A tracker holding the controller gets `grace_s` to save its last minute and exit by
    itself: on Windows terminate() is TerminateProcess, which kills it on the spot and loses that minute (macOS:
    terminate() is SIGTERM, which the tracker already handles by saving, so nothing changes there). While an
    app window is open the tracker is idle (the app holds the controller) with nothing to save, so it ends at once
    and the window never waits."""
    settings.save("background_tracking", False)  # the tracker sees this and exits by itself
    if everything:
        settings.save(notice.SETTING, False)  # uninstall / delete everything: the translator ends too
    elif notice.wanted():
        return  # the translator is still on and needs the tracker (and its login entry): it stops recording only
    autostart.disable()
    halt(grace_s)


def halt(grace_s: float = GRACE_S) -> None:
    """End a running tracker process, and nothing else: no setting and no login entry changes. A restore from a backup
    needs the history and the settings quiet for a moment, then starts it again if it was on."""
    pid = running_pid()
    if not pid:
        return
    try:
        proc = psutil.Process(pid)
        if sys.platform == "win32" and grace_s > 0 and not lease.app_is_open(include_self=True):
            try:
                proc.wait(timeout=grace_s)
                return
            except psutil.TimeoutExpired:
                pass
        proc.terminate()
        proc.wait(timeout=3)  # also reaps it, so no zombie is left behind if we started it
    except psutil.TimeoutExpired:
        proc.kill()
    except psutil.Error:
        pass
