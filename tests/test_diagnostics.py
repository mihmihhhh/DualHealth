import math

from dualsense_health.diagnostics.sticks import Verdict, analyse_circularity, analyse_rest
from dualsense_health.diagnostics.triggers import analyse_trigger


def test_rest_owner_left_stick_is_watch_not_bad():
    r = analyse_rest([(127, 133)] * 700)
    assert r.direction == "down"
    assert 3.8 < r.offset_pct < 4.2
    assert r.jitter_pct == 0
    assert r.verdict is Verdict.GOOD  # 4.3 % is under the 5 % game-deadzone line


def test_rest_large_offset_is_bad():
    assert analyse_rest([(128, 145)] * 100).verdict is Verdict.BAD


def test_rest_jitter_is_flagged():
    pts = [(128, 128), (128, 132)] * 50
    r = analyse_rest(pts)
    assert r.jitter_pct > 1 and r.verdict in (Verdict.WATCH, Verdict.BAD)


def circle(radius: float, n: int = 720):
    for i in range(n):
        a = 2 * math.pi * i / n
        x = 127.5 + radius * 127.5 * math.cos(a)
        y = 127.5 - radius * 127.5 * math.sin(a)
        yield (max(0, min(255, round(x))), max(0, min(255, round(y))))


def test_perfect_circle_is_good():
    r = analyse_circularity(list(circle(1.0)))
    assert r.coverage_pct == 100 and r.error_pct < 3 and r.verdict is Verdict.GOOD


def test_weak_sector_is_detected():
    def angle(p):
        return math.degrees(math.atan2(127.5 - p[1], p[0] - 127.5)) % 360

    pts = [p for p in circle(1.0) if not 100 < angle(p) < 130]
    pts += list(circle(0.8))[100 * 2 : 130 * 2]
    r = analyse_circularity(pts)
    assert r.verdict is Verdict.BAD and 95 <= r.weakest_angle_deg <= 135


def test_incomplete_rotation_is_watch():
    r = analyse_circularity(list(circle(1.0))[:200])
    assert r.coverage_pct < 90 and r.verdict is Verdict.WATCH


def test_trigger_full_range_good():
    s = [(v, v > 200) for v in list(range(0, 256, 4)) + [255] + list(range(255, -1, -4)) + [0]]
    r = analyse_trigger(s)
    assert r.full_press_reached and r.release_clean and r.verdict is Verdict.GOOD
    assert r.digital_threshold is not None and r.digital_threshold > 200


def test_trigger_short_range_bad():
    r = analyse_trigger([(v, False) for v in range(0, 200, 5)])
    assert not r.full_press_reached and r.verdict is Verdict.BAD


def test_fast_presses_are_not_dead_spots():
    # very fast: 0 → 255 in 4 reports, three times
    cycle = [(0, False), (90, False), (180, False), (255, True), (255, True), (120, False), (0, False), (0, False)]
    r = analyse_trigger(cycle * 3, "L2")
    assert r.gaps == 0 and r.presses == 3 and r.verdict is Verdict.GOOD
    assert r.summary().startswith("L2 works")


def test_real_dead_band_while_slow_is_flagged():
    slow = list(range(0, 100, 2)) + list(range(160, 256, 2)) + [255] + list(range(255, -1, -3)) + [0]
    r = analyse_trigger([(v, v > 200) for v in slow * 5], "R2")
    assert r.gaps >= 5 and r.verdict is Verdict.WATCH and "dead spot" in r.summary()


def test_not_pressed_summary():
    r = analyse_trigger([(0, False)] * 50, "R2")
    assert "wasn't pressed" in r.summary()


def test_motor_healthy():
    from dualsense_health.diagnostics.trigger_motor import MotorStep, analyse_motor, expected_stop

    r = analyse_motor("R2", [MotorStep(z, expected_stop(z), 0.05) for z in range(1, 10)])
    assert r.verdict is Verdict.GOOD and r.summary().startswith("R2 motor works")


def test_motor_dead():
    from dualsense_health.diagnostics.trigger_motor import MotorStep, analyse_motor

    r = analyse_motor("L2", [MotorStep(z, 9, None) for z in range(1, 10)])
    assert r.verdict is Verdict.BAD and "didn't move" in r.summary()


def test_motor_slow_is_watch():
    from dualsense_health.diagnostics.trigger_motor import MotorStep, analyse_motor, expected_stop

    r = analyse_motor("L2", [MotorStep(z, expected_stop(z), 0.35) for z in range(1, 10)])
    assert r.verdict is Verdict.WATCH


def test_motor_reached_accepts_both_approach_directions():
    from dualsense_health.diagnostics.trigger_motor import reached

    assert reached(1, 0) and reached(1, 1) and not reached(1, 9) and not reached(5, 3)
    assert reached(9, 8) and not reached(9, 9)  # parked arm never counts


def test_rest_summary_and_deadzone():
    r = analyse_rest([(127, 133)] * 700, gyro_dps=[0.2] * 700)
    assert not r.touched and r.suggested_deadzone_pct == 5
    assert "No drift" in r.summary("Left stick") and "5%" in r.summary("Left stick")


