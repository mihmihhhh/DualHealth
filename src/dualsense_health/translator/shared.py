"""How the window and the background tracker share the translator (§99). Qt-free; plain files in the data folder, like
the app lease (monitor/lease.py), each written whole and swapped in (never half-read).

One long-lived owner of the virtual pad is the rule: while the tracker runs, ITS virtual pad is the only one, whether
the window is open or not, so opening or closing the window changes nothing a game can see (no second pad, no gap).
The window asks through settings.json (on/off, kind, hiding) and reads what the tracker says through `translator_state`.
Only when there is no tracker to hand it to does the window run its own pad (local mode); the two ways between local
mode and the tracker use the other two files here.

    translator_state.json   the tracker, ~every second and on every change: {pid, started, ts, running, kind, player,
                            error, hidden, pending, hide_error, ...}. Fresh = written < STATE_FRESH_S ago by a live
                            tracker (a pid and its start time, so a reused pid doesn't pass).
    translator_local.lock   the window, while it holds its own pad: "pid start". The tracker keeps its hands off.
    translator_handover.json the window, asking the tracker to take over before the window closes: {pid, start, ts}.
                            The tracker plugs its pad in and says so in the state file; only then does the window
                            unplug its own and remove this file.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import psutil

from ..storage.jsonfile import busy_retry
from ..storage.paths import data_dir

STATE_FRESH_S = 4.0  # the tracker writes at least every second; older than this = it is gone or stuck
STATE, LOCAL, HANDOVER = "translator_state.json", "translator_local.lock", "translator_handover.json"


def _path(name: str) -> Path:
    return data_dir() / name


def _started(pid: int) -> float | None:
    try:
        return psutil.Process(pid).create_time()
    except (psutil.Error, OSError):
        return None


def _alive(pid: int, stamp: float | None) -> bool:
    """A process with this pid exists and is the one that wrote the file (a reused pid has a different start time)."""
    started = _started(pid)
    return started is not None and (stamp is None or abs(started - stamp) < 1.0)


def _write(name: str, data: dict | str) -> None:
    path = _path(name)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    busy_retry(lambda: os.replace(tmp, path))  # Windows: the other side may be reading it this very moment (§103)


def _read_text(name: str) -> str:
    """Windows: a file being replaced can't be opened for a moment; wait rather than take it for a missing one (a
    missing state file means "no tracker": the window would plug in a second pad, §103)."""
    return busy_retry(lambda: _path(name).read_text(encoding="utf-8"))


def _read_json(name: str) -> dict | None:
    try:
        data = json.loads(_read_text(name))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _remove(name: str) -> None:
    try:
        _path(name).unlink()
    except OSError:
        pass


# ------------------------------------------------------------------------------------------ the tracker's state
def publish(state: dict) -> None:
    """The tracker says what it is doing. Never raises (a full disk must not stop the pad)."""
    try:
        _write(STATE, {**state, "pid": os.getpid(), "started": _started(os.getpid()) or 0.0, "ts": time.time()})
    except OSError:
        pass


def retract() -> None:
    """The tracker is leaving: its state goes with it (only its own)."""
    data = _read_json(STATE)
    if data is None or data.get("pid") == os.getpid():  # (an unreadable file is nobody's: no use to anyone)
        _remove(STATE)


def tracker_state(now: float | None = None) -> dict | None:
    """What a live tracker last said, or None (no file, too old, or its writer is gone)."""
    data = _read_json(STATE)
    if data is None:
        return None
    try:
        pid, stamp, ts = int(data["pid"]), float(data.get("started") or 0.0), float(data["ts"])
    except (KeyError, TypeError, ValueError):
        return None
    if ((now if now is not None else time.time()) - ts) > STATE_FRESH_S:
        return None
    return data if _alive(pid, stamp or None) else None


# ------------------------------------------------------------------------------------------ the window's own pad
def local_claim() -> None:
    _write(LOCAL, f"{os.getpid()} {_started(os.getpid()) or 0:.2f}")


def local_release() -> None:
    try:
        if _read_text(LOCAL).split()[0] == str(os.getpid()):
            _remove(LOCAL)
    except (OSError, IndexError):
        pass


def _live_other(name: str) -> bool:
    try:
        parts = _read_text(name).split()
        pid, stamp = int(parts[0]), (float(parts[1]) if len(parts) > 1 else None)
    except (OSError, ValueError, IndexError):
        return False
    return _alive(pid, stamp or None)


def local_active() -> bool:
    """A window holds its own virtual pad right now."""
    return _live_other(LOCAL)


# ------------------------------------------------------------------------------------------ the hand-over request
def handover_ask() -> None:
    _write(HANDOVER, {"pid": os.getpid(), "start": _started(os.getpid()) or 0.0, "ts": time.time()})


def handover_clear() -> None:
    data = _read_json(HANDOVER)
    if data is None or data.get("pid") == os.getpid():
        _remove(HANDOVER)


def handover_pending() -> bool:
    """A live window is waiting for the tracker to take its pad over."""
    data = _read_json(HANDOVER)
    if data is None:
        return False
    try:
        pid, stamp = int(data["pid"]), float(data.get("start") or 0.0)
    except (KeyError, TypeError, ValueError):
        return False
    return _alive(pid, stamp or None)


__all__ = ["HANDOVER", "LOCAL", "STATE", "STATE_FRESH_S", "handover_ask", "handover_clear", "handover_pending",
           "local_active", "local_claim", "local_release", "publish", "retract", "tracker_state"]
