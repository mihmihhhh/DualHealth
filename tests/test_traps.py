"""Audit traps (2026-12-12): try to break the app on purpose. Corrupt data, lying or refusing controllers, unplugging
mid-flow, other apps overriding outputs, impatient double clicks, long runs. Each test states the expected safe
behaviour: never crash, never report a fault that didn't happen, never claim a save that didn't happen."""

from __future__ import annotations

import random
import struct

import pytest

from dualsense_health.diagnostics.actuators import analyse_actuator, vibration_mg
from dualsense_health.diagnostics.motion import analyse_motion
from dualsense_health.diagnostics.sticks import Verdict, analyse_circularity, analyse_rest
from dualsense_health.diagnostics.trigger_motor import analyse_motor
from dualsense_health.diagnostics.triggers import analyse_trigger
from dualsense_health.protocol import calibration as cal
from dualsense_health.protocol import trigger_effects as te
from dualsense_health.protocol.constants import CRC_SEED_INPUT
from dualsense_health.protocol.crc import append_crc
from dualsense_health.protocol.feature import parse_calibration, parse_firmware, parse_mac
from dualsense_health.protocol.input_report import ReportError, parse_input_report

# ----------------------------------------------------------------------------------------- data traps


def test_fuzz_input_reports_never_crash():
    rng = random.Random(1)
    for _ in range(5000):
        n = rng.choice([0, 1, 9, 10, 63, 64, 65, 77, 78, 79, 120])
        data = bytes(rng.getrandbits(8) for _ in range(n))
        if rng.random() < 0.5 and n:
            data = bytes([rng.choice([0x01, 0x31])]) + data[1:]
        try:
            s = parse_input_report(data)
        except ReportError:
            continue
        assert 0 <= s.battery_percent <= 100
        assert all(0 <= v <= 255 for v in (s.left_x, s.left_y, s.right_x, s.right_y, s.l2, s.r2))


def test_bluetooth_bit_flips_are_rejected(usb_idle_reports):
    good = append_crc(CRC_SEED_INPUT, bytes([0x31, 0x10]) + usb_idle_reports[0][1:64] + bytes(78 - 4 - 65))
    parse_input_report(good)
    rng = random.Random(2)
    for _ in range(300):
        bad = bytearray(good)
        bad[rng.randrange(len(bad))] ^= 1 << rng.randrange(8)
        with pytest.raises(ReportError):
            parse_input_report(bytes(bad))


def test_feature_parsers_reject_garbage():
    for short in (b"", b"\x09", bytes(5)):
        with pytest.raises(ValueError):
            parse_mac(short)
        with pytest.raises(ValueError):
            parse_firmware(short)
        with pytest.raises(ValueError):
            parse_calibration(short)
    assert cal.parse_finetune(b"") is None
    assert cal.parse_finetune(bytes(64)) is None
    assert cal.parse_nvs(bytes(64)) is cal.NvsStatus.UNKNOWN


def test_calibration_with_zero_ranges_does_not_divide_by_zero():
    report = bytes([0x05]) + struct.pack("<17h", *([0] * 17)) + bytes(6)
    c = parse_calibration(report)
    assert all(v == v for v in c.gyro_dps((10, 10, 10)))  # no NaN, no ZeroDivisionError


def test_finetune_write_rejects_out_of_range_values():
    vals = dict.fromkeys(cal.FINETUNE_FIELDS, 2048)
    cal.finetune_payload(vals)
    for bad in (-1, 70000):
        with pytest.raises(ValueError):
            cal.finetune_payload({**vals, "RX": bad})


@pytest.mark.parametrize("make", [
    lambda: te.feedback(10, 3), lambda: te.feedback(0, 9), lambda: te.weapon(1, 5, 3), lambda: te.weapon(5, 5, 3),
    lambda: te.vibration(0, 9, 10), lambda: te.slope_feedback(5, 3, 1, 8), lambda: te.bow(0, 0, 1, 1),
    lambda: te.galloping(0, 9, 6, 6, 4), lambda: te.machine(0, 9, 8, 1, 10, 1),
    lambda: te.multiple_position_feedback([1] * 9),
])
def test_invalid_trigger_effects_raise_cleanly(make):
    with pytest.raises(ValueError):
        make()


