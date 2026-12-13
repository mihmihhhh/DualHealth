"""The "hold L1 / R1 to change page" cue on the Buttons page (owner, 2026-12-13: the corner hint was easy to miss).

On the Buttons page a tap of L1/R1 is a test, so changing page takes a one-second hold (gamepad_nav). This cue makes
that visible right where you look, in a soft glass pill at the bottom centre of the stage:

    tap L1 or R1      → "Hold R1 to go to Triggers" appears and fades after ~2 s
    hold L1 or R1     → the same pill fills from left to right over the hold; when full, the page changes
    on entering Buttons with the controller in use → shown once, briefly, as a reminder

Status, not a control: clicks pass through it.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QWidget

from . import theme
from .design import eased, glass, run

HEIGHT = 38
LINGER_MS = 2000  # a tap: the cue stays this long, then fades


class HoldHint(QWidget):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.text = ""
        self.progress = 0.0  # 0..1 of the hold
        self._alpha = 0.0
        self._fade = eased(self, self._set_alpha, theme.DURATION)
        self._linger = QTimer(self, singleShot=True, interval=LINGER_MS)
        self._linger.timeout.connect(self.dismiss)
        self.hide()

    # ------------------------------------------------------------------------------------------ api
    def show_hold(self, side: str, target: str, progress: float) -> None:
        """L1/R1 is down: fill as the hold goes on."""
        self._linger.stop()
        self.progress = max(0.0, min(1.0, progress))
        self._appear(f"Keep holding {side.upper()} for {target}")

    def remind(self, side: str, target: str) -> None:
        """Released too early (a test tap) or just arrived: say how, then fade."""
        self.progress = 0.0
        self._appear(f"Hold {side.upper()} to go to {target}")
        self._linger.start(LINGER_MS)

    def show_text(self, text: str, linger_ms: int = 4000) -> None:
        """Any short one-off message in the same soft pill (e.g. History's "Saved my-report.html"): the bottom-left
        hint column is gone (owner, 2026-12-13), so passing news lives here."""
        self.progress = 0.0
        self._appear(text)
        self._linger.start(linger_ms)

    def dismiss(self) -> None:
        self._linger.stop()
        if self.isVisible():
            run(self._fade, self._alpha, 0.0)

    # ------------------------------------------------------------------------------------------ internals
    def _appear(self, text: str) -> None:
        if text != self.text:
            self.text = text
        self._place()
        if not self.isVisible():
            self.show()
        self.raise_()
        heading_in = self._fade.state() == self._fade.State.Running and self._fade.endValue() == 1.0
        if self._alpha < 1.0 and not heading_in:  # called 60× a second during a hold: start the fade only once
            run(self._fade, self._alpha, 1.0)
        self.update()

    def _place(self) -> None:
        """Bottom centre of the stage, level with the page's action pills."""
        parent = self.parentWidget()
        if parent is None:
            return
        f = theme.ui_font(13, QFont.Weight.Medium)
        from PySide6.QtGui import QFontMetrics

        w = QFontMetrics(f).horizontalAdvance(self.text or "Keep holding R1 for Sound & light") + 56
        bottom = getattr(parent.window(), "bottom_gap", None)
        margin = 34 if bottom is None else 34 + bottom.height()
        self.setGeometry((parent.width() - w) // 2, parent.height() - margin - HEIGHT, w, HEIGHT)

    def _set_alpha(self, v: float) -> None:
        self._alpha = v
        if v <= 0.001 and self._fade.endValue() == 0.0:
            self.hide()
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setOpacity(self._alpha)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        glass(p, r, 1.6)
        if self.progress > 0:  # the hold fills the pill softly, left to right
            p.save()
            from PySide6.QtGui import QPainterPath

            clip = QPainterPath()
            clip.addRoundedRect(r, r.height() / 2, r.height() / 2)
            p.setClipPath(clip)
            fill = QColor(theme.ACCENT)
            fill.setAlphaF(0.22)
            p.fillRect(QRectF(r.left(), r.top(), r.width() * self.progress, r.height()), fill)
            p.restore()
        p.setPen(QColor(theme.TEXT))
        p.setFont(theme.ui_font(13, QFont.Weight.Medium))
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, self.text)
