"""Will games see it? (§45): the game scanner on realistic program files, and the layer checker's parsing and UI.
Stress cases: broken, empty, unreadable, huge and looping folders never crash or hang the scanner."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from dualsense_health.diagnostics import game_support as gs
from dualsense_health.diagnostics import system_detect as sd
from tests.pe_builder import build_pe

K32 = {"kernel32.dll": ["ExitProcess"]}


def game(tmp_path: Path, files: dict[str, bytes]) -> Path:
    root = tmp_path / "Game"
    for rel, data in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    return root


# ------------------------------------------------------------------------------------------ verdicts
@pytest.mark.parametrize("files, verdict", [
    ({"game.exe": build_pe({"xinput1_4.dll": ["XInputGetState"], **K32})}, "xinput"),
    ({"game.exe": build_pe({"XINPUT1_3.dll": ["XInputGetState"]})}, "xinput"),  # case doesn't matter
    ({"game.exe": build_pe({"xinput9_1_0.dll": ["XInputGetState"]})}, "xinput"),
    ({"game.exe": build_pe({"dinput8.dll": ["DirectInput8Create"], **K32})}, "dinput"),
    ({"game.exe": build_pe({"gameinput.dll": ["GameInputCreate"]})}, "native"),  # GameInput v2+ knows it
    ({"game.exe": build_pe(K32, b"Windows.Gaming.Input")}, "xinput"),
    ({"game.exe": build_pe(K32), "SDL2.dll": build_pe(K32, b"SDL version 2.30.1", dll=True)}, "native"),
    ({"game.exe": build_pe(K32), "SDL3.dll": build_pe(K32, dll=True)}, "native"),
    ({"game.exe": build_pe({"xinput1_4.dll": ["XInputGetState"]}),
      "SDL2.dll": build_pe(K32, b"SDL version 2.0.10", dll=True)}, "xinput"),  # SDL too old: XInput rules
    ({"game.exe": build_pe(K32), "SDL2.dll": build_pe(K32, b"SDL version 2.0.12", dll=True)}, "dinput"),
    ({"bin/game.exe": build_pe(K32, b"...libScePad..."), "bin/libScePad.dll": build_pe(K32, dll=True)}, "native"),
    ({"game.exe": build_pe({"xinput1_4.dll": ["XInputGetState"]}, b"DualSense")}, "native"),
    ({"game.exe": build_pe({"xinput1_4.dll": ["XInputGetState"]}, b"ISteamInput"),
      "steam_api64.dll": build_pe(K32, dll=True)}, "steam"),
    ({"game.exe": build_pe(K32)}, "unknown"),
    ({"readme.txt": b"hello"}, "unknown"),
])
def test_verdicts(tmp_path, files, verdict):
    rep = gs.scan(game(tmp_path, files))
    assert rep.verdict == verdict, (rep.title, rep.evidence)
    assert rep.title and (rep.detail or rep.verdict == "unknown")


def test_xinput_game_on_steam_points_to_steam_input(tmp_path):
    rep = gs.scan(game(tmp_path, {"game.exe": build_pe({"xinput1_4.dll": ["XInputGetState"]}),
                                  "steam_api64.dll": build_pe(K32, dll=True)}))
    assert rep.verdict == "xinput" and "Steam Input is the easy route" in rep.tip


def test_sdl_own_strings_dont_count_as_the_game_naming_the_dualsense(tmp_path):
    rep = gs.scan(game(tmp_path, {"SDL2.dll": build_pe(K32, b"DualSense PS5 Controller SDL version 2.0.10",
                                                       dll=True)}))
    assert rep.verdict == "dinput", "an old SDL that names the DualSense still can't drive it"


def test_a_single_exe_can_be_scanned(tmp_path):
    root = game(tmp_path, {"game.exe": build_pe({"xinput1_4.dll": ["XInputGetState"]})})
    assert gs.scan(root / "game.exe").verdict == "xinput"


def test_missing_path(tmp_path):
    rep = gs.scan(tmp_path / "nope")
    assert rep.verdict == "unknown" and rep.title == "Not found"


# ------------------------------------------------------------------------------------------ stress
def test_garbage_empty_and_truncated_programs_never_crash(tmp_path):
    good = build_pe({"xinput1_4.dll": ["XInputGetState"]})
    rep = gs.scan(game(tmp_path, {"a.exe": os.urandom(5000), "b.dll": b"", "c.exe": b"MZ" + os.urandom(200),
                                  "d.exe": good[: len(good) // 2], "e.exe": good}))
    assert rep.verdict == "xinput" and rep.files_scanned == 5


def test_unreadable_file_is_skipped(tmp_path):
    root = game(tmp_path, {"locked.exe": build_pe({"dinput8.dll": ["X"]}), "game.exe": build_pe({"xinput1_4.dll":
                                                                                                 ["X"]})})
    (root / "locked.exe").chmod(0)
    try:
        assert gs.scan(root).verdict == "xinput"
    finally:
        (root / "locked.exe").chmod(0o644)


def test_huge_folder_is_capped_and_fast(tmp_path):
    root = tmp_path / "Huge"
    root.mkdir()
    stub = build_pe(K32)
    for i in range(3000):
        (root / f"mod{i:04}.dll").write_bytes(stub)
    t = time.monotonic()
    rep = gs.scan(root)
    assert rep.files_scanned == gs.MAX_FILES and time.monotonic() - t < 30  # ~2 s normally; a hang guard


def test_symlink_loops_and_deep_trees_never_hang(tmp_path):
    root = game(tmp_path, {"game.exe": build_pe({"xinput1_4.dll": ["X"]})})
    (root / "loop").symlink_to(root, target_is_directory=True)
    deep = root
    for i in range(40):  # one-letter names: 40 deep stays under Windows' 260-character path limit (§70)
        deep = deep / str(i % 10)
    deep.mkdir(parents=True)
    (deep / "hidden.exe").write_bytes(build_pe({"dinput8.dll": ["X"]}))
    t = time.monotonic()
    rep = gs.scan(root)
    assert rep.verdict == "xinput" and time.monotonic() - t < 10


def test_a_gigabyte_file_is_searched_in_place(tmp_path):
    root = game(tmp_path, {"game.exe": build_pe({"xinput1_4.dll": ["X"]})})
    big = root / "data.dll"
    with open(big, "wb") as f:  # sparse: 1 GB on paper, nothing on disk
        f.truncate(1 << 30)
    t = time.monotonic()
    rep = gs.scan(root)
    assert rep.verdict == "xinput" and time.monotonic() - t < 15


@pytest.mark.skipif(sys.platform != "darwin" or not shutil.which("clang"), reason="needs macOS + clang")
def test_real_mac_programs(tmp_path):
    src = tmp_path / "m.c"
    src.write_text("int main(void){return 0;}\n")
    for name, flags in (("Game", ["-framework", "GameController", "-Wl,-needed_framework,GameController"]),
                        ("Plain", [])):
        exe = tmp_path / f"{name}.app" / "Contents" / "MacOS" / name
        exe.parent.mkdir(parents=True)
        subprocess.run(["clang", "-o", str(exe), str(src), *flags], check=True, capture_output=True)
    assert gs.scan(tmp_path / "Game.app").verdict == "native"
    assert gs.scan(tmp_path / "Plain.app").verdict == "unknown"


def test_real_sdl_framework_from_pysdl2_dll():
    sdl2dll = pytest.importorskip("sdl2dll")
    fw = Path(sdl2dll.__file__).parent / "dll" / "SDL2.framework"
    if not fw.exists():
        pytest.skip("no SDL2.framework in this install")
    rep = gs.scan(fw)
    assert rep.verdict == "native" and rep.sdl_version and rep.sdl_version >= (2, 0, 14)


# ------------------------------------------------------------------------------------------ system layers
IOREG = """
+-o Root  <class IORegistryEntry>
  +-o AppleT8132USBXHCI@00000000  <class AppleT8132USBXHCI>
  | +-o USB3 Gen2 Hub@00100000  <class IOUSBHostDevice>
  | | {
  | |   "idProduct" = 32780
  | |   "idVendor" = 1452
  | | }
  | | +-o DualSense Wireless Controller@00110000  <class IOUSBHostDevice>
  | |     {
  | |       "USB Product Name" = "DualSense Wireless Controller"
  | |       "idProduct" = 3302
  | |       "idVendor" = 1356
  | |     }
