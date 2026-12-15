"""The Mac bundle (packaging/macos/DualHealth.spec, tools/macos/build.sh): what the spec ships, what its Info.plist
says, and how the frozen app finds itself for the login item. Nothing here builds the app (that's tools/macos/build.sh);
it reads the spec and the shared file list, and mocks `sys.frozen` / `sys.executable` for the frozen paths."""

from __future__ import annotations

import plistlib
import re
import struct
import sys
from pathlib import Path

import pytest

from dualsense_health import __version__, launch
from dualsense_health.monitor import autostart

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "src" / "dualsense_health"
SPEC = (ROOT / "packaging" / "macos" / "DualHealth.spec").read_text(encoding="utf-8")
BUILD = (ROOT / "tools" / "macos" / "build.sh").read_text(encoding="utf-8")
APP_EXE = "/Applications/DualHealth.app/Contents/MacOS/DualHealth"


def _bundle_data():
    sys.path.insert(0, str(ROOT / "packaging"))
    try:
        import bundle_data
    finally:
        sys.path.remove(str(ROOT / "packaging"))
    return bundle_data


def _mac_files() -> list[tuple[str, str]]:
    bd = _bundle_data()
    return bd.package_files(PKG, skip_suffixes=bd.WINDOWS_ONLY_SUFFIXES)


def _dests(files):
    return {Path(src).relative_to(PKG).as_posix() for src, _ in files}


# ----------------------------------------------------------------------------------------------- bundle contents
def test_the_mac_bundle_carries_what_the_app_loads_at_run_time():
    got = _dests(_mac_files())
    assert "ui/assets/model/dualsense.glb" in got  # the 2K model the viewer loads
    assert any(g.startswith("ui/view3d/web/") and g.endswith("viewer.html") for g in got)  # the viewer's web files
    assert any(g.startswith("ui/view3d/web/vendor/three/") for g in got)
    catalogs = {p.name for p in (PKG / "i18n" / "catalogs").glob("*.json")}
    assert len(catalogs) >= 11 and all(f"i18n/catalogs/{c}" in got for c in catalogs), "an i18n catalog is missing"
    fonts = {p.name for p in (PKG / "ui" / "assets" / "fonts").glob("*.ttf")}
    assert fonts and all(f"ui/assets/fonts/{f}" in got for f in fonts)
    assert "native/LICENSE-opus.txt" in got  # libopus's licence travels with the library the spec adds


def test_the_mac_bundle_has_no_windows_files_and_the_same_model_as_windows():
    mac = _dests(_mac_files())
    assert not [g for g in mac if g.endswith((".dll", ".exe"))]
    windows = _dests(_bundle_data().package_files(PKG))
    assert windows - mac == {"native/ViGEmClient.dll", "native/libopus-0.dll"}  # the only difference
    assert mac <= windows
    assert not [g for g in mac if "4k" in g.lower() or "model-hd" in g]
    models = sorted(g for g in mac if g.startswith("ui/assets/model/"))
    assert models == ["ui/assets/model/CREDITS.md", "ui/assets/model/dualsense.glb"]


def test_the_mac_bundle_carries_the_same_licences_as_windows():
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import collect_licenses
    finally:
        sys.path.remove(str(ROOT / "tools"))
    names = {Path(src).name for src, dest in collect_licenses.datas() if dest.startswith("licenses")}
    assert {"LICENSE", "THIRD_PARTY_NOTICES.md", "CREDITS.md", "LGPL-3.0.txt", "GPL-3.0.txt"} <= names
    assert "collect_licenses import datas as licence_files" in SPEC and "licence_files()" in SPEC
    assert "bundle_data import" in SPEC  # the same file list as the Windows spec, not a copy that can drift


def test_the_spec_never_excludes_a_qt_module_the_app_imports():
    excluded = set(re.findall(r'"(Qt\w+)"', SPEC[SPEC.index("UNUSED_QT"):SPEC.index("EXCLUDES = ")]))
    used = set()
    lite_used = set()  # what the files DualHealth Lite ships import (all but the two it leaves out)
    bd = _bundle_data()
    left_out = {m.replace("dualsense_health.", "").replace(".", "/") + ".py" for m in bd.LITE_PY_EXCLUDED}
    for f in PKG.rglob("*.py"):
        found = set(re.findall(r"PySide6\.(Qt\w+)", f.read_text(encoding="utf-8")))
        used |= found
        if f.relative_to(PKG).as_posix() not in left_out:
            lite_used |= found
    assert used and not (used & excluded), used & excluded
    assert {"QtWebEngineCore", "QtWebEngineWidgets", "QtWebChannel"} <= used  # the full version needs the viewer's Qt
    web = set(bd.WEB_QT)
    assert {"QtWebEngineCore", "QtWebEngineWidgets", "QtWebChannel"} <= web  # what Lite drops
    assert not (lite_used & web), lite_used & web  # Lite never imports a module its build leaves out


