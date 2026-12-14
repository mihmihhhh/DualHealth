"""The macOS optimising pass (§95): AWAY on every way a Mac window can be out of sight, polling timers that rest while
nobody is looking, the 3D view following activity() (throttle behind, pause away, release after minutes), and the App
Nap hold that lasts only while a controller is being read. The reader itself is never touched."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from types import SimpleNamespace  # noqa: E402

from PySide6.QtCore import QObject, Qt, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from dualsense_health import appnap  # noqa: E402
from dualsense_health.ui import activity as act  # noqa: E402


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


class _Handle:
    def __init__(self, exposed: bool) -> None:
        self.exposed = exposed

    def isExposed(self) -> bool:  # noqa: N802
        return self.exposed


class _Window:
    """What activity.compute() reads from the main window, with the Mac's answers for each situation."""

    def __init__(self, *, minimised=False, visible=True, exposed=True) -> None:
        self.minimised, self.visible, self.handle = minimised, visible, _Handle(exposed)

    def windowHandle(self):  # noqa: N802
        return self.handle

    def windowState(self):  # noqa: N802
        return Qt.WindowState.WindowMinimized if self.minimised else Qt.WindowState.WindowNoState

    def isVisible(self) -> bool:  # noqa: N802
        return self.visible


class _App:
    def __init__(self, state) -> None:
        self.state = state

    def applicationState(self):  # noqa: N802
        return self.state

    def instance(self):
        return self


@pytest.mark.parametrize(
    "window, expect",
    [
        (dict(minimised=True, exposed=False), act.AWAY),  # the Dock
        (dict(visible=False, exposed=False), act.AWAY),  # hidden
        (dict(exposed=False), act.AWAY),  # macOS says "occluded": covered, another Space, a full-screen app's Space
        (dict(), act.BEHIND),  # visible and exposed, another app active
    ],
)
def test_every_way_of_being_out_of_sight_is_away_on_a_mac(app, monkeypatch, window, expect):
    import sys

    monkeypatch.setattr(sys, "platform", "darwin")
    a = act.Activity()
    monkeypatch.setattr(act, "QApplication", _App(Qt.ApplicationState.ApplicationInactive))
    a._window = _Window(**window)
    assert a.compute() == expect


def test_in_front_is_front_even_when_the_window_state_is_stale(app, monkeypatch):
    import sys

    monkeypatch.setattr(sys, "platform", "darwin")
    a = act.Activity()
    monkeypatch.setattr(act, "QApplication", _App(Qt.ApplicationState.ApplicationActive))
    a._window = _Window()
    assert a.compute() == act.FRONT


def test_a_polling_timer_rests_while_away_and_catches_up_on_return(app):
    a = act.Activity()
    t = QTimer(interval=200)
    fired = []
    t.timeout.connect(lambda: fired.append(1))
    t.start()
    a.park_while_away(t)
    a.force(act.BEHIND)
    assert t.isActive(), "behind another app the UI is still seen: the poll goes on"
    a.force(act.AWAY)
    assert not t.isActive(), "away: nobody to update the UI for, no wake-ups"
    a.force(act.FRONT)
    assert t.isActive() and t.interval() == 200
    app.processEvents()
    QTimer.singleShot(50, lambda: None)
    for _ in range(5):
        app.processEvents()
    assert fired, "it fires once straight away, so the UI is current when the window comes back"
    t.stop()


def test_a_timer_that_was_stopped_stays_stopped_and_unless_keeps_it_running(app):
    a = act.Activity()
    idle, busy = QTimer(interval=100), QTimer(interval=100)
    busy.start()
    a.park_while_away(idle)
    a.park_while_away(busy, unless=lambda: True)  # e.g. a light cue is following a test
    a.force(act.AWAY)
    assert not idle.isActive() and busy.isActive()
    a.force(act.FRONT)
    assert not idle.isActive(), "a timer that was not running is not started by the return"
    busy.stop()


def test_a_timer_parked_while_already_away_stops_at_once(app):
    a = act.Activity()
    a.force(act.AWAY)
    t = QTimer(interval=100)
    t.start()
    a.park_while_away(t)
    assert not t.isActive()
    a.force(act.FRONT)
    assert t.isActive()
    t.stop()


def test_a_deleted_timer_is_forgotten(app):
    a = act.Activity()
    owner = QObject()
    t = QTimer(owner)
    a.park_while_away(t)
    del t
    owner.deleteLater()
    QApplication.sendPostedEvents(None, 0)
    a.force(act.AWAY)  # must not raise on the dead timer
    a.force(act.FRONT)


def test_the_overview_presence_poll_rests_while_away(app):
    from dualsense_health.ui import ambient

    stage = ambient.AmbientStage()
    a = act.activity()
    try:
        assert stage._watch.isActive()
        a.force(act.AWAY)
        assert not stage._watch.isActive() and not stage._timer.isActive()
        a.force(act.FRONT)
        assert stage._watch.isActive()
    finally:
        a.force(act.FRONT)
        stage.deleteLater()


# ------------------------------------------------------------------------------------------------ the 3D view
class _Fake3D:
    """DualSenseView3D's activity logic without a web engine: its real methods on a stand-in that records commands."""

    BEHIND_FPS = 20

    def __init__(self, *, visible=True, ready=True) -> None:
        from dualsense_health.ui.view3d import widget as w

        self.cmds: list[tuple] = []
        self._paused = self._away = self._throttled = self._discarded = False
        self._reloading = False
        self._settings: dict = {}
        self.is_ready = ready
        self.visible = visible
        self._discard_timer = QTimer(singleShot=True, interval=w.DISCARD_AFTER_MS)
        self.lifecycle: list = []
        self.restored = 0
        for name in ("set_activity", "_apply_fps_cap", "_discard", "set_paused"):
            setattr(self, name, getattr(w.DualSenseView3D, name).__get__(self))
        self._last_json = None
        self._bridge = SimpleNamespace(state=SimpleNamespace(emit=lambda s: None))
        self._log = lambda m: None

    def _cmd(self, cmd, remember=True, **kw):
        self.cmds.append((cmd, remember, kw))

    def isVisible(self):  # noqa: N802
        return self.visible

    def _minimised(self):
        return False

    def _restore(self):
        self.restored += 1
        self._discarded = False

    def page(self):
        return SimpleNamespace(setLifecycleState=lambda s: self.lifecycle.append(s))


