"""Hands-on tests tell you when you're not doing it right (owner, 2026-12-13, on the Windows PC: "this test doesn't
let the user know if they did it wrong"). Forgiving about precision, explicit about mistakes."""

from __future__ import annotations

import pytest

from dualsense_health.diagnostics.buttons import ButtonStats, chatter_summary
from dualsense_health.ui.pages.calibrate_card import direction_name, flick_status


# ------------------------------------------------------------------------------------------ pure rules
def test_corner_flicks_are_forgiving_but_not_blind():
    assert flick_status((0.2, -0.3, -0.3), "top-left") == "waiting"  # not far enough yet
    assert flick_status((1.0, -0.71, -0.71), "top-left") == "ok"  # spot on
    assert flick_status((1.0, -0.95, -0.3), "top-left") == "ok"  # mostly left, a bit up: a thumb is not a ruler
    assert flick_status((1.0, 0.0, -1.0), "top-left") == "ok"  # straight up still sits in the wide wedge
    assert flick_status((1.0, 0.71, 0.71), "top-left") == "wrong"  # the opposite corner
    assert flick_status((1.0, 0.71, -0.71), "top-left") == "wrong"  # the other top corner


def test_direction_words():
    assert direction_name(0.71, 0.71) == "to the bottom-right"
    assert direction_name(-0.71, -0.71) == "to the top-left"
    assert direction_name(0.0, -1.0) == "up"
    assert direction_name(-1.0, 0.0) == "to the left"


def _stats(presses, chatter=0, short=0):
    return ButtonStats(presses, chatter, short, 0, presses * 80.0, 90.0)


def test_bounce_verdict_never_depends_on_counting_exactly():
    assert chatter_summary("Cross", 20, _stats(26))[0] == "good"  # tapped more than 20: fine, no bounce
    assert chatter_summary("Cross", 20, _stats(14))[0] == "good"  # fewer, but enough to judge
    verdict, text = chatter_summary("Cross", 20, _stats(5))
    assert verdict == "watch" and "not enough" in text  # too few to say anything: retest, not "missed presses"
    assert chatter_summary("Cross", 20, _stats(20, chatter=2))[0] == "bad"  # the real fault


# ------------------------------------------------------------------------------------------ in the app (sim)
pytest.importorskip("PySide6")


@pytest.fixture
def driver(monkeypatch, tmp_path):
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


def _start_wizard(d):
    page = d.page("Sticks")
    card = page.calibrate
    page._open_flow(card, card.advance)
    d.pump(3.6)
    assert card._stage == "corners" and card._index == 0
    return card


def test_wizard_names_the_stick_that_went_the_wrong_way(driver):
    d = driver("offset")
    card = _start_wizard(d)
    d.sim.flick_from("left", "top-left")
    d.sim.flick_from("right", "bottom-right")  # wrong corner
    d.pump(1.2)
    assert card._index == 0, "nothing sampled from a wrong flick"
    assert "right stick went to the bottom-right" in card.step.text() and "top-left" in card.step.text()
    d.sim.flick_from("right", "top-left")
    d.pump(1.5)
    assert card._index == 1, "a corrected flick samples and moves on"


def test_wizard_waits_for_the_second_stick(driver):
    d = driver("offset")
    card = _start_wizard(d)
    d.sim.flick_from("left", "top-left")
    d.pump(1.2)
    assert card._index == 0 and "right stick too" in card.step.text()
    assert "Left ✓" in card.result.text()
    d.sim.flick_from("right", "top-left")
    d.pump(1.5)
    assert card._index == 1


def test_range_check_half_circle_is_a_retest_not_a_weak_stick(driver):
    import math

    d = driver()
    page = d.page("Sticks")
    page.toggle_circ()
    for i in range(30):  # half a circle on both sticks
        a = math.pi * i / 30
        d.sim.move_stick("left", math.cos(a), -math.sin(a))
        d.sim.move_stick("right", math.cos(a), -math.sin(a))
        d.pump(0.05)
    assert "Left" in page.status.text() and "%" in page.status.text()  # live progress while circling
    d.sim.release_stick("left")
    d.sim.release_stick("right")
    page.toggle_circ()
    d.pump(0.2)
    assert "retest" in page.cards["left"]["circ"].text() and "whole edge" in page.status.text()  # (#22 wording)


def test_bounce_shows_a_live_count_and_the_wrong_button(driver):
    d = driver()
    page = d.page("Buttons")
    page.toggle_bounce()
    for _ in range(4):
        d.sim.press("cross", 60)
        d.pump(0.12)
    d.pump(0.3)
    assert "Cross" in page.instruction.text() and "4" in page.instruction.text()
    for _ in range(3):
        d.sim.press("circle", 60)
        d.pump(0.12)
    d.pump(0.3)
    assert "only one button" in page.instruction.text()
    page.toggle_bounce()


def test_motor_check_notices_a_finger_on_the_trigger(driver):
    d = driver()
    page = d.page("Triggers")
    page.start_motor_test()
    d.sim.set_triggers(l2=120)
    d.pump(7)
    d.sim.set_triggers(l2=0)
    assert "retest" in page.ui["l2"]["mverdict"].text() and "pressed during the check" in page.status.text()


def test_haptics_check_notices_a_controller_in_the_hand(driver, monkeypatch):
    from dualsense_health.ui.pages import haptics

    d = driver()
    page = d.page("Haptics")
    monkeypatch.setattr(haptics, "vibration_mg", lambda samples: 40.0)  # a hand never rests like a table
    page.start_check()
    d.pump(4.5)
    assert "retest" in page.result["left"].text() and "wasn't still" in page.status.text()