def test_the_spec_has_a_lite_flavour_that_the_full_build_does_not_trip():
    assert 'os.environ.get("DSH_BUNDLE", "full")' in SPEC and "LITE = FLAVOUR" in SPEC
    assert "package_files(PKG, skip_suffixes=NATIVE_SKIP, lite=LITE)" in SPEC  # the viewer's files and the model: out
    assert "EXCLUDES += qt_excludes(LITE)" in SPEC and "hidden_import_ok(n, LITE)" in SPEC
    assert "edition_marker(" in SPEC  # the app learns its edition from the file the build wrote
    bd = _bundle_data()
    assert ("ui", "view3d", "web") in bd.LITE_SKIPPED_DIRS and ("ui", "assets", "model") in bd.LITE_SKIPPED_DIRS
    assert 'BUNDLE_ID = "app.dualhealth.DualHealthLite" if LITE' in SPEC
    assert 'APP_NAME = "DualHealth Lite" if LITE' in SPEC


def test_pyobjc_is_bundled_on_the_mac_because_the_app_uses_it():
    for mod in ("objc", "Foundation", "AppKit", "GameController"):
        assert f'"{mod}"' in SPEC
    assert '"AppKit"' not in SPEC[SPEC.index("EXCLUDES = "):SPEC.index("NATIVE_SKIP")]


# ----------------------------------------------------------------------------------------------- Info.plist
def test_the_info_plist_names_the_app_and_says_why_it_needs_bluetooth():
    assert 'bundle_identifier=BUNDLE_ID' in SPEC and '"app.dualhealth.DualHealth"' in SPEC
    assert re.search(r'"CFBundleName": APP_NAME', SPEC)
    assert 'APP_NAME = "DualHealth Lite" if LITE else "DualHealth"' in SPEC
    for key in ("CFBundleShortVersionString", "CFBundleVersion"):
        assert f'"{key}": VERSION' in SPEC
    assert 'VERSION = re.search(r\'__version__' in SPEC  # read from the package, never typed twice
    assert '"NSHighResolutionCapable": True' in SPEC
    assert re.search(r'"LSMinimumSystemVersion": MIN_MACOS', SPEC) and re.search(r'MIN_MACOS = "\d+\.\d+"', SPEC)
    why = re.search(r'"NSBluetoothAlwaysUsageDescription":\s*"([^"]+)"', SPEC).group(1)
    assert "Bluetooth" in why and "DualSense" in why and len(why) < 140  # plain words, one sentence
    assert "Input Monitoring" in SPEC  # no plist key exists for it; the spec says why


def test_the_icon_is_a_real_icns_with_the_retina_sizes():
    data = (ROOT / "packaging" / "macos" / "DualHealth.icns").read_bytes()
    assert data[:4] == b"icns" and struct.unpack(">I", data[4:8])[0] == len(data)
    kinds, i = [], 8
    while i < len(data):
        kind, size = data[i:i + 4].decode("ascii"), struct.unpack(">I", data[i + 4:i + 8])[0]
        assert data[i + 8:i + 16] == b"\x89PNG\r\n\x1a\n", kind
        kinds.append(kind)
        i += size
    assert {"ic07", "ic08", "ic09", "ic10", "ic14"} <= set(kinds)  # 128 up to 1024 px
    assert "DualHealth.icns" in SPEC


def test_plist_survives_plistlib_round_trip_of_the_spec_keys():
    """The Info.plist is plain data; make sure the keys the spec writes are values plistlib accepts."""
    block = SPEC[SPEC.index("info_plist={"):]
    keys = re.findall(r'^\s+"((?:CF|LS|NS)\w+)":', block, re.M)
    assert {"CFBundleName", "CFBundleIdentifier"} - set(keys) == {"CFBundleIdentifier"}  # identifier is a BUNDLE arg
    plistlib.dumps({k: "x" for k in keys})


# ----------------------------------------------------------------------------------------------- build script
def test_build_script_signs_ad_hoc_names_the_version_and_never_notarises():
    assert "codesign --force --deep -s -" in BUILD
    assert "notarytool submit" not in BUILD and "stapler staple" not in BUILD  # needs the owner's Apple account
    assert "ln -s /Applications" in BUILD and "hdiutil create" in BUILD and "-format ULMO" in BUILD
    assert "--smoke-test" in BUILD  # the built app checks itself before the .dmg is made
    assert "DualHealth-${VERSION}-mac-" in BUILD and "DualHealth-mac.dmg" in BUILD
    assert "~/Library" not in BUILD and "launchctl" not in BUILD  # a build never touches login items


