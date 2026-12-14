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


def _page(app, monkeypatch, tmp_path, tr, hiding=False):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    if hiding:  # the person turned hiding on earlier
        monkeypatch.setattr(notice, "hide_wanted", lambda cfg=None: True)
    from dualsense_health.ui.pages.xbox import XboxPage

    page = XboxPage(_Hub())
    monkeypatch.setattr(page, "_translator", lambda: tr)
    page.resize(1200, 760)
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


def test_the_wording_puts_anti_cheat_on_the_person_and_points_to_the_switch():
    from dualsense_health.ui.pages import xbox

    titles = dict(xbox.FACTS)
    assert "up to you" in titles["Anti-cheat: your own choice"] and "Not fully tested" in titles[
        "Anti-cheat: your own choice"]
    assert "Hide the DualSense from games" in titles["If a game shows two controllers"]
    assert "above" in titles["If a game shows two controllers"]  # on the page itself: no "on the Compatibility page"
    assert "Epic, EA and other launchers" in titles and "Games from Steam don't need it" in titles
    assert notice.NOTICE_VERSION >= 3  # the wording changed: people agree again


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

    axes = {k: kw.pop(k) for k in ("l2", "r2", "left_x", "left_y", "right_x", "right_y") if k in kw}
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
    assert title.text() == xbox.XBOX_TITLE and page.pad.isVisible() and not page.ps4_line.isVisible()
    assert page.kind_pills[notice.XBOX].objectName() == "" and page.kind_pills[notice.PLAYSTATION].objectName()
    page.kind_pills[notice.PLAYSTATION].click()
    app.processEvents()
    assert ("kind", notice.PLAYSTATION) in tr.calls
    assert title.text() == xbox.PS4_TITLE and page.xbox.accessibleName() == xbox.PS4_TITLE
    assert not page.pad.isVisible() and not page.count_row.isVisible() and page.ps4_line.isVisible()
    assert page.kind_pills[notice.PLAYSTATION].objectName() == ""
    assert "PS4" in page.xbox_sub.accessibleDescription()
    page.kind_pills[notice.PLAYSTATION].click()  # already chosen: nothing asked of the translator
    assert tr.calls.count(("kind", notice.PLAYSTATION)) == 1
    page.kind_pills[notice.XBOX].click()
    app.processEvents()
    assert title.text() == xbox.XBOX_TITLE and page.pad.isVisible() and not page.ps4_line.isVisible()


def test_the_ps4_words_promise_only_what_it_does():
    from dualsense_health.ui.pages import xbox

    ps4 = xbox.KIND_SUB[notice.PLAYSTATION]
    assert "Adaptive triggers stay off" in ps4  # a virtual PS4 controller has none
    assert "PS5" not in ps4 and "PS3" not in ps4  # ViGEmBus can't present either
    assert "not the DualSense" in xbox.PS4_SUB
