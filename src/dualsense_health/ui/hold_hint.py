"""The "hold L1 / R1 to change page" cue on the Buttons page (owner, 2026-12-13: the corner hint was easy to miss).

On the Buttons page a tap of L1/R1 is a test, so changing page takes a one-second hold (gamepad_nav). This cue makes
that visible right where you look, in a soft glass pill at the bottom centre, just above the page's actions:

    tap L1 or R1      → "Hold R1 to go to Triggers" appears and fades after ~2 s
    hold L1 or R1     → the same pill fills from left to right over the hold; when full, the page changes
    on entering Buttons with the controller in use → shown once, briefly, as a reminder

One instance serves both the hold cue and the window's toast (queue: the cue wins while held). Status, not a
control: clicks pass through it.
"""

from __future__ import annotations

import time

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QWidget

from ..i18n import tr
from . import theme
from .design import eased, glass, run

HEIGHT = 38
LINGER_MS = 2000  # a tap: the cue stays this long, then fades


class HoldHint(QWidget):
    """The ONE soft pill for passing news: the hold cue and the toast share this instance (UX explore #15), so two
    texts never print on top of each other. The hold cue wins while L1/R1 is held; a toast that arrives meanwhile
    waits, and a toast that was showing when the hold began comes back for the rest of its time afterwards."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.text = ""
        self.progress = 0.0  # 0..1 of the hold
        self._alpha = 0.0
        self._fade = eased(self, self._set_alpha, theme.DURATION)
        self._linger = QTimer(self, singleShot=True, interval=LINGER_MS)
        self._linger.timeout.connect(self._lingered)
        self._cue = False  # the text on show is a hold cue (not a toast)
        self._toast_until = 0.0  # monotonic deadline of the toast on show
        self._waiting: tuple[str, float] | None = None  # (text, monotonic deadline) of a toast to bring back
        self.hide()

    # ------------------------------------------------------------------------------------------ api
    def show_hold(self, side: str, target: str, progress: float) -> None:
        """L1/R1 is down: fill as the hold goes on."""
        self._linger.stop()
        self._park_toast()
        self._cue = True
        self.progress = max(0.0, min(1.0, progress))
        self._appear(tr("Keep holding {side} for {target}", side=side.upper(), target=tr(target)))

    def remind(self, side: str, target: str) -> None:
        """Released too early (a test tap) or just arrived: say how, then fade."""
        self._park_toast()
        self._cue = True
        self.progress = 0.0
        self._appear(tr("Hold {side} to go to {target}", side=side.upper(), target=tr(target)))
        self._linger.start(LINGER_MS)

    def show_text(self, text: str, linger_ms: int = 4000) -> None:
        """Any short one-off message in the same soft pill (e.g. History's "Saved my-report.html"). While a hold cue
        is on show it waits its turn and appears when the cue is over."""
        until = time.monotonic() + linger_ms / 1000
        if self._cue and self.isVisible():
            self._waiting = (text, until)
            return
        self._show_toast(text, until)

    def dismiss(self) -> None:
        """The cue is over (hold finished, page left): bring a waiting toast back, otherwise fade away."""
        self._linger.stop()
        self._cue = False
        self.progress = 0.0
        if self._take_waiting():
            return
        if self.isVisible():
            run(self._fade, self._alpha, 0.0)

    def cue_active(self) -> bool:
        return self._cue and self.isVisible()

    # ------------------------------------------------------------------------------------------ internals
    def _park_toast(self) -> None:
        """A toast on show when a cue starts goes back in the queue with the time it had left."""
        if not self._cue and self.isVisible() and self._toast_until > time.monotonic() + 0.4:
            self._waiting = (self.text, self._toast_until)

    def _take_waiting(self) -> bool:
        waiting, self._waiting = self._waiting, None
        if waiting is None or waiting[1] <= time.monotonic() + 0.3:
            return False
        self._show_toast(*waiting)
        return True

    def _show_toast(self, text: str, until: float) -> None:
        self._cue = False
        self.progress = 0.0
        self._toast_until = until
        self._appear(text)
        self._linger.start(max(300, int((until - time.monotonic()) * 1000)))

    def _lingered(self) -> None:
        self.dismiss()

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
        """Bottom centre of the stage, ABOVE the page's action pills (which are centred too, UX explore #3/#15): never
        on top of them, and never wider than the stage (a long text is cut with an ellipsis, not allowed to spill)."""
        parent = self.parentWidget()
        if parent is None:
            return
        f = theme.ui_font(13, QFont.Weight.Medium)
        from PySide6.QtGui import QFontMetrics

        fm = QFontMetrics(f)
        text = self.text or tr("Keep holding {side} for {target}", side="R1", target=tr("Sound & light"))
        room = max(160, parent.width() - 2 * 24)
        w = min(room, fm.horizontalAdvance(text) + 56)
        win = parent.window()
        acts, gap = getattr(win, "actions", None), getattr(win, "bottom_gap", None)
        if acts is not None and acts.isVisible():
            row_top = acts.mapTo(parent, acts.rect().topLeft()).y()
        else:
            row_top = parent.height() - 34 - (0 if gap is None else gap.height())
        self.setGeometry((parent.width() - w) // 2, row_top - 12 - HEIGHT, w, HEIGHT)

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
            fill = QColor(theme.TEXT)  # neutral, not blue (UX explore #8)
            fill.setAlphaF(0.16)
            fw = r.width() * self.progress
            x0 = r.right() - fw if self.isRightToLeft() else r.left()  # the hold fills from the start edge
            p.fillRect(QRectF(x0, r.top(), fw, r.height()), fill)
            p.restore()
        p.setPen(QColor(theme.TEXT))
        p.setFont(theme.ui_font(13, QFont.Weight.Medium))
        p.drawText(r.adjusted(18, 0, -18, 0), Qt.AlignmentFlag.AlignCenter,
                   p.fontMetrics().elidedText(self.text, Qt.TextElideMode.ElideRight, int(r.width() - 36)))
