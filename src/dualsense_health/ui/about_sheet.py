"""Settings ▸ About (§84): what the app is, in plain rows (`about.facts()`), and three quiet links: read the welcome
again, open the licence texts, copy the version and system for a bug report (`about.support_text()`: nothing personal).
An opaque sheet like the registration and welcome sheets, opened from the About pill under Settings; Settings itself
has no spare height for it (it must not scroll at 1280 × 820)."""

from __future__ import annotations

from PySide6.QtCore import QRect, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QPainter
from PySide6.QtWidgets import QApplication, QGridLayout, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from .. import about, update_check
from ..i18n import tr
from ..monitor import settings
from . import theme
from .design import Pill, fade_in, fade_out
from .pages.common import label
from .pages.settings_page import Switch
from .update_button import UpdateButton

NOTE_CLEAR_MS = 5000  # a one-off message fades away on its own (brief rule 4)
ELIDED = ("Data folder", "Logs")  # long paths: shortened in the middle, whole in the tooltip


class _Elided(QLabel):
    """One line that never widens the sheet: a long path is shortened in the middle, the whole of it in the tooltip."""

    def __init__(self, text: str) -> None:
        super().__init__()
        self._full = text
        self.setToolTip(text)
        self.setMinimumWidth(40)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)

    def full_text(self) -> str:
        return self._full

    def set_text(self, text: str) -> None:
        self._full = text
        self.setToolTip(text)
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setPen(self.palette().windowText().color())
        p.setFont(self.font())
        text = self.fontMetrics().elidedText(self._full, Qt.TextElideMode.ElideMiddle, self.width())
        if self.isRightToLeft():  # a path keeps its own order (the leading "/" stays leading) in a mirrored sheet
            text = "\u2066" + text + "\u2069"
        p.drawText(self.rect(), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), text)


