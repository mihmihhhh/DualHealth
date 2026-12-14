"""The Xbox translator's screens (ui/translator_sheet.py, Settings ▸ Games, §87): the notice comes first, the safe
answer is the default, and the Mac shows nothing new. Real app on the simulator; the translator itself is faked."""

from __future__ import annotations

import sys

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from dualsense_health.translator import notice  # noqa: E402


@pytest.fixture
def drv(monkeypatch, tmp_path):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    from dualsense_health.monitor import settings

    settings.save("intro", False)
    from dualsense_health.sim.driver import AppDriver

    # the notice's list as if the driver were installed (a Mac has none); a test can say otherwise
    monkeypatch.setattr(notice, "requirements", lambda: _reqs(True, False))
    d = AppDriver("healthy", mode="dark", size=(1280, 820))
    calls = []
    tr = d.window.translator
    monkeypatch.setattr(tr, "set_enabled", lambda on, save=True: (calls.append(on), (True, "ok"))[1])
    yield d, calls
    d.close()


def _wait_closed(d, sheet):
    for _ in range(100):
        if not sheet.isVisible():
            return
        d.pump(0.02)


@pytest.mark.skipif(sys.platform != "win32", reason="the Games group is Windows only")
def test_switching_on_first_shows_the_notice(drv):
    d, calls = drv
    page = d.page("Settings")
    d.pump(0.3)
    assert page.xbox is not None
    page.xbox_row.mousePressEvent(None)  # a click on the row
    d.pump(0.6)
    assert d.window.translator_sheet.isVisible() and calls == [] and not page.xbox.on


@pytest.mark.parametrize("key", [Qt.Key.Key_Escape, Qt.Key.Key_Return, Qt.Key.Key_Enter])
def test_esc_and_enter_decline(drv, key):
    d, calls = drv
    d.window.ask_translator()
    d.pump(0.6)
    sheet = d.window.translator_sheet
    QTest.keyClick(sheet, key)
    _wait_closed(d, sheet)
    assert not sheet.isVisible() and calls == [] and not notice.accepted()


def test_the_circle_button_declines(drv):
    d, calls = drv
    d.window.ask_translator()
    d.pump(0.6)
    d.window.on_back()
    _wait_closed(d, d.window.translator_sheet)
    assert calls == [] and not notice.accepted()


def test_the_safe_answer_has_the_focus(drv):
    d, _ = drv
    d.window.ask_translator()
    d.pump(0.6)
    sheet = d.window.translator_sheet
    assert sheet.no_btn.hasFocus() or d.window.focusWidget() is sheet.no_btn
    assert not sheet.yes_btn.autoDefault()


def test_agreeing_accepts_and_switches_on(drv):
    d, calls = drv
    d.window.ask_translator()
    d.pump(0.6)
    d.window.translator_sheet.yes_btn.click()
    _wait_closed(d, d.window.translator_sheet)
    d.pump(0.2)
    assert notice.accepted() and calls == [True]


def test_the_page_behind_is_covered_while_the_notice_is_up(drv):
    d, _ = drv
    d.window.ask_translator()
    d.pump(0.6)
    assert not d.window.actions.isVisible() and not d.window.nav.isEnabled()
    d.window.translator_sheet.close_sheet(False)
    _wait_closed(d, d.window.translator_sheet)
    d.pump(0.2)
    assert d.window.nav.isEnabled()


def test_the_notice_shows_every_point(drv):
    d, _ = drv
    sheet = d.window.translator_sheet
    shown = [(t.text(), x.text()) for t, x in sheet.points]
    assert shown == list(notice.POINTS)


def test_no_games_group_on_a_mac(monkeypatch, tmp_path):
    """The Mac's Settings page stays as it was: built with sys.platform = darwin, there is no Xbox row."""
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(sys, "platform", "darwin")
    from PySide6.QtWidgets import QApplication

    from dualsense_health.ui.pages.settings_page import SettingsPage

    QApplication.instance() or QApplication([])

    from PySide6.QtCore import QObject, Signal

    class Hub(QObject):
        info = None
        ds = None
        connected = Signal(object)
        disconnected = Signal(object)

    page = SettingsPage(Hub(), lambda *_: None, lambda *_: None)
    assert page.xbox is None and not hasattr(page, "xbox_row")


# ------------------------------------------------------------------------------------------ what it needs
def _reqs(vigem: bool, hide: bool):
    return [{"key": "vigembus", "name": "ViGEmBus", "why": "", "url": notice.NEEDS[0][3], "installed": vigem,
             "required": True},
            {"key": "hidhide", "name": "HidHide", "why": "", "url": notice.NEEDS[1][3], "installed": hide,
             "required": False}]


def test_without_vigembus_agreeing_is_not_possible_and_the_note_says_why(drv):
    d, calls = drv
    sheet = d.window.translator_sheet
    d.window.ask_translator()
    d.pump(0.6)
    sheet.refresh_needs(_reqs(False, False))
    assert not sheet.yes_btn.isEnabled() and sheet.need_note.text() == notice.NEED_VIGEM_FIRST
    sheet.close_sheet(True)  # even if something calls it
    d.pump(0.5)
    assert calls == [] and not notice.accepted()


