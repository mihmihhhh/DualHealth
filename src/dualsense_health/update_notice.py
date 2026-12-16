"""The optional update notice (issue #5, v0.1.4): "Tell me when a new version is out". OFF by default.

The privacy promise is unchanged: nothing is checked unless the person asks. Pressing "Check for updates" is one way to
ask; this switch (Settings ▸ About) is the other, a standing one. When it is on:
- at most ONE request a day, whatever the answer: the time is written before the request goes out, so an offline day or
  a restart never means a second one;
- quietly, in the background, once the opening is over (the window arranges the first call after the intro);
- it reuses update_check.UpdateCheck, so it is the same single HTTPS request to the same fixed address, with the same
  generic client name and nothing about the person;
- a newer version is shown ONCE: one discreet line through the pop-up queue (ui/popups.py), with Download. The version
  is remembered as shown, so it never comes back for that version;
- offline, an error, no newer version: silence.
It never downloads or installs anything.
"""

from __future__ import annotations

import time

from PySide6.QtCore import QObject, Signal

from . import update_check
from .monitor import settings

DAY_S = 24 * 60 * 60


def wanted(cfg: dict | None = None) -> bool:
    return bool((cfg if cfg is not None else settings.load()).get("update_notice", False))


def due(cfg: dict | None = None, now: float | None = None) -> bool:
    """On, and no request in the last 24 hours."""
    cfg = cfg if cfg is not None else settings.load()
    now = now if now is not None else time.time()
    try:
        last = float(cfg.get("update_notice_last", 0.0) or 0.0)
    except (TypeError, ValueError):
        last = 0.0
    return wanted(cfg) and (now - last >= DAY_S or last > now + 3600)  # a clock set back never blocks it for days


def already_shown(version: str, cfg: dict | None = None) -> bool:
    return str((cfg if cfg is not None else settings.load()).get("update_notice_seen", "")) == version


def mark_shown(version: str) -> None:
    settings.save("update_notice_seen", version)


class UpdateNotice(QObject):
    """Owned by the main window. `found(version)` carries a version that has not been shown yet."""

    found = Signal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._checker: update_check.UpdateCheck | None = None  # not the button's: its answers stay its own

    def check_if_due(self, now: float | None = None) -> bool:
        """Ask GitHub if the switch is on and it has been a day. True when a request was made."""
        cfg = settings.load()
        now = now if now is not None else time.time()
        if not due(cfg, now):
            return False
        settings.save("update_notice_last", now)  # before the request: one a day, even if this one fails
        if self._checker is None:
            self._checker = update_check.keep_alive(update_check.UpdateCheck())
            self._checker.changed.connect(self._answered)
        self._checker.check()
        return True

    def _answered(self) -> None:
        checker = self._checker
        if checker is None or checker.state() != update_check.NEWER:
            return  # still checking, up to date, offline, an odd reply: nothing to say
        if not wanted() or already_shown(checker.version):
            return
        self.found.emit(checker.version)
