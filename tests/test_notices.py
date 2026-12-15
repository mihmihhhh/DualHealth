"""In-app health notices: the noise rules (notify once, again only when worse), the one-line headline, and the bar in
the real window (simulated controller, offscreen)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from dualsense_health.health import notices
from dualsense_health.health.analysis import BatteryReport, EventItem, Finding, StickReport, Summary

CID = "AA:BB:CC:DD:EE:FF"
DAY = 86400.0
NOW = 1_800_000_000.0


@pytest.fixture(autouse=True)
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    return tmp_path


def summary(*findings: Finding, events=(), trend="worse", thin=False) -> Summary:
    s = Summary(CID, "EEFF", "30d", NOW - 30 * DAY, NOW)
    s.empty, s.thin, s.minutes = False, thin, 5000
    s.findings = list(findings)
    s.sticks = [StickReport("right", "Right stick", level="watch", trend=trend, current=4.6)]
    s.events = list(events)
    s.battery = BatteryReport(baseline_h=8.0, recent_h=6.6)
    return s


DRIFT = Finding("right", "watch", "Right stick drifting more over 4 weeks", "Rest position 1.8% → 4.6% off centre.")
PHANTOM = Finding("phantom", "bad",
                  "2 phantom presses of Circle while the controller lay still, 4 more on other inputs")
GOOD = Finding("left", "good", "Left stick: steady")


def test_nothing_while_data_is_thin_or_all_good():
    assert notices.candidates(summary(DRIFT, PHANTOM, thin=True)) == []
    assert notices.candidates(summary(GOOD, Finding("data", "info", "Not enough data yet"))) == []


def test_titles_are_short_headlines():
    found = notices.candidates(summary(
        DRIFT, PHANTOM, Finding("buttons", "watch", "Cross: 28 bounces in 4208 presses"),
        Finding("stuck", "watch", "R2 held down for 4 min while idle"),
        Finding("battery", "watch", "Battery lasts about 6.6 h, 82% of when tracking began"),
        events=[EventItem(NOW - 60, "phantom", "", "")]))
    titles = {n.key: n.title for n in found}
    assert titles == {"right": "Right stick drift is getting worse", "phantom": "Circle pressed itself 2 times",
                      "button:Cross": "Cross button is bouncing", "stuck": "R2 stayed down for 4 min",
                      "battery": "Battery now lasts 6.6 h, down from 8.0 h"}
    assert all(len(t) <= notices.MAX_TITLE for t in titles.values())


def test_a_single_spike_is_not_news_but_many_are():
    assert notices.candidates(summary(Finding("spike", "watch", "1 stick spike"))) == []
    assert [n.key for n in notices.candidates(summary(Finding("spike", "bad", "6 stick spikes")))] == ["spike"]


def test_notify_once_then_only_when_worse():
    found = notices.candidates(summary(DRIFT, PHANTOM, events=[EventItem(NOW - 60, "phantom", "", "")]))
    first = notices.pending(CID, found, NOW)
    assert [n.key for n in first] == ["phantom", "right"]  # most serious first
    notices.acknowledge(CID, first, NOW)
    assert notices.pending(CID, found, NOW + 60) == []  # the same news never shows twice
    worse = notices.candidates(summary(Finding("right", "bad", DRIFT.text), PHANTOM,
                                       events=[EventItem(NOW - 60, "phantom", "", "")]))
    assert [n.key for n in notices.pending(CID, worse, NOW + 120)] == ["right"]  # watch → bad is news


def test_new_events_come_back_at_most_once_a_day():
    old = notices.candidates(summary(PHANTOM, events=[EventItem(NOW - 60, "phantom", "", "")]))
    notices.acknowledge(CID, notices.pending(CID, old, NOW), NOW)
    new = notices.candidates(summary(PHANTOM, events=[EventItem(NOW + 3600, "phantom", "", "")]))
    assert notices.pending(CID, new, NOW + 2 * 3600) == []  # a new phantom an hour later: wait
    assert [n.key for n in notices.pending(CID, new, NOW + DAY + 1)] == ["phantom"]


def test_headline_is_one_line():
    found = notices.candidates(summary(DRIFT, PHANTOM))
    assert notices.headline([]) is None
    text, level = notices.headline(notices.pending(CID, found, NOW))
    assert text == "Circle pressed itself 2 times  ·  1 more" and level == "bad"


def test_corrupt_state_file_means_nothing_seen(data):
    (data / "notices.json").write_text("{not json")
    assert len(notices.pending(CID, notices.candidates(summary(DRIFT)), NOW)) == 1
    (data / "notices.json").write_text(json.dumps([1, 2]))
    assert len(notices.pending(CID, notices.candidates(summary(DRIFT)), NOW)) == 1


# ---------------------------------------------------------------------------------------------- in the window
pytest.importorskip("PySide6")


@pytest.fixture
def window(data, monkeypatch):
    sys.path.insert(0, str(Path(__file__).parents[1] / "tools"))
    from seed_history import seed

    from dualsense_health.sim.driver import AppDriver
    from dualsense_health.ui import notice as notice_mod

    seed(data / "history.sqlite", "00:00:5E:00:53:01", 30)  # the simulator's MAC: a month with a drifting stick
    monkeypatch.setattr(notice_mod, "FIRST_CHECK_MS", 200)
    from dualsense_health.ui import popups

    monkeypatch.setattr(popups, "CALM_MS", 0)  # the calm moment before a pop-up has its own tests (test_popups.py)
    monkeypatch.setattr(popups, "GAP_MS", 0)
    made = []

    def make():
        d = AppDriver("healthy")
        made.append(d)
        return d

    yield make
    for d in made:
        d.close()


def wait(d, cond, seconds=8.0):
    import time

    end = time.monotonic() + seconds
    while time.monotonic() < end and not cond():
        d.pump(0.1)
    return cond()


def test_window_shows_one_line_and_history_acknowledges_it(window, data):
    d = window()
    bar = d.window.notice
    assert wait(d, bar.isVisible), "the notice should appear a moment after start"
    assert bar.text and bar.more.endswith("more") and bar.height() == bar.HEIGHT
    d.page("History")  # looking at the detail counts as seen
    assert wait(d, lambda: not bar.isVisible())
    d.close()
    d2 = window()
    d2.pump(1.5)
    assert not d2.window.notice.isVisible(), "acknowledged news must not come back on the next start"


def test_switching_notes_off_hides_and_stops_them(window, data):
    from dualsense_health.monitor import settings

    d = window()
    bar = d.window.notice
    assert wait(d, bar.isVisible)
    d.page("Settings").notes.set_on(False, emit=True)
    assert wait(d, lambda: not bar.isVisible())
    assert settings.load()["health_notices"] is False
    d.window.notices.check()
    d.pump(1.0)
    assert not bar.isVisible()
    assert not (data / "notices.json").exists()  # hiding because of the switch is not "seen"
