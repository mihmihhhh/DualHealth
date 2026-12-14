"""Known issues (health/issues.py): a lasting, dated record per controller (owner's idea, 2026-12-13)."""

from __future__ import annotations

import sqlite3
import threading

import pytest

from dualsense_health.health import issues
from dualsense_health.storage.history import HistoryStore

A, B = "AA:AA:AA:AA:AA:AA", "BB:BB:BB:BB:BB:BB"
DAY = 86400.0
T0 = 1_800_000_000.0


@pytest.fixture
def store(tmp_path):
    s = HistoryStore(tmp_path / "history.sqlite")
    yield s
    s.close()


def log_whats(store, cid, key):
    return [e["what"] for e in store.issue_log(cid, key)]


# ------------------------------------------------------------------------------------------ per controller
def test_issues_belong_to_one_controller_only(store):
    """A new controller plugged in must never show the first one's issues (owner's rule)."""
    issues.note(store, A, "button:l1:bounce", "bad", "L1 is bouncing", source="tracking", now=T0)
    assert [i.key for i in issues.known(store, A)] == ["button:l1:bounce"]
    assert issues.known(store, B) == []
    assert issues.open_count(store, B) == 0
    issues.passed(store, B, "button:l1:bounce", "buttons_test", now=T0 + 1)  # B's clean L1 can't fix A's
    assert issues.known(store, A)[0].active


def test_same_key_on_two_controllers_is_two_records(store):
    issues.note(store, A, "stick:left:drift", "watch", "Left stick drifts", now=T0)
    issues.note(store, B, "stick:left:drift", "bad", "Left stick drifts a lot", now=T0 + 5)
    a, b = issues.known(store, A)[0], issues.known(store, B)[0]
    assert (a.level, b.level) == ("watch", "bad") and a.first_seen == T0 and b.first_seen == T0 + 5


# ------------------------------------------------------------------------------------------ the life of an issue
def test_first_notice_keeps_its_date_and_source(store):
    assert issues.note(store, A, "button:l1:bounce", "watch", "L1 is bouncing", "8 in 444", "tracking", T0) == "noticed"
    assert issues.note(store, A, "button:l1:bounce", "watch", "L1 is bouncing", "9 in 500", "tracking",
                       T0 + 3600) == "seen"
    i = issues.known(store, A)[0]
    assert i.first_seen == T0 and i.last_seen == T0 + 3600 and i.times == 2
    assert i.first_source() == "tracking" and i.detail == "9 in 500"
    assert log_whats(store, A, "button:l1:bounce") == ["noticed"]  # an hourly re-check adds no log line


def test_another_test_confirming_gets_its_own_line(store):
    issues.note(store, A, "button:l1:bounce", "bad", "L1 is bouncing", source="tracking", now=T0)
    assert issues.note(store, A, "button:l1:bounce", "bad", "L1 bounced in the test", source="buttons_test",
                       now=T0 + 60) == "confirmed"
    assert log_whats(store, A, "button:l1:bounce") == ["noticed", "confirmed"]


def test_worse_and_better_are_logged(store):
    k = "stick:right:drift"
    issues.note(store, A, k, "watch", "Right stick 6% off", now=T0)
    assert issues.note(store, A, k, "bad", "Right stick 12% off", now=T0 + DAY) == "worse"
    assert issues.note(store, A, k, "watch", "Right stick 7% off", now=T0 + 2 * DAY) == "better"
    assert log_whats(store, A, k) == ["noticed", "worse", "better"]
    assert issues.known(store, A)[0].level == "watch"


def test_a_passing_test_resolves_and_the_record_stays(store):
    k = "stick:left:drift"
    issues.note(store, A, k, "bad", "Left stick drifts", source="sticks_test", now=T0)
    assert issues.passed(store, A, k, "calibration", "Centred by a calibration", now=T0 + 600) is True
    i = issues.known(store, A)[0]
    assert not i.active and i.resolved == T0 + 600 and i.first_seen == T0  # history kept, not deleted
    assert issues.open_count(store, A) == 0
    assert issues.passed(store, A, k, "calibration", now=T0 + 700) is False  # nothing left to resolve
    assert log_whats(store, A, k) == ["noticed", "resolved"]


def test_an_issue_that_comes_back_is_returned_not_new(store):
    k = "button:cross:bounce"
    issues.note(store, A, k, "watch", "Cross is bouncing", now=T0)
    issues.passed(store, A, k, "buttons_test", now=T0 + DAY)
    assert issues.note(store, A, k, "watch", "Cross is bouncing", now=T0 + 10 * DAY) == "returned"
    i = issues.known(store, A)[0]
    assert i.active and i.first_seen == T0 and i.resolved is None  # first noticed stays the first time
    assert log_whats(store, A, k) == ["noticed", "resolved", "returned"]


def test_passing_something_never_noticed_records_nothing(store):
    assert issues.passed(store, A, "button:r1:bounce", "buttons_test", now=T0) is False
    assert issues.known(store, A) == [] and store.issue_log(A) == []


