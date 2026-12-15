"""Does this computer, and the games on it, see the controller? (§45)

Games don't talk to the controller the way DualHealth does. They go through one of a few layers, and a controller can
be fine in one and invisible in another. This checks each layer the way a game would, from a separate process (so
nothing of ours, and none of our open handles, can make it look better than it is):

    usb      the operating system sees a USB device from Sony (a charge-only cable stops here)
    hid      the system's driver presents it as an input device (what DualHealth itself uses)
    sdl      SDL, the controller library most PC games are built on (and Steam, emulators, Godot …)
    native   the system's own game controller layer: macOS GameController (Mac games); on Windows, XInput, the
             Xbox-only layer many older or console-ported games use, where a DualSense never appears by itself

Run:  python -m dualsense_health.diagnostics.system_detect [--live SECONDS]
Prints one JSON object per line: {"layer", "status", "title", "detail", "tip"} per layer, then with --live,
{"press": layer, "button": name} whenever a layer sees a button go down, and finally {"done": true}.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from dataclasses import asdict, dataclass

from ..i18n import tr, trn

SONY_VID = 0x054C
DUALSENSE_PIDS = {0x0CE6: "DualSense", 0x0DF2: "DualSense Edge"}


@dataclass
class Layer:
    layer: str
    status: str  # good | watch | bad | info
    title: str
    detail: str
    tip: str = ""


def emit(obj) -> None:
    print(json.dumps(asdict(obj) if isinstance(obj, Layer) else obj), flush=True)


# ------------------------------------------------------------------------------------------------ usb
def _usb_devices() -> list[tuple[int, int]] | None:
    """(vid, pid) of every USB device the system enumerated; None when this system can't be asked."""
    if sys.platform == "darwin":
        try:
            out = subprocess.run(["ioreg", "-p", "IOUSB", "-l", "-w0"], capture_output=True, text=True,
                                 timeout=5).stdout
        except (OSError, subprocess.SubprocessError):
            return None
        return parse_ioreg(out)
    if sys.platform.startswith("linux"):
        found = []
        base = "/sys/bus/usb/devices"
        try:
            for d in os.listdir(base):
                try:
                    v = int(open(f"{base}/{d}/idVendor").read(), 16)
                    p = int(open(f"{base}/{d}/idProduct").read(), 16)
                    found.append((v, p))
                except (OSError, ValueError):
                    continue
        except OSError:
            return None
        return found
    if sys.platform == "win32":
        ids = _windows_usb_instance_ids()
        return None if ids is None else parse_windows_ids(ids)
    return None


_WIN_ID = re.compile(r"^USB\\VID_([0-9A-F]{4})&PID_([0-9A-F]{4})", re.IGNORECASE)


def parse_windows_ids(ids: list[str]) -> list[tuple[int, int]]:
    """(vid, pid) from device instance IDs like USB\\VID_054C&PID_0CE6\\5&2c1d…; hubs and others carry none."""
    found = []
    for i in ids:
        m = _WIN_ID.match(i)
        if m:
            found.append((int(m.group(1), 16), int(m.group(2), 16)))
    return found


def _windows_usb_instance_ids() -> list[str] | None:
    """Instance IDs of the USB devices present now (SetupAPI, the same list Device Manager shows; Windows 10 and 11).
    None if SetupAPI can't be asked."""
    import ctypes
    from ctypes import wintypes

    DIGCF_PRESENT, DIGCF_ALLCLASSES = 0x2, 0x4  # noqa: N806 - Win32 names
    INVALID = ctypes.c_void_p(-1).value  # noqa: N806

    class SpDevinfoData(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("ClassGuid", ctypes.c_byte * 16), ("DevInst", wintypes.DWORD),
                    ("Reserved", ctypes.c_void_p)]

    try:
        setupapi = ctypes.WinDLL("setupapi", use_last_error=True)
        setupapi.SetupDiGetClassDevsW.restype = ctypes.c_void_p
        setupapi.SetupDiGetClassDevsW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, wintypes.HWND, wintypes.DWORD]
        setupapi.SetupDiEnumDeviceInfo.argtypes = [ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(SpDevinfoData)]
        setupapi.SetupDiGetDeviceInstanceIdW.argtypes = [ctypes.c_void_p, ctypes.POINTER(SpDevinfoData),
                                                         wintypes.LPWSTR, wintypes.DWORD,
                                                         ctypes.POINTER(wintypes.DWORD)]
        setupapi.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]
        handle = setupapi.SetupDiGetClassDevsW(None, "USB", None, DIGCF_PRESENT | DIGCF_ALLCLASSES)
    except (OSError, AttributeError):
        return None
    if not handle or handle == INVALID:
        return None
    ids: list[str] = []
    try:
        info = SpDevinfoData()
        info.cbSize = ctypes.sizeof(SpDevinfoData)
        buf = ctypes.create_unicode_buffer(512)
        index = 0
        while setupapi.SetupDiEnumDeviceInfo(handle, index, ctypes.byref(info)):
            if setupapi.SetupDiGetDeviceInstanceIdW(handle, ctypes.byref(info), buf, len(buf), None):
                ids.append(buf.value)
            index += 1
    finally:
        setupapi.SetupDiDestroyDeviceInfoList(handle)
    return ids


