"""The Known issues part of History: the wording, the order, the Fixed group, quiet issues, one controller's record
only, the empty state, and the count on the page menu. The widget gets issues straight from health/issues.py; the page
test reads a scratch History file."""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from dualsense_health.health import issues  # noqa: E402
from dualsense_health.storage.history import HistoryStore  # noqa: E402
from dualsense_health.ui import theme  # noqa: E402
from dualsense_health.ui.hub import ControllerHub  # noqa: E402
from dualsense_health.ui.page_menu import PageMenu  # noqa: E402
from dualsense_health.ui.pages import known_issues as ki  # noqa: E402
from dualsense_health.ui.pages.history import HistoryPage  # noqa: E402

DAY = 86400.0
NOW = time.time()
A, B = "A4:C1:38:5B:7E:21", "00:00:5E:00:53:01"


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setenv("DSH_REDUCED_MOTION", "1")
    a = QApplication.instance() or QApplication([])
    theme.apply(a, "dark")
    return a


@pytest.fixture
def store(tmp_path):
    s = HistoryStore(tmp_path / "h.sqlite")
    yield s
    s.close()


def ago(days: float) -> float:
    return NOW - days * DAY


def seed(store, cid=A):
    """bad (noticed in play, then confirmed), watch, quiet (unseen 20 days), fixed (noticed, fixed, back, fixed)."""
    issues.note(store, cid, "button:l1:bounce", "bad", "L1 is bouncing", "13 in 627", "tracking", ago(12))
    issues.note(store, cid, "button:l1:bounce", "bad", "L1 is bouncing", "", "buttons_test", ago(2))
    issues.note(store, cid, "impact", "watch", "10 hard knocks recorded", "", "tracking", ago(5))
    issues.note(store, cid, "stick:left:drift", "watch", "Left stick rests off centre", "", "tracking", ago(31))
    issues.note(store, cid, "stick:left:drift", "watch", "Left stick rests off centre", "", "sticks_test", ago(20))
    issues.note(store, cid, "stick:right:range", "watch", "Right stick doesn't reach the edge", "", "sticks_test",
                ago(30))
    issues.passed(store, cid, "stick:right:range", "calibration", "", ago(24))
    issues.note(store, cid, "stick:right:range", "watch", "Right stick doesn't reach the edge", "", "sticks_test",
                ago(10))
    issues.passed(store, cid, "stick:right:range", "sticks_test", "", ago(6))


def shown(store, cid=A) -> ki.KnownIssues:
    w = ki.KnownIssues()
    w.set_issues(issues.known(store, cid), NOW)
    return w


# ------------------------------------------------------------------------------------------------ the words
def test_the_wording_is_plain_and_dated():
    assert ki.words({"what": "noticed", "source": "tracking"}) == "Noticed during play"
    assert ki.words({"what": "confirmed", "source": "buttons_test"}) == "Confirmed by the bounce test"
    assert ki.words({"what": "worse", "source": "checkup"}) == "Got worse in Checkup"
    assert ki.words({"what": "better", "source": "tracking"}) == "Looked better during play"
    assert ki.words({"what": "returned", "source": "sticks_test"}) == "Came back in the stick check"
    assert ki.words({"what": "resolved", "source": "calibration"}) == "Fixed: a clean result in a calibration"
    assert ki.ago(NOW, NOW) == "today" and ki.ago(ago(1), NOW) == "yesterday"
    assert ki.ago(ago(3), NOW) == "3 days ago" and ki.ago(ago(21), NOW) == "3 weeks ago"
    assert "ago" not in ki.ago(ago(200), NOW)  # a date, not "28 weeks ago"


def test_an_issue_says_when_it_began_and_what_changed_last(store):
    seed(store)
    l1 = next(i for i in issues.known(store, A) if i.key == "button:l1:bounce")
    assert ki.first_noticed(l1, NOW).endswith("during play") and ki.first_noticed(l1, NOW).startswith("First noticed")
    assert ki.latest(l1, NOW) == "Confirmed by the bounce test · 2 days ago"
    # the first sighting is the header's one "First noticed" line: the timeline starts at the first CHANGE
    assert [what for _day, what in ki.timeline(l1, NOW)] == ["Confirmed by the bounce test"]


