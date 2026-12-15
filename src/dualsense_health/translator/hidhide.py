"""Hide the real DualSense from games while the Xbox translator runs, so they see one controller, not two (§87).

Uses HidHide (Nefarius, MIT) if the person already has it; DualHealth never installs it. Its control device
(\\\\.\\HidHide) needs no admin rights. Released HidHide (1.5.230) only has a *persistent* hide list: an entry that
isn't taken back keeps the controller hidden from games, even after a restart. So, following HidHide's own advice
("don't assume exclusive ownership of the configuration"):

- only entries DualHealth added are ever removed; the user's own HidHide setup is never touched;
- before changing anything, what is about to be added is written to a journal (data folder); undoing replays it;
- `recover()` undoes a journal left by a process that is gone (a crash): the app runs it at start, the background
  tracker every second, the uninstaller always;
- if the driver has the newer *session* hide list (entries the driver drops itself when the process ends, however it
  ends), that is used instead and nothing persistent is written.

DualHealth's own program is put on HidHide's allowed list first, so the app keeps seeing the controller it hides.
"""

from __future__ import annotations

import functools
import json
import os
import sys
from collections.abc import Iterable
from pathlib import Path

from ..i18n import tr

DEVICE = r"\\.\HidHide"
JOURNAL = "hidhide_journal.json"
SONY = 0x054C
DUALSENSE_PIDS = (0x0CE6, 0x0DF2)  # DualSense, DualSense Edge


def _ctl(fn: int) -> int:  # CTL_CODE(32769, fn, METHOD_BUFFERED, FILE_READ_DATA)
    return (32769 << 16) | (1 << 14) | (fn << 2)


GET_WHITELIST, SET_WHITELIST, GET_BLACKLIST, SET_BLACKLIST = _ctl(2048), _ctl(2049), _ctl(2050), _ctl(2051)
GET_ACTIVE, SET_ACTIVE, ADD_SESSION_BLACKLIST, CLR_SESSION_BLACKLIST = _ctl(2052), _ctl(2053), _ctl(2056), _ctl(2057)


class HidHideError(RuntimeError):
    """Plain words: why the DualSense couldn't be hidden (the translator still runs)."""


# ------------------------------------------------------------------------------------------ pure helpers
def multi_sz(items: Iterable[str]) -> bytes:
    """A MULTI_SZ buffer: each string null-terminated, one more null at the end (UTF-16)."""
    items = [i for i in items if i]
    return ("".join(i + "\0" for i in items) + "\0").encode("utf-16-le") if items else "\0\0".encode("utf-16-le")


def parse_multi_sz(raw: bytes) -> list[str]:
    return [s for s in raw.decode("utf-16-le", errors="replace").split("\0") if s]


def instance_id(hid_path: str | bytes) -> str:
    """hidapi's path → the device instance id HidHide lists ("HID\\VID_054C&PID_0CE6&MI_03\\7&…&0&0000").
    \\\\?\\HID#VID_054C&PID_0CE6&MI_03#7&8031ef1&0&0000#{4d1e55b2-…}  →  HID\\VID_054C&PID_0CE6&MI_03\\7&8031EF1&0&0000
    """
    p = hid_path.decode(errors="replace") if isinstance(hid_path, bytes) else hid_path
    for prefix in ("\\\\?\\", "\\??\\"):
        if p.startswith(prefix):
            p = p[len(prefix):]
    if p.endswith("}") and "#{" in p:
        p = p[: p.rindex("#{")]
    return p.replace("#", "\\").upper()


def dualsense_ids() -> list[str]:
    """Every DualSense HID device present now (USB and/or Bluetooth), as instance ids."""
    import hid

    ids = []
    for d in hid.enumerate(SONY, 0):
        if d.get("product_id") in DUALSENSE_PIDS:
            i = instance_id(d["path"])
            if i not in ids:
                ids.append(i)
    return ids


@functools.cache
def _kernel32():
    """kernel32 with the signatures used here, set up once."""
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.GetFinalPathNameByHandleW.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
    k32.GetFinalPathNameByHandleW.restype = wintypes.DWORD
    k32.QueryDosDeviceW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
    k32.DeviceIoControl.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                                    ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
    k32.DeviceIoControl.restype = wintypes.BOOL
    return k32


