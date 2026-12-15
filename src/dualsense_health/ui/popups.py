"""One gate for every pop-up that can appear on its own (owner, 2026-12-15: "the pop-up notifications of issues
shouldn't pop up straight away; one opened almost as close as the intro").

A pop-up the user did not ask for (the health note, the first-use light hint, a passing toast nobody triggered) is
OFFERED here, not shown. It appears only when ALL of this holds:

  * the app has arrived: the window is on screen, the opening titles (if any) are over and the UI has bloomed in;
  * a calm moment has passed since the last busy one: CALM_MS after the intro, after the welcome / registration /
    other-edition / About / guide sheets close, after a menu closes (with the intro off: after the window shows);
  * nothing else is up: no sheet, no menu, no other unprompted pop-up, and GAP_MS has passed since the last one left
    (the health note goes first; it counts as "up" for NOTICE_HOLD_S, then it is a resident line under the menu);
  * the pad's hold cue / a user's toast is not on screen.

What the user does themselves (a click's own feedback, hover tips, the Move-light note, the hold cue) never comes
through here: it stays immediate. Offers wait in order of priority; a later offer under the same key replaces the
earlier one (the 30-minute recheck brings fresh data, not a second pop-up).
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field

from PySide6.QtCore import QObject, QTimer

CALM_MS = 7000  # quiet time after the opening / a sheet closing / a menu closing
GAP_MS = 1500  # between two unprompted pop-ups
PUMP_MS = 250  # how often a waiting offer looks again
NOTICE_HOLD_S = 10.0  # how long the health note counts as "an unprompted pop-up on show"; then it is just a line

NOTICE, LIGHT_HINT, TOAST = 0, 1, 2  # priorities: the health note first


@dataclass(order=True)
class _Offer:
    priority: int
    seq: int
    key: str = field(compare=False)
    show: Callable[[], object] = field(compare=False)
    up: Callable[[], bool] = field(compare=False)
    hold_s: float | None = field(compare=False, default=None)


class PopupQueue(QObject):
    """Owned by the main window. `blocked()` says the app is not ready or something is in the way (see main_window)."""

    def __init__(self, blocked: Callable[[], bool], parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._blocked = blocked
        self._waiting: dict[str, _Offer] = {}
        self._shown: list[tuple[_Offer, float]] = []  # (offer, monotonic time it was shown)
        self._calm_until: float | None = None
        self._last_up = -1e9
        self._seq = 0
        self._timer = QTimer(self)
        self._timer.setInterval(PUMP_MS)
        self._timer.timeout.connect(self.pump)

    # ----------------------------------------------------------------------------------------------- api
    def offer(self, key: str, show: Callable[[], object], up: Callable[[], bool], priority: int = TOAST,
              hold_s: float | None = None) -> None:
        """Ask to show something unprompted. `show()` returns False when it declines (then it is dropped);
        `up()` says whether it is still on screen; `hold_s` caps how long it counts as on screen."""
        self._seq += 1
        self._waiting[key] = _Offer(priority, self._seq, key, show, up, hold_s)
        if not self._timer.isActive():
            self._timer.start()
        self.pump()

    def cancel(self, key: str) -> None:
        self._waiting.pop(key, None)

    def pending(self) -> list[str]:
        return [o.key for o in sorted(self._waiting.values())]

    def idle(self) -> bool:
        """Nothing unprompted on screen (used by the tests and by anything that must not talk over one)."""
        return not self._up_now(time.monotonic())

    # ----------------------------------------------------------------------------------------------- internals
    def _up_now(self, now: float) -> bool:
        live = []
        for offer, at in self._shown:
            if offer.hold_s is not None and now - at >= offer.hold_s:
                continue  # settled: still visible, no longer asking for attention
            try:
                on = bool(offer.up())
            except RuntimeError:  # its widget is gone (shiboken)
                on = False
            if on:
                live.append((offer, at))
        self._shown = live
        return bool(live)

    def pump(self) -> None:
        now = time.monotonic()
        if self._blocked():
            self._calm_until = now + CALM_MS / 1000  # the quiet time restarts every moment something is in the way
            return
        if self._calm_until is None:  # never blocked since the window showed (the intro is off): calm from now
            self._calm_until = now + CALM_MS / 1000
        if self._up_now(now):
            self._last_up = now
            return
        if not self._waiting:
            if not self._shown:
                self._timer.stop()
            return
        if now < self._calm_until or now - self._last_up < GAP_MS / 1000:
            return
        offer = min(self._waiting.values())
        del self._waiting[offer.key]
        if offer.show() is False:
            return  # it declined (not now): it asks again itself when it is ready
        self._shown.append((offer, now))
        self._last_up = now
