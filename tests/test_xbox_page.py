"""Compatibility (owner, 2026-12-14): the Xbox translator as its own page, out of Settings. The switch still opens the
notice first, HidHide gets its own optional switch, the live line keeps its calm tones (§88), and the Xbox pad lights
from the very report games receive, so every Xbox input can be tried. The page itself is built on any system (the
dropdown lists it on Windows only)."""

from __future__ import annotations

import sys
import types
from html import unescape

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from dualsense_health.protocol.constants import Hat  # noqa: E402
from dualsense_health.translator import notice, xusb  # noqa: E402
from dualsense_health.ui.widgets import xbox_pad  # noqa: E402


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


class _Hub:
    ds = None

    def __init__(self):
        from PySide6.QtCore import QObject, Signal

        class S(QObject):
            state = Signal(object)
            connected = Signal(object)
            disconnected = Signal(object)

        self._s = S()
        self.state, self.connected, self.disconnected = self._s.state, self._s.connected, self._s.disconnected


def _fake_tr(running=False, status=("ready", notice.READY), hide=("off", notice.HIDE_OFF)):
    calls = []
    changed = types.SimpleNamespace(connect=lambda fn: None, emit=lambda: None)
    tr = types.SimpleNamespace(changed=changed, engine=types.SimpleNamespace(running=running), status=lambda: status,
                               hide_status=lambda: hide, set_hide=lambda on: calls.append(("hide", on)),
                               set_enabled=lambda on: calls.append(("on", on)), calls=calls)

    def set_kind(kind):
        from dualsense_health.monitor import settings

        calls.append(("kind", kind))
        settings.save(notice.KIND_SETTING, kind)
        return True, ""

    tr.set_kind = set_kind
    return tr


def _page(app, monkeypatch, tmp_path, tr, hiding=False, size=(1200, 760)):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    if hiding:  # the person turned hiding on earlier
        monkeypatch.setattr(notice, "hide_wanted", lambda cfg=None: True)
    from dualsense_health.ui.pages.xbox import XboxPage

    page = XboxPage(_Hub())
    monkeypatch.setattr(page, "_translator", lambda: tr)
    page.resize(*size)
    page.show()
    app.processEvents()
    page.refresh()
    return page


# ------------------------------------------------------------------------------------------------ where it lives
def test_the_page_is_in_the_dropdown_on_windows_only():
    from dualsense_health.ui.main_window import PAGES, XBOX

    assert (XBOX in PAGES) is (sys.platform == "win32")
    if XBOX in PAGES:
        assert PAGES.index(XBOX) == PAGES.index("History") + 1 and PAGES[-2:] == ("Help", "Settings")


@pytest.mark.skipif(sys.platform != "win32", reason="the page is Windows only")
def test_switching_on_first_shows_the_notice_from_the_page(monkeypatch, tmp_path):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    from dualsense_health.monitor import settings

    settings.save("intro", False)
    from dualsense_health.sim.driver import AppDriver

    d = AppDriver("healthy", size=(1280, 820))
    try:
        page = d.page("Compatibility")
        d.pump(0.3)
        page.xbox_row.mousePressEvent(None)  # a click on the row
        d.pump(0.6)
        assert d.window.translator_sheet.isVisible() and not page.xbox.on
        d.window.translator_sheet.close_sheet(False)
        d.pump(0.4)
        d.window._set_offline(True, wait=False)  # no controller: the page stays usable, never veiled
        d.pump(0.3)
        assert not d.window.offline.isVisible()
    finally:
        d.close()


# ------------------------------------------------------------------------------------------------ the rows
def test_the_switch_says_what_ps_does(app, monkeypatch, tmp_path):
    from dualsense_health.ui.translator_sheet import PS_HINT

    page = _page(app, monkeypatch, tmp_path, _fake_tr())
    assert page.xbox_row.toolTip() == PS_HINT