def test_hidhide_is_optional(drv):
    d, _ = drv
    sheet = d.window.translator_sheet
    sheet.refresh_needs(_reqs(True, False))
    assert sheet.yes_btn.isEnabled() and sheet.need_note.text() == ""
    assert not sheet.needs["vigembus"][1].isVisibleTo(sheet) and sheet.needs["hidhide"][1].isVisibleTo(sheet)
    assert sheet.needs["hidhide"][0].text() == notice.MISSING and sheet.needs["vigembus"][0].text() == notice.INSTALLED


def test_download_buttons_only_open_the_makers_page(drv, monkeypatch):
    """Nothing is downloaded or installed by the app: the button hands the official page to the browser."""
    from PySide6.QtGui import QDesktopServices

    d, _ = drv
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda u: opened.append(u.toString()) or True)
    sheet = d.window.translator_sheet
    sheet.refresh_needs(_reqs(False, False))
    sheet.needs["vigembus"][1].click()
    sheet.needs["hidhide"][1].click()
    assert opened == ["https://github.com/nefarius/ViGEmBus/releases", "https://github.com/nefarius/HidHide/releases"]


def test_requirements_are_detection_only(monkeypatch):
    from dualsense_health.translator import hidhide, vigem

    monkeypatch.setattr(vigem, "driver_installed", lambda: True)
    monkeypatch.setattr(hidhide, "installed", lambda: False)
    reqs = notice.requirements()
    assert [(r["key"], r["installed"], r["required"]) for r in reqs] == [("vigembus", True, True),
                                                                          ("hidhide", False, False)]
    assert notice.ready(reqs) and not notice.ready(_reqs(False, True))


@pytest.mark.skipif(sys.platform != "win32", reason="the Games group is Windows only")
def test_switching_on_without_the_driver_shows_where_to_get_it(drv, monkeypatch):
    from dualsense_health.translator import vigem

    d, calls = drv
    notice.accept()
    monkeypatch.setattr(vigem, "driver_installed", lambda: False)
    page = d.page("Settings")
    d.pump(0.3)
    page.xbox.set_on(True, emit=True)
    d.pump(0.6)
    sheet = d.window.translator_sheet
    assert sheet.isVisible() and not sheet.yes_btn.isEnabled() and calls == []


# ------------------------------------------------------------------------------------------ the look (polish pass)
def _fits(sheet) -> bool:
    """Every label, panel and button lies whole inside the sheet, and no label is squeezed below the height its text
    needs at its width (the earlier sheet clipped its points at 900 × 600)."""
    from PySide6.QtWidgets import QLabel, QPushButton

    rect = sheet.rect()
    for w in sheet.findChildren(QLabel) + sheet.findChildren(QPushButton):
        if not w.isVisibleTo(sheet) or not w.text():
            continue
        r = w.mapTo(sheet, w.rect().topLeft())
        if r.y() < 0 or r.y() + w.height() > rect.height() or r.x() < 0 or r.x() + w.width() > rect.width():
            return False
        if isinstance(w, QLabel) and w.wordWrap() and w.height() < w.heightForWidth(w.width()) - 1:
            return False
    return True


@pytest.mark.parametrize("size", [(1280, 820), (900, 600)], ids=["1280x820", "900x600"])
@pytest.mark.parametrize("driver_installed", [True, False], ids=["driver", "no-driver"])
def test_the_notice_fits_the_window_whole(monkeypatch, tmp_path, size, driver_installed):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(notice, "requirements", lambda: _reqs(driver_installed, False))
    from dualsense_health.monitor import settings

    settings.save("intro", False)
    from dualsense_health.sim.driver import AppDriver

    d = AppDriver("healthy", mode="dark", size=size)
    try:
        d.window.ask_translator()
        d.pump(0.8)
        sheet = d.window.translator_sheet
        assert _fits(sheet), (size, sheet.size())
        assert sheet.no_btn.isVisibleTo(sheet) and sheet.yes_btn.isVisibleTo(sheet)
    finally:
        d.close()


def test_the_anti_cheat_point_is_the_one_with_the_amber_edge(drv):
    d, _ = drv
    warned = [p.warn for p in d.window.translator_sheet.panels]
    titles = [t for t, _x in notice.POINTS]
    assert [t for t, w in zip(titles, warned, strict=True) if w] == ["Not tested with anti-cheat"]


def test_the_needs_list_marks_what_is_installed_and_what_is_not(drv):
    d, _ = drv
    sheet = d.window.translator_sheet
    sheet.refresh_needs(_reqs(True, False))
    assert [sheet.needs[k][0].verdict for k in ("vigembus", "hidhide")] == ["good", "todo"]
    sheet.refresh_needs(_reqs(False, False))
    assert [sheet.needs[k][0].verdict for k in ("vigembus", "hidhide")] == ["watch", "todo"]  # required: amber


