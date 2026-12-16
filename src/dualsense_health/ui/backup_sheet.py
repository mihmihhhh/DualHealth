"""Settings ▸ Your data ▸ Backup & sync (issue #2): an opaque sheet like About, because Settings has no spare height.

A copy of your history, settings and calibrations in your own iCloud Drive or OneDrive (off by default), restoring from
it on another computer, and Export / Import of the same file by hand. What it does and why: storage/snapshot.py. The
buttons only ask ui/backup_flow.py to do things; this sheet shows the state and the one-line answers."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QVBoxLayout, QWidget

from ..i18n import tr
from ..monitor import settings
from ..storage import snapshot
from ..storage.paths import data_dir
from . import theme
from .about_sheet import NOTE_CLEAR_MS, _Elided
from .backup_flow import BackupFlow, when
from .design import Pill, fade_in, fade_out
from .pages.common import label
from .pages.settings_page import Switch


def switch_text(cloud: snapshot.Cloud | None) -> str:
    """"Back up to iCloud Drive" / "OneDrive" / "a folder": whichever this computer has (or the person chose)."""
    if cloud is None or cloud.kind == "folder":
        return tr("Back up to a folder")
    return tr("Back up to OneDrive") if cloud.kind == "onedrive" else tr("Back up to iCloud Drive")


class BackupSheet(QWidget):
    done = Signal()

    def __init__(self, parent: QWidget, flow: BackupFlow) -> None:
        super().__init__(parent)
        self.flow = flow
        outer = QVBoxLayout(self)
        outer.addStretch(2)
        col_w = QWidget()
        col_w.setMaximumWidth(600)
        col = QVBoxLayout(col_w)
        col.setContentsMargins(24, 0, 24, 0)
        col.setSpacing(10)
        self.title = label(tr("Backup & sync"), "instruction", Qt.AlignmentFlag.AlignLeft)
        col.addWidget(self.title)
        self.lead = label(tr("A copy in your own iCloud Drive or OneDrive. Nothing goes to us."), "muted",
                          Qt.AlignmentFlag.AlignLeft)
        col.addWidget(self.lead)
        col.addSpacing(10)

        row = QHBoxLayout()
        row.setSpacing(10)
        self.switch = Switch(False)
        self.switch.toggled.connect(self._switched)
        self.switch_label = label("", "", Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(self.switch, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(self.switch_label, 1)
        col.addLayout(row)

        folder_row = QHBoxLayout()
        folder_row.setSpacing(12)
        self.folder = _Elided("")
        self.folder.setFixedHeight(20)
        self.folder.setObjectName("faint")
        self.choose_btn = Pill(tr("Choose folder…"))
        self.choose_btn.setObjectName("secondary")
        self.choose_btn.clicked.connect(lambda _c=False: self.choose_folder())
        folder_row.addWidget(self.folder, 1, Qt.AlignmentFlag.AlignVCenter)
        folder_row.addWidget(self.choose_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        col.addLayout(folder_row)
        self.last = label("", "faint", Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        col.addWidget(self.last)
        col.addSpacing(6)

        self.buttons: dict[str, Pill] = {}
        for pair in ((("now", tr("Back up now"), flow.back_up_now), ("restore", tr("Restore…"), flow.restore_cloud)),
                     (("export", tr("Export…"), flow.export_file), ("import", tr("Import…"), flow.import_file))):
            line = QHBoxLayout()
            line.setSpacing(8)
            for key, text, fn in pair:
                b = Pill(text)
                b.setObjectName("secondary")
                b.clicked.connect(lambda _c=False, f=fn: f())
                self.buttons[key] = b
                line.addWidget(b)
            line.addStretch(1)
            col.addLayout(line)

        bottom = QHBoxLayout()
        bottom.setSpacing(24)
        self.note = label("", "faint", Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.note.setWordWrap(True)
        self.note.setMinimumHeight(40)
        bottom.addWidget(self.note, 1)
        self.close_btn = Pill(tr("Done"))
        self.close_btn.clicked.connect(self.close_sheet)
        bottom.addWidget(self.close_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        col.addLayout(bottom)

        row2 = QHBoxLayout()
        row2.addStretch(1)
        row2.addWidget(col_w, 5)  # a roomy column: the longest button row and a folder path fit in every language
        row2.addStretch(1)
        outer.addLayout(row2)
        outer.addStretch(3)
        self._note_gen = 0
        flow.message.connect(self.say)
        flow.changed.connect(self.sync)
        flow.busy.connect(self._busy)
        self.hide()

    # ------------------------------------------------------------------------------------------ state
    def sync(self) -> None:
        """Read the state afresh: the folder may have appeared (iCloud signed in) since it was last open."""
        data = data_dir()
        cfg = settings.load()
        cloud = snapshot.chosen(data)
        self.switch.set_on(bool(cfg.get("cloud_backup")))
        self.switch_label.setText(switch_text(cloud))
        self.switch.setAccessibleName(self.switch_label.text())
        if cloud is not None:
            self.folder.set_text(str(cloud.folder))
        else:
            self.folder.set_text(tr("No iCloud Drive or OneDrive found. Choose a folder."))
        last = float(cfg.get("cloud_backup_last") or 0.0)
        self.last.setText(tr("Last backup: {when}", when=when(last)) if last else tr("No backup yet."))

    def _busy(self, on: bool) -> None:
        for b in (*self.buttons.values(), self.choose_btn):
            b.setEnabled(not on)
        self.switch.setEnabled(not on)

    # ------------------------------------------------------------------------------------------ actions
    def _switched(self, on: bool) -> None:
        data = data_dir()
        if on and snapshot.chosen(data) is None and not self.choose_folder(quiet=True):
            self.switch.set_on(False)
            self.say(tr("Choose a folder first."))
            return
        settings.save("cloud_backup", bool(on))
        self.sync()
        if on:
            self.flow.back_up_now()  # the first copy now, not tomorrow

    def choose_folder(self, quiet: bool = False) -> bool:
        start = snapshot.chosen(data_dir())
        path = QFileDialog.getExistingDirectory(self, tr("Choose folder"), str(start.root if start else Path.home()))
        if not path:
            return False
        settings.save("cloud_backup_folder", path)
        self.sync()
        if not quiet and self.switch.on:
            self.flow.back_up_now()
        return True

    def say(self, text: str) -> None:
        """A quiet one-line answer; it clears itself."""
        self._note_gen += 1
        gen = self._note_gen
        self.note.setText(text)
        QTimer.singleShot(NOTE_CLEAR_MS, lambda: self.note.setText("") if gen == self._note_gen else None)

    # ------------------------------------------------------------------------------------------ show / hide
    def open_at(self, rect: QRect) -> None:
        self.sync()
        self.note.setText("")
        self.setGeometry(rect)
        self.show()
        self.raise_()
        fade_in(self, theme.DURATION_SLOW)
        self.close_btn.setFocus(Qt.FocusReason.OtherFocusReason)

    def close_sheet(self) -> None:
        if not self.isEnabled():
            return
        parent = self.parentWidget()
        if parent is not None:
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

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        bg = QColor(theme.BG)
        bg.setAlphaF(1.0)  # opaque
        p.fillRect(self.rect(), bg)


__all__ = ["BackupSheet", "switch_text"]
