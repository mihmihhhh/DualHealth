"""DualHealth Lite, the parts that need no window: the edition switch, the build's data lists, one shared tracker.

The window itself (pages, shortcuts, chips, light pickers, no web engine) is tests/test_lite_ui.py, which runs a fresh
interpreter per edition because the page list is fixed when the window module is imported.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "src" / "dualsense_health"
sys.path.insert(0, str(ROOT / "packaging"))

from dualsense_health import edition, launch  # noqa: E402


# ------------------------------------------------------------------------------------------ the switch
def test_from_source_the_environment_decides(monkeypatch):
    monkeypatch.delenv("DSH_EDITION", raising=False)
    assert edition.name() == "full" and not edition.lite() and edition.app_name() == "DualHealth"
    monkeypatch.setenv("DSH_EDITION", "lite")
    assert edition.lite() and edition.app_name() == "DualHealth Lite" and edition.other_app_name() == "DualHealth"
    monkeypatch.setenv("DSH_EDITION", "nonsense")
    assert not edition.lite(), "anything but 'lite' is the full app"


def test_a_frozen_build_reads_its_own_marker_and_ignores_the_environment(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(edition, "__file__", str(tmp_path / "edition.py"))
    monkeypatch.setenv("DSH_EDITION", "lite")
    assert not edition.lite(), "no marker in a packaged build: the full app, whatever the environment says"
    (tmp_path / edition.FILE).write_text("lite\n", encoding="utf-8")
    monkeypatch.setenv("DSH_EDITION", "full")
    assert edition.lite(), "the marker the build wrote decides"
    (tmp_path / edition.FILE).write_text("full", encoding="utf-8")
    assert not edition.lite()


def test_the_two_editions_are_told_apart_by_name_and_taskbar_group(monkeypatch):
    monkeypatch.setenv("DSH_EDITION", "lite")
    lite = (edition.app_name(), edition.taskbar_id())
    monkeypatch.setenv("DSH_EDITION", "full")
    assert lite != (edition.app_name(), edition.taskbar_id())
    assert lite[1] != edition.taskbar_id(), "two open windows never merge into one taskbar button"


# ------------------------------------------------------------------------------------------ what each build ships
def _bundle():
    import bundle_data

    return bundle_data


def test_lite_data_leaves_out_the_model_and_the_viewers_web_files():
    bd = _bundle()
    full = bd.package_files(PKG)
    lite = bd.package_files(PKG, lite=True)
    dests = lambda files: {d.replace("\\", "/") for _s, d in files}  # noqa: E731
    assert any(d.endswith("view3d/web") or "/view3d/web/" in d for d in dests(full)), "the full app ships the viewer"
    assert any(d.endswith("assets/model") for d in dests(full)), "...and its model"
    for _src, dest in lite:
        d = dest.replace("\\", "/")
        assert "view3d/web" not in d and "assets/model" not in d, f"Lite must not ship {dest}"
    assert any("fonts" in d for d in dests(lite)), "the fonts, catalogs and icons stay"
    assert len(lite) < len(full)


def test_lite_excludes_the_web_engine_and_the_modules_that_need_it():
    bd = _bundle()
    names = set(bd.qt_excludes(lite=True))
    for m in ("QtWebEngineCore", "QtWebEngineWidgets", "QtWebChannel", "QtWebEngineQuick"):
        assert f"PySide6.{m}" in names
    assert not any("WebEngine" in n or "WebChannel" in n for n in bd.qt_excludes(lite=False)), \
        "the full app keeps them (the spec lists the others it never uses)"
    assert not bd.hidden_import_ok("dualsense_health.ui.view3d.widget", lite=True)
    assert not bd.hidden_import_ok("dualsense_health.ui.widgets.hero3d", lite=True)
    assert bd.hidden_import_ok("dualsense_health.ui.view3d.widget", lite=False)
    assert bd.hidden_import_ok("dualsense_health.ui.pages.audio_lights", lite=True)
    assert not bd.hidden_import_ok("dualsense_health.ui.view3d.demo_x", lite=False), "recording tools never ship"


def test_the_edition_marker_is_written_for_both_builds(tmp_path):
    bd = _bundle()
    src, dest = bd.edition_marker(tmp_path, lite=True)
    assert Path(src).read_text(encoding="utf-8").strip() == "lite" and dest == "dualsense_health"
    assert Path(src).name == edition.FILE
    src, _ = bd.edition_marker(tmp_path, lite=False)
    assert Path(src).read_text(encoding="utf-8").strip() == "full"


def test_every_module_lite_leaves_out_is_only_imported_where_the_full_app_asks_for_it():
    """If a Lite module started importing hero3d or the viewer at module level, the bundle (which leaves them out)
    would not start. Only the full-edition branches may name them."""
    import re

    bd = _bundle()
    left_out = [m.rsplit(".", 1)[-1] for m in bd.LITE_PY_EXCLUDED]
    pattern = re.compile(r"^\s*(from|import)\s+[\w.]*(" + "|".join(left_out) + r")\b", re.M)
    allowed = {"ui/pages/dashboard.py", "ui/main_window.py", "ui/smoke.py", "ui/widgets/hero3d.py",
               "ui/view3d/widget.py"}
    for f in PKG.rglob("*.py"):
        rel = f.relative_to(PKG).as_posix()
        if rel in allowed or rel.startswith("ui/view3d/"):
            continue
        assert not pattern.search(f.read_text(encoding="utf-8")), f"{rel} imports a module Lite does not ship"
    for rel in ("ui/pages/dashboard.py", "ui/main_window.py", "ui/smoke.py"):  # the guarded ones: never at module level
        for line in (PKG / rel).read_text(encoding="utf-8").splitlines():
            if line[:1] != " " and pattern.match(line):  # column 0 = module level; indented = inside a function/branch
                pytest.fail(f"{rel}: a top-level import of {line.strip()}; it must sit inside a full-edition branch")


# ------------------------------------------------------------------------------------------ one tracker, two apps
LITE_EXE = "/Applications/DualHealth Lite.app/Contents/MacOS/DualHealth"
FULL_EXE = "/Applications/DualHealth.app/Contents/MacOS/DualHealth"


def test_a_program_belongs_to_the_edition_its_folder_names():
    assert launch.program_edition(LITE_EXE) == "lite"
    assert launch.program_edition(FULL_EXE) == "full"
    assert launch.program_edition(r"C:\Users\x\AppData\Local\Programs\DualHealth Lite\DualHealth.exe") == "lite"
    assert launch.program_edition(r"C:\Users\x\AppData\Local\Programs\DualHealth\DualHealth.exe") == "full"


def test_the_windows_lite_exe_is_lite_wherever_it_runs_from():
    """Windows PC, 2026-12-15: the Lite exe is DualHealthLite.exe (no space). Run from its build folder or copied
    anywhere, that name was read as the full app, so Lite took its own login entry for the other edition's."""
    for path in (r"C:\Users\x\dualsense-health\dist\DualHealthLite\DualHealthLite.exe", r"D:\Apps\DualHealthLite.exe",
                 r"C:\Users\x\AppData\Local\Programs\DualHealth Lite\DualHealthLite.exe"):
        assert launch.program_edition(path) == "lite", path
    assert launch.program_edition(r"C:\Users\x\dualsense-health\dist\DualHealth\DualHealth.exe") == "full"
    assert launch.program_edition(r'"C:\Program Files\DualHealth Lite\DualHealthLite.exe"'.strip('"')) == "lite"


