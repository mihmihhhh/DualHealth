"""Start/stop the background tracker from the app (detached, survives the app closing)."""

from __future__ import annotations

import os
import subprocess
import sys

import psutil

from ..storage.paths import data_dir
from . import autostart, settings


def pidfile():
    return data_dir() / "tracker.pid"


def running_pid() -> int | None:
    try:
        pid = int(pidfile().read_text().strip())
    except (OSError, ValueError):
        return None
    try:
        p = psutil.Process(pid)
        if "dualsense_health.monitor" in " ".join(p.cmdline()):
            return pid
    except (psutil.Error, OSError):
        pass
    return None


def start() -> int:
    settings.save("background_tracking", True)
    autostart.enable()  # survives a restart: the tracker also starts at login
    pid = running_pid()
    if pid:
        return pid
    kwargs = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "stdin": subprocess.DEVNULL}
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
    else:
        kwargs["start_new_session"] = True
    p = subprocess.Popen([sys.executable, "-m", "dualsense_health.monitor"], env=dict(os.environ), **kwargs)
    pidfile().write_text(str(p.pid))
    return p.pid


def stop() -> None:
    settings.save("background_tracking", False)  # the tracker sees this and exits by itself
    autostart.disable()
    pid = running_pid()
    if pid:
        try:
            proc = psutil.Process(pid)
            proc.terminate()
            proc.wait(timeout=3)  # also reaps it, so no zombie is left behind if we started it
        except psutil.TimeoutExpired:
            proc.kill()
        except psutil.Error:
            pass
