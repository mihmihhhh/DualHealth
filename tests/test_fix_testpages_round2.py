"""Fix round after the 2026-12-13 audit, pages Triggers / Haptics / Sound & light / Touch & motion / Buttons:
one-off messages fade and clear (P2-4), no layout jumps (N-8, N-11), rumble ramps (P2-19), Bluetooth limits explained
before the click (P2-21), Yes/No order (P3-6b), step progress (P3-12), plain words (P2-11/12/13)."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from dualsense_health.protocol.constants import Transport  # noqa: E402
from dualsense_health.sim.driver import AppDriver  # noqa: E402


@pytest.fixture
def driver(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    made = []

    def make(scenario="healthy", size=(1100, 800)):
        d = AppDriver(scenario, size=size)
        made.append(d)
        return d

    yield make
    for d in made:
        d.close()


# ------------------------------------------------------------------------------------------------ P2-4
def test_one_off_message_fades_and_a_result_explanation_stays(driver):
    d = driver()
    page = d.page("Haptics")
    page.flash._timer.setInterval(150)  # the real wait is ~6 s
    page._say("Connect the controller first.", flash=True)
    assert page.status.text()
    d.pump(0.7)
    assert page.status.text() == ""
    page._say("Left actuator didn't move.")  # a result explanation is not a one-off
    d.pump(0.7)
    assert page.status.text()


def test_one_off_message_clears_when_the_page_is_shown_again(driver):
    d = driver()
    for name in ("Triggers", "Haptics", "Sound & light", "Touch & motion", "Buttons"):
        page = d.page(name)
        page.flash.say("Not available.", flash=True)
        d.page("Overview")
        d.pump(0.1)
        page = d.page(name)
        assert page.flash.status.text() == "", name


def test_one_off_message_clears_on_reconnect(driver):
    d = driver()
    page = d.page("Triggers")
    page._say("Disconnected during the test, so there's no result.", flash=True)
    page._on_connected(None)
    assert page.status.text() == ""


def test_the_status_line_keeps_its_height_when_it_fades(driver):
    d = driver()
    page = d.page("Haptics")
    h = page.status.height()
    page._say("Connect the controller first.", flash=True)
    d.pump(0.2)
    page.flash._fade()
    d.pump(0.6)
    assert page.status.text() == "" and page.status.height() == h


# ------------------------------------------------------------------------------------------------ N-8
def test_haptics_results_sit_under_their_own_actuator_and_empty_labels_are_hidden(driver):
    d = driver()
    page = d.page("Haptics")
    assert all(not lab.isVisible() for lab in page.result.values())
    page.start_check()
    d.pump(4.6)
    left, right = page.result["left"], page.result["right"]
    assert left.isVisible() and right.isVisible()
    view = page.view
    for side, lab in (("left", left), ("right", right)):
        centre = lab.x() + lab.width() / 2
        assert abs(centre - view.width() * view.GRIP_X[side]) <= 2, side


def test_haptics_grips_do_not_move_when_the_result_arrives(driver):
    d = driver()
    page = d.page("Haptics")
    before = page.view.geometry()
    page.start_check()
    d.pump(4.6)
    assert page.view.geometry() == before


# ------------------------------------------------------------------------------------------------ N-11
def test_sound_and_light_hero_does_not_move_for_ask_row_or_chips(driver):
    d = driver()
    page = d.page("Sound & light")
    before = page.view.geometry()
    page._ask("lightbar", "Did both side strips show every colour?")
    d.pump(0.1)
    assert page.ask_row.isVisible() and page.view.geometry() == before
    page.yes_btn.click()
    d.pump(0.1)
    assert page.view.geometry() == before
    page._result("speaker", "Speaker · good", "good")
    page._result("mic", "Microphone · good", "good")
    page._set_detail("The microphone hears your voice clearly.")
    d.pump(0.1)
    assert page.view.geometry() == before


# ------------------------------------------------------------------------------------------------ P3-6b
def test_yes_is_the_primary_answer_on_the_right_everywhere(driver):
    d = driver()
    page = d.page("Sound & light")
    assert page.no_btn.x() < page.yes_btn.x()
    assert page.no_btn.objectName() == "secondary" and page.yes_btn.objectName() != "secondary"
    tp = d.page("Triggers")
    tp.preset.setCurrentText("Heavy")
    d.pump(0.2)
    buttons = [b for b in tp.felt_box.findChildren(type(page.yes_btn))]
    buttons.sort(key=lambda b: b.x())
    assert [b.text() for b in buttons] == ["No", "Weak", "Yes"]
    assert [b.objectName() == "secondary" for b in buttons] == [True, True, False]


def test_triggers_answer_replaces_the_question_in_the_same_slot(driver):
    d = driver()
    tp = d.page("Triggers")
    tp.preset.setCurrentText("Heavy")
    d.pump(0.3)
    slot = tp.felt_slot.height()
    tp.record_felt("Weak")
    d.pump(0.3)
    assert not tp.felt_box.isVisible() and tp.felt_result.text() and tp.felt_slot.height() == slot


# ------------------------------------------------------------------------------------------------ P2-6b
def test_custom_editor_swaps_with_the_picker_and_moves_nothing(driver):
    d = driver(size=(930, 600))
    tp = d.page("Triggers")
    glyph = tp.ui["l2"]["glyph"].geometry()
    tp.toggle_custom()
    d.pump(0.4)
    assert tp.custom_box.isVisible() and not tp.preset.isVisible()
    assert tp.ui["l2"]["glyph"].geometry() == glyph, "the hero must not give way to the editor"
    tp.mode.setCurrentText("Ramp (slope)")
    d.pump(0.2)
    stage_bottom = tp.mapToGlobal(tp.rect().bottomLeft()).y()
    for sl, _val, _name in tp.sliders:
        assert sl.isVisible() and sl.mapToGlobal(sl.rect().bottomLeft()).y() <= stage_bottom
    assert len(tp.sliders) == 4
    tp.toggle_custom()  # Back
    assert tp.preset.isVisible()


# ------------------------------------------------------------------------------------------------ P2-19
def test_rumble_ramps_up_and_down_instead_of_jumping(driver):
    d = driver()
    page = d.page("Haptics")
    seen = []
    orig = page.hub.send
    page.hub.send = lambda st: (seen.append(st.rumble_left), orig(st))[1]
    page.rumble(200, 0, seconds=0.3)
    first = seen[0]
    assert first < 200, "must not start at full strength"
    d.pump(0.45)
    assert max(seen) == 200 and len({v for v in seen if 0 < v < 200}) >= 2, seen
    d.pump(0.5)
    assert d.hub.output.rumble_left == 0 and seen[-1] == 0


def test_check_results_stay_valid_with_the_ramp(driver):
    d = driver("dead-rumble")
    page = d.page("Haptics")
    page.start_check()
    d.pump(4.6)
    assert page.result["left"].text().endswith("needs attention") or "needs attention" in page.result["left"].text()
    assert "good" in page.result["right"].text()


# ------------------------------------------------------------------------------------------------ P3-12
def test_haptics_check_shows_which_step_it_is_on(driver):
    d = driver()
    page = d.page("Haptics")
    page.start_check()
    assert page.dots.isVisible() and "1 of 3" in page.status.text()
    d.pump(1.6)
    assert "2 of 3" in page.status.text()
    d.pump(3.5)
    assert not page.dots.isVisible()


def test_light_sequence_shows_progress(driver):
    d = driver()
    page = d.page("Sound & light")
    page.test_players()
    assert page.dots.isVisible() and " of 6" in page.status.text()
    page._stop_everything()
    assert not page.dots.isVisible()


# ------------------------------------------------------------------------------------------------ P2-21
def test_bluetooth_explains_audio_limits_before_the_click(driver):
    d = driver()
    d.sim.info = d.sim.info.__class__(b"sim", d.sim.info.product_id, d.sim.info.model, Transport.BLUETOOTH, "")
    page = d.page("Sound & light")
    page.hub.simulate = None  # as a real controller (the simulated message would win otherwise)
    page._refresh_availability()
    assert not page.check_btn.isEnabled() and "USB cable" in page.check_btn.toolTip()
    acts = page.audio_btn.menu_.actions()
    assert acts and all(not a.isEnabled() and "USB cable" in a.toolTip() for a in acts)
    assert "USB cable" in page.idle.text()  # the detail line went with Mac UX #17: the line under the hero says it
    assert all(a.isEnabled() for a in page.lights_btn.menu_.actions()), "lights work over Bluetooth"


def test_usb_enables_audio_when_the_device_is_there(driver):
    d = driver()
    page = d.page("Sound & light")
    page.tester.unavailable_reason = lambda: None
    page._refresh_availability()
    assert page.check_btn.isEnabled() and all(a.isEnabled() for a in page.audio_btn.menu_.actions())


def test_hd_patterns_are_greyed_out_with_the_reason(driver):
    d = driver()
    page = d.page("Haptics")  # simulated: HD isn't available
    hd = [a for a in page.feel_btn.menu_.actions() if a.text().startswith("HD")]
    assert hd and all(not a.isEnabled() and a.toolTip() for a in hd)
    rumble = [a for a in page.feel_btn.menu_.actions() if a.text().startswith("Rumble")]
    assert rumble and all(a.isEnabled() for a in rumble)


# ------------------------------------------------------------------------------------------------ words
def test_buttons_are_named_check_something(driver):
    d = driver()
    assert d.page("Triggers").motor_btn.text() == "Check motors"
    assert d.page("Triggers").range_btn.text() == "Check range"
    assert d.page("Haptics").check_btn.text() == "Check actuators"
    assert d.page("Touch & motion").jitter_btn.text() == "Check steadiness"
    assert d.page("Touch & motion").motion_btn.text() == "Check motion"
    assert d.page("Buttons").bounce_btn.text() == "Check bounce"
    assert d.page("Sound & light").check_btn.text() == "Check sound"


def test_motor_results_use_the_shared_states_and_plain_status(driver):
    d = driver("dead-motor")
    page = d.page("Triggers")
    page.start_motor_test()
    d.pump(8)
    assert "needs attention" in page.ui["r2"]["mverdict"].text()
    assert "good" in page.ui["l2"]["mverdict"].text()
    assert "R2 motor didn't move" in page.status.text()
    assert "zone" not in page.status.text() and "ms" not in page.status.text().split()


def test_haptics_result_has_numbers_only_in_the_tooltip(driver):
    d = driver()
    page = d.page("Haptics")
    page.start_check()
    d.pump(4.6)
    text = page.detail.accessibleDescription()
    assert "mg" not in text and "resting" not in text
    assert "mg" in page.detail.toolTip() and "resting" in page.detail.toolTip()


def test_dead_actuator_status_has_no_numbers(driver):
    d = driver("dead-rumble")
    page = d.page("Haptics")
    page.start_check()
    d.pump(4.6)
    assert "Left actuator didn't move" in page.status.text() and "mg" not in page.status.text()


def test_trigger_readout_says_resistance_on_and_keeps_the_zone_in_the_tooltip(driver):
    d = driver()
    tp = d.page("Triggers")
    tp.preset.setCurrentText("Heavy")
    d.pump(0.5)
    u = tp.ui["l2"]["motor"]
    assert u.text() == "resistance on" and "point" in u.toolTip()


def test_touch_results_are_plain_and_do_not_move_the_pad(driver):
    d = driver()
    page = d.page("Touch & motion")
    geo = page.pad.geometry()
    page._timed("motion", 1)
    d.pump(1.3)
    assert "Motion · good" in page.motion_result.text()
    assert "°/s" not in page.motion_detail.accessibleDescription()
    assert "°/s" in page.motion_detail.toolTip()
    assert page.pad.geometry() == geo
