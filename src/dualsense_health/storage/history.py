"""Local health history (SQLite, stdlib). One file in the data folder; nothing leaves the computer.

Written by whichever process holds the controller (the app window or the background tracker), at most once a
minute plus battery level changes and rare events, so it costs nothing measurable. WAL mode lets the app read history
while the tracker writes. PROJECT_NOTES §10 / §18.6 / §34.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import threading
import time
from pathlib import Path

from . import backup
from .paths import data_dir

SCHEMA_VERSION = 1  # PRAGMA user_version. Changes are ADDITIVE only (new tables/columns): never drop or rewrite data
_checked: set[str] = set()  # paths whose health was checked by this process (once, at first open)

SCHEMA = """
CREATE TABLE IF NOT EXISTS controllers(id TEXT PRIMARY KEY, product_id INTEGER, first_seen REAL, last_seen REAL);
CREATE TABLE IF NOT EXISTS sessions(id INTEGER PRIMARY KEY, controller_id TEXT, source TEXT, transport TEXT,
    started REAL, ended REAL);
CREATE TABLE IF NOT EXISTS minutes(controller_id TEXT, ts REAL, session_id INTEGER, data TEXT);
CREATE INDEX IF NOT EXISTS minutes_by_ts ON minutes(controller_id, ts);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, controller_id TEXT, ts REAL, kind TEXT, detail TEXT);
CREATE INDEX IF NOT EXISTS events_by_ts ON events(controller_id, ts);
CREATE TABLE IF NOT EXISTS battery_runs(id INTEGER PRIMARY KEY, controller_id TEXT, kind TEXT, transport TEXT,
    started REAL, ended REAL, last_seen REAL, ended_reason TEXT, start_level INTEGER, level INTEGER,
    open INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS battery_transitions(run_id INTEGER, ts REAL, from_level INTEGER, to_level INTEGER);
CREATE INDEX IF NOT EXISTS transitions_by_run ON battery_transitions(run_id);
CREATE TABLE IF NOT EXISTS alerts(controller_id TEXT, metric TEXT, day TEXT, PRIMARY KEY(controller_id, metric, day));
CREATE TABLE IF NOT EXISTS issues(controller_id TEXT, key TEXT, title TEXT, level TEXT, status TEXT, first_seen REAL,
    last_seen REAL, resolved REAL, times INTEGER DEFAULT 0, source TEXT, detail TEXT, PRIMARY KEY(controller_id, key));
CREATE TABLE IF NOT EXISTS issue_log(controller_id TEXT, key TEXT, ts REAL, what TEXT, level TEXT, source TEXT,
    text TEXT);
CREATE INDEX IF NOT EXISTS issue_log_by_key ON issue_log(controller_id, key, ts);
"""
ISSUE_KEYS = ("key", "title", "level", "status", "first_seen", "last_seen", "resolved", "times", "source", "detail")

FULL_LEVEL = 11  # a charge run's last "step": level 10 → the controller reports FULL


def _loads(text):
    """One damaged row must not hide the rest of the history."""
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return None


def _damaged(exc: Exception) -> bool:
    text = str(exc).lower()
    return any(k in text for k in ("not a database", "malformed", "failed its check", "corrupt"))


def _retry_locked(fn, seconds: float = 5.0):
    deadline = time.monotonic() + seconds
    while True:
        try:
            return fn()
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc) or time.monotonic() > deadline:
                raise
            time.sleep(0.02)


class HistoryStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or data_dir() / "history.sqlite"
        self._local = threading.local()
        self._backup_day = ""
        try:
            self._open_checked()
        except sqlite3.DatabaseError as exc:
            if not _damaged(exc):
                raise  # locked, no permission, disk full…: the file is fine, so never touch it
            self._recover()  # unreadable file: kept aside, newest backup restored, never just started over
            self._open_checked()

    def _open_checked(self) -> None:
        _retry_locked(lambda: self._db().executescript(SCHEMA))
        key = str(self.path)
        if key not in _checked:
            row = self._db().execute("PRAGMA quick_check").fetchone()
            if not row or row[0] != "ok":
                raise sqlite3.DatabaseError(f"history failed its check: {row}")
            if self._db().execute("PRAGMA user_version").fetchone()[0] < SCHEMA_VERSION:
                self._db().execute(f"PRAGMA user_version={SCHEMA_VERSION}")
            _checked.add(key)

    def _recover(self) -> None:
        self.close()
        stamp = int(time.time())
        for suffix in ("", "-wal", "-shm"):
            f = self.path.with_name(self.path.name + suffix)
            if f.exists():
                try:
                    os.replace(f, f.with_name(f"{f.name}.corrupt-{stamp}"))
                except OSError:
                    pass
        good = backup.latest(self.path.parent, self.path.name)
        if good is not None:
            shutil.copy2(good, self.path)
        _checked.discard(str(self.path))

    def backup_if_due(self, now: float | None = None) -> None:
        """Once a day, by whoever writes the history (see storage/backup.py). Never raises."""
        day = time.strftime("%Y-%m-%d", time.localtime(now or time.time()))
        if day == self._backup_day:
            return
        self._backup_day = day
        try:
            if backup.due(self.path.parent, now):
                backup.make(self._db(), self.path.parent, now)
        except (OSError, sqlite3.Error):
            self._backup_day = ""  # try again next minute

    def _db(self) -> sqlite3.Connection:
        db = getattr(self._local, "db", None)
        if db is None:
            db = sqlite3.connect(self.path, timeout=5, isolation_level=None)  # autocommit; tiny writes
            try:
                # switching a brand-new file to WAL ignores the busy timeout: the app and the tracker starting at the
                # same moment got "database is locked" here (measured: 5 of 20 tries), so retry it ourselves
                _retry_locked(lambda: db.execute("PRAGMA journal_mode=WAL"))
                db.execute("PRAGMA synchronous=FULL")  # a power cut can't take back a saved minute (one write/min)
            except sqlite3.Error:
                # a damaged file fails right here: close this handle, or Windows refuses to move the file aside
                # and the restore from a backup can't happen (found by CI on Windows, 2026-12-13)
                db.close()
                raise
            self._local.db = db
        return db

    def close(self) -> None:
        db = getattr(self._local, "db", None)
        if db is not None:
            db.close()
            self._local.db = None

    # ------------------------------------------------------------------------------------------ writes
    def touch_controller(self, cid: str, product_id: int, now: float | None = None) -> None:
        now = now or time.time()
        self._db().execute(
            "INSERT INTO controllers(id, product_id, first_seen, last_seen) VALUES(?,?,?,?) "
            "ON CONFLICT(id) DO UPDATE SET last_seen=excluded.last_seen", (cid, product_id, now, now))

    def begin_session(self, cid: str, source: str, transport: str, now: float | None = None) -> int:
        cur = self._db().execute("INSERT INTO sessions(controller_id, source, transport, started) VALUES(?,?,?,?)",
                                 (cid, source, transport, now or time.time()))
        return int(cur.lastrowid)

    def end_session(self, session_id: int, now: float | None = None) -> None:
        self._db().execute("UPDATE sessions SET ended=? WHERE id=?", (now or time.time(), session_id))

    def add_minute(self, cid: str, session_id: int, ts: float, data: dict) -> None:
        self._db().execute("INSERT INTO minutes VALUES(?,?,?,?)", (cid, ts, session_id, json.dumps(data)))
        self._db().execute("UPDATE controllers SET last_seen=? WHERE id=?", (ts, cid))
        self.backup_if_due()

    def add_event(self, cid: str, ts: float, kind: str, detail: dict) -> None:
        self._db().execute("INSERT INTO events(controller_id, ts, kind, detail) VALUES(?,?,?,?)",
                           (cid, ts, kind, json.dumps(detail)))

    # battery
    def open_run(self, cid: str) -> dict | None:
        row = self._db().execute(
            "SELECT id, kind, transport, started, last_seen, start_level, level FROM battery_runs "
            "WHERE controller_id=? AND open=1 ORDER BY id DESC LIMIT 1", (cid,)).fetchone()
        if row is None:
            return None
        keys = ("id", "kind", "transport", "started", "last_seen", "start_level", "level")
        return dict(zip(keys, row, strict=True))

    def start_run(self, cid: str, kind: str, transport: str, now: float, level: int) -> int:
        cur = self._db().execute(
            "INSERT INTO battery_runs(controller_id, kind, transport, started, last_seen, start_level, level) "
            "VALUES(?,?,?,?,?,?,?)", (cid, kind, transport, now, now, level, level))
        return int(cur.lastrowid)

    def run_seen(self, run_id: int, now: float, level: int) -> None:
        self._db().execute("UPDATE battery_runs SET last_seen=?, level=? WHERE id=?", (now, level, run_id))

    def end_run(self, run_id: int, ended: float, reason: str) -> None:
        self._db().execute("UPDATE battery_runs SET ended=?, ended_reason=?, open=0 WHERE id=?",
                           (ended, reason, run_id))

    def add_transition(self, run_id: int, ts: float, from_level: int, to_level: int) -> None:
        self._db().execute("INSERT INTO battery_transitions VALUES(?,?,?,?)", (run_id, ts, from_level, to_level))

    def alert_once_per_day(self, cid: str, metric: str, now: float | None = None) -> bool:
        """True the first time per controller+metric+day (and records it). Never spam (§7.3)."""
        day = time.strftime("%Y-%m-%d", time.localtime(now or time.time()))
        cur = self._db().execute("INSERT OR IGNORE INTO alerts VALUES(?,?,?)", (cid, metric, day))
        return cur.rowcount == 1

    # known issues (health/issues.py): one row per issue per controller, plus its dated log
    def issue(self, cid: str, key: str) -> dict | None:
        row = self._db().execute(f"SELECT {', '.join(ISSUE_KEYS)} FROM issues WHERE controller_id=? AND key=?",  # noqa: S608
                                 (cid, key)).fetchone()
        return dict(zip(ISSUE_KEYS, row, strict=True)) if row else None

    def save_issue(self, cid: str, issue: dict) -> None:
        cols = ", ".join(ISSUE_KEYS)
        self._db().execute(f"INSERT OR REPLACE INTO issues(controller_id, {cols}) VALUES(?{',?' * len(ISSUE_KEYS)})",  # noqa: S608
                           (cid, *(issue.get(k) for k in ISSUE_KEYS)))

    def add_issue_log(self, cid: str, key: str, ts: float, what: str, level: str, source: str, text: str) -> None:
        self._db().execute("INSERT INTO issue_log VALUES(?,?,?,?,?,?,?)", (cid, key, ts, what, level, source, text))

    def issues(self, cid: str) -> list[dict]:
        rows = self._db().execute(f"SELECT {', '.join(ISSUE_KEYS)} FROM issues WHERE controller_id=?",  # noqa: S608
                                  (cid,)).fetchall()
        return [dict(zip(ISSUE_KEYS, r, strict=True)) for r in rows]

    def issue_log(self, cid: str, key: str | None = None) -> list[dict]:
        sql = "SELECT key, ts, what, level, source, text FROM issue_log WHERE controller_id=?"
        args: tuple = (cid,)
        if key is not None:
            sql, args = sql + " AND key=?", (cid, key)
        rows = self._db().execute(sql + " ORDER BY ts, rowid", args).fetchall()
        return [dict(zip(("key", "ts", "what", "level", "source", "text"), r, strict=True)) for r in rows]

    def delete_all(self) -> None:
        db = self._db()
        for table in ("controllers", "sessions", "minutes", "events", "battery_runs", "battery_transitions",
                      "alerts", "issues", "issue_log"):
            db.execute(f"DELETE FROM {table}")  # noqa: S608 - fixed table names
        db.execute("VACUUM")
        backup.drop_history(self.path.parent)  # a deleted history must not live on in a backup

    # ------------------------------------------------------------------------------------------ reads
    def controllers(self) -> list[dict]:
        rows = self._db().execute(
            "SELECT id, product_id, first_seen, last_seen FROM controllers ORDER BY last_seen DESC").fetchall()
        return [dict(zip(("id", "product_id", "first_seen", "last_seen"), r, strict=True)) for r in rows]

    def minutes(self, cid: str, since: float = 0.0, until: float | None = None) -> list[tuple[float, dict]]:
        rows = self._db().execute("SELECT ts, data FROM minutes WHERE controller_id=? AND ts>=? AND ts<? ORDER BY ts",
                                  (cid, since, until or 1e12)).fetchall()
        return [(ts, data) for ts, d in rows if (data := _loads(d)) is not None]

    def events(self, cid: str, since: float = 0.0, kinds: tuple[str, ...] | None = None) -> list[dict]:
        rows = self._db().execute("SELECT ts, kind, detail FROM events WHERE controller_id=? AND ts>=? ORDER BY ts",
                                  (cid, since)).fetchall()
        out = [{"ts": ts, "kind": k, **data} for ts, k, d in rows if isinstance(data := _loads(d), dict)]
        return [e for e in out if kinds is None or e["kind"] in kinds]

    def runs(self, cid: str, kind: str, limit: int = 30) -> list[dict]:
        keys = ("id", "kind", "transport", "started", "ended", "last_seen", "ended_reason", "start_level", "level",
                "open")
        rows = self._db().execute(
            f"SELECT {', '.join(keys)} FROM battery_runs WHERE controller_id=? AND kind=? "  # noqa: S608
            "ORDER BY started DESC LIMIT ?", (cid, kind, limit)).fetchall()
        runs = [dict(zip(keys, r, strict=True)) for r in rows]
        for run in runs:
            run["transitions"] = self._db().execute(
                "SELECT ts, from_level, to_level FROM battery_transitions WHERE run_id=? ORDER BY ts",
                (run["id"],)).fetchall()
        return runs
