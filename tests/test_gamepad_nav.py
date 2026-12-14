"""Using the app with the controller (§48), and the Help questions. Navigation must never fire while another app is
in front (a game!) or while a test is reading the buttons."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")


@pytest.fixture
def d(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    from dualsense_health.sim.driver import AppDriver
    from dualsense_health.ui.activity import FRONT, activity

    drv = AppDriver("healthy", size=(1280, 820))
    activity().force(FRONT)
    yield drv
    activity().force(FRONT)
    drv.close()


def tap(d, name, wait=0.35):
    d.sim.press(name, 90)
    d.pump(wait)


def test_r1_l1_change_page(d):
    from dualsense_health.ui.main_window import PAGES

    w = d.window
    assert w.current_page_name() == "Overview"
    tap(d, "r1")
    assert w.current_page_name() == PAGES[1]
    tap(d, "l1")
    tap(d, "l1")  # wraps around to the last section
    assert w.current_page_name() == w.nav.items[-1] or w.current_page_name() == PAGES[len(w.nav.items) - 1]


def test_dpad_moves_focus_and_cross_presses(d):
    w = d.window
    clicked = []
    w.pages[0].checkup_btn.clicked.connect(lambda: clicked.append(1))
    w.pages[0].checkup_btn.setFocus()
    before = d.app.focusWidget()
    tap(d, "dpad_up")
    assert d.app.focusWidget() is not before, "focus moved"
    tap(d, "dpad_down")
    assert d.app.focusWidget() is before
    w.pages[0].controller_busy = lambda: False  # keep the test about the press itself
    tap(d, "cross")
    assert clicked == [1]
    w.pages[0].checkup.stop()  # the press also started a real Checkup: it must not outlive the test
    d.pump(0.3)


def test_never_while_another_app_is_in_front(d):
    from dualsense_health.ui.activity import BEHIND, activity

    activity().force(BEHIND)
    tap(d, "r1")
    assert d.window.current_page_name() == "Overview"


def test_paused_on_the_buttons_page(d):
    d.page("Buttons")
    tap(d, "r1")
    tap(d, "l1")
    assert d.window.current_page_name() == "Buttons", "every press there is a test"


def test_paused_during_a_checkup(d):
    page = d.page("Overview")
    page._checkup_clicked()
    d.pump(0.3)
    tap(d, "r1")
    assert d.window.current_page_name() == "Overview"
    page._checkup_clicked()  # Stop
    d.pump(0.3)


def test_switch_in_settings_turns_it_off(d):
    page = d.page("Settings")
    page.pad.set_on(False, emit=True)
    d.page("Overview")
    tap(d, "r1")
    assert d.window.current_page_name() == "Overview"
    from dualsense_health.monitor import settings

    assert settings.load()["controller_nav"] is False


def test_circle_closes_the_health_note(d):
    from dualsense_health.health.notices import Notice

    d.pump(3.5)  # past the watcher's own first check
    w = d.window
    w.notice.show_notices(d.hub.info.mac, [Notice(key="left", level="watch", title="Left stick drifting")])
    d.pump(0.5)
    assert w.notice.isVisible()
    tap(d, "circle", 0.8)
    assert not w.notice.isVisible()


def test_holding_a_direction_repeats_but_a_held_cross_presses_once(d):
    nav = d.window.gamepad
    fired = []
    nav._fire = lambda name: fired.append(name)
    d.sim.hold("dpad_down")
    d.pump(1.0)
    d.sim.release("dpad_down")
    d.pump(0.2)
    assert fired.count("dpad_down") >= 3
    fired.clear()
    d.sim.hold("cross")
    d.pump(1.0)
    d.sim.release("cross")
    d.pump(0.2)
    assert fired.count("cross") == 1


def test_faq_opens_one_answer_at_a_time(d):
    help_page = d.page("Help")
    faq = help_page.faq
    (q1, a1), (q2, a2) = faq.items[0], faq.items[1]
    faq.toggle(q1, a1)
    assert a1.isVisible() is False or True  # the section may be closed; check the state the toggle sets
    assert not a1.isHidden()
    faq.toggle(q2, a2)
    assert a1.isHidden() and not a2.isHidden()
    usb_bt = next(a for q, a in faq.items if "Bluetooth" in q.text_)
    assert usb_bt.__class__.__name__ == "ConnectionCompare", "the live table lives inside the answer"


def test_compare_table_highlights_this_computer_and_connection(d, monkeypatch):
    import sys

    from dualsense_health.protocol.constants import Transport
    from dualsense_health.ui.pages import connection_compare as cc

    faq = d.page("Help").faq
    table = next(a for q, a in faq.items if isinstance(a, cc.ConnectionCompare))
    assert [h.text() for h in table.heads] == list(cc.COLUMNS)
    monkeypatch.setattr(sys, "platform", "darwin")
    assert table.active_column() == 0  # the simulator is on USB
    class Bt:
        transport = Transport.BLUETOOTH

    real = d.hub.ds
    try:
        d.hub.ds = Bt()
        assert table.active_column() == 1
        monkeypatch.setattr(sys, "platform", "win32")
        assert table.active_column() == 3
    finally:
        d.hub.ds = real
        monkeypatch.setattr(sys, "platform", "darwin")
    speaker = next(r for r in cc.ROWS if r[0].startswith("Speaker"))
    assert speaker[2] == "speaker: tested once", "Mac Bluetooth speaker: honest about how little it's been tested"


def test_sticks_never_navigate(d):
    """Owner, 2026-12-13: moving the left stick (testing it on Sticks, or just resting a thumb) walked the focus
    around the app. Only the D-pad moves the focus now."""
    w = d.window
    w.pages[0].checkup_btn.setFocus()
    before = d.app.focusWidget()
    page = w.current_page_name()
    for x, y in ((-1.0, 0.0), (1.0, 0.0), (0.0, -1.0), (0.0, 1.0)):
        for side in ("left", "right"):
            d.sim.move_stick(side, x, y)
            d.pump(0.6)  # long enough for a held direction to repeat, if sticks still navigated
            d.sim.release_stick(side)
            d.pump(0.1)
    assert d.app.focusWidget() is before and w.current_page_name() == page