# ------------------------------------------------------------------------------------------------ the section
def test_open_issues_are_ordered_bad_first_then_newest_and_fixed_ones_are_apart(app, store):
    seed(store)
    w = shown(store)
    assert [r.issue.key for r in w.open_rows()] == ["button:l1:bounce", "impact", "stick:left:drift"]
    assert [r.issue.key for r in w.fixed_rows()] == ["stick:right:range"]
    assert w.count.text() == "3 open"


def test_fixed_issues_sit_in_a_collapsed_group(app, store):
    seed(store)
    w = shown(store)
    assert w.fixed_toggle.text == "Fixed (1)" and not w.fixed_toggle.isHidden()
    assert w.fixed_wrap.isHidden()  # collapsed
    w.fixed_toggle.set_open(True, emit=True)
    assert not w.fixed_wrap.isHidden()
    row = w.fixed_rows()[0]
    assert row.resolved and "Fixed" == row.level.text
    assert [what for _d, what in ki.timeline(row.issue, NOW)][-2:] == ["Came back in the stick check",
                                                                      "Fixed: a clean result in the stick check"]
    w.set_issues(issues.known(store, A), NOW)  # a refresh with nothing new keeps it as it was
    assert not w.fixed_wrap.isHidden()


def test_a_quiet_issue_is_dimmed_and_says_when_it_was_last_seen(app, store):
    seed(store)
    w = shown(store)
    quiet = next(r for r in w.open_rows() if r.issue.key == "stick:left:drift")
    assert quiet.quiet and not quiet.quiet_note.isHidden()
    assert quiet.quiet_note.text() == f"Not seen since {ki.day(ago(20), NOW)}"
    assert quiet.graphicsEffect() is not None and quiet.graphicsEffect().opacity() < 0.9
    current = next(r for r in w.open_rows() if r.issue.key == "button:l1:bounce")
    assert not current.quiet and current.quiet_note.isHidden() and current.graphicsEffect() is None


def test_the_timeline_opens_and_stays_open_through_a_refresh(app, store):
    seed(store)
    w = shown(store)
    row = w.open_rows()[0]
    assert row.timeline.isHidden() and row.toggle.text == "Timeline"
    row.toggle.set_open(True, emit=True)
    assert not row.timeline.isHidden() and row.toggle.text == "Hide timeline"
    assert len(row.timeline.lines) == len(row.issue.log) - 1 == 1  # the first sighting is not repeated
    issues.note(store, A, "button:l1:bounce", "bad", "L1 is bouncing", "", "checkup", ago(0))  # one more line
    w.set_issues(issues.known(store, A), NOW)
    again = w.open_rows()[0]
    assert not again.timeline.isHidden() and len(again.timeline.lines) == 2


def test_the_empty_state_is_one_calm_line(app, store):
    w = shown(store)
    assert not w.empty.isHidden() and w.empty.text() == "Nothing has been noticed on this controller."
    assert w.fixed_toggle.isHidden() and w.rows == [] and w.count.text() == ""
    issues.note(store, A, "impact", "watch", "10 hard knocks recorded", "", "tracking", ago(5))
    issues.passed(store, A, "impact", "tracking", "", ago(1))
    w.set_issues(issues.known(store, A), NOW)  # all fixed: still calm, and the fixed ones are one click away
    assert "Nothing open" in w.empty.text() and w.fixed_toggle.text == "Fixed (1)"


def test_both_themes_paint(app, store):
    seed(store)
    w = shown(store)
    w.resize(520, 700)
    w.fixed_toggle.set_open(True, emit=True)
    w.open_rows()[0].toggle.set_open(True, emit=True)
    assert w.grab().width() > 0
    theme.apply(app, "light")
    try:
        assert w.grab().width() > 0
    finally:
        theme.apply(app, "dark")


# ------------------------------------------------------------------------------------------------ one controller
def test_a_controller_gets_only_its_own_issues(store):
    seed(store, A)
    issues.note(store, B, "button:cross:bounce", "bad", "Cross is bouncing", "", "tracking", ago(1))
    path = store.path
    _s, _anything, (cid, items) = HistoryPage._compute_all(path, B, "30d")
    assert cid == B and [i.key for i in items] == ["button:cross:bounce"]  # none of A's
    _s, _a, (cid, items) = HistoryPage._compute_all(path, A, "30d")
    assert cid == A and "button:cross:bounce" not in [i.key for i in items] and len(items) == 4
    fresh = "11:22:33:44:55:66"  # a controller never seen before
    _s, _a, (cid, items) = HistoryPage._compute_all(path, fresh, "30d")
    assert cid == fresh and items == []