def test_rest_touched_by_gyro():
    r = analyse_rest([(128, 128)] * 100, gyro_dps=[0.1] * 90 + [12.0] * 10)
    assert r.touched and "moved" in r.summary("Left stick")


def test_chatter_detection():
    from dualsense_health.diagnostics.buttons import ButtonTracker, chatter_summary
    from tests.helpers import state_with_buttons

    tr = ButtonTracker()
    t = 0.0
    seq = []
    for _ in range(20):  # 20 clean taps: 80 ms down, 120 ms up
        seq += [(True, 0.08), (False, 0.12)]
    seq += [(True, 0.004), (False, 0.008), (True, 0.06), (False, 0.1)]  # 4 ms press then bounce 8 ms later
    for down, dur in seq:
        tr.feed(state_with_buttons(cross=down), t)
        t += dur
    st = tr.snapshot()["cross"]
    assert st.presses == 22 and st.chatter == 1 and st.too_short == 1
    verdict, text = chatter_summary("✕ Cross", 20, st)
    assert verdict == "bad" and "bounce" in text


def test_motion_good_and_moved():
    from dualsense_health.diagnostics.motion import analyse_motion

    r = analyse_motion([(0.1, -0.05, 0.02)] * 100, [(0.0, 1.0, 0.1)] * 100)
    assert r.verdict is Verdict.GOOD and not r.moved
    moved = analyse_motion([(0.1, 0, 0)] * 50 + [(40, 20, 5)] * 50, [(0, 1, 0)] * 100)
    assert moved.moved


def test_touchpad_coverage():
    from dualsense_health.diagnostics.touchpad import COLS, ROWS, TouchCoverage

    c = TouchCoverage()
    for r in range(ROWS):
        for col in range(COLS):
            c.feed([(col * 120 + 60, r * 120 + 60)], False)
    c.feed([(10, 10), (1900, 1000)], True)
    assert c.coverage_pct == 100 and c.two_finger_seen and c.clicks == 1


def test_charging_verdicts():
    from dualsense_health.protocol.constants import ChargingState as C
    from dualsense_health.troubleshoot.battery import charging_verdict

    assert charging_verdict([C.DISCHARGING, C.CHARGING], 15).status == "good"
    assert charging_verdict([C.FULL], 15).status == "good"
    assert charging_verdict([C.DISCHARGING], 15).status == "watch"
    assert charging_verdict([C.CHARGING, C.CHARGING_ERROR], 15).status == "bad"


def test_conflict_detection_matches_process_names(monkeypatch):
    from dualsense_health.troubleshoot import conflicts

    class P:
        def __init__(self, n):
            self.info = {"name": n}

    monkeypatch.setattr(conflicts.psutil, "process_iter", lambda attrs: [P("DS4Windows.exe"), P("steam")])
    found = {a.name for a in conflicts.running_conflicts()}
    assert found == {"DS4Windows", "Steam"}


def test_diagnose_no_controller(monkeypatch):
    from dualsense_health.troubleshoot import connection

    monkeypatch.setattr(connection.hid, "enumerate", lambda vid=0, pid=0: [])
    monkeypatch.setattr(connection, "discover", lambda: [])
    monkeypatch.setattr(connection, "running_conflicts", lambda: [])
    checks = connection.diagnose()
    assert checks[0].status == "bad" and "only charge" in checks[0].detail


def test_dpad_rollover_is_not_a_fault():
    from dualsense_health.diagnostics.buttons import ButtonTracker
    from dualsense_health.protocol.input_report import parse_input_report
    from tests.helpers import _BASE

    def hat(h):
        r = bytearray(_BASE)
        r[8] = h
        return parse_input_report(bytes(r))

    tr = ButtonTracker()
    # recorded 2026-12-12: left held, released, then a 4 ms "up" blip 8 ms later (thumb rolling on the rocker)
    for t, h in ((0.0, 6), (0.140, 8), (0.148, 0), (0.152, 8)):
        tr.feed(hat(h), t)
    st = tr.snapshot()["dpad_up"]
    assert st.too_short == 0 and st.rollover == 1


def test_fine_centre_math_matches_real_controller():
    from dualsense_health.diagnostics.fine_centre import corrected_values

    # owner's controller, 2026-12-12: right stick rested at X 132 / Y 126 with these values
    vals = {"LL": 554, "LT": 663, "RL": 558, "RT": 674, "LR": 3489, "LB": 3475, "RR": 3473, "RB": 3439,
            "LX": 1988, "LY": 2060, "RX": 1990, "RY": 2090}
    new = corrected_values(vals, {"LX": 128.0, "LY": 128.2, "RX": 132.0, "RY": 126.0})
    assert new["LX"] == 1988 and new["LY"] == 2060  # already within 0.5
    assert 2030 <= new["RX"] <= 2040  # measured: +40 brought X from 132 to 128
    assert 2065 <= new["RY"] <= 2071  # up (below 128) → lower centre value
