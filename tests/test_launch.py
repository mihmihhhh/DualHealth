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
    spec = (root / "packaging" / "bundle_data.py").read_text(encoding="utf-8")  # shared by both specs
    kept = ast.literal_eval(re.search(r"MODELS_KEPT = (\{[^}]*\})", spec).group(1))
    widget = (root / "src" / "dualsense_health" / "ui" / "view3d" / "widget.py").read_text(encoding="utf-8")
    loaded = set(re.findall(r'"(?:/model/)?([\w.-]+\.glb)"', widget))
    assert loaded and loaded <= kept, loaded - kept
    model_dir = root / "src" / "dualsense_health" / "ui" / "assets" / "model"
    assert all((model_dir / name).is_file() for name in kept)


def test_the_bundle_ships_the_2k_model_and_never_the_4k_one():
    """The shipped dualsense.glb has 2K textures (10 MB; tools/model3d/shrink_textures.py). The 4K original is the
    optional download (assets/model-hd/, outside the package, published as a GitHub release asset) and must not be
    picked up by the spec's package_files()."""
    import json
    import struct
    from pathlib import Path

    from PySide6.QtGui import QImage

    root = Path(__file__).resolve().parents[1]
    shipped = root / "src" / "dualsense_health" / "ui" / "assets" / "model" / "dualsense.glb"
    hd = root / "assets" / "model-hd" / "dualsense_4k.glb"
    assert hd.is_file() and not hd.is_relative_to(root / "src")  # kept in the repo, outside the package
    assert shipped.stat().st_size < 12_000_000 < hd.stat().st_size

    def biggest_texture(path: Path) -> int:
        b = path.read_bytes()
        jlen = struct.unpack_from("<I", b, 12)[0]
        gj = json.loads(b[20:20 + jlen])
        bin0 = 20 + jlen + 8
        sides = []
        for im in gj["images"]:
            v = gj["bufferViews"][im["bufferView"]]
            q = QImage.fromData(b[bin0 + v.get("byteOffset", 0): bin0 + v.get("byteOffset", 0) + v["byteLength"]])
            sides.append(max(q.width(), q.height()))
        return max(sides)

    assert biggest_texture(shipped) == 2048
    assert biggest_texture(hd) == 4096
    for spec_path in ("windows", "macos"):
        spec = (root / "packaging" / spec_path / "DualHealth.spec").read_text(encoding="utf-8")
        assert "model-hd" not in spec and "4k" not in spec.lower()
    shared = (root / "packaging" / "bundle_data.py").read_text(encoding="utf-8")
    assert "model-hd" not in shared and "4k" not in shared.lower()
    assert not list((shipped.parent).glob("*4k*"))