def pump(app, cond, timeout=6.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return cond()


def test_the_page_shows_the_connected_controllers_issues_and_reports_the_count(app, store, tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path / "data"))
    seed(store, A)
    issues.note(store, B, "button:cross:bounce", "bad", "Cross is bouncing", "", "tracking", ago(1))
    hub = ControllerHub()
    hub.info = SimpleNamespace(mac=B)
    page = HistoryPage(hub, store_path=store.path)
    counts: list[int] = []
    page.issues_open.connect(counts.append)
    page.resize(1000, 700)
    page.show()
    try:
        assert pump(app, lambda: page._issue_cid == B and page.issues.rows)
        assert [r.issue.key for r in page.issues.rows] == ["button:cross:bounce"]  # nothing from A
        assert counts and counts[-1] == 1
        hub.info = SimpleNamespace(mac=A)
        page.refresh(force=True)
        assert pump(app, lambda: page._issue_cid == A and len(page.issues.rows) == 4)
        assert counts[-1] == 3
    finally:
        page.hide()
        page._pool.waitForDone(3000)


def test_the_empty_page_still_lists_known_issues(app, store, tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path / "data"))
    issues.note(store, B, "button:cross:bounce", "bad", "Cross is bouncing", "", "buttons_test", ago(1))
    hub = ControllerHub()
    hub.info = SimpleNamespace(mac=B)
    page = HistoryPage(hub, store_path=store.path)  # a History file with an issue but not one recorded minute
    page.resize(1000, 700)
    page.show()
    try:
        assert pump(app, lambda: page._last_refresh > 0 and not page._busy and page._issue_cid == B)
        assert page.stack.currentIndex() == 0 and not page.empty_issues.isHidden()
        assert [r.issue.key for r in page.empty_issues.rows] == ["button:cross:bounce"]
    finally:
        page.hide()
        page._pool.waitForDone(3000)


# ------------------------------------------------------------------------------------------------ the page menu
def test_the_page_menu_shows_a_small_count_on_history(app):
    menu = PageMenu(["Overview", "History"], ["Help"])
    menu.set_badge("History", 3)
    assert menu.badges == {"History": 3}
    menu.set_badge("History", 0)
    assert menu.badges == {}
    menu.set_badge("History", -2)
    assert menu.badges == {}


# ------------------------------------------------------------------------------------------------ notes 5 and 6
def all_text(row) -> str:
    """Everything a row says on screen, as the person reads it."""
    texts = [row.title.text(), row.began.text(), row.level.text, row.advice.text()]
    if not row.latest.isHidden():
        texts.append(row.latest.text())
    texts += [d.text() + " " + t.text() for d, t in row.timeline.lines]
    return " | ".join(texts)


def test_a_newly_noticed_issue_shows_just_the_one_first_noticed_line(app, store):
    issues.note(store, A, "stick:left:drift", "watch", "Left stick rests off centre", "", "tracking", ago(3))
    w = shown(store)
    row = w.open_rows()[0]
    assert row.began.text() == f"First noticed {ki.day(ago(3), NOW)} during play"
    assert row.latest.isHidden() and row.toggle.isHidden() and row.timeline.lines == []  # nothing changed since
    assert all_text(row).count("noticed") == 0 + 1  # "First noticed", once
    assert ki.day(ago(3), NOW) in all_text(row) and all_text(row).count(ki.day(ago(3), NOW)) == 1  # the date, once


def test_the_date_is_not_repeated_by_the_latest_line_or_the_timeline(app, store):
    issues.note(store, A, "stick:left:drift", "watch", "Left stick rests off centre", "", "tracking", ago(30))
    issues.note(store, A, "stick:left:drift", "bad", "Left stick rests off centre", "", "tracking", ago(9))  # worse
    issues.note(store, A, "stick:left:drift", "bad", "Left stick rests off centre", "", "sticks_test", ago(2))
    w = shown(store)
    row = w.open_rows()[0]
    row.toggle.set_open(True, emit=True)
    text = all_text(row)
    assert text.count("First noticed") == 1 and text.count("Noticed") == 0  # never again, as a timeline line
    assert ki.day(ago(30), NOW) in row.began.text() and ki.day(ago(30), NOW) not in text.replace(row.began.text(), "")
    assert row.latest.text() == "Confirmed by the stick check · 2 days ago"
    assert [what for _d, what in ki.timeline(row.issue, NOW)] == ["Got worse during play",
                                                                  "Confirmed by the stick check"]


