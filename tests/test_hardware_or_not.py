"""Hardware or not? (§53): every result says whether it's fixable here, the setup, or the controller itself."""

from __future__ import annotations

import pytest

from dualsense_health.diagnostics import cause as cz
from dualsense_health.diagnostics import checkup as cu
from dualsense_health.diagnostics import internals as ic
from dualsense_health.diagnostics.actuators import ActuatorResult
from dualsense_health.diagnostics.sticks import Verdict, analyse_circularity, analyse_rest, analyse_returns
from dualsense_health.diagnostics.trigger_motor import MotorResult, MotorStep
from dualsense_health.diagnostics.triggers import analyse_trigger

H, F, S, U, N = cz.Cause.HARDWARE, cz.Cause.FIXABLE, cz.Cause.SETUP, cz.Cause.UNSURE, cz.Cause.NONE


def rest_sample(sticks=(128, 128, 128, 128), triggers=(0, 0), down=0, accel=(0, 8192, 0), gyro=(0, 0, 0)):
    return ic.RestSample(1, 0, (0, 1, 0), (0, 0, 0), accel, gyro, sticks, triggers, down)


# ---------------------------------------------------------------------------------------------- sticks
def test_black_controller_right_stick_is_hardware():
    d = cz.for_rest("Right", analyse_rest([(0, 125)] * 500))
    assert d.cause is H and "sensor" in d.why and "replacement" in d.next_step


def test_a_steady_offset_is_calibration():
    d = cz.for_rest("Left", analyse_rest([(136, 128)] * 500))
    assert d.cause is F and "fine-tune" in d.next_step


def test_heavy_jitter_is_a_worn_track():
    pts = [(128 + (12 if i % 2 else -12), 128) for i in range(500)]
    assert cz.for_rest("Left", analyse_rest(pts)).cause is H


def test_moved_is_unsure_and_healthy_is_none():
    assert cz.for_rest("Left", analyse_rest([(140, 128)] * 50, gyro_dps=[200.0] * 50)).cause is U
    assert cz.for_rest("Left", analyse_rest([(128, 128)] * 500)).cause is N


def _flicks(landings):
    pts = []
    for lx, ly in landings:
        pts += [(250, 128)] * 5 + [(lx, ly)] * 80
    return pts


def test_spring_same_spot_vs_different_spots():
    assert cz.for_returns("Right", analyse_returns(_flicks([(135, 128)] * 6))).cause is F
    scattered = [(128 + dx, 128 + dy) for dx, dy in ((9, 0), (-9, 0), (0, 9), (0, -9), (7, 7), (-7, -7))]
    assert cz.for_returns("Right", analyse_returns(_flicks(scattered))).cause is H
    assert cz.for_returns("Right", analyse_returns(_flicks([(128, 128)]))).cause is U  # one flick isn't enough


def test_short_range_is_calibration_first_then_hardware():
    import math

    pts = [(round(128 + 90 * math.cos(a / 50)), round(128 + 90 * math.sin(a / 50))) for a in range(400)]
    r = analyse_circularity(pts)
    assert r.verdict is not Verdict.GOOD
    assert cz.for_range("Left", r).cause is F
    assert cz.for_range("Left", r, recalibrated=True).cause is H


# ---------------------------------------------------------------------------------------------- the rest
def test_vibration_motor():
    assert cz.for_actuator(ActuatorResult("Left", 2, 2, Verdict.BAD)).cause is H
    assert cz.for_actuator(ActuatorResult("Left", 2, 6, Verdict.WATCH)).cause is U


def test_trigger_motor_that_never_moves_checks_other_apps_first():
    steps = (MotorStep(3, 9, None), MotorStep(6, 9, None))
    d = cz.for_motor(MotorResult("L2", steps, 0, None, Verdict.BAD))
    assert d.cause is U and "Steam" in d.next_step
    missed = (MotorStep(3, 3, 0.1), MotorStep(6, 9, None))
    assert cz.for_motor(MotorResult("L2", missed, 1, 0.1, Verdict.BAD)).cause is H


def test_trigger_that_doesnt_return_is_hardware():
    vals = [(v, v > 120) for v in list(range(40, 256, 5)) + [255] + list(range(255, 40, -5))]  # never back to 0
    assert cz.for_trigger(analyse_trigger(vals, "R2")).cause is H


def test_bouncing_button():
    v, text = "bad", "Cross: you tapped about 10 times but it registered 14, with 4 bounce(s) and 0 impossibly short"
    assert cz.for_button("Cross", v, text).cause is H
    assert cz.for_button("Cross", "watch", "Cross wasn't pressed. Start the test").cause is U


# ---------------------------------------------------------------------------------------------- internal check
def test_internal_check_names_the_hardware_fault_at_the_end():
    rest = [rest_sample(sticks=(130, 124, 0, 125)) for _ in range(300)]
    inputs = ic.inputs_check(rest)
    d = cz.for_check(inputs)
    assert d.cause is H
    rep = ic.Report([ic.Check("link", "Report timing", "good", "ok"), inputs])
    assert rep.hardware_summary.startswith("Hardware or not? Hardware:") and "Sticks" in rep.hardware_summary
    assert rep.to_dict()["hardware"] == rep.hardware_summary


def test_link_problems_are_not_the_controller():
    c = ic.Check("link", "Report timing", "bad", "5% lost", "", {"lost_pct": 5})
    assert cz.for_check(c).cause is S
    summary = cz.summarise([cz.for_check(c)])
    assert "No hardware fault found" in summary and "Not the controller" in summary


def test_memory_that_doesnt_hold_is_hardware_and_unfinished_save_is_fixable():
    assert cz.for_check(ic.Check("memory", "Calibration memory", "bad", "reads differ")).cause is H
    assert cz.for_check(ic.Check("storage", "Permanent memory", "watch", "left open")).cause is F


def test_all_healthy_says_so():
    assert "Nothing wrong found" in cz.summarise([cz.Diagnosis("x", N)])


# ---------------------------------------------------------------------------------------------- checkup
def test_checkup_result_carries_the_answer():
    items = [cu.Item("drift", "Right stick drift", "bad", "100% off centre")
             .with_diagnosis(cz.for_rest("Right", analyse_rest([(0, 125)] * 300))),
             cu.Item("vibration", "Left vibration motor", "good", "works"),
             cu.buttons_item(set(cu.REQUIRED_BUTTONS) - {"r3"}, skipped=False)]
    res = cu.Result(items)
    assert items[0].cause == "hardware" and items[0].cause_note.startswith("Hardware:")
    assert items[2].cause == "hardware" and "R3" in items[2].cause_note
    assert "Right stick drift" in res.hardware_summary and res.to_dict()["hardware"]


def test_dashboard_shows_the_hardware_row(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    from dualsense_health.sim.driver import AppDriver
    from dualsense_health.ui.pages.common import VerdictRow

    d = AppDriver("healthy")
    try:
        page = d.page("Overview")
        rest = [rest_sample(sticks=(130, 124, 0, 125)) for _ in range(300)]
        page._on_report(ic.Report([ic.inputs_check(rest)]))
        d.pump(0.2)
        texts = [" ".join(lbl.text() for lbl in r.findChildren(type(page.check_status)))
                 for r in page.findChildren(VerdictRow)]
        assert any("Hardware or not?" in t for t in texts)
        assert any("needs a repair" in t for t in texts)
    finally:
        d.close()
