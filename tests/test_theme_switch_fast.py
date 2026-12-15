"""Item 11 (owner notes 2026-12-14): the theme switch froze the whole app (sound included) for 240-280 ms on Windows,
because QApplication.setStyleSheet repolished every widget. Now the style sheet lives on a few roots
(theme.ScopedStyle): the visible ones are restyled at once, hidden pages when they are shown."""

from __future__ import annotations

import time

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QMenu, QWidget  # noqa: E402

from dualsense_health.ui import theme  # noqa: E402
from dualsense_health.ui.main_window import PAGES  # noqa: E402


@pytest.fixture
def driver(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DSH_SILENT", "1")
    from dualsense_health.sim.driver import AppDriver

    made = []

    def make(mode="dark", size=(1100, 820)):
        d = AppDriver("healthy", mode=mode, size=size)
        made.append(d)
        return d

    yield make
    for d in made:
        d.close()
    theme.apply(QApplication.instance(), "dark")


def _page_root(d, name):
    return d.window.stack.widget(PAGES.index(name))


def test_a_switch_does_not_touch_the_app_wide_style_sheet(driver, monkeypatch):
    d = driver()
    calls = []
    monkeypatch.setattr(QApplication, "setStyleSheet", lambda self, s: calls.append(len(s)))
    d.window._apply_theme("light")
    assert calls == [], "the app-wide setStyleSheet is the 200 ms repolish of every widget"
    assert theme.MODE == "light"
    assert _page_root(d, "Overview").styleSheet().startswith(theme.stylesheet())  # the visible page: restyled now


def test_a_hidden_page_is_restyled_when_it_is_shown_with_the_latest_theme(driver):
    d = driver()
    d.window._apply_theme("light")
    d.window._apply_theme("dark")
    d.window._apply_theme("light")
    sticks = _page_root(d, "Sticks")
    assert getattr(sticks, "_dsh_stale", False), "hidden: waits for its Show"
    d.page("Sticks")
    assert not sticks._dsh_stale
    assert sticks.styleSheet().startswith(theme.stylesheet()) and "#FFFFFF" in sticks.styleSheet()
    d.window._apply_theme("dark")
    d.page("Buttons")
    assert "#000000" in _page_root(d, "Buttons").styleSheet()


def test_a_scroll_areas_own_sheet_survives_the_theme(driver):
    d = driver()
    root = _page_root(d, "Overview")
    base = root._dsh_base if hasattr(root, "_dsh_base") else root.styleSheet()
    d.window._apply_theme("light")
    assert "QScrollArea { background: transparent; }" in base
    assert root.styleSheet().endswith(base), "the root's own rules stay, after the theme's, so they still win"


def test_the_switch_blocks_the_main_thread_for_a_fraction_of_the_old_200_ms(driver):
    d = driver()
    worst = 0.0
    for mode in ("light", "dark", "light", "dark"):
        t = time.perf_counter()
        d.window._apply_theme(mode)
        worst = max(worst, (time.perf_counter() - t) * 1000)
        d.pump(0.05)
    assert worst < 60, f"{worst:.0f} ms (6-10 ms on the Mac; 185-240 ms with the app-wide sheet)"


def test_a_window_that_is_not_shown_is_restyled_all_at_once(driver):
    """grab() of a hidden window renders without Show events: nothing may wait for one."""
    d = driver()
    d.window.hide()
    d.window._apply_theme("light")
    assert not any(getattr(_page_root(d, n), "_dsh_stale", False) for n in PAGES)
    assert "#FFFFFF" in _page_root(d, "Settings").styleSheet()


def test_a_menu_opened_after_a_switch_is_in_the_new_theme(driver):
    d = driver()
    d.window._apply_theme("light")
    page = d.page("Settings")
    menu = QMenu(page)
    menu.addAction("one")
    menu.addAction("two")
    menu.ensurePolished()
    menu.resize(160, 90)
    px = menu.grab().toImage().pixelColor(80, 4)  # the menu's own background, above its first row
    assert px.red() > 200 and px.green() > 200, f"light menu expected, got {px.name()}"


def _grab(d, name):
    d.page(name)
    d.pump(0.5)
    return d.window.grab().toImage()


def test_pages_look_the_same_after_switching_as_after_a_fresh_start(driver):
    from PySide6.QtGui import QImage

    def n_diff(a: QImage, b: QImage) -> int:
        return sum(1 for y in range(a.height()) for x in range(a.width()) if a.pixel(x, y) != b.pixel(x, y))

    fresh = driver("light")
    expected = {n: _grab(fresh, n) for n in ("Sticks", "Buttons", "Settings")}
    fresh.close()
    d = driver("dark")
    for mode in ("light", "dark", "light"):
        d.window._apply_theme(mode)
        d.pump(0.1)
    for name, want in expected.items():
        assert n_diff(want, _grab(d, name)) == 0, f"{name} differs from a fresh light start"


def test_widgets_made_after_a_switch_under_the_stage_get_the_sheet(driver):
    d = driver()
    d.window._apply_theme("light")
    late = QWidget(d.window.stage)
    late.show()
    d.pump(0.1)
    assert late.styleSheet().startswith(theme.stylesheet())
    late.deleteLater()
