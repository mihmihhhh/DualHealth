"""Local error log and crash safety (applog, §84). Scratch data folder only."""

from __future__ import annotations

import subprocess
import sys
import threading

import pytest

from dualsense_health import applog


@pytest.fixture(autouse=True)
def scratch(monkeypatch, tmp_path):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    saved = sys.stderr
    applog.reset_for_tests()
    yield tmp_path
    applog.reset_for_tests()
    sys.stderr = saved


def text(role="app"):
    for h in applog.log.handlers:
        h.flush()
    return applog.log_file(role).read_text(encoding="utf-8")


def test_setup_writes_into_the_data_folder_only(scratch):
    path = applog.setup("app")
    assert path == scratch / "logs" / "app.log"
    assert "app started, version" in text()


def test_an_error_in_a_thread_is_logged_with_its_traceback():
    applog.setup("app")

    def boom():
        raise RuntimeError("reader exploded")

    t = threading.Thread(target=boom, name="reader")
    t.start()
    t.join()
    log = text()
    assert "unhandled error in thread reader" in log and "RuntimeError: reader exploded" in log
    assert "Traceback" in log


def test_a_fatal_error_makes_the_controller_safe_once():
    applog.setup("app")
    calls = []
    applog.on_fatal(lambda: calls.append("rumble off"))
    applog.on_fatal(lambda: 1 / 0)  # a failing safety step never stops the others
    applog.on_fatal(lambda: calls.append("triggers off"))
    try:
        raise ValueError("bad state")
    except ValueError:
        sys.excepthook(*sys.exc_info())
    applog.make_safe()  # and again at exit: still once
    assert calls == ["rumble off", "triggers off"]
    assert "ValueError: bad state" in text()


def test_an_error_inside_the_event_loop_is_logged_but_not_fatal(monkeypatch):
    """PySide6 reports a slot's error and carries on: that must not stop the rumble of a running test."""
    applog.setup("app")
    calls = []
    applog.on_fatal(lambda: calls.append("safe"))
    monkeypatch.setattr(applog, "_qt_loop_running", lambda: True)
    try:
        raise KeyError("slot")
    except KeyError:
        sys.excepthook(*sys.exc_info())
    assert calls == [] and "KeyError: 'slot'" in text()


def test_no_console_sends_stderr_to_the_log(monkeypatch):
    monkeypatch.setattr(sys, "stderr", None)
    applog.setup("app")
    print("Qt warning from a library", file=sys.stderr)
    assert "Qt warning from a library" in text()


def test_setup_never_raises_when_the_folder_is_unusable(monkeypatch):
    def broken():
        raise PermissionError("read-only")

    monkeypatch.setattr(applog, "log_dir", broken)
    assert applog.setup("app") is None


def test_repeated_qt_warnings_dont_fill_the_log():
    pytest.importorskip("PySide6")
    from PySide6.QtCore import qWarning

    applog.setup("app")
    applog.install_qt_messages()
    for _ in range(50):
        qWarning("Unable to set geometry")
    log = text()
    assert log.count("Unable to set geometry") == applog.QT_REPEAT_MAX + 1 and "repeated" in log


def test_the_log_rotates_and_stays_small():
    applog.setup("app")
    for i in range(4000):
        applog.log.info("line %d %s", i, "x" * 300)
    files = sorted(applog.log_dir().glob("app.log*"))
    assert 1 < len(files) <= applog.BACKUPS + 1
    assert all(f.stat().st_size <= applog.MAX_BYTES + 1000 for f in files)


def test_a_crashing_process_leaves_its_traceback(scratch):
    """A real process with an unhandled error: the traceback is in its log afterwards."""
    code = ("from dualsense_health import applog; applog.setup('tracker');"
            "raise RuntimeError('tracker died here')")
    subprocess.run([sys.executable, "-c", code], env={**__import__("os").environ, "DSH_DATA_DIR": str(scratch)},
                   capture_output=True, timeout=60)
    log = (scratch / "logs" / "tracker.log").read_text(encoding="utf-8")
    assert "RuntimeError: tracker died here" in log and "Traceback" in log
