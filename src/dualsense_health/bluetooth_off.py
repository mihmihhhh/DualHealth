"""Turn the controller off from the computer: drop its Bluetooth link, and the DualSense switches itself off.

This is what the PS5's "turn off controller" does: the host closes the connection and the pad, with no link, powers
down. Press PS and it connects again by itself, to the last device it was paired with. Nothing is written to the
controller and nothing is paired or forgotten.

    disconnect(mac)                  -> Result       macOS: IOBluetoothDevice.closeConnection; Windows:
                                                     IOCTL_BTH_DISCONNECT_DEVICE on the Bluetooth radio (as DS4Windows)
    disconnect(mac, dry_run=True)    -> Result       finds the device and stops short of closing anything

Over USB the cable powers the controller, so there is nothing to drop (`Outcome.USB`, decided by the caller from the
transport: see ui/hub.py). Linux has no supported route here (`Outcome.UNSUPPORTED`): the person is told to hold PS.

macOS has no new dependency: the IOBluetooth framework is loaded with pyobjc-core's `objc.loadBundle`. A call into it
can block for good when the system has not (yet) allowed the app to use Bluetooth (the question cannot be answered
while the call waits), so the call runs on its own thread and gives up after `TIMEOUT_S`: `Outcome.TIMEOUT`.

Windows is written from the documented IOCTL and DS4Windows' use of it and has not run on a real PC yet: what to check
is in docs/notes-incoming/turn_off_controller_windows.md.
"""

from __future__ import annotations

import sys
import threading
from dataclasses import dataclass
from enum import StrEnum

TIMEOUT_S = 6.0  # the longest the OS call may take before the app stops waiting for it
KIO_RETURN_SUCCESS = 0  # IOReturn of closeConnection

# CTL_CODE(FILE_DEVICE_BLUETOOTH = 0x41, function 3, METHOD_BUFFERED, FILE_ANY_ACCESS)  (bthioctl.h)
IOCTL_BTH_DISCONNECT_DEVICE = 0x41000C


class Outcome(StrEnum):
    DONE = "done"  # the link was closed: the controller turns itself off
    USB = "usb"  # on a cable: it can't be turned off from here
    NOT_FOUND = "not_found"  # the computer has no connected Bluetooth device with that address
    TIMEOUT = "timeout"  # the system did not answer (macOS: Bluetooth not allowed for this app, most often)
    UNSUPPORTED = "unsupported"  # this system has no way here
    FAILED = "failed"  # the system said no
    DRY_RUN = "dry_run"  # found, and ready to close: nothing was closed
    NO_CONTROLLER = "no_controller"  # nothing is connected to turn off


@dataclass(frozen=True, slots=True)
class Result:
    outcome: Outcome
    detail: str = ""  # for the log: never shown

    @property
    def ok(self) -> bool:
        return self.outcome in (Outcome.DONE, Outcome.DRY_RUN)


def normalise(mac: str) -> str | None:
    """'a0:ab:51:12:34:56' / 'A0-AB-51-12-34-56' / 'a0ab51123456' -> 'A0:AB:51:12:34:56'; None if not an address."""
    digits = "".join(c for c in mac if c.isalnum()).upper()
    if len(digits) != 12 or any(c not in "0123456789ABCDEF" for c in digits):
        return None
    return ":".join(digits[i:i + 2] for i in range(0, 12, 2))


def disconnect(mac: str, *, dry_run: bool = False, platform: str | None = None, timeout: float = TIMEOUT_S,
               mac_api=None, win_api=None) -> Result:
    """Drop the Bluetooth link of the device with this address. Never raises. `mac_api` / `win_api` stand in for the
    operating system in tests."""
    address = normalise(mac)
    if address is None:
        return Result(Outcome.NOT_FOUND, f"not a Bluetooth address: {mac!r}")
    plat = platform or sys.platform
    if plat == "darwin":
        return _run_bounded(lambda: _close_mac(address, dry_run, mac_api or _MacApi()), timeout)
    if plat == "win32":
        return _run_bounded(lambda: _close_windows(address, dry_run, win_api or _WinApi()), timeout)
    return Result(Outcome.UNSUPPORTED, plat)


def _run_bounded(work, timeout: float) -> Result:
    """Run the OS call on a daemon thread and stop waiting for it after `timeout` (it may never return)."""
    box: list[Result] = []

    def run() -> None:
        try:
            box.append(work())
        except Exception as exc:  # noqa: BLE001 - whatever the OS layer throws, the answer is "failed"
            box.append(Result(Outcome.FAILED, f"{type(exc).__name__}: {exc}"))

    t = threading.Thread(target=run, name="bluetooth-off", daemon=True)
    t.start()
    t.join(timeout)
    return box[0] if box else Result(Outcome.TIMEOUT, f"no answer in {timeout:g} s")


