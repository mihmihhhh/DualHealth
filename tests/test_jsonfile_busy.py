"""Windows: the app and the background tracker share settings.json (the tracker reads it every second since §99). A
file another process has open can't be replaced, and one being replaced can't be opened, for a moment. Saves failed
("Access is denied") and a busy read was taken for a missing file, so the defaults could be written back over the
person's settings (Windows PC, 2026-12-15, §103)."""

from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

import pytest

from dualsense_health.storage import jsonfile

windows = pytest.mark.skipif(sys.platform != "win32", reason="Windows file sharing")


@windows
def test_a_save_waits_for_a_reader_that_holds_the_file(tmp_path):
    f = tmp_path / "settings.json"
    jsonfile.write_dict(f, {"n": 1})
    held = threading.Event()

    def reader():
        with open(f, "rb"):  # what the tracker does every second: an open handle blocks the replace
            held.set()
            time.sleep(0.2)

    t = threading.Thread(target=reader)
    t.start()
    held.wait(2)
    jsonfile.write_dict(f, {"n": 2})  # used to raise PermissionError at once
    t.join()
    assert jsonfile.read_dict(f) == {"n": 2}


@windows
def test_settings_survive_the_app_and_the_tracker_at_once(tmp_path):
    """The measured case: one side saving in a loop, the other reading. Before: 1,748 of 2,466 saves failed."""
    f = tmp_path / "settings.json"
    jsonfile.write_dict(f, {"n": 0, "keep": "me"})
    stop = time.monotonic() + 1.5
    problems: list[str] = []
    count = [0]

    def writer():
        while time.monotonic() < stop:
            count[0] += 1
            try:
                jsonfile.write_dict(f, {"n": count[0], "keep": "me"})
            except OSError as e:
                problems.append(f"save: {e}")

    def reader():
        while time.monotonic() < stop:
            if jsonfile.read_dict(f).get("keep") != "me":
                problems.append("a read lost the settings")

    threads = [threading.Thread(target=writer), threading.Thread(target=reader)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not problems, problems[:3]
    assert count[0] > 10 and not list(tmp_path.glob("*.corrupt-*"))


@windows
def test_a_busy_file_is_never_taken_for_a_missing_one(tmp_path, monkeypatch):
    """Being replaced, the file can't be opened for a moment: wait for it, don't fall back to the backup or defaults."""
    f = tmp_path / "settings.json"
    jsonfile.write_dict(f, {"theme": "light"})
    jsonfile._write_atomic(jsonfile._backup(f), '{"theme": "dark"}')  # an older copy: must not be what's read
    real = Path.read_bytes
    busy = [3]

    def read_bytes(self):
        if self == f and busy[0]:
            busy[0] -= 1
            raise PermissionError(13, "The process cannot access the file")
        return real(self)

    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    assert jsonfile.read_dict(f) == {"theme": "light"}


def test_a_real_permission_problem_still_raises(tmp_path, monkeypatch):
    """A read-only folder is not "busy": after the short wait the caller still hears about it."""
    monkeypatch.setattr(jsonfile, "BUSY_TRIES", 3)
    monkeypatch.setattr(jsonfile, "BUSY_WAIT_S", 0.001)

    def refuse(*_a):
        raise PermissionError(13, "Access is denied")

    monkeypatch.setattr(jsonfile.os, "replace", refuse)
    with pytest.raises(PermissionError):
        jsonfile.write_dict(tmp_path / "settings.json", {"n": 1})
    assert not list(tmp_path.glob("*.tmp"))  # nothing left behind
