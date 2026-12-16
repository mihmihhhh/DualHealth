"""Settings ▸ Your data ▸ Backup & sync (ui/backup_sheet.py, ui/backup_flow.py): the sheet, the plain question before a
restore, Export / Import, and the one unprompted offer on a computer with no history. The "cloud" is a temp folder and
the data folder is a scratch one; the owner's real iCloud Drive, OneDrive and data folder are never looked at."""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

import pytest

from dualsense_health.monitor import settings
from dualsense_health.storage import snapshot
from dualsense_health.storage.history import HistoryStore
from dualsense_health.ui import backup_flow, popups

A = "AA:AA:AA:AA:AA:AA"


def fill(d: Path, minutes=3, language="de"):
    s = HistoryStore(d / "history.sqlite")
    s.touch_controller(A, 0x0CE6, 1.0)
    sid = s.begin_session(A, "app", "usb", 1.0)
    for i in range(minutes):
        s.add_minute(A, sid, 60.0 * (i + 1), {"reports": 15000 + i})
    s.close()
    (d / "settings.json").write_text(json.dumps({"language": language}))
    (d / "controllers.json").write_text(json.dumps({A: {"name": "Mine"}}))


def minutes_in(d: Path) -> int:
    db = sqlite3.connect(d / "history.sqlite")
    try:
        return db.execute("SELECT COUNT(*) FROM minutes").fetchone()[0]
    finally:
        db.close()


@pytest.fixture
def world(tmp_path, monkeypatch):
    """A window on a scratch data folder, a scratch 'home' with an iCloud Drive in it, a second computer's data."""
    data, other, home = tmp_path / "data", tmp_path / "other", tmp_path / "home"
    for d in (data, other, home):
        d.mkdir()
    icloud = home / "Library" / "Mobile Documents" / "com~apple~CloudDocs"
    icloud.mkdir(parents=True)
    monkeypatch.setenv("DSH_DATA_DIR", str(data))
    monkeypatch.setenv("DSH_REDUCED_MOTION", "1")
    monkeypatch.setenv("DSH_CLOUD_HOME", str(home))
    real = snapshot.detect
    monkeypatch.setattr(snapshot, "detect", lambda home_=None, env=None, system=None:
                        real(home_ or home, {} if env is None else env, system or "darwin"))
    monkeypatch.setattr(popups, "CALM_MS", 50)
    monkeypatch.setattr(popups, "GAP_MS", 50)
    monkeypatch.setattr(popups, "PUMP_MS", 30)
    from dualsense_health.sim.driver import AppDriver

    d = AppDriver("healthy", size=(1280, 820))
    d.window._arrived = True

    class W:
        driver, window, data_dir, other_dir, icloud_dir, home_dir = d, d.window, data, other, icloud, home

        @staticmethod
        def wait_idle(seconds=10.0):
            end = time.monotonic() + seconds
            d.pump(0.05)
            while d.window.backup_flow.is_busy() and time.monotonic() < end:
                d.pump(0.03)
            d.pump(0.1)

    yield W
    d.close()


def asked(monkeypatch, answer=True):
    log = []
    monkeypatch.setattr(backup_flow, "ask", lambda parent, title, text, yes, no=None, **kw: (
        log.append((title, text, yes, no)), answer)[1])
    return log


def test_one_button_in_your_data_opens_the_sheet_and_everything_is_off(world):
    w = world.window
    page = w.pages[-1]
    assert page.backup_btn.text() == "Backup & sync…" and page.backup_btn.parentWidget() is not None
    w.show_backup()
    world.driver.pump(0.3)
    sheet = w.backup_sheet
    assert sheet.isVisible() and sheet.title.text() == "Backup & sync"
    assert sheet.switch.on is False and settings.load()["cloud_backup"] is False
    assert sheet.switch_label.text() == "Back up to iCloud Drive"
    assert sheet.folder.full_text().endswith("CloudDocs/DualHealth")
    assert sheet.last.text() == "No backup yet."
    assert "Nothing goes to us" in sheet.lead.text()
    assert not list(world.icloud_dir.iterdir())  # looking at it wrote nothing


def test_the_switch_names_whichever_cloud_was_found(world, monkeypatch):
    from dualsense_health.ui.backup_sheet import switch_text

    assert switch_text(snapshot.Cloud("icloud", Path("/x"))) == "Back up to iCloud Drive"
    assert switch_text(snapshot.Cloud("onedrive", Path("/x"))) == "Back up to OneDrive"
    assert switch_text(snapshot.Cloud("folder", Path("/x"))) == "Back up to a folder"
    assert switch_text(None) == "Back up to a folder"
    # Windows: OneDrive first
    one = world.home_dir / "OneDrive"
    one.mkdir()
    real = snapshot.detect
    monkeypatch.setattr(snapshot, "detect", lambda *a, **k: real(world.home_dir, {"OneDrive": str(one)}, "win32"))
    world.window.show_backup()
    world.driver.pump(0.3)
    assert world.window.backup_sheet.switch_label.text() == "Back up to OneDrive"