def test_good_or_info_is_not_an_issue(store):
    for level in ("good", "info", "", "BAD"):
        with pytest.raises(ValueError):
            issues.note(store, A, "x", level, "x")
    assert issues.note_quietly(store, A, "x", "good", "x") == ""  # the quiet form never raises
    assert issues.known(store, A) == []


def test_known_orders_open_bad_first_then_resolved(store):
    issues.note(store, A, "a", "watch", "a", now=T0 + 3)
    issues.note(store, A, "b", "bad", "b", now=T0 + 1)
    issues.note(store, A, "c", "watch", "c", now=T0 + 5)
    issues.note(store, A, "d", "bad", "d", now=T0)
    issues.passed(store, A, "d", now=T0 + 9)
    assert [i.key for i in issues.known(store, A)] == ["b", "c", "a", "d"]


def test_quiet_after_two_weeks_unseen(store):
    issues.note(store, A, "spike", "watch", "Stick spikes", now=T0)
    i = issues.known(store, A)[0]
    assert not i.quiet(T0 + 13 * DAY) and i.quiet(T0 + 15 * DAY)


# ------------------------------------------------------------------------------------------ safety
def test_quiet_forms_never_raise_on_a_broken_store():
    class Broken:
        def issue(self, *_a):
            raise sqlite3.OperationalError("disk I/O error")

    assert issues.note_quietly(Broken(), A, "k", "bad", "t") == ""
    assert issues.passed_quietly(Broken(), A, "k") is False
    issues.record(Broken(), A, ([("k", "bad", "t", "")], ["k2"]), "tracking")  # never raises


