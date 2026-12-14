"""Sticks & calibration: the minor-fix round after the final audit (2026-12-13).

P2-2 hero never moves · P2-3 checks blocked during a flow · P2-4 one-off messages fade · P2-7 labelled range bars ·
P2-21 Bluetooth explained before the click · P3-3 Keep/Undo fade · P3-6 one instruction place · P3-11 menu
descriptions · P2-11/12/13 wording.
"""

from __future__ import annotations

import pytest

from dualsense_health.protocol.constants import Transport


@pytest.fixture
def sim(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    from dualsense_health.sim import device as simdev
    from dualsense_health.sim.driver import AppDriver

    simdev.SIM_NVM.clear()
    made = []

    def make(scenario="offset", size=(1280, 820)):
        d = AppDriver(scenario, size=size)
        made.append(d)
        return d

    yield make
    for d in made:
        d.close()


def _plot_geometry(d, page):
    out = []
    for side in ("left", "right"):
        pl = page.cards[side]["plot"]
        out.append((pl.mapTo(d.window, pl.rect().topLeft()).y(), pl.height()))
    return out


def _bluetooth(d):
    d.sim.info = d.sim.info.__class__(b"sim", d.sim.info.product_id, d.sim.info.model, Transport.BLUETOOTH, "")


# ------------------------------------------------------------------------------------------------ P2-2
@pytest.mark.parametrize("size", [(1280, 820), (930, 600)])
def test_dials_are_centred_and_never_change_when_a_card_opens(sim, size):
    """Owner 2026-12-13: the dials sit in the vertical middle; a card opening makes them step back (smaller, the
    "focus" effect he asked to keep) and closing it restores them exactly. Chips never move them."""
    d = sim("offset", size)
    page = d.page("Sticks")
    d.pump(0.3)
    area = d.window.stack
    pl = page.cards["left"]["plot"]
    centre = pl.mapTo(area, pl.rect().center()).y()
    # 930 x 600 has no room to spare: the dials sit as high as they can there, still the same in every state
    assert abs(centre - area.height() / 2) <= (20 if size[1] > 700 else 90), (centre, area.height())
    idle = _plot_geometry(d, page)
    page._open_flow(page.calibrate, page.calibrate.advance)
    d.pump(0.6)
    opened = _plot_geometry(d, page)
    assert opened[0][1] <= idle[0][1], "a card never makes the dials bigger"
    page.calibrate.cancel()
    d.pump(4.5)
    assert _plot_geometry(d, page) == idle, "closing the card moved the dials"
    page.start_rest()
    d.pump(12.5)  # the drift result puts a chip under each dial
    assert page.cards["left"]["rest"].text() != ""
    assert _plot_geometry(d, page) == idle, "result chips moved the dials"


def test_card_buttons_appearing_move_nothing(sim):
    d = sim("offset")
    page = d.page("Sticks")
    card = page.calibrate
    page._open_flow(card, card.start_fine)
    d.pump(0.3)
    def centre_x() -> int:  # the label changes (Start → Again), so compare the middle of the button
        return card.go.mapTo(d.window, card.go.rect().center()).x()

    go_x = centre_x()
    d.pump(9)
    assert card.keep.isVisible()
    assert abs(centre_x() - go_x) <= 1, "Keep/Undo appearing shifted the main button"


# ------------------------------------------------------------------------------------------------ P2-3
def test_checks_are_disabled_with_a_reason_while_a_flow_runs(sim):
    d = sim("offset")
    page = d.page("Sticks")
    assert page.rest_btn.isEnabled() and page.circ_btn.isEnabled()
    page._open_flow(page.calibrate, page.calibrate.advance)
    d.pump(0.5)
    assert not page.rest_btn.isEnabled() and not page.circ_btn.isEnabled()
    assert "calibration" in page.rest_btn.toolTip().lower()
    page.start_rest()
    page.toggle_circ()
    assert page.mode is None, "a check started while the wizard was running"
    page.calibrate.cancel()
    d.pump(0.5)
    assert page.rest_btn.isEnabled() and page.circ_btn.isEnabled()


def test_waiting_for_keep_still_allows_the_checks(sim):
    d = sim("offset")
    page = d.page("Sticks")
    page._open_flow(page.calibrate, page.calibrate.start_fine)
    d.pump(9)
    assert page.calibrate.keep.isVisible() and not page.calibrate.busy()
    assert page.rest_btn.isEnabled(), "a result waiting for Keep is not 'busy'"


# ------------------------------------------------------------------------------------------------ P2-4
def test_one_off_status_fades_and_clears_on_show_and_reconnect(sim):
    from dualsense_health.ui.pages.flow_fx import ONE_OFF_MS

    d = sim("healthy")
    page = d.page("Sticks")
    page.say.say("Something went wrong.")
    assert page.status.text() and page.status.isVisible()
    assert page.say._timer.interval() == ONE_OFF_MS == 6000
    page.say._fade.setDuration(10)
    page.say._timer.setInterval(30)
    page.say.say("Something went wrong.")
    d.pump(0.6)
    assert page.status.text() == "" and not page.status.isVisible(), "the message did not fade away"
    page.say.say("Another one.")
    d.page("Buttons")
    d.page("Sticks")
    assert page.status.text() == "", "a one-off message survived leaving and returning"
    page.say.say("Stale.")
    page._on_connected(None)
    assert page.status.text() == ""


def test_instructions_and_results_do_not_fade(sim):
    d = sim("healthy")
    page = d.page("Sticks")
    page.say.keep("Put it down. Thumbs off.   10")
    page.say._timer.setInterval(30)
    d.pump(0.4)
    assert page.status.text().startswith("Put it down")
    page.say.clear()
    assert page.status.text().startswith("Put it down"), "clear() must leave instructions alone"


def test_the_left_sticks_note_survives_until_you_are_back(sim):
    d = sim("healthy")
    page = d.page("Sticks")
    page.start_rest()
    d.pump(0.3)
    d.page("Buttons")
    d.pump(0.3)
    assert "left Sticks" in page.status.text()
    d.page("Sticks")
    assert "left Sticks" in page.status.text(), "the note must be there when you come back"


# ------------------------------------------------------------------------------------------------ P2-7
def test_range_bars_are_labelled(sim):
    d = sim("offset")
    page = d.page("Sticks")
    card = page.range_fix
    assert card.prog["left"].isTextVisible() is False
    card._stage = "rotating"
    card._reset_tracking()
    card._circles = {"left": 2, "right": 0}
    card.prog_box.show()
    card._tick()
    assert card.prog_text["left"].text() == "Left · 2 of 4 circles"
    assert card.prog_text["right"].text() == "Right · 0 of 4 circles"
    assert card.prog["left"].styleSheet() and "6px" in card.prog["left"].styleSheet()
    card._stage = "idle"
    card.timer.stop()


# ------------------------------------------------------------------------------------------------ P2-21
def test_bluetooth_explains_before_the_click(sim):
    d = sim("offset")
    _bluetooth(d)
    page = d.page("Sticks")
    page._refresh_transport()
    from dualsense_health.device import bt_range_ok

    centre, rng = page._fix_items["centre"], page._fix_items["range"]
    assert not centre.isEnabled() and "USB cable" in centre.text()
    # range calibration works over Bluetooth where proven (Windows, §81); elsewhere it still needs the cable
    assert rng.isEnabled() == bt_range_ok() and ("USB cable" in rng.text()) != bt_range_ok()
    assert "USB cable" in centre.toolTip()
    assert "USB cable" in page.hint.text()
    enabled = [a.text() for a in page.fix_btn.menu_.actions() if a.isEnabled() and not a.isSeparator()]
    assert any("Quick fine-tune" in t for t in enabled) and any("Centre from flicks" in t for t in enabled)


def test_usb_menu_items_are_enabled_again_after_switching_back(sim):
    d = sim("offset")
    page = d.page("Sticks")
    _bluetooth(d)
    page._refresh_transport()
    d.sim.info = d.sim.info.__class__(b"sim", d.sim.info.product_id, d.sim.info.model, Transport.USB, "")
    page._refresh_transport()
    assert page._fix_items["centre"].isEnabled() and "USB cable" not in page._fix_items["centre"].text()


# ------------------------------------------------------------------------------------------------ P3-3
def test_keep_hides_at_once_but_leaves_a_fading_picture(sim):
    from PySide6.QtWidgets import QLabel

    from dualsense_health.ui.pages.flow_fx import hide_fade

    d = sim("offset")
    page = d.page("Sticks")
    card = page.calibrate
    page._open_flow(card, card.start_fine)
    d.pump(9)
    assert card.keep.isVisible()
    before = len(card.findChildren(QLabel))
    hide_fade(card.keep)
    assert card.keep.isHidden(), "the flow's own checks must see Keep gone immediately"
    assert len(card.findChildren(QLabel)) == before + 1  # the fading picture
    d.pump(0.6)
    assert len(card.findChildren(QLabel)) == before  # removed when done


# ------------------------------------------------------------------------------------------------ P3-6
def test_one_place_for_the_instruction(sim):
    d = sim("offset")
    page = d.page("Sticks")
    page.start_rest()
    d.pump(0.3)
    plot = page.cards["left"]["plot"]

    def below_dials(widget) -> int:  # distance from the dial's bottom edge to the line
        return widget.mapTo(d.window, widget.rect().topLeft()).y() - plot.mapTo(d.window, plot.rect().bottomLeft()).y()

    countdown_gap = below_dials(page.status)
    page.countdown.stop()
    page.hub.end_recording()
    page.mode = None
    page.say.keep("")
    page._cards_enabled(True)
    d.pump(0.3)
    page._open_flow(page.calibrate, page.calibrate.advance)
    d.pump(0.5)
    step_gap = below_dials(page.calibrate.step)
    # both sit just under the dials (the dials shrink in place when the card opens, so compare to the dial, §74)
    assert 0 < countdown_gap <= 80 and 0 < step_gap <= 80, (countdown_gap, step_gap)
    assert abs(step_gap - countdown_gap) <= 12, (step_gap, countdown_gap)


# ------------------------------------------------------------------------------------------------ P3-11
def test_every_fix_item_says_when_to_use_it(sim):
    d = sim("offset")
    page = d.page("Sticks")
    for act in page.fix_btn.menu_.actions():
        if act.isSeparator() or act.menu() is not None or act is page.cue_menu.action:
            continue  # (the last row, the light-cue choice, is a setting, not a fix: ui/cue_menu.py)
        assert " · " in act.text(), act.text()


# ------------------------------------------------------------------------------------------------ wording
def test_result_words_are_the_shared_states():
    from dualsense_health.ui.pages.sticks import DRIFT_LABELS, RANGE_LABELS

    assert DRIFT_LABELS == {"good": "Drift · good", "watch": "Drift · worth a look",
                            "bad": "Drift · needs attention"}
    assert RANGE_LABELS["bad"] == "Range · needs attention"


def test_fine_tune_result_is_in_percent_with_raw_counts_in_the_tooltip(sim):
    d = sim("offset")
    page = d.page("Sticks")
    card = page.calibrate
    page._open_flow(card, card.start_fine)
    d.pump(9)
    first = card.result.text().split("\n")[0]
    assert "% off → now" in first and "/" not in first
    assert "128" in card.result.toolTip()
