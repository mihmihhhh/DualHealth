"""Daily backups of everything the app remembers, so nothing ever "goes back" (owner, 2026-12-13).

    <data folder>/backups/YYYY-MM-DD/   history.sqlite + controllers.json, calibration_*.json, settings.json, …

- Made at most once a day by whichever process writes the history (the app window or the background tracker), with
  SQLite's online backup API: a consistent copy even while the other process reads or writes.
- Kept: the newest 7 days, plus the first backup of each of the last 12 months (≈ 19 folders; the history is small).
- Used automatically: a history database that can't be opened is moved aside (never deleted) and the newest backup
  is restored; a settings/controllers file that is damaged and has no usable `.bak` falls back to its newest backup.
- Optional (Settings ▸ Backup & sync, off by default): the same moment also writes one snapshot zip to the person's own
  iCloud Drive / OneDrive folder (storage/snapshot.py), on a worker thread, never raising.
- "Delete history" also deletes the history copies here: a deleted history must not live on in a backup.
"""

from __future__ import annotations

import os
import shutil
import sqlite3
import time
from pathlib import Path

KEEP_DAYS = 7
KEEP_MONTHS = 12
JSON_FILES = ("controllers.json", "calibration_values.json", "calibration_history.json",
              "calibration_values_snapshots.json", "settings.json", "notices.json")


def root(data: Path) -> Path:
    return data / "backups"


def folders(data: Path) -> list[Path]:
    """Backup folders, newest first."""
    r = root(data)
    if not r.is_dir():
        return []
    return sorted((p for p in r.iterdir() if p.is_dir() and len(p.name) == 10 and p.name[4] == "-"), reverse=True)


def latest(data: Path, name: str) -> Path | None:
    for f in folders(data):
        if (f / name).is_file():
            return f / name
    return None


def due(data: Path, now: float | None = None) -> bool:
    today = time.strftime("%Y-%m-%d", time.localtime(now or time.time()))
    return not (root(data) / today / "history.sqlite").is_file()


def make(db: sqlite3.Connection, data: Path, now: float | None = None) -> Path:
    """Today's backup (replaces an earlier one from today). Returns the folder."""
    today = time.strftime("%Y-%m-%d", time.localtime(now or time.time()))
    folder = root(data) / today
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / f"history.sqlite.{os.getpid()}.tmp"
    out = sqlite3.connect(tmp)
    try:
        db.backup(out)
    finally:
        out.close()
    os.replace(tmp, folder / "history.sqlite")
    for name in JSON_FILES:
        src = data / name
        if src.is_file():
            try:
                shutil.copy2(src, folder / name)
            except OSError:
                pass
    prune(data)
    from . import snapshot

    snapshot.after_daily_backup(data)  # off by default; on: a copy in the person's own cloud folder, on a worker thread
    return folder


def prune(data: Path) -> None:
    keep: set[Path] = set(folders(data)[:KEEP_DAYS])
    months: dict[str, Path] = {}
    for f in folders(data):  # newest first: the last one seen per month is that month's first backup
        months[f.name[:7]] = f
    keep.update(sorted(months.values(), reverse=True)[:KEEP_MONTHS])
    for f in folders(data):
        if f not in keep:
            shutil.rmtree(f, ignore_errors=True)


def drop_history(data: Path) -> None:
    """After "Delete history": remove the history copies (settings and registrations stay backed up)."""
    for f in folders(data):
        try:
            (f / "history.sqlite").unlink(missing_ok=True)
        except OSError:
            pass