def test_diagnostics_survive_empty_and_degenerate_input():
    with pytest.raises(ValueError):
        analyse_rest([])
    with pytest.raises(ValueError):
        analyse_trigger([])
    with pytest.raises(ValueError):
        analyse_motion([], [])
    assert analyse_circularity([]).verdict is Verdict.BAD
    assert analyse_circularity([(128, 128)] * 50).coverage_pct == 0
    assert analyse_motor("L2", []).reached == 0
    assert vibration_mg([]) == 0.0
    r = analyse_actuator("Left", [], [])
    assert r.verdict is Verdict.BAD  # no data → never "works"


def test_rest_at_the_extremes_is_bad():
    assert analyse_rest([(0, 0)] * 100).verdict is Verdict.BAD
    assert analyse_rest([(255, 255)] * 100).verdict is Verdict.BAD


# ------------------------------------------------------------------------------------ app traps (sim)
pytest.importorskip("PySide6")

from dualsense_health.sim.driver import AppDriver  # noqa: E402


@pytest.fixture
def driver(monkeypatch, tmp_path):
    from PySide6.QtWidgets import QMessageBox

    from dualsense_health.sim import device as simdev

    simdev.SIM_NVM.clear()
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    made = []

    def make(scenario="healthy"):
        d = AppDriver(scenario)
        made.append(d)
        return d

    yield make
    for d in made:
        d.close()


def test_unplug_during_motor_test_is_not_reported_as_a_dead_motor(driver):
    d = driver()
    page = d.page("Triggers")
    page.start_motor_test()
    d.pump(0.05)  # the simulated motors are fast: unplug while the sweep is still running
    assert page.motor_timer.isActive()
    seen = []  # one-off message: it fades after ~6 s and goes on reconnect (UX audit P2-4)
    d.hub.disconnected.connect(lambda _r: seen.append(page.status.text()))
    d.sim.unplug()
    d.pump(7)
    for side in ("l2", "r2"):
        assert "didn't move" not in page.ui[side]["mdetail"].text(), "a disconnect must not look like a dead motor"
    assert page.motor_btn.isEnabled()
    assert seen and "disconnect" in seen[0].lower()


def test_unplug_during_actuator_check_is_not_reported_as_dead(driver):
    d = driver()
    page = d.page("Haptics")
    page.start_check()
    d.pump(0.5)
    seen = []
    d.hub.disconnected.connect(lambda _r: seen.append(page.status.text()))
    d.sim.unplug()
    d.pump(5)
    for side in ("left", "right"):
        assert "needs attention" not in page.result[side].text()
    assert page.check_btn.isEnabled()
    assert seen and "disconnect" in seen[0].lower()


def test_unplug_during_centre_calibration_stops_cleanly(driver):
    d = driver("offset")
    page = d.page("Sticks")
    card = page.calibrate
    page._open_flow(card, card.advance)
    d.pump(3.6)
    d.sim.unplug()
    d.pump(1.0)
    assert card._stage == "idle"
    assert "nothing was changed" in card.step.text().lower()
    d.wait_connected()  # the app reconnects by itself
    page._open_flow(card, card.advance)  # and the flow can start again
    d.pump(0.5)
    assert card._stage in ("measure_before", "corners")


def test_controller_refusing_calibration_changes_nothing(driver):
    d = driver("offset")
    d.sim.trap_refuse_calibration = True
    page = d.page("Sticks")
    page._open_flow(page.calibrate, page.calibrate.advance)
    d.pump(3.6)
    assert page.calibrate._stage == "idle" and "nothing was changed" in page.calibrate.step.text().lower()
    assert not page.calibrate.keep.isVisible()


def test_failed_permanent_save_is_never_reported_as_saved(driver):
    from dualsense_health.storage import calibration_log

    d = driver("offset")
    page = d.page("Sticks")
    card = page.calibrate
    page._open_flow(card, card.start_fine)
    d.pump(8)
    d.sim.trap_fail_save = True
    card.make_permanent()
    d.pump(1)
    assert "failed" in card.step.text().lower()
    assert "saved" not in card.badge.text().lower()
    assert calibration_log.last_permanent(d.hub.info.mac) is None


def test_clone_without_calibration_values_explains_instead_of_crashing(driver):
    d = driver("offset")
    d.sim.trap_no_finetune = True
    page = d.page("Sticks")
    page._open_flow(page.calibrate, page.calibrate.start_fine)
    d.pump(1)
    assert "didn't return its calibration values" in page.calibrate.step.text()
    assert page.calibrate.go.isEnabled() and page.calibrate.fine.isEnabled()


def test_other_app_overriding_triggers_is_explained(driver):
    d = driver()
    d.sim.trap_ignore_outputs = True
    page = d.page("Triggers")
    page.start_motor_test()
    d.pump(7)
    text = page.ui["r2"]["mdetail"].text()
    assert "another app" in text  # the message must mention the override possibility


