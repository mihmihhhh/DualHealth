"""A virtual Xbox 360 controller (§85) or PS4 controller (DualShock 4, §98) through the ViGEmBus driver (Windows only).

DualHealth never installs the driver: it uses ViGEmBus if the person already has it (DSX, DS4Windows and others
install it), and says so plainly if not. The user-mode library is native/ViGEmClient.dll (MIT; LICENSE-ViGEmClient).
Not vgamepad: its install step runs the driver installer by itself on a PC without the driver.

    pad = VirtualPad.open(on_rumble=lambda large, small: ...)   # raises VigemError with a plain reason
    pad.update(xusb.XusbReport(...))
    ps4 = VirtualPad.open(kind=DS4, on_rumble=..., on_light=lambda r, g, b: ...)
    ps4.update(ds4.from_state(state))                              # 63 bytes
    pad.close()                                                    # unplugs the virtual pad; safe twice
"""

from __future__ import annotations

import ctypes
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

from ..i18n import mark, tr
from .xusb import XusbReport

ERROR_NONE = 0x20000000
NOT_PLUGGED_IN = 0xE0000007  # the virtual device didn't come up in time (seen once, the first plug on the owner's PC)
PLUG_TRIES = 3
PLUG_RETRY_S = 0.5
UNPLUG_SETTLE_S = 0.05
_KEEP_ALIVE: list = []  # (rumble callback, target) of unplugged pads: see VirtualPad.close
ERRORS = {
    0xE0000001: mark("The ViGEmBus driver isn't installed."),
    0xE0000002: mark("No free slot for another virtual controller (four are already in use)."),
    0xE0000005: mark("Already connected."),
    NOT_PLUGGED_IN: mark("Windows didn't finish setting up the virtual controller. Try again in a moment."),
    0xE0000008: mark("The ViGEmBus driver is a different version than expected."),
    0xE0000009: mark("The ViGEmBus driver couldn't be opened."),
    0xE0000012: mark("Already connected."),
    0xE0000013: mark("The ViGEmBus driver couldn't be opened."),
}  # shown through tr(ERRORS[code])
DLL = Path(__file__).resolve().parents[1] / "native" / "ViGEmClient.dll"
X360, DS4 = "x360", "ds4"  # the two controllers ViGEmBus can present


class VigemError(RuntimeError):
    """Something a person can read: why the virtual controller isn't there."""


class XUSB_REPORT(ctypes.Structure):  # noqa: N801 - the driver's name
    _fields_ = [("wButtons", ctypes.c_ushort), ("bLeftTrigger", ctypes.c_ubyte), ("bRightTrigger", ctypes.c_ubyte),
                ("sThumbLX", ctypes.c_short), ("sThumbLY", ctypes.c_short), ("sThumbRX", ctypes.c_short),
                ("sThumbRY", ctypes.c_short)]


class DS4_LIGHTBAR_COLOR(ctypes.Structure):  # noqa: N801 - the driver's name
    _fields_ = [("red", ctypes.c_ubyte), ("green", ctypes.c_ubyte), ("blue", ctypes.c_ubyte)]


_lib = None
_lib_lock = threading.Lock()


