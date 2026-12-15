"""Hover text is the app's own glass (ui/apptip.py), never the system's tooltip, and the Overview's light controls are
reachable from the keyboard / controller."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QEvent, QPoint, Qt  # noqa: E402
from PySide6.QtGui import QHelpEvent, QKeyEvent  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QMenu, QPushButton  # noqa: E402


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    from dualsense_health.ui import theme

    a = QApplication.instance() or QApplication([])
    theme.apply(a, "dark")
    return a


def ask(widget, pos=None):
    pos = pos or QPoint(4, 4)
    help_event = QHelpEvent(QEvent.Type.ToolTip, pos, widget.mapToGlobal(pos))
    QApplication.sendEvent(widget, help_event)


def test_a_widget_with_hover_text_gets_the_glass(app):
    from dualsense_health.ui import apptip

    lab = QLabel("x")
    lab.resize(80, 30)
    lab.show()
    lab.setToolTip("Short, plain and calm.")
    ask(lab)
    win = apptip.manager().win
    assert win.isVisible() and win.width() > 40
    assert win.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    assert win.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)  # never in the way
    apptip.manager().hide()
    assert not win.isVisible()
    lab.close()


def test_no_text_no_box(app):
    from dualsense_health.ui import apptip

    b = QPushButton("x")
    b.show()
    b.setToolTip("Something.")
    ask(b)
    assert apptip.manager().win.isVisible()
    b.setToolTip("")
    ask(b)
    assert not apptip.manager().win.isVisible()
    b.close()


def test_menu_rows_show_their_own_text_only(app):
    from dualsense_health.ui import apptip

    m = QMenu()
    a1 = m.addAction("Studio")
    a1.setToolTip("Even light.")
    m.addAction("Plain")  # no tip of its own: Qt would repeat the label
    m.setToolTipsVisible(True)
    m.show()
    r1, r2 = m.actionGeometry(a1), m.actionGeometry(m.actions()[1])
    assert apptip.AppTipManager.text_for(m, r1.center()) == "Even light."
    assert apptip.AppTipManager.text_for(m, r2.center()) == ""
    m.close()


def test_tip_follows_the_theme_and_stays_on_screen(app):
    from dualsense_health.ui import apptip, theme

    lab = QLabel("x")
    lab.show()
    lab.setToolTip("A fairly long sentence that has to wrap because it is wider than the tip is ever allowed to be, "
                   "so that the box stays small.")
    ask(lab)
    win = apptip.manager().win
    assert win.width() <= apptip.MAX_W + 2 * apptip.PAD_X
    theme.apply(app, "light")
    ask(lab)  # same code path, light glass: no exception, still shown
    assert win.isVisible()
    theme.apply(app, "dark")
    apptip.manager().hide()
    lab.close()


def test_the_web_view_has_no_native_title_tooltips():
    from pathlib import Path

    web = Path(__file__).resolve().parents[1] / "src" / "dualsense_health" / "ui" / "view3d" / "web"
    for f in list(web.glob("js/*.js")) + [web / "viewer.html"]:
        text = f.read_text(encoding="utf-8")
        assert ' title="' not in text and 'setAttribute("title"' not in text, f
        assert 'title: "3D model credit"' not in text, f  # the credit "i" is named for screen readers only


def test_view_controls_walk_with_arrows_and_open_the_focused_one(app):
    from dualsense_health.ui.widgets import hero3d

    parent = QLabel()
    c = hero3d.ViewControls(parent)
    opened = []
    c.open_menu = lambda: opened.append("view")
    c.open_light_menu = lambda: opened.append("light")
    c.open_bar_menu = lambda: opened.append("bar")
    c.tilt_toggled.connect(lambda on: opened.append(f"tilt {on}"))

    def key(k):
        e = QKeyEvent(QEvent.Type.KeyPress, k, Qt.KeyboardModifier.NoModifier)
        e.setAccepted(True)
        c.keyPressEvent(e)
        return e.isAccepted()

    # the row, right to left: view pill, tilt switch, light, light-bar colour (owner notes 1 and 3, 2026-12-14)
    assert c._seg == "pill"
    assert key(Qt.Key.Key_Left) and c._seg == "tilt"
    assert key(Qt.Key.Key_Left) and c._seg == "light"
    assert key(Qt.Key.Key_Left) and c._seg == "bar"  # the reset is not shown at the front view
    assert not key(Qt.Key.Key_Left)  # at the end: passed on, so the controller's d-pad moves focus on
    assert key(Qt.Key.Key_Return) and opened == ["bar"]
    assert key(Qt.Key.Key_Right) and c._seg == "light"
    assert key(Qt.Key.Key_Return) and opened[-1] == "light"
    assert key(Qt.Key.Key_Right) and c._seg == "tilt"
    assert key(Qt.Key.Key_Space) and opened[-1] == f"tilt {not c.tilt_on}"
    assert key(Qt.Key.Key_Right) and c._seg == "pill"
    assert key(Qt.Key.Key_Space) and opened[-1] == "view"
    assert key(Qt.Key.Key_L) and opened[-1] == "light"
    assert "Light" in c.tip_at(c._light_rect().center().toPoint())
    assert c.tip_at(c._pill_rect().center().toPoint()) == "Change the view"
