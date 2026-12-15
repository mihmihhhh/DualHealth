"""A hover note never outlives what it belongs to (owner 2026-12-15: "some of the sticky boxes stay instead of
leaving"). Every case shows a note, ends its owner's life or attention some way, and asserts the glass is gone."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QEvent, QPoint, QRect, Qt  # noqa: E402
from PySide6.QtGui import QHelpEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QMenu, QPushButton, QStackedWidget, QVBoxLayout, QWidget  # noqa: E402


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    from dualsense_health.ui import apptip, theme

    a = QApplication.instance() or QApplication([])
    theme.apply(a, "dark")
    apptip.manager().hide()
    yield a
    apptip.manager().hide()


@pytest.fixture
def pointer(monkeypatch):
    """Where the pointer is, in global coordinates (the offscreen platform has no real one)."""
    from dualsense_health.ui import apptip

    where = {"pos": QPoint(0, 0)}
    monkeypatch.setattr(apptip, "_cursor", lambda: where["pos"])
    return where


def ask(widget, pointer, pos=None):
    pos = pos or QPoint(4, 4)
    pointer["pos"] = widget.mapToGlobal(pos)
    QApplication.sendEvent(widget, QHelpEvent(QEvent.Type.ToolTip, pos, pointer["pos"]))


def shown() -> bool:
    from dualsense_health.ui import apptip

    return apptip.manager().win.isVisible()


def settle(ms=260):
    QTest.qWait(ms)  # a couple of watch ticks


class Page:
    """A stack of two pages; the first has the hovered button and another button."""

    def __init__(self):
        self.host = QWidget()
        lay = QVBoxLayout(self.host)
        self.btn = QPushButton("b")
        self.btn.setToolTip("A calm note.")
        self.other = QPushButton("o")
        lay.addWidget(self.btn)
        lay.addWidget(self.other)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.host)
        self.stack.addWidget(QLabel("second page"))
        self.stack.resize(300, 200)
        self.stack.show()
        QApplication.setActiveWindow(self.stack)

    def close(self):
        self.stack.close()


@pytest.fixture
def page(app):
    p = Page()
    yield p
    p.close()


def test_note_shows_and_stays_while_the_pointer_stays(app, pointer, page):
    ask(page.btn, pointer)
    assert shown()
    settle()
    assert shown()  # a still pointer over its owner keeps it (until its own timer)


def test_owner_hidden(app, pointer, page):
    ask(page.btn, pointer)
    page.btn.hide()
    assert not shown()


def test_page_change(app, pointer, page):
    ask(page.btn, pointer)
    page.stack.setCurrentIndex(1)
    settle()
    assert not shown()


def test_owner_deleted_while_shown(app, pointer, page):
    ask(page.btn, pointer)
    page.btn.setParent(None)
    page.btn.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    settle()
    assert not shown()


def test_window_deactivated(app, pointer, page):
    ask(page.btn, pointer)
    QApplication.sendEvent(page.stack, QEvent(QEvent.Type.WindowDeactivate))
    assert not shown()


def test_press_anywhere(app, pointer, page):
    ask(page.btn, pointer)
    QTest.mouseClick(page.other, Qt.MouseButton.LeftButton)
    assert not shown()


def test_key_press_anywhere(app, pointer, page):
    ask(page.btn, pointer)
    QTest.keyClick(page.other, Qt.Key.Key_Escape)
    assert not shown()


def test_wheel_anywhere(app, pointer, page):
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QWheelEvent

    ask(page.btn, pointer)
    ev = QWheelEvent(QPointF(3, 3), QPointF(3, 3), QPoint(0, 0), QPoint(0, -120), Qt.MouseButton.NoButton,
                     Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
    QApplication.sendEvent(page.other, ev)
    assert not shown()


def test_pointer_leaves_without_a_leave_event(app, pointer, page):
    ask(page.btn, pointer)
    pointer["pos"] = page.other.mapToGlobal(QPoint(5, 5))  # moved on; no Leave reached the owner
    settle()
    assert not shown()


def test_a_new_note_after_a_press_still_works(app, pointer, page):
    ask(page.btn, pointer)
    QTest.mouseClick(page.other, Qt.MouseButton.LeftButton)
    assert not shown()
    ask(page.btn, pointer)  # the filter is put back for the next note, and taken off again with it
    assert shown()
    QTest.mouseClick(page.other, Qt.MouseButton.LeftButton)
    assert not shown()


def make_menu():
    m = QMenu()
    a1 = m.addAction("Row")
    a1.setToolTip("Row tip.")
    m.addAction("Plain row")
    m.setToolTipsVisible(True)
    m.popup(QPoint(40, 40))
    QApplication.processEvents()
    return m, a1


def test_menu_row_note_goes_when_the_menu_hides(app, pointer):
    m, a1 = make_menu()
    ask(m, pointer, m.actionGeometry(a1).center())
    assert shown()
    m.hide()
    assert not shown()


def test_menu_row_note_goes_when_a_row_is_clicked(app, pointer):
    m, a1 = make_menu()
    ask(m, pointer, m.actionGeometry(a1).center())
    assert shown()
    QTest.mouseClick(m, Qt.MouseButton.LeftButton, pos=m.actionGeometry(a1).center())
    assert not shown()
    assert not m.isVisible()


def test_menu_row_note_goes_on_escape(app, pointer):
    m, a1 = make_menu()
    ask(m, pointer, m.actionGeometry(a1).center())
    QTest.keyClick(m, Qt.Key.Key_Escape)
    assert not shown()


def test_menu_row_note_goes_when_the_menu_is_deleted(app, pointer):
    m, a1 = make_menu()
    ask(m, pointer, m.actionGeometry(a1).center())
    m.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    settle()
    assert not shown()


def test_menu_note_goes_when_the_pointer_moves_to_a_row_without_one(app, pointer):
    m, a1 = make_menu()
    ask(m, pointer, m.actionGeometry(a1).center())
    assert shown()
    pointer["pos"] = m.mapToGlobal(m.actionGeometry(m.actions()[1]).center())
    settle()
    assert not shown()
    m.close()


def test_the_pill_note_goes_when_its_menu_opens_and_closes(app, pointer, page):
    """The Fix / More / Feel button: hover it (note), click (the menu opens: note gone), Esc (menu gone)."""
    menu = QMenu(page.btn)
    menu.addAction("Fix it")
    page.btn.setMenu(menu)
    ask(page.btn, pointer)
    assert shown()
    QTest.mouseClick(page.btn, Qt.MouseButton.LeftButton)  # press: the note ends
    assert not shown()
    menu.close()


def test_tip_at_note_changes_place_with_the_pointer(app, pointer):
    from dualsense_health.ui import apptip

    w = QWidget()
    w.resize(120, 30)
    w.tip_at = lambda pos: "Left" if pos.x() < 60 else ("Right" if pos.x() < 100 else "")
    apptip.attach(w)
    w.show()
    ask(w, pointer, QPoint(10, 10))
    assert shown()
    pointer["pos"] = w.mapToGlobal(QPoint(110, 10))  # a part with no text
    settle()
    assert not shown()
    w.close()


def test_hint_goes_with_its_window_owner_and_popups(app):
    from dualsense_health.ui import apptip

    win = QWidget()
    win.resize(300, 200)
    win.show()
    QApplication.setActiveWindow(win)
    owner = QPushButton("sun", win)
    owner.show()
    h = apptip.Hint()
    anchor = QRect(win.mapToGlobal(QPoint(20, 100)), owner.size())

    h.show("Tap the sun.", win, anchor, owner=owner)
    assert h.visible()
    settle()
    assert h.visible()
    owner.hide()  # its owner left: the note goes
    settle()
    assert not h.visible()

    owner.show()
    h.show("Tap the sun.", win, anchor, owner=owner)
    win.hide()  # the window left
    settle()
    assert not h.visible()

    win.show()
    QApplication.setActiveWindow(win)
    h.show("Tap the sun.", win, anchor, owner=owner)
    m = QMenu(win)
    m.addAction("x")
    m.popup(win.mapToGlobal(QPoint(5, 5)))  # a menu opens: never over it
    settle()
    assert not h.visible()
    m.close()
    win.close()


def test_hint_with_no_owner_dies_with_a_deleted_window(app):
    from dualsense_health.ui import apptip

    win = QWidget()
    win.resize(200, 100)
    win.show()
    QApplication.setActiveWindow(win)
    h = apptip.Hint()
    h.show("Note.", win, QRect(win.mapToGlobal(QPoint(10, 10)), win.size() / 4))
    assert h.visible()
    win.close()
    win.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    settle()
    assert not h.visible()
