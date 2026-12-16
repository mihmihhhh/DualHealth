"""Back up to iCloud Drive / OneDrive, restore on another computer, Export / Import (issue #2, v0.1.4;
storage/snapshot.py). Everything here uses scratch folders: the "cloud folder" is a temp dir and nothing ever touches
the owner's real data folder, iCloud Drive or OneDrive."""

from __future__ import annotations

import json
import sqlite3
import time
import zipfile
from pathlib import Path

import pytest

from dualsense_health.storage import snapshot
from dualsense_health.storage.history import HistoryStore

A = "AA:AA:AA:AA:AA:AA"


@pytest.fixture
def home(tmp_path):
    h = tmp_path / "home"
    h.mkdir()
    return h


@pytest.fixture
def two(tmp_path):
    """Two data folders (computer 1 and computer 2) and no real tracker."""
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    return a, b


class FakeControl:
    """Stands in for monitor/control: records what a restore does to the tracker."""

    def __init__(self, running=False):
        self.running, self.calls = running, []

    def running_pid(self):
        return 4242 if self.running else None

    def halt(self):
        self.calls.append("halt")
        self.running = False

    def start(self):
        self.calls.append("start")

    def start_for_translator(self):
        self.calls.append("start_for_translator")


def fill(d: Path, minutes=3, language="de"):
    s = HistoryStore(d / "history.sqlite")
    s.touch_controller(A, 0x0CE6, 1.0)
    sid = s.begin_session(A, "app", "usb", 1.0)
    for i in range(minutes):
        s.add_minute(A, sid, 60.0 * (i + 1), {"reports": 15000 + i})
    s.add_event(A, 5.0, "knock", {"g": 3})
    s.close()
    (d / "settings.json").write_text(json.dumps({"language": language, "sounds": False, "music": False}))
    (d / "controllers.json").write_text(json.dumps({A: {"name": "Mine"}}))
    (d / "calibration_values.json").write_text(json.dumps({A: {"left": [1, 2]}}))
    (d / "calibration_history.json").write_text(json.dumps({A: [{"kind": "centre"}]}))
    (d / "notices.json").write_text(json.dumps({"x": 1}))


def rows(d: Path):
    db = sqlite3.connect(d / "history.sqlite")
    try:
        return {t: db.execute(f"SELECT * FROM {t} ORDER BY 1, 2").fetchall()  # noqa: S608
                for t in ("controllers", "sessions", "minutes", "events")}
    finally:
        db.close()


# ------------------------------------------------------------------------------------------------ the snapshot
def test_the_snapshot_holds_history_settings_calibrations_and_a_manifest(two, tmp_path):
    a, _b = two
    fill(a)
    (a / "logs").mkdir()
    (a / "logs" / "app.log").write_text("x")
    (a / "cache").mkdir()
    (a / "models").mkdir()
    (a / "models" / "big.glb").write_bytes(b"0")
    (a / "backups").mkdir(exist_ok=True)
    (a / "tracker.pid").write_text("1")
    (a / "app.lock").write_text("1")
    (a / "settings.json.bak").write_text("{}")
    (a / "settings.json.corrupt-1").write_text("old")
    out = snapshot.build(a, tmp_path / "cloud" / "DualHealth" / snapshot.ZIP_NAME, now=1_700_000_000)
    with zipfile.ZipFile(out) as z:
        names = set(z.namelist())
        m = json.loads(z.read("manifest.json"))
    assert names == {"manifest.json", "history.sqlite", "settings.json", "controllers.json", "calibration_values.json",
                     "calibration_history.json", "notices.json"}
    assert m["format"] == 1 and m["app"] == "DualHealth" and m["created_at"].startswith("2023-11-14T22:13")
    assert m["created_at"].endswith("+00:00") and m["os"] and m["edition"] in ("full", "lite")
    assert set(m) == {"app", "format", "app_version", "edition", "created_at", "os", "install_id"}  # no name, no host
    assert m["install_id"] == snapshot.install_id(a) and len(m["install_id"]) >= 16
    import socket

    assert socket.gethostname().lower() not in json.dumps(m).lower()


