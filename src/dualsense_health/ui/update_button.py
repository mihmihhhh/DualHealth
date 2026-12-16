"""The "Check for updates" pill (Settings' bottom row, About). It is the only caller of update_check.check(): nothing
is ever checked unless it is pressed. Pressed: "Checking…"; then it goes back to "Check for updates", or, when a newer
version is out, becomes "Download", which opens the release page in the browser (the app downloads nothing itself)."""

from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QWidget

from .. import update_check
from ..i18n import tr
from .design import Pill


class UpdateButton(Pill):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("", parent)
        self.setObjectName("secondary")
        self.checker = update_check.UpdateCheck.instance()
        self.checker.changed.connect(self.sync)
        self.clicked.connect(self._pressed)
        self.sync()
        QTimer.singleShot(0, self._reserve_width)

    def labels(self) -> tuple[str, ...]:
        return (tr("Check for updates"), tr("Checking…"), tr("Download"))

    def _reserve_width(self) -> None:
        """Keep one width whatever it says, so the row of pills never shifts when the answer comes."""
        keep = self.text()
        widest = 0
        for text in self.labels():
            self.setText(text)
            widest = max(widest, self.sizeHint().width())
        self.setText(keep)
        self.setMinimumWidth(widest)

    def _pressed(self) -> None:
        if self.checker.state() == update_check.NEWER:
            update_check.open_download()
        else:
            self.checker.check()

    def sync(self) -> None:
        state = self.checker.state()
        self.setText(tr("Checking…") if state == update_check.CHECKING
                     else tr("Download") if state == update_check.NEWER else tr("Check for updates"))
        self.setEnabled(state != update_check.CHECKING)
        self.setAccessibleName(self.text())
        self.setToolTip(tr("Opens the release page in your browser.") if state == update_check.NEWER
                        else tr("Looks for a newer version on GitHub, only now. Nothing about you is sent."))
