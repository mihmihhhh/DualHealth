"""Delete everything (storage/wipe.py, §84). Scratch data folder, fake tracker control."""

from __future__ import annotations

import json

import pytest

from dualsense_health import applog
from dualsense_health.monitor import control
from dualsense_health.storage import wipe
from dualsense_health.storage.history import HistoryStore

A = "AA:AA:AA:AA:AA:AA"


@pytest.fixture
def data(monkeypatch, tmp_path):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    stopped = []
    # stop(everything=True): also takes the start-at-login entry away (wipe.everything passes it)
    monkeypatch.setattr(control, "stop", lambda **kw: stopped.append(kw.get("everything")))
    applog.reset_for_tests()
    applog.setup("app")
    yield tmp_path, stopped
    applog.reset_for_tests()


def _fill(d):
    store = HistoryStore()
    store.touch_controller(A, 0x0CE6, 1.0)
    sid = store.begin_session(A, "app", "usb", 1.0)
    store.add_minute(A, sid, 60.0, {"reports": 15000})
    from dualsense_health.health import issues

    issues.note(store, A, "button:l1:bounce", "bad", "L1 is bouncing", now=1.0)
    for name in ("controllers.json", "calibration_values.json", "calibration_history.json",
                 "calibration_values_snapshots.json", "notices.json", "settings.json"):
        (d / name).write_text(json.dumps({"x": A}), encoding="utf-8")
    (d / "backups" / "2026-12-14").mkdir(parents=True, exist_ok=True)
    (d / "backups" / "2026-12-14" / "controllers.json").write_text(A, encoding="utf-8")
    (d / "cache").mkdir()
    (d / "settings.json.corrupt-1").write_text("old", encoding="utf-8")
    applog.log.error("something with %s", A)
    return store


def test_everything_goes_and_tracking_is_turned_off(data):
    d, stopped = data
    store = _fill(d)
    try:
        res = wipe.everything(store)
        assert res.complete, res.failed
        assert stopped == [True]  # tracking turned off, login entry included
        assert store.controllers() == [] and store.minutes(A) == [] and store.issues(A) == []
    finally:
        store.close()
    left = wipe.leftover(d)
    assert left in ([], ["logs"])  # logging restarts for the rest of the run…
    if left:
        logs = "".join(p.read_text(encoding="utf-8") for p in (d / "logs").glob("*"))
        assert A not in logs  # …with nothing from before


def test_works_without_an_open_store(data):
    d, _ = data
    _fill(d).close()
    assert wipe.everything().complete
    assert HistoryStore().controllers() == []


def test_never_raises_when_the_tracker_cannot_be_stopped(data, monkeypatch):
    d, _ = data
    _fill(d).close()

    def boom(**_kw):
        raise OSError("access denied")

    monkeypatch.setattr(control, "stop", boom)
    res = wipe.everything()
    assert "background tracking could not be stopped" in res.failed and "history" in res.removed
