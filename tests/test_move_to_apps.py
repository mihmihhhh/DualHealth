"""Opened from its installer on a Mac (owner, 2026-12-15: "the app is just jumping"): the app says so at once and shows
where to drag it, instead of a Dock icon bouncing while macOS checks a temporary copy."""

from __future__ import annotations

import inspect
import sys
from pathlib import Path

import pytest

from dualsense_health import launch
from dualsense_health.ui import move_to_apps

DMG = "/Volumes/DualHealth/DualHealth.app/Contents/MacOS/DualHealth"
TRANSLOCATED = "/private/var/folders/x/AppTranslocation/ABC/d/DualHealth.app/Contents/MacOS/DualHealth"
INSTALLED = "/Applications/DualHealth.app/Contents/MacOS/DualHealth"


@pytest.fixture
def mac_app(monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.delenv(move_to_apps.OK_ENV, raising=False)

    def at(exe: str) -> None:
        monkeypatch.setattr(sys, "executable", exe)

    return at


@pytest.mark.parametrize("exe", [DMG, TRANSLOCATED])
def test_opened_from_the_installer_is_noticed(mac_app, exe):
    mac_app(exe)
    assert move_to_apps.from_installer()


def test_an_installed_app_is_left_alone(mac_app):
    mac_app(INSTALLED)
    assert not move_to_apps.from_installer()


def test_after_open_anyway_it_does_not_ask_again(mac_app, monkeypatch):
    mac_app(DMG)
    monkeypatch.setenv(move_to_apps.OK_ENV, "1")
    assert not move_to_apps.from_installer()


def test_never_on_windows_or_from_source(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    assert not move_to_apps.from_installer()
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(sys, "frozen", False, raising=False)
    assert not move_to_apps.from_installer()


def test_show_applications_opens_finder_on_both(mac_app, monkeypatch):
    mac_app(DMG)
    calls = []
    monkeypatch.setattr(move_to_apps.subprocess, "run", lambda cmd, check=False: calls.append(cmd))
    move_to_apps.show_applications()
    assert calls == [["open", "/Applications"], ["open", "-R", "/Volumes/DualHealth/DualHealth.app"]]


def test_a_translocated_copy_finds_its_installer_volume(mac_app, monkeypatch, tmp_path):
    mac_app(TRANSLOCATED)
    (tmp_path / "DualHealth" / "DualHealth.app").mkdir(parents=True)
    real = Path
    monkeypatch.setattr(move_to_apps, "Path", lambda p: real(tmp_path) if p == "/Volumes" else real(p))
    assert move_to_apps.installer_copy() == tmp_path / "DualHealth" / "DualHealth.app"


def test_choosing_move_opens_finder_and_quits(mac_app, monkeypatch):
    pytest.importorskip("PySide6")
    from dualsense_health.ui import design

    mac_app(DMG)
    shown = []
    monkeypatch.setattr(design, "ask", lambda *a, **k: True)
    monkeypatch.setattr(move_to_apps, "show_applications", lambda: shown.append(True))
    with pytest.raises(SystemExit) as out:
        move_to_apps.offer()
    assert out.value.code == 0 and shown == [True]


def test_open_anyway_restarts_with_the_question_answered(mac_app, monkeypatch):
    pytest.importorskip("PySide6")
    from dualsense_health.ui import design

    mac_app(DMG)
    restarted = []
    monkeypatch.setattr(design, "ask", lambda *a, **k: False)
    monkeypatch.setattr(move_to_apps.os, "execv", lambda exe, argv: restarted.append((exe, argv)))
    move_to_apps.offer()
    assert restarted and restarted[0][0] == DMG
    assert move_to_apps.os.environ.get(move_to_apps.OK_ENV) == "1"
    move_to_apps.os.environ.pop(move_to_apps.OK_ENV, None)


def test_the_question_comes_before_the_app_loads():
    src = inspect.getsource(launch.run)
    assert src.index("move_to_apps.from_installer()") < src.index("from .ui.main_window import main")
