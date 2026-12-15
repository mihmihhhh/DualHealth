"""One edition at a time on the Mac (brief item 19): the other edition's .app is found by bundle id, the person is
asked, and a yes ends what depends on it and moves it to the Bin. MOCKS ONLY: no real app is moved, no real LaunchAgent
or tracker (or PID) is touched, the data folder is a scratch one."""

from __future__ import annotations

import hashlib
import os
import plistlib
import shutil
import types
from pathlib import Path

import psutil
import pytest

from dualsense_health import other_edition as oe

FULL_ID, LITE_ID = "app.dualhealth.DualHealth", "app.dualhealth.DualHealthLite"


def make_app(folder: Path, name: str, bundle_id: str) -> Path:
    app = folder / f"{name}.app"
    (app / "Contents").mkdir(parents=True)
    (app / "Contents" / "Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": bundle_id}))
    return app


@pytest.fixture
def mac(monkeypatch, tmp_path):
    """This process is a packaged-ish Mac app (the full edition) searching two scratch folders."""
    sysapps, userapps = tmp_path / "Applications", tmp_path / "home" / "Applications"
    sysapps.mkdir()
    userapps.mkdir(parents=True)
    monkeypatch.setattr(oe, "sys", types.SimpleNamespace(platform="darwin"))
    monkeypatch.setenv(oe.FORCE_ENV, "1")
    monkeypatch.setenv(oe.DIRS_ENV, os.pathsep.join([str(sysapps), str(userapps)]))
    monkeypatch.delenv("DSH_EDITION", raising=False)  # the full app: the other edition is Lite
    return types.SimpleNamespace(sys=sysapps, user=userapps)


class Spy:
    """Replaces everything that would act on the real machine; records what was asked."""

    def __init__(self, monkeypatch, *, running=False, tracker_cmd=None, entry=None, recycled=True):
        self.calls: list[tuple] = []
        self.entry = entry
        self.monkeypatch = monkeypatch
        monkeypatch.setattr(oe, "is_running", lambda bundle_id=None: running)
        monkeypatch.setattr(oe, "recycle", self._recycle(recycled))
        monkeypatch.setattr(oe, "stop_tracker", lambda pid: self.calls.append(("stop_tracker", pid)))
        from dualsense_health.monitor import autostart, control

        monkeypatch.setattr(control, "running_pid", lambda: 4242 if tracker_cmd else None)
        monkeypatch.setattr(oe.psutil, "Process", lambda pid: types.SimpleNamespace(cmdline=lambda: tracker_cmd))
        monkeypatch.setattr(autostart, "registered", lambda: entry)
        monkeypatch.setattr(autostart, "disable", lambda: self.calls.append(("disable_login_entry",)))

    def _recycle(self, ok):
        def recycle(path):
            self.calls.append(("recycle", path))
            return ok

        return recycle

    def names(self) -> list[str]:
        return [c[0] for c in self.calls]


# ------------------------------------------------------------------------------------------------ finding it
def test_found_by_bundle_id_not_by_name(mac):
    renamed = make_app(mac.user, "My Health Thing", LITE_ID)  # any name: the id decides
    make_app(mac.sys, "DualHealth Lite", "com.someone.else")  # called Lite, but is not
    make_app(mac.sys, "Safari", "com.apple.Safari")
    assert oe.find_other() == renamed


def test_both_folders_are_searched_and_nothing_is_found_when_absent(mac):
    assert oe.find_other() is None
    in_system = make_app(mac.sys, "DualHealth Lite", LITE_ID)
    assert oe.find_other() == in_system
    shutil.rmtree(in_system)
    in_user = make_app(mac.user, "DualHealth Lite", LITE_ID)
    assert oe.find_other() == in_user


def test_the_same_edition_is_not_the_other(mac):
    make_app(mac.sys, "DualHealth", FULL_ID)  # this very edition (we are the full app)
    assert oe.find_other() is None


def test_lite_looks_for_the_full_app(mac, monkeypatch):
    monkeypatch.setenv("DSH_EDITION", "lite")
    make_app(mac.sys, "DualHealth Lite", LITE_ID)
    full = make_app(mac.user, "DualHealth", FULL_ID)
    assert oe.other_bundle_id() == FULL_ID and oe.find_other() == full


def test_nothing_from_source_on_windows_or_on_linux(mac, monkeypatch):
    make_app(mac.sys, "DualHealth Lite", LITE_ID)
    assert oe.find_other()
    monkeypatch.delenv(oe.FORCE_ENV)  # from source (not a packaged app), even on a Mac
    assert not oe.eligible() and oe.find_other() is None
    monkeypatch.setenv(oe.FORCE_ENV, "1")
    for platform in ("win32", "linux"):
        monkeypatch.setattr(oe, "sys", types.SimpleNamespace(platform=platform))
        assert not oe.eligible() and oe.find_other() is None


# ------------------------------------------------------------------------------------------------ the answers
def test_yes_moves_it_to_the_bin_with_the_recycle_call_never_rm(mac, monkeypatch):
    other = make_app(mac.sys, "DualHealth Lite", LITE_ID)
    spy = Spy(monkeypatch)
    for name in ("rmtree",):  # a delete would raise: the app only ever goes through recycle
        monkeypatch.setattr(shutil, name, lambda *a, **k: pytest.fail("rm"))
    monkeypatch.setattr(os, "remove", lambda *a, **k: pytest.fail("rm"))
    monkeypatch.setattr(os, "unlink", lambda *a, **k: pytest.fail("rm"))
    res = oe.move_to_bin(other)
    assert res.status == oe.MOVED and spy.calls == [("recycle", other)]
    assert other.exists()  # the (mock) recycle did not delete it: nothing else did either


