"""Stick dial: a thin ring on the empty stage, a soft live dot with a short motion trail, the measured outline."""

from __future__ import annotations

import math
from collections import deque

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from ...i18n import mark, tr
from .. import theme
from ..design import glow

TITLES = (mark("Left"), mark("Right"))  # what the Sticks page passes (the side, capitalised); painted through tr()


class StickPlot(QWidget):
    def __init__(self, title: str) -> None:
        super().__init__()
        self.setLayoutDirection(Qt.LayoutDirection.LeftToRight)  # physical: never mirrored (RTL)
        self.title = title
        self.pos = (128, 128)
        self._shown = (128.0, 128.0)  # eased dot position (micro-animation)
        self.pressed = False
        self.sector_radius: tuple[float, ...] | None = None
        self.trail: list[tuple[int, int]] = []
        self._recent: deque[tuple[float, float]] = deque(maxlen=14)
        self.setMinimumSize(220, 250)

    def set_pos(self, x: int, y: int, pressed: bool) -> None:
        self.pos, self.pressed = (x, y), pressed
        sx, sy = self._shown
        self._shown = (sx + (x - sx) * 0.55, sy + (y - sy) * 0.55)
        self._recent.append(self._shown)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        size = min(self.width(), self.height() - 46) - 16
        rad = size / 2
        c = QPointF(self.width() / 2, 8 + rad)

        def to_px(x: float, y: float) -> QPointF:
            return QPointF(c.x() + (x - 127.5) / 127.5 * rad, c.y() + (y - 127.5) / 127.5 * rad)

        p.setPen(QPen(QColor(theme.OUTLINE), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(c, rad, rad)
        p.setPen(QPen(QColor(theme.GRID), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(c, rad * 0.5, rad * 0.5)  # half travel
        p.drawEllipse(c, rad * 0.05, rad * 0.05)  # the 5% a typical game deadzone hides


        if self.sector_radius and any(self.sector_radius):
            path = QPainterPath()
            n = len(self.sector_radius)
            first = True
            for i, r in enumerate(self.sector_radius):
                if r <= 0:
                    continue
                a = math.radians(i * 360 / n + 180 / n)
                pt = QPointF(c.x() + math.cos(a) * min(r, 1.15) * rad, c.y() - math.sin(a) * min(r, 1.15) * rad)
                path.moveTo(pt) if first else path.lineTo(pt)
                first = False
            path.closeSubpath()
            accent = QColor(theme.ACCENT)
            p.setPen(QPen(accent, 1.6))
            accent.setAlpha(26)
            p.setBrush(QBrush(accent))
            p.drawPath(path)

        if self.trail:
            col = QColor(theme.ACCENT)
            col.setAlpha(70)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            for x, y in self.trail[-400:]:
                p.drawEllipse(to_px(x, y), 1.4, 1.4)

        # fading motion trail of the live dot
        pts = list(self._recent)
        for i, (x, y) in enumerate(pts[:-1]):
            col = QColor(theme.INK)
            col.setAlphaF(0.04 + 0.10 * i / max(len(pts), 1))
            p.setBrush(col)
            p.drawEllipse(to_px(x, y), 3, 3)
        dot = to_px(*self._shown)
        glow(p, dot, 26 if self.pressed else 18, theme.INK, 0.4 if self.pressed else 0.25)
        p.setBrush(QColor(theme.INK))
        p.drawEllipse(dot, 5, 5)
        if self.pressed:  # the stick is clicked in (L3/R3): a ring round the dot now that nothing is blue (#8)
            p.setPen(QPen(QColor(theme.INK), 1.4))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(dot, 10, 10)

        p.setPen(QColor(theme.MUTED))
        p.setFont(theme.label_font(11))
        p.drawText(QRectF(0, c.y() + rad + 14, self.width(), 16), Qt.AlignmentFlag.AlignHCenter,
                   tr(self.title).upper())
        p.setPen(QColor(theme.TEXT))
        p.setFont(theme.ui_font(14, QFont.Weight.Light))
        p.drawText(QRectF(0, c.y() + rad + 30, self.width(), 18), Qt.AlignmentFlag.AlignHCenter,
                   f"{self.pos[0]}  ·  {self.pos[1]}")
