"""UX exploration 2026-12-13, Sticks flows: #2 drift wording · #6 dials stay put and cards read calmly · #7 centred
button rows · #22 range / landing / Bluetooth wording · #23 both wrong sticks named · #29 dial pair centred."""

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


def _until(d, cond, seconds=20.0):
    """Pump until `cond()` (the simulator runs on the wall clock: a busy machine must not turn into a failure)."""
    import time

    end = time.monotonic() + seconds
    while time.monotonic() < end and not cond():
        d.pump(0.1)
    return cond()


def _plots(d, page):
    out = []
    for side in ("left", "right"):
        pl = page.cards[side]["plot"]
        top = pl.mapTo(d.window, pl.rect().topLeft())
        out.append((top.x(), top.y(), pl.width(), pl.height()))
    return out


# ------------------------------------------------------------------------------------------------ #6
@pytest.mark.parametrize("size", [(1280, 820), (930, 600), (1920, 1080)])
def test_dials_keep_their_size_and_place_whatever_opens_or_closes(sim, size):
    """Owner, 2026-12-13: an open fix card makes the dials step back (smaller, "focus"), which he likes; closing it
    brings them back exactly. Results and chips never move them."""
    d = sim("offset", size)
    page = d.page("Sticks")
    d.pump(0.4)
    idle = _plots(d, page)
    for open_card, start in ((page.calibrate, page.calibrate.advance), (page.range_fix, page.range_fix.advance)):
        page._open_flow(open_card, start)
        d.pump(0.8)
        opened = _plots(d, page)
        assert all(o[3] <= i[3] for o, i in zip(opened, idle, strict=True)), "a card never makes the dials bigger"
        open_card.cancel()
        d.pump(4.5)
        assert _plots(d, page) == idle, "closing the card brings the dials back exactly"
    page._open_flow(page.calibrate, page.calibrate.start_fine)
    d.pump(0.8)
    with_card = _plots(d, page)
    assert _until(d, lambda: page.calibrate.keep.isVisible(), 40)
    assert _plots(d, page) == with_card, "the fine-tune result moved the dials"
    page.calibrate.revert()
    d.pump(6)
    page.start_rest()
    assert _until(d, lambda: page.mode is None and page.cards['left']['rest'].text() != '', 40)
    d.pump(0.3)
    assert page.cards["left"]["rest"].text() != ""
    assert _plots(d, page) == idle, "a result chip moved the dials"


@pytest.mark.parametrize("size", [(1280, 820), (1920, 1080), (2560, 1440)])
def test_dials_are_centred_in_the_page(sim, size):
    d = sim("healthy", size)
    page = d.page("Sticks")
    d.pump(0.4)
    area = d.window.stack
    left, right = _plots(d, page)
    x0, x1 = left[0], right[0] + right[2]
    assert abs((x0 + x1) / 2 - d.window.width() / 2) <= 6, "the dial pair is off to one side (#29)"
    mid = (left[1] + left[3] / 2) - area.mapTo(d.window, area.rect().topLeft()).y()
    assert abs(mid - area.height() / 2) <= 24, (mid, area.height())


@pytest.mark.parametrize("size", [(1280, 820), (930, 600)])
def test_a_card_fits_under_the_dials_without_touching_them(sim, size):
    d = sim("offset", size)
    page = d.page("Sticks")
    page._open_flow(page.calibrate, page.calibrate.start_fine)
    card = page.calibrate
    assert _until(d, lambda: card.keep.isVisible(), 40)
    assert card.geometry().bottom() <= page.height(), "the card runs out of the page"
    chips = [page.cards[s]["rest"].parentWidget() for s in ("left", "right")]  # the row under each dial
    chips_bottom = max(c.mapTo(page, c.rect().bottomLeft()).y() for c in chips)
    assert card.geometry().top() >= chips_bottom, "the card sits on top of the dials or their chips"
    view = page.parentWidget().height()
    assert card.geometry().bottom() <= view, f"the card runs below the visible page ({view} px)"
    assert abs(card.geometry().center().x() - page.width() / 2) <= 1