def nt_path(path: str) -> str | None:
    """The file's final path as the kernel names it (\\Device\\HarddiskVolume4\\…), with every junction and link
    resolved. None if Windows can't say."""
    import ctypes
    from ctypes import wintypes

    k32 = _kernel32()
    h = k32.CreateFileW(path, 0, 7, None, 3, 0x02000000, None)  # no access, share all, OPEN_EXISTING, BACKUP_SEMANTICS
    if h in (None, wintypes.HANDLE(-1).value):
        return None
    try:
        buf = ctypes.create_unicode_buffer(32768)
        n = k32.GetFinalPathNameByHandleW(h, buf, len(buf), 0x2)  # VOLUME_NAME_NT
        return buf.value[:n] if 0 < n < len(buf) else None
    finally:
        k32.CloseHandle(h)


@functools.cache
def own_image() -> str:
    """This process's program as HidHide matches it: the full image name with the volume's device path
    (\\Device\\HarddiskVolume3\\…\\python.exe), the file the process really runs (not a venv launcher), with
    links resolved. Found on the owner's PC (2026-12-14): uv's Python sits behind a junction (cpython-3.12-… →
    cpython-3.12.16-…), the name the program sees itself by; HidHide checks the real one, so the unresolved name
    hid the controller from DualHealth itself."""
    import ctypes

    k32 = _kernel32()
    buf = ctypes.create_unicode_buffer(32768)
    n = k32.GetModuleFileNameW(None, buf, len(buf))
    path = buf.value[:n] if n else sys.executable
    final = nt_path(path)
    if final:
        return final
    drive, rest = os.path.splitdrive(path)
    if drive and len(drive) == 2:
        target = ctypes.create_unicode_buffer(1024)
        if k32.QueryDosDeviceW(drive, target, len(target)):
            return target.value + rest
    return path


def installed() -> bool:
    """Is HidHide there? Its service is registered (Windows only)."""
    if sys.platform != "win32" or os.environ.get("DSH_NO_HIDHIDE"):  # tests: never the real driver
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Services\HidHide"):
            return True
    except OSError:
        return False


STACK_KEY = ("{540B947E-8B40-45BC-A8A2-6A0B894CBDA2}", 14)  # DEVPKEY_Device_Stack: the drivers on a device


def has_hidhide(stack: Iterable[str]) -> bool:
    return any(s.strip().lower() == "\\driver\\hidhide" for s in stack)


def not_attached(ids: Iterable[str]) -> list[str]:
    """The devices HidHide isn't attached to yet: installed while they were connected, so it only takes them over
    after a replug or a restart (§87). Hiding them does nothing until then. Unknown counts as attached (no nagging)."""
    if sys.platform != "win32" or os.environ.get("DSH_NO_HIDHIDE"):
        return []
    import ctypes
    import uuid
    from ctypes import wintypes

    class DEVPROPKEY(ctypes.Structure):  # noqa: N801 - the Windows name
        _fields_ = [("fmtid", ctypes.c_byte * 16), ("pid", wintypes.ULONG)]

    try:
        cm = ctypes.WinDLL("cfgmgr32")
    except OSError:
        return []
    key = DEVPROPKEY()
    ctypes.memmove(key.fmtid, uuid.UUID(STACK_KEY[0]).bytes_le, 16)
    key.pid = STACK_KEY[1]
    out = []
    for i in ids:
        dn = wintypes.DWORD(0)
        if cm.CM_Locate_DevNodeW(ctypes.byref(dn), ctypes.c_wchar_p(i), 0) != 0:
            continue
        ptype, size = wintypes.ULONG(0), wintypes.ULONG(0)
        cm.CM_Get_DevNode_PropertyW(dn, ctypes.byref(key), ctypes.byref(ptype), None, ctypes.byref(size), 0)
        if not size.value:
            continue
        buf = ctypes.create_string_buffer(size.value)
        if cm.CM_Get_DevNode_PropertyW(dn, ctypes.byref(key), ctypes.byref(ptype), buf, ctypes.byref(size), 0) != 0:
            continue
        if not has_hidhide(parse_multi_sz(buf.raw[: size.value])):
            out.append(i)
    return out