def parse_ioreg(text: str) -> list[tuple[int, int]]:
    """Each `+-o` line starts a device; its idVendor and idProduct come in any order inside its block."""
    found: list[tuple[int, int]] = []
    cur: dict[str, int] = {}

    def close() -> None:
        if "idVendor" in cur and "idProduct" in cur:
            found.append((cur["idVendor"], cur["idProduct"]))

    for raw in text.splitlines():
        if "+-o" in raw:
            close()
            cur = {}
            continue
        line = raw.strip(" |")
        for key in ("idVendor", "idProduct"):
            if line.startswith(f'"{key}" ='):
                try:
                    cur[key] = int(line.split("=", 1)[1].strip())
                except ValueError:
                    pass
    close()
    return found


def check_usb(hid_transport: str | None) -> Layer:
    devices = _usb_devices()
    if hid_transport == "bluetooth":
        return Layer("usb", "info", tr("Connected over Bluetooth"), tr("Not using a cable right now."))
    if devices is None:
        return Layer("usb", "info", tr("Cable"), tr("This system can't be asked directly; see the next line."))
    sony = [p for v, p in devices if v == SONY_VID]
    if any(p in DUALSENSE_PIDS for p in sony):
        return Layer("usb", "good", tr("Cable: data is getting through"),
                     tr("The computer sees a DualSense on USB."))
    return Layer("usb", "bad", tr("Cable: no data"), tr("The computer doesn't see a DualSense on USB at all."),
                 tr("If the light bar is on, the cable may only charge: try another USB-C cable (one that carries "
                    "data), a different port directly on the computer (not a hub), then hold the PS button 10 s "
                    "and plug it in again."))


# ------------------------------------------------------------------------------------------------ hid
def check_hid() -> tuple[Layer, str | None]:
    try:
        import hid
    except ImportError:
        return Layer("hid", "info", tr("Input device"), tr("Not checked (hidapi missing).")), None
    devs = [d for d in hid.enumerate(SONY_VID) if d.get("product_id") in DUALSENSE_PIDS]
    if not devs:
        return Layer("hid", "bad", tr("Input device: not found"),
                     tr("The system hasn't set it up as an input device."),
                     tr("Unplug it, wait 5 s, plug it in again. On Bluetooth: remove it from the Bluetooth list and "
                        "pair again (hold Create (the small button left of the touchpad) and PS until the light bar "
                        "flashes).")), None
    d = devs[0]
    bus = d.get("bus_type")
    transport = "bluetooth" if bus == 2 else "usb" if bus == 1 else None
    if transport is None:  # unknown bus (Windows, right after a Bluetooth connect) or an older hidapi
        from ..device import BT_PATH_MARKS

        path = d.get("path") or b""
        path = path.lower() if isinstance(path, bytes) else str(path).lower().encode()
        bt = d.get("interface_number", 0) == -1 or any(m in path for m in BT_PATH_MARKS)
        transport = "bluetooth" if bt else "usb"
    name = DUALSENSE_PIDS[d["product_id"]]
    return Layer("hid", "good", tr("Input device: {name}", name=name),
                 tr("Set up by the system as a game controller ({transport}).",
                    transport="Bluetooth" if transport == "bluetooth" else "USB")), transport


# ------------------------------------------------------------------------------------------------ sdl
def use_bundled_sdl() -> None:
    """Point pysdl2 at pysdl2-dll's own SDL2 on every system, unless PYSDL2_DLL_PATH already names a folder. pysdl2
    tries that folder first and the system's SDL2 after it, so a system copy (Homebrew's on a Mac) is the fallback.
    A packaged app has only the bundled one (§71).

    pysdl2-dll fills the variable only when it is unset. The old code set it to "" first, so pysdl2 searched the
    system only: Homebrew's copy on the Mac, nothing at all on Windows (the games check lost its SDL layer)."""
    if os.environ.get("PYSDL2_DLL_PATH"):
        return
    try:
        import sdl2dll
    except ImportError:  # no bundled copy: let pysdl2 search the system
        os.environ.pop("PYSDL2_DLL_PATH", None)
        return
    os.environ["PYSDL2_DLL_PATH"] = sdl2dll.get_dllpath()