"""


def test_ioreg_parsing_handles_any_key_order_and_nesting():
    assert sd.parse_ioreg(IOREG) == [(1452, 32780), (1356, 3302)]
    assert sd.parse_ioreg("") == []


def test_usb_layer_verdicts(monkeypatch):
    monkeypatch.setattr(sd, "_usb_devices", lambda: [(1452, 1), (0x054C, 0x0CE6)])
    assert sd.check_usb("usb").status == "good"
    monkeypatch.setattr(sd, "_usb_devices", lambda: [(1452, 1)])
    bad = sd.check_usb(None)
    assert bad.status == "bad" and "only charge" in bad.tip
    assert sd.check_usb("bluetooth").status == "info"
    monkeypatch.setattr(sd, "_usb_devices", lambda: None)
    assert sd.check_usb("usb").status == "info"


pytest.importorskip("PySide6")


@pytest.fixture
def page(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    from dualsense_health.sim.driver import AppDriver

    d = AppDriver("healthy")
    p = d.page("Help")
    yield d, p.games
    d.close()


def test_checker_lines_render_with_tips_and_presses(page):
    d, g = page
    g.handle({"layer": "usb", "status": "bad", "title": "Cable: no data", "detail": "x", "tip": "try another cable"})
    g.handle({"layer": "sdl", "status": "good", "title": "Games (SDL): recognised", "detail": "y", "tip": ""})
    g.handle({"listening": 12})
    assert "press any button" in g.status.accessibleDescription()  # prose label keeps the raw text here
    g.handle({"press": "sdl", "button": "Cross"})
    g.handle({"press": "sdl", "button": "Circle"})
    assert "saw Circle" in g.status.accessibleDescription()
    g.handle({"done": True})
    assert g.rows.count() == 2


def test_nothing_seen_says_so(page):
    d, g = page
    g.handle({"layer": "sdl", "status": "bad", "title": "Games (SDL): not seen", "detail": "", "tip": ""})
    g.handle({"listening": 12})
    assert "can't see it" in g.status.accessibleDescription()


def test_game_scan_in_the_app(page, tmp_path):
    d, g = page
    root = game(tmp_path, {"game.exe": build_pe({"xinput1_4.dll": ["XInputGetState"]})})
    g.scan_game(str(root))
    end = time.monotonic() + 5
    while time.monotonic() < end and g.game_rows.count() < 2:
        d.pump(0.05)
    assert g.game_rows.count() == 2  # verdict + "Found: …"


# ------------------------------------------------------------------------------------------ SDL library (Windows, §70)
def test_bundled_sdl_is_used_when_the_path_is_empty(monkeypatch):
    """An empty PYSDL2_DLL_PATH used to hide pysdl2-dll's copy: Windows then had no SDL at all."""
    sdl2dll = pytest.importorskip("sdl2dll")
    monkeypatch.setattr(sd.sys, "platform", "win32")
    monkeypatch.setenv("PYSDL2_DLL_PATH", "")
    sd.use_bundled_sdl()
    assert os.environ["PYSDL2_DLL_PATH"] == sdl2dll.get_dllpath()
    assert Path(os.environ["PYSDL2_DLL_PATH"]).is_dir()


