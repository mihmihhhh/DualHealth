"""UX exploration 2026-12-13, Help and Settings: #1 an opened answer scrolls into view · #12 columns centred
vertically · #20 stale words · #26 Settings copy · #28 Help row order."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")


@pytest.fixture
def driver(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DSH_SILENT", "1")
    from dualsense_health.sim.driver import AppDriver

    made = []

    def make(size=(1280, 820)):
        d = AppDriver("healthy", size=size)
        made.append(d)
        return d

    yield make
    for d in made:
        d.close()


def _open_row(d, page, title):
    row, content = next((r, c) for r, c in page._rows if r.title == title)
    page._toggle(row, content)
    d.pump(0.7)
    return row, content


def _in_view(page, widget) -> tuple[int, int, int]:
    """(top of the widget in the viewport, its bottom, the viewport height)."""
    vp = page.scroll.viewport()
    top = widget.mapTo(vp, widget.rect().topLeft()).y()
    return top, top + widget.height(), vp.height()


# ------------------------------------------------------------------------------------------------ #1
@pytest.mark.parametrize("size", [(1280, 820), (930, 600)])
def test_opening_any_answer_brings_it_into_view(driver, size):
    d = driver(size)
    page = d.page("Help")
    d.pump(0.4)
    _open_row(d, page, "Questions")
    for qw, aw in page.faq.items:
        page.faq.toggle(qw, aw)
        d.pump(0.9)
        q_top, _q_bottom, view = _in_view(page, qw)
        _a_top, a_bottom, _ = _in_view(page, aw)
        assert 0 <= q_top < view, f"{qw.text_!r}: the question is out of view"
        if aw.height() + qw.height() < view - 28:
            assert a_bottom <= view, f"{qw.text_!r}: the answer runs below the fold ({a_bottom} > {view})"


def test_the_usb_bluetooth_answer_is_readable_in_a_default_window(driver):
    """The comparison table is the tallest answer. Where it is shorter than the window (Windows font metrics) it sits
    whole under its question; where it is taller (macOS fonts: 581 px in a 607 px viewport) the Help page scrolls and
    the answer must stay whole, reachable and unclipped: the question in view, the answer starting in view, its full
    height laid out, and the scrollbar able to bring its bottom edge into the viewport."""
    import sys

    d = driver()
    page = d.page("Help")
    _open_row(d, page, "Questions")
    qw, aw = next((q, a) for q, a in page.faq.items if "Bluetooth" in q.text_)
    page.faq.toggle(qw, aw)
    d.pump(0.9)
    vp = page.scroll.viewport().height()
    q_top, _q_bottom, _ = _in_view(page, qw)
    a_top, a_bottom, _ = _in_view(page, aw)
    assert 0 <= q_top < vp, "the question is out of view"
    assert 0 <= a_top < vp, "the answer starts out of view"
    assert aw.height() >= aw.minimumSizeHint().height(), "the answer is laid out shorter than its content: clipped"
    if sys.platform == "win32":
        assert aw.height() + qw.height() <= vp - 28, f"{aw.height()} px answer in a {vp} px window"
        assert a_bottom <= vp
    elif a_bottom > vp:
        bar = page.scroll.verticalScrollBar()
        assert bar.maximum() > 0, "the answer runs below the fold and the page cannot scroll"
        bar.setValue(bar.maximum())
        d.pump(0.2)
        assert _in_view(page, aw)[1] <= vp, "scrolled to the end, the answer's bottom is still cut off"


def test_closing_an_answer_does_not_scroll_the_page(driver):
    d = driver()
    page = d.page("Help")
    _open_row(d, page, "Questions")
    qw, aw = page.faq.items[0]
    page.faq.toggle(qw, aw)
    d.pump(0.8)
    before = page.scroll.verticalScrollBar().value()
    page.faq.toggle(qw, aw)
    d.pump(0.5)
    assert page.scroll.verticalScrollBar().value() <= before


# ------------------------------------------------------------------------------------------------ #28
def test_help_rows_are_in_the_order_people_need_them(driver):
    page = driver().page("Help")
    titles = [r.title for r, _c in page._rows]
    assert titles[:6] == ["Won't connect", "Questions", "Triggers stay stiff, or it keeps vibrating",
                          "Frozen, or not responding", "Battery or charging", "Will games see it?"], titles
    assert len(titles) == 7


# ------------------------------------------------------------------------------------------------ #12
@pytest.mark.parametrize("name", ["Help", "Settings"])
@pytest.mark.parametrize("size", [(1920, 1080), (2560, 1440), (1280, 820)])
def test_column_is_centred_vertically_when_it_fits(driver, name, size):
    import sys

    sys.path.insert(0, "tools")
    from centre_check import content_rect

    d = driver(size)
    page = d.page(name)
    d.pump(0.5)
    area = d.window.stack
    r = content_rect(page, area)
    assert abs(r.center().y() - area.height() / 2) <= 24, (name, size, r, area.height())
    assert abs(r.center().x() - area.width() / 2) <= 6


@pytest.mark.parametrize("name", ["Help", "Settings"])
def test_a_short_window_scrolls_instead_of_squashing(driver, name):
    d = driver((930, 600))
    page = d.page(name)
    d.pump(0.5)
    if name == "Help":
        assert page.scroll.verticalScrollBar().maximum() > 0
        assert page.pad.height() == 0, "no empty space above a list that already scrolls"
    else:
        assert d.window.stack.currentWidget().verticalScrollBar().maximum() > 0


def test_opening_a_row_does_not_move_the_rows_above_it(driver):
    d = driver((1920, 1080))
    page = d.page("Help")
    d.pump(0.4)
    first = page._rows[0][0]
    y0 = first.mapTo(d.window, first.rect().topLeft()).y()
    _open_row(d, page, "Frozen, or not responding")
    assert first.mapTo(d.window, first.rect().topLeft()).y() == y0, "centring must not make the list jump"


# ------------------------------------------------------------------------------------------------ #20
def test_the_shortcut_answer_matches_the_nine_pages():
    from dualsense_health.ui.pages import faq

    text = next(a for q, a in faq.QA if q.startswith("Are there keyboard shortcuts"))
    assert "Ctrl+1 to Ctrl+9" in text and "Ctrl+8" not in text


def test_the_controller_row_in_settings_mentions_options(driver):
    page = driver().page("Settings")
    row = next(r for r in page.rows if r.switch is page.pad)
    assert "Options" in row.sub.accessibleDescription() and "page list" in row.sub.accessibleDescription()


# ------------------------------------------------------------------------------------------------ #26
def test_volume_lives_in_the_sounds_and_music_rows(driver):
    from PySide6.QtWidgets import QLabel

    page = driver().page("Settings")
    titles = [lab.text() for lab in page.findChildren(QLabel)]
    assert "Volume" not in titles and not any("designed" in t or "made to sound" in t for t in titles)
    assert page.sounds_row.isAncestorOf(page.volume.sliders["sound_volume"])
    assert page.music_row.isAncestorOf(page.volume.sliders["music_volume"])


def test_a_slider_dims_and_locks_with_its_switch(driver):
    d = driver()
    page = d.page("Settings")
    s = page.volume.sliders["sound_volume"]
    page.sounds.set_on(True, emit=True)
    assert s.isEnabled() and page.volume.boxes["sound_volume"].graphicsEffect().opacity() == 1.0
    page.sounds.set_on(False, emit=True)
    assert not s.isEnabled() and page.volume.boxes["sound_volume"].graphicsEffect().opacity() < 0.6
    page.sounds.set_on(True, emit=True)
    assert s.isEnabled()


def test_a_click_on_a_slider_does_not_flip_the_switch(driver):
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent

    d = driver()
    page = d.page("Settings")
    before = page.sounds.on
    pos = page.volume.boxes["sound_volume"].mapTo(page.sounds_row, page.volume.boxes["sound_volume"].rect().center())
    ev = QMouseEvent(QEvent.Type.MouseButtonPress, QPointF(pos), Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.NoModifier)
    page.sounds_row.mousePressEvent(ev)
    assert page.sounds.on == before


def test_data_folder_button_says_what_it_shows(driver):
    from PySide6.QtWidgets import QPushButton

    page = driver().page("Settings")
    texts = [b.text() for b in page.findChildren(QPushButton)]
    assert "Show data folder" in texts and "Show" not in texts


def test_tracking_off_is_said_once_by_the_switch(driver):
    page = driver().page("Settings")
    page._refresh()
    assert not page.track.on and page.track_status.text() == "" or "Background tracking is off" not in \
        page.track_status.text()


@pytest.mark.parametrize("windows", [False, True], ids=["mac", "windows"])
def test_the_two_columns_end_at_about_the_same_height(driver, monkeypatch, windows):
    """The Xbox translator moved to its own page (Compatibility, owner 2026-12-14): Settings is the same on both."""
    d = driver()
    page = d.page("Settings")
    d.pump(0.5)
    lays = [page.wrap.layout().itemAt(i).layout() for i in range(page.wrap.layout().count())]
    bottoms = []
    for lay in lays:
        if lay is None:
            continue
        bottoms.append(max(lay.itemAt(k).widget().mapTo(page.wrap, lay.itemAt(k).widget().rect().bottomLeft()).y()
                           for k in range(lay.count()) if lay.itemAt(k).widget() is not None))
    # 60, not 30: the Light cues row joined the left column, which cannot be evened out row by row
    assert len(bottoms) == 2 and abs(bottoms[0] - bottoms[1]) <= 60, bottoms


def test_settings_has_no_xbox_translator_any_more(driver):
    """Owner, 2026-12-14: the translator is a feature of its own (Compatibility), not a setting. Settings holds no row,
    no switch and no word of it, on any system, and still fits 1280 × 820 without scrolling."""
    from PySide6.QtWidgets import QLabel, QScrollArea

    d = driver()
    page = d.page("Settings")
    d.pump(0.5)
    assert not hasattr(page, "xbox") and not hasattr(page, "xbox_row") and not hasattr(page, "_refresh_xbox")
    words = " ".join(lab.text() for lab in page.findChildren(QLabel)).lower()
    assert "xbox" not in words and "hidhide" not in words and "translator" not in words
    area = page
    while area is not None and not isinstance(area, QScrollArea):
        area = area.parentWidget()
    assert area.verticalScrollBar().maximum() == 0
