"""The page dropdown replaces the section bar (owner, 2026-12-13): mouse, keyboard and controller all work it."""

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


def test_menu_lists_every_page_and_opens_one(d):
    from dualsense_health.ui.main_window import PAGES

    w = d.window
    assert w.nav.all_items == list(PAGES) and "Help" not in w.nav.items  # L1/R1 still cycle the sections only
    w.nav.toggle()
    d.pump(0.4)
    assert w.nav.is_open()
    w.menu_panel.choose(PAGES.index("Settings"))
    d.pump(0.6)
    assert w.current_page_name() == "Settings" and not w.nav.is_open()


def test_keyboard_moves_and_escape_closes(d):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    w = d.window
    w.nav.toggle()
    d.pump(0.3)
    QTest.keyClick(w.menu_panel, Qt.Key.Key_Down)
    QTest.keyClick(w.menu_panel, Qt.Key.Key_Return)
    d.pump(0.6)
    assert w.current_page_name() == "Sticks"
    w.nav.toggle()
    d.pump(0.3)
    w._escape()
    d.pump(0.5)
    assert not w.nav.is_open()


def test_controller_options_opens_dpad_moves_cross_picks(d):
    w = d.window
    tap(d, "options")
    assert w.nav.is_open()
    tap(d, "dpad_down")
    tap(d, "dpad_down")
    tap(d, "cross", 0.7)
    assert w.current_page_name() == "Buttons" and not w.nav.is_open()


def test_open_menu_takes_the_controller_even_on_buttons(d):
    """On Buttons every press is a test, but a list opened with the mouse must still be usable with the pad."""
    w = d.window
    d.page("Buttons")
    w.nav.toggle()
    d.pump(0.3)
    tap(d, "dpad_up")  # the list starts on the page you're on (Buttons): up = Sticks
    tap(d, "cross", 0.7)
    assert w.current_page_name() == "Sticks"


def test_circle_closes_the_list(d):
    w = d.window
    tap(d, "options")
    tap(d, "circle", 0.5)
    assert not w.nav.is_open() and w.current_page_name() == "Overview"


def test_no_bottom_left_hint_and_messages_use_the_pill(d):
    w = d.window
    assert not w.hints.isVisible()
    w.toast("Saved my-report.html")
    d.pump(0.5)
    assert w.toast_pill.isVisible() and "Saved" in w.toast_pill.text
