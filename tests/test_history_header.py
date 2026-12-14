"""History's header (owner notes 7 and 8, 2026-12-14): the calm conclusion on the left and Export on the right, both
above the scrolling page, so Export is reachable without scrolling at any window size. The conclusion's own logic is
tests/test_history_conclusion.py; here only that the page shows it, where, and when."""

# ruff: noqa: F811  (the History fixtures are imported from tests/test_history.py)
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from types import SimpleNamespace  # noqa: E402

from PySide6.QtCore import QPoint  # noqa: E402

from dualsense_health.health import issues  # noqa: E402
from dualsense_health.ui.pages import history as hp  # noqa: E402
from tests.test_history import CID, DAY, NOW, app, fill, page_for, pump, seeded, store  # noqa: E402,F401


def loaded(app, page_for, store, size=(900, 600)):
    page = page_for(store.path)
    page.resize(*size)
    page.show()
    assert pump(app, lambda: page.summary is not None and not page._busy)
    pump(app, lambda: False, 0.1)  # the header settles beside the scroll bar
    return page


def plug_in(page):
    page.hub.ds = object()  # a controller is connected
    page.hub.info = SimpleNamespace(mac=CID)
    page._update_conclusion()


@pytest.mark.parametrize("size", [(1280, 820), (900, 600)])
def test_export_is_top_right_above_the_scrolling_page_and_never_scrolls_away(app, page_for, store, size):
    seeded(store)
    page = loaded(app, page_for, store, size)
    btn = page.export_btn
    assert btn.isVisible() and btn.isEnabled()
    assert not page.content.isAncestorOf(btn)  # not inside the scroll area: it cannot scroll out of reach
    at = btn.mapTo(page, QPoint(0, 0))
    assert at.y() < 70  # the top of the page
    right_edge = at.x() + btn.width()
    col = page.usage  # the right-hand column's charts: Export lines up with their right edge
    assert right_edge == pytest.approx(col.mapTo(page, QPoint(0, 0)).x() + col.width(), abs=2)
    assert at.x() > page.width() / 2  # on the right-hand half
    bar = page.content.verticalScrollBar()
    bar.setValue(bar.maximum())  # scrolled all the way down: it has not moved
    app.processEvents()
    assert btn.mapTo(page, QPoint(0, 0)) == at and btn.isVisible()


def test_export_still_works_from_the_header(app, page_for, store, monkeypatch, tmp_path):
    seeded(store)
    page = loaded(app, page_for, store)
    target = tmp_path / "out.html"
    monkeypatch.setattr(hp.QFileDialog, "getSaveFileName", lambda *a, **k: (str(target), ""))
    page.export_btn.click()
    assert pump(app, lambda: target.exists() and page.export_btn.isEnabled(), 10)


def test_no_line_and_no_export_on_the_empty_page(app, page_for, tmp_path):
    page = page_for(tmp_path / "missing.sqlite")
    page.show()
    assert pump(app, lambda: page._last_refresh > 0 and not page._busy)
    assert page.stack.currentIndex() == 0
    assert not page.head.isVisible() and not page.conclusion.isVisible()


def test_unplugged_the_page_claims_nothing(app, page_for, store):
    seeded(store)
    page = loaded(app, page_for, store)
    assert page.conclusion.kind == "away" and page.conclusion.isVisible()
    assert page.conclusion.text.text() == "Controller not connected. This shows what was recorded."
    assert "playable" not in page.conclusion.text.text() and "healthy" not in page.conclusion.text.text()


def test_plugged_in_with_a_mild_finding_it_says_playable_and_with_a_bad_one_it_does_not(app, page_for, store):
    fill(store, range(0, 20), per_day=40, left_pct=1.0, right_pct=lambda d: 1.0)  # steady sticks, no buttons seen
    page = loaded(app, page_for, store)
    plug_in(page)
    assert page.conclusion.kind in ("healthy", "early")  # enough or not enough data: never "playable" from nothing
    assert page.conclusion.text.text() != ""
    issues.note(store, CID, "button:l1:bounce", "bad", "L1 is bouncing", "6 bounces in 1,511 presses", "buttons_test",
                NOW - DAY)
    page.refresh(force=True)
    assert pump(app, lambda: not page._busy and page.conclusion.kind == "playable")
    assert page.conclusion.text.text() == "Controller is playable: this doesn't affect normal play."
    issues.note(store, CID, "stick:left:drift", "bad", "Left stick rests 6.0% off centre", "", "tracking", NOW - DAY)
    page.refresh(force=True)
    assert pump(app, lambda: not page._busy and page.conclusion.kind == "attention")
    assert "may affect play" in page.conclusion.text.text()


def test_the_line_wraps_inside_the_header_and_leaves_room_for_export(app, page_for, store):
    seeded(store)
    page = loaded(app, page_for, store, (900, 600))
    plug_in(page)
    c, btn = page.conclusion, page.export_btn
    assert c.isVisible()
    left = c.mapTo(page, QPoint(0, 0)).x()
    assert left + c.text.width() <= btn.mapTo(page, QPoint(0, 0)).x()  # never under the Export button
    assert c.text.height() >= c.text.fontMetrics().height()


def test_both_themes_paint_the_header(app, page_for, store):
    from dualsense_health.ui import theme

    seeded(store)
    page = loaded(app, page_for, store)
    plug_in(page)
    assert page.head.grab().width() > 0
    theme.apply(app, "light")
    assert page.head.grab().width() > 0
    theme.apply(app, "dark")