def test_no_cloud_folder_asks_for_one_and_stays_off_when_none_is_chosen(world, monkeypatch):
    import shutil

    shutil.rmtree(world.home_dir / "Library")
    w = world.window
    w.show_backup()
    world.driver.pump(0.3)
    sheet = w.backup_sheet
    assert sheet.switch_label.text() == "Back up to a folder"
    assert sheet.folder.full_text() == "No iCloud Drive or OneDrive found. Choose a folder."
    from PySide6.QtWidgets import QFileDialog

    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a, **k: "")
    sheet.switch.set_on(True, emit=True)
    assert sheet.switch.on is False and settings.load()["cloud_backup"] is False
    assert sheet.note.text() == "Choose a folder first."
    mine = world.home_dir / "Dropbox"
    mine.mkdir()
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a, **k: str(mine))
    sheet.switch.set_on(True, emit=True)
    world.wait_idle()
    assert settings.load()["cloud_backup"] is True and settings.load()["cloud_backup_folder"] == str(mine)
    assert (mine / "DualHealth" / snapshot.ZIP_NAME).is_file()


def test_switching_on_makes_the_first_copy_and_shows_the_last_backup(world):
    fill(world.data_dir)
    w = world.window
    w.show_backup()
    world.driver.pump(0.3)
    sheet = w.backup_sheet
    sheet.switch.set_on(True, emit=True)
    world.wait_idle()
    z = world.icloud_dir / "DualHealth" / snapshot.ZIP_NAME
    assert z.is_file() and snapshot.inspect(z).install_id == snapshot.install_id(world.data_dir)
    assert sheet.last.text().startswith("Last backup: ") and sheet.note.text() == "Backed up."
    assert settings.load()["cloud_backup"] is True
    sheet.switch.set_on(False, emit=True)
    assert settings.load()["cloud_backup"] is False
    z.unlink()
    sheet.buttons["now"].click()  # "Back up now" works whether or not the daily switch is on
    world.wait_idle()
    assert z.is_file()


def test_restore_asks_in_plain_words_with_the_date_and_version_then_does_it(world, monkeypatch):
    fill(world.other_dir, minutes=6, language="pl")
    snapshot.build(world.other_dir, world.icloud_dir / "DualHealth" / snapshot.ZIP_NAME, now=1_766_000_000)
    fill(world.data_dir, minutes=1)
    log = asked(monkeypatch, True)
    w = world.window
    w.show_backup()
    world.driver.pump(0.3)
    w.backup_sheet.buttons["restore"].click()
    world.wait_idle()
    assert len(log) == 1
    title, text, yes, no = log[0]
    assert title == "Restore from backup?" and (yes, no) == ("Restore", "Not now")
    assert text.startswith("Bring back your history, settings and calibrations from 17 Dec 2025")
    assert "app version 0." in text and text.endswith("What's on this computer now is kept as a safety copy.")
    assert minutes_in(world.data_dir) == 6
    assert json.loads((world.data_dir / "settings.json").read_text())["language"] == "pl"
    assert list((world.data_dir / "backups" / "safety").glob("*.zip"))
    assert w.backup_sheet.note.text().startswith("Restored from 17 Dec 2025")


def test_not_now_changes_nothing(world, monkeypatch):
    fill(world.other_dir, minutes=6)
    snapshot.build(world.other_dir, world.icloud_dir / "DualHealth" / snapshot.ZIP_NAME)
    fill(world.data_dir, minutes=1)
    asked(monkeypatch, False)
    world.window.backup_flow.restore_cloud()
    world.wait_idle()
    assert minutes_in(world.data_dir) == 1 and not (world.data_dir / "backups" / "safety").exists()
    assert not [p for p in world.data_dir.iterdir() if p.name.startswith(".restore-")]


def test_a_bad_file_says_so_and_changes_nothing_and_asks_nothing(world, monkeypatch, tmp_path):
    fill(world.data_dir, minutes=2)
    log = asked(monkeypatch, True)
    bad = tmp_path / "bad.zip"
    bad.write_bytes(b"this is not a zip")
    messages = []
    world.window.backup_flow.message.connect(messages.append)
    world.window.backup_flow.restore_file(bad)
    world.wait_idle()
    assert messages == ["That file isn't a DualHealth backup."] and log == []
    assert minutes_in(world.data_dir) == 2


def test_restore_with_no_backup_and_with_a_download_pending_say_so(world, monkeypatch):
    messages = []
    flow = world.window.backup_flow
    flow.message.connect(messages.append)
    flow.restore_cloud()
    world.wait_idle()
    assert messages[-1] == "No backup found there yet."
    monkeypatch.setattr(snapshot, "find_backup", lambda folder, **k: (None, True))
    flow.restore_cloud()
    world.wait_idle()
    assert messages[-1] == "Your backup is still downloading from iCloud. Try again in a moment."