def test_the_install_id_is_made_once_and_is_not_in_the_snapshot(two):
    a, _b = two
    first = snapshot.install_id(a)
    assert snapshot.install_id(a) == first
    assert "install_id" not in {p.name for p in snapshot.user_files(a)}


def test_the_snapshot_is_written_atomically_beside_its_final_name(two, tmp_path, monkeypatch):
    a, _b = two
    fill(a)
    dest = tmp_path / "cloud" / snapshot.ZIP_NAME
    seen = []
    real = snapshot.os.replace

    def spy(src, dst):
        seen.append((Path(src).name, Path(dst).name, Path(src).parent == Path(dst).parent, Path(src).is_file()))
        return real(src, dst)

    monkeypatch.setattr(snapshot.os, "replace", spy)
    snapshot.build(a, dest)
    assert seen == [(snapshot.ZIP_NAME + ".tmp", snapshot.ZIP_NAME, True, True)]
    assert dest.is_file() and not list(dest.parent.glob("*.tmp"))


def test_a_failed_write_leaves_the_old_snapshot_untouched_and_no_tmp(two, tmp_path, monkeypatch):
    a, _b = two
    fill(a)
    dest = tmp_path / "cloud" / snapshot.ZIP_NAME
    snapshot.build(a, dest, now=1.0)
    before = dest.read_bytes()
    monkeypatch.setattr(snapshot.os, "replace", lambda *_: (_ for _ in ()).throw(OSError("disk full")))
    with pytest.raises(OSError):
        snapshot.build(a, dest, now=2.0)
    assert dest.read_bytes() == before and not list(dest.parent.glob("*.tmp"))


def test_the_live_history_is_never_the_file_that_goes_to_the_cloud(two, tmp_path):
    a, _b = two
    fill(a)
    out = snapshot.build(a, tmp_path / "c" / snapshot.ZIP_NAME)
    with zipfile.ZipFile(out) as z:
        z.extract("history.sqlite", tmp_path / "x")
    assert (tmp_path / "x" / "history.sqlite") != (a / "history.sqlite")
    assert rows(tmp_path / "x") == rows(a)


# ------------------------------------------------------------------------------------------------ restore
def test_round_trip_data_a_to_a_fresh_folder_keeps_every_row_and_setting(two, tmp_path):
    a, b = two
    fill(a)
    z = snapshot.build(a, tmp_path / "cloud" / snapshot.ZIP_NAME)
    staged = snapshot.prepare(z, b)
    res = snapshot.apply(staged, b, FakeControl())
    assert rows(b) == rows(a)
    for name in ("settings.json", "controllers.json", "calibration_values.json", "calibration_history.json",
                 "notices.json"):
        assert json.loads((b / name).read_text()) == json.loads((a / name).read_text()), name
    assert res.manifest.install_id == snapshot.install_id(a) != snapshot.install_id(b)
    assert not [p for p in b.iterdir() if p.name.startswith(".restore-")]  # the scratch folder is gone


def test_restore_into_a_computer_with_data_makes_a_safety_copy_first(two, tmp_path):
    a, b = two
    fill(a, minutes=5)
    fill(b, minutes=1, language="fr")
    mine = rows(b)
    z = snapshot.build(a, tmp_path / "cloud" / snapshot.ZIP_NAME)
    res = snapshot.apply(snapshot.prepare(z, b), b, FakeControl())
    assert rows(b) == rows(a) and len(rows(b)["minutes"]) == 5
    assert res.safety is not None and res.safety.is_file() and res.safety.parent == b / "backups" / "safety"
    # the safety copy is a backup of the same kind: Import can bring it back
    snapshot.apply(snapshot.prepare(res.safety, b), b, FakeControl())
    assert rows(b) == mine
    assert json.loads((b / "settings.json").read_text())["language"] == "fr"