def test_a_card_needs_about_what_the_page_reserves(sim):
    """If a card grew, the dials would have to be sized again: the reserved room must stay true."""
    from dualsense_health.ui.pages.sticks import CARD_H, CARD_W

    d = sim("offset")
    page = d.page("Sticks")
    for card in (page.calibrate, page.range_fix):
        assert card.layout().totalHeightForWidth(CARD_W) <= CARD_H + 1, type(card).__name__


def test_the_note_has_a_real_gap_above_it(sim):
    d = sim("offset")
    page = d.page("Sticks")
    page._open_flow(page.calibrate, page.calibrate.advance)
    d.pump(0.5)
    card = page.calibrate
    assert card.note.isVisible() and card.note.contentsMargins().top() >= 6
    step_bottom = card.step.mapTo(card, card.step.rect().bottomLeft()).y()
    note_top = card.note.mapTo(card, card.note.rect().topLeft()).y() + card.note.contentsMargins().top()
    assert note_top - step_bottom >= 12, "the footnote touches the instruction"


# ------------------------------------------------------------------------------------------------ #7
def _row_centre(card, buttons):
    vis = [b for b in buttons if b.isVisible()]
    left = min(b.mapTo(card, b.rect().topLeft()).x() for b in vis)
    right = max(b.mapTo(card, b.rect().topRight()).x() for b in vis)
    return (left + right) / 2, vis


def test_button_rows_are_centred_as_a_group(sim):
    d = sim("offset")
    page = d.page("Sticks")
    card = page.calibrate
    page._open_flow(card, card.advance)
    assert _until(d, lambda: card._stage == "corners")  # the first corner: Cancel + Sample now
    d.pump(0.4)
    assert card.cancel_btn.isVisible() and card.go.text() == "Sample now"
    centre, vis = _row_centre(card, (card.cancel_btn, card.undo, card.go, card.keep))
    assert len(vis) == 2 and abs(centre - card.width() / 2) <= 2, (centre, card.width())
    card.cancel()
    d.pump(4)
    page._open_flow(card, card.start_fine)
    assert _until(d, lambda: card.keep.isVisible(), 40)  # Undo / Again / Keep
    centre, vis = _row_centre(card, (card.cancel_btn, card.undo, card.go, card.keep))
    assert len(vis) == 3 and abs(centre - card.width() / 2) <= 2, (centre, card.width())


def test_the_temporary_badge_is_gone_from_the_button_row(sim):
    d = sim("offset")
    page = d.page("Sticks")
    page._open_flow(page.calibrate, page.calibrate.start_fine)
    card = page.calibrate
    assert _until(d, lambda: card.keep.isVisible(), 40)
    assert "Temporary" not in card.badge.text(), "the footnote already says it"
    assert not any("Temporary" in lab.text() for lab in card.findChildren(type(card.badge))
                   if lab is not card.note and lab.isVisible())
    assert "Temporary until you press Keep" in card.note.text()


# ------------------------------------------------------------------------------------------------ #2
def test_a_steady_stick_that_rests_off_centre_is_not_called_good(sim):
    d = sim("offset")
    page = d.page("Sticks")
    page.start_rest()
    assert _until(d, lambda: page.mode is None and page.cards['left']['rest'].text() != '', 40)
    d.pump(0.3)
    chips = [page.cards[s]["rest"].text() for s in ("left", "right")]
    assert chips[0] != "" and all("Drift · good" not in c for c in chips), chips
    resting = [c for c in chips if "rests" in c]
    assert resting and any(w in resting[0] for w in ("low", "high", "left", "right")), chips
    assert "%" in resting[0]
    assert "Recalibrate centre" in page.status.text() and "rests" in page.status.text()


def test_a_centred_steady_stick_is_still_drift_good(sim):
    d = sim("healthy")
    page = d.page("Sticks")
    page.start_rest()
    assert _until(d, lambda: page.mode is None and page.cards['left']['rest'].text() != '', 40)
    d.pump(0.3)
    for side in ("left", "right"):
        assert "Drift · good" in page.cards[side]["rest"].text()
    assert "Recalibrate" not in page.status.text()


def test_rest_where_says_amount_and_side():
    from dualsense_health.diagnostics.sticks import analyse_rest
    from dualsense_health.ui.pages.sticks import rest_where

    r = analyse_rest([(128, 134)] * 50)
    assert rest_where(r) == "5 % low"
    r = analyse_rest([(118, 120)] * 50)
    assert rest_where(r).endswith("high and left") and rest_where(r).startswith("10 %")