def library():
    """The loaded client library, or VigemError. Windows x64 only."""
    global _lib
    with _lib_lock:
        if _lib is not None:
            return _lib
        if sys.platform != "win32":
            raise VigemError(tr("The translator is for Windows (Mac games see the DualSense directly)."))
        if ctypes.sizeof(ctypes.c_void_p) != 8:
            raise VigemError(tr("The translator needs 64-bit Windows."))
        try:
            lib = ctypes.WinDLL(str(DLL))
        except OSError as exc:
            raise VigemError(tr("The translator's library is missing ({reason}).",
                                reason=exc.__class__.__name__)) from exc
        vp, u, us = ctypes.c_void_p, ctypes.c_uint, ctypes.c_ushort
        for name, args, res in (("vigem_alloc", (), vp), ("vigem_free", (vp,), None), ("vigem_connect", (vp,), u),
                                ("vigem_disconnect", (vp,), None), ("vigem_target_x360_alloc", (), vp),
                                ("vigem_target_free", (vp,), None), ("vigem_target_add", (vp, vp), u),
                                ("vigem_target_remove", (vp, vp), u),
                                ("vigem_target_x360_update", (vp, vp, XUSB_REPORT), u),
                                ("vigem_target_x360_register_notification", (vp, vp, vp, vp), u),
                                ("vigem_target_x360_unregister_notification", (vp,), None),
                                ("vigem_target_x360_get_user_index", (vp, vp, ctypes.POINTER(ctypes.c_ulong)), u),
                                ("vigem_target_set_vid", (vp, us), None), ("vigem_target_set_pid", (vp, us), None),
                                ("vigem_target_ds4_alloc", (), vp),
                                ("vigem_target_ds4_update_ex_ptr", (vp, vp, vp), u),
                                ("vigem_target_ds4_register_notification", (vp, vp, vp, vp), u),
                                ("vigem_target_ds4_unregister_notification", (vp,), None)):
            f = getattr(lib, name)
            f.argtypes, f.restype = args, res
        _lib = lib
        return lib


def rumble_callback_type():
    """large motor, small motor, LED number: the game's rumble request (called on the driver's thread). Built on
    first use: ctypes.WINFUNCTYPE exists only on Windows, and this module is imported by the app on the Mac too."""
    return ctypes.WINFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ubyte, ctypes.c_ubyte, ctypes.c_ubyte,
                              ctypes.c_void_p)


def ds4_callback_type():
    """large motor, small motor, light-bar colour: a PS4 game's output (called on the driver's thread)."""
    return ctypes.WINFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ubyte, ctypes.c_ubyte,
                              DS4_LIGHTBAR_COLOR, ctypes.c_void_p)


def _check(code: int, failed: str) -> None:
    """`failed` is the whole sentence to say when `code` is unknown (a mark()ed template with {code})."""
    if code != ERROR_NONE:
        raise VigemError(tr(ERRORS[code]) if code in ERRORS else tr(failed, code=code))


def driver_installed() -> bool:
    """Is ViGEmBus there (without connecting)? Windows: its service is registered."""
    if sys.platform != "win32":
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Services\ViGEmBus"):
            return True
    except OSError:
        return False


