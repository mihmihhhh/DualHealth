"""First thing to run on a new computer (written for the Windows phase, works on macOS too).

    uv run python tools/platform_check.py            # readable report
    uv run python tools/platform_check.py --json out.json

Read-only, no sound, sends nothing to the controller. It answers, for THIS computer:
  - system: OS + version (Windows 10 vs 11 build), Python, Qt/PySide6, screen scaling
  - controller: every Sony HID interface hidapi sees (USB / Bluetooth, usage page, product), and whether the
    DualSense opens, answers its feature reports (firmware, MAC, calibration) and sends input reports (and how many
    per second)
  - audio: the DualSense's USB audio device per host API (channels in/out: HD haptics need 4 out), the default output
  - libraries the app loads by hand: libopus (Bluetooth speaker), SDL2 (games check), XInput (Windows games check),
    pyobjc (macOS only)
  - the data folder and whether background tracking would start at login
See docs/WINDOWS_HANDOVER.md for what each result means and what to do next.
"""

from __future__ import annotations

import json
import platform
import sys
import time

import dualsense_health  # noqa: F401  (UTF-8 output on Windows, §70)

RESULTS: list[dict] = []


def say(area: str, name: str, status: str, detail: str) -> None:
    RESULTS.append({"area": area, "name": name, "status": status, "detail": detail})
    mark = {"ok": "✓", "warn": "!", "fail": "✗", "info": "·"}.get(status, "?")
    print(f"  {mark} {name}: {detail}")


def section(title: str) -> None:
    print(f"\n{title}")


# ------------------------------------------------------------------------------------------------ system
def system() -> None:
    section("System")
    if sys.platform == "win32":
        ver = sys.getwindowsversion()
        name = "Windows 11" if ver.build >= 22000 else "Windows 10"
        say("system", "OS", "ok", f"{name} (build {ver.build}), {platform.machine()}")
    else:
        say("system", "OS", "info", f"{platform.system()} {platform.release()} {platform.machine()}")
    ok = sys.version_info >= (3, 12)
    say("system", "Python", "ok" if ok else "fail", f"{sys.version.split()[0]} ({sys.executable})")
    try:
        import PySide6
        from PySide6.QtCore import qVersion

        say("system", "PySide6 / Qt", "ok", f"{PySide6.__version__} / Qt {qVersion()}")
    except Exception as exc:  # noqa: BLE001
        say("system", "PySide6", "fail", f"not importable: {exc}")
    try:
        import PySide6.QtWebEngineWidgets  # noqa: F401  (the 3D view needs it)

        say("system", "Qt WebEngine (3D view)", "ok", "importable")
    except Exception as exc:  # noqa: BLE001
        say("system", "Qt WebEngine (3D view)", "warn", f"not importable: {exc}")


def screens() -> None:
    try:
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance() or QApplication([])
        for s in app.screens():
            g = s.geometry()
            say("system", f"Screen {s.name()}", "info",
                f"{g.width()}×{g.height()} logical, scale {s.devicePixelRatio():g}, {s.refreshRate():.0f} Hz")
        from dualsense_health.ui.main_window import auto_scale_factor

        f = auto_scale_factor(app)
        say("system", "App auto-scale", "info" if f == 1 else "warn",
            f"{f:g} (the app restarts itself with QT_SCALE_FACTOR={f:g} on big screens; check it isn't doubled "
            "with Windows display scaling)")
    except Exception as exc:  # noqa: BLE001
        say("system", "Screens", "warn", f"couldn't ask Qt: {exc}")


# ------------------------------------------------------------------------------------------------ controller
def controller() -> None:
    section("Controller (hidapi)")
    if NO_HARDWARE:
        say("controller", "Controller", "info", "skipped (--no-hardware)")
        return
    try:
        import hid
    except Exception as exc:  # noqa: BLE001
        say("controller", "hidapi", "fail", f"not importable: {exc}")
        return
    from dualsense_health.protocol.constants import OTHER_SONY_PADS, SONY_VID, SUPPORTED_PIDS

    sony = hid.enumerate(SONY_VID)
    if not sony:
        say("controller", "Sony devices", "warn", "none visible: plug in the DualSense or pair it, then run again")
        return
    for d in sony:
        pid = d["product_id"]
        model = SUPPORTED_PIDS.get(pid) or (OTHER_SONY_PADS.get(pid, ("", f"unknown 0x{pid:04X}"))[1])
        bus = {1: "USB", 2: "Bluetooth"}.get(d.get("bus_type"), f"bus {d.get('bus_type')}")
        say("controller", f"{model} interface", "info",
            f"{bus}, usage page 0x{d.get('usage_page', 0):04X} usage 0x{d.get('usage', 0):02X}, "
            f"product '{d.get('product_string')}', path {d['path'][:60]!r}")
    from dualsense_health.device import DeviceError, DualSense, discover, share_with_games

    found = discover()
    if not found:
        say("controller", "DualSense", "warn", "a Sony device is there but no DualSense gamepad interface")
        return
    say("controller", "Shared access", "info",
        "macOS: set to shared" if share_with_games() else "not needed here (Windows HID opens are shared by default; "
                                                          "verify games still see the pad while the app runs)")
    try:
        ds = DualSense.open_first()
    except (DeviceError, OSError) as exc:
        say("controller", "Open", "fail", f"{exc} (another app holding it? DS4Windows 'hide', HidHide, Steam?)")
        return
    try:
        say("controller", "Open", "ok", f"{ds.info.model} over {ds.transport.name}")
        for what, fn in (("Firmware", ds.firmware), ("MAC (pairing report 0x09)", ds.mac_address),
                         ("Calibration values", ds.read_calibration_values)):
            try:
                v = fn()
                shown = "read" if what == "Calibration values" and v else (str(v)[:80] if v else "empty")
                if what.startswith("MAC") and v:
                    shown = "••:••:••:" + str(v)[-8:]
                say("controller", what, "ok" if v else "warn", shown)
            except Exception as exc:  # noqa: BLE001
                say("controller", what, "fail", f"{type(exc).__name__}: {exc}")
        n, t0 = 0, time.monotonic()
        while time.monotonic() - t0 < 2.0:
            if ds.read_raw(timeout_ms=250):
                n += 1
        rate = n / 2.0
        status = "ok" if rate >= (200 if ds.transport.name == "USB" else 50) else "warn"
        say("controller", "Input reports", status if n else "fail",
            f"{rate:.0f}/s (USB ~250, Bluetooth 60–250 depending on the link). 0 = the 'answers but sends nothing' "
            "state: hold PS 10 s, then press PS")
    finally:
        try:
            ds.close()
        except Exception:  # noqa: BLE001
            pass


