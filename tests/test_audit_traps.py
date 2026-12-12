"""Traps found by the 2026-12-12 code audit, each reproduced first, then fixed: corrupt data files, a leaked device
handle, a listener that killed the reader, the internal check's calibration nudge, the Keep verification running
twice, Keep after an unplug, a stale tracker lock, and the Checkup's Stop mid-echo."""

from __future__ import annotations

import json
import os
import time

import pytest

from dualsense_health.storage import calibration_log, calibration_values, jsonfile, registry


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    return tmp_path


# ------------------------------------------------------------------------------------------ data files
@pytest.mark.parametrize("text", ["[]", '{"AA": [1, 2', "null", '"x"'])
def test_corrupt_files_are_kept_aside_and_never_crash(data, text):
    from dualsense_health.monitor import settings

    for name in ("settings.json", "controllers.json", "calibration_values.json", "calibration_history.json"):
        (data / name).write_text(text)
    assert settings.load() == settings.DEFAULTS
    assert registry.get("AA") is None
    assert calibration_values.snapshots("AA") == []
    assert calibration_log.load("AA") == []
    kept = sorted(p.name.split(".corrupt-")[0] for p in data.glob("*.corrupt-*"))
    assert kept == ["calibration_history.json", "calibration_values.json", "controllers.json", "settings.json"]


