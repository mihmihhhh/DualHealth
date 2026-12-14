"""A compact row of beads for the controller's light bar: off, a few colours, two whites. The Overview opens it from its
light-bar button, and Sound & light shows it under the light chips: the same widget, the same remembered pick.

Look = the Overview's colour swatches (SwatchRow): a soft bead per choice, the chosen one wears a ring, the others sit a
touch smaller. "Off" is an empty ring with a slash. Hovering or focusing a bead names it (the app's hover note).
Keyboard / D-pad: left and right move, Enter / Space / ✕ choose. Physical widget: never mirrored (RTL).

`LightBarRow.picked(key)` says what the person chose; whoever owns the row sends it (lights.palette.apply). The two
rows stay level through `bus()`: one pick shows on both.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget

from ...i18n import tr
from ...lights import palette
from .. import theme
from ..apptip import attach
from ..design import eased, run


class _Bus(QObject):
    changed = Signal(str)  # a light bar choice was made somewhere: every row follows


_BUS: _Bus | None = None


def bus() -> _Bus:
    global _BUS
    if _BUS is None:
        _BUS = _Bus()
    return _BUS


class LightBarRow(QWidget):
    picked = Signal(str)

    def __init__(self, parent: QWidget | None = None, size: int = 24, gap: int = 12, pad: int = 8) -> None:
        super().__init__(parent)
        self.setLayoutDirection(Qt.LayoutDirection.LeftToRight)  # physical: never mirrored (RTL)
        self.size_, self.gap, self.pad = size, gap, pad
        self.items = palette.CHOICES
        self.current = palette.saved() or palette.DEFAULT
        self._hover = -1
        self._cursor = 0
        self._ring = 1.0
        self._ra = eased(self, self._set_ring, theme.DURATION)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(tr("Light bar colour"))
        attach(self)  # hover text by place: tip_at()
        n = len(self.items)
        self.setFixedSize(n * size + (n - 1) * gap + 2 * pad, size + 2 * pad)
        bus().changed.connect(self._follow)

    # ------------------------------------------------------------------------------------ model
    def keys(self) -> list[str]:
        return [c[0] for c in self.items]

    def _set_ring(self, v: float) -> None:
        self._ring = v
        self.update()

    def set_current(self, key: str) -> None:
        if key in self.keys() and key != self.current:
            self.current = key
            self._cursor = self.keys().index(key)
            self._ring = 1.0
            self.update()

    def _follow(self, key: str) -> None:
        self.set_current(key)

    def _centre(self, i: int) -> tuple[float, float]:
        return self.pad + self.size_ / 2 + i * (self.size_ + self.gap), self.height() / 2

    def _index_at(self, x: float, y: float) -> int:
        for i in range(len(self.items)):
            cx, cy = self._centre(i)
            if (x - cx) ** 2 + (y - cy) ** 2 <= (self.size_ / 2 + self.gap / 2) ** 2:
                return i
        return -1

    def _choose(self, i: int) -> None:
        if not (0 <= i < len(self.items)) or not self.isEnabled():
            return
        key = self.items[i][0]
        self._cursor = i
        self.current = key
        self._ring = 0.0
        run(self._ra, 0.0, 1.0)
        self.update()
        self.picked.emit(key)
        bus().changed.emit(key)

    def tip_at(self, pos) -> str:
        i = self._index_at(pos.x(), pos.y())
        return tr(self.items[i][1]) if 0 <= i < len(self.items) else ""

    # ------------------------------------------------------------------------------------ input
    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        i = self._index_at(e.position().x(), e.position().y())
        if i != self._hover:
            self._hover = i
            self.update()

    def leaveEvent(self, e) -> None:  # noqa: N802
        self._hover = -1
        self.update()
        super().leaveEvent(e)

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton:
            self._choose(self._index_at(e.position().x(), e.position().y()))

    def keyPressEvent(self, e) -> None:  # noqa: N802
        k = e.key()
        if k in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            self._cursor = (self._cursor + (-1 if k == Qt.Key.Key_Left else 1)) % len(self.items)
            self.update()
            return
        if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self._choose(self._cursor)
            return
        super().keyPressEvent(e)

    def focusInEvent(self, e) -> None:  # noqa: N802
        self._cursor = self.keys().index(self.current) if self.current in self.keys() else 0
        self.update()
        super().focusInEvent(e)

    def focusOutEvent(self, e) -> None:  # noqa: N802
        self.update()
        super().focusOutEvent(e)

    def changeEvent(self, e) -> None:  # noqa: N802
        if e.type() == e.Type.EnabledChange:
            self.setCursor(Qt.CursorShape.PointingHandCursor if self.isEnabled() else Qt.CursorShape.ArrowCursor)
            self.update()
        super().changeEvent(e)

    # ------------------------------------------------------------------------------------ paint
    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(0.4)
        dark = theme.MODE == "dark"
        edge = QColor(255, 255, 255, 40) if dark else QColor(0, 0, 0, 46)
        ring = QColor(theme.TEXT or ("#FFFFFF" if dark else "#000000"))
        for i, (key, _label, rgb) in enumerate(self.items):
            cx, cy = self._centre(i)
            chosen = key == self.current
            hot = i == self._hover or (self.hasFocus() and i == self._cursor)
            r = self.size_ / 2 * (1.0 if chosen else 0.98 if hot else 0.84)
            disc = QRectF(cx - r, cy - r, 2 * r, 2 * r)
            if rgb is None:  # off: an empty ring and a slash
                c = QColor(ring)
                c.setAlphaF(0.75 if (chosen or hot) else 0.45)
                p.setPen(QPen(c, 1.4))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(disc)
                k = r * 0.62
                p.drawLine(QPointF(cx - k, cy + k), QPointF(cx + k, cy - k))
            else:
                base = QColor(*rgb)
                g = QRadialGradient(QPointF(cx - r * 0.35, cy - r * 0.4), r * 1.45)
                g.setColorAt(0.0, base.lighter(118 if dark else 108))
                g.setColorAt(0.55, base)
                g.setColorAt(1.0, base.darker(112 if dark else 106))
                p.setPen(QPen(edge, 1.0))
                p.setBrush(g)
                p.drawEllipse(disc)
            if chosen:
                c = QColor(ring)
                c.setAlphaF(0.9 * self._ring)
                rr = r + 3.0 + 2.0 * self._ring
                p.setPen(QPen(c, 1.5))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(QRectF(cx - rr, cy - rr, 2 * rr, 2 * rr))
            elif self.hasFocus() and i == self._cursor:
                c = QColor(ring)
                c.setAlphaF(0.45)
                rr = r + 4.5
                p.setPen(QPen(c, 1.0, Qt.PenStyle.DotLine))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(QRectF(cx - rr, cy - rr, 2 * rr, 2 * rr))


__all__ = ["LightBarRow", "bus"]
