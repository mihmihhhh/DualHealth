"""History and Settings after the final audit: fits without scrolling, one theme control, one date format, severity
words next to the dots, a calm empty state, 40 px targets (UX audit N-10, P3-8/9/10, P2-14, P2-18)."""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QLabel  # noqa: E402

from dualsense_health.ui import theme  # noqa: E402
from dualsense_health.ui.pages import history as history_page  # noqa: E402
from dualsense_health.ui.pages.history import SEVERITY_WORDS, _absolute_times, _when  # noqa: E402

CONTROLLER = "00:00:5E:00:53:01"  # the simulator's controller


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DSH_SILENT", "1")
    return tmp_path


@pytest.fixture
def driver(data):
    from dualsense_health.sim.driver import AppDriver

    made = []

    def make(size=(1280, 820), seeded=False):
        if seeded:
            sys.path.insert(0, str(Path(__file__).parents[1] / "tools"))
            from seed_history import seed

            seed(data / "history.sqlite", CONTROLLER, 30)
        d = AppDriver("healthy", size=size)
        made.append(d)
        return d

    yield make
    for d in made:
        d.close()


def wait(d, cond, seconds=8.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        d.pump(0.05)
        if cond():
            return True
    return cond()


def scroll_range(d, name):
    page = d.page(name)
    d.pump(0.6)
    return d.window.stack.currentWidget().verticalScrollBar().maximum(), page


def labels_text(widget) -> list[str]:
    return [lab.text() for lab in widget.findChildren(QLabel)]


def seeded_history(driver):
    d = driver(seeded=True)
    page = d.page("History")
    assert wait(d, lambda: page.summary is not None and not page.summary.empty)
    d.pump(0.5)
    return d, page


# ------------------------------------------------------------------------------------------------ Settings
@pytest.mark.parametrize("size", [(1280, 820), (1440, 900), (1920, 1080)])
def test_settings_fits_without_scrolling(driver, size):
    maximum, _page = scroll_range(driver(size), "Settings")
    assert maximum == 0, f"Settings scrolls by {maximum} px at {size}"  # N-10


def test_settings_scrolls_only_when_the_window_is_really_small(driver):
    maximum, _page = scroll_range(driver((930, 600)), "Settings")
    assert maximum > 0  # nothing is squashed or clipped: it scrolls instead


def test_settings_has_no_second_dark_switch(driver):
    _max, page = scroll_range(driver(), "Settings")
    assert not hasattr(page, "dark")  # the round button top right is the one control (P3-8)
    assert "Dark" not in labels_text(page)


def test_tracking_state_lives_in_the_tracking_row(driver):
    _max, page = scroll_range(driver(), "Settings")
    assert page.track_status.text() == ""  # off says it once, on the switch (UX explore #26: no second sentence)
    assert page.track_row.isAncestorOf(page.track_status)  # not a separate line at the bottom (P3-8)
    assert page.status.text() == ""  # nothing else is shown until Delete history says something


def test_switch_and_pills_are_at_least_40px_tall(driver):
    _max, page = scroll_range(driver(), "Settings")
    for sw in (page.track, page.notes, page.sounds, page.music, page.intro, page.pad, page.motion):
        assert sw.height() >= 40, "the hit area of a switch"  # P2-18
    assert page.edit_controller.height() >= 40


def test_a_one_off_note_clears_itself(driver, monkeypatch):
    from dualsense_health.ui.pages import settings_page

    monkeypatch.setattr(settings_page, "STATUS_CLEAR_MS", 50)
    d = driver()
    _max, page = scroll_range(d, "Settings")
    page._note("History deleted.")
    assert "History deleted" in page.status.text()
    assert wait(d, lambda: page.status.text() == "", 3.0)  # brief rule 4: status lines clear themselves


# ------------------------------------------------------------------------------------------------ History
def test_period_pills_are_40px_and_sit_in_the_charts_header_with_room_below(driver):
    _d, page = seeded_history(driver)
    assert all(p.height() == 40 for p in page.switch.pills.values())  # P2-18
    # the chips belong to the charts: they start at the charts' left edge and sit above the first chart...
    first = page.switch.pills["7d"]
    chips = first.mapTo(page, first.rect().topLeft())
    chart = page.drift.mapTo(page, page.drift.rect().topLeft())
    assert abs(chips.x() - chart.x()) <= 2
    # ...with real air between them (they were 12 px above the graphs, owner: too close)
    assert chart.y() - (chips.y() + first.height()) >= 18
    # and the left column's heading shares their line
    head = page.findChildren(history_page._Head)[0]
    assert head.label.text() == "FINDINGS"
    assert abs(head.mapTo(page, head.rect().center()).y() - (chips.y() + first.height() // 2)) <= 2


def test_the_page_has_one_heading_style_for_findings_known_issues_and_charts(driver):
    _d, page = seeded_history(driver)
    heads = {"FINDINGS": page.findChildren(history_page._Head)[0].label, "KNOWN ISSUES": page.issues.heading}
    for text, lab in heads.items():
        assert lab.text() == text
        assert lab.font().pixelSize() == theme.label_font(10).pixelSize()
    assert [c.title for c in (page.drift, page.runs, page.usage)] == ["Stick drift", "Battery per charge",
                                                                       "Time connected"]
    # legends and baselines start with a capital too
    assert page.runs.legend[0][0].startswith("Lasts about")


def test_history_fits_without_scrolling_at_1280(driver):
    import sys

    _d, page = seeded_history(driver)
    overflow = page.content.verticalScrollBar().maximum()
    if sys.platform == "win32":
        assert overflow == 0  # the layout is tuned to the Windows font metrics: it fits whole
    else:
        # macOS fonts are a few px taller (6 px today): the page may scroll by that much, but must stay "nearly whole"
        assert overflow <= 24, f"the History page overflows its window by {overflow} px"


def test_every_dot_has_its_severity_word(driver):
    _d, page = seeded_history(driver)
    words = [w.text for w in page.findChildren(history_page._Word)]
    assert "Worth a look" in words  # P2-14
    assert set(words) <= set(SEVERITY_WORDS.values())
    assert all(w[0].isupper() for w in words)  # labels are sentence case


def test_history_uses_one_date_format(driver):
    _d, page = seeded_history(driver)
    text = " ".join(labels_text(page))
    assert "Today" not in text and "Yesterday" not in text  # P3-10
    assert "Last: " in text


def test_when_and_absolute_times():
    now = time.mktime((2026, 12, 13, 12, 0, 0, 0, 0, -1))
    nb = "\u00a0"  # no-break: a date never splits across two lines
    assert _when(now) == f"13{nb}Dec, 12:00"
    assert _absolute_times("Knock on Today 00:47 and Yesterday 09:30 and 3 Dec 21:12.", now) == \
        f"Knock on 13{nb}Dec, 00:47 and 12{nb}Dec, 09:30 and 3{nb}Dec, 21:12."
    assert _absolute_times("Nothing to change", now) == "Nothing to change"


def test_empty_history_shows_one_calm_message_and_no_dead_controls(driver):
    d = driver()
    page = d.page("History")
    # the simulator has only just started recording: wait for the first read, then give the page the empty answer
    assert wait(d, lambda: page._last_refresh > 0 and not page._busy)
    page._apply(None, False)
    d.pump(0.3)
    assert page.stack.currentIndex() == 0
    assert not page.switch.isVisible() and not page.export_btn.isVisible()  # P3-9
    assert "Track in the background" in page.empty_sub.text()
    assert page.empty_open.isVisible()
    assert page.hint.text() == ""  # one message, not the same advice twice


def test_empty_period_with_older_data_keeps_the_pills(driver):
    d = driver()
    page = d.page("History")
    assert wait(d, lambda: page._last_refresh > 0 and not page._busy)
    page._apply(None, True)  # nothing in this period, but something in All time
    d.pump(0.3)
    assert page.switch.isVisible() and not page.export_btn.isVisible()
    first, last = page.switch.pills["7d"], page.switch.pills["all"]
    left = first.mapTo(page, first.rect().topLeft()).x()
    right = page.width() - last.mapTo(page, last.rect().topRight()).x()
    assert abs(left - right) <= 3  # on the empty page the chips stand centred above the message
    assert "Nothing in this period" in page.empty_title.text()
    assert not page.empty_open.isVisible()


def test_open_settings_button_goes_to_settings(driver):
    d = driver()
    page = d.page("History")
    assert wait(d, lambda: page._last_refresh > 0 and not page._busy)
    page._apply(None, False)
    d.pump(0.2)
    page.empty_open.click()
    d.pump(0.4)
    from dualsense_health.ui.main_window import PAGES

    assert d.window.stack.currentIndex() == PAGES.index("Settings")
