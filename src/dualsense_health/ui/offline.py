"""The "no controller" state (UX audit P1-2): a flat veil over the live pages so a missing controller never looks like
a perfectly healthy one at rest (128 · 128, 0 %). One calm sentence, one way forward (Help). The page underneath is
hidden (opaque; the window also hides its action pills) and doesn't get the clicks."""

from __future__ import annotations

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QGraphicsOpacityEffect, QHBoxLayout, QVBoxLayout, QWidget

from ..i18n import tr
from . import theme
from .design import Pill, eased, run

OFFLINE_GRACE_MS = 2500  # at start, give the controller this long to appear before saying it isn't there
VEIL_OPACITY = 1.0  # the page behind must not ghost through ("LEFT 128 · 128" under the sentence: UX explore #24)
VEIL_WAIT_MS = 900  # after a drop: a reconnect within this never shows the veil at all


class OfflineVeil(QWidget):
    def __init__(self, parent: QWidget, on_help, other_pad=lambda: None, on_demo=None) -> None:
        super().__init__(parent)
        self._other_pad = other_pad  # () -> "DualShock 4 (PS4)" | None: an older pad is connected instead
        self._alpha = 0.0
        self._target = 0.0
        self._fade = eased(self, self._set_alpha, theme.DURATION_SLOW)
        lay = QVBoxLayout(self)
        lay.addStretch(5)
        self.help = Pill(tr("Won't connect? Open Help"))
        self.help.setObjectName("secondary")
        self.help.clicked.connect(on_help)
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addStretch(1)
        row.addWidget(self.help)
        # No DualSense at all (someone trying the app out): the app on a simulated controller, in a window of its own
        # with throwaway data (launch.open_demo). Not offered inside the demo itself.
        self.demo: Pill | None = None
        if on_demo is not None:
            self.demo = Pill(tr("No DualSense? Try a demo"))
            self.demo.setObjectName("ghost")
            self.demo.clicked.connect(on_demo)
            row.addWidget(self.demo)
        row.addStretch(1)
        lay.addLayout(row)
        self._fx = []  # the buttons fade with the veil, never pop in ahead of it
        for pill in (self.help, self.demo):
            if pill is not None:
                fx = QGraphicsOpacityEffect(pill)
                fx.setOpacity(0.0)
                pill.setGraphicsEffect(fx)
                self._fx.append(fx)
        self._help_fx = self._fx[0]
        lay.addStretch(4)
        self.hide()

    def _set_alpha(self, v: float) -> None:
        self._alpha = v
        for fx in self._fx:
            fx.setOpacity(v)
        if v <= 0.001 and self._target == 0.0:
            self.hide()
        self.update()

    def set_shown(self, shown: bool, rect: QRect) -> None:
        self.setGeometry(rect)
        self._target = 1.0 if shown else 0.0
        if shown:
            if not self.isVisible():
                self.show()
            self.raise_()
            run(self._fade, self._alpha, 1.0)
        elif self.isVisible():
            run(self._fade, self._alpha, 0.0)

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        bg = QColor(theme.BG)
        bg.setAlphaF(VEIL_OPACITY * self._alpha)
        p.fillRect(self.rect(), bg)
        r = QRectF(self.rect())
        title = QColor(theme.TEXT)
        title.setAlphaF(self._alpha)
        p.setPen(title)
        p.setFont(theme.ui_font(22, QFont.Weight.Light))
        pad = self._other_pad()
        if pad:
            head = tr("{pad} found", pad=pad)
            line = tr("DualHealth works with the DualSense. The Edge is untested; PS4 and PS3 aren't supported yet.")
        else:
            head = tr("No controller found")
            line = tr("Plug in the USB cable, or press the PS button to connect over Bluetooth.")
        p.drawText(QRectF(0, r.height() * 0.36, r.width(), 32), Qt.AlignmentFlag.AlignCenter, head)
        sub = QColor(theme.MUTED)
        sub.setAlphaF(self._alpha)
        p.setPen(sub)
        p.setFont(theme.ui_font(14))
        p.drawText(QRectF(0, r.height() * 0.36 + 40, r.width(), 22), Qt.AlignmentFlag.AlignCenter, line)

    def mousePressEvent(self, e) -> None:  # noqa: N802
        e.accept()  # the dimmed page underneath isn't usable without a controller
