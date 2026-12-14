"""The window's way to the background tracker's translator (§99): start the tracker if it isn't running, and read what
it says. A thin layer over monitor/control.py and translator/shared.py, so tests can swap in a fake tracker."""

from __future__ import annotations

from . import shared


class TrackerLink:
    def ensure(self) -> bool:
        """A tracker is running (started now if needed), without switching background tracking on. False if it
        couldn't be started (then the window runs the translator itself)."""
        try:
            from ..monitor import control

            control.start_for_translator()
            return True
        except Exception:  # noqa: BLE001 - no tracker: the window carries it
            return False

    def state(self) -> dict | None:
        """What a live tracker last said about the translator, or None."""
        return shared.tracker_state()


__all__ = ["TrackerLink"]