def test_only_the_last_three_safety_copies_are_kept(two, tmp_path, monkeypatch):
    a, b = two
    fill(a)
    fill(b)
    n = iter(range(100))
    monkeypatch.setattr(snapshot, "_stamp", lambda: f"20261216-1200{next(n):02d}")
    z = snapshot.build(a, tmp_path / "c" / snapshot.ZIP_NAME)
    for _ in range(5):
        snapshot.apply(snapshot.prepare(z, b), b, FakeControl())
    assert len(list((b / "backups" / "safety").glob("*.zip"))) == snapshot.SAFETY_KEEP


def test_settings_that_belong_to_this_computer_stay(two, tmp_path):
    a, b = two
    fill(a)
    (a / "settings.json").write_text(json.dumps({"language": "de", "cloud_backup": True,
                                                 "cloud_backup_folder": "/Users/someone-else/iCloud",
                                                 "background_tracking": True, "update_notice": True}))
    fill(b)
    (b / "settings.json").write_text(json.dumps({"language": "fr", "cloud_backup": False,
                                                 "background_tracking": False}))
    snapshot.apply(snapshot.prepare(snapshot.build(a, tmp_path / "c" / snapshot.ZIP_NAME), b), b, FakeControl())
    s = json.loads((b / "settings.json").read_text())
    assert s["language"] == "de"  # a preference comes along
    assert s["cloud_backup"] is False and s["background_tracking"] is False
    assert "cloud_backup_folder" not in s and "update_notice" not in s  # another computer's path never lands here


def test_the_tracker_is_stopped_before_anything_is_replaced_and_started_again_if_it_was_on(two, tmp_path, monkeypatch):
    a, b = two
    fill(a)
    fill(b, minutes=1)
    (b / "settings.json").write_text(json.dumps({"background_tracking": True}))
    z = snapshot.build(a, tmp_path / "c" / snapshot.ZIP_NAME)
    ctl = FakeControl(running=True)
    order = []
    real = snapshot._pour_history

    def pour(*args):
        order.append(list(ctl.calls))  # what had happened to the tracker when the history was replaced
        return real(*args)

    monkeypatch.setattr(snapshot, "_pour_history", pour)
    snapshot.apply(snapshot.prepare(z, b), b, ctl)
    assert order == [["halt"]]  # stopped first
    assert ctl.calls == ["halt", "start"]  # and on again after: it was on


def test_a_tracker_that_only_keeps_the_translator_going_comes_back_as_that(two, tmp_path):
    a, b = two
    fill(a)
    fill(b)
    ctl = FakeControl(running=True)
    snapshot.apply(snapshot.prepare(snapshot.build(a, tmp_path / "c" / snapshot.ZIP_NAME), b), b, ctl)
    assert ctl.calls == ["halt", "start_for_translator"]


def test_a_tracker_that_was_off_stays_off(two, tmp_path):
    a, b = two
    fill(a)
    fill(b)
    ctl = FakeControl(running=False)
    snapshot.apply(snapshot.prepare(snapshot.build(a, tmp_path / "c" / snapshot.ZIP_NAME), b), b, ctl)
    assert "start" not in ctl.calls and "start_for_translator" not in ctl.calls


def test_the_open_history_connection_sees_the_restored_rows(two, tmp_path):
    """The app holds the database open: the restore pours into it in place, it does not swap the file under it."""
    a, b = two
    fill(a, minutes=4)
    fill(b, minutes=1)
    live = HistoryStore(b / "history.sqlite")
    assert len(live.minutes(A)) == 1
    snapshot.apply(snapshot.prepare(snapshot.build(a, tmp_path / "c" / snapshot.ZIP_NAME), b), b, FakeControl())
    assert len(live.minutes(A)) == 4  # the same handle, now showing the restored history
    live.add_minute(A, 1, 9999.0, {"reports": 1})  # and it still writes
    assert len(live.minutes(A)) == 5
    live.close()


