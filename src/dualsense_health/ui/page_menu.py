"""The one navigation control (owner, 2026-12-13: "a menu-style drop-down instead of the top bar … more minimal").

    PageMenu   a glass pill at the top centre showing where you are ("STICKS ⌄"). Click it, press Enter/Space when
               it's focused, or press Options on the controller: the list opens below it.
    MenuPanel  the list: every page, the tests first, then History, then Help and Settings after a hairline.
               Up/Down or the D-pad move, Enter / Cross opens, Esc / Circle / a click outside closes.

Same small API the old section bar had (items, index, select(), changed, width_for(), set_density()), so the rest of
the window, the shortcuts (Ctrl/⌘ 1–8), L1/R1 and the tests keep working unchanged. `items` = the sections L1/R1
cycle through; Help and Settings are in the list but not in that cycle (as before).
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from . import theme
from .design import _sound, eased, focus_ring, glass, mix, note_focus, run

ROW_H = 40
PANEL_W = 260
PANEL_PAD = 8
SEPARATOR_H = 13


class PageMenu(QWidget):
    changed = Signal(int)
    HEIGHT = 40

    def __init__(self, sections: list[str], extras: list[str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.items = list(sections)  # what L1/R1 cycle through
        self.all_items = list(sections) + list(extras)  # what the list shows; index = position in PAGES
        self.extras_from = len(sections)
        self.index = 0
        self.density = 0
        self._hover = 0.0
        self._ha = eased(self, lambda v: (setattr(self, "_hover", v), self.update()), theme.DURATION)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAccessibleName("Pages")
        self.font_ = theme.label_font(11)
        self.panel: MenuPanel | None = None  # created by the window (it lives on the stage, above the pages)
        self.setFixedSize(self.width_for(0), self.HEIGHT)

    # ------------------------------------------------------------------------------------------ old nav API
    def width_for(self, _level: int) -> int:
        """Wide enough for the longest page name, so the pill never changes size when the page changes."""
        fm = QFontMetrics(theme.label_font(11))
        return max(fm.horizontalAdvance(t.upper()) for t in self.all_items) + 2 * 22 + 22

    def set_density(self, level: int) -> None:
        self.density = level

    def select(self, i: int, emit: bool = True, quiet: bool = False) -> None:
        if i == self.index and emit:
            return
        self.index = i
        self.update()
        if self.panel is not None:
            self.panel.update()
        if emit:
            if not quiet:
                _sound("move")
            self.changed.emit(i)

    # ------------------------------------------------------------------------------------------ opening
    def toggle(self) -> None:
        if self.panel is None:
            return
        if self.panel.isVisible():
            self.panel.close_menu()
        else:
            self.panel.open_menu()

    def is_open(self) -> bool:
        return self.panel is not None and self.panel.isVisible()

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton:
            _sound("select")
            self.toggle()

    def keyPressEvent(self, e) -> None:  # noqa: N802
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space, Qt.Key.Key_Down):
            self.toggle()
            return
        super().keyPressEvent(e)

    def enterEvent(self, e) -> None:  # noqa: N802
        run(self._ha, self._hover, 1.0)

    def leaveEvent(self, e) -> None:  # noqa: N802
        run(self._ha, self._hover, 0.0)

    def focusInEvent(self, e) -> None:  # noqa: N802
        super().focusInEvent(e)
        note_focus(self, e)

    # ------------------------------------------------------------------------------------------ paint
    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())
        glass(p, r, 1.0 + 0.6 * self._hover + (0.6 if self.is_open() else 0.0))
        focus_ring(p, r, r.height() / 2, self)
        name = self.all_items[self.index] if self.index < len(self.all_items) else ""
        p.setPen(QColor(theme.TEXT))
        p.setFont(self.font_)
        text_r = r.adjusted(22, 0, -40, 0)
        p.drawText(text_r, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, name.upper())
        # chevron: down when closed, up when open
        cx, cy = r.right() - 24, r.center().y()
        d = -1 if self.is_open() else 1
        p.setPen(QPen(mix(theme.MUTED, theme.TEXT, self._hover), 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        path = QPainterPath()
        path.moveTo(cx - 4.5, cy - 2 * d)
        path.lineTo(cx, cy + 2.5 * d)
        path.lineTo(cx + 4.5, cy - 2 * d)
        p.drawPath(path)


class MenuPanel(QWidget):
    """The opened list. A child of the stage covering it whole (a click anywhere outside the list closes it); only
    the list itself is drawn."""

    def __init__(self, menu: PageMenu, stage: QWidget) -> None:
        super().__init__(stage)
        self.menu = menu
        menu.panel = self
        self.cursor_i = 0
        self._hover_i = -1
        self._alpha = 0.0
        self._fade = eased(self, self._set_alpha, theme.DURATION_FAST)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Pages list")
        self.font_ = theme.ui_font(14)
        self.hide()

    # ------------------------------------------------------------------------------------------ geometry
    def _rows(self) -> list[tuple[int, QRectF]]:
        """(page index, row rect) in panel coordinates, with a hairline gap before Help/Settings."""
        out, y = [], PANEL_PAD
        x0 = self._panel_rect().left() + PANEL_PAD
        top = self._panel_rect().top()
        for i in range(len(self.menu.all_items)):
            if i == self.menu.extras_from:
                y += SEPARATOR_H
            out.append((i, QRectF(x0, top + y, PANEL_W - 2 * PANEL_PAD, ROW_H)))
            y += ROW_H
        return out

    def _panel_rect(self) -> QRectF:
        pill = self.menu.mapTo(self.parentWidget(), self.menu.rect().bottomLeft())
        n = len(self.menu.all_items)
        h = 2 * PANEL_PAD + n * ROW_H + SEPARATOR_H
        x = pill.x() + self.menu.width() / 2 - PANEL_W / 2
        return QRectF(x, pill.y() + 10, PANEL_W, h)

    # ------------------------------------------------------------------------------------------ open / close
    def open_menu(self) -> None:
        self.setGeometry(self.parentWidget().rect())
        self.cursor_i = self.menu.index
        self.show()
        self.raise_()
        self.setFocus(Qt.FocusReason.OtherFocusReason)
        run(self._fade, self._alpha, 1.0)
        self.menu.update()

    def close_menu(self, back_to_pill: bool = True) -> None:
        run(self._fade, self._alpha, 0.0)
        if back_to_pill:
            self.menu.setFocus(Qt.FocusReason.OtherFocusReason)
        self.menu.update()

    def _set_alpha(self, v: float) -> None:
        self._alpha = v
        if v <= 0.001 and self._fade.endValue() == 0.0:
            self.hide()
        self.update()

    def choose(self, i: int) -> None:
        self.close_menu(back_to_pill=False)
        _sound("select")
        if i != self.menu.index:
            self.menu.select(i, quiet=True)

    def move_cursor(self, step: int) -> None:
        n = len(self.menu.all_items)
        self.cursor_i = (self.cursor_i + step) % n
        _sound("move")
        self.update()

    # ------------------------------------------------------------------------------------------ input
    def _row_at(self, pos) -> int:
        for i, r in self._rows():
            if r.contains(QPointF(pos)):
                return i
        return -1

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        i = self._row_at(e.position())
        if i != self._hover_i:
            self._hover_i = i
            if i >= 0:
                self.cursor_i = i
            self.setCursor(Qt.CursorShape.PointingHandCursor if i >= 0 else Qt.CursorShape.ArrowCursor)
            self.update()

    def mousePressEvent(self, e) -> None:  # noqa: N802
        i = self._row_at(e.position())
        if i >= 0:
            self.choose(i)
        else:
            self.close_menu()  # a click outside the list
        e.accept()

    def keyPressEvent(self, e) -> None:  # noqa: N802
        k = e.key()
        if k in (Qt.Key.Key_Down, Qt.Key.Key_Tab):
            self.move_cursor(1)
        elif k in (Qt.Key.Key_Up, Qt.Key.Key_Backtab):
            self.move_cursor(-1)
        elif k in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.choose(self.cursor_i)
        elif k == Qt.Key.Key_Escape:
            self.close_menu()
        else:
            super().keyPressEvent(e)

    def focusNextPrevChild(self, _next: bool) -> bool:  # noqa: N802 - Tab stays inside the open list
        return False

    # ------------------------------------------------------------------------------------------ paint
    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setOpacity(self._alpha)
        pr = self._panel_rect()
        bg = QColor(theme.MENU_BG)
        bg.setAlphaF(0.97)
        p.setPen(QPen(QColor(theme.HAIRLINE), 1))
        p.setBrush(bg)
        p.drawRoundedRect(pr, 18, 18)
        p.setFont(self.font_)
        dark = theme.MODE == "dark"
        for i, r in self._rows():
            current = i == self.menu.index
            under = i == self.cursor_i
            if under or current:
                tint = QColor(255, 255, 255, 30 if under else 18) if dark else QColor(0, 0, 0, 16 if under else 9)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(tint)
                p.drawRoundedRect(r, 12, 12)
            p.setPen(QColor(theme.TEXT if (current or under) else theme.MUTED))
            f = QFont(self.font_)
            f.setWeight(QFont.Weight.Medium if current else QFont.Weight.Normal)
            p.setFont(f)
            p.drawText(r.adjusted(16, 0, -16, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                       self.menu.all_items[i])
        sep_y = self._rows()[self.menu.extras_from][1].top() - SEPARATOR_H / 2
        p.setPen(QPen(QColor(theme.HAIRLINE), 1))
        p.drawLine(QPointF(pr.left() + 18, sep_y), QPointF(pr.right() - 18, sep_y))