@pytest.mark.parametrize("mode", ["dark", "light"])
def test_replug_is_a_calm_to_do_not_a_warning_or_an_error(app, monkeypatch, tmp_path, mode):
    """§88 on the page: the HidHide sentence is a to-do in the plain text colour with a bold "To do:"."""
    from dualsense_health.ui import theme

    theme.apply(app, mode)
    try:
        page = _page(app, monkeypatch, tmp_path, _fake_tr(True, ("running", notice.RUNNING + " (player 1)."),
                                                          ("replug", notice.HIDE_REPLUG)), hiding=True)
        html = page.hide_sub.text()
        assert notice.HIDE_REPLUG in unescape(html) and "<b>To do:</b>" in html
        assert theme.WATCH.lower() not in html.lower() and "#ff8286" not in html.lower()
        assert f"color:{theme.TEXT};" in html
        assert page.xbox.on and notice.RUNNING in unescape(page.xbox_sub.text())
    finally:
        theme.apply(app, "dark")


def test_nothing_hidden_is_soft_amber_and_a_real_failure_is_red(app, monkeypatch, tmp_path):
    from dualsense_health.ui import theme

    tr = _fake_tr(True, ("running", "On."), ("error", notice.HIDE_BLOCKED_US))
    page = _page(app, monkeypatch, tmp_path, tr, hiding=True)
    assert f"color:{theme.WATCH};" in page.hide_sub.text()
    tr.hide_status = lambda: ("error", "Couldn't show the DualSense to games again: x")
    page.refresh()
    html = page.hide_sub.text()
    assert f"color:{theme.WATCH};" not in html and "Couldn&#x27;t show" in html or "Couldn't show" in unescape(html)


def test_a_missing_driver_is_amber_and_off_is_the_plain_explanation(app, monkeypatch, tmp_path):
    from dualsense_health.ui import theme
    from dualsense_health.ui.pages.xbox import XBOX_SUB

    tr = _fake_tr(False, ("no_driver", notice.NO_DRIVER))
    page = _page(app, monkeypatch, tmp_path, tr)
    assert f"color:{theme.WATCH};" in page.xbox_sub.text() and "ViGEmBus" in unescape(page.xbox_sub.text())
    tr.status = lambda: ("ready", notice.READY)
    page.refresh()
    assert unescape(page.xbox_sub.text()).count(XBOX_SUB) == 1 and not page.xbox.on


def test_hiding_is_off_until_the_person_turns_it_on():
    """Owner, 2026-12-14: HidHide is an extra; nothing is hidden by default, even when it's installed."""
    from dualsense_health.monitor import settings

    assert notice.HIDE_DEFAULT is False and settings.DEFAULTS[notice.HIDE_SETTING] is False
    assert notice.hide_wanted({}) is False and notice.hide_wanted({notice.HIDE_SETTING: True}) is True


def test_turning_hiding_on_asks_first_and_no_means_off(app, monkeypatch, tmp_path):
    tr = _fake_tr(hide=("waiting", notice.HIDE_WAITING))
    page = _page(app, monkeypatch, tmp_path, tr)
    assert not page.hide.on  # off by default
    monkeypatch.setattr(page, "_confirm_hide", lambda: False)
    page.hide.toggled.emit(True)
    assert ("hide", True) not in tr.calls and not page.hide.on
    monkeypatch.setattr(page, "_confirm_hide", lambda: True)
    page.hide.toggled.emit(True)
    assert ("hide", True) in tr.calls
    asked = []
    monkeypatch.setattr(page, "_confirm_hide", lambda: asked.append(1) or True)
    page.hide.toggled.emit(False)  # switching off never asks
    assert asked == [] and ("hide", False) in tr.calls


def test_the_facts_say_what_is_true_and_put_anti_cheat_on_the_person():
    import re

    from dualsense_health.ui.pages import xbox

    facts = [re.sub(r"<[^>]+>", "", f) for f in xbox.FACTS]
    steam, epic, anti = facts
    assert "Steam Input already does this" in steam and "two Xbox controllers" in steam
    assert "Epic" in epic and "EA app" in epic and "nothing like Steam Input" in epic
    assert "Not yet tried with a real game" in epic  # researched, never run against a real Epic / EA game
    assert "Not fully tested" in anti and "up to you" in anti
    assert notice.NOTICE_VERSION >= 3  # the wording changed: people agree again


