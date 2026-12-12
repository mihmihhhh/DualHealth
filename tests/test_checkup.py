"""Checkup (§42): the grade rules on their own, and the whole guided minute on the simulated controller, with a
healthy controller, a dead actuator, skipped steps, Stop and an unplug."""

from __future__ import annotations

import math
import time

import pytest

from dualsense_health.diagnostics import checkup as cu


def items(*verdicts, kind="drift"):
    return [cu.Item(kind, f"x{i}", v, "") for i, v in enumerate(verdicts)]


def test_grades():
    assert cu.Result(items("good", "good", "good")).grade == "A"
    assert cu.Result(items("good", "good", "watch", "good", "good")).grade == "B"
    assert cu.Result(items(*["good"] * 12, "bad")).grade == "C", "one broken part is never averaged away"
    assert cu.Result(items("watch", "watch")).grade == "D"
    assert cu.Result(items("bad", "bad", "watch")).grade == "F"
    assert cu.Result(items("info", "info")).grade == "–" and cu.Result(items("info")).score is None
    assert cu.Result(items("good", "info")).grade == "A", "skipped steps don't count against you"


def test_fix_links_and_headline():
    r = cu.Result([cu.Item("drift", "Left stick drift", "watch", "5.2% off centre"),
                   cu.Item("vibration", "Right vibration motor", "bad", "not moving"),
                   cu.Item("buttons", "Buttons", "info", "not finished")])
    assert [i.fix_page for i in r.items] == ["Sticks", "Haptics", None]
    assert r.headline == "2 to look at: left stick drift, right vibration motor. 1 not checked."


def test_buttons_item():
    everything = set(cu.REQUIRED_BUTTONS)
    assert cu.buttons_item(everything, False).verdict == "good"
    two_missing = everything - {"mute", "dpad_left"}
    it = cu.buttons_item(two_missing, False)
    assert it.verdict == "watch" and "Mute" in it.detail and "D-pad left" in it.detail
    assert cu.buttons_item({"cross"}, False).verdict == "info"  # barely started: not a fault
    assert cu.buttons_item(two_missing, True).verdict == "info"  # skipped


# ---------------------------------------------------------------------------------------------- the real flow (sim)
pytest.importorskip("PySide6")


@pytest.fixture
def driver(tmp_path, monkeypatch):
    from dualsense_health.sim import device as simdev
    from dualsense_health.sim.driver import AppDriver

    simdev.SIM_NVM.clear()
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    made = []

    def make(scenario="healthy"):
        d = AppDriver(scenario)
        made.append(d)
        return d

    yield make
    for d in made:
        d.close()


def play_along(d, page, until_s=60.0):
    """Do what the instructions say, step by step, like a person would."""
    got = {}
    page.checkup.finished.connect(lambda r: got.setdefault("r", r))
    page.checkup.failed.connect(lambda t: got.setdefault("f", t))
    page._checkup_clicked()
    end = time.monotonic() + until_s
    done_step = set()
    while not got and time.monotonic() < end:
        phase = getattr(page.checkup, "_phase", "")
        if phase == "sticks":
            a = time.monotonic() * 6
            for side in ("left", "right"):
                d.sim.move_stick(side, math.cos(a), math.sin(a))
        elif phase == "buttons" and "buttons" not in done_step:
            for side in ("left", "right"):
                d.sim.release_stick(side)
            for b in cu.REQUIRED_BUTTONS:
                if b in ("l3", "r3"):
                    continue  # pressed below via the simulator's stick click
                d.sim.press(b, 60)
                d.pump(0.12)
            d.sim.press("l3", 60)
            d.pump(0.12)
            d.sim.press("r3", 60)
            done_step.add("buttons")
        elif phase == "triggers" and "triggers" not in done_step:
            for v in (80, 180, 255, 255, 120, 0, 0):
                d.sim.set_triggers(v, v)
                d.pump(0.15)
            done_step.add("triggers")
        d.pump(0.05)
    return got


def test_a_healthy_controller_gets_an_a(driver):
    d = driver()
    d.pump(1)
    page = d.page("Overview")
    got = play_along(d, page)
    r = got.get("r")
    assert r is not None, got.get("f")
    assert r.grade in ("A", "B"), [(i.name, i.verdict, i.result) for i in r.items]
    assert {i.kind for i in r.items} >= {"internals", "drift", "vibration", "motor", "range", "buttons", "triggers"}
    assert d.hub.output.rumble_left == 0 and d.hub.output.rumble_right == 0, "outputs are put back"
    assert page.results.isVisible() and page.step_title.text().startswith("Grade")
    from dualsense_health.storage.history import HistoryStore

    assert [e["kind"] for e in HistoryStore().events(d.hub.info.mac)].count("checkup") == 1


def test_a_dead_actuator_caps_the_grade_and_links_to_its_fix(driver):
    d = driver("dead-rumble")
    d.pump(1)
    page = d.page("Overview")
    r = play_along(d, page)["r"]
    dead = [i for i in r.items if i.kind == "vibration" and i.verdict == "bad"]
    assert dead and dead[0].fix_page == "Haptics"
    assert r.grade not in ("A", "B")


def test_skipping_the_hands_on_steps_still_gives_an_honest_result(driver):
    d = driver()
    d.pump(1)
    page = d.page("Overview")
    got = {}
    page.checkup.finished.connect(lambda r: got.setdefault("r", r))
    page._checkup_clicked()
    end = time.monotonic() + 40
    while not got and time.monotonic() < end:
        if page.skip_btn.isVisible():
            page.checkup.skip()
        d.pump(0.1)
    r = got["r"]
    assert [i.verdict for i in r.items if i.kind in ("range", "buttons", "triggers")] == ["info"] * 5
    assert "not checked" in r.headline


def test_stop_and_unplug(driver):
    d = driver()
    d.pump(1)
    page = d.page("Overview")
    page._checkup_clicked()
    d.pump(5)  # in the vibration or motor step
    page._checkup_clicked()  # Stop
    d.pump(0.3)
    assert not page.checkup.running and "stopped" in page.check_status.text().lower()
    assert d.hub.output.rumble_left == 0 and d.hub.output.rumble_right == 0
    page._checkup_clicked()
    d.pump(1)
    d.sim.unplug()
    d.pump(2)
    assert not page.checkup.running and "disconnected" in page.check_status.text().lower()


def test_history_shows_the_latest_grade_and_a_drop(tmp_path):
    from dualsense_health.health import analysis
    from dualsense_health.storage.history import HistoryStore
    from tests.test_history import CID, DAY, NOW, fill

    store = HistoryStore(tmp_path / "h.sqlite")
    fill(store, range(5, -1, -1))
    for k, grade in enumerate(("A", "C")):
        store.add_event(CID, NOW - (2 - k) * DAY, "checkup", {"grade": grade, "headline": "x"})
    s = analysis.analyse(store, CID, "30d", now=NOW)
    (f,) = [f for f in s.findings if f.key == "checkup"]
    assert f.text.startswith("Checkup: grade C") and f.level == "watch" and "Down from A" in f.detail
    store.close()
