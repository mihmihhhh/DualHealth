"""The "other edition is also on this Mac" sheet (brief item 19; logic in `other_edition.py`).

Same calm opaque full-page sheet as the welcome and the Xbox translator's notice. "Not now" is the safe default: Esc,
○ on the controller and Enter all choose it, and it asks again at the next launch (nothing is remembered). Only a click
on "Move to the Bin" (or Tab to it and Space) agrees. If the other app is open, the sheet says to quit it first and
stays, so quitting it and pressing the button again works. When it is done, one "OK" closes it.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from .. import other_edition as oe
from . import theme
from .design import Pill, fade_in, fade_out
from .pages.common import label

MAX_WIDTH = 540


class OtherEditionSheet(QWidget):
    finished = Signal()  # the sheet has left (whatever the answer)

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.other: Path | None = None
        self.done = False  # True once the move happened: the only button left is OK
        outer = QVBoxLayout(self)
        outer.addStretch(2)
        col_w = QWidget()
        col_w.setMaximumWidth(MAX_WIDTH)
        col = QVBoxLayout(col_w)
        col.setContentsMargins(24, 0, 24, 0)
        col.setSpacing(10)
        self.title = label("", "instruction", Qt.AlignmentFlag.AlignLeft)
        col.addWidget(self.title)
        self.lead = label("", "muted", Qt.AlignmentFlag.AlignLeft, QFont.Weight.Normal)
        self.lead.setStyleSheet("font-size: 13px;")
        col.addWidget(self.lead)
        self.note = label("", "faint", Qt.AlignmentFlag.AlignLeft)
        self.note.setMinimumHeight(20)  # reserved: a note appearing moves nothing
        col.addWidget(self.note)
        col.addSpacing(6)

        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        buttons.addStretch(1)
        self.no_btn = Pill(oe.not_now_label())
        self.no_btn.setObjectName("secondary")
        self.no_btn.clicked.connect(self.not_now)
        self.yes_btn = Pill(oe.move_label())
        self.yes_btn.setAutoDefault(False)
        self.yes_btn.clicked.connect(self.yes)
        buttons.addWidget(self.no_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        buttons.addWidget(self.yes_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        col.addLayout(buttons)

        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(col_w, 100)
        row.addStretch(1)
        outer.addLayout(row)
        outer.addStretch(3)
        self.hide()

    # ------------------------------------------------------------------------------------------ show / hide
    def open_for(self, other: Path, rect: QRect, running: bool = False) -> None:
        self.other = other
        self.done = False
        name = oe.other_name()
        self.title.setText(oe.title(name))
        self.lead.setText(oe.lead(name))
        self._note(oe.is_open_note(name) if running else "", warn=running)
        self.yes_btn.show()
        self.no_btn.setText(oe.not_now_label())
        self.setGeometry(rect)
        self.setEnabled(True)
        self.show()
        self.raise_()
        fade_in(self, theme.DURATION_SLOW)
        self.no_btn.setFocus(Qt.FocusReason.OtherFocusReason)  # the safe answer has the focus

    def _note(self, text: str, warn: bool = False) -> None:
        self.note.setText(text)
        self.note.setStyleSheet(f"color: {theme.WATCH};" if warn else "")

    def close_sheet(self) -> None:
        if not self.isVisible() or not self.isEnabled():
            return
        parent = self.parentWidget()
        if parent is not None:  # hand focus back quietly, never as a keyboard ring on the nav
            parent.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
            parent.setFocus(Qt.FocusReason.OtherFocusReason)
        self.setEnabled(False)  # no second click while it leaves
        fade_out(self, theme.DURATION, then=self._left)

    def _left(self) -> None:
        self.setEnabled(True)
        self.finished.emit()

    # ------------------------------------------------------------------------------------------ answers
    def not_now(self) -> None:
        """Not now (also Esc, ○, Enter, and OK once it is done). Nothing is remembered: it asks at the next launch."""
        self.close_sheet()

    def yes(self) -> None:
        if not self.isEnabled() or self.other is None or self.done:
            return
        name = oe.other_name()
        res = oe.move_to_bin(self.other)
        if res.status == oe.RUNNING:
            self._note(oe.is_open_note(name), warn=True)  # nothing was touched: quit it, press again
        elif res.status == oe.MOVED:
            self.done = True
            self._note(oe.done_note(name))
            self.yes_btn.hide()
            self.no_btn.setText(oe.ok_label())
        else:
            self._note(oe.could_not_note(name), warn=True)

    def keyPressEvent(self, e) -> None:  # noqa: N802
        if e.key() in (Qt.Key.Key_Escape, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.not_now()  # Enter never agrees: the safe answer is the default
        else:
            super().keyPressEvent(e)

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        bg = QColor(theme.BG)
        bg.setAlphaF(1.0)  # the page behind must not read through
        p.fillRect(self.rect(), bg)
