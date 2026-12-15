"""Help & FAQ fix round (UX audit 2026-12-13): readable answers, one copy of the pairing steps, state words, a
confirmed restart, one primary per row, a countdown on the charge test."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")


@pytest.fixture
def d(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DSH_SILENT", "1")
    from dualsense_health.sim.driver import AppDriver

    drv = AppDriver("healthy", size=(1280, 820))
    yield drv
    drv.close()


def test_faq_answers_are_prose_with_paragraphs_and_a_shared_left_edge(d):
    from PySide6.QtWidgets import QLabel

    from dualsense_health.ui.pages import faq

    page = d.page("Help")
    for (q, _), (qw, aw) in zip(faq.QA, page.faq.items, strict=True):
        assert qw.text_ == q
        if isinstance(aw, QLabel):
            assert aw.maximumWidth() <= 600 and "line-height" in aw.text()
            assert aw.contentsMargins().left() == faq.GLYPH_W, "answer text starts where the question text starts"
    long_answers = [a for _, a in faq.QA if a and len(a) > 200]
    assert long_answers and all("\n\n" in a for a in long_answers), "long answers are split into paragraphs"


def test_connection_rows_say_the_state_in_words(d, monkeypatch):
    from dualsense_health.troubleshoot import connection
    from dualsense_health.ui.pages.games_check import STATE_WORD, StateRow

    monkeypatch.setattr(connection.hid, "enumerate", lambda vid=0, pid=0: [])
    monkeypatch.setattr(connection, "discover", lambda: [])
    monkeypatch.setattr(connection, "running_conflicts", lambda: [])
    page = d.page("Help")
    page.run_connection_check()
    rows = [page.conn_rows.itemAt(i).widget() for i in range(page.conn_rows.count())]
    assert rows and all(isinstance(r, StateRow) for r in rows)
    first = rows[0]
    assert first.word.text() == STATE_WORD["bad"] == "Needs attention"
    assert first.word.text() in first.accessibleName()
    assert set(STATE_WORD.values()) == {"Good", "Worth a look", "Needs attention", "Info"}


def test_pairing_steps_are_shown_once(d, monkeypatch):
    """N-13: not inside the 'Controller detected' detail and again below."""
    from dualsense_health.troubleshoot import connection

    monkeypatch.setattr(connection.hid, "enumerate", lambda vid=0, pid=0: [])
    monkeypatch.setattr(connection, "discover", lambda: [])
    monkeypatch.setattr(connection, "running_conflicts", lambda: [])
    checks = connection.diagnose()
    assert "only charge" in checks[0].detail
    assert "pair" not in checks[0].detail.lower() and "For Bluetooth" not in checks[0].detail
    page = d.page("Help")
    page.run_connection_check()
    shown = page.conn_steps.accessibleDescription() + "".join(
        page.conn_rows.itemAt(i).widget().detail.accessibleDescription() if page.conn_rows.itemAt(i).widget().detail
        else "" for i in range(page.conn_rows.count()))
    assert shown.count("To pair over Bluetooth") == 1
    assert "For Bluetooth: To pair" not in shown


def test_other_pad_message_is_kept(monkeypatch):
    from dualsense_health.troubleshoot import connection

    monkeypatch.setattr(connection.hid, "enumerate", lambda vid: [{"product_id": 0x09CC}])
    monkeypatch.setattr(connection, "discover", lambda: [])
    monkeypatch.setattr(connection, "running_conflicts", lambda: [])
    first = connection.diagnose()[0]
    assert "DualShock 4 (PS4 controller)" in first.detail and "supported yet" in first.detail


def test_restart_asks_first_and_says_when_it_is_back(d, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    page = d.page("Help")
    asked, rebooted = [], []
    real = d.hub.ds.reboot
    monkeypatch.setattr(d.hub.ds, "reboot", lambda: rebooted.append(1))
    monkeypatch.setattr(QMessageBox, "question", lambda parent, title, text, *a: asked.append((title, text))
                        or QMessageBox.StandardButton.No)
    page.restart_controller()
    assert asked and asked[0][0] == "Restart the controller?" and "calibration" in asked[0][1]
    assert not rebooted, "a 'Not now' must not restart the controller"
    monkeypatch.setattr(QMessageBox, "question", lambda parent, title, text, *a: QMessageBox.StandardButton.Yes)
    page.restart_controller()
    assert rebooted and "Restarting" in page.restart_result.accessibleDescription()
    assert not page.restart.isEnabled()
    page._on_connected(None)  # it came back
    assert page.restart_result.accessibleDescription() == "The controller is back."
    assert page.restart.isEnabled()
    monkeypatch.setattr(d.hub.ds, "reboot", real)


def test_each_row_has_its_own_primary_and_no_corner_action(d):
    from dualsense_health.ui.pages.games_check import GamesCheck

    page = d.page("Help")
    assert not hasattr(page.actions, "clicked") and page.actions.sizeHint().width() <= 1, "no corner pill"
    assert page.conn_btn.text() == "Check connection" and page.conn_btn.objectName() == ""
    assert page.games.check_btn.text() == "Check this computer" and page.games.check_btn.objectName() == ""
    for b in (page.reset_out, page.restart, page.charge_btn):
        assert b.objectName() == "", "the row's own action is its one primary"
    for i, (row, content) in enumerate(page._rows):
        page._toggle(row, content)
        primaries = [b for b in content.findChildren(type(page.conn_btn)) if b.objectName() == ""]
        assert len(primaries) <= 1, f"row {i} shows two primaries"
    assert isinstance(page.games, GamesCheck)


def test_rows_open_from_the_keyboard_and_the_check_runs_from_its_row(d):
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent

    page = d.page("Help")
    row, content = page._conn_row, page._conn_content
    row.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier))
    assert content.isVisible() and page.conn_rows.count() > 0
    page.conn_btn.click()  # Check connection again
    assert page.conn_rows.count() > 0
    assert page.conn_btn.focusPolicy() & Qt.FocusPolicy.TabFocus


def test_controls_say_why_before_the_click(d):
    page = d.page("Help")
    d.hub.ds, real = None, d.hub.ds
    try:
        page._sync_controls()
        for b in (page.reset_out, page.restart, page.charge_btn):
            assert not b.isEnabled() and b.toolTip()
        assert "Connect a controller" in page.restart_note.accessibleDescription()
    finally:
        d.hub.ds = real
        page._sync_controls()
    assert page.restart.isEnabled() and not page.restart.toolTip()


def test_charge_test_counts_down(d):
    page = d.page("Help")
    page.start_charge_test()
    assert page.charge_btn.text().startswith("Checking") and page.charge_btn.text().endswith("s")
    assert str(15) in page.charge_btn.text() and not page.charge_btn.isEnabled()
    d.pump(1.3)
    shown = int(page.charge_btn.text().split()[1])
    assert shown <= 14, "the number goes down"
    page._charge_timer.stop()
    page.finish_charge_test()
    assert page.charge_btn.text() == "Check charging" and page.charge_btn.isEnabled()


def test_one_off_messages_fade_and_clear(d):
    from dualsense_health.ui.pages.games_check import flash

    page = d.page("Help")
    flash(page.reset_result, "Triggers released, vibration off.", ms=50)
    assert page.reset_result.accessibleDescription()
    d.pump(1.0)
    assert page.reset_result.accessibleDescription() == ""
    page.reset_outputs()
    assert page.reset_result.accessibleDescription() == "Triggers released, vibration off."
    from PySide6.QtGui import QShowEvent

    page.showEvent(QShowEvent())  # leaving and coming back clears it
    assert page.reset_result.accessibleDescription() == ""