# ------------------------------------------------------------------------------------------------ #22 / #23
def test_wrong_flick_names_both_sticks(sim):
    d = sim("offset")
    card = page = None
    page = d.page("Sticks")
    card = page.calibrate
    page._open_flow(card, card.advance)
    assert _until(d, lambda: card._stage == "corners")
    d.sim.flick_from("left", "bottom-right")
    d.sim.flick_from("right", "bottom-right")
    d.pump(1.2)
    assert card._index == 0
    assert card.step.text().startswith("Both sticks went to the bottom-right"), card.step.text()
    assert "top-left" in card.step.text()


def test_wrong_flick_text_forms():
    from dualsense_health.ui.pages.calibrate_card import wrong_flick_text

    assert wrong_flick_text({"left": "down", "right": "up"}, "top-left") == \
        "Left went down, right went up. Flick both to the top-left."
    assert wrong_flick_text({"left": "to the bottom-right", "right": "to the left"}, "top-left") == \
        "Left went bottom-right, right went left. Flick both to the top-left."
    assert wrong_flick_text({"right": "to the bottom-right"}, "top-left").startswith("The right stick went to the")


def test_range_message_starts_with_the_verb_and_has_no_orphan(sim):
    import math

    d = sim("healthy")
    page = d.page("Sticks")
    page.toggle_circ()
    for i in range(30):
        a = math.pi * i / 30
        d.sim.move_stick("left", math.cos(a), -math.sin(a))
        d.sim.move_stick("right", math.cos(a), -math.sin(a))
        d.pump(0.05)
    d.sim.release_stick("left")
    d.sim.release_stick("right")
    d.pump(0.3)
    page.toggle_circ()
    msg = page.status.text()
    assert msg.startswith("Circle the whole edge"), msg
    assert "Done" not in msg and "Left" in msg and "%" in msg and len(msg) <= 72, msg


def test_landing_instruction_is_short(sim):
    d = sim("offset")
    page = d.page("Sticks")
    page._open_flow(page.calibrate, page.calibrate.start_landing)
    d.pump(0.5)
    text = page.calibrate.step.text()
    assert text.startswith("Flick") and len(text) <= 70, text
    page.calibrate.cancel()


def test_bluetooth_wizard_message_breaks_on_purpose_not_at_a_hyphen(sim):
    d = sim("offset")
    page = d.page("Sticks")
    d.sim.info = d.sim.info.__class__(b"sim", d.sim.info.product_id, d.sim.info.model, Transport.BLUETOOTH, "")
    page.calibrate.advance()
    text = page.calibrate.step.text()
    assert text.startswith("Over Bluetooth") and "\n" in text, text
    assert all(len(line) <= 60 for line in text.split("\n"))


# ------------------------------------------------------------------------------------------------ no overlap
def test_a_card_replaces_the_drift_result_line_instead_of_printing_over_it(sim):
    d = sim("offset")
    page = d.page("Sticks")
    page.start_rest()
    assert _until(d, lambda: page.mode is None and page.cards['left']['rest'].text() != '', 40)
    d.pump(0.3)
    assert page.status.isVisible() and page.status.text()
    page._open_flow(page.calibrate, page.calibrate.advance)
    d.pump(0.5)
    assert not page.status.isVisible(), "two instructions on top of each other"
    assert page.cards["left"]["rest"].text() != "", "the chips stay"


def test_a_result_waiting_for_keep_steps_aside_for_a_check_and_comes_back(sim):
    d = sim("offset")
    page = d.page("Sticks")
    page._open_flow(page.calibrate, page.calibrate.start_fine)
    assert _until(d, lambda: page.calibrate.keep.isVisible(), 40)
    page.start_rest()
    d.pump(0.5)
    assert page.status.isVisible() and not page.calibrate.isVisible(), "the countdown and the card share one spot"
    assert not page.calibrate.keep.isHidden(), "Keep must still be waiting"
    assert _until(d, lambda: page.mode is None, 40)
    d.pump(0.5)
    assert page.calibrate.isVisible() and page.calibrate.keep.isVisible(), "the result is offered again"