def test_the_page_says_how_hidhide_joins_in():
    """Owner, item 9: once HidHide is installed DualHealth finds it by itself; the first time may need a replug."""
    from dualsense_health.ui.pages import xbox

    assert "DualHealth finds it by itself" in xbox.HIDE_JOINS and "replug the controller or restart" in xbox.HIDE_JOINS
    assert "turn on the switch above" in xbox.HIDE_MISSING and "two controllers" in xbox.HIDE_MISSING


def test_the_missing_row_shows_both_sentences(app, monkeypatch, tmp_path):
    from dualsense_health.ui.pages import xbox

    page = _page(app, monkeypatch, tmp_path, _fake_tr(hide=("not_installed", notice.HIDE_NOT_INSTALLED)))
    text = unescape(page.get_row.sub.text())
    assert xbox.HIDE_MISSING in text and xbox.HIDE_JOINS in text


def test_hidhide_is_found_again_when_the_window_comes_back_to_the_front(app, monkeypatch, tmp_path):
    """Owner, item 9b: the person installs HidHide from the maker's page in the browser and returns; the switch is
    there without leaving the page (re-detected on application activation, not only when the page is shown)."""
    from PySide6.QtCore import Qt

    tr = _fake_tr(hide=("not_installed", notice.HIDE_NOT_INSTALLED))
    page = _page(app, monkeypatch, tmp_path, tr)
    assert page.get_row.isVisible() and not page.hide.isEnabled()
    for _ in range(3):
        app.processEvents()  # (the window's own first activation has been handled)
    tr.hide_status = lambda: ("waiting", notice.HIDE_WAITING)  # installed in the meantime
    app.processEvents()
    assert page.get_row.isVisible()  # nothing noticed yet: no focus event
    app.applicationStateChanged.emit(Qt.ApplicationState.ApplicationInactive)
    assert page.get_row.isVisible()  # leaving the window finds nothing new either
    app.applicationStateChanged.emit(Qt.ApplicationState.ApplicationActive)
    app.processEvents()
    assert not page.get_row.isVisible() and page.hide.isEnabled()


def test_a_page_nobody_sees_does_not_look_for_hidhide_on_focus(app, monkeypatch, tmp_path):
    from PySide6.QtCore import Qt

    tr = _fake_tr(hide=("not_installed", notice.HIDE_NOT_INSTALLED))
    page = _page(app, monkeypatch, tmp_path, tr)
    page.setVisible(False)
    seen = []
    tr.hide_status = lambda: seen.append(1) or ("waiting", notice.HIDE_WAITING)
    app.applicationStateChanged.emit(Qt.ApplicationState.ApplicationActive)
    assert seen == []


def test_without_hidhide_the_switch_is_off_and_only_the_makers_page_is_offered(app, monkeypatch, tmp_path):
    opened = []
    from dualsense_health.ui.pages import xbox

    monkeypatch.setattr(xbox.QDesktopServices, "openUrl", lambda u: opened.append(u.toString()))
    page = _page(app, monkeypatch, tmp_path, _fake_tr(hide=("not_installed", notice.HIDE_NOT_INSTALLED)))
    assert not page.hide.isEnabled() and not page.hide.on
    assert page.get_row.isVisible()
    page.get_hidhide.click()
    assert opened == ["https://github.com/nefarius/HidHide/releases"]  # a page in the browser, never an install


def test_with_hidhide_the_switch_is_usable_and_the_download_row_is_gone(app, monkeypatch, tmp_path):
    page = _page(app, monkeypatch, tmp_path, _fake_tr(hide=("waiting", notice.HIDE_WAITING)))
    assert page.hide.isEnabled() and not page.get_row.isVisible()