# ------------------------------------------------------------------------------------------------ bad files
def evil_zip(path: Path, entries: dict[str, bytes | str], manifest: dict | None = ...) -> Path:
    with zipfile.ZipFile(path, "w") as z:
        if manifest is ...:
            manifest = {"app": "DualHealth", "format": 1, "app_version": "0.1.4", "edition": "full",
                        "created_at": "2026-12-16T10:00:00+00:00", "os": "macOS", "install_id": "x" * 32}
        if manifest is not None:
            z.writestr("manifest.json", json.dumps(manifest))
        for name, data in entries.items():
            z.writestr(name, data)
    return path


def snapshot_of(d: Path):
    return {p.name: p.read_bytes() for p in sorted(d.iterdir()) if p.is_file() and p.name != "install_id"} | {
        "rows": json.dumps(rows(d), default=str).encode() if (d / "history.sqlite").exists() else b""}


def good_history(d: Path) -> bytes:
    f = d / "good.sqlite"
    s = HistoryStore(f)
    s.touch_controller(A, 1, 1.0)
    s.close()
    return f.read_bytes()


def test_zip_slip_is_refused_and_nothing_changes(two, tmp_path):
    a, b = two
    fill(b)
    before = snapshot_of(b)
    hist = good_history(tmp_path)
    for bad in ("../evil.json", "..\\evil.json", "/etc/evil.json", "sub/evil.json", "C:evil.json", ".hidden", ".."):
        z = evil_zip(tmp_path / "slip.zip", {"history.sqlite": hist, bad: "{}"})
        with pytest.raises(snapshot.BadBackup) as e:
            snapshot.prepare(z, b)
        assert e.value.text == "That file isn't a DualHealth backup."
    assert snapshot_of(b) == before and not (tmp_path / "evil.json").exists()
    assert not [p for p in b.iterdir() if p.name.startswith(".restore-")]


def test_a_symlink_entry_is_refused(two, tmp_path):
    _a, b = two
    z = tmp_path / "link.zip"
    evil_zip(z, {"history.sqlite": good_history(tmp_path)})
    with zipfile.ZipFile(z, "a") as zf:
        info = zipfile.ZipInfo("settings.json")
        info.external_attr = (0o120777 << 16)
        zf.writestr(info, "/etc/passwd")
    with pytest.raises(snapshot.BadBackup):
        snapshot.prepare(z, b)


def test_a_corrupt_history_is_refused_and_nothing_changes(two, tmp_path):
    a, b = two
    fill(a)
    fill(b)
    before = snapshot_of(b)
    raw = bytearray((a / "history.sqlite").read_bytes())
    for cut in (b"not a database at all", bytes(raw[:2000]), bytes(raw[:4096] + b"\xff" * 20000)):
        z = evil_zip(tmp_path / "bad.zip", {"history.sqlite": cut, "settings.json": "{}"})
        with pytest.raises(snapshot.BadBackup):
            snapshot.prepare(z, b)
    assert snapshot_of(b) == before


def test_a_sqlite_that_is_not_ours_is_refused(two, tmp_path):
    _a, b = two
    other = tmp_path / "other.sqlite"
    db = sqlite3.connect(other)
    db.execute("CREATE TABLE secrets(x)")
    db.commit()
    db.close()
    with pytest.raises(snapshot.BadBackup):
        snapshot.prepare(evil_zip(tmp_path / "o.zip", {"history.sqlite": other.read_bytes()}), b)


def test_a_missing_manifest_and_a_wrong_one_are_refused(two, tmp_path):
    _a, b = two
    hist = good_history(tmp_path)
    for manifest in (None, {"app": "Other", "format": 1}, {"app": "DualHealth"}, {"app": "DualHealth", "format": "x"}):
        with pytest.raises(snapshot.BadBackup) as e:
            snapshot.prepare(evil_zip(tmp_path / "m.zip", {"history.sqlite": hist}, manifest), b)
        assert e.value.text == "That file isn't a DualHealth backup."


