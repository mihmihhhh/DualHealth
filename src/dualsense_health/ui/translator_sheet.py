"""The Xbox translator's notice (§85, §87): what it does and its risks, read once before it is first switched on.
Same calm full-page sheet as the controller registration (register.py). The words live in translator/notice.py.

"Not now" is the default answer: Esc, ○ on the controller, and Enter all decline. Only a click (or Tab to the button
and Space) agrees, so nothing turns the translator on by accident."""

from __future__ import annotations

from PySide6.QtCore import QRect, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QPainter
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

from ..translator import notice
from . import theme
from .design import Pill, fade_in, fade_out
from .pages.common import label


class TranslatorSheet(QWidget):
    answered = Signal(bool)  # True: agreed (the caller accepts and switches on)

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._answer = False
        outer = QVBoxLayout(self)
        outer.addStretch(2)
        col_w = QWidget()
        col_w.setMaximumWidth(820)
        col = QVBoxLayout(col_w)
        col.setContentsMargins(24, 0, 24, 0)
        col.setSpacing(8)
        col.addWidget(label(notice.TITLE.upper(), "eyebrow", Qt.AlignmentFlag.AlignLeft))
        lead = label(notice.LEAD, "instruction", Qt.AlignmentFlag.AlignLeft)
        lead.setStyleSheet("font-size: 18px;")
        col.addWidget(lead)
        col.addSpacing(14)
        grid = QGridLayout()  # two by two: the whole notice fits a 1280 × 720 window without scrolling
        grid.setHorizontalSpacing(40)
        grid.setVerticalSpacing(18)
        self.points = []
        for i, (title, text) in enumerate(notice.POINTS):
            cell = QVBoxLayout()
            cell.setSpacing(4)
            t = label(title, "", Qt.AlignmentFlag.AlignLeft, QFont.Weight.Medium)
            t.setStyleSheet("font-size: 15px;")
            d = label(text, "muted", Qt.AlignmentFlag.AlignLeft)
            cell.addWidget(t)
            cell.addWidget(d)
            cell.addStretch(1)
            grid.addLayout(cell, i // 2, i % 2)
            self.points.append((t, d))
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        col.addLayout(grid)
        col.addSpacing(16)
        # what it needs, with what's already here: one line each, a download page button when missing
        col.addWidget(label(notice.NEEDS_TITLE.upper(), "eyebrow", Qt.AlignmentFlag.AlignLeft))
        self.needs: dict[str, tuple] = {}
        for key, name, why, url in notice.NEEDS:
            line = QHBoxLayout()
            line.setSpacing(12)
            n = label(name, "", Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, QFont.Weight.Medium)
            n.setStyleSheet("font-size: 15px;")
            n.setFixedWidth(96)
            w = label(why, "muted", Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            state = label("", "faint", Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            get = Pill(notice.GET)
            get.setObjectName("secondary")
            get.setToolTip(url)
            get.clicked.connect(lambda _c=False, u=url: QDesktopServices.openUrl(QUrl(u)))
            line.addWidget(n)
            line.addWidget(w, 1)
            line.addWidget(state)
            line.addWidget(get)
            col.addLayout(line)
            self.needs[key] = (state, get)
        self.need_note = label("", "faint", Qt.AlignmentFlag.AlignLeft)
        col.addWidget(self.need_note)
        col.addSpacing(10)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.no_btn = Pill(notice.CANCEL)
        self.no_btn.setObjectName("secondary")
        self.no_btn.clicked.connect(lambda: self.close_sheet(False))
        self.yes_btn = Pill(notice.AGREE)
        self.yes_btn.clicked.connect(lambda: self.close_sheet(True))
        self.yes_btn.setAutoDefault(False)
        buttons.addWidget(self.no_btn)
        buttons.addWidget(self.yes_btn)
        col.addLayout(buttons)

        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(col_w, 8)  # the column takes the width (up to its maximum); the margins share what's left
        row.addStretch(1)
        outer.addLayout(row)
        outer.addStretch(3)
        self.hide()

    def refresh_needs(self, reqs: list[dict] | None = None) -> None:
        """Show what's installed; without the required driver, agreeing is not possible (and the note says why)."""
        reqs = reqs if reqs is not None else notice.requirements()
        for r in reqs:
            state, get = self.needs[r["key"]]
            state.setText(notice.INSTALLED if r["installed"] else notice.MISSING)
            get.setVisible(not r["installed"])
        ok = notice.ready(reqs)
        self.yes_btn.setEnabled(ok)
        self.need_note.setText("" if ok else notice.NEED_VIGEM_FIRST)

    def open_at(self, rect: QRect) -> None:
        self.refresh_needs()  # checked each time: someone may have installed a driver in the meantime
        self.setGeometry(rect)
        self.setEnabled(True)
        self.show()
        self.raise_()
        fade_in(self, theme.DURATION_SLOW)
        self.no_btn.setFocus(Qt.FocusReason.OtherFocusReason)  # the safe answer has the focus

    def close_sheet(self, agreed: bool) -> None:
        if not self.isVisible() or not self.isEnabled():
            return
        if agreed and not self.yes_btn.isEnabled():
            return
        self._answer = agreed
        parent = self.parentWidget()
        if parent is not None:
            parent.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
            parent.setFocus(Qt.FocusReason.OtherFocusReason)
        self.setEnabled(False)  # no second click while it leaves
        fade_out(self, theme.DURATION, then=lambda: self.answered.emit(self._answer))

    def keyPressEvent(self, e) -> None:  # noqa: N802
        if e.key() in (Qt.Key.Key_Escape, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.close_sheet(False)  # Enter never agrees: the safe answer is the default
        else:
            super().keyPressEvent(e)

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        bg = QColor(theme.BG)
        bg.setAlphaF(1.0)  # the page behind must not read through (as the registration sheet)
        p.fillRect(self.rect(), bg)


__all__ = ["TranslatorSheet"]
