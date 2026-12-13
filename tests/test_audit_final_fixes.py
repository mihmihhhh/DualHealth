"""Fixes from the final visual audit (docs/ux-audit-2026-12-13.md): N-2, N-3, N-4, N-5, N-6."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from dualsense_health.ui.pages.range_card import range_verdict


# ------------------------------------------------------------------------------------------ N-2 range verdict
@pytest.mark.parametrize("before, after, fine, full", [
    (1.00, 0.96, True, True),   # already full, reads 4 points lower on the next lap: jitter, still fine (the bug)
    (0.69, 0.95, True, True),   # the fix worked
    (0.69, 0.85, True, False),  # better, not full yet
    (0.80, 0.70, False, False),  # really worse
    (0.90, 0.88, True, False),  # same within 3 points
])
def test_range_verdict(before, after, fine, full):
    assert range_verdict(before, after) == (fine, full)


# ------------------------------------------------------------------------------------------ app (sim)
pytest.importorskip("PySide6")


@pytest.fixture
def driver(monkeypatch, tmp_path):
    from PySide6.QtWidgets import QMessageBox

    from dualsense_health.sim import device as simdev
    from dualsense_health.sim.driver import AppDriver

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


def test_fine_tune_result_says_again_and_repeats_the_fine_tune(driver):
    d = driver("offset")
    page = d.page("Sticks")
    card = page.calibrate
    page._open_flow(card, card.start_fine)
    d.pump(9)
    assert card.keep.isVisible() and card.go.text() == "Again"  # was a bare "Start" that ran the 4-corner wizard
    card.go.click()
    d.pump(0.3)
    assert card._stage == "idle" and card.busy(), "Again re-ran the fine-tune, not the wizard"


def test_card_goes_away_after_undo(driver):
    d = driver("offset")
    page = d.page("Sticks")
    card = page.calibrate
    page._open_flow(card, card.start_fine)
    d.pump(9)
    card.revert()
    d.wait_reconnected()
    assert "Back to the saved calibration" in card.step.text()
    d.pump(5.0)
    assert not card.isVisible(), "no card with a lone Start left under the dials"


def test_drift_check_closes_finished_cards_and_locks_a_waiting_one(driver):
    d = driver("offset")
    page = d.page("Sticks")
    card = page.calibrate
    page._open_flow(card, card.start_fine)
    d.pump(9)
    assert card.keep.isVisible()
    page.start_rest()
    # (UX explore #6, on purpose: the card steps aside while the check's countdown uses its spot, then comes back)
    assert not card.keep.isHidden() and not card.go.isEnabled(), "result waiting for Keep stays, but can't start a flow"
    page.countdown.stop()
    page.hub.end_recording()
    page.mode = None


def test_feel_it_row_goes_when_effects_are_turned_off(driver):
    d = driver()
    page = d.page("Triggers")
    page.preset.setCurrentText("Heavy")
    d.pump(0.3)
    assert page.felt_box.isVisible()
    page._set_preset("Off")  # More ▸ Turn effects off
    d.pump(0.1)
    assert not page.felt_box.isVisible() and page.felt_result.text() == ""


def _state(lo, hi, charging="DISCHARGING"):
    return SimpleNamespace(charging=SimpleNamespace(name=charging), battery_range=(lo, hi),
                           battery_label=f"{lo}–{hi}%")


def test_status_line_keeps_charging_over_bluetooth_and_marks_low_battery(driver):
    d = driver()
    w = d.window
    w._transport, w._controller_name = "Bluetooth", ""
    w._status_line(_state(80, 90, "CHARGING"))
    assert "charging" in w.subtitle.text() and "…" not in w.subtitle.text(), w.subtitle.text()
    assert w.subtitle.text().startswith("80–90%")
    w._status_line(_state(10, 20))
    assert "low" in w.subtitle.text() and "color" in w.subtitle.styleSheet()
    assert "charge soon" in w.subtitle.toolTip()
    w._status_line(_state(10, 20, "CHARGING"))
    assert "low" not in w.subtitle.text() and w.subtitle.styleSheet() == "", "charging: not a warning"


# ------------------------------------------------------------------------------------------ round 2
def test_cancel_before_anything_is_sent_changes_nothing(driver):
    d = driver("offset")
    page = d.page("Sticks")
    card = page.calibrate
    page._open_flow(card, card.advance)
    d.pump(0.5)
    assert card._stage == "measure_before" and card.cancel_btn.isVisible()
    assert card.note.isVisible() and "Temporary until you press Keep" in card.note.text()
    card.cancel()
    assert card._stage == "idle" and "Nothing was changed" in card.step.text()
    d.pump(3.5)
    assert not card.isVisible()


def test_cancel_mid_calibration_restarts_with_the_saved_calibration(driver):
    d = driver("offset")
    page = d.page("Sticks")
    card = page.calibrate
    page._open_flow(card, card.advance)
    d.pump(3.6)
    assert card._stage == "corners"  # the controller's calibration session is open
    d.window._escape()  # Esc = Cancel
    d.pump(1.5)
    assert d.sim._correction["left"] == (0.0, 0.0), "nothing of the half-done calibration stayed"
    assert "Back to the saved calibration" in card.step.text() or "Restarting" in card.step.text()
    d.pump(5)
    assert not card.isVisible()


def test_range_cancel_while_circling(driver):
    d = driver("offset")
    page = d.page("Sticks")
    card = page.range_fix
    page._open_flow(card, card.advance)
    d.pump(0.3)
    assert card.cancel_btn.isVisible() or card.cancellable()
    card.cancel()
    assert card._stage == "idle" and "Nothing was changed" in card.step.text()


def test_why_a_motor_failed_is_said_on_the_page(driver):
    d = driver("dead-motor")
    page = d.page("Triggers")
    page.start_motor_test()
    d.pump(8)
    assert "R2" in page.status.text(), page.status.text()


def test_why_an_actuator_failed_is_said_on_the_page(driver):
    d = driver("dead-rumble")
    page = d.page("Haptics")
    page.start_check()
    d.pump(4.5)
    assert "Left actuator didn't move" in page.status.text(), page.status.text()


def test_bounce_result_is_readable_and_uses_the_word(driver):
    d = driver("chatter")
    page = d.page("Buttons")
    page.toggle_bounce()
    for _ in range(20):
        d.sim.press("cross", 60)
        d.pump(0.12)
    page.toggle_bounce()
    d.pump(0.4)
    assert "Cross · bouncing" in page.bounce_result.text()
    assert page.bounce_detail.height() >= page.bounce_detail.heightForWidth(page.bounce_detail.width()) - 2