def test_a_newer_format_says_to_update_the_app(two, tmp_path):
    _a, b = two
    z = evil_zip(tmp_path / "n.zip", {"history.sqlite": good_history(tmp_path)},
                 {"app": "DualHealth", "format": snapshot.FORMAT + 1})
    with pytest.raises(snapshot.BadBackup) as e:
        snapshot.prepare(z, b)
    assert "newer" in e.value.text


def test_not_a_zip_at_all_and_a_zip_without_history_are_refused(two, tmp_path):
    _a, b = two
    junk = tmp_path / "junk.zip"
    junk.write_bytes(b"PK\x03\x04 nope")
    for z in (junk, tmp_path / "missing.zip", evil_zip(tmp_path / "nohist.zip", {"settings.json": "{}"})):
        with pytest.raises(snapshot.BadBackup):
            snapshot.prepare(z, b)
    with pytest.raises(snapshot.BadBackup):
        snapshot.inspect(junk)


def test_a_damaged_json_file_inside_is_refused(two, tmp_path):
    _a, b = two
    z = evil_zip(tmp_path / "j.zip", {"history.sqlite": good_history(tmp_path), "settings.json": "{not json"})
    with pytest.raises(snapshot.BadBackup):
        snapshot.prepare(z, b)


def test_a_failure_before_the_safety_copy_changes_nothing(two, tmp_path, monkeypatch):
    a, b = two
    fill(a)
    fill(b)
    z = snapshot.build(a, tmp_path / "c" / snapshot.ZIP_NAME)
    before = snapshot_of(b)
    staged = snapshot.prepare(z, b)
    monkeypatch.setattr(snapshot, "safety_copy", lambda d: (_ for _ in ()).throw(OSError("no room")))
    ctl = FakeControl(running=True)
    with pytest.raises(OSError):
        snapshot.apply(staged, b, ctl)
    assert ctl.calls == [] and snapshot_of(b) == before and not staged.folder.exists()


def test_a_failure_in_the_middle_is_named_and_the_safety_copy_is_there(two, tmp_path, monkeypatch):
    a, b = two
    fill(a)
    fill(b)
    z = snapshot.build(a, tmp_path / "c" / snapshot.ZIP_NAME)
    monkeypatch.setattr(snapshot, "_pour_history", lambda *_: (_ for _ in ()).throw(sqlite3.OperationalError("locked")))
    ctl = FakeControl(running=True)
    with pytest.raises(snapshot.RestoreFailed):
        snapshot.apply(snapshot.prepare(z, b), b, ctl)
    assert list((b / "backups" / "safety").glob("*.zip")) and ctl.calls == ["halt", "start_for_translator"]


# ------------------------------------------------------------------------------------------------ the cloud folder
def test_detection_mac_finds_icloud_drive_and_onedrive(home):
    icloud = home / "Library" / "Mobile Documents" / "com~apple~CloudDocs"
    one = home / "Library" / "CloudStorage" / "OneDrive-Personal"
    assert snapshot.detect(home, {}, "darwin") == []
    icloud.mkdir(parents=True)
    one.mkdir(parents=True)
    got = snapshot.detect(home, {}, "darwin")
    assert [(c.kind, c.root) for c in got] == [("icloud", icloud), ("onedrive", one)]
    assert got[0].folder == icloud / "DualHealth"


def test_detection_windows_with_faked_environment(home, tmp_path):
    one, work, icloud = tmp_path / "OneDrive", tmp_path / "OneDrive - Work", home / "iCloudDrive"
    for d in (one, work, icloud):
        d.mkdir()
    env = {"OneDrive": str(one), "OneDriveConsumer": str(one), "OneDriveCommercial": str(work),
           "USERPROFILE": str(home)}
    got = snapshot.detect(home, env, "win32")
    assert [(c.kind, c.root) for c in got] == [("onedrive", one), ("onedrive", work), ("icloud", icloud)]  # no dupes
    assert snapshot.detect(home, {"USERPROFILE": str(home)}, "win32") == [snapshot.Cloud("icloud", icloud)]
    bare = tmp_path / "bare"
    bare.mkdir()
    assert snapshot.detect(bare, {"OneDrive": str(tmp_path / "gone")}, "win32") == []  # set, but not there
    assert snapshot.detect(home, env, "linux") == []