def test_release_doc_has_the_exact_notarisation_steps():
    doc = (ROOT / "docs" / "RELEASE_MAC.md").read_text(encoding="utf-8")
    for needle in ("Developer ID Application", "notarytool submit", "--keychain-profile", "stapler staple",
                   "spctl --assess", "right-click", "entitlements.plist"):
        assert needle in doc, needle


def test_the_smoke_test_is_wired_and_refuses_a_real_data_folder(monkeypatch, capsys):
    from dualsense_health.ui import smoke

    monkeypatch.delenv("DSH_DATA_DIR", raising=False)
    assert smoke.main([]) == 2 and "DSH_DATA_DIR" in capsys.readouterr().err  # never runs against real data
    assert launch.SMOKE == "--smoke-test"
    seen = []
    monkeypatch.setattr(smoke, "main", lambda argv: seen.append(argv) or 0)
    with pytest.raises(SystemExit) as e:
        launch.run(["--smoke-test", "healthy"])
    assert e.value.code == 0 and seen == [["healthy"]]


# ----------------------------------------------------------------------------------------------- frozen paths
@pytest.fixture
def frozen_mac(monkeypatch):
    if sys.platform != "darwin":  # POSIX paths and os.getuid: a pretend Mac bundle only means something on a Mac
        pytest.skip("macOS bundle paths (Windows PC, 2026-12-15: '\\Applications\\…' and no os.getuid)")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", "/Applications/DualHealth.app/Contents/Frameworks", raising=False)
    monkeypatch.setattr(sys, "executable", APP_EXE)
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.delenv("DSH_SIMULATED", raising=False)
    monkeypatch.delenv("DSH_DATA_DIR", raising=False)


def test_the_frozen_app_finds_its_bundle_and_executable(frozen_mac):
    assert launch.app_bundle() == Path("/Applications/DualHealth.app")
    assert launch.bundle_executable() == APP_EXE
    assert not launch.in_transient_location()


def test_from_source_there_is_no_bundle(monkeypatch):
    monkeypatch.delattr(sys, "frozen", raising=False)
    monkeypatch.setattr(sys, "executable", "/usr/bin/python3")
    assert launch.app_bundle() is None and launch.bundle_executable() == "/usr/bin/python3"
    assert not launch.in_transient_location()


def test_a_frozen_exe_outside_a_bundle_is_not_a_bundle(monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    for exe in ("/opt/dualhealth/DualHealth", "/Applications/DualHealth.app/DualHealth",
                "/Applications/Thing.app/Contents/Frameworks/DualHealth"):
        monkeypatch.setattr(sys, "executable", exe)
        assert launch.app_bundle() is None, exe


def test_the_login_item_runs_the_bundle_executable_with_the_tracker_argument(frozen_mac):
    assert autostart._command() == [APP_EXE, "--tracker"]


def test_the_login_item_follows_the_app_when_it_lives_in_another_folder(frozen_mac, monkeypatch):
    exe = "/Users/me/Apps/DualHealth.app/Contents/MacOS/DualHealth"
    monkeypatch.setattr(sys, "executable", exe)
    assert autostart._command() == [exe, "--tracker"]
    assert launch.child_command(launch.TRACKER, executable=launch.bundle_executable()) == [exe, "--tracker"]


def test_enable_writes_a_launch_agent_pointing_into_the_bundle(frozen_mac, monkeypatch, tmp_path):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))  # never the real ~/Library/LaunchAgents
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path / "data"))
    assert autostart.enable() is True
    p = tmp_path / "Library" / "LaunchAgents" / f"{autostart.LABEL}.plist"
    got = plistlib.loads(p.read_bytes())
    assert got["ProgramArguments"] == [APP_EXE, "--tracker"] and got["RunAtLoad"] is True
    assert got["EnvironmentVariables"] == {"DSH_DATA_DIR": str(tmp_path / "data")}
    assert autostart.registered() == [APP_EXE, "--tracker"]
    assert autostart.repair() is False  # already right: untouched
    monkeypatch.setattr(sys, "executable", "/Users/me/Apps/DualHealth.app/Contents/MacOS/DualHealth")
    assert autostart.repair() is True  # the app moved: the entry follows it
    assert autostart.registered() == ["/Users/me/Apps/DualHealth.app/Contents/MacOS/DualHealth", "--tracker"]
    autostart.disable()
    assert not p.exists()


@pytest.mark.parametrize("exe", ["/Volumes/DualHealth/DualHealth.app/Contents/MacOS/DualHealth",
                                 "/private/var/folders/x/AppTranslocation/ABC/d/DualHealth.app/Contents/MacOS/DualHealth"])
