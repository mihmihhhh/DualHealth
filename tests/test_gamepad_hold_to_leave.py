"""Buttons page: L1/R1 taps are tests; a one-second hold of either changes page (owner, 2026-12-13)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from PySide6.QtCore import QObject, Signal

from dualsense_health.ui import gamepad_nav
from dualsense_health.ui.activity import FRONT, activity


class _Hub(QObject):
    state = Signal(object)


class _Window(QObject):
    def __init__(self, page: str, busy: bool = False) -> None:
        super().__init__()
        self.hub = _Hub()
        self.page = page
        self.steps: list[int] = []
        self.pages = [SimpleNamespace(controller_busy=lambda: busy)]

    def current_page_name(self) -> str:
        return self.page

    def step_page(self, delta: int) -> None:
        self.steps.append(delta)
        self.page = "Triggers"


def _state(*buttons: str):
    return SimpleNamespace(buttons=SimpleNamespace(pressed=lambda: list(buttons)), left_x=128, left_y=128)


@pytest.fixture
def clock(monkeypatch, qapp):
    activity().force(FRONT)
    t = [100.0]
    monkeypatch.setattr(gamepad_nav.time, "monotonic", lambda: t[0])
    return t


@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _run(nav, clock, frames):
    for dt, buttons in frames:
        clock[0] += dt
        nav.on_state(_state(*buttons))


def test_tap_r1_on_buttons_page_stays(clock):
    w = _Window("Buttons")
    nav = gamepad_nav.GamepadNav(w)
    _run(nav, clock, [(0, ["r1"]), (0.3, ["r1"]), (0.1, [])])
    assert w.steps == []


def test_hold_r1_moves_on_once(clock):
    w = _Window("Buttons")
    nav = gamepad_nav.GamepadNav(w)
    _run(nav, clock, [(0, ["r1"])] + [(0.25, ["r1"])] * 12 + [(0.1, [])])  # held 3 s
    assert w.steps == [+1]  # one page per hold, and the release on the next page does nothing


def test_hold_l1_goes_back(clock):
    w = _Window("Buttons")
    nav = gamepad_nav.GamepadNav(w)
    _run(nav, clock, [(0, ["l1"]), (0.6, ["l1"]), (0.5, ["l1"])])
    assert w.steps == [-1]


def test_both_shoulders_held_is_a_test_not_a_move(clock):
    w = _Window("Buttons")
    nav = gamepad_nav.GamepadNav(w)
    _run(nav, clock, [(0, ["l1", "r1"]), (0.6, ["l1", "r1"]), (0.6, ["l1", "r1"])])
    assert w.steps == []


def test_running_test_stays_locked(clock):
    w = _Window("Buttons", busy=True)  # e.g. a calibration or the Checkup in progress
    nav = gamepad_nav.GamepadNav(w)
    _run(nav, clock, [(0, ["r1"]), (0.6, ["r1"]), (0.6, ["r1"])])
    assert w.steps == []


def test_other_pages_still_move_on_a_tap(clock):
    w = _Window("Sticks")
    nav = gamepad_nav.GamepadNav(w)
    _run(nav, clock, [(0, ["r1"]), (0.1, [])])
    assert w.steps == [+1]


# ------------------------------------------------------------------------------------------ the visible cue
class _Hint:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def show_hold(self, side, target, progress):
        self.calls.append(("hold", side, target, round(progress, 1)))

    def remind(self, side, target):
        self.calls.append(("remind", side, target))

    def dismiss(self):
        self.calls.append(("dismiss",))


def _with_hint(w):
    w.hold_hint = _Hint()
    w.neighbour = lambda d: "Triggers" if d > 0 else "Sticks"
    return w.hold_hint


def test_a_tap_says_how_to_move_on(clock):
    w = _Window("Buttons")
    hint = _with_hint(w)
    nav = gamepad_nav.GamepadNav(w)
    _run(nav, clock, [(0, ["r1"]), (0.1, ["r1"]), (0.1, [])])
    assert w.steps == [] and hint.calls[-1] == ("remind", "r1", "Triggers")


def test_a_hold_fills_then_moves(clock):
    w = _Window("Buttons")
    hint = _with_hint(w)
    nav = gamepad_nav.GamepadNav(w)
    _run(nav, clock, [(0, ["l1"])] + [(0.25, ["l1"])] * 5)
    holds = [c for c in hint.calls if c[0] == "hold"]
    assert holds and holds[0][2] == "Sticks" and holds[-1][3] < 1.0
    assert ("dismiss",) in hint.calls and w.steps == [-1]