class AboutSheet(QWidget):
    done = Signal()
    welcome_again = Signal()  # "Read the welcome again": the window closes this sheet and opens the welcome
    update_notice_changed = Signal(bool)  # "Tell me when a new version is out" was switched (update_notice.py)

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.addStretch(2)
        col_w = QWidget()
        col_w.setMaximumWidth(600)
        col = QVBoxLayout(col_w)
        col.setContentsMargins(24, 0, 24, 0)
        col.setSpacing(10)
        self.title = label(tr("About {app}", app=about.APP_NAME), "instruction", Qt.AlignmentFlag.AlignLeft)
        col.addWidget(self.title)
        self.lead = label(about.ABOUT_LEAD, "muted", Qt.AlignmentFlag.AlignLeft)
        col.addWidget(self.lead)
        col.addSpacing(14)

        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(20)
        self.grid.setVerticalSpacing(9)
        self.grid.setColumnStretch(1, 1)
        self.rows: dict[str, QLabel] = {}
        col.addLayout(self.grid)
        col.addSpacing(10)

        links = QHBoxLayout()
        links.setSpacing(8)
        self.welcome_btn = Pill(tr("Read the welcome again"))
        self.licences_btn = Pill(tr("Open licences"))
        self.copy_btn = Pill(tr("Copy for a bug report"))
        for b, fn in ((self.welcome_btn, self.welcome_again.emit), (self.licences_btn, self.open_licences),
                      (self.copy_btn, self.copy_support)):
            b.setObjectName("secondary")
            b.clicked.connect(lambda _c=False, f=fn: f())
            links.addWidget(b)
        links.addStretch(1)
        col.addLayout(links)

        # "Check for updates": only when pressed (update_check.py); the answer sits beside the button
        updates = QHBoxLayout()
        updates.setSpacing(14)
        self.update_btn = UpdateButton()
        self.update_status = label("", "faint", Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.update_status.setWordWrap(True)
        self.update_status.setMinimumHeight(40)
        updates.addWidget(self.update_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        updates.addWidget(self.update_status, 1)
        col.addLayout(updates)
        update_check.UpdateCheck.instance().changed.connect(self._sync_update)

        # the bottom row: the standing way to ask, "Tell me when a new version is out" (off by default,
        # update_notice.py), and Done. The one quiet line for one-off messages is the update answer's line above
        # (About has no spare height at 900 x 600: a row of its own pushed the facts out of their rows)
        bottom = QHBoxLayout()
        bottom.setSpacing(10)
        self.notice_switch = Switch(False)
        self.notice_switch.toggled.connect(self._notice_switched)
        self.notice_label = label(tr("Tell me when a new version is out"), "", Qt.AlignmentFlag.AlignLeft |
                                  Qt.AlignmentFlag.AlignVCenter)
        self.notice_label.setMinimumHeight(40)
        self.notice_switch.setAccessibleName(self.notice_label.text())
        self.notice_switch.setToolTip(tr("Asks GitHub once a day, quietly. Nothing about you is sent."))
        bottom.addWidget(self.notice_switch, 0, Qt.AlignmentFlag.AlignVCenter)
        bottom.addWidget(self.notice_label, 1)
        bottom.addSpacing(14)
        self.close_btn = Pill(tr("Done"))
        self.close_btn.clicked.connect(self.close_sheet)
        bottom.addWidget(self.close_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        col.addLayout(bottom)
        self.note = self.update_status  # one reserved line for the update answer and for one-off messages

        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(col_w, 1)
        row.addStretch(1)
        outer.addLayout(row)
        outer.addStretch(3)
        self._note_gen = 0
        self.hide()

    # ------------------------------------------------------------------------------------------ show / hide
    def _fill(self) -> None:
        """Read the facts afresh each time it opens (the data folder may have moved; nothing is cached)."""
        while self.grid.count():
            item = self.grid.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        self.rows.clear()
        facts = about.facts()
        keys = []
        for k, _v in facts:
            key = label(tr(k), "faint", Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
            key.setWordWrap(False)
            keys.append(key)
        kw = max([84] + [key.sizeHint().width() + 2 for key in keys])  # the widest word of the language, not 84 px
        for r, ((k, v), key) in enumerate(zip(facts, keys, strict=True)):
            key.setFixedWidth(kw)
            if k in ELIDED:
                val = _Elided(v)
                val.setFixedHeight(20)
            else:
                val = label(v, "", Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
                val.setStyleSheet("font-size: 13px;")
            val.setAccessibleName(tr(k))
            self.grid.addWidget(key, r, 0, Qt.AlignmentFlag.AlignTop)
            self.grid.addWidget(val, r, 1)
            self.rows[k] = val

    def _notice_switched(self, on: bool) -> None:
        settings.save("update_notice", bool(on))
        self.update_notice_changed.emit(bool(on))

    def _sync_update(self) -> None:
        self.update_status.setText(update_check.UpdateCheck.instance().message())

    def open_at(self, rect: QRect) -> None:
        self._fill()
        self._note_gen += 1
        self._sync_update()
        self.notice_switch.set_on(bool(settings.load().get("update_notice", False)))
        self.setGeometry(rect)
        self.show()
        self.raise_()
        fade_in(self, theme.DURATION_SLOW)
        self.close_btn.setFocus(Qt.FocusReason.OtherFocusReason)

    def close_sheet(self) -> None:
        if not self.isEnabled():
            return
        parent = self.parentWidget()
        if parent is not None:  # hand focus back quietly, never as a keyboard ring on the nav
            parent.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
            parent.setFocus(Qt.FocusReason.OtherFocusReason)
        self.setEnabled(False)
        fade_out(self, theme.DURATION, then=self._closed)

    def _closed(self) -> None:
        self.setEnabled(True)
        self.done.emit()

    def keyPressEvent(self, e) -> None:  # noqa: N802
        if e.key() in (Qt.Key.Key_Escape, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.close_sheet()
        else:
            super().keyPressEvent(e)

    # ------------------------------------------------------------------------------------------ links
    def open_licences(self) -> None:
        folder = about.licences_dir()
        if folder is None:
            self.say(tr("The licence texts aren't next to this copy of the app."))
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def copy_support(self) -> None:
        QApplication.clipboard().setText(about.support_text())
        self.say(tr("Copied: version and system only."))

    def say(self, text: str) -> None:
        """A quiet one-line message; it clears itself."""
        self._note_gen += 1
        gen = self._note_gen
        self.note.setText(text)
        QTimer.singleShot(NOTE_CLEAR_MS, lambda: self._sync_update() if gen == self._note_gen else None)

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        bg = QColor(theme.BG)
        bg.setAlphaF(1.0)  # opaque
        p.fillRect(self.rect(), bg)
