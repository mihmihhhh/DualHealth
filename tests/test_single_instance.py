"""One app window at a time (ui/single_instance.py, §84). Real lock files and local sockets, scratch folder only."""

from __future__ import annotations

import os
import subprocess
import sys
import time

import pytest

pytest.importorskip("PySide6")

FIRST = r"""
import sys, time
from PySide6.QtCore import QCoreApplication, QTimer
from dualsense_health.ui import single_instance as si
app = QCoreApplication([])
g = si.claim()
print("claimed" if g else "refused", flush=True)
if g:
    g.on_show(lambda: (print("shown", flush=True), app.quit()))
    QTimer.singleShot(15000, app.quit)
    app.exec()
    g.release()
"""


@pytest.fixture
def env(tmp_path):
    return {**os.environ, "DSH_DATA_DIR": str(tmp_path)}


def _app():
    """The full QApplication, as every other Qt test needs: a bare QCoreApplication here made later ones crash."""
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_a_second_launch_is_refused_and_brings_the_first_forward(env, monkeypatch, tmp_path):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    first = subprocess.Popen([sys.executable, "-c", FIRST], env=env, stdout=subprocess.PIPE, text=True)
    try:
        assert first.stdout.readline().strip() == "claimed"
        _app()
        from dualsense_health.ui import single_instance as si

        assert si.claim() is None  # the second one quits…
        out, _ = first.communicate(timeout=20)
        assert "shown" in out  # …and the first came to the front
    finally:
        first.kill()


def test_a_crashed_first_instance_does_not_lock_you_out(env, monkeypatch, tmp_path):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    first = subprocess.Popen([sys.executable, "-c", FIRST], env=env, stdout=subprocess.PIPE, text=True)
    assert first.stdout.readline().strip() == "claimed"
    first.kill()  # dies holding the lock
    first.wait(10)
    _app()
    from dualsense_health.ui import single_instance as si

    g = si.claim()
    assert g is not None
    g.release()


def test_after_a_normal_close_the_next_launch_opens(monkeypatch, tmp_path):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    _app()
    from dualsense_health.ui import single_instance as si

    g = si.claim()
    assert g is not None
    g.release()
    g2 = si.claim()
    assert g2 is not None
    g2.release()


def test_a_show_request_before_the_window_exists_is_kept(monkeypatch, tmp_path):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    app = _app()
    from dualsense_health.ui import single_instance as si

    g = si.claim()
    try:
        code = ("from PySide6.QtCore import QCoreApplication; QCoreApplication([]);"
                "from dualsense_health.ui import single_instance as si; print(si.ask_first_to_show())")
        sender = subprocess.Popen([sys.executable, "-c", code], env={**os.environ, "DSH_DATA_DIR": str(tmp_path)},
                                  stdout=subprocess.PIPE, text=True)
        deadline = time.monotonic() + 20
        while not g._pending and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.01)
        assert sender.communicate(timeout=20)[0].strip() == "True" and g._pending
        shown = []
        g.on_show(lambda: shown.append(1))
        assert shown == [1]
    finally:
        g.release()


def test_each_data_folder_has_its_own_name(monkeypatch, tmp_path):
    """Tests and tools use scratch folders: they must never talk to the owner's real app."""
    from dualsense_health.ui import single_instance as si

    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path / "a"))
    a = si.server_name()
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path / "b"))
    assert si.server_name() != a
