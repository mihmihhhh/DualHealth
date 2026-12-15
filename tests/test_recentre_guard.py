"""The automatic re-centre (after a range calibration, and Quick fine-tune) on the owner's PC (§81): thumbs still
moving went into the "rest" average, a large wrong correction was written (centres moved by up to 700) and the step
then waited forever. These recreate it."""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")

SAVED = {"LL": 554, "LT": 663, "RL": 558, "RT": 674, "LR": 3489, "LB": 3475, "RR": 3473, "RB": 3439,
         "LX": 1996, "LY": 2076, "RX": 2004, "RY": 2085}


class Pad:
    def __init__(self):
        self.values = dict(SAVED)
        self.writes = []

    def read_calibration_values(self):
        return dict(self.values)

    def write_calibration_values(self, v):
        self.writes.append(dict(v))
        self.values = dict(v)


@pytest.fixture
def runner(monkeypatch):
    from PySide6.QtCore import QObject, Signal
    from PySide6.QtWidgets import QApplication

    from dualsense_health.ui.pages import fine_centre

    _app = QApplication.instance() or QApplication([])

    class Hub(QObject):
        disconnected = Signal(str)

        def __init__(self):
            super().__init__()
            self.ds = Pad()

        def add_listener(self, fn):
            pass

        def remove_listener(self, fn):
            pass

    hub = Hub()
    r = fine_centre.FineCentreRunner(hub)
    done = []
    r.finished.connect(lambda *a: done.append(a))
    yield SimpleNamespace(r=r, pad=hub.ds, done=done, mod=fine_centre)
    r._timer.stop()


def feed(r, samples):
    for lx, ly, rx, ry in samples:
        r._feed(SimpleNamespace(left_x=lx, left_y=ly, right_x=rx, right_y=ry), 0)


def test_a_thumb_leaving_during_the_measurement_is_never_averaged_in(runner):
    r, pad = runner.r, runner.pad
    r.start()
    r._timer.stop()
    moving = [(128 + (i % 60) - 30, 128 + (i % 50) - 25, 160 - i % 40, 93 + i % 40) for i in range(300)]
    feed(r, moving + [(128, 128, 128, 128)] * 100)  # still only for the last quarter (the old check's window)
    r._tick()
    assert pad.writes == [], "the old code wrote a correction from this (it averaged the moving part in)"
    feed(r, [(128, 129, 130, 128)] * 400)  # now truly at rest, a little off
    r._tick()
    assert len(pad.writes) == 1
    moved = {k: pad.writes[0][k] - SAVED[k] for k in ("LX", "LY", "RX", "RY")}
    assert all(abs(v) < 60 for v in moved.values()), moved  # a fine-tune nudge, not hundreds


def test_a_stick_held_off_centre_is_not_corrected(runner):
    r, pad = runner.r, runner.pad
    r.start()
    r._timer.stop()
    feed(r, [(128, 128, 148, 128)] * 400)  # steady, 20 off: a resting thumb (the old limit was 25)
    r._tick()
    assert pad.writes == []


def test_it_gives_up_and_puts_the_starting_values_back(runner, monkeypatch):
    r, pad, done, mod = runner.r, runner.pad, runner.done, runner.mod
    r.start()
    r._timer.stop()
    feed(r, [(128, 128, 131, 128)] * 400)
    r._tick()  # one good pass is written…
    assert len(pad.writes) == 1 and pad.values != SAVED
    feed(r, [(128, 128, 170, 93)] * 400)  # …then the sticks never rest near the centre again
    monkeypatch.setattr(mod, "GIVE_UP_S", 0.05)
    time.sleep(0.1)
    r._tick()
    assert pad.values == SAVED, "the values it started from are back"
    assert done and done[-1][0] is False and done[-1][1] == {} and not r._active


def test_nothing_is_written_back_when_nothing_changed(runner, monkeypatch):
    r, pad, mod = runner.r, runner.pad, runner.mod
    r.start()
    r._timer.stop()
    monkeypatch.setattr(mod, "GIVE_UP_S", 0.0)
    time.sleep(0.05)  # Windows' monotonic clock ticks every ~16 ms
    r._tick()
    assert pad.writes == [] and runner.done[-1][0] is False


def test_the_range_card_says_when_the_recentre_was_skipped(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    from dualsense_health.sim.driver import AppDriver
    from dualsense_health.ui.pages.range_card import RECENTRE_SKIPPED, RangeCard

    d = AppDriver("healthy")
    try:
        d.page("Sticks")
        card = d.window.findChildren(RangeCard)[0]
        card._recentred(False, {}, {}, dict(SAVED))
        assert card.step.text().startswith(RECENTRE_SKIPPED) and card._stage == "measure_after"
        card.timer.stop()
    finally:
        d.close()


def test_quick_fine_tune_shows_the_give_up_message(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    from dualsense_health.sim.driver import AppDriver
    from dualsense_health.ui.pages.calibrate_card import CalibrateCard
    from dualsense_health.ui.pages.fine_centre import GAVE_UP_TEXT

    d = AppDriver("healthy")
    try:
        d.page("Sticks")
        card = d.window.findChildren(CalibrateCard)[0]
        card._fine.status.emit(GAVE_UP_TEXT)
        card._fine.finished.emit(False, {}, {}, dict(SAVED))
        assert card.step.text() == GAVE_UP_TEXT and card.go.isEnabled()
    finally:
        d.close()