def test_the_login_entry_is_read_the_same_on_both_systems():
    assert launch.entry_program([FULL_EXE, "--tracker"]) == FULL_EXE
    assert launch.entry_program(r'"C:\Program Files\DualHealth Lite\DualHealth.exe" --tracker') == \
        r"C:\Program Files\DualHealth Lite\DualHealth.exe"
    assert launch.entry_program(r"C:\x\DualHealth.exe --tracker --data-dir D:\y") == r"C:\x\DualHealth.exe"
    assert launch.entry_program(None) is None and launch.entry_program([]) is None


def _fake_program(tmp_path, folder: str) -> str:
    exe = tmp_path / folder / "DualHealth"
    exe.parent.mkdir(parents=True)
    exe.write_text("x")
    return str(exe)


def test_an_entry_pointing_at_the_other_edition_is_left_alone(tmp_path):
    lite = _fake_program(tmp_path, "DualHealth Lite")
    full = _fake_program(tmp_path, "DualHealth")
    assert launch.entry_belongs_to_other_edition([lite, "--tracker"], "full")
    assert launch.entry_belongs_to_other_edition([full, "--tracker"], "lite")
    assert not launch.entry_belongs_to_other_edition([lite, "--tracker"], "lite"), "its own entry is not 'the other'"
    gone = [str(tmp_path / "Gone Lite" / "DualHealth"), "--tracker"]
    assert not launch.entry_belongs_to_other_edition(gone, "full"), "an entry whose program is gone is stale: repair it"


@pytest.fixture
def login_item(tmp_path, monkeypatch):
    """A macOS-style login entry in a scratch HOME (never the real one)."""
    from dualsense_health.monitor import autostart

    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("DSH_SIMULATED", raising=False)
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    return autostart


def _frozen_as(monkeypatch, exe: str, which: str):
    monkeypatch.setattr(sys, "executable", exe)
    monkeypatch.setenv("DSH_EDITION", which)
    monkeypatch.setattr(launch, "app_bundle", lambda: Path(exe).parents[2])
    monkeypatch.setattr(launch, "in_transient_location", lambda: False)


