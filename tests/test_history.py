"""History analysis, report export and the History page (PROJECT_NOTES §7, §10, §18, §30, §31)."""

from __future__ import annotations

import csv
import json
import os
import re
import time
from datetime import datetime
from html.parser import HTMLParser

import pytest

from dualsense_health.health import analysis, report
from dualsense_health.storage.history import HistoryStore

CID = "A4:C1:38:5B:7E:21"
NOW = datetime(2026, 12, 12, 12, 0).timestamp()
DAY = 86400.0
VOID = {"meta", "br", "hr", "img", "input", "link"}


# ------------------------------------------------------------------------------------------------ builders
def pct_to_dy(pct: float) -> int:
    return round(pct / 100 * 127.5)


def minute(left_pct: float | None = 2.0, right_pct: float | None = 2.0, **extra) -> dict:
    """One synthetic minute. Sticks rest straight down from centre by the given % of full deflection."""
    def rest(pct):
        return None if pct is None else {"x": 128, "y": 128 + pct_to_dy(pct), "n": 120, "iqr": 0}

    d = {"reports": 15000, "dropped": 0, "transport": "usb", "presses": {}, "chatter": {}, "short": {}, "spikes": 0,
         "moving": 0.6, "rest": [rest(left_pct), rest(right_pct)],
         "reach": [[0, 255, 0, 255], [0, 255, 0, 255]], "trig_max": [255, 255], "battery": 8, "charging": 0}
    d.update(extra)
    return d


@pytest.fixture
def store(tmp_path):
    s = HistoryStore(tmp_path / "h.sqlite")
    s.touch_controller(CID, 0x0CE6, NOW - 40 * DAY)
    yield s
    s.close()


def fill(store, days_back: range, per_day: int = 30, **kw):
    """per_day minutes on each local day (noon-based, so they never straddle midnight)."""
    for d in days_back:
        t0 = NOW - d * DAY - 3600
        sid = store.begin_session(CID, "tracker", "usb", t0)
        for i in range(per_day):
            ks = {k: (v(d) if callable(v) else v) for k, v in kw.items()}
            store.add_minute(CID, sid, t0 + (i + 1) * 60, minute(**ks))
        store.end_session(sid, t0 + per_day * 60)


def add_run(store, start: float, runtime_h: float, steps: int = 6, reason: str = "offline"):
    step = runtime_h * 3600 / 10
    run = store.start_run(CID, "discharge", "bt", start, 10)
    for k in range(1, steps + 1):
        store.add_transition(run, start + k * step, 11 - k, 10 - k)
    store.run_seen(run, start + steps * step, 10 - steps)
    store.end_run(run, start + steps * step, reason)


def find(s, key):
    return [f for f in s.findings if f.key == key]