def test_the_latest_line_appears_only_when_something_changed_after_the_first_sighting(store):
    issues.note(store, A, "impact", "watch", "10 hard knocks recorded", "", "tracking", ago(5))
    one = issues.known(store, A)[0]
    assert ki.latest(one, NOW) == "" and ki.timeline(one, NOW) == []
    issues.note(store, A, "impact", "watch", "10 hard knocks recorded", "", "tracking", ago(4))  # seen again: no change
    assert ki.latest(issues.known(store, A)[0], NOW) == ""
    issues.note(store, A, "impact", "bad", "30 hard knocks recorded", "", "tracking", ago(1))  # got worse
    assert ki.latest(issues.known(store, A)[0], NOW) == "Got worse during play · yesterday"
    issues.passed(store, A, "impact", "tracking", "", ago(0))
    fixed = issues.known(store, A)[0]
    assert [what for _d, what in ki.timeline(fixed, NOW)] == ["Got worse during play",
                                                              "Fixed: a clean result during play"]


def test_a_bounce_only_a_tap_test_saw_is_worth_a_look_not_needs_attention(app, store):
    # the owner's case: "6 bounces in 1,511 presses is fine, still playable" (the tap test calls any bounce bad)
    issues.note(store, A, "button:l1:bounce", "bad", "L1 is bouncing", "6 bounces in 1,511 presses", "buttons_test",
                ago(1))
    w = shown(store)
    row = w.open_rows()[0]
    assert row.level.text == "Worth a look" and row.shown == "watch"
    assert "Needs attention" not in all_text(row)
    assert row.advice_kind == "physical" and "dirty or worn switch" in row.advice.text()


def test_a_bounce_the_tracker_saw_at_a_real_rate_still_needs_attention(app, store):
    issues.note(store, A, "button:l1:bounce", "bad", "L1 is bouncing", "13 bounces in 627 presses", "tracking", ago(6))
    issues.note(store, A, "button:l1:bounce", "bad", "L1 is bouncing", "", "buttons_test", ago(1))  # a test agrees
    w = shown(store)
    row = w.open_rows()[0]
    assert row.level.text == "Needs attention" and row.shown == "bad"


def test_every_row_says_whether_it_is_fixable_here_or_needs_a_physical_fix(app, store):
    issues.note(store, A, "stick:left:drift", "bad", "Left stick rests 6.0% off centre", "", "tracking", ago(2))
    issues.note(store, A, "trigger:left:motor", "bad", "L2 motor stalls", "", "triggers_test", ago(2))
    issues.note(store, A, "lights:lightbar", "bad", "A colour was missing on a side light.", "", "lights_test", ago(2))
    w = shown(store)
    by = {r.issue.key: r for r in w.open_rows()}
    assert by["stick:left:drift"].advice_kind == "here" and "Sticks ▸ Fix" in by["stick:left:drift"].advice.text()
    motor = by["trigger:left:motor"]
    assert motor.advice_kind == "physical" and motor.level.text == "Needs attention"
    assert by["lights:lightbar"].level.text == "Worth a look"  # never in the way of playing
    assert all(not r.advice.isHidden() for r in w.open_rows())
    # a fixed issue has nothing left to advise
    issues.passed(store, A, "stick:left:drift", "calibration", "", ago(0))
    w.set_issues(issues.known(store, A), NOW)
    assert w.fixed_rows()[0].advice.isHidden()


def test_the_open_list_is_ordered_by_how_loudly_each_reads(app, store):
    issues.note(store, A, "lights:lightbar", "bad", "A colour was missing on a side light.", "", "lights_test", ago(1))
    issues.note(store, A, "impact", "watch", "10 hard knocks recorded", "", "tracking", ago(5))
    issues.note(store, A, "stick:left:drift", "bad", "Left stick rests 6.0% off centre", "", "tracking", ago(9))
    w = shown(store)
    keys = [r.issue.key for r in w.open_rows()]
    assert keys[0] == "stick:left:drift"  # the one that can affect play leads; the two mild ones follow, newest first
    assert keys[1:] == ["lights:lightbar", "impact"]