def test_export_and_import_work_with_no_cloud_at_all(world, monkeypatch, tmp_path):
    import shutil

    shutil.rmtree(world.home_dir / "Library")  # no iCloud, no OneDrive
    from PySide6.QtWidgets import QFileDialog

    fill(world.data_dir, minutes=4, language="ja")
    out = tmp_path / "mine.zip"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(out), ""))
    flow = world.window.backup_flow
    flow.export_file()
    world.wait_idle()
    assert out.is_file() and snapshot.inspect(out).install_id == snapshot.install_id(world.data_dir)
    # a different computer imports it
    log = asked(monkeypatch, True)
    HistoryStore(world.data_dir / "history.sqlite").delete_all()
    assert minutes_in(world.data_dir) == 0
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(out), ""))
    flow.import_file()
    world.wait_idle()
    assert len(log) == 1 and minutes_in(world.data_dir) == 4
    # cancelling either dialog does nothing
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: ("", ""))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: ("", ""))
    flow.import_file()
    flow.export_file()
    assert not flow.is_busy() and len(log) == 1


def test_the_window_reloads_what_it_shows_after_a_restore(world, monkeypatch):
    fill(world.other_dir, minutes=3, language="de")
    (world.other_dir / "settings.json").write_text(json.dumps({"sounds": False, "intro": False}))
    snapshot.build(world.other_dir, world.icloud_dir / "DualHealth" / snapshot.ZIP_NAME)
    asked(monkeypatch, True)
    page = world.window.pages[-1]
    assert page.sounds.on is True
    world.window.backup_flow.restore_cloud()
    world.wait_idle()
    assert page.sounds.on is False and page.intro.on is False  # the switches show what was restored


def test_tracking_that_was_on_is_on_again_after_a_restore_and_its_switch_says_so(world, monkeypatch):
    from dualsense_health.monitor import control

    fill(world.other_dir, minutes=3)
    snapshot.build(world.other_dir, world.icloud_dir / "DualHealth" / snapshot.ZIP_NAME)
    fill(world.data_dir, minutes=1)
    settings.save("background_tracking", True)
    calls = []
    monkeypatch.setattr(control, "running_pid", lambda: 777)
    monkeypatch.setattr(control, "halt", lambda *a, **k: calls.append("halt"))
    monkeypatch.setattr(control, "start", lambda: calls.append("start"))
    asked(monkeypatch, True)
    page = world.window.pages[-1]
    world.window.backup_flow.restore_cloud()
    world.wait_idle()
    assert calls == ["halt", "start"] and minutes_in(world.data_dir) == 3
    assert page.track.on is True  # the wipe's reset shows it off; a restore keeps it as it was


# ------------------------------------------------------------------------------------------ a new computer
def test_the_unprompted_offer_comes_once_through_the_queue_and_only_on_an_empty_install(world, monkeypatch):
    fill(world.other_dir, minutes=5)
    snapshot.build(world.other_dir, world.icloud_dir / "DualHealth" / snapshot.ZIP_NAME)
    log = asked(monkeypatch, False)  # "Not now"
    flow = world.window.backup_flow
    flow.look_for_offer(world.window.popups)
    world.wait_idle()
    deadline = time.monotonic() + 8
    while not log and time.monotonic() < deadline:
        world.driver.pump(0.1)
        world.wait_idle()
    assert len(log) == 1 and log[0][0] == "Bring your history back?" and log[0][3] == "Not now"
    assert settings.load()["restore_offered"] is True
    assert minutes_in(world.data_dir) == 0 if (world.data_dir / "history.sqlite").exists() else True
    # never again
    flow.look_for_offer(world.window.popups)
    world.wait_idle()
    world.driver.pump(0.6)
    assert len(log) == 1


def test_no_offer_when_this_computer_has_a_history(world, monkeypatch):
    fill(world.other_dir)
    snapshot.build(world.other_dir, world.icloud_dir / "DualHealth" / snapshot.ZIP_NAME)
    fill(world.data_dir, minutes=2)
    log = asked(monkeypatch, True)
    world.window.backup_flow.look_for_offer(world.window.popups)
    world.wait_idle()
    world.driver.pump(0.8)
    assert log == [] and settings.load()["restore_offered"] is False


def test_the_simulator_never_looks_in_a_cloud_folder_on_its_own(world, monkeypatch):
    calls = []
    monkeypatch.setattr(world.window.backup_flow, "look_for_offer", lambda *a, **k: calls.append(1))
    world.window._look_for_backup()
    assert calls == []
    monkeypatch.setenv("DSH_RESTORE_OFFER", "1")
    world.window._look_for_backup()
    assert calls == [1]


def test_every_privacy_text_names_the_optional_backup(world):
    from dualsense_health import about

    root = Path(__file__).resolve().parents[1]
    for name in ("README.md", "PRIVACY.md"):
        text = (root / name).read_text(encoding="utf-8")
        assert "iCloud Drive" in text and "OneDrive" in text and "off" in text.lower(), name
    first = about.WELCOME_POINTS[0].text
    assert "off until you do" in first and "iCloud Drive or OneDrive" in first
    import re

    from PySide6.QtWidgets import QLabel

    page = world.window.pages[-1]
    texts = " ".join(re.sub(r"<[^>]+>", "", lab.text()) for lab in page.findChildren(QLabel))
    assert "An optional backup copy can go to your own iCloud Drive or OneDrive (off by default)." in \
        re.sub(r"\s+", " ", texts)