def _sdl():
    use_bundled_sdl()
    import warnings

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        import sdl2
    # Look, don't touch: no rumble mode switch, no player-light change, events even when we're not in front
    for hint, value in ((b"SDL_JOYSTICK_HIDAPI_PS5_RUMBLE", b"0"), (b"SDL_JOYSTICK_HIDAPI_PS5_PLAYER_LED", b"0"),
                        (b"SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", b"1")):
        sdl2.SDL_SetHint(hint, value)
    if sdl2.SDL_Init(sdl2.SDL_INIT_GAMECONTROLLER | sdl2.SDL_INIT_EVENTS) != 0:
        raise RuntimeError(sdl2.SDL_GetError().decode(errors="replace"))
    return sdl2


def check_sdl(sdl2) -> tuple[Layer, object]:
    v = sdl2.SDL_version()
    sdl2.SDL_GetVersion(v)
    ver = f"{v.major}.{v.minor}.{v.patch}"
    for _ in range(6):  # devices arrive as events shortly after init
        sdl2.SDL_PumpEvents()
        if sdl2.SDL_NumJoysticks():
            break
        time.sleep(0.05)
    for i in range(sdl2.SDL_NumJoysticks()):
        if not sdl2.SDL_IsGameController(i):
            continue
        name = (sdl2.SDL_GameControllerNameForIndex(i) or b"").decode(errors="replace")
        ps5 = sdl2.SDL_GameControllerTypeForIndex(i) == sdl2.SDL_CONTROLLER_TYPE_PS5
        gc = sdl2.SDL_GameControllerOpen(i)
        if ps5:
            touchpad = bool(gc and sdl2.SDL_GameControllerGetNumTouchpads(gc))
            motion = bool(gc and sdl2.SDL_GameControllerHasSensor(gc, sdl2.SDL_SENSOR_GYRO))
            if touchpad and motion:
                lead = tr("{name}, with touchpad and motion.", name=name)
            elif touchpad:
                lead = tr("{name}, with touchpad.", name=name)
            elif motion:
                lead = tr("{name}, with motion.", name=name)
            else:
                lead = tr("{name}.", name=name)
            return Layer("sdl", "good", tr("Games (SDL): recognised as a PS5 controller"),
                         lead + " " + tr("Most PC games, Steam and emulators see it like this (SDL {ver}).",
                                         ver=ver)), gc
        return Layer("sdl", "watch", tr("Games (SDL): seen, but not as a PS5 controller"),
                     tr("Seen as \"{name}\" (SDL {ver}): buttons work, PlayStation button prompts may not.",
                        name=name, ver=ver),
                     tr("Another program may be presenting it as a different controller (Steam Input, DSX, "
                        "DS4Windows). Close it and run this again.")), gc
    return Layer("sdl", "bad", tr("Games (SDL): not seen"),
                 tr("SDL {ver} found no controller, so most PC games won't either.", ver=ver),
                 tr("Another app may be holding it exclusively (DS4Windows with 'Hide', HidHide, reWASD, a browser "
                    "tab using it). Close those, then unplug and replug.")), None


# ------------------------------------------------------------------------------------------------ native
def _spin(seconds: float) -> None:
    from Foundation import NSDate, NSRunLoop

    end = time.time() + seconds
    while time.time() < end:
        NSRunLoop.currentRunLoop().runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(0.02))


def check_native_mac():
    try:
        import GameController as GC  # noqa: N814
    except ImportError:
        return Layer("native", "info", tr("Mac games (GameController)"), tr("Not checked on this install.")), None
    if hasattr(GC.GCController, "setShouldMonitorBackgroundEvents_"):
        GC.GCController.setShouldMonitorBackgroundEvents_(True)
    _spin(1.0)  # controllers are announced on the run loop
    for c in GC.GCController.controllers():
        name = str(c.vendorName() or "")
        if "dualsense" in name.lower() or "DualSense" in str(c.productCategory() or ""):
            pad = c.extendedGamepad()
            if pad is not None and "DualSense" in type(pad).__name__:
                lead = tr("{name}, as a DualSense.", name=name)
            else:
                lead = tr("{name}, as a gamepad.", name=name)
            return Layer("native", "good", tr("Mac games (GameController): recognised"),
                         lead + " " + tr("Mac games and Apple Arcade see it natively.")), c
    return Layer("native", "bad", tr("Mac games (GameController): not seen"),
                 tr("macOS's own controller layer doesn't list it, so Mac games won't see it."),
                 tr("Restart the controller (hold PS 10 s), replug it. On Bluetooth, remove and pair it again in "
                    "System Settings › Bluetooth.")), None