def test_detection_uses_the_scratch_home_the_tests_set(monkeypatch, tmp_path):
    """DSH_CLOUD_HOME stands in for the home folder: nothing in the owner's real home is ever looked at."""
    monkeypatch.setenv("DSH_CLOUD_HOME", str(tmp_path))
    d = tmp_path / "Library" / "Mobile Documents" / "com~apple~CloudDocs"
    d.mkdir(parents=True)
    assert snapshot.cloud_home() == tmp_path
    assert snapshot.detect(env={}, system="darwin") == [snapshot.Cloud("icloud", d)]


def test_a_chosen_folder_gets_a_dualhealth_folder_inside_unless_it_is_one(tmp_path):
    r = tmp_path / "Dropbox"
    r.mkdir()
    assert snapshot.Cloud("folder", r).folder == r / "DualHealth"
    assert snapshot.Cloud("folder", tmp_path / "DualHealth").folder == tmp_path / "DualHealth"


def test_the_chosen_folder_beats_detection(two, home):
    a, _b = two
    (home / "Library" / "Mobile Documents" / "com~apple~CloudDocs").mkdir(parents=True)
    assert snapshot.chosen(a, home, {}, "darwin").kind == "icloud"
    mine = home / "Mine"
    mine.mkdir()
    (a / "settings.json").write_text(json.dumps({"cloud_backup_folder": str(mine)}))
    c = snapshot.chosen(a, home, {}, "darwin")
    assert c.kind == "folder" and c.root == mine
    (a / "settings.json").write_text("{}")
    assert snapshot.chosen(a, tmp_home := home / "nothing", {}, "darwin") is None and not tmp_home.exists()


# ------------------------------------------------------------------------------------------------ off by default
def settings_on(d: Path, folder: Path):
    (d / "settings.json").write_text(json.dumps({"cloud_backup": True, "cloud_backup_folder": str(folder)}))


def test_it_is_off_by_default_and_nothing_is_written_while_off(two, tmp_path):
    from dualsense_health.monitor import settings
    from dualsense_health.storage import backup

    assert settings.DEFAULTS["cloud_backup"] is False and settings.DEFAULTS["update_notice"] is False
    a, _b = two
    cloud = tmp_path / "iCloud"
    cloud.mkdir()
    fill(a)
    (a / "settings.json").write_text(json.dumps({"cloud_backup_folder": str(cloud)}))  # a folder, but the switch is off
    s = HistoryStore(a / "history.sqlite")
    backup.make(s._db(), a)
    assert snapshot.after_daily_backup(a) is None
    s.close()
    assert list(cloud.iterdir()) == []  # not even a DualHealth folder


def test_the_daily_backup_also_writes_the_snapshot_when_it_is_on(two, tmp_path):
    from dualsense_health.storage import backup

    a, _b = two
    cloud = tmp_path / "iCloud"
    cloud.mkdir()
    fill(a)
    settings_on(a, cloud)
    s = HistoryStore(a / "history.sqlite")
    backup.make(s._db(), a)
    for t in __import__("threading").enumerate():
        if t.name == "dualhealth-snapshot":
            t.join(10)
    s.close()
    z = cloud / "DualHealth" / snapshot.ZIP_NAME
    assert z.is_file() and snapshot.inspect(z).install_id == snapshot.install_id(a)
    assert json.loads((a / "settings.json").read_text())["cloud_backup_last"] > 0


def test_a_cloud_folder_that_vanished_is_never_an_error_and_is_not_recreated(two, tmp_path):
    a, _b = two
    gone = tmp_path / "no" / "iCloud"
    fill(a)
    settings_on(a, gone)
    t = snapshot.after_daily_backup(a)
    t.join(10)
    assert not gone.exists() and not gone.parent.exists()  # never made up: a signed-out iCloud is not "created"
    with pytest.raises(FileNotFoundError):
        snapshot.write_cloud(a, snapshot.Cloud("folder", gone))


