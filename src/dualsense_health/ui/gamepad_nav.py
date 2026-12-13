"""Use the app with the controller itself (§48).

    L1 / R1          previous / next page (on the Buttons page: HOLD L1 / R1 for a second, a tap is a test)
    D-pad            move between buttons (up/down = previous/next; left/right = arrows where they mean something,
                     e.g. the page names or a slider, otherwise previous/next)
    ✕                press the focused button
    ○                back: close a note, a sheet or the page list
    Options          open / close the page list (the dropdown at the top); in it the D-pad moves, ✕ opens a page

Only while DualHealth is the app in front (never while you play), and paused whenever a test needs your buttons:
the Buttons page, a running Checkup, a calibration in progress.

The sticks NEVER navigate (owner, 2026-12-13). Most pages show the sticks live and testing them is the point (Sticks,
Overview, the Checkup), and people rest a thumb on a stick: a stick that also moved the focus walked it onto the
section bar and switched pages under you. The D-pad is the one way to move; nothing else is ambiguous.

Keys are sent as ordinary keyboard events, so the keyboard focus ring and every widget's own keyboard handling
are reused as they are.
"""

from __future__ import annotations

import time

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication

REPEAT_DELAY_S = 0.40
REPEAT_EVERY_S = 0.12
HOLD_TO_LEAVE_S = 1.0  # Buttons page: every tap is a test, so leaving it takes a deliberate hold of L1 or R1


class GamepadNav(QObject):
    def __init__(self, window) -> None:
        super().__init__(window)
        self.w = window
        self.enabled = True
        self._down: set[str] = set()
        self._next_repeat: dict[str, float] = {}
        self._hold_since: float | None = None  # when L1 or R1 (alone) went down on the Buttons page
        self._hold_used = False
        self._hold_side: str | None = None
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
    def on_state(self, s) -> None:
        pressed = set(s.buttons.pressed())  # D-pad comes in as dpad_up …; sticks are never navigation
        new = pressed - self._down
        now = time.monotonic()
        menu = getattr(self.w, "nav", None)
        if menu is not None and hasattr(menu, "is_open") and menu.is_open() and self._front():
            for name in new:  # the open page list takes the controller, on every page (even Buttons)
                self._menu_key(name)
            self._down = pressed
            return
        if self.blocked():
            self._hold_to_leave(pressed, now)
            self._down = pressed  # nothing fires, and nothing fires late when it unblocks
            return
        self._hold_since, self._hold_used = None, False
        for name in new:
            self._fire(name)
            self._next_repeat[name] = now + REPEAT_DELAY_S
        for name in pressed & self._down:  # held: repeat moves, never presses
            if self._is_move(name) and now >= self._next_repeat.get(name, now + 1):
                self._fire(name)
                self._next_repeat[name] = now + REPEAT_EVERY_S
        self._down = pressed

    def _hold_to_leave(self, pressed: set[str], now: float) -> None:
        """Only the Buttons page: a tap of L1/R1 is a test there, but holding one (alone) for HOLD_TO_LEAVE_S moves on,
        so the page never traps you. A running Checkup or calibration stays locked: leaving those is done on screen.
        A soft pill at the bottom centre shows it (window.hold_hint): it fills during the hold, and a quick tap
        leaves "Hold R1 to go to …" for a moment, so the hold is discoverable (owner, 2026-12-13)."""
        shoulders = pressed & {"l1", "r1"}
        if not self._on_buttons_page() or len(shoulders) != 1:
            if self._hold_since is not None and not self._hold_used and self._hold_side and self._on_buttons_page():
                self._cue("remind", self._hold_side)  # let go too early: it was a test tap; say how to move on
            self._hold_since, self._hold_used, self._hold_side = None, False, None
            return
        side = next(iter(shoulders))
        if self._hold_since is None:
            self._hold_since, self._hold_side = now, side
        if self._hold_used:
            return
        progress = (now - self._hold_since) / HOLD_TO_LEAVE_S
        if progress >= 1.0:
            self._hold_used = True  # one page per hold; the release then counts as nothing on the next page
            self._cue("dismiss", side)
            self.w.step_page(-1 if side == "l1" else +1)
        elif progress > 0.12:  # a real hold, not the first frames of a tap: start filling
            self._cue("hold", side, progress)

    def _cue(self, what: str, side: str, progress: float = 0.0) -> None:
        hint = getattr(self.w, "hold_hint", None)
        if hint is None:
            return
        target = self.w.neighbour(-1 if side == "l1" else +1) if hasattr(self.w, "neighbour") else ""
        if what == "hold":
            hint.show_hold(side, target, progress)
        elif what == "remind":
            hint.remind(side, target)
        else:
            hint.dismiss()

    def _on_buttons_page(self) -> bool:
        from .activity import FRONT, activity

        if not self.enabled or activity().level != FRONT or self.w.current_page_name() != "Buttons":
            return False
        return not any(callable(b := getattr(p, "controller_busy", None)) and b() for p in self.w.pages)

    @staticmethod
    def _is_move(name: str) -> bool:
        return name.startswith("dpad_")

    # ------------------------------------------------------------------------------------------ actions
    def _front(self) -> bool:
        from .activity import FRONT, activity

        return self.enabled and activity().level == FRONT

    def _menu_key(self, name: str) -> None:
        panel = self.w.menu_panel
        if name in ("dpad_up", "dpad_down"):
            panel.move_cursor(-1 if name == "dpad_up" else 1)
        elif name == "cross":
            panel.choose(panel.cursor_i)
        elif name in ("circle", "options"):
            panel.close_menu()

    def _fire(self, name: str) -> None:
        d = name.split("_", 1)[1] if self._is_move(name) else None
        if name in ("l1", "r1"):
            self.w.step_page(-1 if name == "l1" else +1)
            if self.w.current_page_name() == "Buttons":  # arrived where L1/R1 are tests: say how to leave
                QTimer.singleShot(450, lambda n=name: self._cue("remind", n) if self._on_buttons_page() else None)
        elif name == "cross":
            self._key(Qt.Key.Key_Space, " ")
        elif name == "circle":
            self.w.on_back()
        elif name == "options" and hasattr(self.w, "menu_panel"):
            self.w.nav.toggle()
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