def test_repair_does_not_ping_pong_between_two_installed_editions(login_item, tmp_path, monkeypatch):
    autostart = login_item
    lite = _fake_program(tmp_path, "DualHealth Lite.app/Contents/MacOS")
    full = _fake_program(tmp_path, "DualHealth.app/Contents/MacOS")
    monkeypatch.setattr(edition, "name", lambda: "full")
    _frozen_as(monkeypatch, full, "full")
    monkeypatch.setattr(launch, "bundle_executable", lambda: full)
    assert autostart.enable()
    assert autostart.registered()[0] == full
    # the Lite app opens: the entry (the full app's) still works, so Lite leaves it as it is
    monkeypatch.setattr(edition, "name", lambda: "lite")
    monkeypatch.setattr(launch, "bundle_executable", lambda: lite)
    assert autostart.repair() is False
    assert autostart.registered()[0] == full
    # the full app is uninstalled: the entry is stale and the Lite app (the one still there) takes it over
    Path(full).unlink()
    assert autostart.repair() is True
    assert autostart.registered()[0] == lite


def test_a_moved_app_still_repairs_its_own_entry(login_item, tmp_path, monkeypatch):
    autostart = login_item
    old = str(tmp_path / "Old" / "DualHealth" / "DualHealth")  # gone
    new = _fake_program(tmp_path, "DualHealth.app/Contents/MacOS")
    monkeypatch.setattr(edition, "name", lambda: "full")
    _frozen_as(monkeypatch, old, "full")
    monkeypatch.setattr(launch, "bundle_executable", lambda: old)
    autostart.enable()
    monkeypatch.setattr(launch, "bundle_executable", lambda: new)
    assert autostart.repair() is True
    assert autostart.registered()[0] == new


def test_a_tracker_started_by_the_other_edition_counts_as_the_tracker(tmp_path, monkeypatch):
    """Lite and the full app share the data folder, so the pidfile: whichever started the tracker, the other sees it
    running and never starts a second one (two trackers would fight over the controller)."""
    from dualsense_health.monitor import control, tracker

    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("DSH_SIMULATED", raising=False)
    started = []

    def no_popen(*a, **k):
        started.append(a)
        pytest.fail("a second tracker was started")

    monkeypatch.setattr(control.subprocess, "Popen", no_popen)
    monkeypatch.setattr(control.autostart, "enable", lambda: True)

    class FakeProc:
        def __init__(self, pid):
            self.pid = pid

        def cmdline(self):
            return [LITE_EXE, "--tracker"]  # started by DualHealth Lite

    monkeypatch.setattr(control.psutil, "Process", FakeProc)
    control.pidfile().write_text("4242")
    for who in ("full", "lite"):
        monkeypatch.setenv("DSH_EDITION", who)
        assert control.running_pid() == 4242, "either edition's tracker command line is recognised"
        assert control.start_for_translator() == 4242
        assert tracker.claim_single_instance() is False, "a tracker started from either edition steps aside"
    assert started == []


def test_both_editions_share_one_data_folder_and_one_window_lock(tmp_path, monkeypatch):
    from dualsense_health.storage import paths
    from dualsense_health.ui import single_instance

    monkeypatch.delenv("DSH_DATA_DIR", raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    seen = set()
    for who in ("full", "lite"):
        monkeypatch.setenv("DSH_EDITION", who)
        seen.add((str(paths.data_dir()), single_instance.server_name()))
    assert len(seen) == 1, "same history and settings; opening the other edition brings the open window forward"


def test_only_one_edition_is_ever_installed_on_windows():
    """Owner, 2026-12-15: Lite and the full app never sit side by side (untested, and both are free). Each Inno setup
    looks for the OTHER edition's uninstall entry ({AppId}_is1) and removes it first, keeping the shared data."""
    import re

    iss = (Path(__file__).resolve().parents[1] / "packaging" / "windows" / "DualHealth.iss").read_text(encoding="utf-8")
    lite, full = iss.split("#else", 1)[0].split("#ifdef Lite", 1)[1], iss.split("#else", 1)[1].split("#endif", 1)[0]

    def grab(block, name):
        return re.search(rf'#define {name} "([^"]+)"', block).group(1)

    for me, other in ((lite, full), (full, lite)):
        assert grab(me, "OtherKey") == grab(other, "AppGuid").replace("{{", "{") + "_is1"
        assert grab(me, "OtherName") == grab(other, "AppName")
    assert grab(lite, "AppGuid") != grab(full, "AppGuid")
    code = iss[iss.index("[Code]"):]
    assert "function InitializeSetup(): Boolean;" in code
    assert "'{#OtherKey}'" in code and "/VERYSILENT /SUPPRESSMSGBOXES" in code
    assert "--remove-data" not in code.split("function InitializeUninstall")[0]  # replacing never deletes the history
    # the other uninstaller keeps the history when silent: its question's default (what /SUPPRESSMSGBOXES picks) is No
    assert "MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES" in code