def test_switching_on_before_the_notice_never_starts_the_translator(app, monkeypatch, tmp_path):
    tr = _fake_tr()
    page = _page(app, monkeypatch, tmp_path, tr)
    monkeypatch.setattr(notice, "accepted", lambda *a: False)
    page._on_xbox(True)
    assert ("on", True) not in tr.calls and not page.xbox.on


# ------------------------------------------------------------------------------------------------ the Xbox pad
def _state(**kw):
    from dualsense_health.protocol.constants import ChargingState, Transport
    from dualsense_health.protocol.input_report import Buttons, ControllerState, TouchPoint, TriggerFeedback

    axes = {k: kw.pop(k) for k in ("l2", "r2", "left_x", "left_y", "right_x", "right_y", "touch") if k in kw}
    base = dict(
        transport=Transport.USB, left_x=128, left_y=128, right_x=128, right_y=128, l2=0, r2=0, seq=0,
        buttons=Buttons(**kw), gyro_raw=(0, 0, 0), accel_raw=(0, 8192, 0), sensor_timestamp=0,
        touch=(TouchPoint(False, 0, 0, 0), TouchPoint(False, 1, 0, 0)), battery_level=5,
        charging=ChargingState.DISCHARGING, headphones=False, mic_plugged=False, mic_muted=False,
        right_trigger_fb=TriggerFeedback(9, 0, 0), left_trigger_fb=TriggerFeedback(9, 0, 0), raw=b"",
    )  # fmt: skip
    base.update(axes)
    return ControllerState(**base)


def test_every_xbox_input_can_be_reached_from_the_dualsense():
    """Trap: a mapping change that left an Xbox input unreachable would make 'All 19 work' impossible."""
    reach = set()
    for name in ("cross", "circle", "square", "triangle", "l1", "r1", "l3", "r3", "options", "create", "ps"):
        reach |= xbox_pad.seen(xusb.from_state(_state(**{name: True})))
    for hat in (Hat.N, Hat.S, Hat.E, Hat.W):
        reach |= xbox_pad.seen(xusb.from_state(_state(hat=hat)))
    reach |= xbox_pad.seen(xusb.from_state(_state(l2=255, r2=255, left_x=255, right_y=0)))
    assert reach == {k for k, _ in xbox_pad.INPUTS} and len(xbox_pad.INPUTS) == 19


def test_a_light_touch_or_drift_never_counts_as_tried():
    s = _state(l2=120, r2=60, left_x=128 + 40, left_y=128 - 30, right_x=128 + 20)
    r = xusb.from_state(s)
    assert xbox_pad.seen(r) == set()
    assert {"lt", "rt", "ls"} <= xbox_pad.pressed(r) and "rs" not in xbox_pad.pressed(r)
    deep = xusb.from_state(_state(l2=220, left_x=255))
    assert {"lt", "ls"} <= xbox_pad.seen(deep)


def test_the_touchpad_click_and_create_both_count_as_back():
    assert xbox_pad.seen(xusb.from_state(_state(touchpad=True))) == {"back"}
    assert xbox_pad.seen(xusb.from_state(_state(create=True))) == {"back"}


def test_the_page_counts_inputs_and_starts_again(app, monkeypatch, tmp_path):
    from dualsense_health.ui.pages.xbox import NO_CONTROLLER, count_text

    page = _page(app, monkeypatch, tmp_path, _fake_tr())
    page._show_count()
    assert page.count.text() == NO_CONTROLLER
    page.hub.ds = object()
    for name in ("cross", "circle"):
        page.on_state(_state(**{name: True}))
    assert page.count.text() == count_text(2) and page.pad.tested == {"a", "b"}
    page.again.click()
    assert page.pad.tested == set() and page.count.text() == count_text(0)
    assert count_text(19) == "All 19 Xbox inputs work."


def test_a_hidden_page_does_no_work(app, monkeypatch, tmp_path):
    page = _page(app, monkeypatch, tmp_path, _fake_tr())
    page.setVisible(False)
    page.on_state(_state(cross=True))
    assert page.pad.tested == set()


