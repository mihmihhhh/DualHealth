"""The window's side of the background translator (§99): it asks the tracker and reads what it says, never plugs a
second pad in beside the tracker's, and hands its own over when it is the one holding it and the person closes it.
The tracker is a fake here (tests/test_translator_background.py has the real one)."""

from __future__ import annotations

import time

import pytest

pytest.importorskip("PySide6")

from dualsense_health.monitor import settings  # noqa: E402
from dualsense_health.translator import app as app_mod  # noqa: E402
from dualsense_health.translator import hidhide, notice, shared, vigem  # noqa: E402
from dualsense_health.translator.app import AppTranslator  # noqa: E402
from tests.test_hidhide import ME, USB, FakeHidHide  # noqa: E402
from tests.test_translator_background import Pads  # noqa: E402
from tests.test_translator_traps import _qt_hub  # noqa: E402


class FakeLink:
    """The tracker as the window sees it: `tracker` is what it last said (None = nothing, or gone)."""

    def __init__(self):
        self.can_start, self.ensured, self.tracker = True, 0, None
        self.on_state = None  # fn() -> dict|None, to script a tracker that answers by what the window did

    def ensure(self):
        self.ensured += 1
        return self.can_start

    def state(self):
        return self.on_state() if self.on_state is not None else self.tracker


RUNNING = {"running": True, "kind": notice.XBOX, "player": 1, "error": "", "hidden": False, "pending": [],
           "hide_error": "", "handover": False}