# ------------------------------------------------------------------------------------------------ audio
def audio() -> None:
    section("Audio (sounddevice / PortAudio)")
    try:
        import sounddevice as sd
    except Exception as exc:  # noqa: BLE001
        say("audio", "sounddevice", "fail", f"not importable: {exc}")
        return
    apis = sd.query_hostapis()
    found = False
    for i, d in enumerate(sd.query_devices()):
        name = str(d["name"])
        if "dualsense" in name.lower() or "wireless controller" in name.lower():
            found = True
            api = apis[d["hostapi"]]["name"]
            outs = d["max_output_channels"]
            if outs == 0:
                hd, good = "the microphone side", d["max_input_channels"] > 0
            else:
                hd, good = ("HD haptics OK (4 out)", True) if outs >= 4 else ("only 2 out: HD haptics need 4", False)
            say("audio", f"#{i} {name}", "ok" if good else "warn",
                f"{api}: {d['max_output_channels']} out / {d['max_input_channels']} in, "
                f"{d['default_samplerate']:.0f} Hz · {hd}")
    if not found:
        say("audio", "DualSense audio device", "info", "none (normal over Bluetooth; over USB it should appear)")
    try:
        out = sd.query_devices(kind="output")
        say("audio", "Default output", "info", f"{out['name']} (app sounds and music play here)")
    except Exception as exc:  # noqa: BLE001
        say("audio", "Default output", "warn", str(exc))


# ------------------------------------------------------------------------------------------------ libraries
def libraries() -> None:
    section("Libraries loaded by hand")
    try:
        from dualsense_health.haptics import bt_audio

        lib = bt_audio._libopus()
        say("libs", "libopus (Bluetooth speaker)", "ok" if lib else "warn",
            "found" if lib else f"missing: put a 64-bit opus.dll in {bt_audio.NATIVE_DIR} (WINDOWS_HANDOVER §6.1.3)"
            if sys.platform == "win32" else "missing: macOS: brew install opus")
    except Exception as exc:  # noqa: BLE001
        say("libs", "libopus", "warn", f"{exc}")
    try:
        from dualsense_health.diagnostics.system_detect import _sdl

        sdl2 = _sdl()
        v = sdl2.SDL_version()
        sdl2.SDL_GetVersion(v)
        say("libs", "SDL2 (games check)", "ok", f"{v.major}.{v.minor}.{v.patch}")
        sdl2.SDL_Quit()
    except Exception as exc:  # noqa: BLE001
        say("libs", "SDL2 (games check)", "warn", f"{exc}")
    if sys.platform == "win32":
        import ctypes

        try:
            ctypes.WinDLL("xinput1_4")
            say("libs", "XInput 1.4", "ok", "present")
        except OSError as exc:
            say("libs", "XInput 1.4", "warn", str(exc))
    if sys.platform == "darwin":
        try:
            import Foundation  # noqa: F401

            say("libs", "pyobjc", "ok", "present (macOS only)")
        except Exception as exc:  # noqa: BLE001
            say("libs", "pyobjc", "warn", str(exc))


# ------------------------------------------------------------------------------------------------ data + login
def data() -> None:
    section("Data folder and background tracking")
    from dualsense_health.monitor import autostart, control, settings
    from dualsense_health.storage.paths import data_dir

    say("data", "Data folder", "info", str(data_dir()))
    cfg = settings.load()
    say("data", "Background tracking setting", "info", "on" if cfg["background_tracking"] else "off (default)")
    say("data", "Tracker running", "info", f"pid {control.running_pid()}" if control.running_pid() else "no")
    if NO_HARDWARE:
        say("data", "Start at login", "info", "skipped (--no-hardware)")
        return
    try:
        say("data", "Start at login", "info", "registered" if autostart.is_enabled() else "not registered")
    except Exception as exc:  # noqa: BLE001
        say("data", "Start at login", "warn", str(exc))


# Tests run this tool: --no-hardware leaves the controller and the real login entry (Run key / LaunchAgent) alone
NO_HARDWARE = "--no-hardware" in sys.argv


def main() -> None:
    print("DualHealth platform check (read-only)")
    for step in (system, screens, controller, audio, libraries, data):
        try:
            step()
        except Exception as exc:  # noqa: BLE001 - one broken area must not hide the others
            say(step.__name__, "check crashed", "fail", f"{type(exc).__name__}: {exc}")
    bad = [r for r in RESULTS if r["status"] == "fail"]
    print(f"\n{len(RESULTS)} results, {len(bad)} failed.")
    if "--json" in sys.argv:
        path = sys.argv[sys.argv.index("--json") + 1]
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"platform": sys.platform, "results": RESULTS}, f, indent=1, ensure_ascii=False)
        print(f"Saved {path}")


if __name__ == "__main__":
    main()