# ------------------------------------------------------------------------------------------------ Xbox or PS4 (§98)
def test_games_see_an_xbox_controller_unless_the_person_picks_ps4(app, monkeypatch, tmp_path):
    from dualsense_health.ui.pages import xbox

    tr = _fake_tr()
    page = _page(app, monkeypatch, tmp_path, tr)
    title = page.xbox_row.text.itemAt(0).widget()
    assert title.text() == xbox.XBOX_TITLE and page.pad.isVisible() and not page.ps4_pad.isVisible()
    assert page.kind_pills[notice.XBOX].objectName() == "" and page.kind_pills[notice.PLAYSTATION].objectName()
    page.kind_pills[notice.PLAYSTATION].click()
    app.processEvents()
    assert ("kind", notice.PLAYSTATION) in tr.calls
    assert title.text() == xbox.PS4_TITLE and page.xbox.accessibleName() == xbox.PS4_TITLE
    assert not page.pad.isVisible() and page.ps4_pad.isVisible() and page.count_row.isVisible()
    assert page.kind_pills[notice.PLAYSTATION].objectName() == ""
    assert "PS4" in page.xbox_sub.accessibleDescription()
    page.kind_pills[notice.PLAYSTATION].click()  # already chosen: nothing asked of the translator
    assert tr.calls.count(("kind", notice.PLAYSTATION)) == 1
    page.kind_pills[notice.XBOX].click()
    app.processEvents()
    assert title.text() == xbox.XBOX_TITLE and page.pad.isVisible() and not page.ps4_pad.isVisible()


def test_the_ps4_words_promise_only_what_it_does():
    from dualsense_health.ui.pages import xbox

    ps4 = xbox.KIND_SUB[notice.PLAYSTATION]
    assert "Adaptive triggers stay off" in ps4  # a virtual PS4 controller has none
    assert "PS5" not in ps4 and "PS3" not in ps4  # ViGEmBus can't present either
    assert "not the DualSense" in xbox.PS4_SUB


# ------------------------------------------------------------------------------------------------ the PS4 pad (§98)
def _ps4(state):
    from dualsense_health.translator import ds4

    return ds4.from_state(state)


def test_every_ps4_input_can_be_reached_from_the_dualsense():
    """Trap: a mapping change that left a PS4 input unreachable would make 'All 21 work' impossible."""
    from dualsense_health.protocol.input_report import TouchPoint
    from dualsense_health.ui.widgets import ps4_pad

    reach = set()
    for name in ("cross", "circle", "square", "triangle", "l1", "r1", "l3", "r3", "options", "create", "ps",
                 "touchpad"):
        reach |= ps4_pad.seen(ds4_fields(_state(**{name: True})))
    for hat in (Hat.N, Hat.S, Hat.E, Hat.W):
        reach |= ps4_pad.seen(ds4_fields(_state(hat=hat)))
    reach |= ps4_pad.seen(ds4_fields(_state(l2=255, r2=255, left_x=255, right_y=0)))
    reach |= ps4_pad.seen(ds4_fields(_state(touch=(TouchPoint(True, 3, 900, 400), TouchPoint(False, 1, 0, 0)))))
    assert reach == {k for k, _ in ps4_pad.INPUTS} and len(ps4_pad.INPUTS) == 21


def ds4_fields(state):
    from dualsense_health.translator import ds4

    return ds4.unpack(ds4.from_state(state))


def test_the_ps4_pad_reads_the_very_report_games_get():
    from dualsense_health.ui.widgets import ps4_pad

    assert ps4_pad.pressed(ps4_pad.NEUTRAL) == set() and ps4_pad.seen(ps4_pad.NEUTRAL) == set()
    f = ds4_fields(_state(cross=True, hat=Hat.NE, l2=120, left_x=128 + 20))
    on = ps4_pad.pressed(f)
    assert {"cross", "up", "right", "l2"} <= on and "ls" not in on  # a small tilt lights nothing
    assert ps4_pad.seen(f) == {"cross", "up", "right"}  # a half pull and a small tilt are not "tried"


