"""The welcome notice (§84): what the app is and what it promises, once on first launch and again (once) whenever the
promises change (`about.WELCOME_VERSION`). An opaque sheet like the registration sheet, shown over the settled app
after the intro and before the controller is registered. The words are `about.WELCOME_*`, verbatim: tests check they
are true, so nothing here rewords them. "Got it" is the acknowledgement; Esc and ○ close the sheet without it, so it
comes back next time rather than being waved away by accident.
"""

from __future__ import annotations

from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QFrame, QHBoxLayout, QScrollArea, QSizePolicy, QSpacerItem, QVBoxLayout, QWidget

from .. import about
from . import theme
from .design import Pill, fade_in, fade_out
from .pages.common import label


class WelcomeSheet(QWidget):
    done = Signal(bool)  # True: "Got it" (acknowledged); False: closed without it

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        # The words sit in a scroll area that only scrolls when the window is too short for them (a language or a
        # system font that is taller than the Mac's): nothing is ever cut off, and nothing changes when it fits.
        shell = QVBoxLayout(self)
        shell.setContentsMargins(0, 0, 0, 0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        shell.addWidget(self.scroll)
        content = QWidget()
        self.scroll.setWidget(content)
        outer = QVBoxLayout(content)
        self.outer, self._roomy_margins = outer, outer.contentsMargins()
        outer.addStretch(2)
        col_w = QWidget()
        col_w.setMaximumWidth(540)
        col = QVBoxLayout(col_w)
        col.setContentsMargins(24, 0, 24, 0)
        col.setSpacing(10)
        self.col = col
        self.gaps: list[tuple[QSpacerItem, int, int]] = []  # (spacer, roomy, snug): snug on a short window
        self.title = label(about.WELCOME_TITLE, "instruction", Qt.AlignmentFlag.AlignLeft)
        col.addWidget(self.title)
        self.lead = label(about.WELCOME_LEAD, "muted", Qt.AlignmentFlag.AlignLeft)
        col.addWidget(self.lead)
        self._gap(col, 18, 8)

        self.points: list[tuple] = []
        for p in about.WELCOME_POINTS:
            head = label(p.title, "", Qt.AlignmentFlag.AlignLeft, QFont.Weight.Medium)
            head.setStyleSheet("font-size: 15px;")
            body = label(p.text, "muted", Qt.AlignmentFlag.AlignLeft)
            body.setStyleSheet("font-size: 13px;")  # the promises are the point: the readable grey, not the faintest
            col.addWidget(head)
            col.addWidget(body)
            self._gap(col, 10, 3)
            self.points.append((head, body))
        self._gap(col, 6, 2)

        bottom = QHBoxLayout()
        bottom.setSpacing(24)
        self.foot = label(about.WELCOME_FOOT, "faint", Qt.AlignmentFlag.AlignLeft)
        bottom.addWidget(self.foot, 1)
        self.button = Pill(about.WELCOME_BUTTON)
        self.button.clicked.connect(self.got_it)
        bottom.addWidget(self.button, 0, Qt.AlignmentFlag.AlignVCenter)
        col.addLayout(bottom)

        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(col_w, 100)  # the column takes the width up to its maximum (a bare 1 gave it a third)
        row.addStretch(1)
        outer.addLayout(row)
        outer.addStretch(3)
        self.scroll.viewport().setAutoFillBackground(False)
        self.hide()

    def _gap(self, col: QVBoxLayout, roomy: int, snug: int) -> None:
        item = QSpacerItem(0, roomy, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        col.addItem(item)
        self.gaps.append((item, roomy, snug))

    def _snug(self, short: bool) -> None:
        """Four promises and the lead need more than a 600 px window has: the gaps between them close up a little
        (the words never shrink or clip)."""
        self.col.setSpacing(4 if short else 10)
        # a short window also gives up the top and bottom margin (v0.1.4's first promise is two lines longer)
        m = self._roomy_margins
        self.outer.setContentsMargins(m.left(), 0 if short else m.top(), m.right(), 0 if short else m.bottom())
        for item, roomy, snug in self.gaps:
            item.changeSize(0, snug if short else roomy, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.col.invalidate()

    # ------------------------------------------------------------------------------------------ show / hide
    def open_at(self, rect: QRect) -> None:
        self.setGeometry(rect)
        self._snug(rect.height() < 620)
        self.show()
        self.raise_()
        fade_in(self, theme.DURATION_SLOW)
        self.button.setFocus(Qt.FocusReason.OtherFocusReason)  # Enter or Cross answers it; no ring until a key moves

    def close_sheet(self, acknowledged: bool) -> None:
        parent = self.parentWidget()
        if parent is not None:  # hand focus back quietly, never as a keyboard ring on the nav
            parent.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
            parent.setFocus(Qt.FocusReason.OtherFocusReason)
        self.setEnabled(False)  # no second click while it leaves
        fade_out(self, theme.DURATION, then=lambda: self._closed(acknowledged))

    def _closed(self, acknowledged: bool) -> None:
        self.setEnabled(True)
        self.done.emit(acknowledged)

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self._snug(self.height() < 620)

    # ------------------------------------------------------------------------------------------ input
    def got_it(self) -> None:
        if not self.isEnabled():
            return
        about.welcome_seen()
        self.close_sheet(True)

    def dismiss(self) -> None:
        """Esc, ○: close it without acknowledging; it is shown again next launch."""
        if self.isEnabled():
            self.close_sheet(False)

    def keyPressEvent(self, e) -> None:  # noqa: N802
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.got_it()
        elif e.key() == Qt.Key.Key_Escape:
            self.dismiss()
        else:
            super().keyPressEvent(e)

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        bg = QColor(theme.BG)
        bg.setAlphaF(1.0)  # opaque: the page behind must not read through the text
        p.fillRect(self.rect(), bg)
