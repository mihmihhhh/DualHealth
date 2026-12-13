"""One executable, three roles (§71): the frozen app starts its tracker and games checker with switches."""

from __future__ import annotations

import sys

from dualsense_health import launch


def test_from_source_children_use_python_m(monkeypatch):
    monkeypatch.delattr(sys, "frozen", raising=False)
    assert launch.child_command(launch.TRACKER, executable="py") == ["py", "-m", "dualsense_health.monitor"]
    assert launch.child_command(launch.GAMES_CHECK, "--live", "12", executable="py") == \
        ["py", "-m", "dualsense_health.diagnostics.system_detect", "--live", "12"]


def test_frozen_children_use_switches_on_the_same_exe(monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    exe = r"C:\Program Files\DualHealth\DualHealth.exe"
    monkeypatch.setattr(sys, "executable", exe)
    assert launch.child_command(launch.TRACKER) == [exe, "--tracker"]
    assert launch.child_command(launch.GAMES_CHECK, "--live", "12") == [exe, "--games-check", "--live", "12"]


def test_a_tracker_is_recognised_either_way():
    assert launch.is_tracker_cmdline(["python", "-m", "dualsense_health.monitor"])
    assert launch.is_tracker_cmdline([r"C:\x\DualHealth.exe", "--tracker"])
    assert not launch.is_tracker_cmdline([r"C:\x\DualHealth.exe"])  # the app itself
    assert not launch.is_tracker_cmdline(["--tracker"])  # the program name alone never counts


def test_run_dispatches_by_the_first_argument(monkeypatch):
    from dualsense_health.diagnostics import system_detect
    from dualsense_health.monitor import tracker
    from dualsense_health.ui import main_window

    seen = []
    monkeypatch.setattr(tracker, "main", lambda argv: seen.append(("tracker", argv)))
    monkeypatch.setattr(system_detect, "main", lambda argv: seen.append(("games", argv)))
    monkeypatch.setattr(main_window, "main", lambda: seen.append(("app", None)))
    launch.run(["--tracker", "--data-dir", "D:\\x"])
    launch.run(["--games-check", "--live", "12"])
    launch.run(["--simulate", "offset"])
    assert seen == [("tracker", ["--data-dir", "D:\\x"]), ("games", ["--live", "12"]), ("app", None)]


def test_frozen_login_item_runs_the_exe_not_pythonw(monkeypatch):
    from dualsense_health.monitor import autostart

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", r"C:\Apps\DualHealth\DualHealth.exe")
    assert autostart._command() == [r"C:\Apps\DualHealth\DualHealth.exe", "--tracker"]


def test_the_bundle_keeps_every_model_the_viewer_loads():
    """The spec ships only the models in MODELS_KEPT (the rest are old versions). If the 3D viewer starts loading
    another file, the packaged app would show no controller: keep the two lists in step."""
    import ast
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    spec = (root / "packaging" / "windows" / "DualHealth.spec").read_text(encoding="utf-8")
    kept = ast.literal_eval(re.search(r"MODELS_KEPT = (\{[^}]*\})", spec).group(1))
    widget = (root / "src" / "dualsense_health" / "ui" / "view3d" / "widget.py").read_text(encoding="utf-8")
    loaded = set(re.findall(r'"(?:/model/)?([\w.-]+\.glb)"', widget))
    assert loaded and loaded <= kept, loaded - kept
    model_dir = root / "src" / "dualsense_health" / "ui" / "assets" / "model"
    assert all((model_dir / name).is_file() for name in kept)
