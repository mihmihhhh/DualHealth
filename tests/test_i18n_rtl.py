"""Arabic mirrors the interface; physical things (controller, sticks, L/R pairs, chart time axis) do not."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from dualsense_health import i18n
from dualsense_health.sim.driver import AppDriver


@pytest.fixture
def rtl_app(monkeypatch):
    i18n.set_language("ar")
    d = AppDriver("healthy", mode="dark", size=(1280, 820))
    yield d
    d.close()
    i18n.set_language("en")
    QApplication.instance().setLayoutDirection(Qt.LayoutDirection.LeftToRight)


def _centre_x(w, window):
    return w.mapTo(window, w.rect().center()).x()


def test_direction_follows_the_language():
    i18n.set_language("ar")
    assert i18n.rtl() and i18n.is_rtl("ar") and not i18n.is_rtl("de")
    i18n.set_language("en")
    assert not i18n.rtl()


def test_visual_order_keeps_physical_sides():
    i18n.set_language("en")
    assert i18n.visual(("left", "right")) == ("left", "right")
    i18n.set_language("ar")
    assert i18n.visual(("left", "right")) == ("right", "left")  # added right-to-left: left stays on the left


def test_the_shell_mirrors_in_arabic(rtl_app):
    w = rtl_app.window
    assert QApplication.instance().layoutDirection() == Qt.LayoutDirection.RightToLeft
    assert w.isRightToLeft()
    # brand (top start) is on the right, the light/dark button (top end) on the left
    assert _centre_x(w.brand_w, w) > w.width() / 2 > _centre_x(w.theme_btn, w)


def test_the_left_stick_stays_on_the_left(rtl_app):
    page = rtl_app.page("Sticks")
    rtl_app.pump(0.4)
    plots = [p for p in page.findChildren(type(page.cards["left"]["plot"])) if p.isVisible()]
    xs = {side: _centre_x(page.cards[side]["plot"], rtl_app.window) for side in ("left", "right")}
    assert plots and xs["left"] < xs["right"]


def test_the_triggers_keep_l2_on_the_left(rtl_app):
    page = rtl_app.page("Triggers")
    rtl_app.pump(0.4)
    xs = {side: _centre_x(page.ui[side]["glyph"], rtl_app.window) for side in ("l2", "r2")}
    assert xs["l2"] < xs["r2"]


def test_settings_columns_swap_and_it_still_fits(rtl_app):
    page = rtl_app.page("Settings")
    rtl_app.pump(0.4)
    sa = page.parentWidget()
    while sa is not None and sa.metaObject().className() != "QScrollArea":
        sa = sa.parentWidget()
    assert sa is None or sa.verticalScrollBar().maximum() == 0
    # Tracking (the first column in English, on the left) is on the right in Arabic
    assert _centre_x(page.track_row, rtl_app.window) > _centre_x(page.sounds_row, rtl_app.window)


def test_arabic_labels_are_not_tracked(rtl_app):
    from dualsense_health.ui import theme

    assert not theme.tracking_ok()
    assert theme.label_font(11).letterSpacing() == 0


def test_charts_and_physical_widgets_are_not_mirrored(rtl_app):
    """The time axis of a chart keeps older on the left (as Arabic apps do); sticks, triggers, the controller likewise.
    They paint with a left-to-right painter, so even Qt's automatic flip of Left/Right text alignment skips them."""
    from dualsense_health.ui.pages import history
    from dualsense_health.ui.pages.triggers import TriggerGlyph
    from dualsense_health.ui.widgets.stick_plot import StickPlot

    for w in (history.TrendChart("x"), history.BarChart("y"), StickPlot("Left"), TriggerGlyph("l2")):
        assert w.layoutDirection() == Qt.LayoutDirection.LeftToRight, type(w).__name__
    chart = history.TrendChart("x")
    assert not chart.isRightToLeft()


def test_ordinary_widgets_do_mirror(rtl_app):
    from PySide6.QtWidgets import QLabel

    assert QLabel("x").isRightToLeft()
