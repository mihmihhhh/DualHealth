""""Turn off controller" (bluetooth_off.py) and the two things that read the controller: the app and the tracker.

After the person turns the controller off from the app, neither the app nor the background tracker may grab it again
while the link is still going down, and neither may treat it as "still there" until PS is pressed. One small file in
the data folder says when it happened:

    turned_off.json       {"t": <wall clock>, "mac": "A0:AB:..."}

and each reader owns a `Holdoff`: `blocks(present)` says "do not open the controller now". It blocks only while the
controller is still listed right after the turn-off (the link takes a moment to go down: a re-open then would keep it
awake or fight the drop). As soon as the reader has seen the controller gone once, it lets the next connection through
at once: that connection is the person pressing PS (the DualSense then reconnects normally, nothing is remembered
against it). The stamp also expires on its own (`MAX_AGE_S`), so a stale file can never block a controller for good.
"""

from __future__ import annotations

import json
import time

from ..storage.paths import data_dir

HOLD_S = 10.0  # while the controller is still listed this soon after a turn-off, nobody opens it
MAX_AGE_S = 120.0  # the stamp is forgotten after this long


def _file():
    return data_dir() / "turned_off.json"


def mark(mac: str, now: float | None = None) -> None:
    """Said before the link is dropped (never after: the tracker polls every few seconds)."""
    try:
        _file().write_text(json.dumps({"t": time.time() if now is None else now, "mac": mac}), encoding="utf-8")
    except OSError:
        pass


def clear() -> None:
    try:
        _file().unlink()
    except OSError:
        pass


def last(now: float | None = None) -> float | None:
    """When the controller was last turned off from the app (wall clock), or None when there is no live stamp."""
    try:
        t = float(json.loads(_file().read_text(encoding="utf-8"))["t"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    now = time.time() if now is None else now
    return t if 0 <= now - t < MAX_AGE_S else None


class Holdoff:
    """One reader's view of the stamp. Ask `blocks(present)` each time it is about to open the controller."""

    def __init__(self) -> None:
        self._gone_after: float | None = None  # the stamp this reader has already seen the controller leave after

    def blocks(self, present: bool, now: float | None = None) -> bool:
        t = last(now)
        if t is None:
            return False
        if not present:
            self._gone_after = t  # it went away: whatever shows up next is the person pressing PS
            return False
        if self._gone_after == t:
            return False
        return (time.time() if now is None else now) - t < HOLD_S


__all__ = ["HOLD_S", "Holdoff", "MAX_AGE_S", "clear", "last", "mark"]
