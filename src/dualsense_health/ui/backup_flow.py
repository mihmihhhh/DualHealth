"""What the Backup & sync sheet and the window do about backups (storage/snapshot.py has the files and the rules):
back up now, restore from the cloud folder, export to / import from a file, and the one unprompted offer on a computer
with no history yet.

Nothing here blocks the window: reading, writing and checking a backup run on a worker thread and come back through a
signal. Restoring asks first, in plain words, and says which date it brings back. The sheet shows the messages."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QFileDialog, QWidget

from .. import i18n
from ..i18n import tr
from ..storage import snapshot
from ..storage.paths import data_dir
from .design import ask

FILTER = "DualHealth backup (*.zip)"


def when(ts: float) -> str:
    return i18n.fmt_datetime(ts, "d MMM yyyy, HH:mm")


def question_text(m: snapshot.Manifest) -> str:
    return tr("Bring back your history, settings and calibrations from {date}, app version {version}? What's on this "
              "computer now is kept as a safety copy.", date=when(m.created), version=m.app_version or "?")


class BackupFlow(QObject):
    message = Signal(str)  # one quiet line for the sheet
    busy = Signal(bool)
    changed = Signal()  # the backup state moved (last backup, folder): the sheet reads it again
    restored = Signal()  # the files were replaced: the window reloads what it shows
    _done = Signal(object, object)  # (callback, result|exception) back on the UI thread

    def __init__(self, window: QWidget) -> None:
        super().__init__(window)
        self.window_ = window
        self._busy = False
        self._done.connect(lambda cb, res: cb(res))

    # ------------------------------------------------------------------------------------------- plumbing
    def is_busy(self) -> bool:
        return self._busy

    def _work(self, fn: Callable[[], object], then: Callable[[object], None]) -> None:
        """`fn` on a worker thread; `then(result_or_exception)` on the UI thread."""
        self._busy = True
        self.busy.emit(True)

        def run() -> None:
            try:
                out: object = fn()
            except Exception as exc:  # noqa: BLE001 - handed to `then`, which words it
                out = exc
            self._done.emit(self._finish(then), out)

        threading.Thread(target=run, name="dualhealth-backup", daemon=True).start()

    def _finish(self, then: Callable[[object], None]) -> Callable[[object], None]:
        def cb(res: object) -> None:
            self._busy = False
            self.busy.emit(False)
            then(res)

        return cb

    # ------------------------------------------------------------------------------------------- back up now
    def back_up_now(self) -> None:
        if self._busy:
            return
        data = data_dir()
        cloud = snapshot.chosen(data)
        if cloud is None:
            self.message.emit(tr("Choose a folder first."))
            return

        def work() -> object:
            snapshot.write_cloud(data, cloud)
            snapshot.note_last(data)
            return True

        def done(res: object) -> None:
            if res is True:
                self.message.emit(tr("Backed up."))
                self.changed.emit()
            else:
                self.message.emit(tr("Couldn't reach that folder."))

        self._work(work, done)

    # ------------------------------------------------------------------------------------------- export / import
    def export_file(self) -> None:
        if self._busy:
            return
        default = str(self._default_dir() / f"DualHealth-backup-{time.strftime('%Y-%m-%d')}.zip")
        name, _f = QFileDialog.getSaveFileName(self.window_, tr("Export backup"), default, FILTER)
        if not name:
            return
        dest = Path(name if name.lower().endswith(".zip") else name + ".zip")
        data = data_dir()

        def done(res: object) -> None:
            self.message.emit(tr("Exported.") if res is True else tr("Couldn't write that file."))

        self._work(lambda: snapshot.build(data, dest) and True, done)

    def import_file(self) -> None:
        if self._busy:
            return
        name, _f = QFileDialog.getOpenFileName(self.window_, tr("Import backup"), str(self._default_dir()), FILTER)
        if name:
            self.restore_file(Path(name))

    @staticmethod
    def _default_dir() -> Path:
        home = Path.home()
        return home / "Documents" if (home / "Documents").is_dir() else home

    # ------------------------------------------------------------------------------------------- restore
    def restore_cloud(self) -> None:
        """Restore…: the newest backup in this computer's cloud folder."""
        if self._busy:
            return
        data = data_dir()
        cloud = snapshot.chosen(data)
        if cloud is None:
            self.message.emit(tr("Choose a folder first."))
            return

        def done(res: object) -> None:
            if isinstance(res, Exception):
                self.message.emit(tr("Couldn't reach that folder."))
                return
            path, downloading = res  # type: ignore[misc]
            if path is not None:
                self.restore_file(path)
            elif downloading:
                self.message.emit(tr("Your backup is still downloading from iCloud. Try again in a moment."))
            else:
                self.message.emit(tr("No backup found there yet."))

        self._work(lambda: snapshot.find_backup(cloud.folder), done)

    def restore_file(self, path: Path, title: str | None = None) -> None:
        """Check the file (on a worker thread), ask, then do it. A bad file changes nothing."""
        data = data_dir()

        def done(res: object) -> None:
            if isinstance(res, snapshot.BadBackup):
                self.message.emit(res.text)
                return
            if isinstance(res, Exception):
                self.message.emit(tr("That file isn't a DualHealth backup."))
                return
            staged: snapshot.Staged = res  # type: ignore[assignment]
            if not ask(self.window_, title or tr("Restore from backup?"), question_text(staged.manifest),
                       tr("Restore"), tr("Not now")):
                staged.cleanup()
                return
            self._apply(staged)

        self._work(lambda: snapshot.prepare(path, data), done)

    def _apply(self, staged: snapshot.Staged) -> None:
        data = data_dir()
        store = getattr(getattr(self.window_, "hub", None), "_store", None)
        if store is not None:
            store.close()  # this thread's handle; the rest is poured into the open database in place

        def work() -> object:
            return snapshot.apply(staged, data)

        def done(res: object) -> None:
            if isinstance(res, snapshot.RestoreFailed):
                self.message.emit(tr("Couldn't finish restoring. A safety copy of what was here is in the backups "
                                     "folder."))
            elif isinstance(res, Exception):
                self.message.emit(tr("Couldn't restore. Nothing was changed."))
            else:
                self.message.emit(tr("Restored from {date}.", date=when(res.manifest.created)))  # type: ignore[attr-defined]
                self.restored.emit()
            self.changed.emit()

        self._work(work, done)

    # ------------------------------------------------------------------------------------------- a new computer
    def look_for_offer(self, queue, blocked: Callable[[], bool] | None = None) -> None:
        """On a computer with no history: is there a backup from another computer in a cloud folder? Looked up on a
        worker thread; the question then waits its turn in the pop-up queue (ui/popups.py), once, never again."""
        data = data_dir()

        def found(res: object) -> None:
            if not isinstance(res, tuple):
                return

            def show() -> None:
                snapshot.mark_offered(data)  # asked once, whatever the answer
                self.restore_file(res[0], title=tr("Bring your history back?"))

            queue.offer("restore-offer", show, lambda: False, priority=2)

        self._work(lambda: snapshot.offer(data), found)