class VirtualPad:
    """One virtual controller (Xbox 360 or PS4), plugged in until close()."""

    def __init__(self, lib, client, target, on_rumble: Callable[[int, int], None] | None, kind: str = X360,
                 on_light: Callable[[int, int, int], None] | None = None) -> None:
        self._lib, self._client, self._target = lib, client, target
        self.kind = kind
        self._lock = threading.Lock()
        self._open = True
        self._last: XusbReport | bytes | None = None
        self._buf = (ctypes.c_ubyte * 63)() if kind == DS4 else None
        self._callback = None
        if kind == DS4 and (on_rumble is not None or on_light is not None):
            def cb4(_client, _target, large, small, colour, _user):
                try:
                    if on_rumble is not None:
                        on_rumble(int(large), int(small))
                    if on_light is not None:
                        on_light(int(colour.red), int(colour.green), int(colour.blue))
                except Exception:  # noqa: BLE001 - never let an error cross back into the driver's thread
                    pass

            self._callback = ds4_callback_type()(cb4)
            _check(lib.vigem_target_ds4_register_notification(client, target, self._callback, None),
                   mark("Listening for rumble and the light bar failed (ViGEm error 0x{code:08X})."))
        elif on_rumble is not None:
            def cb(_client, _target, large, small, _led, _user):
                try:
                    on_rumble(int(large), int(small))
                except Exception:  # noqa: BLE001 - never let an error cross back into the driver's thread
                    pass

            self._callback = rumble_callback_type()(cb)  # kept referenced: freed, the driver would call into nothing
            _check(lib.vigem_target_x360_register_notification(client, target, self._callback, None),
                   mark("Listening for rumble failed (ViGEm error 0x{code:08X})."))

    @classmethod
    def open(cls, on_rumble: Callable[[int, int], None] | None = None, kind: str = X360,
             on_light: Callable[[int, int, int], None] | None = None) -> VirtualPad:
        lib = library()
        if not driver_installed():
            raise VigemError(tr(ERRORS[0xE0000001]))
        client = lib.vigem_alloc()
        if not client:
            raise VigemError(tr("Out of memory."))
        try:
            _check(lib.vigem_connect(client), mark("Connecting to ViGEmBus failed (ViGEm error 0x{code:08X})."))
        except VigemError:
            lib.vigem_free(client)
            raise
        target = None
        code = 0
        for attempt in range(PLUG_TRIES):  # the first plug on a PC can time out while Windows sets the device up
            target = lib.vigem_target_ds4_alloc() if kind == DS4 else lib.vigem_target_x360_alloc()
            code = lib.vigem_target_add(client, target)
            if code == ERROR_NONE:
                break
            lib.vigem_target_free(target)
            target = None
            if code != NOT_PLUGGED_IN or attempt == PLUG_TRIES - 1:
                break
            time.sleep(PLUG_RETRY_S)
        if target is None:
            lib.vigem_disconnect(client)
            lib.vigem_free(client)
            _check(code, mark("Plugging in the virtual controller failed (ViGEm error 0x{code:08X})."))
        try:
            return cls(lib, client, target, on_rumble, kind, on_light)
        except VigemError:
            lib.vigem_target_remove(client, target)
            lib.vigem_target_free(target)
            lib.vigem_disconnect(client)
            lib.vigem_free(client)
            raise

    @property
    def is_open(self) -> bool:
        return self._open

    def player(self) -> int | None:
        """Which Xbox player slot (1–4) Windows gave it, if it says (a PS4 controller has none)."""
        if self.kind == DS4:
            return None
        idx = ctypes.c_ulong(0)
        with self._lock:
            if not self._open:
                return None
            ok = self._lib.vigem_target_x360_get_user_index(self._client, self._target, ctypes.byref(idx))
        return idx.value + 1 if ok == ERROR_NONE else None

    def update(self, r: XusbReport | bytes) -> bool:
        """Send the state (only when it changed: no point waking the driver 690 times a second for nothing)."""
        with self._lock:  # compare, send and remember as one step: the reader thread (feed) and the window thread
            if r == self._last:  # (neutral after a freeze) both update; outside the lock "last" could lie
                return True
            if not self._open:
                return False
            if self.kind == DS4:
                if not isinstance(r, bytes | bytearray) or len(r) != 63:
                    return False  # a short report would leave the last one's buttons held
                ctypes.memmove(self._buf, bytes(r), 63)
                code = self._lib.vigem_target_ds4_update_ex_ptr(self._client, self._target, ctypes.byref(self._buf))
            else:
                code = self._lib.vigem_target_x360_update(self._client, self._target, XUSB_REPORT(
                    r.buttons, r.left_trigger, r.right_trigger, r.lx, r.ly, r.rx, r.ry))
            if code == ERROR_NONE:
                self._last = r
                return True
        return False

    def close(self) -> None:
        """Unplug the virtual controller and free everything. Safe to call twice."""
        with self._lock:
            if not self._open:
                return
            self._open = False
            lib, client, target = self._lib, self._client, self._target
            try:
                if self._callback is not None:
                    # ViGEmClient's rumble listener is a detached thread that unregister doesn't wait for: when the
                    # target is removed, its pending request completes and it reads the target (and may call the
                    # callback) one last time. Freeing either first crashed the process (§86, Bluetooth stress
                    # test, 2026-12-14). Both stay allocated for the life of the process: a few dozen bytes per
                    # switch-off.
                    _KEEP_ALIVE.append((self._callback, target))
                    if self.kind == DS4:
                        lib.vigem_target_ds4_unregister_notification(target)
                    else:
                        lib.vigem_target_x360_unregister_notification(target)
                    lib.vigem_target_remove(client, target)
                    time.sleep(UNPLUG_SETTLE_S)  # let the listener see it's closing before the client goes
                else:
                    lib.vigem_target_remove(client, target)
                    lib.vigem_target_free(target)
                lib.vigem_disconnect(client)
                lib.vigem_free(client)
            except OSError:
                pass


__all__ = ["DS4", "X360", "VigemError", "VirtualPad", "driver_installed", "library"]