def test_a_path_set_by_the_user_is_kept(monkeypatch, tmp_path):
    monkeypatch.setattr(sd.sys, "platform", "win32")
    monkeypatch.setenv("PYSDL2_DLL_PATH", str(tmp_path))
    sd.use_bundled_sdl()
    assert os.environ["PYSDL2_DLL_PATH"] == str(tmp_path)


@pytest.mark.parametrize("platform", ["darwin", "win32"])
def test_bundled_sdl_is_the_default_everywhere(monkeypatch, platform):
    """Owner, §71: the bundled copy first on both systems (a packaged Mac app needs it); pysdl2 itself falls back to
    a system SDL2 after the given folder."""
    sdl2dll = pytest.importorskip("sdl2dll")
    monkeypatch.setattr(sd.sys, "platform", platform)
    monkeypatch.delenv("PYSDL2_DLL_PATH", raising=False)
    sd.use_bundled_sdl()
    assert os.environ["PYSDL2_DLL_PATH"] == sdl2dll.get_dllpath()


def test_without_pysdl2_dll_the_system_copy_is_used(monkeypatch):
    import builtins

    real_import = builtins.__import__

    def no_sdl2dll(name, *a, **k):
        if name == "sdl2dll":
            raise ImportError("not installed")
        return real_import(name, *a, **k)

    monkeypatch.setenv("PYSDL2_DLL_PATH", "")
    monkeypatch.setattr(builtins, "__import__", no_sdl2dll)
    sd.use_bundled_sdl()
    assert "PYSDL2_DLL_PATH" not in os.environ  # unset: pysdl2 searches the system


