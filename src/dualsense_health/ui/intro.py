"""Opening titles (§41): a short, calm sequence with its own music (sound/synth.intro), in the spirit of a console's
boot but entirely our own. ~5.6 s, skippable with any key or click, shown once per launch, off with reduced motion or
in Settings.

Deliberately plain (owner's call, 2026-12-12): no glow, no light point, no scaling, nothing moves. Only fades, one
after another, and never two scenes on screen at once:

    0.3 s  the DualSense outline fades in
    1.3 s  "DualHealth" fades in under it
    2.5 s  "developed by M", small and quiet
    4.2 s  the titles fade out to an empty field
    4.8 s  the field lifts; the app arrives underneath (MainWindow._bloom)
"""

from __future__ import annotations

import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter
from PySide6.QtWidgets import QWidget

from . import theme
from .brand import APP_NAME, paint_icon

ICON_AT, NAME_AT, CREDIT_AT = 0.3, 1.3, 2.5
TITLES_OUT_AT = 4.2  # the titles leave first...
FADE_OUT_AT = 4.8  # ...then the empty field lifts and the app arrives (no double exposure)
TOTAL_S = 5.6
SKIP_S = 0.35
MAX_SYNC_WAIT_S = 0.8  # the music is rendered on the fly: hold the first (black) frame until its first note
CREDIT = "developed by M"


def _ease(x: float) -> float:
    """OutCubic on 0..1 (the app's soft attack)."""
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


def _span(t: float, start: float, length: float) -> float:
    return _ease((t - start) / length)


class IntroOverlay(QWidget):
    revealing = Signal()  # the titles start to leave: time for the app to arrive underneath
    finished = Signal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(f"{APP_NAME} intro. Press any key to skip.")
        self._t0 = time.monotonic()
        self._syncing = False
        self._skip_at: float | None = None
        self._done = False
        self._revealed = False
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)  # even 60 fps pacing
        self._timer.timeout.connect(self._tick)
        self.setGeometry(parent.rect())

    def start(self) -> None:
        from ..sound import player
        from .activity import activity

        activity().changed.connect(self._on_level)

        self._t0 = time.monotonic()
        self._syncing = player().will_play()  # silent (sounds off, no device, tests): nothing to wait for
        self.show()
        self.raise_()
        self.setFocus()
        self._timer.start(16)

    def _on_level(self, level: str) -> None:
        """Minimised or covered during the titles: nobody's watching, so they end now (and the music with them)."""
        from .activity import AWAY

        if level == AWAY and not self._done:
            from ..sound import player

            player().fade_out("intro", 0.3)
            self._finish()

    def skip(self) -> None:
        if self._skip_at is None and not self._done:
            self._syncing = False
            self._skip_at = self.elapsed()
            from ..sound import player

            player().fade_out("intro", SKIP_S + 0.2)

    def elapsed(self) -> float:
        return 0.0 if self._syncing else time.monotonic() - self._t0

    def _sync(self) -> None:
        """Start the clock with the music: when the intro sound starts, or after MAX_SYNC_WAIT_S without it."""
        from ..sound import player

        began = player().started.get("intro")
        now = time.monotonic()
        if began is not None and began >= self._t0 - 0.5:
            self._t0, self._syncing = max(began, self._t0), False
        elif now - self._t0 >= MAX_SYNC_WAIT_S:
            self._t0, self._syncing = now, False

    # ------------------------------------------------------------------------------------------ input
    def keyPressEvent(self, _e) -> None:  # noqa: N802
        self.skip()

    def mousePressEvent(self, _e) -> None:  # noqa: N802
        self.skip()

    # ------------------------------------------------------------------------------------------ timeline
    def _veil(self, t: float) -> float:
        """How much of the intro covers the app: 1 until the fade, then down to 0."""
        if self._skip_at is not None:
            return 1 - _ease((t - self._skip_at) / SKIP_S)
        return 1 - _span(t, FADE_OUT_AT, TOTAL_S - FADE_OUT_AT)

    def _tick(self) -> None:
        if self._syncing:
            self._sync()
        if self.parent() is not None and self.geometry() != self.parent().rect():
            self.setGeometry(self.parent().rect())
        if not self._revealed and (self._skip_at is not None or self.elapsed() >= FADE_OUT_AT):
            self._revealed = True
            self.revealing.emit()
        if self._veil(self.elapsed()) <= 0.0:
            self._finish()
            return
        self.update()

    def _finish(self) -> None:
        if self._done:
            return
        if not self._revealed:
            self._revealed = True
            self.revealing.emit()
        self._done = True
        self._timer.stop()
        parent = self.parentWidget()
        if parent is not None:  # hand focus back quietly (never as a keyboard focus ring on the nav)
            parent.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
            parent.setFocus(Qt.FocusReason.OtherFocusReason)
        self.hide()
        self.finished.emit()
        self.deleteLater()

    def _titles(self, t: float) -> float:
        """How much of the titles is left: 1 until they leave, then 0 (with a skip, they leave with the veil)."""
        if self._skip_at is not None:
            return min(1 - _span(t, TITLES_OUT_AT, FADE_OUT_AT - TITLES_OUT_AT), self._veil(t))
        return 1 - _span(t, TITLES_OUT_AT, FADE_OUT_AT - TITLES_OUT_AT)

    def paintEvent(self, _e) -> None:  # noqa: N802
        t = self.elapsed()
        veil = max(0.0, self._veil(t))
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        bg = QColor(theme.BG)
        bg.setAlphaF(veil)
        p.fillRect(self.rect(), bg)
        titles = max(0.0, self._titles(t))
        if titles <= 0.005:
            return
        c = QPointF(w / 2, h * 0.44)
        # the controller outline
        iw = min(w * 0.22, 260)
        paint_icon(p, QRectF(c.x() - iw / 2, c.y() - iw * 0.36, iw, iw * 0.66), theme.TEXT,
                   _span(t, ICON_AT, 1.2) * titles)
        # the name, in the brand's two weights
        size = max(28.0, min(46.0, w / 30))
        y = c.y() + iw * 0.42
        col = QColor(theme.TEXT)
        col.setAlphaF(_span(t, NAME_AT, 1.2) * titles)
        p.setPen(col)
        f1 = theme.ui_font(size, QFont.Weight.Medium, tracking=1.0)
        f2 = theme.ui_font(size, QFont.Weight.Light, tracking=1.0)
        a, b = QFontMetricsF(f1).horizontalAdvance("Dual"), QFontMetricsF(f2).horizontalAdvance("Health")
        x0 = w / 2 - (a + b) / 2
        left = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        p.setFont(f1)
        p.drawText(QRectF(x0, y, a + 4, size * 1.6), left, "Dual")
        p.setFont(f2)
        p.drawText(QRectF(x0 + a, y, b + 4, size * 1.6), left, "Health")
        # the credit
        col = QColor(theme.MUTED)
        col.setAlphaF(_span(t, CREDIT_AT, 1.0) * titles)
        p.setPen(col)
        p.setFont(theme.ui_font(13, QFont.Weight.Normal, tracking=1.5))
        p.drawText(QRectF(0, y + size * 1.7, w, 24), Qt.AlignmentFlag.AlignCenter, CREDIT)
        # how to skip, very quietly, after a moment
        col = QColor(theme.SUBTLE)
        col.setAlphaF(0.8 * _span(t, 1.8, 1.0) * titles)
        p.setPen(col)
        p.setFont(theme.ui_font(11, tracking=1.0))
        p.drawText(QRectF(0, h - 48, w, 20), Qt.AlignmentFlag.AlignCenter, "Press any key to skip")
