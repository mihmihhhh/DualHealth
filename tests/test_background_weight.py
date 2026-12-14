"""Light while someone plays (2026-12-14, §93): the Overview's ring slows down behind another app, and on Windows a
full-screen game in front counts as nobody looking (Windows, unlike macOS, never says a window is covered)."""

from __future__ import annotations

import sys

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from dualsense_health.ui import activity as act  # noqa: E402


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


class _App:
    def __init__(self, state):
        self.state = state

    def applicationState(self):  # noqa: N802
        return self.state

    def instance(self):
        return self


def _shown(app) -> QWidget:
    w = QWidget()
    w.resize(200, 100)
    w.show()
    app.processEvents()
    return w


def test_a_fullscreen_game_in_front_means_nobody_is_looking(app, monkeypatch):
    from PySide6.QtCore import Qt

    w = _shown(app)
    a = act.Activity()
    a._window = w
    monkeypatch.setattr(act, "QApplication", _App(Qt.ApplicationState.ApplicationInactive))
    monkeypatch.setattr(act, "covered_by_fullscreen", lambda _w: True)
    assert a.compute() == act.AWAY
    monkeypatch.setattr(act, "covered_by_fullscreen", lambda _w: False)
    assert a.compute() == act.BEHIND  # a game in a window, or on another screen: still in view
    monkeypatch.setattr(act, "QApplication", _App(Qt.ApplicationState.ApplicationActive))
    monkeypatch.setattr(act, "covered_by_fullscreen", lambda _w: True)
    assert a.compute() == act.FRONT  # we're the active app: nothing covers us
    w.close()


def test_the_cover_check_only_runs_on_windows_while_behind(app, monkeypatch):
    from PySide6.QtCore import Qt

    w = _shown(app)
    a = act.Activity()
    a._window = w
    monkeypatch.setattr(act, "covered_by_fullscreen", lambda _w: False)
    monkeypatch.setattr(act, "QApplication", _App(Qt.ApplicationState.ApplicationInactive))
    monkeypatch.setattr(sys, "platform", "win32")
    a._update()
    assert a._cover.isActive()
    monkeypatch.setattr(act, "QApplication", _App(Qt.ApplicationState.ApplicationActive))
    a._update()
    assert not a._cover.isActive()  # in front again: no polling
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(act, "QApplication", _App(Qt.ApplicationState.ApplicationInactive))
    a._update()
    assert not a._cover.isActive()  # the Mac reports covered windows itself
    w.close()


def test_the_cover_guess_never_raises_and_is_off_on_a_mac(app, monkeypatch):
    w = _shown(app)
    assert act.covered_by_fullscreen(w) in (True, False)  # offscreen/real: whatever it is, no exception
    monkeypatch.setattr(sys, "platform", "darwin")
    assert act.covered_by_fullscreen(w) is False
    w.close()


def test_the_overview_ring_slows_down_behind_another_app(app):
    from dualsense_health.ui.widgets.glyphs import OrbitView

    v = OrbitView()
    v.show()
    app.processEvents()
    v._on_level(act.BEHIND)
    assert v._timer.isActive() and v._timer.interval() == 66
    v._on_level(act.FRONT)
    assert v._timer.interval() == 16
    v._on_level(act.AWAY)
    assert not v._timer.isActive()
    v.close()


def test_the_ui_clock_rests_while_nobody_is_looking(app):
    """Minimised: the few ticks a second use Windows' ordinary timer, so the CPU can sleep; back in front it is
    precise again (smooth 60 fps). Recording a measurement keeps full rate and precision."""
    from PySide6.QtCore import Qt

    from dualsense_health.ui.hub import AWAY_HZ, UI_HZ, ControllerHub

    h = ControllerHub.__new__(ControllerHub)
    from PySide6.QtCore import QObject, QTimer

    QObject.__init__(h)
    h._timer = QTimer(h)
    h._timer.setTimerType(Qt.TimerType.PreciseTimer)
    h._recording = False
    h._timer.start(1000 // UI_HZ)
    h.set_background_level(act.AWAY)
    assert h._timer.timerType() == Qt.TimerType.CoarseTimer and h._timer.interval() == 1000 // AWAY_HZ
    assert h._timer.isActive()
    h.set_background_level(act.FRONT)
    assert h._timer.timerType() == Qt.TimerType.PreciseTimer and h._timer.interval() == 1000 // UI_HZ
    h.set_background_level(act.AWAY)
    h._recording = True
    h._retime()
    assert h._timer.timerType() == Qt.TimerType.PreciseTimer and h._timer.interval() == 1000 // UI_HZ
    h._timer.stop()


def test_nothing_fades_in_while_nobody_is_looking(app):
    """powercfg /energy caught it: the Overview's signal chip re-faded every few seconds while minimised, and each
    animation made Windows hold a 1 ms clock. Away: no animation, the widget is simply fully shown."""
    from dualsense_health.ui.design import fade_in

    w = QWidget()
    a = act.activity()
    try:
        a.force(act.AWAY)
        fade_in(w)
        assert w.graphicsEffect() is None
        a.force(act.FRONT)
        fade_in(w)
        assert w.graphicsEffect() is not None  # in front: the fade still plays
    finally:
        a.force(act.FRONT)
