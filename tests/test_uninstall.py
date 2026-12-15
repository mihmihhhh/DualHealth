"""Uninstall clean-up and the login-entry repair (monitor/uninstall.py, autostart.repair, §84). Fakes for the
tracker and the login entry: the real ones are never touched."""

from __future__ import annotations

import pytest

from dualsense_health import launch
from dualsense_health.monitor import autostart, control, lease, uninstall


@pytest.fixture
def fake(monkeypatch, tmp_path):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path / "data"))
    state = {"tracker": 1234, "login": True, "stopped": False, "app_open": False}

    def stop(**_kw):
        state.update(stopped=True, tracker=None, login=False)

    monkeypatch.setattr(control, "running_pid", lambda: state["tracker"])
    monkeypatch.setattr(control, "stop", stop)
    monkeypatch.setattr(autostart, "disable", lambda: state.update(login=False))
    monkeypatch.setattr(autostart, "is_enabled", lambda: state["login"])
    monkeypatch.setattr(lease, "app_is_open", lambda: state["app_open"])
    return state


def test_uninstall_stops_tracking_removes_the_login_entry_and_keeps_history(fake):
    from dualsense_health.storage.paths import data_dir

    (data_dir() / "history.sqlite").write_bytes(b"x")
    code, done = uninstall.run()
    assert code == 0 and fake["stopped"] and not fake["login"]
    assert (data_dir() / "history.sqlite").exists()  # the default keeps it (§59: a reinstall carries on)
    assert any("Kept your history" in d for d in done)


def test_remove_data_deletes_the_whole_folder(fake):
    from dualsense_health import applog
    from dualsense_health.storage.paths import data_dir

    d = data_dir()
    (d / "history.sqlite").write_bytes(b"x")
    (d / "backups" / "2026-12-14").mkdir(parents=True)
    applog.reset_for_tests()
    applog.setup("app")  # an open log file must not keep the folder alive
    try:
        code, done = uninstall.run(remove_data=True)
    finally:
        applog.reset_for_tests()
    assert code == 0 and not d.exists() and any("Deleted" in x for x in done)


def test_refuses_while_the_app_is_open(fake):
    fake["app_open"] = True
    code, done = uninstall.run(remove_data=True)
    assert code == uninstall.OPEN_APP and not fake["stopped"] and "close it first" in done[0]


def test_the_exe_has_an_uninstall_role(fake, monkeypatch):
    with pytest.raises(SystemExit) as e:
        launch.run(["--uninstall"])
    assert e.value.code == 0 and fake["stopped"]


def test_no_console_does_not_crash_the_uninstaller(fake, monkeypatch):
    import sys

    monkeypatch.setattr(sys, "stdout", None)
    assert uninstall.main([]) == 0


# ------------------------------------------------------------------------------------------ repair
@pytest.fixture
def entry(monkeypatch):
    state = {"now": None, "written": 0}
    monkeypatch.setattr(autostart, "registered", lambda: state["now"])
    monkeypatch.setattr(autostart, "enable", lambda: state.update(written=state["written"] + 1) or True)
    monkeypatch.setattr(autostart, "_win_command", lambda: r'"C:\Apps\DualHealth\DualHealth.exe" --tracker')
    monkeypatch.setattr(autostart, "_command", lambda: [r"C:\Apps\DualHealth\DualHealth.exe", "--tracker"])
    monkeypatch.delenv("DSH_SIMULATED", raising=False)
    return state


@pytest.mark.skipif(__import__("sys").platform not in ("win32", "darwin"), reason="login entries: Windows / macOS")
def test_a_login_entry_pointing_at_a_moved_app_is_repaired(entry):
    import sys

    entry["now"] = (r'"C:\Old place\DualHealth.exe" --tracker' if sys.platform == "win32"
                    else ["/old/DualHealth", "--tracker"])
    assert autostart.repair() and entry["written"] == 1


@pytest.mark.skipif(__import__("sys").platform not in ("win32", "darwin"), reason="login entries: Windows / macOS")
def test_a_correct_or_missing_entry_is_left_alone(entry, monkeypatch):
    import sys

    entry["now"] = None  # switched off: never created behind the person's back
    assert not autostart.repair()
    entry["now"] = autostart._win_command() if sys.platform == "win32" else autostart._command()
    assert not autostart.repair()
    monkeypatch.setenv("DSH_SIMULATED", "1")
    entry["now"] = "something else"
    assert not autostart.repair()
    assert entry["written"] == 0