def test_a_ps4_stick_counts_only_when_pushed_far_and_both_diagonals_light_two_keys():
    from dualsense_health.ui.widgets import ps4_pad

    assert ps4_pad.seen(ds4_fields(_state(left_x=128 + 30, left_y=128 - 20))) == set()
    assert "ls" in ps4_pad.seen(ds4_fields(_state(left_x=255)))
    assert "rs" in ps4_pad.seen(ds4_fields(_state(right_y=255)))
    assert ps4_pad.pressed(ds4_fields(_state(hat=Hat.SW))) == {"down", "left"}


def test_a_finger_on_the_touchpad_counts_and_a_click_is_its_own_input():
    from dualsense_health.protocol.input_report import TouchPoint
    from dualsense_health.ui.widgets import ps4_pad

    s = _state(touch=(TouchPoint(True, 5, 1000, 500), TouchPoint(False, 1, 0, 0)))
    assert ps4_pad.seen(ds4_fields(s)) == {"touch"}
    assert ps4_pad.seen(ds4_fields(_state(touchpad=True))) == {"click"}  # a click is not a touch: Back is Xbox's


def test_the_ps4_page_counts_inputs_and_starts_again(app, monkeypatch, tmp_path):
    from dualsense_health.ui.pages.xbox import NO_CONTROLLER_PS4, count_text

    page = _page(app, monkeypatch, tmp_path, _fake_tr())
    page.kind_pills[notice.PLAYSTATION].click()
    app.processEvents()
    page._show_count()
    assert page.count.text() == NO_CONTROLLER_PS4
    page.hub.ds = object()
    for name in ("cross", "square", "touchpad"):
        page.on_state(_state(**{name: True}))
    assert page.ps4_pad.tested == {"cross", "square", "click"} and not page.pad.tested  # only the pad on show
    assert page.count.text() == count_text(3, kind=notice.PLAYSTATION) == "3 of 21 PS4 inputs work."
    page.again.click()
    assert page.ps4_pad.tested == set() and page.count.text() == count_text(0, kind=notice.PLAYSTATION)
    assert count_text(21, kind=notice.PLAYSTATION) == "All 21 PS4 inputs work."


def test_the_ps4_pad_is_physical_and_stays_left_to_right(app):
    from PySide6.QtCore import Qt

    from dualsense_health.ui.widgets.ps4_pad import Ps4PadView

    app.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
    try:
        for pad in (Ps4PadView(), xbox_pad.XboxPadView()):
            assert pad.layoutDirection() == Qt.LayoutDirection.LeftToRight and not pad.isRightToLeft()
    finally:
        app.setLayoutDirection(Qt.LayoutDirection.LeftToRight)


# ------------------------------------------------------------------------------------------------ one room for both
@pytest.mark.parametrize("size", [(1280, 820), (1100, 700), (930, 600)])
def test_the_page_does_not_move_sideways_when_the_mode_changes(app, monkeypatch, tmp_path, size):
    """Owner, item 13: a 2-4 px shift between the two modes. The cause was the scroll bar appearing in one mode only;
    both modes now fill the same room, so the page stays where it is (and so do the drawings)."""
    from dualsense_health.ui.pages import xbox as xbox_page

    page = _page(app, monkeypatch, tmp_path, _fake_tr(), size=size)
    spots = {}
    for kind in (notice.XBOX, notice.PLAYSTATION):
        page.kind_pills[kind].click()
        app.processEvents()
        spots[kind] = (page.wrap.geometry().x(), page.wrap.width(), page.pads.mapTo(page, page.pads.rect().topLeft()),
                       page.pads.height(), page.kind_row.height(), page.xbox_row.height())
    assert spots[notice.XBOX] == spots[notice.PLAYSTATION]
    assert xbox_page.PAD_AIR >= 20  # real room between the drawing and the words under it