def test_it_is_open_moves_nothing_and_touches_nothing(mac, monkeypatch):
    other = make_app(mac.sys, "DualHealth Lite", LITE_ID)
    spy = Spy(monkeypatch, running=True, tracker_cmd=[str(other / "Contents/MacOS/DualHealthLite"), "--tracker"],
              entry=[str(other / "Contents/MacOS/DualHealthLite"), "--tracker"])
    assert oe.move_to_bin(other).status == oe.RUNNING
    assert spy.calls == []  # no tracker stopped, no login entry removed, nothing recycled


def test_tracker_is_stopped_only_when_the_other_edition_started_it(mac, monkeypatch):
    other = make_app(mac.sys, "DualHealth Lite", LITE_ID)
    theirs = [str(other / "Contents/MacOS/DualHealthLite"), "--tracker"]
    spy = Spy(monkeypatch, tracker_cmd=theirs)
    res = oe.move_to_bin(other)
    assert res.tracker_stopped and spy.names() == ["stop_tracker", "recycle"]  # stopped BEFORE the app goes

    ours = [str(mac.sys / "DualHealth.app/Contents/MacOS/DualHealth"), "--tracker"]
    spy = Spy(monkeypatch, tracker_cmd=ours)
    assert not oe.move_to_bin(other).tracker_stopped and spy.names() == ["recycle"]

    spy = Spy(monkeypatch, tracker_cmd=["/usr/bin/python3", "-m", "dualsense_health.monitor"])  # a source tracker
    assert not oe.move_to_bin(other).tracker_stopped and spy.names() == ["recycle"]

    spy = Spy(monkeypatch)  # none running
    assert not oe.move_to_bin(other).tracker_stopped and spy.names() == ["recycle"]


def test_login_entry_is_removed_only_when_it_points_at_the_other_app(mac, monkeypatch):
    other = make_app(mac.sys, "DualHealth Lite", LITE_ID)
    spy = Spy(monkeypatch, entry=[str(other / "Contents/MacOS/DualHealthLite"), "--tracker"])
    res = oe.move_to_bin(other)
    assert res.login_entry_removed and spy.names() == ["disable_login_entry", "recycle"]  # removed BEFORE it goes

    ours = [str(mac.sys / "DualHealth.app/Contents/MacOS/DualHealth"), "--tracker"]
    spy = Spy(monkeypatch, entry=ours)
    assert not oe.move_to_bin(other).login_entry_removed and spy.names() == ["recycle"]

    spy = Spy(monkeypatch, entry=None)  # no LaunchAgent at all
    assert not oe.move_to_bin(other).login_entry_removed and spy.names() == ["recycle"]


def test_a_failed_move_is_reported_and_the_app_stays(mac, monkeypatch):
    other = make_app(mac.sys, "DualHealth Lite", LITE_ID)
    Spy(monkeypatch, recycled=False)
    assert oe.move_to_bin(other).status == oe.FAILED
    monkeypatch.setattr(oe, "recycle", lambda p: (_ for _ in ()).throw(OSError("no permission")))
    assert oe.move_to_bin(other).status == oe.FAILED and other.exists()


def digest(folder: Path) -> dict[str, str]:
    return {str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob("*")) if p.is_file()}


def test_data_is_never_touched(mac, monkeypatch, tmp_path):
    data = tmp_path / "data"
    (data / "sessions").mkdir(parents=True)
    (data / "settings.json").write_text('{"background_tracking": true}')
    (data / "history.sqlite").write_bytes(b"history")
    (data / "calibrations.json").write_text("{}")
    (data / "sessions" / "a.json").write_text("{}")
    monkeypatch.setenv("DSH_DATA_DIR", str(data))
    before = digest(data)
    other = make_app(mac.sys, "DualHealth Lite", LITE_ID)
    theirs = [str(other / "Contents/MacOS/DualHealthLite"), "--tracker"]
    Spy(monkeypatch, tracker_cmd=theirs, entry=theirs)  # the tracker and login entry are mocked: no file is written
    assert oe.move_to_bin(other).status == oe.MOVED
    assert digest(data) == before


def test_stopping_the_tracker_switches_tracking_off_and_ends_only_that_process(monkeypatch, tmp_path):
    """The real stop_tracker on a FAKE process: only the `background_tracking` setting changes; it is terminated only
    when it did not leave by itself."""
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    from dualsense_health.monitor import settings

    settings.save("background_tracking", True)
    events = []

    class Proc:
        def __init__(self, pid, stubborn):
            self.stubborn = stubborn

        def wait(self, timeout=None):
            if self.stubborn and "terminate" not in events:
                raise psutil.TimeoutExpired(timeout)

        def terminate(self):
            events.append("terminate")

        def kill(self):
            events.append("kill")

    monkeypatch.setattr(oe.psutil, "Process", lambda pid: Proc(pid, stubborn=False))
    oe.stop_tracker(99999)
    assert events == [] and settings.load()["background_tracking"] is False
    settings.save("background_tracking", True)
    monkeypatch.setattr(oe.psutil, "Process", lambda pid: Proc(pid, stubborn=True))
    oe.stop_tracker(99999)
    assert events == ["terminate"] and settings.load()["background_tracking"] is False


def test_the_words_are_the_windows_words_for_the_mac():
    assert oe.title("DualHealth Lite") == "DualHealth Lite is also on this Mac"
    assert oe.lead("DualHealth Lite") == ("Only one of the two should be installed. Move DualHealth Lite to the Bin? "
                                          "Your history, settings and calibrations are kept: both use them.")
    assert oe.move_label() == "Move to the Bin" and oe.not_now_label() == "Not now"
    assert "switch it on again" in oe.done_note("DualHealth Lite")
