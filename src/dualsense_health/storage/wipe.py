"""Delete everything DualHealth remembers, from inside the running app (§84). "Delete history" keeps calibration
snapshots, controller names and settings on purpose; this is the privacy option that keeps nothing. The button and
its confirmation are the Mac UI session's (Settings ▸ Your data), with the confirmation saying what is lost:
the history, every controller's name and purchase date, the saved calibrations that Restore uses, settings, logs and
all backups.

What it does, in order:
1. Turns background tracking off (stops the tracker, removes the login entry): it would write again a second later.
2. Empties the history database in place (the app holds it open) and drops its copies in the backups.
3. Deletes every other file and folder in the data folder: controllers.json, calibration files, notices, settings,
   logs, backups, the music cache, damaged-file leftovers. Files still open by this process (the history database,
   today's log) are emptied or skipped, never left with old content.
It never touches the controller: a calibration kept on the controller stays on the controller.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from pathlib import Path

from ..i18n import tr

KEEP_OPEN = ("history.sqlite", "history.sqlite-wal", "history.sqlite-shm", "app.lock", "app-window.lock")


@dataclass
class WipeResult:
    removed: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)

    @property
    def complete(self) -> bool:
        return not self.failed


def everything(store=None) -> WipeResult:
    """Delete it all. Pass the app's HistoryStore if it has one open. Never raises."""
    from ..monitor import control
    from .history import HistoryStore
    from .paths import data_dir

    res = WipeResult()
    try:
        control.stop(everything=True)
        res.removed.append(tr("background tracking (and its start-at-login entry)"))
    except Exception:  # noqa: BLE001
        res.failed.append(tr("background tracking could not be stopped"))
    own = store is None
    try:
        s = store or HistoryStore()
        try:
            s.delete_all()
            res.removed.append(tr("history"))
        finally:
            if own:
                s.close()
    except Exception:  # noqa: BLE001
        res.failed.append(tr("history"))
    d = data_dir()
    from .. import applog

    applog.close()  # our own log files: Windows can't delete an open file
    for p in sorted(d.iterdir()):
        if p.name in KEEP_OPEN:
            continue  # in use by this app (emptied above, or a lock); nothing personal in a lock file
        try:
            shutil.rmtree(p) if p.is_dir() else p.unlink()
            res.removed.append(p.name)
        except OSError:
            res.failed.append(p.name)
    try:
        applog.setup(applog._state.get("role") or "app")  # carry on logging errors for the rest of this run
    except Exception:  # noqa: BLE001
        pass
    return res


def leftover(data: Path | None = None) -> list[str]:
    """What is still in the data folder (tests and a final check)."""
    from .paths import data_dir

    d = data or data_dir()
    return sorted(p.name for p in d.iterdir() if p.name not in KEEP_OPEN)


__all__ = ["WipeResult", "everything", "leftover"]
