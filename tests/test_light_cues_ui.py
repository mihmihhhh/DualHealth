"""Light-bar cues in the app: the Settings switch (greyed out until the lights are confirmed) and the test flows that
call LightCue (begin → phases → end). A recording stand-in for LightCue checks which phase each flow shows and that
`end()` is reached on every way out: a result, cancel, leaving the page, the controller disconnecting. One flow also
runs against the real LightCue and the simulated light bar."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402


@pytest.fixture
def driver(monkeypatch, tmp_path):
    from dualsense_health.sim import device as simdev
    from dualsense_health.sim.driver import AppDriver

    simdev.SIM_NVM.clear()
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    made = []

    def make(scenario="healthy"):
        d = AppDriver(scenario)
        made.append(d)
        return d

    yield make
    for d in made:
        d.close()


def unplug(d, timeout=6.0):
    """Pull the cable and wait until the app has said so (the hub's `disconnected` signal; it reconnects the simulated
    pad by itself a moment later, so its `ds` is not a reliable thing to wait on)."""
    import time

    seen = []
    d.hub.disconnected.connect(lambda reason: seen.append(reason))
    d.sim.unplug()
    end = time.monotonic() + timeout
    while not seen and time.monotonic() < end:
        d.pump(0.1)
    assert seen, "the app never noticed the disconnect"


class FakeCue:
    """Stands in for diagnostics.light_cues.LightCue: records what a flow asks for."""

    made: list[FakeCue] = []

    def __init__(self, hub, test: str) -> None:
        self.test, self.shows, self.ended, self.shown = test, [], 0, None
        FakeCue.made.append(self)

    def show(self, phase) -> bool:
        from dualsense_health.diagnostics import light_cues

        p = light_cues.PHASES[phase] if isinstance(phase, str) else phase
        self.shows.append(p.name)
        self.shown = p
        return True

    def end(self) -> None:
        self.ended += 1


@pytest.fixture
def cues(monkeypatch):
    from dualsense_health.diagnostics import light_cues
    from dualsense_health.ui import cue_flow

    FakeCue.made = []
    monkeypatch.setattr(light_cues, "LightCue", FakeCue)
    monkeypatch.setattr(cue_flow, "DONE_HOLD_MS", 40)  # green is held 40 ms here, not 1.8 s

    def last(test: str) -> FakeCue:
        return [c for c in FakeCue.made if c.test == test][-1]

    return last


def real_cues(d):
    """Switch the real cues on for the connected simulated controller (setting on, lights confirmed)."""
    from dualsense_health.diagnostics import light_cues
    from dualsense_health.monitor import settings

    settings.save(light_cues.SETTING, True)
    light_cues.confirm(d.hub, True)


# ------------------------------------------------------------------------------------------------ the switch
def test_the_switch_is_greyed_out_with_a_reason_until_the_lights_are_confirmed(driver):
    from dualsense_health.diagnostics import light_cues
    from dualsense_health.monitor import settings

    d = driver()
    page = d.page("Settings")
    assert settings.load()[light_cues.SETTING] is False  # off by default
    assert not page.cues.isEnabled() and not page.cues.on
    assert "Sound & light" in page.cues.toolTip() and page.cues.toolTip() == page.cues_row.toolTip()
    QTest.mouseClick(page.cues_row, Qt.MouseButton.LeftButton)  # clicking the row does nothing either
    assert not page.cues.on and settings.load()[light_cues.SETTING] is False
    light_cues.confirm(d.hub, True)  # a person answered Yes in Sound & light
    page._update_cues()
    assert page.cues.isEnabled() and "Blue: do it" in page.cues.toolTip()  # the legend, not a reason
    QTest.mouseClick(page.cues_row, Qt.MouseButton.LeftButton)
    assert page.cues.on and settings.load()[light_cues.SETTING] is True
    light_cues.confirm(d.hub, False)  # the lights failed later: locked again, the choice is kept but shows as off
    page._update_cues()
    assert not page.cues.isEnabled() and not page.cues.on and settings.load()[light_cues.SETTING] is True


def test_the_switch_asks_to_connect_first_and_follows_the_saved_choice(driver):
    from dualsense_health.diagnostics import light_cues
    from dualsense_health.monitor import settings

    d = driver()
    page = d.page("Settings")
    light_cues.confirm(d.hub, True)
    settings.save(light_cues.SETTING, True)
    page._update_cues()
    assert page.cues.isEnabled() and page.cues.on
    pad, d.hub.ds = d.hub.ds, None  # nothing connected
    try:
        page._update_cues()
        assert not page.cues.isEnabled() and not page.cues.on
        assert page.cues.toolTip() == "Connect the controller first."
    finally:
        d.hub.ds = pad
    page._update_cues()
    assert page.cues.isEnabled() and page.cues.on  # connected again: the saved choice is back


# ------------------------------------------------------------------------------------------------ the bounce test
def test_the_bounce_test_goes_ready_go_stop_done_and_puts_the_light_back(driver, cues):
    d = driver()
    page = d.page("Buttons")
    page.toggle_bounce()
    cue = cues("buttons_bounce")
    assert cue.shows == ["ready"]
    for _ in range(3):
        d.sim.press("cross", 60)
        d.pump(0.1)
    page._refresh_counts()
    assert cue.shows[-1] == "go"  # tapping
    for _ in range(18):
        d.sim.press("cross", 60)
        d.pump(0.1)
    page._refresh_counts()
    assert cue.shows[-1] == "stop"  # enough taps: hands off
    page.toggle_bounce()  # Done: a result
    assert cue.shows[-1] == "done" and cue.ended == 0
    d.pump(0.2)
    assert cue.ended == 1  # held a moment, then the light is put back


def test_the_bounce_test_ends_its_cue_on_cancel_leaving_and_disconnect(driver, cues):
    d = driver()
    page = d.page("Buttons")
    page.toggle_bounce()
    page.toggle_bounce()  # nothing tapped: no result
    assert cues("buttons_bounce").ended == 1 and "done" not in cues("buttons_bounce").shows
    page.toggle_bounce()
    d.page("Sticks")  # leave the page
    assert cues("buttons_bounce").ended == 1
    d.page("Buttons")
    page.toggle_bounce()
    unplug(d)
    assert cues("buttons_bounce").ended == 1


def test_the_real_cue_lights_the_bar_and_puts_it_back(driver):
    from dualsense_health.diagnostics import light_cues

    d = driver()
    real_cues(d)
    page = d.page("Buttons")
    before = d.hub.output.lightbar
    page.toggle_bounce()
    assert d.sim.output.lightbar == light_cues.READY.colour
    d.sim.press("cross", 60)
    d.pump(0.1)
    page._refresh_counts()
    assert d.sim.output.lightbar == light_cues.GO.colour
    d.page("Sticks")  # leaving puts it back
    assert d.hub.output.lightbar == before


def test_nothing_is_lit_while_the_setting_is_off(driver):
    from dualsense_health.diagnostics import light_cues

    d = driver()
    light_cues.confirm(d.hub, True)  # confirmed, but the setting is off (the default)
    page = d.page("Buttons")
    page.toggle_bounce()
    d.sim.press("cross", 60)
    d.pump(0.1)
    page._refresh_counts()
    assert d.sim.output.lightbar not in (light_cues.READY.colour, light_cues.GO.colour)
    page.toggle_bounce()


# ------------------------------------------------------------------------------------------------ sticks
def test_the_drift_check_is_white_then_red_then_green(driver, cues, monkeypatch):
    from dualsense_health.ui.pages import sticks

    monkeypatch.setattr(sticks, "REST_SECONDS", 2)
    d = driver()
    page = d.page("Sticks")
    page.start_rest()
    cue = cues("sticks_drift")
    assert cue.shows == ["ready"]
    d.pump(1.3)
    assert "stop" in cue.shows  # still: hands off while it measures
    d.pump(2.5)
    assert cue.shows[-1] == "done" and cue.ended == 1 and page.mode is None


def test_the_drift_check_ends_its_cue_when_you_leave_or_unplug(driver, cues):
    d = driver()
    page = d.page("Sticks")
    page.start_rest()
    d.page("Buttons")
    assert cues("sticks_drift").ended >= 1
    d.page("Sticks")
    page.start_rest()
    unplug(d)
    assert cues("sticks_drift").ended >= 1


def test_the_range_check_is_ready_go_and_ends_on_an_unfinished_circle(driver, cues):
    d = driver()
    page = d.page("Sticks")
    page.toggle_circ()
    cue = cues("sticks_range")
    assert cue.shows == ["ready"]
    import math

    for k in range(24):  # a part-circle (about a fifth of the edge), slowly: the live line is read every 0.25 s
        a = k / 20
        d.sim.move_stick("left", math.cos(a), math.sin(a))
        d.sim.move_stick("right", math.cos(a), math.sin(a))
        d.pump(0.03)
    assert "go" in cue.shows
    d.sim.move_stick("left", 0, 0)
    d.sim.move_stick("right", 0, 0)
    page.toggle_circ()  # Done after a part-circle: a retest, not a result
    assert "done" not in cue.shows and cue.ended == 1


# ------------------------------------------------------------------------------------------------ triggers, haptics
def test_the_trigger_range_check_goes_ready_go_done(driver, cues):
    d = driver()
    page = d.page("Triggers")
    page.toggle_range()
    cue = cues("triggers_range")
    assert cue.shows == ["ready"]
    for v in (80, 200, 255, 255, 0):
        d.sim.set_triggers(v, v)
        d.pump(0.12)
    assert "go" in cue.shows
    page.toggle_range()
    assert cue.shows[-1] == "done"
    d.pump(0.2)
    assert cue.ended == 1


def test_the_trigger_checks_end_their_cues_on_cancel_leave_and_unplug(driver, cues):
    d = driver()
    page = d.page("Triggers")
    page.toggle_range()
    page.toggle_range()  # nothing pulled: a retest
    assert cues("triggers_range").ended == 1 and "done" not in cues("triggers_range").shows
    page.start_motor_test()
    motor = cues("triggers_motor")
    assert motor.shows[0] == "ready"
    d.page("Buttons")  # leave mid-test (the simulated motors settle at once, so there is no time to spare)
    assert motor.ended >= 1
    d.page("Triggers")
    d.pump(0.5)
    page.start_motor_test()
    d.pump(4.0)  # run to the end: green, held, then the light goes back
    finished = cues("triggers_motor")
    assert finished is not motor and finished.shows[-1] == "done" and finished.ended == 1
    d.page("Triggers")
    page.start_motor_test()
    unplug(d)
    assert cues("triggers_motor").ended >= 1


def test_the_haptics_check_is_white_then_red_and_ends_on_leaving(driver, cues):
    d = driver()
    page = d.page("Haptics")
    page.start_check()
    cue = cues("haptics_check")
    assert cue.shows[0] == "ready"
    d.pump(1.6)
    assert "stop" in cue.shows
    d.page("Buttons")
    assert cue.ended >= 1


def test_the_haptics_check_ends_its_cue_when_unplugged(driver, cues):
    d = driver()
    page = d.page("Haptics")
    page.start_check()
    unplug(d)
    assert cues("haptics_check").ended >= 1


# ------------------------------------------------------------------------------------------------ touch & motion
def test_the_motion_check_is_white_then_red_then_green(driver, cues):
    d = driver()
    page = d.page("Touch & motion")
    page._timed("motion", 2)
    cue = cues("touch_motion")
    assert cue.shows[0] == "ready"
    d.pump(1.5)
    assert "stop" in cue.shows
    d.pump(1.5)
    assert cue.shows[-1] in ("done", "stop")
    d.pump(0.3)
    assert cue.ended == 1


def test_the_steadiness_check_goes_blue_and_ends_on_leaving_or_unplugging(driver, cues):
    d = driver()
    page = d.page("Touch & motion")
    page._timed("jitter", 30)
    cue = cues("touch_motion")
    d.pump(1.5)
    assert cue.shows[:2] == ["ready", "go"]
    d.page("Buttons")
    assert cue.ended == 1
    d.page("Touch & motion")
    page._mode = None
    page.timer.stop()
    page._timed("jitter", 30)
    unplug(d)
    assert cues("touch_motion").ended == 1


# ------------------------------------------------------------------------------------------------ checkup, calibration
def test_the_checkup_shows_nothing_in_the_internal_check_then_follows_the_steps(driver, cues):
    d = driver()
    d.pump(1)
    page = d.page("Overview")
    page._checkup_clicked()
    import time

    end = time.monotonic() + 30
    while getattr(page.checkup, "_phase", "") != "vibration" and time.monotonic() < end:
        d.pump(0.1)
    assert getattr(page.checkup, "_phase", "") == "vibration"
    cue = cues("checkup")
    assert cue.shows[0] == "ready"  # the internal check before it showed nothing
    d.pump(1.5)
    assert "stop" in cue.shows
    page._checkup_clicked()  # Stop
    d.pump(0.3)
    assert cue.ended >= 1


def test_leaving_overview_puts_the_checkup_light_back(driver, cues):
    d = driver()
    d.pump(1)
    page = d.page("Overview")
    page._checkup_clicked()
    import time

    end = time.monotonic() + 30
    while getattr(page.checkup, "_phase", "") != "vibration" and time.monotonic() < end:
        d.pump(0.1)
    cue = cues("checkup")
    d.page("Buttons")
    assert cue.ended >= 1
    d.page("Overview")
    page._checkup_clicked()  # stop it
    d.pump(0.3)


def test_the_calibration_cards_follow_their_stage(driver, cues):
    d = driver()
    sticks = d.page("Sticks")
    # (card, the first measuring stage's phase, a moving stage): the centre wizard is hands off while it measures and
    # blue at the corners; the range card is blue while circling
    for card, first, moving in ((sticks.calibrate, "stop", "corners"), (sticks.range_fix, "go", "rotating")):
        card.show()
        card._stage = "measure_before"
        card._sync_cue()
        cue = cues("calibration")
        assert cue.shows[-1] == first
        card._stage = moving
        card._sync_cue()
        assert cue.shows[-1] == "go"
        card._stage = "idle"  # cancelled or failed: the light goes back, no green
        card._sync_cue()
        assert cue.ended == 1 and "done" not in cue.shows
        card._stage = "measure_after"
        card._sync_cue()
        finishing = cues("calibration")
        card._stage = "done"  # finished with a result: green for a moment, then back
        card._sync_cue()
        assert finishing.shows[-1] == "done"
        d.pump(0.2)
        assert finishing.ended == 1
        card._stage = "idle"
        card._sync_cue()
        card.hide()


def test_leaving_the_page_ends_a_calibration_cue(driver, cues):
    d = driver()
    sticks = d.page("Sticks")
    card = sticks.range_fix
    card.show()
    card._stage = "rotating"
    card._sync_cue()
    cue = cues("calibration")
    d.page("Buttons")
    assert cue.ended >= 1
    card._stage = "idle"


def test_the_internal_check_and_light_tests_never_get_a_cue():
    from dualsense_health.diagnostics import light_cues

    assert light_cues.available(None, "internal_check") == (False, "Not used in this test.")
    assert light_cues.available(None, "sound_light") == (False, "Not used in this test.")
    assert set(light_cues.NEVER).isdisjoint(light_cues.TESTS)


# ---------------------------------------------------------------------------------- the line at a test's start
def _hint(d):
    return d.window.cue_hint


def test_the_cue_line_is_on_the_test_pages_only_and_says_why_cues_are_off(driver):
    from dualsense_health.diagnostics import light_cues
    from dualsense_health.ui.cue_hint import PAGES as CUE_PAGES

    d = driver()
    hint = _hint(d)
    d.page("Overview")
    assert not hint.isVisibleTo(d.window)  # not a test page
    for name in CUE_PAGES:
        d.page(name)
        assert hint.isVisibleTo(d.window), name
        assert hint.state == "locked" and hint.line() == "Light cues off · Set up lights"  # lights never confirmed
        assert hint.toolTip() == light_cues.available(d.hub, "")[1] and "Sound & light" in hint.toolTip()
    d.page("Sound & light")  # the page whose own light tests never use cues
    assert not hint.isVisibleTo(d.window)
    d.page("Settings")
    assert not hint.isVisibleTo(d.window)


def test_clicking_the_locked_line_goes_to_sound_and_light(driver):
    from dualsense_health.ui.main_window import PAGES

    d = driver()
    d.page("Sticks")
    QTest.mouseClick(_hint(d), Qt.MouseButton.LeftButton)
    d.pump(0.3)
    assert d.window.stack.currentIndex() == PAGES.index("Sound & light")


def test_the_line_turns_the_cues_on_and_off_in_place_and_settings_agrees(driver):
    from dualsense_health.diagnostics import light_cues
    from dualsense_health.monitor import settings

    d = driver()
    light_cues.confirm(d.hub, True)  # a person answered Yes in Sound & light
    d.page("Buttons")
    hint = _hint(d)
    hint.refresh()
    assert hint.state == "off" and hint.line() == "Light cues off · Turn on" and "light" in hint.toolTip().lower()
    QTest.mouseClick(hint, Qt.MouseButton.LeftButton)  # on, without leaving the test page
    assert hint.state == "on" and hint.line() == "Light cues on · Turn off"
    assert settings.load()[light_cues.SETTING] is True and "Blue: do it" in hint.toolTip()
    assert d.window.stack.currentIndex() == 2  # still on Buttons
    settings_page = d.page("Settings")  # the switch there shows the same choice
    assert settings_page.cues.on
    d.page("Buttons")
    QTest.keyClick(hint, Qt.Key.Key_Space)  # the keyboard works too
    assert hint.state == "off" and settings.load()[light_cues.SETTING] is False
    d.page("Settings")
    assert not settings_page.cues.on


def test_the_line_follows_the_switch_in_settings_and_hides_without_a_controller(driver):
    from dualsense_health.diagnostics import light_cues
    from dualsense_health.monitor import settings

    d = driver()
    light_cues.confirm(d.hub, True)
    settings.save(light_cues.SETTING, True)  # switched on in Settings
    d.page("Triggers")
    assert _hint(d).state == "on"
    pad, d.hub.ds = d.hub.ds, None
    try:
        _hint(d).refresh()
        assert not _hint(d).isVisibleTo(d.window)  # no controller: the page is veiled, there is nothing to guide
    finally:
        d.hub.ds = pad
    _hint(d).refresh()
    assert _hint(d).isVisibleTo(d.window)
