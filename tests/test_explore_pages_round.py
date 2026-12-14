"""Fix round after the 2026-12-13 UX exploration, pages Buttons / Triggers / Haptics / Touch & motion / History /
Overview: one idle line under the hero (#5/#9), labelled capsules (#10), no shifting hero on Triggers (#11),
a centred History (#13/#14), a tidy Checkup result (#16), Buttons column (#19), tilt dial (#27), no blue (#8)."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from dualsense_health.diagnostics import checkup as cu  # noqa: E402
from dualsense_health.sim.driver import AppDriver  # noqa: E402
from dualsense_health.ui.pages import history as hist  # noqa: E402


@pytest.fixture
def driver(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    made = []

    def make(scenario="healthy", size=(1280, 820)):
        d = AppDriver(scenario, size=size)
        made.append(d)
        return d

    yield make
    for d in made:
        d.close()


def _top(w, ref):
    return w.mapTo(ref, w.rect().topLeft()).y()


# ------------------------------------------------------------------------------------------------ #5 / #9
IDLE = {"Triggers": "Pick an effect, then press a trigger", "Haptics": "Put it on a table, then Check actuators",
        "Touch & motion": "Touch the pad"}


@pytest.mark.parametrize("name", list(IDLE))
def test_each_idle_page_has_one_quiet_line_under_its_hero(driver, name):
    d = driver()
    page = d.page(name)
    d.pump(0.4)
    idle = page.flash.idle
    assert idle is not None and idle.text() == IDLE[name] and idle.isVisible()
    hero = {"Triggers": lambda: page.ui["l2"]["glyph"], "Haptics": lambda: page.view,
            "Touch & motion": lambda: page.pad}[name]()
    assert _top(idle, page) > _top(hero, page) + hero.height() - 2, "the line sits under the hero"
    page._say("Something is happening.")
    assert not idle.isVisible() and page.status.text()  # the live line takes the same slot
    page._say("")
    assert idle.isVisible()


def test_nothing_sits_above_the_hero(driver):
    """The reserved 36 px instruction line on top is gone: no label (even an empty, reserved one) is above the hero."""
    from PySide6.QtWidgets import QLabel

    d = driver()
    for name, hero in (("Buttons", lambda p: p.ctrl), ("Haptics", lambda p: p.view),
                       ("Touch & motion", lambda p: p.pad), ("Triggers", lambda p: p.ui["l2"]["glyph"])):
        page = d.page(name)
        d.pump(0.3)
        top = _top(hero(page), page)
        above = [lab.text() for lab in page.findChildren(QLabel)
                 if lab.isVisible() and lab.text() and _top(lab, page) < top - 2]
        assert above == [], (name, above)


def test_dead_hint_objects_are_gone_on_my_pages(driver):
    d = driver()
    for name in ("Buttons", "Triggers", "Haptics", "Touch & motion", "Overview"):
        assert not hasattr(d.page(name), "hint"), name


# ------------------------------------------------------------------------------------------------ #10
def test_haptics_idle_has_no_dev_string_and_names_the_capsules(driver):
    d = driver()
    page = d.page("Haptics")
    d.pump(0.3)
    assert page.hd_chip.text() == "" or "not simulated" not in page.hd_chip.text()
    cy, half, name_y = page.view.geometry_for()
    assert name_y > cy + half, "LEFT / RIGHT are drawn under the capsules"
    page.view.set_level("left", 0.8)
    d.pump(0.1)
    assert page.view.level["left"] == pytest.approx(0.8)  # the level fills the capsule (painted, no label to read)
    page.view.set_level("left", 0)


def test_haptics_says_not_simulated_only_when_hd_is_tried(driver):
    d = driver()
    page = d.page("Haptics")
    from dualsense_health.haptics import waveforms

    page.hd(next(iter(waveforms.PATTERNS)))
    assert "not simulated" in page.hd_chip.text()


# ------------------------------------------------------------------------------------------------ #11
def _glyph_box(page):
    g = page.ui["l2"]["glyph"]
    value = page.ui["l2"]["value"]
    return (g.mapTo(page, g.rect().topLeft()).y(), g.height(), value.mapTo(page, value.rect().topLeft()).y())


def test_triggers_hero_never_shifts(driver):
    d = driver()
    page = d.page("Triggers")
    d.pump(0.4)
    before = _glyph_box(page)
    page.toggle_custom()
    page.mode.setCurrentText("Ramp (slope)")  # the 2-row editor
    d.pump(0.3)
    assert _glyph_box(page) == before
    page.toggle_custom()
    page.start_motor_test()
    d.pump(8)
    assert page.ui["l2"]["mverdict"].text()
    assert _glyph_box(page) == before, "the chips row was reserved from the start"


def test_triggers_glyph_is_bigger_and_says_start_point(driver):
    d = driver()
    page = d.page("Triggers")
    d.pump(0.4)
    assert page.ui["l2"]["glyph"].height() > 170
    names = [lab for _s, _v, lab in page.sliders]
    assert "Start point" in names and not any("zone" in n.lower() for n in names)


def test_triggers_lone_third_slider_is_centred(driver):
    d = driver()
    page = d.page("Triggers")
    page.toggle_custom()
    page.mode.setCurrentText("Gun trigger")  # 3 sliders: 2 + 1
    d.pump(0.4)
    grid = page.sliders_box
    lone = grid.itemAtPosition(1, 0)
    assert lone is not None and grid.itemAtPosition(1, 1) is lone, "the lone slider spans both columns"
    cell = lone.widget()
    mid = cell.mapTo(page, cell.rect().center()).x()
    assert abs(mid - page.width() / 2) < 24


# ------------------------------------------------------------------------------------------------ #19
def test_wrong_button_bounce_says_retest_not_worth_a_look(driver):
    d = driver()
    page = d.page("Buttons")
    page.toggle_bounce()
    for _ in range(4):
        d.sim.press("cross", 60)
        d.pump(0.12)
    for _ in range(3):
        d.sim.press("circle", 60)
        d.pump(0.12)
    d.pump(0.3)
    page.toggle_bounce()
    d.pump(0.2)
    assert "retest" in page.bounce_result.text() and "worth a look" not in page.bounce_result.text()


def test_missing_buttons_pulse_instead_of_a_text_list(driver):
    d = driver()
    page = d.page("Buttons")
    from dualsense_health.ui.pages.buttons import BUTTONS

    keys = [k for k, _n in BUTTONS]
    for k in keys[:-3]:
        d.sim.press(k, 60)
        d.pump(0.1)
    d.pump(0.5)
    assert sorted(page.ctrl.missing) == sorted(keys[-3:])
    assert not hasattr(page, "missing")  # no "Still to press: …" line
    assert "Still to press" in page.count.toolTip()


def test_buttons_column_counter_sits_right_under_the_drawing(driver):
    d = driver()
    page = d.page("Buttons")
    d.pump(0.4)
    gap = _top(page.count, page) - (_top(page.ctrl, page) + page.ctrl.height())
    assert gap < 40


# ------------------------------------------------------------------------------------------------ #27
def test_touch_pad_and_tilt_dial_are_one_centred_pair(driver):
    d = driver()
    page = d.page("Touch & motion")
    d.pump(0.5)
    left = page.pad.mapTo(page, page.pad.rect().topLeft()).x()
    right = page.dial.mapTo(page, page.dial.rect().topRight()).x()
    assert abs((left + right) / 2 - page.width() / 2) < 8
    assert not hasattr(page, "live_motion")
    d.sim.set_triggers(0, 0)
    d.pump(1.0)
    assert "Accelerometer" in page.dial.toolTip() and "°/s" in page.dial.toolTip()


# ------------------------------------------------------------------------------------------------ #8
def test_no_blue_in_my_pages(driver):
    from dualsense_health.ui import theme

    assert hist._Chart.colour("text").name() == theme.TEXT.lower()
    assert hist._Chart.colour("grey") != hist._Chart.colour("text")
    d = driver()
    page = d.page("History")
    for chart in (page.drift, page.runs, page.usage):
        for _text, key in chart.legend:
            assert key in ("text", "grey", "soft"), key


# ------------------------------------------------------------------------------------------------ #13 / #14
def test_history_is_a_centred_page_with_a_max_width(tmp_path, monkeypatch):
    import subprocess
    import sys
    from pathlib import Path

    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    tool = Path(__file__).resolve().parent.parent / "tools" / "seed_history.py"
    subprocess.run([sys.executable, str(tool), str(tmp_path / "history.sqlite"), "--fresh", "--id",
                    "00:00:5E:00:53:01"], check=True, capture_output=True)
    d = AppDriver("healthy", size=(1920, 1080))
    try:
        page = d.page("History")
        for _ in range(60):
            d.pump(0.1)
            if page.stack.currentIndex() == 1:
                break
        d.pump(0.4)
        assert page.stack.currentIndex() == 1
        inner = page.inner
        assert inner.width() <= hist.PAGE_MAX
        mid = inner.mapTo(page, inner.rect().center()).x()
        assert abs(mid - page.width() / 2) < 4
        # the dot stays fixed to its text, whatever the width
        for i in range(page.findings_box.count()):
            w = page.findings_box.itemAt(i).widget()
            if isinstance(w, hist._Finding):
                text = w.labels[0]
                assert text.mapTo(w, text.rect().topLeft()).x() < 40, "the text starts right next to its dot"
        # symmetric columns
        left_x = page.findings_box.parentWidget().mapTo(page, page.findings_box.parentWidget().rect().topLeft()).x()
        right_gap = page.width() - (page.drift.mapTo(page, page.drift.rect().topRight()).x())
        assert abs(left_x - right_gap) < 40
        # Export is in the page's own header, pinned above the scrolling charts (owner, 2026-12-14: always on the
        # right, reachable without scrolling): not a floating pill over a chart, not in the action row
        assert page.head.isAncestorOf(page.export_btn) and not page.content.isAncestorOf(page.export_btn)
        assert page.actions.findChildren(type(page.export_btn)) == []
    finally:
        d.close()


# ------------------------------------------------------------------------------------------------ #16 / #18
def test_checkup_result_is_a_short_centred_block(driver):
    d = driver()
    page = d.page("Overview")
    items = [cu.Item("internals", "Internals", "good", "fine", ""),
             cu.Item("drift", "Left stick drift", "watch", "3.1% off centre", "It rests off centre."),
             cu.Item("vibration", "Left vibration motor", "good", "works", ""),
             cu.Item("vibration", "Right vibration motor", "good", "works", ""),
             cu.Item("range", "Left stick range", "info", "not finished"),
             cu.Item("buttons", "Buttons", "info", "not checked")]
    page._on_checkup(cu.Result(items))
    d.pump(0.4)
    assert page.step_title.text() == "Grade B · 2 skipped"
    assert "not checked" not in page.check_status.text()
    texts = [lab.text() for lab in page.results.findChildren(type(page.step_title))]
    assert "3 fine" in texts and "2 skipped" in texts
    assert not any(t.startswith("Fine:") or t.startswith("Not checked:") for t in texts)
    mid = page.results.mapTo(page, page.results.rect().center()).x()
    assert abs(mid - page.width() / 2) < 4


def test_starting_a_checkup_does_not_reflow_the_hero(driver):
    d = driver()
    page = d.page("Overview")
    d.pump(0.5)
    before = (page.orbit.geometry(), page.status_stack.geometry())
    page._checkup_clicked()
    d.pump(0.6)
    assert (page.orbit.geometry(), page.status_stack.geometry()) == before
    page.checkup.stop()
    d.pump(0.3)