def test_no_login_item_from_a_disk_image_or_a_translocated_copy(frozen_mac, monkeypatch, tmp_path, exe):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.setattr(sys, "executable", exe)
    assert launch.in_transient_location()
    assert autostart.enable() is False  # it would point at a path that is gone after the next restart
    assert not (tmp_path / "Library").exists()


def test_a_transient_run_never_overwrites_a_good_entry(frozen_mac, monkeypatch, tmp_path):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    assert autostart.enable() is True  # the installed copy registers
    before = (tmp_path / "Library" / "LaunchAgents" / f"{autostart.LABEL}.plist").read_bytes()
    monkeypatch.setattr(sys, "executable", "/Volumes/DualHealth/DualHealth.app/Contents/MacOS/DualHealth")
    assert autostart.repair() is False
    assert (tmp_path / "Library" / "LaunchAgents" / f"{autostart.LABEL}.plist").read_bytes() == before


def test_the_simulator_never_registers_a_login_item_in_a_bundle(frozen_mac, monkeypatch, tmp_path):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.setenv("DSH_SIMULATED", "1")
    assert autostart.enable() is False and not (tmp_path / "Library").exists()


def test_licences_resolve_inside_the_bundle(frozen_mac, monkeypatch, tmp_path):
    """The packaged app keeps `licenses/` and the package side by side under sys._MEIPASS (the Windows _internal
    layout); about.licences_dir() looks next to the package, so a bundle-shaped tree must be found."""
    from dualsense_health import about

    root = tmp_path / "DualHealth.app" / "Contents" / "Frameworks"
    (root / "licenses").mkdir(parents=True)
    (root / "dualsense_health").mkdir()
    monkeypatch.setattr(about, "__file__", str(root / "dualsense_health" / "about.py"))
    assert about.licences_dir() == (root / "licenses").resolve()


# ----------------------------------------------------------------------------------------------- the built app
BUILT = ROOT / "dist" / "DualHealth.app"
built_only = pytest.mark.skipif(not BUILT.is_dir() or sys.platform != "darwin",
                                reason="run tools/macos/build.sh first (a Mac, dist/DualHealth.app)")


@built_only
def test_the_built_app_has_the_plist_the_spec_describes():
    info = plistlib.loads((BUILT / "Contents" / "Info.plist").read_bytes())
    assert info["CFBundleName"] == "DualHealth" and info["CFBundleIdentifier"] == "app.dualhealth.DualHealth"
    assert info["CFBundleShortVersionString"] == __version__ and info["CFBundleExecutable"] == "DualHealth"
    assert info["NSHighResolutionCapable"] is True and info["LSMinimumSystemVersion"]
    assert "Bluetooth" in info["NSBluetoothAlwaysUsageDescription"]
    assert (BUILT / "Contents" / "Resources" / "DualHealth.icns").is_file()


@built_only
def test_the_built_app_ships_the_model_viewer_catalogs_licences_and_libraries():
    res = BUILT / "Contents" / "Resources"
    assert (res / "dualsense_health/ui/assets/model/dualsense.glb").stat().st_size < 12_000_000  # the 2K one
    assert not list(res.glob("dualsense_health/ui/assets/model/*4k*"))
    assert (res / "dualsense_health/ui/view3d/web/viewer.html").is_file()
    assert len(list((res / "dualsense_health/i18n/catalogs").glob("*.json"))) >= 11
    assert (res / "licenses/LGPL-3.0.txt").is_file() and (res / "dualsense_health/native/LICENSE-opus.txt").is_file()
    frameworks = BUILT / "Contents" / "Frameworks"
    assert (frameworks / "dualsense_health/native/libopus.0.dylib").is_file()  # libopus: the Bluetooth speaker
    assert (frameworks / "sdl2dll/dll/libSDL2.dylib").is_file()  # the games check
    assert (frameworks / "PySide6/Qt/lib/QtWebEngineCore.framework").is_dir()  # the 3D view
    assert not list(frameworks.rglob("*.dll"))
    assert not list(frameworks.glob("PySide6/Qt/lib/Qt3D*")) and not list(frameworks.glob("PySide6/Qt/lib/QtQuick3D*"))


@built_only
def test_the_built_app_has_no_broken_links_and_a_valid_signature():
    import subprocess

    broken = [p for p in BUILT.rglob("*") if p.is_symlink() and not p.exists()]
    assert not broken, broken[:3]
    ok = subprocess.run(["codesign", "--verify", "--deep", "--strict", str(BUILT)], capture_output=True, text=True)
    assert ok.returncode == 0, ok.stderr