def can_still_see() -> bool:
    """After hiding: does DualHealth itself still find and open the DualSense? If HidHide didn't let it through,
    the hiding must be taken back at once, or the next reconnect would cut the translator off."""
    import hid

    for d in hid.enumerate(SONY, 0):
        if d.get("product_id") in DUALSENSE_PIDS:
            try:
                dev = hid.device()
                dev.open_path(d["path"])
                dev.close()
                return True
            except (OSError, ValueError):
                return False
    return False


# ------------------------------------------------------------------------------------------ the driver
class Driver:
    """HidHide's control device. Each call opens and closes it (it's rare: switching on, off, a reconnect)."""

    def __init__(self) -> None:
        if sys.platform != "win32" or os.environ.get("DSH_NO_HIDHIDE"):
            raise HidHideError(tr("HidHide is for Windows."))
        import ctypes
        from ctypes import wintypes

        self._ct, self._wt = ctypes, wintypes
        self._k32 = _kernel32()
        self._h = None

    def __enter__(self) -> Driver:
        h = self._k32.CreateFileW(DEVICE, 0x80000000, 3, None, 3, 0, None)  # GENERIC_READ, share r/w, OPEN_EXISTING
        if h in (None, self._wt.HANDLE(-1).value):
            raise HidHideError(tr("HidHide isn't running (is it installed? a restart may be needed after installing)."))
        self._h = h
        return self

    def __exit__(self, *_exc) -> None:
        if self._h is not None:
            self._k32.CloseHandle(self._h)
            self._h = None

    def _io(self, code: int, data: bytes = b"", out_size: int = 0) -> tuple[bool, bytes]:
        ct = self._ct
        inb = ct.create_string_buffer(data, len(data)) if data else None
        outb = ct.create_string_buffer(out_size) if out_size else None
        got = self._wt.DWORD(0)
        ok = self._k32.DeviceIoControl(self._h, code, inb, len(data), outb, out_size, ct.byref(got), None)
        return bool(ok), (outb.raw[: got.value] if outb is not None else b"")

    def _get_list(self, code: int) -> list[str]:
        size = 0
        # size first (empty output), then the list
        got = self._wt.DWORD(0)
        if self._k32.DeviceIoControl(self._h, code, None, 0, None, 0, self._ct.byref(got), None):
            size = got.value
        ok, raw = self._io(code, out_size=max(size, 2) + 2)
        if not ok:
            raise HidHideError(tr("Couldn't read HidHide's settings."))
        return parse_multi_sz(raw)

    def _set_list(self, code: int, items: list[str]) -> None:
        if not self._io(code, multi_sz(items))[0]:
            raise HidHideError(tr("Couldn't change HidHide's settings."))

    def whitelist(self) -> list[str]:
        return self._get_list(GET_WHITELIST)

    def set_whitelist(self, items: list[str]) -> None:
        self._set_list(SET_WHITELIST, items)

    def blacklist(self) -> list[str]:
        return self._get_list(GET_BLACKLIST)

    def set_blacklist(self, items: list[str]) -> None:
        self._set_list(SET_BLACKLIST, items)

    def active(self) -> bool:
        ok, raw = self._io(GET_ACTIVE, out_size=1)
        if not ok:
            raise HidHideError(tr("Couldn't read HidHide's state."))
        return bool(raw[:1] == b"\x01")

    def set_active(self, on: bool) -> None:
        if not self._io(SET_ACTIVE, b"\x01" if on else b"\x00")[0]:
            raise HidHideError(tr("Couldn't switch HidHide on."))

    def add_session(self, ids: list[str]) -> bool:
        """The newer per-process hide list (dropped by the driver when we exit). False if this HidHide hasn't it."""
        return self._io(ADD_SESSION_BLACKLIST, multi_sz(ids))[0]

    def clear_session(self) -> None:
        self._io(CLR_SESSION_BLACKLIST)


# ------------------------------------------------------------------------------------------ the cloak
def _same(a: str, b: str) -> bool:
    return a.casefold() == b.casefold()


def _has(items: list[str], x: str) -> bool:
    return any(_same(i, x) for i in items)


def _alive(pid: int, created: float) -> bool:
    import psutil

    try:
        p = psutil.Process(pid)
        return abs(p.create_time() - created) < 1.0
    except psutil.Error:
        return False