def test_sdl_loads_in_a_fresh_process():
    """The games check's SDL layer must start on every system (fresh process: sdl2 caches its library on import)."""
    code = ("import os; os.environ.pop('PYSDL2_DLL_PATH', None)\n"
            "from dualsense_health.diagnostics.system_detect import _sdl\n"
            "s = _sdl(); v = s.SDL_version(); s.SDL_GetVersion(v); print(v.major); s.SDL_Quit()")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip().splitlines()[-1] == "2"


# ------------------------------------------------------------------------------------------ USB layer on Windows (§70)
REAL_IDS = [  # the owner's Windows 10 PC with the DualSense on the cable (SetupAPI, present devices)
    r"USB\ROOT_HUB30\4&1A2B3C4D&0&0",
    r"USB\VID_054C&PID_0CE6&MI_00\6&11E10BF4&1&0000",
    r"USB\VID_054C&PID_0CE6\5&260B46E3&0&1",
    r"USB\VID_1532&PID_0084\5&1&0&2",
    r"usb\vid_046d&pid_c52b\5&2&0&3",
]


def test_windows_ids_give_vendor_and_product():
    found = sd.parse_windows_ids(REAL_IDS)
    assert (0x054C, 0x0CE6) in found and (0x046D, 0xC52B) in found
    assert len(found) == 4  # the root hub carries no VID/PID


def test_windows_usb_layer_sees_the_cable(monkeypatch):
    monkeypatch.setattr(sd.sys, "platform", "win32")
    monkeypatch.setattr(sd, "_windows_usb_instance_ids", lambda: REAL_IDS)
    assert sd.check_usb("usb").status == "good"
    monkeypatch.setattr(sd, "_windows_usb_instance_ids", lambda: REAL_IDS[3:])
    assert sd.check_usb(None).status == "bad"  # no DualSense on USB at all
    monkeypatch.setattr(sd, "_windows_usb_instance_ids", lambda: None)
    assert sd.check_usb(None).status == "info"  # SetupAPI couldn't be asked: no verdict


@pytest.mark.skipif(sys.platform != "win32", reason="the real SetupAPI call")
def test_windows_setupapi_answers():
    ids = sd._windows_usb_instance_ids()
    assert isinstance(ids, list)
    assert all(i.upper().startswith("USB\\") for i in ids)
