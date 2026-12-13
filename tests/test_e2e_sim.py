"""End-to-end: the real app window, driven on simulated controllers (offscreen). ~30 s."""

import math

import pytest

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

    def make(scenario):
        d = AppDriver(scenario)
        made.append(d)
        return d

    yield make
    for d in made:
        d.close()


def test_calibration_wizard_fixes_offset(driver):
    d = driver("offset")
    page = d.page("Sticks")
    card = page.calibrate
    page._open_flow(card, card.advance)  # what the "Fix ▸ Recalibrate centre" menu does
    d.pump(3.4)
    for corner in ("top-left", "top-right", "bottom-left", "bottom-right"):
        for side in ("left", "right"):
            d.sim.flick_from(side, corner)
        d.pump(1.0)  # the wizard notices the flick and samples by itself once the sticks settle
    d.pump(3.4)
    assert "→ now 1." in card.result.text() or "→ now 0." in card.result.text()
    assert card.keep.isVisible() and card.undo.isVisible()
    card.revert()  # undo = restart: the controller comes back with its old (saved) calibration
    d.wait_reconnected()
    assert d.sim._correction["left"] == (0.0, 0.0)


def test_keep_permanently_survives_restart(driver):
    from dualsense_health.storage import calibration_log

    d = driver("offset")
    page = d.page("Sticks")
    card = page.calibrate
    page._open_flow(card, card.advance)  # what the "Fix ▸ Recalibrate centre" menu does
    d.pump(3.4)
    for corner in ("top-left", "top-right", "bottom-left", "bottom-right"):
        for side in ("left", "right"):
            d.sim.flick_from(side, corner)
        d.pump(1.0)  # the wizard notices the flick and samples by itself once the sticks settle
    d.pump(3.4)
    card.make_permanent()  # saves, restarts the controller, re-measures after it reconnects
    d.pump(8)
    assert "Still calibrated after a restart" in card.step.text(), card.step.text()
    entry = calibration_log.last_permanent(d.hub.info.mac)
    assert entry and entry.verified_after_restart is True
    # a brand-new connection (like unplug + replug) boots with the saved calibration
    dash = d.page("Dashboard")
    d.pump(1.5)
    assert "still holding" in dash.calib.text()


def test_bounce_test_catches_chatter(driver):
    d = driver("chatter")
    page = d.page("Buttons")
    page.toggle_bounce()
    for _ in range(10):
        d.sim.press("cross", 70)
        d.pump(0.14)
    page.toggle_bounce()
    assert "bouncing" in page.bounce_result.text()


def test_motor_test_catches_dead_motor(driver):
    d = driver("dead-motor")
    page = d.page("Triggers")
    page.start_motor_test()
    d.pump(7)
    assert "works" in page.ui["l2"]["mdetail"].text()
    assert "didn't move at all" in page.ui["r2"]["mdetail"].text()


def test_range_check_finds_weak_sector(driver):
    d = driver("weak-range")
    page = d.page("Sticks")
    page.toggle_circ()
    for i in range(2 * 72):
        a = 2 * math.pi * i / 72
        d.sim.move_stick("left", math.cos(a), -math.sin(a))
        d.sim.move_stick("right", math.cos(a), -math.sin(a))
        d.pump(0.012)
    page.toggle_circ()
    assert "needs attention" in page.cards["left"]["circ"].text()  # was "weak spot" (shared result words, P2-11)
    assert "good" in page.cards["right"]["circ"].text()  # was "full circle"


def test_range_calibration_fixes_short_reach(driver):
    """The 'offset' sim mirrors the owner's left stick: only ~69% reach upward."""
    d = driver("offset")
    page = d.page("Sticks")
    card = page.range_fix
    card.show()

    def circle_for(seconds):
        for i in range(int(seconds / 0.012)):
            a = 2 * math.pi * i / 90
            d.sim.move_stick("left", math.cos(a), -math.sin(a))
            d.sim.move_stick("right", math.cos(a), -math.sin(a))
            d.pump(0.012)

    card.advance()
    circle_for(8.6)
    circle_for(6.5)
    if card._stage == "rotating":  # otherwise it already finished by itself after 4 circles each
        assert card.go.isEnabled(), "Done must unlock even for the stick that can't reach the edge yet"
        card.advance()
    d.sim.release_stick("left")
    d.sim.release_stick("right")
    for _ in range(100):  # automatic re-centre (thumbs off) runs first
        if card._stage == "measure_after":
            break
        d.pump(0.1)
    assert card._stage == "measure_after"
    circle_for(8.6)
    assert "69% (up)" in card.result.text() and "now 9" in card.result.text().split("\n")[0]


def test_fine_centre_hands_off(driver):
    d = driver("offset")
    page = d.page("Sticks")
    card = page.calibrate
    page._open_flow(card, card.start_fine)  # "Fix ▸ Fine-tune centre"
    d.pump(9)
    assert "→ now 0." in card.result.text().split("\n")[0], card.result.text()  # percent off (P2-13)
    assert card.keep.isVisible()


def test_actuator_check_finds_dead_side(driver):
    d = driver("dead-rumble")
    page = d.page("Haptics")
    page.start_check()
    d.pump(4.5)
    assert "needs attention" in page.result["left"].text(), page.result["left"].text()  # states, not words (P2-11)
    assert "good" in page.result["right"].text()


def test_actuator_check_healthy(driver):
    d = driver("healthy")
    page = d.page("Haptics")
    page.start_check()
    d.pump(4.5)
    assert "good" in page.result["left"].text() and "good" in page.result["right"].text()


def test_app_window_records_history(driver, tmp_path):
    """The open app feeds the same health recorder as the background tracker, keyed by the controller's MAC."""
    from dualsense_health.storage.history import HistoryStore

    d = driver("phantom")
    d.wait_connected()
    mac = d.hub.info.mac
    d.pump(6.0)
    assert d.hub.recorder is not None and d.hub.recorder.m.reports > 500
    d.hub.recorder.flush()
    store = HistoryStore(tmp_path / "history.sqlite")
    assert [c["id"] for c in store.controllers()] == [mac]
    assert store.minutes(mac)[-1][1]["reports"] > 500
    d.close()
    assert d.hub.recorder is None  # closing the window ends the app session cleanly
    assert store.minutes(mac)


def test_restore_an_earlier_calibration(driver):
    """Fix ▸ Restore: put back the values seen on connect after a fine-tune, then Undo/Keep like any calibration."""
    from dualsense_health.storage import calibration_values

    d = driver("offset")
    page = d.page("Sticks")
    card = page.calibrate
    page._open_flow(card, card.start_fine)
    d.pump(9)
    assert "→ now 0." in card.result.text().split("\n")[0]
    page._fill_restore_menu()
    acts = [a for a in page._restore_menu.actions() if a.isEnabled()]
    assert len(acts) == 1  # the offset values seen on connect; the fine-tuned ones are "in use now"
    acts[0].trigger()
    d.pump(4.5)
    assert "earlier calibration is back" in card.step.text(), card.step.text()
    assert "off centre" in card.step.text()  # the offset is back, and the card says so honestly
    assert card.keep.isVisible() and card.undo.isVisible()
    notes = [s["note"] for s in calibration_values.snapshots(d.hub.info.mac)]
    assert notes[-1] == "before a restore"  # the fine-tuned values can themselves be restored
