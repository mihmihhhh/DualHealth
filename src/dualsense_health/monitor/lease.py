"""Who holds the controller. Only one process can open it on macOS, so the open app always wins: it writes
`app.lock` (its pid); the background tracker sees a live app, releases the controller and waits."""

from __future__ import annotations

import os
from pathlib import Path

import psutil

from ..storage.paths import data_dir


def _lock() -> Path:
    return data_dir() / "app.lock"


def _started(pid: int) -> float | None:
    try:
        return psutil.Process(pid).create_time()
    except (psutil.Error, OSError):
        return None


def app_claims() -> None:
    """pid and its start time: after a crash or a reboot the pid may be reused by an unrelated process, and the start
    time is what tells them apart (otherwise background tracking would wait for that process forever)."""
    _lock().write_text(f"{os.getpid()} {_started(os.getpid()) or 0:.2f}")


def app_releases() -> None:
    try:
        if _lock().read_text().split()[0] == str(os.getpid()):
            _lock().unlink()
    except OSError:
        pass


def app_is_open(include_self: bool = False) -> bool:
    """A live app window holds the controller. The tracker asks this; `include_self` is for the app asking about
    itself (its own lock counts)."""
    try:
        parts = _lock().read_text().split()
        pid = int(parts[0])
        stamp = float(parts[1]) if len(parts) > 1 else None
    except (OSError, ValueError, IndexError):
        return False
    if pid == os.getpid():
        return include_self
    started = _started(pid)
    if started is None:
        return False
    return stamp is None or abs(started - stamp) < 1.0  # same pid, different start: a stale lock