class _Balanced(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack, self.errors, self.tags = [], [], set()

    def handle_starttag(self, tag, attrs):
        self.tags.add(tag)
        if tag not in VOID:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.tags.add(tag)

    def handle_endtag(self, tag):
        if not self.stack or self.stack[-1] != tag:
            self.errors.append(f"unexpected </{tag}> (open: {self.stack[-3:]})")
        else:
            self.stack.pop()


def check_html(text: str) -> _Balanced:
    p = _Balanced()
    p.feed(text)
    p.close()
    assert not p.errors and not p.stack, (p.errors, p.stack)
    return p


# ------------------------------------------------------------------------------------------------ analysis
def test_empty_database_is_handled(store):
    s = analysis.analyse(store, CID, "30d", NOW)
    assert s.empty and s.thin and s.minutes == 0
    assert [f.text for f in s.findings] == ["No history yet"]
    assert analysis.analyse(store, "unknown-controller", "all", NOW).empty


def test_steady_stick_and_drifting_stick(store):
    # left: 2.3 % all month; right: creeps from 1.6 % to 5.5 % over 28 days
    fill(store, range(28, -1, -1), left_pct=2.3, right_pct=lambda d: 1.6 + 3.9 * (28 - d) / 28)
    s = analysis.analyse(store, CID, "30d", NOW)
    left, right = s.sticks
    assert left.trend == "steady" and left.level == "good" and left.headline == "Left stick: steady"
    assert right.trend == "worse" and right.level == "watch"
    assert right.headline == "Right stick drifting more over 4 weeks"
    assert right.baseline < 3 < right.current and right.slope_week > 0.5
    assert [f.text for f in find(s, "right")] == [right.headline]
    assert s.overall == "watch"
    assert len(right.points) >= 25 and right.points == sorted(right.points, key=lambda p: p.ts)


def test_a_drift_that_ends_off_the_scale_is_bad(store):
    fill(store, range(20, -1, -1), left_pct=2.0, right_pct=lambda d: 5.0 + 5.0 * (20 - d) / 20)
    right = analysis.analyse(store, CID, "30d", NOW).sticks[1]
    assert right.trend == "worse" and right.level == "bad"


def test_improvement_is_not_called_drift(store):
    fill(store, range(28, -1, -1), left_pct=lambda d: 6.0 - 4.0 * (28 - d) / 28, right_pct=2.0)
    left = analysis.analyse(store, CID, "30d", NOW).sticks[0]
    assert left.trend == "better" and left.level == "good"


def test_one_bad_reading_cannot_decide(store):
    fill(store, range(28, 1, -1), left_pct=2.0, right_pct=2.0)
    fill(store, range(1, 0, -1), per_day=4, left_pct=9.0, right_pct=9.0)  # a single odd evening
    s = analysis.analyse(store, CID, "30d", NOW)
    for st in s.sticks:
        assert st.level == "good" and st.trend == "steady"  # medians over many minutes: the odd day is ignored


def test_trend_needs_two_weeks(store):
    fill(store, range(9, -1, -1), left_pct=2.0, right_pct=lambda d: 3.0 + 6.0 * (9 - d) / 9)
    right = analysis.analyse(store, CID, "30d", NOW).sticks[1]
    assert right.trend == "unknown"  # ten days is too short to call a trend
    assert any("two weeks" in d for d in right.details)
    assert right.level == "watch"  # but the level itself (rests 7 % off) is still reported


def test_thin_data_says_so(store):
    fill(store, range(0, 1), per_day=8)
    s = analysis.analyse(store, CID, "7d", NOW)
    assert s.thin and not s.empty
    assert find(s, "data")[0].text == "Not enough data yet"
    assert all(st.level == "info" and "not enough data" in st.headline for st in s.sticks)
    assert find(s, "phantom") == []  # no "all clear" claim from eight minutes


def test_jittery_rest_is_flagged(store):
    jitter = [{"x": 128, "y": 130, "n": 100, "iqr": 0}, {"x": 128, "y": 130, "n": 100, "iqr": 3}]
    fill(store, range(10, -1, -1), per_day=30, rest=jitter)
    right = analysis.analyse(store, CID, "30d", NOW).sticks[1]
    assert right.spread == 3 and right.level == "watch" and right.headline == "Right stick jitters at rest"
    assert analysis.analyse(store, CID, "30d", NOW).sticks[0].headline == "Left stick: centred"


def test_shrinking_range_is_flagged(store):
    def reach(d):  # the right stick's edge travel shrinks from full to ~75 % over four weeks
        edge = 255 - round(60 * (28 - d) / 28)
        return [[0, 255, 0, 255], [128 - edge // 2, edge, 128 - edge // 2, edge]]

    fill(store, range(28, -1, -1), per_day=20, reach=reach)
    s = analysis.analyse(store, CID, "30d", NOW)
    assert s.sticks[1].headline == "Right stick reaches less far" and s.sticks[1].level == "bad"
    assert s.sticks[0].level == "good" and s.sticks[0].reach  # the healthy stick keeps full reach


def test_phantoms_spikes_stuck(store):
    fill(store, range(5, -1, -1), per_day=40)
    for d in (3, 1):
        store.add_event(CID, NOW - d * DAY, "phantom", {"input": "button", "button": "circle"})
    store.add_event(CID, NOW - 3600, "stuck", {"button": "r2", "held_s": 240})
    store.add_event(CID, NOW - 7200, "spike", {"axis": "ry", "value": 255})
    s = analysis.analyse(store, CID, "7d", NOW)
    assert find(s, "phantom")[0].text == "2 phantom presses of Circle while the controller lay still"
    assert find(s, "phantom")[0].level == "watch"
    assert find(s, "stuck")[0].text == "R2 held down for 4 min while idle"
    assert find(s, "spike")[0].text == "Stick spikes: rare (1)" and find(s, "spike")[0].level == "good"
    assert s.event_counts == {"phantom": 2, "stuck": 1, "spike": 1}
    assert [e.kind for e in s.events][0] == "stuck"  # newest first
    assert s.events[0].when.startswith("Today")


def test_phantom_on_a_stick_and_many_phantoms(store):
    fill(store, range(3, -1, -1), per_day=40)
    store.add_event(CID, NOW - 3600, "phantom", {"input": "stick", "stick": "left"})
    s = analysis.analyse(store, CID, "7d", NOW)
    assert find(s, "phantom")[0].text == "1 phantom push of Left stick while the controller lay still"
    for i in range(5):
        store.add_event(CID, NOW - 100 * i, "phantom", {"input": "button", "button": "cross"})
    s = analysis.analyse(store, CID, "7d", NOW)
    assert find(s, "phantom")[0].level == "bad"


def test_no_phantoms_after_enough_data_is_a_good_sign(store):
    fill(store, range(3, -1, -1), per_day=40)
    assert find(analysis.analyse(store, CID, "7d", NOW), "phantom")[0].text == "No phantom inputs"


def test_button_totals_and_chatter(store):
    fill(store, range(6, -1, -1), per_day=40, presses={"cross": 20, "circle": 5, "dpad_up": 3},
         chatter={"cross": 1}, short={"circle": 0})
    s = analysis.analyse(store, CID, "7d", NOW)
    by = {b.key: b for b in s.buttons}
    assert by["cross"].presses == 20 * 40 * 7 and by["cross"].chatter == 40 * 7
    assert by["cross"].level == "bad"  # 5 % bounce rate
    assert by["circle"].level == "good" and by["dpad_up"].name == "D-pad up"
    assert s.buttons[0].key == "cross"  # most pressed first
    assert any(f.key == "buttons" and f.text.startswith("Cross: ") for f in s.findings)


def test_clean_buttons_and_impossible_presses(store):
    fill(store, range(6, -1, -1), per_day=40, presses={"cross": 10})
    assert find(analysis.analyse(store, CID, "7d", NOW), "buttons")[0].text == "Buttons: clean"
    fill(store, range(0, 1), per_day=3, short={"l1": 1})
    s = analysis.analyse(store, CID, "7d", NOW)
    assert {b.key: b.level for b in s.buttons}["l1"] == "watch"


def test_dropped_report_rate(store):
    fill(store, range(3, -1, -1), per_day=40, dropped=300)  # 2 % of reports lost
    s = analysis.analyse(store, CID, "7d", NOW)
    assert s.dropped_pct == pytest.approx(300 / 15300 * 100, rel=0.01)
    assert find(s, "signal")[0].level == "bad"


def test_hours_and_periods(store):
    fill(store, range(40, 34, -1), per_day=60)  # six old days
    fill(store, range(2, -1, -1), per_day=60)  # three recent days
    s7, s30, sall = (analysis.analyse(store, CID, p, NOW) for p in ("7d", "30d", "all"))
    assert (s7.days, s30.days, sall.days) == (3, 3, 9)
    assert s7.connected_h == pytest.approx(3.0, abs=0.1)
    assert s7.hand_h == pytest.approx(3.0, abs=0.1)  # moving 0.6 ≥ 0.2: in hand
    assert [round(u.connected_h) for u in s7.usage] == [1, 1, 1]


def test_idle_minutes_are_connected_but_not_in_hand(store):
    fill(store, range(0, 1), per_day=60, moving=0.0)
    s = analysis.analyse(store, CID, "7d", NOW)
    assert s.connected_h == pytest.approx(1.0, abs=0.05) and s.hand_h == 0.0


def test_battery_runs_and_health(store):
    for k in range(3):
        add_run(store, NOW - (30 - 2 * k) * DAY, 8.0)  # the first runs: 8 h per charge
    for k in range(3):
        add_run(store, NOW - (6 - 2 * k) * DAY, 5.2)  # recent: 5.2 h
    fill(store, range(30, -1, -1), per_day=10)
    b = analysis.analyse(store, CID, "all", NOW).battery
    assert len(b.runs) == 6 and b.runs == sorted(b.runs, key=lambda r: r.ts)
    assert b.baseline_h == pytest.approx(8.0, abs=0.3) and b.recent_h == pytest.approx(5.2, abs=0.3)
    assert b.health_pct == pytest.approx(65, abs=4) and b.level == "bad"
    assert "of when tracking began" in b.headline
    # the 7-day view shows only the recent runs, but health still compares with the first runs ever measured
    b7 = analysis.analyse(store, CID, "7d", NOW).battery
    assert len(b7.runs) == 3 and b7.health_pct == b.health_pct


def test_battery_with_too_few_runs(store):
    add_run(store, NOW - DAY, 8.0)
    fill(store, range(1, -1, -1), per_day=40)
    b = analysis.analyse(store, CID, "30d", NOW).battery
    assert b.health_pct is None and b.level == "info"
    assert b.hours == pytest.approx(8.0, abs=0.3)
    s2 = HistoryStore(store.path.with_name("b.sqlite"))
    s2.touch_controller(CID, 1)
    assert "not enough runs" in analysis.analyse(s2, CID, "30d", NOW).battery.headline.lower()
    s2.close()


def test_corrupt_rows_are_skipped_not_fatal(store):
    fill(store, range(5, -1, -1), per_day=40)
    db = store._db()
    db.execute("INSERT INTO minutes VALUES(?,?,?,?)", (CID, NOW - 100, 1, "{not json"))
    db.execute("INSERT INTO minutes VALUES(?,?,?,?)", (CID, NOW - 90, 1, "[1, 2, 3]"))
    db.execute("INSERT INTO minutes VALUES(?,?,?,?)",
               (CID, NOW - 80, 1, json.dumps({"reports": "many", "rest": "x", "presses": [1], "reach": {"a": 1}})))
    db.execute("INSERT INTO events(controller_id, ts, kind, detail) VALUES(?,?,?,?)",
               (CID, NOW - 70, "phantom", "garbage"))
    s = analysis.analyse(store, CID, "7d", NOW)
    assert s.skipped_rows == 3 and s.minutes >= 6 * 40  # two unreadable, one odd-shaped but harmless, one event
    assert report.build_html(s, NOW)  # the report copes too
    assert report.write_csv(store, CID, store.path.with_name("c.csv")) >= 6 * 40


def test_garbage_database_file_is_kept_aside_and_a_fresh_one_opens(tmp_path):
    path = tmp_path / "bad.sqlite"
    path.write_bytes(b"this is not a database" * 50)
    store = HistoryStore(path)  # §59: damaged → moved aside (never deleted), newest backup or a fresh file
    assert store._db().execute("SELECT count(*) FROM minutes").fetchone()[0] == 0
    assert list(tmp_path.glob("bad.sqlite.corrupt-*"))


def test_summary_is_json_serialisable(store):
    fill(store, range(20, -1, -1), right_pct=lambda d: 2 + (20 - d) / 5)
    add_run(store, NOW - DAY, 7.0)
    store.add_event(CID, NOW - 5, "spike", {"axis": "lx"})
    blob = json.dumps(analysis.analyse(store, CID, "30d", NOW).to_dict())
    assert json.loads(blob)["sticks"][1]["trend"] == "worse"


def test_helpers():
    assert analysis.short_id("A4:C1:38:5B:7E:21") == "5B7E21"
    assert analysis.short_id("") == "controller"
    assert analysis.button_name("dpad_left") == "D-pad left" and analysis.button_name("weird_one") == "Weird One"
    assert analysis.when_text(NOW - 2 * DAY, NOW).endswith("12:00") and "Dec" in analysis.when_text(NOW - 9 * DAY, NOW)
    assert analysis.when_text(NOW - DAY, NOW).startswith("Yesterday")


# ------------------------------------------------------------------------------------------------ report
def seeded(store):
    fill(store, range(28, -1, -1), left_pct=2.3, right_pct=lambda d: 1.6 + 3.9 * (28 - d) / 28,
         presses={"cross": 6, "circle": 2})
    for k in range(5):
        add_run(store, NOW - (28 - 5 * k) * DAY, 8.0 - 0.3 * k)
    store.add_event(CID, NOW - 3 * DAY, "phantom", {"input": "button", "button": "circle"})
    store.add_event(CID, NOW - 2 * DAY, "spike", {"axis": "<script>alert(1)</script>"})


def test_html_report_is_self_contained_and_well_formed(store):
    seeded(store)
    s = analysis.analyse(store, CID, "30d", NOW)
    text = report.build_html(s, NOW)
    p = check_html(text)
    assert {"svg", "path", "table", "h1", "style"} <= p.tags
    assert "Right stick drifting more over 4 weeks" in text and "5B7E21" in text
    assert "phantom press" in text and "lay still" in text
    # nothing external, nothing executable
    assert not re.search(r"<script|<link|<img|<iframe|src=|href=|url\(|@import|https?://", text.replace(
        'xmlns="http://www.w3.org/2000/svg"', ""), re.I)
    assert "alert(1)" not in text.replace("&lt;script&gt;alert(1)&lt;/script&gt;", "")  # event text is escaped
    assert text.count("<svg") == 3


def test_html_report_for_empty_and_thin_data(store):
    for filler in (None, 6):
        if filler:
            fill(store, range(0, 1), per_day=filler)
        s = analysis.analyse(store, CID, "30d", NOW)
        text = report.build_html(s, NOW)
        check_html(text)
        assert ("No history recorded yet" in text) if filler is None else ("Not enough data yet" in text)


def test_csv_has_headers_and_one_row_per_minute(store, tmp_path):
    seeded(store)
    path = tmp_path / "m.csv"
    n = report.write_csv(store, CID, path)
    rows = list(csv.reader(path.open(encoding="utf-8")))
    header = rows[0]
    assert n == 29 * 30 == len(rows) - 1
    assert header[:3] == ["time", "unix_time", "seconds"]
    assert {"left_rest_x", "right_rest_iqr", "right_max_y", "l2_max", "presses_cross", "bounces_cross",
            "too_short_cross", "battery_level"} <= set(header)
    assert all(len(r) == len(header) for r in rows[1:])
    first = dict(zip(header, rows[1], strict=True))
    assert first["presses_cross"] == "6" and first["transport"] == "usb" and first["right_rest_samples"] == "120"
    assert re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d", first["time"])


def test_csv_with_no_data_has_only_headers(store, tmp_path):
    path = tmp_path / "e.csv"
    assert report.write_csv(store, CID, path) == 0
    assert len(path.read_text().splitlines()) == 1


def test_write_report_names_and_files(store, tmp_path):
    seeded(store)
    name = report.default_name(CID, NOW)
    assert name == "dualsense-health-5B7E21-2026-12-12"
    files = report.write_report(store, CID, tmp_path / "out" / f"{name}.html", "30d", json_too=True, now=NOW)
    assert [f.suffix for f in files] == [".html", ".csv", ".json"] and all(f.stat().st_size > 100 for f in files)
    assert {f.stem for f in files} == {name}
    assert not list((tmp_path / "out").glob("*.part"))
    assert json.loads(files[2].read_text())["short_id"] == "5B7E21"
    only_html = report.write_report(store, CID, tmp_path / "x.html", "7d", csv_too=False, now=NOW)
    assert [f.suffix for f in only_html] == [".html"]


def test_write_report_on_empty_store(store, tmp_path):
    files = report.write_report(store, CID, tmp_path / "empty.html", "all", json_too=True, now=NOW)
    assert len(files) == 3
    check_html(files[0].read_text(encoding="utf-8"))


# ------------------------------------------------------------------------------------------------ seed tool
def test_seed_tool_refuses_the_real_data_folder(tmp_path, monkeypatch):
    import importlib.util
    import sys
    from pathlib import Path

    tool = Path(__file__).parents[1] / "tools" / "seed_history.py"
    spec = importlib.util.spec_from_file_location("seed_history", tool)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.delenv("DSH_DATA_DIR", raising=False)
    monkeypatch.setattr("dualsense_health.storage.paths.Path.home", lambda: tmp_path)
    real = mod.real_data_dir()
    monkeypatch.setattr(sys, "argv", ["seed", str(real / "history.sqlite")])
    with pytest.raises(SystemExit) as exc:
        mod.main()
    assert "Refusing" in str(exc.value)
    out = tmp_path / "elsewhere" / "h.sqlite"
    totals = mod.seed(out, mod.DEFAULT_ID, 20)
    assert totals["minutes"] > 500
    s = analysis.analyse(HistoryStore(out), mod.DEFAULT_ID, "30d")
    assert not s.empty and s.sticks[1].level in ("good", "watch")


# ------------------------------------------------------------------------------------------------ the page
qt = pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QFileDialog  # noqa: E402

from dualsense_health.ui import theme  # noqa: E402
from dualsense_health.ui.hub import ControllerHub  # noqa: E402
from dualsense_health.ui.pages.history import HistoryPage  # noqa: E402


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setenv("DSH_REDUCED_MOTION", "1")
    a = QApplication.instance() or QApplication([])
    theme.apply(a, "dark")
    return a


def pump(app, cond, timeout=6.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return cond()


@pytest.fixture
def page_for(app, tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path / "data"))
    made = []

    def make(path):
        hub = ControllerHub()
        page = HistoryPage(hub, store_path=path)
        page.resize(1000, 600)
        made.append(page)
        return page

    yield make
    for p in made:
        p.hide()
        p._pool.waitForDone(3000)


def test_page_shows_empty_state_without_history(app, page_for, tmp_path):
    page = page_for(tmp_path / "missing.sqlite")
    page.show()
    assert pump(app, lambda: page._last_refresh > 0 and not page._busy)
    assert page.stack.currentIndex() == 0 and not page.export_btn.isEnabled()
    assert "Track in the background" in page.empty_sub.text()
    # a database that exists but holds nothing is empty too
    empty = HistoryStore(tmp_path / "e.sqlite")
    empty.close()
    page2 = page_for(tmp_path / "e.sqlite")
    page2.show()
    assert pump(app, lambda: page2._last_refresh > 0 and not page2._busy)
    assert page2.stack.currentIndex() == 0


def test_page_renders_history_and_switches_period(app, page_for, store):
    seeded(store)
    page = page_for(store.path)
    page.show()
    assert pump(app, lambda: page.summary is not None)
    assert page.stack.currentIndex() == 1 and page.export_btn.isEnabled()
    assert page.period == "30d" and page.summary.period == "30d"
    texts = [lab.text() for lab in page.findings_box.parentWidget().findChildren(type(page.empty_title))]
    assert any("Right stick drifting more over 4 weeks" in t for t in texts)
    assert page.drift.has_data() and page.runs.has_data() and page.usage.has_data()
    assert any("Last:" in t for t in texts)  # events are folded into their finding, with when it last happened
    assert page.grab().width() > 0  # paints without error in dark …
    theme.apply(app, "light")
    assert page.grab().width() > 0  # … and light
    theme.apply(app, "dark")

    page.switch.pills["7d"].click()
    assert pump(app, lambda: page.summary.period == "7d" and not page._busy)
    assert page.switch.current == "7d"
    assert all(st.trend == "unknown" for st in page.summary.sticks)  # a week can't show a trend


def test_page_does_no_work_while_hidden(app, page_for, store):
    seeded(store)
    page = page_for(store.path)
    page.show()
    assert pump(app, lambda: page.summary is not None)
    assert page._timer.isActive()
    page.hide()
    assert not page._timer.isActive()
    stamp = page._last_refresh
    page._tick()
    page.refresh_calls = 0
    assert page._last_refresh == stamp  # a tick while hidden does nothing


def test_page_export_writes_html_and_csv(app, page_for, store, tmp_path, monkeypatch):
    # the seed is pinned to NOW; pin the page's clock too, or the 30-day window drifts off the oldest days as the
    # calendar moves on (this started failing on its own a few days after NOW)
    real = analysis.analyse
    monkeypatch.setattr(analysis, "analyse", lambda store, cid, period="30d", now=None, since=None:
                        real(store, cid, period, NOW if now is None else now, since))
    real_write = report.write_report
    monkeypatch.setattr(report, "write_report",
                        lambda *a, now=None, **k: real_write(*a, now=NOW if now is None else now, **k))
    seeded(store)
    page = page_for(store.path)
    page.show()
    assert pump(app, lambda: page.summary is not None)
    target = tmp_path / "exports" / "my-report"  # no suffix: the page adds .html
    target.parent.mkdir()
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(target), ""))
    page.export_btn.click()
    assert pump(app, lambda: page.last_export and page.export_btn.isEnabled())
    html_file, csv_file = page.last_export
    assert html_file.name == "my-report.html" and csv_file.name == "my-report.csv"
    check_html(html_file.read_text(encoding="utf-8"))
    assert len(csv_file.read_text().splitlines()) == page.summary.minutes + 1 > 800
    assert "Saved my-report.html" in page.hint.text()
    # cancelling the dialog does nothing
    page.last_export = []
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: ("", ""))
    page.export_btn.click()
    assert page.last_export == []


def test_page_survives_a_damaged_database(app, page_for, tmp_path):
    bad = tmp_path / "bad.sqlite"
    bad.write_bytes(b"not a database at all" * 40)
    page = page_for(bad)
    page.show()
    assert pump(app, lambda: page._last_refresh > 0 and not page._busy)
    assert page.stack.currentIndex() == 0  # empty state, no crash
    assert list(tmp_path.glob("bad.sqlite.corrupt-*")), "§59: the damaged file is kept aside, a backup/fresh one opens"