def test_calibration_refuses_over_bluetooth(driver):
    from dualsense_health.protocol.constants import Transport

    d = driver("offset")
    d.sim.info = d.sim.info.__class__(b"sim", d.sim.info.product_id, d.sim.info.model, Transport.BLUETOOTH, "")
    page = d.page("Sticks")
    page._open_flow(page.calibrate, page.calibrate.advance)
    d.pump(0.3)
    assert "usb" in page.calibrate.step.text().lower()


def test_double_clicks_do_not_start_flows_twice(driver):
    d = driver()
    hp = d.page("Haptics")
    hp.start_check()
    hp.start_check()  # impatient second click while running
    d.pump(4.5)
    assert "good" in hp.result["left"].text() and "good" in hp.result["right"].text()
    tp = d.page("Triggers")
    tp.start_motor_test()
    tp.start_motor_test()
    d.pump(6)
    assert "works" in tp.ui["l2"]["mdetail"].text()


def test_drift_check_restarts_if_a_stick_is_touched(driver):
    d = driver()
    page = d.page("Sticks")
    page.start_rest()
    d.pump(2.2)
    d.sim.move_stick("left", 0.3, 0.0)  # a thumb touches the stick mid-check
    d.pump(1.2)
    assert "Moved" in page.status.text()
    d.sim.release_stick("left")


def test_rapid_page_switching_and_theme_toggles(driver):
    d = driver()
    from dualsense_health.ui.main_window import PAGES

    for i in range(120):
        d.window.nav.select(i % len(PAGES))
        if i % 17 == 0:
            d.window.toggle_theme()
        d.pump(0.01)
    d.pump(0.6)
    assert d.hub.ds is not None


def test_bounce_test_with_no_taps(driver):
    d = driver()
    page = d.page("Buttons")
    page.toggle_bounce()
    d.pump(0.3)
    page.toggle_bounce()
    assert "No button was tapped" in page.instruction.text()  # a one-off status line that fades (UX audit P2-4)


def test_long_run_memory_stays_bounded(driver):
    """60 s of 250 Hz input with every page visited: recordings must not be left running (unbounded lists)."""
    d = driver()
    from dualsense_health.ui.main_window import PAGES

    for i in range(60):
        d.window.nav.select(i % len(PAGES))
        d.sim.press("cross", 30)
        d.pump(0.25)
    assert not d.hub._recording and len(d.hub._samples) == 0
    assert d.hub.reader.stats().dropped == 0


