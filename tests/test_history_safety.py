"""Once installed, the app never "goes back": history and registrations survive damage, power cuts and updates
(owner, 2026-12-13). Daily backups, automatic restore, durable writes, one identity per controller."""

from __future__ import annotations

import json
import sqlite3
import time

import pytest

from dualsense_health.storage import backup, history, jsonfile

DAY = 86400.0
T0 = time.mktime((2026, 12, 13, 12, 0, 0, 0, 0, -1))


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    history._checked.clear()
    return tmp_path


def _store(data):
    return history.HistoryStore(data / "history.sqlite")


def _minutes(path) -> int:
    db = sqlite3.connect(path)
    try:
        return db.execute("SELECT count(*) FROM minutes").fetchone()[0]
    finally:
        db.close()


def test_writes_are_durable(data):
    s = _store(data)
    assert s._db().execute("PRAGMA synchronous").fetchone()[0] == 2  # FULL
    assert s._db().execute("PRAGMA user_version").fetchone()[0] == history.SCHEMA_VERSION


def test_a_backup_is_made_once_a_day_with_the_other_files(data, monkeypatch):
    (data / "controllers.json").write_text('{"AA": {"nickname": "mine"}}')
    s = _store(data)
    monkeypatch.setattr(history.time, "time", lambda: T0)
    s.add_minute("AA", 1, T0, {"reports": 1})
    folder = data / "backups" / "2026-12-13"
    assert _minutes(folder / "history.sqlite") == 1
    assert json.loads((folder / "controllers.json").read_text())["AA"]["nickname"] == "mine"
    s.add_minute("AA", 1, T0 + 60, {"reports": 1})
    assert _minutes(folder / "history.sqlite") == 1  # not again the same day
    monkeypatch.setattr(history.time, "time", lambda: T0 + DAY)
    s.add_minute("AA", 1, T0 + DAY, {"reports": 1})
    assert _minutes(data / "backups" / "2026-12-14" / "history.sqlite") == 3


def test_pruning_keeps_a_week_and_one_per_month(data):
    for i in range(60):
        day = time.strftime("%Y-%m-%d", time.localtime(T0 - i * DAY))
        (data / "backups" / day).mkdir(parents=True)
    backup.prune(data)
    names = [f.name for f in backup.folders(data)]
    assert names[:7] == [time.strftime("%Y-%m-%d", time.localtime(T0 - i * DAY)) for i in range(7)]
    assert "2026-11-01" in names and "2026-10-15" in names  # first of each month seen (Oct starts at the 15th here)
    assert "2026-12-01" in names and len(names) == 7 + 3


def test_a_damaged_history_is_restored_from_the_newest_backup(data, monkeypatch):
    s = _store(data)
    monkeypatch.setattr(history.time, "time", lambda: T0)
    for i in range(5):
        s.add_minute("AA", 1, T0 + i * 60, {"reports": i})
    s.close()
    history._checked.clear()  # a new process
    for f in data.glob("history.sqlite*"):
        f.write_bytes(b"\x00garbage" * 100)
    s2 = _store(data)
    assert s2._db().execute("SELECT count(*) FROM minutes").fetchone()[0] == 1  # the backup made at minute one
    assert list(data.glob("history.sqlite.corrupt-*")), "the damaged file is kept, never deleted"


def test_a_damaged_history_without_backup_still_opens(data):
    (data / "history.sqlite").write_bytes(b"not a database at all" * 50)
    s = _store(data)
    assert s._db().execute("SELECT count(*) FROM minutes").fetchone()[0] == 0
    assert list(data.glob("history.sqlite.corrupt-*"))


def test_only_real_damage_moves_the_file():
    assert history._damaged(sqlite3.DatabaseError("file is not a database"))
    assert history._damaged(sqlite3.DatabaseError("database disk image is malformed"))
    assert not history._damaged(sqlite3.OperationalError("database is locked"))
    assert not history._damaged(sqlite3.OperationalError("unable to open database file"))
    assert not history._damaged(sqlite3.OperationalError("disk I/O error"))


def test_delete_history_also_deletes_its_backups(data, monkeypatch):
    s = _store(data)
    monkeypatch.setattr(history.time, "time", lambda: T0)
    (data / "settings.json").write_text("{}")
    s.add_minute("AA", 1, T0, {"reports": 1})
    s.delete_all()
    folder = data / "backups" / "2026-12-13"
    assert not (folder / "history.sqlite").exists() and (folder / "settings.json").exists()


def test_registration_survives_even_when_file_and_copy_are_damaged(data):
    from dualsense_health.storage import registry

    registry.save("AA", registry.Registration(model_code="CFI-ZCT1W", registered=1.0, nickname="mine"))
    folder = data / "backups" / "2026-12-13"
    folder.mkdir(parents=True)
    (folder / "controllers.json").write_text((data / "controllers.json").read_text())
    (data / "controllers.json").write_text("{torn")
    (data / "controllers.json.bak").write_text("{torn too")
    reg = registry.get("AA")
    assert reg is not None and reg.nickname == "mine" and not registry.needs_asking("AA")


def test_jsonfile_prefers_the_newest_daily_backup(data):
    for day, v in (("2026-12-11", 1), ("2026-12-12", 2)):
        (data / "backups" / day).mkdir(parents=True)
        (data / "backups" / day / "x.json").write_text(json.dumps({"v": v}))
    assert jsonfile.read_dict(data / "x.json") == {"v": 2}


def test_tracker_never_files_history_under_a_made_up_id():
    from dualsense_health.monitor.tracker import Tracker

    class NoAnswer:
        def get_feature_report(self, *_a):
            raise OSError("no")

    assert Tracker._identify(NoAnswer(), {"serial_number": ""}) is None
    assert Tracker._identify(NoAnswer(), {"serial_number": "a1-b2-c3-d4-e5-f6"}) == "A1:B2:C3:D4:E5:F6"