class Cloak:
    """What DualHealth hid, and how to take it back. `driver` makes a fresh Driver (a fake in tests)."""

    def __init__(self, driver=Driver, data: Path | None = None, image: str | None = None) -> None:
        self._driver = driver
        if data is None:
            from ..storage.paths import data_dir

            data = data_dir()
        self.journal_path = Path(data) / JOURNAL
        self._image = image
        self.hidden: list[str] = []
        self.session = False

    # ---- journal
    def _read(self) -> dict | None:
        try:
            j = json.loads(self.journal_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return j if isinstance(j, dict) else None  # a damaged journal is no journal (audit: it crashed switch-off)

    def _write(self, j: dict) -> None:
        self.journal_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.journal_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(j, indent=1), encoding="utf-8")
        os.replace(tmp, self.journal_path)

    def _me(self) -> dict:
        import psutil

        p = psutil.Process()
        return {"pid": p.pid, "created": p.create_time()}

    # ---- hide / show
    def hide(self, ids: list[str]) -> list[str]:
        """Hide these devices from every program except DualHealth. Returns what is hidden now."""
        ids = [i for i in ids if i]
        if not ids:
            return self.hidden
        with self._driver() as d:
            image = self._image or own_image()
            white, black, active = d.whitelist(), d.blacklist(), d.active()
            # the newer per-process list, if this HidHide has it: the driver drops it when we exit, however we exit
            session = d.add_session(ids) if (self.session or not self.hidden) else False
            add_white = [] if _has(white, image) else [image]
            add_black = [] if session else [i for i in ids if not _has(black, i)]
            j = self._read() or {"black": [], "white": [], "activated": False}
            j.update(self._me())  # an old journal kept from a failed recovery is ours now
            j["white"] = sorted(set(j["white"]) | set(add_white))
            j["black"] = sorted(set(j["black"]) | set(add_black))
            j["activated"] = j["activated"] or not active
            self._write(j)  # written BEFORE the change: a crash in the middle is still undone
            if add_white:
                d.set_whitelist(white + add_white)
                if not _has(d.whitelist(), image):
                    raise HidHideError(
                        tr("HidHide didn't accept DualHealth on its allowed list, so nothing was hidden."))
            if add_black:
                d.set_blacklist(black + add_black)
            if not active:
                d.set_active(True)
        self.session = session
        self.hidden = sorted(set(self.hidden) | set(ids))
        return self.hidden

    def show(self) -> None:
        """Take back everything DualHealth hid (only its own entries). Safe to call any time."""
        j = self._read()
        if self.session:
            try:
                with self._driver() as d:
                    d.clear_session()
            except HidHideError:
                pass  # the driver drops session entries itself when we exit
            self.session = False
        if j is not None:
            undo(self._driver, j)
            try:
                self.journal_path.unlink()
            except OSError:
                pass
        self.hidden = []

    def recover(self) -> bool:
        """Undo a journal left by a DualHealth process that's gone (a crash). True if something was undone."""
        j = self._read()
        if j is None:
            return False
        if _alive(int(j.get("pid", -1)), float(j.get("created", 0))):
            return False
        try:
            undo(self._driver, j)
        except HidHideError:
            return False  # HidHide not reachable right now: try again next time
        try:
            self.journal_path.unlink()
        except OSError:
            pass
        return True


def undo(driver, j: dict) -> None:
    """Remove exactly the journal's entries; switch hiding off only if DualHealth switched it on."""
    with driver() as d:
        black = d.blacklist()
        keep = [b for b in black if not _has(j.get("black", []), b)]
        if len(keep) != len(black):
            d.set_blacklist(keep)
        white = d.whitelist()
        keep_w = [w for w in white if not _has(j.get("white", []), w)]
        if len(keep_w) != len(white):
            d.set_whitelist(keep_w)
        if j.get("activated") and d.active():  # it was off before DualHealth: off again, even with the
            d.set_active(False)  # person's own entries left (they were inactive, so they must stay inactive)


def recover_quietly(data: Path | None = None) -> bool:
    """For the tracker and the uninstaller: undo a crashed app's hiding if there's a journal; never raises."""
    try:
        from ..storage.paths import data_dir

        path = Path(data or data_dir()) / JOURNAL
        if not path.exists() or not installed():
            return False
        return Cloak(data=path.parent).recover()
    except Exception:  # noqa: BLE001 - housekeeping must never break the caller
        return False


__all__ = ["Cloak", "Driver", "HidHideError", "dualsense_ids", "installed", "instance_id", "recover_quietly"]