# ------------------------------------------------------------------------------------------------------------ macOS
class _MacApi:
    """IOBluetooth through pyobjc-core, loaded on first use (the module imports without it)."""

    _cls = None

    def device(self, address: str):
        import objc

        if _MacApi._cls is None:
            objc.loadBundle("IOBluetooth", {}, bundle_path="/System/Library/Frameworks/IOBluetooth.framework")
            _MacApi._cls = objc.lookUpClass("IOBluetoothDevice")
        return _MacApi._cls.deviceWithAddressString_(address.replace(":", "-"))


def _close_mac(address: str, dry_run: bool, api) -> Result:
    dev = api.device(address)
    if dev is None:
        return Result(Outcome.NOT_FOUND, "IOBluetooth does not know this address")
    if not dev.isConnected():
        return Result(Outcome.NOT_FOUND, "known to IOBluetooth, but not connected")
    if dry_run:
        return Result(Outcome.DRY_RUN, "found and connected")
    code = dev.closeConnection()
    if code == KIO_RETURN_SUCCESS:
        return Result(Outcome.DONE, "closeConnection ok")
    return Result(Outcome.FAILED, f"closeConnection returned {code:#x}")


# ---------------------------------------------------------------------------------------------------------- Windows
class _WinApi:
    """bthprops.cpl + kernel32 through ctypes, loaded on first use."""

    def __init__(self) -> None:
        import ctypes
        from ctypes import wintypes

        self.ct = ctypes
        self.wt = wintypes
        self.bth = ctypes.WinDLL("bthprops.cpl", use_last_error=True)
        self.k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self.bth.BluetoothFindFirstRadio.restype = wintypes.HANDLE
        self.bth.BluetoothFindNextRadio.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.HANDLE)]
        self.bth.BluetoothFindRadioClose.argtypes = [wintypes.HANDLE]
        self.k32.DeviceIoControl.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                                             wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
                                             wintypes.LPVOID]
        self.k32.CloseHandle.argtypes = [wintypes.HANDLE]

    def radios(self) -> list:
        """Open handles of every Bluetooth radio (usually one). The caller closes each with `close`."""
        ct, wt = self.ct, self.wt

        class Params(ct.Structure):
            _fields_ = [("dwSize", wt.DWORD)]

        params = Params(ct.sizeof(Params))
        handle = wt.HANDLE()
        find = self.bth.BluetoothFindFirstRadio(ct.byref(params), ct.byref(handle))
        if not find:
            return []
        found = [handle.value]
        try:
            while True:
                nxt = wt.HANDLE()
                if not self.bth.BluetoothFindNextRadio(find, ct.byref(nxt)):
                    break
                found.append(nxt.value)
        finally:
            self.bth.BluetoothFindRadioClose(find)
        return found

    def disconnect(self, radio, address: int) -> int:
        """DeviceIoControl(radio, IOCTL_BTH_DISCONNECT_DEVICE, &BTH_ADDR): 0 on success, else the Windows error."""
        ct, wt = self.ct, self.wt
        addr = ct.c_ulonglong(address)  # BTH_ADDR: the 48-bit address as a number, 0xAABBCCDDEEFF
        got = wt.DWORD(0)
        ok = self.k32.DeviceIoControl(radio, IOCTL_BTH_DISCONNECT_DEVICE, ct.byref(addr), ct.sizeof(addr), None, 0,
                                      ct.byref(got), None)
        return 0 if ok else ct.get_last_error()

    def close(self, radio) -> None:
        self.k32.CloseHandle(radio)


def bth_addr(address: str) -> int:
    """'A0:AB:51:12:34:56' -> 0xA0AB51123456 (the BTH_ADDR number: first byte most significant)."""
    return int(address.replace(":", ""), 16)


def _close_windows(address: str, dry_run: bool, api) -> Result:
    radios = api.radios()
    if not radios:
        return Result(Outcome.NOT_FOUND, "no Bluetooth radio")
    if dry_run:
        for r in radios:
            api.close(r)
        return Result(Outcome.DRY_RUN, f"{len(radios)} radio(s) open; nothing sent")
    errors: list[int] = []
    try:
        for r in radios:
            err = api.disconnect(r, bth_addr(address))
            if err == 0:
                return Result(Outcome.DONE, "IOCTL_BTH_DISCONNECT_DEVICE ok")
            errors.append(err)
    finally:
        for r in radios:
            api.close(r)
    return Result(Outcome.FAILED, "IOCTL_BTH_DISCONNECT_DEVICE error " + ", ".join(str(e) for e in errors))


__all__ = ["IOCTL_BTH_DISCONNECT_DEVICE", "Outcome", "Result", "TIMEOUT_S", "bth_addr", "disconnect", "normalise"]