def test_a_torn_controllers_file_never_wipes_the_others_on_save(data):
    registry.save("A", registry.Registration(model_code="CFI-ZCT1W", registered=True))
    registry.save("B", registry.Registration(model_code="CFI-ZCT1W", registered=True))
    good = (data / "controllers.json").read_text()
    (data / "controllers.json").write_text(good[: len(good) // 2])  # torn
    registry.save("C", registry.Registration(model_code="CFI-ZCT1W", registered=True))
    aside = next(data.glob("controllers.json.corrupt-*")).read_text()
    assert aside == good[: len(good) // 2], "the damaged copy is kept for recovery, not overwritten"


def test_wrong_shapes_inside_a_valid_file_are_skipped(data):
    (data / "calibration_values.json").write_text(json.dumps({"AA": [1, {"values": {"LX": 1}}, {"x": 2}]}))
    assert calibration_values.snapshots("AA") == [{"values": {"LX": 1}}]
    assert calibration_values.remember("AA", {"LX": 2}, "test")
    (data / "calibration_history.json").write_text(json.dumps({"AA": [{"kind": "centre", "bogus": 1}, 7]}))
    assert [e.kind for e in calibration_log.load("AA")] == ["centre"]


def test_writes_are_atomic(data):
    path = data / "x.json"
    jsonfile.write_dict(path, {"a": 1})
    assert json.loads(path.read_text()) == {"a": 1} and not list(data.glob("*.tmp"))


# ------------------------------------------------------------------------------------------ app (sim)
pytest.importorskip("PySide6")


@pytest.fixture
def driver(data, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from dualsense_health.sim import device as simdev
    from dualsense_health.sim.driver import AppDriver

    simdev.SIM_NVM.clear()
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    made = []

    def make(scenario="healthy"):
        d = AppDriver(scenario)
        made.append(d)
        return d

    yield make
    for d in made:
        d.close()


def test_corrupt_calibration_snapshot_file_never_stops_the_connection(data, driver):
    (data / "calibration_values.json").write_text("[]")
    d = driver()  # raises if the simulated controller never connects
    assert d.hub.reader is not None and d.hub.cal_at_connect


def test_a_failed_connect_closes_what_it_opened(driver, monkeypatch):
    from dualsense_health.sim.device import SimDualSense

    d = driver()
    closed = []
    monkeypatch.setattr(SimDualSense, "firmware", lambda self: (_ for _ in ()).throw(OSError("read failed")))
    monkeypatch.setattr(SimDualSense, "close", lambda self: closed.append(self))
    d.hub._drop("test")
    d.pump(1.6)  # ~3 retries
    assert d.hub.ds is None and len(closed) >= 2


def test_a_broken_listener_never_looks_like_an_unplug(driver):
    d = driver()
    drops = []
    d.hub.disconnected.connect(drops.append)
    d.hub.add_listener(lambda s, t: {}["boom"])
    d.pump(1.0)
    assert not drops and d.hub.reader is not None and d.hub._listener_errors > 0


def test_internal_check_always_puts_the_calibration_back(driver, monkeypatch):
    from dualsense_health.ui.internal_check import InternalCheckRunner

    d = driver()
    ds = d.hub.ds
    before = ds.read_calibration_values()
    real = ds.write_calibration_values
    calls = []

    def flaky(values):
        calls.append(values)
        if len(calls) == 2:  # the nudge write "fails" after reaching the controller
            real(values)
            raise OSError("unplugged mid-write")
        real(values)

    monkeypatch.setattr(ds, "write_calibration_values", flaky)
    with pytest.raises(OSError):
        InternalCheckRunner(d.hub)._probe_memory()
    assert ds.read_calibration_values() == before


def test_internal_check_never_writes_when_memory_is_unlocked(driver, monkeypatch):
    from dualsense_health.protocol.calibration import NvsStatus
    from dualsense_health.ui.internal_check import InternalCheckRunner

    d = driver()
    ds = d.hub.ds
    monkeypatch.setattr(ds, "nvs_status", lambda: NvsStatus.UNLOCKED)
    monkeypatch.setattr(ds, "write_calibration_values", lambda v: pytest.fail("wrote with NVS unlocked"))
    memory = InternalCheckRunner(d.hub)._probe_memory()[0]
    assert memory.nudge_seen is None and memory.writeback_ok is None


def test_keep_verification_finishes_once_even_with_a_late_reconnect(driver):
    from dualsense_health.ui.pages.persist import PersistCheck

    d = driver()
    check = PersistCheck(d.hub, "centre")
    results = []
    check.finished.connect(lambda ok, msg, data: results.append(ok))
    check._timeout.setInterval(300)
    check.start()  # reboots the sim
    check._timeout.timeout.emit()  # the 15 s timeout, now
    d.pump(4.0)  # the controller comes back late
    assert results == [False]
    assert not d.hub._recording


def test_keep_after_an_unplug_never_saves_the_wrong_calibration(driver):
    d = driver("offset")
    page = d.page("Sticks")
    card = page.calibrate
    page._open_flow(card, card.start_fine)
    d.pump(8)
    assert card.keep.isVisible()
    d.sim.unplug()
    d.wait_reconnected()
    assert not card.keep.isVisible() and "gone" in card.step.text()
    assert calibration_log.last_permanent(d.hub.info.mac) is None


def test_again_is_disabled_while_keep_is_verified(driver):
    d = driver("offset")
    page = d.page("Sticks")
    card = page.calibrate
    page._open_flow(card, card.start_fine)
    d.pump(8)
    card.make_permanent()
    assert card._persisting and not card.go.isEnabled()
    d.pump(12)
    assert not card._persisting and card.go.isEnabled()


def test_stopping_the_checkup_mid_echo_leaves_the_mic_as_it_was(driver):
    d = driver()
    page = d.page("Overview")
    page._checkup_clicked()
    end = time.monotonic() + 8
    while time.monotonic() < end and page.checkup._internal._phase != "echo":
        d.pump(0.02)
    assert page.checkup._internal._phase == "echo"
    d.pump(0.15)
    page._checkup_clicked()  # Stop
    d.pump(0.5)
    assert d.hub.latest().mic_muted is False  # the controller's own status bit


def test_a_stale_tracker_lock_from_a_reused_pid_is_ignored(data):
    from dualsense_health.monitor import lease

    ppid = os.getppid()  # a live process that isn't us
    (data / "app.lock").write_text(f"{ppid} 12345.00")  # same pid, different start time: a crash left it
    assert not lease.app_is_open()
    started = lease._started(ppid)
    (data / "app.lock").write_text(f"{ppid} {started:.2f}")
    assert lease.app_is_open()