def test_corrupted_data_files_do_not_break_the_app(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    from dualsense_health.storage import calibration_log, calibration_values

    (tmp_path / "calibration_history.json").write_text("{not json")
    (tmp_path / "calibration_values.json").write_text("\x00\x01garbage")
    assert calibration_log.load("AA") == [] and calibration_log.last_permanent("AA") is None
    assert calibration_values.snapshots("AA") == []
    assert calibration_values.remember("AA", {"LX": 1}, "test")  # recovers by starting a fresh file


def test_simulations_never_write_into_the_real_data_folder(tmp_path, monkeypatch):
    """Found in the audit: screenshot runs on the simulator saved fake calibration values into the owner's data."""
    monkeypatch.delenv("DSH_DATA_DIR", raising=False)
    monkeypatch.setattr("dualsense_health.storage.paths.Path.home", lambda: tmp_path)
    from dualsense_health.ui.hub import ControllerHub

    ControllerHub(simulate="healthy")
    import os

    assert os.environ["DSH_DATA_DIR"].endswith("simulated")
    monkeypatch.delenv("DSH_DATA_DIR")


def test_delete_history_wipes_minutes_but_keeps_calibration_snapshots(driver, tmp_path):
    from dualsense_health.storage import calibration_values
    from dualsense_health.storage.history import HistoryStore

    d = driver()
    d.pump(2)
    mac = d.hub.info.mac
    store = HistoryStore()
    store.add_minute(mac, 1, 1.0, {"reports": 1})
    store.add_event(mac, 1.0, "phantom", {"button": "circle"})
    page = d.page("Settings")
    page._delete_history()
    assert store.minutes(mac) == [] and store.events(mac) == []
    assert calibration_values.snapshots(mac), "snapshots must survive so a calibration can still be restored"
    assert page.status.text() == "History deleted."
    page._refresh()
    assert page.status.text() == "History deleted."  # not overwritten by the live status straight away


# ------------------------------------------------------------------------------------ UX audit P1 (2026-12-12)
def test_calibration_pauses_while_you_are_on_another_page(driver):
    """P1-1: flicks made on another page must never be sampled into the controller's calibration."""
    d = driver("offset")
    page = d.page("Sticks")
    page._open_flow(page.calibrate, page.calibrate.advance)
    d.pump(3.6)
    assert page.calibrate._stage == "corners" and page.calibrate._index == 0
    d.page("Buttons")
    for side in ("left", "right"):
        d.sim.flick_from(side, "top-left")
    d.pump(1.5)
    assert page.calibrate._index == 0 and page.calibrate._paused
    d.page("Sticks")
    d.pump(0.3)
    assert not page.calibrate._paused and page.calibrate._stage == "corners"


def test_drift_check_stops_when_you_leave_and_two_flows_cannot_overlap(driver):
    d = driver()
    page = d.page("Sticks")
    page.start_rest()
    d.pump(0.5)
    page._open_flow(page.calibrate, page.calibrate.advance)
    assert page.calibrate._stage == "idle", "a calibration must not start while the drift check runs"
    d.page("Buttons")
    d.pump(0.3)
    assert page.mode is None and not page.countdown.isActive()
    assert "left Sticks" in page.status.text()


def test_undo_never_leaves_the_undone_result_on_screen(driver):
    """P1-4."""
    d = driver("offset")
    page = d.page("Sticks")
    card = page.calibrate
    page._open_flow(card, card.start_fine)
    d.pump(9)
    assert "→ now" in card.result.text()
    card.revert()
    assert card.result.text() == ""
    d.wait_reconnected()
    d.pump(0.3)
    assert "Nothing was changed" in card.step.text()


def test_no_controller_waits_for_the_intro_and_comes_with_the_ui(driver):
    """Owner, 2026-12-15: with no controller, "No controller found" came up over the opening titles 2.5 s in and the
    person sat on it until the intro was over. While the titles play it waits; when they are over it comes in."""
    d = driver()
    d.pump(0.5)
    w = d.window
    d.page("Sticks")
    d.hub._try_connect = lambda: None  # stays unplugged
    d.sim.unplug()
    w._intro_due, w._intro_over = True, False  # the titles are on
    d.pump(1.5)
    assert w._offline and not w.offline.isVisible(), "the titles first"
    w._intro_over = True  # the intro's finished signal: the flag, then _update_veil
    w._update_veil()
    d.pump(0.6)
    assert w.offline.isVisible() and w.subtitle.text() == "Not connected"


def test_no_controller_is_never_shown_as_a_healthy_one(driver):
    """P1-2: live pages are veiled with one sentence; Help, History and Settings stay usable."""
    d = driver()
    d.pump(0.5)
    w = d.window
    d.page("Sticks")
    d.hub._try_connect = lambda: None  # stays unplugged
    d.sim.unplug()
    d.pump(1.5)
    assert w.offline.isVisible() and w.subtitle.text() == "Not connected"
    d.page("Help")
    d.pump(0.6)
    assert not w.offline.isVisible()
    d.page("Overview")
    d.pump(0.6)
    assert w.offline.isVisible()


def test_health_note_has_its_own_row(driver):
    """P1-3: the note never covers a page's instruction line."""
    d = driver()
    w = d.window
    w.notice.cid, w.notice.shown = "x", []
    from dualsense_health.health.notices import Notice

    w.notice.show_notices("x", [Notice("right", "watch", "Right stick drift is getting worse")])
    d.pump(0.5)
    page = d.page("Triggers")
    top = page.status.mapTo(w.stage, page.status.rect().topLeft()).y()
    assert w.notice.isVisible() and w.notice.geometry().bottom() < top


def test_help_rows_and_the_note_work_from_the_keyboard(driver):
    """P1-5."""
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent

    from dualsense_health.health.notices import Notice

    d = driver()
    help_page = d.page("Help")
    from dualsense_health.ui.pages.troubleshoot import Row

    rows = help_page.findChildren(Row)
    assert rows and all(r.focusPolicy() & Qt.FocusPolicy.TabFocus for r in rows)
    opened = []
    rows[0].clicked.connect(lambda: opened.append(1))
    rows[0].keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier))
    assert opened
    w = d.window
    w.notice.show_notices("x", [Notice("right", "watch", "Right stick drift is getting worse")])
    d.pump(0.4)
    assert w.notice.focusPolicy() & Qt.FocusPolicy.TabFocus
    w.notice.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier))
    d.pump(0.8)
    assert w.stack.currentIndex() == 7 and not w.notice.isVisible()  # Enter = View: opens History