def check_native_windows() -> tuple[Layer, object]:
    import ctypes

    class _Pad(ctypes.Structure):
        _fields_ = [("buttons", ctypes.c_ushort), ("lt", ctypes.c_ubyte), ("rt", ctypes.c_ubyte),
                    ("lx", ctypes.c_short), ("ly", ctypes.c_short), ("rx", ctypes.c_short), ("ry", ctypes.c_short)]

    class _State(ctypes.Structure):
        _fields_ = [("packet", ctypes.c_uint), ("pad", _Pad)]

    try:
        xinput = ctypes.WinDLL("xinput1_4")
    except OSError:
        return Layer("native", "info", tr("Xbox-only games (XInput)"), tr("XInput isn't available here.")), None
    present = sum(xinput.XInputGetState(i, ctypes.byref(_State())) == 0 for i in range(4))
    if present:
        return Layer("native", "good", tr("Xbox-only games (XInput): a controller is there"),
                     trn("{n} Xbox-style controller(s) visible.", "{n} Xbox-style controller(s) visible.", present)
                     + " " + tr("If that's your DualSense, a translator (DualHealth's Xbox translator, Steam Input, "
                                "DSX, DS4Windows) is presenting it, so Xbox-only games will work.")), xinput
    return Layer("native", "info", tr("Xbox-only games (XInput): not visible (normal)"),
                 tr("A DualSense is never an Xbox controller by itself. Games that only speak XInput need a "
                    "translator."),
                 tr("Turn on DualHealth's Xbox translator, launch them through Steam with Steam Input on, or use "
                    "DSX/DS4Windows. Games with native PlayStation support (most newer ones) don't need "
                    "anything.")), xinput


# ------------------------------------------------------------------------------------------------ live
SDL_BUTTONS = {0: tr("Cross"), 1: tr("Circle"), 2: tr("Square"), 3: tr("Triangle"), 4: tr("Create"), 5: "PS",
               6: tr("Options"), 7: "L3", 8: "R3", 9: "L1", 10: "R1", 11: tr("D-pad up"), 12: tr("D-pad down"),
               13: tr("D-pad left"), 14: tr("D-pad right"), 15: tr("Mute"), 20: tr("Touchpad")}
GC_BUTTONS = (("buttonA", tr("Cross")), ("buttonB", tr("Circle")), ("buttonX", tr("Square")),
              ("buttonY", tr("Triangle")), ("leftShoulder", "L1"), ("rightShoulder", "R1"),
              ("buttonMenu", tr("Options")))


def live(seconds: float, sdl2, gc_controller) -> None:
    """Report every button press per layer, until `seconds` pass."""
    import ctypes

    held: set[str] = set()
    end = time.monotonic() + seconds
    event = sdl2.SDL_Event() if sdl2 else None
    while time.monotonic() < end:
        if sdl2:
            while sdl2.SDL_PollEvent(ctypes.byref(event)):
                if event.type == sdl2.SDL_CONTROLLERBUTTONDOWN:
                    emit({"press": "sdl", "button": SDL_BUTTONS.get(event.cbutton.button, str(event.cbutton.button))})
        if gc_controller is not None:
            _spin(0.01)
            pad = gc_controller.extendedGamepad()
            if pad is not None:
                for attr, name in GC_BUTTONS:
                    down = bool(getattr(pad, attr)().isPressed())
                    if down and name not in held:
                        emit({"press": "native", "button": name})
                    (held.add if down else held.discard)(name)
        else:
            time.sleep(0.01)


def main(argv: list[str] | None = None) -> None:
    args = sys.argv[1:] if argv is None else argv
    seconds = float(args[args.index("--live") + 1]) if "--live" in args else 0.0
    hid_layer, transport = check_hid()
    emit(check_usb(transport))
    emit(hid_layer)
    sdl2 = None
    try:
        sdl2 = _sdl()
        layer, _gc = check_sdl(sdl2)
    except Exception as exc:  # noqa: BLE001 - a missing library is a result, not a crash
        layer = Layer("sdl", "info", tr("Games (SDL)"), tr("Couldn't run the SDL check ({error}).", error=exc))
        sdl2 = None
    emit(layer)
    native = None
    if sys.platform == "darwin":
        layer, native = check_native_mac()
        emit(layer)
    elif sys.platform == "win32":
        layer, _x = check_native_windows()
        emit(layer)
    if seconds > 0:
        emit({"listening": seconds})
        live(seconds, sdl2, native)
    if sdl2:
        sdl2.SDL_Quit()
    emit({"done": True})


if __name__ == "__main__":
    main()