def test_two_threads_writing_the_same_issue_lose_nothing(store, tmp_path):
    """The tracker's hourly sync and a page test can note the same issue at the same moment."""
    path = tmp_path / "history.sqlite"
    errors = []

    def work(n):
        s = HistoryStore(path)
        try:
            for j in range(40):
                issues.note(s, A, "button:l1:bounce", "watch", "L1", source=f"src{n}", now=T0 + j)
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
        finally:
            s.close()

    ts = [threading.Thread(target=work, args=(n,)) for n in range(4)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(30)
    assert not errors
    assert issues.known(store, A)[0].times == 160


def test_delete_all_removes_issues_too(store):
    """Deleting the history must not leave a controller's issues behind."""
    issues.note(store, A, "k", "bad", "t", now=T0)
    store.delete_all()
    assert issues.known(store, A) == [] and store.issue_log(A) == []


def test_an_old_history_file_gains_the_tables_and_keeps_its_data(tmp_path):
    """Additive only: a history written before this feature opens with its data intact and the new tables added."""
    path = tmp_path / "history.sqlite"
    db = sqlite3.connect(path)
    db.executescript("""
        CREATE TABLE controllers(id TEXT PRIMARY KEY, product_id INTEGER, first_seen REAL, last_seen REAL);
        CREATE TABLE minutes(controller_id TEXT, ts REAL, session_id INTEGER, data TEXT);
        INSERT INTO controllers VALUES('AA:AA:AA:AA:AA:AA', 3302, 1.0, 2.0);
        INSERT INTO minutes VALUES('AA:AA:AA:AA:AA:AA', 2.0, 1, '{"reports": 15000}');
    """)
    db.commit()
    db.close()
    s = HistoryStore(path)
    try:
        assert s.controllers()[0]["id"] == A and s.minutes(A)[0][1]["reports"] == 15000
        issues.note(s, A, "k", "watch", "t", now=T0)
        assert issues.open_count(s, A) == 1
    finally:
        s.close()


# ------------------------------------------------------------------------------------------ from History's verdicts
def _feed_minutes(store, cid, n, presses, chatter, short=None, ts0=T0):
    sid = store.begin_session(cid, "app", "bt", ts0)
    for i in range(n):
        store.add_minute(cid, sid, ts0 + 60 * i, {
            "reports": 40000, "dropped": 0, "transport": "bt", "presses": presses, "chatter": chatter,
            "short": short or {}, "spikes": 0, "moving": 0.9,
            "rest": [{"x": 128, "y": 128, "n": 0, "iqr": 0}, {"x": 128, "y": 128, "n": 0, "iqr": 0}],
            "reach": [[0, 255, 0, 255], [0, 255, 0, 255]], "trig_max": [255, 255], "battery": 6, "charging": 0})


def test_tonights_l1_from_play_becomes_an_issue_with_its_date(store):
    """The owner's eFootball evening: L1 bounced ~2% during play. Synced, it is recorded once, for that controller."""
    store.touch_controller(A, 0x0CE6, T0)
    _feed_minutes(store, A, 30, {"l1": 20, "r2": 20}, {"l1": 1}, {"l1": 1})
    assert issues.sync_history(store, A, now=T0 + 31 * 60) >= 1
    i = next(i for i in issues.known(store, A) if i.key == "button:l1:bounce")
    assert i.active and i.level in issues.LEVELS and i.first_source() == "tracking"
    assert "L1" in i.title
    again = issues.sync_history(store, A, now=T0 + 91 * 60)  # an hour later, nothing new: no new log lines
    assert again == 0 and log_whats(store, A, "button:l1:bounce") == ["noticed"]
    assert issues.known(store, B) == []


def test_sync_on_an_empty_history_does_nothing(store):
    assert issues.sync_history(store, A, now=T0) == 0
    assert issues.known(store, A) == []


def test_from_summary_skips_what_other_tests_report_themselves():
    from dualsense_health.health.analysis import Finding, Summary

    s = Summary("x", "x", "30d", 0, 1, empty=False)
    s.findings = [Finding("internal", "bad", "Internals"), Finding("checkup", "bad", "Checkup C"),
                  Finding("signal", "watch", "Signal: 0.5% lost"), Finding("phantom", "good", "No phantom inputs")]
    problems, fine = issues.from_summary(s)
    assert [p[0] for p in problems] == ["signal"] and fine == ["phantom"]


def test_from_internal_and_checkup_map_each_row():
    rep = {"checks": [{"key": "link", "name": "Report timing", "verdict": "watch", "result": "1.2% lost",
                       "detail": "Move closer"},
                      {"key": "memory", "name": "Calibration memory", "verdict": "good", "result": "readable"}]}
    problems, fine = issues.from_internal(rep)
    assert problems == [("internal:link", "watch", "Report timing: 1.2% lost", "Move closer")]
    assert fine == ["internal:memory"]
    cu = {"items": [{"kind": "drift", "name": "Stick drift", "verdict": "bad", "result": "9%", "detail": ""},
                    {"kind": "buttons", "name": "Buttons", "verdict": "good", "result": "all 19"},
                    {"kind": "touch", "name": "Touch", "verdict": "info", "result": "skipped"}]}
    problems, fine = issues.from_checkup(cu)
    assert problems == [("checkup:drift", "bad", "Stick drift: 9%", "")] and fine == ["checkup:buttons"]


# ------------------------------------------------------------------------------------------ the recorder feeds it
def test_the_recorder_syncs_issues_hourly_on_its_own_thread(store, monkeypatch):
    """Both the app and the tracker record through HealthRecorder: 5 min after start, then hourly, never on the
    reading thread."""
    import threading as th

    from dualsense_health.health import recorder as rec_mod

    store.touch_controller(A, 0x0CE6, T0)
    _feed_minutes(store, A, 30, {"l1": 20}, {"l1": 1}, {"l1": 1}, ts0=T0 - 40 * 60)
    seen = []
    monkeypatch.setattr(issues, "sync_history", lambda s, cid, now=None: seen.append((cid, th.current_thread().name)))
    rec = rec_mod.HealthRecorder(store, A, 0x0CE6, "bt", "test", now=T0)
    rec.flush(T0 + 60)
    assert seen == []  # not yet: 5 min in
    rec.flush(T0 + rec_mod.ISSUES_FIRST_S + 1)
    rec._issues_thread.join(10)
    assert seen == [(A, "issues-sync")]
    rec.flush(T0 + rec_mod.ISSUES_FIRST_S + 120)
    assert len(seen) == 1  # then hourly
    rec.flush(T0 + rec_mod.ISSUES_FIRST_S + rec_mod.ISSUES_EVERY_S + 2)
    rec._issues_thread.join(10)
    assert len(seen) == 2


def test_a_failing_sync_never_stops_the_recording(store, monkeypatch):
    from dualsense_health.health import recorder as rec_mod

    def boom(*_a, **_k):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(issues, "sync_history", boom)
    rec = rec_mod.HealthRecorder(store, A, 0x0CE6, "bt", "test", now=T0)
    rec.flush(T0 + rec_mod.ISSUES_FIRST_S + 1)
    rec._issues_thread.join(10)
    rec.flush(T0 + rec_mod.ISSUES_FIRST_S + 61)  # still records


def test_a_fix_is_not_undone_by_the_old_evidence_still_in_the_window(store):
    """L1 bounced during play; the bounce test then came out clean (resolved). The hourly sync must not reopen it
    from the same old minutes, only from NEW bounces after the fix."""
    store.touch_controller(A, 0x0CE6, T0)
    _feed_minutes(store, A, 30, {"l1": 20}, {"l1": 1}, {"l1": 1})
    issues.sync_history(store, A, now=T0 + 31 * 60)
    issues.passed(store, A, "button:l1:bounce", "buttons_test", "Clean in the bounce test", now=T0 + 40 * 60)
    issues.sync_history(store, A, now=T0 + 100 * 60)  # nothing new since the fix
    i = next(i for i in issues.known(store, A) if i.key == "button:l1:bounce")
    assert not i.active
    _feed_minutes(store, A, 30, {"l1": 20}, {"l1": 1}, {"l1": 1}, ts0=T0 + 120 * 60)  # it bounces again later
    issues.sync_history(store, A, now=T0 + 151 * 60)
    i = next(i for i in issues.known(store, A) if i.key == "button:l1:bounce")
    assert i.active and log_whats(store, A, "button:l1:bounce") == ["noticed", "resolved", "returned"]
