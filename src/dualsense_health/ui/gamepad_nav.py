"""Use the app with the controller itself (§48).

    L1 / R1          previous / next page
    D-pad, left stick move between buttons (up/down = previous/next; left/right = arrows where they mean something,
                     e.g. the page names or a slider, otherwise previous/next)
    ✕                press the focused button
    ○                back: close a note or a sheet

Only while DualHealth is the app in front (never while you play), and paused whenever a test needs your buttons:
the Buttons page, a running Checkup, a calibration in progress. Keys are sent as ordinary keyboard events, so the
keyboard focus ring and every widget's own keyboard handling are reused as they are.
"""

from __future__ import annotations

import time

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication

REPEAT_DELAY_S = 0.40
REPEAT_EVERY_S = 0.12
STICK_ON = 0.6  # past 60 % of travel the left stick acts like the D-pad
STICK_OFF = 0.35


class GamepadNav(QObject):
    def __init__(self, window) -> None:
        super().__init__(window)
        self.w = window
        self.enabled = True
        self._down: set[str] = set()
        self._next_repeat: dict[str, float] = {}
        window.hub.state.connect(self.on_state)

    # ------------------------------------------------------------------------------------------ gating
    def blocked(self) -> bool:
        from .activity import FRONT, activity

        if not self.enabled or activity().level != FRONT:
            return True
        page = self.w.current_page_name()
        if page == "Buttons":
            return True  # every press there is a test
        for p in self.w.pages:
            busy = getattr(p, "controller_busy", None)
            if callable(busy) and busy():
                return True
        return False

    # ------------------------------------------------------------------------------------------ input
    def _directions(self, s) -> set[str]:
        held: set[str] = set()  # the D-pad already comes in as dpad_up … from buttons.pressed()
        x, y = (s.left_x - 128) / 127.5, (s.left_y - 128) / 127.5
        was = {d for d in ("up", "down", "left", "right") if f"stick_{d}" in self._down}
        for d, v in (("left", -x), ("right", x), ("up", -y), ("down", y)):
            if v >= STICK_ON or (d in was and v >= STICK_OFF):
                held.add(f"stick_{d}")
        return held

    def on_state(self, s) -> None:
        pressed = set(s.buttons.pressed()) | self._directions(s)
        new = pressed - self._down
        now = time.monotonic()
        if self.blocked():
            self._down = pressed  # nothing fires, and nothing fires late when it unblocks
            return
        for name in new:
            self._fire(name)
            self._next_repeat[name] = now + REPEAT_DELAY_S
        for name in pressed & self._down:  # held: repeat moves, never presses
            if self._is_move(name) and now >= self._next_repeat.get(name, now + 1):
                self._fire(name)
                self._next_repeat[name] = now + REPEAT_EVERY_S
        self._down = pressed

    @staticmethod
    def _is_move(name: str) -> bool:
        return name.startswith(("dpad_", "stick_"))

    # ------------------------------------------------------------------------------------------ actions
    def _fire(self, name: str) -> None:
        d = name.split("_", 1)[1] if self._is_move(name) else None
        if name == "l1":
            self.w.step_page(-1)
        elif name == "r1":
            self.w.step_page(+1)
        elif name == "cross":
            self._key(Qt.Key.Key_Space, " ")
        elif name == "circle":
            self.w.on_back()
        elif d in ("up", "down"):
            self._move(forward=d == "down")
        elif d in ("left", "right"):
            key = Qt.Key.Key_Left if d == "left" else Qt.Key.Key_Right
            if not self._key(key, propagate=False):  # nothing uses arrows here: move focus instead
                self._move(forward=d == "right")

    def _move(self, forward: bool) -> None:
        """Next/previous in the window's own Tab order, shown with the keyboard focus ring."""
        self.w.focusNextPrevChild(forward)
        f = QApplication.instance().focusWidget()
        if f is not None:
            f.setFocus(Qt.FocusReason.TabFocusReason if forward else Qt.FocusReason.BacktabFocusReason)

    def _key(self, key: Qt.Key, text: str = "", propagate: bool = True) -> bool:
        """Press and release a key on the focused widget (or the window). True when something accepted it.
        propagate=False asks the focused widget ONLY: every page sits in a scroll area, which accepts Left/Right
        itself even with nothing to scroll, so a propagated arrow always looked "used" and focus never moved."""
        app = QApplication.instance()
        target = app.focusWidget() or self.w
        if target is None:
            return False
        mods = Qt.KeyboardModifier.ShiftModifier if key == Qt.Key.Key_Backtab else Qt.KeyboardModifier.NoModifier
        press = QKeyEvent(QEvent.Type.KeyPress, key, mods, text)
        release = QKeyEvent(QEvent.Type.KeyRelease, key, mods, text)
        if not propagate:
            press.setAccepted(True)  # what Qt does before delivering: widgets that don't use the key ignore() it
            target.event(press)
            target.event(release)
            return press.isAccepted()
        press.setAccepted(False)
        handled = app.sendEvent(target, press)
        app.sendEvent(target, release)
        return bool(handled and press.isAccepted())