def test_the_disabled_answer_says_why_in_the_apps_own_tooltip(drv):
    d, _ = drv
    sheet = d.window.translator_sheet
    sheet.refresh_needs(_reqs(False, False))
    assert not sheet.yes_btn.isEnabled() and sheet.yes_btn.toolTip() == notice.NEED_VIGEM_FIRST
    sheet.refresh_needs(_reqs(True, False))
    assert sheet.yes_btn.isEnabled() and sheet.yes_btn.toolTip() == ""


def test_the_sheet_says_what_ps_does_on_the_virtual_pad(drv):
    from dualsense_health.ui.translator_sheet import PS_HINT

    d, _ = drv
    assert "Xbox Guide" in PS_HINT and "Game Bar" in PS_HINT
    assert d.window.translator_sheet.hint.text() == PS_HINT


def test_the_decline_keys_never_agree_even_with_the_driver_missing(drv):
    d, calls = drv
    for key in (Qt.Key.Key_Escape, Qt.Key.Key_Return, Qt.Key.Key_Enter):
        d.window.ask_translator()
        d.pump(0.6)
        sheet = d.window.translator_sheet
        sheet.refresh_needs(_reqs(False, False))
        QTest.keyClick(sheet, key)
        _wait_closed(d, sheet)
        assert not sheet.isVisible()
    assert calls == [] and not notice.accepted()


def test_the_settings_row_says_what_ps_does_in_its_tooltip(monkeypatch, tmp_path):
    import types

    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    from dualsense_health.ui.pages import settings_page
    from dualsense_health.ui.translator_sheet import PS_HINT

    monkeypatch.setattr(settings_page, "sys", types.SimpleNamespace(platform="win32"))
    from PySide6.QtCore import QObject, Signal
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])

    class Hub(QObject):
        info = None
        ds = None
        connected = Signal(object)
        disconnected = Signal(object)

    page = settings_page.SettingsPage(Hub(), lambda *_: None, lambda *_: None)
    assert page.xbox is not None and page.xbox_row.toolTip() == PS_HINT


def test_the_help_answer_has_the_three_facts():
    """Help ▸ Questions: risks, what it needs, and that DualHealth installs nothing (the Windows wording)."""
    import importlib

    from dualsense_health.ui.pages import faq

    monkey = pytest.MonkeyPatch()
    try:
        monkey.setattr(sys, "platform", "win32")
        faq = importlib.reload(faq)
        answer = dict(faq.QA)["Using the Xbox translator"]
    finally:
        monkey.undo()
        importlib.reload(faq)
    assert "anti-cheat" in answer and "ViGEmBus" in answer and "installs nothing" in answer
    assert "Xbox Guide" in answer
    mac = dict(faq.QA)["Using the Xbox translator"] if sys.platform != "win32" else ""
    assert not mac or mac.startswith("Windows only")


def test_the_welcome_mentions_the_translator_and_comes_back_once():
    from dualsense_health import about

    text = about.welcome_text()
    assert "optional" in text and "drivers you install yourself" in text and "off until you switch" in text
    assert about.WELCOME_VERSION >= 2  # everyone who saw the first welcome sees this one once


def test_the_welcome_with_its_new_line_fits_the_smallest_window(monkeypatch, tmp_path):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DSH_WELCOME", "1")
    from dualsense_health.monitor import settings

    settings.save("intro", False)
    from dualsense_health.sim.driver import AppDriver

    d = AppDriver("healthy", mode="dark", size=(900, 600))
    try:
        for _ in range(150):
            if d.window.welcome.isVisible():
                break
            d.pump(0.05)
        w = d.window.welcome
        assert w.isVisible() and _fits(w), w.size()
    finally:
        d.close()


def test_the_3d_corner_controls_leave_under_the_notice(drv):
    """The Overview's light/camera controls must not sit on top of an opaque sheet."""
    d, _ = drv
    hero = d.window.hero
    d.window.ask_translator()
    d.pump(0.6)
    assert hero._covered and (hero.controls is None or not hero.controls.isVisible())
    d.window.translator_sheet.close_sheet(False)
    _wait_closed(d, d.window.translator_sheet)
    d.pump(0.2)
    assert not hero._covered


@pytest.mark.parametrize("size", [(1280, 820), (1280, 720)])
def test_no_text_on_the_notice_is_cut_off(tmp_path, monkeypatch, size):
    """A longer point was clipped at 1280 x 720 (seen in a screenshot, 2026-12-14): every label must get the height
    its words need at the width it has."""
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    from dualsense_health.monitor import settings

    settings.save("intro", False)
    from dualsense_health.sim.driver import AppDriver

    d = AppDriver("healthy", mode="dark", size=size)
    try:
        d.window.ask_translator()
        d.pump(1.2)
        sheet = d.window.translator_sheet
        labels = [lab for pair in sheet.points for lab in pair] + [sheet.findChild(type(sheet.points[0][0]))]
        for lab in labels:
            if lab is None or not lab.isVisible() or not lab.wordWrap():
                continue
            need = lab.heightForWidth(lab.width())
            assert need <= lab.height() + 1, f"{lab.text()[:40]!r} needs {need} px, has {lab.height()} at {size}"
    finally:
        d.close()