def test_a_snapshot_that_cannot_be_made_never_raises_into_the_backup(two, tmp_path, monkeypatch):
    a, _b = two
    cloud = tmp_path / "c"
    cloud.mkdir()
    fill(a)
    settings_on(a, cloud)
    monkeypatch.setattr(snapshot, "build", lambda *a, **k: (_ for _ in ()).throw(sqlite3.DatabaseError("boom")))
    snapshot.after_daily_backup(a, wait=True)  # no exception


def test_another_computers_snapshot_is_kept_not_overwritten(two, tmp_path):
    a, b = two
    cloud = tmp_path / "c"
    cloud.mkdir()
    fill(a)
    fill(b, minutes=1)
    c = snapshot.Cloud("folder", cloud)
    snapshot.write_cloud(a, c, now=1_700_000_000)
    snapshot.write_cloud(b, c, now=1_700_100_000)
    folder = cloud / "DualHealth"
    assert snapshot.inspect(folder / snapshot.ZIP_NAME).install_id == snapshot.install_id(b)
    assert snapshot.inspect(folder / snapshot.OTHER_NAME).install_id == snapshot.install_id(a)
    snapshot.write_cloud(b, c, now=1_700_200_000)  # the same computer again: it just replaces its own file
    assert snapshot.inspect(folder / snapshot.OTHER_NAME).install_id == snapshot.install_id(a)


# ------------------------------------------------------------------------------------------------ the newest wins
def test_the_newest_snapshot_wins_by_the_date_inside_not_the_file_time(two, tmp_path):
    a, b = two
    fill(a, minutes=2)
    fill(b, minutes=7)
    folder = tmp_path / "c" / "DualHealth"
    old = snapshot.build(a, folder / "DualHealth-backup-old.zip", now=1_700_000_000)
    new = snapshot.build(b, folder / "DualHealth-backup-new.zip", now=1_700_500_000)
    import os

    os.utime(new, (1_000, 1_000))  # a sync client gave the newer one the older file time
    os.utime(old, (2_000_000_000, 2_000_000_000))
    (folder / "DualHealth-backup-junk.zip").write_bytes(b"junk")  # not a backup: skipped
    assert snapshot.candidates(folder) == [new, old]
    assert snapshot.find_backup(folder) == (new, False)


def test_no_backup_in_an_empty_or_missing_folder(tmp_path):
    assert snapshot.candidates(tmp_path / "nope") == []
    assert snapshot.find_backup(tmp_path / "nope") == (None, False)


# ----------------------------------------------------------------------------------------- the iCloud placeholder
def test_a_placeholder_is_downloaded_with_brctl_and_waited_for(two, tmp_path):
    a, _b = two
    fill(a)
    folder = tmp_path / "iCloud" / "DualHealth"
    folder.mkdir(parents=True)
    real = snapshot.build(a, tmp_path / "hold" / snapshot.ZIP_NAME)
    (folder / f".{snapshot.ZIP_NAME}.icloud").write_bytes(b"plist")
    asked, naps = [], []

    def brctl(cmd, **kw):
        asked.append(cmd)
        (folder / snapshot.ZIP_NAME).write_bytes(real.read_bytes())  # iCloud brings it in
        (folder / f".{snapshot.ZIP_NAME}.icloud").unlink()

    clock = iter(x * 0.5 for x in range(1000))
    found, downloading = snapshot.find_backup(folder, 30, run=brctl, sleep=naps.append, clock=lambda: next(clock))
    assert asked == [["brctl", "download", str(folder / snapshot.ZIP_NAME)]]
    assert found == folder / snapshot.ZIP_NAME and not downloading