def test_the_drawing_has_air_before_the_count_under_it(app, monkeypatch, tmp_path):
    page = _page(app, monkeypatch, tmp_path, _fake_tr())
    page.resize(1280, 760)
    app.processEvents()
    gap = page.count_row.geometry().top() - page.pads.geometry().bottom()
    assert gap >= 24, f"only {gap} px between the drawing and its count"


def _windows_window(monkeypatch, tmp_path, size):
    """The real window with the Compatibility page in its list, as the Windows build has it (the fit audit does the
    same: the page is built on any system, the list only offers it on Windows)."""
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DSH_NO_HIDHIDE", "1")
    from dualsense_health.monitor import settings

    settings.save("intro", False)
    import dualsense_health.sim.driver as drv
    import dualsense_health.ui.main_window as mw

    pages = list(mw.PAGES)
    if mw.XBOX not in pages:
        pages.insert(pages.index("Help"), mw.XBOX)
    monkeypatch.setattr(mw, "PAGES", tuple(pages))
    monkeypatch.setattr(drv, "PAGES", tuple(pages))
    return drv.AppDriver("healthy", size=size)


def test_in_the_window_both_modes_fit_1280_by_820_and_the_page_stays_put(monkeypatch, tmp_path):
    """The page needs no scrolling at 1280 × 820 in either mode, so the scroll bar can't push it sideways."""
    from PySide6.QtWidgets import QScrollArea

    d = _windows_window(monkeypatch, tmp_path, (1280, 820))
    try:
        from dualsense_health.ui.main_window import XBOX

        page = d.page(XBOX)
        d.pump(0.5)
        area = page.parentWidget()
        while area is not None and not isinstance(area, QScrollArea):
            area = area.parentWidget()
        assert area is not None
        spots = []
        for kind in (notice.XBOX, notice.PLAYSTATION):
            monkeypatch.setattr(notice, "kind", lambda cfg=None, k=kind: k)
            page.refresh()
            d.pump(0.3)
            assert area.verticalScrollBar().maximum() == 0, f"{kind}: the page scrolls"
            spots.append((page.wrap.geometry().getRect(), page.pads.mapTo(page, page.pads.rect().topLeft())))
        assert spots[0] == spots[1]
    finally:
        d.close()


def test_the_menu_and_the_page_title_say_compatibility(monkeypatch, tmp_path):
    from dualsense_health import i18n

    d = _windows_window(monkeypatch, tmp_path, (1280, 820))
    try:
        from dualsense_health.ui.main_window import PAGES, XBOX

        assert XBOX == "Compatibility" and "PS to Xbox" not in PAGES and i18n.tr(XBOX) == "Compatibility"
        d.page(XBOX)
        d.pump(0.3)
        nav = d.window.nav
        assert nav.all_items[nav.index] == "Compatibility" and nav.shown("Compatibility") == "Compatibility"
        assert "Compatibility" in nav.all_items and "PS to Xbox" not in nav.all_items
    finally:
        d.close()


def test_the_page_tightens_its_spacing_only_when_the_window_is_too_short_for_it(app, monkeypatch, tmp_path):
    """A language whose text runs long (Japanese) on a short window: the page gives up some air (a lower drawing,
    shorter gaps) instead of scrolling; when the window has room, it keeps its roomy spacing."""
    from PySide6.QtWidgets import QScrollArea

    from dualsense_health.ui.pages import xbox as xbox_page

    page = _page(app, monkeypatch, tmp_path, _fake_tr())
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setWidget(page)
    area.resize(1200, 900)
    area.show()
    app.processEvents()
    assert not page.snug and page.pads.minimumHeight() >= 0 and page.ps4_pad.minimumHeight() == xbox_page.PAD_H
    area.resize(1200, 420)
    app.processEvents()
    app.processEvents()
    assert page.snug and page.ps4_pad.minimumHeight() == xbox_page.PAD_H_SNUG
    area.resize(1200, 900)
    app.processEvents()
    app.processEvents()
    assert not page.snug and page.ps4_pad.minimumHeight() == xbox_page.PAD_H
    area.close()