def test_the_3d_view_draws_slower_behind_another_app_and_stops_when_away(app):
    pytest.importorskip("PySide6.QtWebEngineWidgets")
    from dualsense_health.ui.view3d import widget as w

    v = _Fake3D()
    v.set_activity("behind")
    assert ("maxFps", False, {"fps": w.BEHIND_FPS}) in v.cmds, "a lower cap, not remembered as the user's setting"
    assert ("calm", False, {"on": True}) in v.cmds, "the wave lines hold (a compositor animation cannot be capped)"
    assert not v._paused, "behind another app the view stays alive (a second screen still shows the controller)"
    v.set_activity("away")
    assert v._paused and ("paused", False, {"on": True}) in v.cmds
    v.set_activity("front")
    assert not v._paused
    assert ("maxFps", False, {"fps": 60}) in v.cmds, "back to the cap the app asked for"
    assert [c for c in v.cmds if c[0] == "calm"][-1] == ("calm", False, {"on": False})


def test_the_users_frame_cap_comes_back_after_behind(app):
    pytest.importorskip("PySide6.QtWebEngineWidgets")
    v = _Fake3D()
    v._settings["maxFps"] = {"fps": 30}
    v.set_activity("behind")
    v.set_activity("front")
    assert [c for c in v.cmds if c[0] == "maxFps"][-1] == ("maxFps", False, {"fps": 30})


def test_the_3d_view_is_released_after_minutes_away_and_comes_back_with_the_window(app):
    pytest.importorskip("PySide6.QtWebEngineWidgets")
    from PySide6.QtWebEngineCore import QWebEnginePage

    from dualsense_health.ui.view3d import widget as w

    v = _Fake3D()
    v.set_activity("away")
    assert v._discard_timer.isActive() and v._discard_timer.interval() == w.DISCARD_AFTER_MS == 5 * 60 * 1000
    v._discard()  # the timer's moment
    assert v._discarded and not v.is_ready
    assert v.lifecycle == [QWebEnginePage.LifecycleState.Discarded]
    v.set_activity("front")
    assert v.restored == 1 and not v._discard_timer.isActive()


def test_a_short_time_away_never_releases_the_view(app):
    pytest.importorskip("PySide6.QtWebEngineWidgets")
    v = _Fake3D()
    v.set_activity("away")
    v.set_activity("front")  # back before the timer
    assert not v._discard_timer.isActive()
    v._discard()  # a stale timer event does nothing when we are not away any more
    assert not v._discarded and v.lifecycle == []


def test_a_hidden_discarded_view_waits_to_be_shown_before_it_reloads(app):
    pytest.importorskip("PySide6.QtWebEngineWidgets")
    v = _Fake3D(visible=False)
    v.set_activity("away")
    v._discard()
    v.set_activity("front")
    assert v._discarded and v.restored == 0, "on another page: no reload nobody is waiting for"


# ------------------------------------------------------------------------------------------------ App Nap
@pytest.fixture
def nap(monkeypatch):
    import sys

    calls = []
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(appnap, "_token", None)
    monkeypatch.setattr(appnap, "_begin", lambda reason: calls.append(("begin", reason)) or object())
    monkeypatch.setattr(appnap, "_end", lambda token: calls.append(("end", token)))
    return calls


def test_app_nap_is_held_once_and_released(nap):
    assert appnap.hold() and appnap.held()
    assert appnap.hold()  # a second hold is the same hold
    assert [c[0] for c in nap] == ["begin"]
    appnap.release()
    appnap.release()
    assert not appnap.held() and [c[0] for c in nap] == ["begin", "end"]


def test_app_nap_hold_is_a_no_op_elsewhere_and_never_raises(monkeypatch):
    import sys

    monkeypatch.setattr(appnap, "_token", None)
    monkeypatch.setattr(sys, "platform", "win32")
    assert appnap.hold() is False and not appnap.held()
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(appnap, "_begin", lambda reason: (_ for _ in ()).throw(RuntimeError("no PyObjC")))
    assert appnap.hold() is False and not appnap.held()


def test_the_options_allow_idle_sleep_and_are_not_latency_critical():
    """User initiated (no App Nap) but the Mac may still sleep, and timers stay coalescable."""
    pytest.importorskip("Foundation")
    import Foundation

    opts = appnap._options()
    assert opts & Foundation.NSActivityUserInitiated == opts
    assert not opts & Foundation.NSActivityIdleSystemSleepDisabled
    assert not opts & Foundation.NSActivityLatencyCritical


def test_the_hub_holds_app_nap_only_while_a_controller_is_connected(app, nap):
    from dualsense_health.ui.hub import ControllerHub

    hub = ControllerHub(simulate="healthy")
    try:
        assert not appnap.held(), "no controller yet: macOS may nap the idle app"
        hub._try_connect()
        assert hub.reader is not None and appnap.held()
        hub._drop("test")
        assert not appnap.held(), "unplugged: released"
        hub._try_connect()
        assert appnap.held()
    finally:
        hub.shutdown()
    assert not appnap.held()