def test_a_placeholder_that_does_not_arrive_in_time_says_it_is_still_downloading(tmp_path):
    folder = tmp_path / "DualHealth"
    folder.mkdir()
    (folder / f".{snapshot.ZIP_NAME}.icloud").write_bytes(b"plist")
    t = {"now": 0.0}

    def sleep(s):
        t["now"] += s

    found, downloading = snapshot.find_backup(folder, 30, run=lambda *a, **k: None, sleep=sleep,
                                              clock=lambda: t["now"])
    assert found is None and downloading is True and 29 <= t["now"] <= 31  # waited about 30 s, not forever


def test_brctl_missing_is_a_calm_false(tmp_path):
    def nope(*a, **k):
        raise FileNotFoundError("brctl")

    assert snapshot.download_placeholder(tmp_path / "x.zip", 1, run=nope, sleep=lambda s: None) is False


# ------------------------------------------------------------------------------------------------ a new computer
def cloud_with_backup_from(src: Path, home: Path) -> Path:
    root = home / "Library" / "Mobile Documents" / "com~apple~CloudDocs"
    return snapshot.build(src, root / "DualHealth" / snapshot.ZIP_NAME)


def test_the_unprompted_offer_only_on_an_empty_install_from_another_install(two, home):
    a, b = two
    fill(a)
    z = cloud_with_backup_from(a, home)
    got = snapshot.offer(b, home, {}, "darwin")  # b has no history at all
    assert got is not None and got[0] == z and got[1].install_id == snapshot.install_id(a)
    # a fresh, empty database counts as empty too
    HistoryStore(b / "history.sqlite").close()
    assert snapshot.offer(b, home, {}, "darwin") is not None
    # with a history of its own: never
    fill(b, minutes=1)
    assert snapshot.offer(b, home, {}, "darwin") is None


def test_no_offer_for_this_computers_own_backup(two, home):
    a, _b = two
    fill(a)
    a_empty = a.parent / "a2"
    a_empty.mkdir()
    cloud_with_backup_from(a, home)
    (a_empty / "install_id").write_text(snapshot.install_id(a))  # the same computer, history gone: its own backup
    assert snapshot.offer(a_empty, home, {}, "darwin") is None


def test_the_offer_is_made_once_and_not_again(two, home):
    a, b = two
    fill(a)
    cloud_with_backup_from(a, home)
    assert snapshot.offer(b, home, {}, "darwin") is not None
    snapshot.mark_offered(b)
    assert snapshot.offer(b, home, {}, "darwin") is None


def test_no_offer_when_there_is_no_cloud_folder_or_no_backup(two, home):
    _a, b = two
    assert snapshot.offer(b, home, {}, "darwin") is None
    (home / "Library" / "Mobile Documents" / "com~apple~CloudDocs").mkdir(parents=True)
    assert snapshot.offer(b, home, {}, "darwin") is None


def test_the_offer_takes_the_newest_of_several_other_installs(two, home, tmp_path):
    a, b = two
    c = tmp_path / "c"
    c.mkdir()
    fill(a)
    fill(c, minutes=9)
    root = home / "Library" / "Mobile Documents" / "com~apple~CloudDocs" / "DualHealth"
    snapshot.build(a, root / "DualHealth-backup.zip", now=1_700_000_000)
    newest = snapshot.build(c, root / "DualHealth-backup-other-computer.zip", now=1_700_900_000)
    assert snapshot.offer(b, home, {}, "darwin")[0] == newest


def test_is_empty(two):
    a, _b = two
    assert snapshot.is_empty(a)
    s = HistoryStore(a / "history.sqlite")  # the controller just connected: a session and a battery run, no minutes
    s.touch_controller(A, 1, 1.0)
    s.begin_session(A, "app", "usb", 1.0)
    s.start_run(A, "discharge", "usb", 1.0, 80)
    s.close()
    assert snapshot.is_empty(a)
    fill(a)
    assert not snapshot.is_empty(a)


def test_the_snapshot_time_is_recent(two, tmp_path):
    a, _b = two
    fill(a)
    z = snapshot.build(a, tmp_path / snapshot.ZIP_NAME)
    assert abs(snapshot.inspect(z).created - time.time()) < 60