@pytest.fixture(autouse=True)
def world(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(notice, "background_supported", lambda: True)  # pretend Windows
    monkeypatch.setattr(vigem, "driver_installed", lambda: True)
    notice.accept()
    return tmp_path


@pytest.fixture
def tr(world):
    pads, link, drv = Pads(), FakeLink(), FakeHidHide()
    hub = _qt_hub()
    sent = []
    hub.send = lambda s: (sent.append(s), setattr(hub, "output", s))[1]
    t = AppTranslator(hub, pad_factory=pads, cloak=hidhide.Cloak(driver=drv, data=world, image=ME),
                      device_ids=lambda: [USB], link=link)
    t.pads, t.link, t.drv, t.sent = pads, link, drv, sent
    yield t
    t._poll.stop()
    t.engine.stop()
    shared.local_release()


def test_switching_on_asks_the_tracker_and_plugs_nothing_in_here(tr):
    tr.link.tracker = RUNNING
    ok, _words = tr.set_enabled(True)
    assert ok and tr.link.ensured == 1 and not tr.pads.made  # one pad exists, and it is the tracker's
    assert settings.load()[notice.SETTING] is True and tr.running and not shared.local_active()
    tr._poll_tracker()
    assert tr._remote["player"] == 1 and tr.status()[0] in ("running", "unsupported")


def test_opening_the_window_while_the_tracker_translates_changes_nothing(tr):
    """Item 18 step 3: a game is reading; the window opens. No new pad, no change to the tracker's."""
    settings.save(notice.SETTING, True)
    tr.link.tracker = RUNNING
    tr.resume()
    tr._poll_tracker()
    assert not tr.pads.made and tr.running and not tr.drv.black and not tr.drv.white


def test_closing_the_window_leaves_the_trackers_pad_alone(tr):
    tr.link.tracker = RUNNING
    tr.set_enabled(True)
    assert tr.close_needs_asking() is False  # nothing is lost, so nothing to ask
    tr.shutdown()
    assert settings.load()[notice.SETTING] is True and not tr.pads.made  # still on: the tracker carries on
    assert tr.drv.opened == 0  # the window didn't touch HidHide either


def test_turning_it_off_from_the_window_waits_for_the_pad_then_takes_the_light_back(tr):
    tr.link.tracker = RUNNING
    tr.set_enabled(True)
    tr._poll_tracker()
    tr.set_enabled(False)
    assert settings.load()[notice.SETTING] is False and not tr.running
    tr._poll_tracker()  # the tracker still has its pad for a moment
    assert tr._poll.isActive() and not tr.sent
    tr.link.tracker = None  # it unplugged and withdrew its state
    tr._poll_tracker()
    assert not tr._poll.isActive() and tr.sent  # the window's own light and rumble go back to the DualSense


def test_switching_kind_is_the_trackers_job(tr):
    tr.link.tracker = RUNNING
    tr.set_enabled(True)
    ok, _ = tr.set_kind(notice.PLAYSTATION)
    assert ok and settings.load()[notice.KIND_SETTING] == notice.PLAYSTATION and not tr.pads.made
    assert tr.engine.kind == "ds4" and tr.running


def test_the_trackers_error_is_shown_not_hidden(tr):
    tr.link.tracker = {**RUNNING, "running": False, "error": "Needs the ViGEmBus driver"}
    tr.set_enabled(True)
    tr._poll_tracker()
    assert tr.status() == ("error", "Needs the ViGEmBus driver")


def test_hiding_is_read_from_the_tracker(tr):
    settings.save(notice.HIDE_SETTING, True)
    tr.link.tracker = RUNNING
    tr.set_enabled(True)
    tr._poll_tracker()
    assert tr.hide_status()[0] in ("waiting", "not_installed")
    tr._remote = {**RUNNING, "hidden": True}
    tr._cloak.hidden = [USB]  # (the window's hide_status needs HidHide present to say more than "not installed")
    assert tr.hide_status()[0] == "hidden"
    tr._remote = {**RUNNING, "hidden": True, "pending": [USB]}
    assert tr.hide_status()[0] == "replug"
    tr._remote = {**RUNNING, "hide_error": "boom"}
    assert tr.hide_status() == ("error", "boom")


# ------------------------------------------------------------------------------------------------- no tracker
def test_without_a_tracker_the_window_runs_the_pad_itself(tr):
    tr.link.can_start = False
    ok, _ = tr.set_enabled(True)
    assert ok and len(tr.pads.made) == 1 and tr.engine.running and shared.local_active()
    assert tr.close_needs_asking() and tr.can_keep_running()
    tr.shutdown()
    assert tr.pads.open == 0 and not shared.local_active()  # its own pad goes with it, and the lock


def test_a_tracker_that_never_answers_is_replaced_by_the_window(tr, monkeypatch):
    monkeypatch.setattr(app_mod, "TRACKER_WAIT_S", 0.15)
    monkeypatch.setattr(app_mod, "RESTART_AFTER_S", 0.05)
    tr.set_enabled(True)  # the tracker was started but says nothing
    assert not tr.pads.made
    end = time.monotonic() + 1
    while not tr.pads.made and time.monotonic() < end:
        tr._poll_tracker()
        time.sleep(0.02)
    assert len(tr.pads.made) == 1 and tr.link.ensured == 2  # asked again once, then carried it itself
    assert tr.engine.running and shared.local_active() and tr.pads.most == 1


# ------------------------------------------------------------------------------------------------- keep running
def local_with_hiding(tr):
    settings.save(notice.HIDE_SETTING, True)
    tr.link.can_start = False
    tr.set_enabled(True)
    assert tr.engine.running and tr.drv.black == [USB]  # the window's pad is up and the DualSense is hidden
    tr.link.can_start = True


def test_keep_running_hands_the_pad_over_the_tracker_first_the_window_second(tr):
    local_with_hiding(tr)
    events = []

    def tracker_says():
        if shared.handover_pending():  # it plugs its own pad in once asked, and says so
            if not events:
                events.append(("tracker pad up", tr.pads.open))
            return {**RUNNING, "handover": True}
        return None

    tr.link.on_state = tracker_says
    assert tr.keep_running_after_close() is True
    assert events == [("tracker pad up", 1)]  # the window's pad was still there when the tracker's came up
    assert tr.pads.open == 0 and not tr.drv.black and ME not in tr.drv.white  # then its pad and its hiding went
    assert not shared.local_active() and not shared.handover_pending()  # the tracker is free to hide again
    assert settings.load()[notice.SETTING] is True


def test_keep_running_that_times_out_keeps_the_window_and_the_pad(tr, monkeypatch):
    monkeypatch.setattr(app_mod, "HANDOVER_WAIT_S", 0.2)
    # The wait only lets Qt breathe while it listens; here nothing is waiting for an event, and a real processEvents()
    # in a long run delivers events to objects earlier tests left behind (an access violation on Windows, in
    # QApplication.processEvents, only after other files ran). It is not run here.
    monkeypatch.setattr(AppTranslator, "_pump_events", staticmethod(lambda: None))
    local_with_hiding(tr)
    assert tr.keep_running_after_close() is False  # the tracker said nothing: do not close
    assert tr.engine.running and tr.pads.open == 1 and tr.drv.black == [USB]
    assert not shared.handover_pending() and shared.local_active()
    assert "didn't take over" in tr.error


def test_keep_running_with_no_tracker_says_so_and_stays(tr):
    tr.link.can_start = False
    tr.set_enabled(True)
    assert tr.keep_running_after_close() is False and tr.engine.running
    assert "Couldn't start" in tr.error and not shared.handover_pending()


def test_close_anyway_turns_it_off_on_windows_and_leaves_it_on_elsewhere(tr, monkeypatch):
    tr.link.can_start = False
    tr.set_enabled(True)
    tr.close_anyway()
    assert settings.load()[notice.SETTING] is False and tr.pads.open == 0  # or the tracker would carry on at once
    monkeypatch.setattr(notice, "background_supported", lambda: False)
    settings.save(notice.SETTING, True)
    tr.close_anyway()  # a Mac keeps the old behaviour: the setting stays, it comes back next time
    assert settings.load()[notice.SETTING] is True


def test_off_windows_nothing_here_ever_looks_for_a_tracker(world, monkeypatch):
    monkeypatch.setattr(notice, "background_supported", lambda: False)
    t = AppTranslator(_qt_hub(), pad_factory=Pads(), cloak=hidhide.Cloak(driver=FakeHidHide(), data=world, image=ME))
    assert t._link is None and not t.can_keep_running()
    t.set_enabled(True)
    assert t.engine.running and t._mode == "local" and t.close_needs_asking()
    t.shutdown()
    t.engine.stop()
