"""Which sound devices Windows uses by default, so the app can say when Windows switched them to the controller.

Owner's PC (§81): plugging the controller into a USB port Windows hadn't seen it on makes new sound devices, and
Windows then made the controller its default microphone and communications speaker (sometimes the main speaker too).
Every program then records from the controller, and anything following the default plays on it. The app never
changes Windows' choice (that is a Windows setting); it only reads it, through Core Audio (IMMDeviceEnumerator),
with plain ctypes so nothing new is installed.
"""

from __future__ import annotations

import ctypes
import sys
import uuid
from collections.abc import Callable

from ..i18n import mark, tr

RENDER, CAPTURE = 0, 1  # EDataFlow
CONSOLE, COMMUNICATIONS = 0, 2  # ERole (eMultimedia = 1 follows eConsole in practice)
ROLES = {  # what we call it → (flow, role)
    "speaker": (RENDER, CONSOLE),
    "microphone": (CAPTURE, CONSOLE),
    "calls speaker": (RENDER, COMMUNICATIONS),
    "calls microphone": (CAPTURE, COMMUNICATIONS),
}
CLSID_MMDeviceEnumerator = "{BCDE0395-E52F-467C-8E3D-C4579291692E}"
IID_IMMDeviceEnumerator = "{A95664D2-9614-4F35-A746-DE8DB63617E6}"
PKEY_FRIENDLY_NAME = ("{a45c254e-df1c-4efd-8020-67d146a850e0}", 14)
VT_LPWSTR = 31


def is_controller(name: str) -> bool:
    n = name.lower()
    return "dualsense" in n or "wireless controller" in n


class _GUID(ctypes.Structure):
    _fields_ = [("data", ctypes.c_ubyte * 16)]

    @classmethod
    def of(cls, text: str) -> _GUID:
        g = cls()
        ctypes.memmove(g.data, uuid.UUID(text).bytes_le, 16)
        return g


class _PROPERTYKEY(ctypes.Structure):
    _fields_ = [("fmtid", _GUID), ("pid", ctypes.c_ulong)]


class _PROPVARIANT(ctypes.Structure):
    _fields_ = [("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort), ("r2", ctypes.c_ushort), ("r3", ctypes.c_ushort),
                ("ptr", ctypes.c_void_p), ("pad", ctypes.c_void_p)]


def _method(obj: ctypes.c_void_p, index: int, *argtypes):
    """COM vtable slot `index` of `obj`, callable with the given argument types (HRESULT result)."""
    vtable = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    proto = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argtypes)
    fn = proto(vtable[index])
    return lambda *a: fn(obj, *a)


def _release(obj: ctypes.c_void_p) -> None:
    if obj:
        _method(obj, 2)()


def _default_name(enum: ctypes.c_void_p, flow: int, role: int) -> str:
    dev, store = ctypes.c_void_p(), ctypes.c_void_p()
    try:
        if _method(enum, 4, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p))(flow, role, ctypes.byref(dev)):
            return ""  # no default for this role (no device of that kind)
        if _method(dev, 4, ctypes.c_ulong, ctypes.POINTER(ctypes.c_void_p))(0, ctypes.byref(store)):
            return ""
        key = _PROPERTYKEY(_GUID.of(PKEY_FRIENDLY_NAME[0]), PKEY_FRIENDLY_NAME[1])
        pv = _PROPVARIANT()
        if _method(store, 5, ctypes.POINTER(_PROPERTYKEY), ctypes.POINTER(_PROPVARIANT))(
                ctypes.byref(key), ctypes.byref(pv)):
            return ""
        try:
            return ctypes.wstring_at(pv.ptr) if pv.vt == VT_LPWSTR and pv.ptr else ""
        finally:
            ctypes.windll.ole32.PropVariantClear(ctypes.byref(pv))
    finally:
        _release(store)
        _release(dev)


def default_devices() -> dict[str, str]:
    """{"speaker": name, "microphone": name, "calls speaker": …, "calls microphone": …}; {} off Windows or on error."""
    if sys.platform != "win32":
        return {}
    ole32 = ctypes.windll.ole32
    hr_init = ole32.CoInitializeEx(None, 0x2)  # S_OK / S_FALSE: ours to balance; RPC_E_CHANGED_MODE: Qt's, fine
    enum = ctypes.c_void_p()
    try:
        ole32.CoCreateInstance.argtypes = [ctypes.POINTER(_GUID), ctypes.c_void_p, ctypes.c_ulong,
                                           ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p)]
        if ole32.CoCreateInstance(ctypes.byref(_GUID.of(CLSID_MMDeviceEnumerator)), None, 0x17,
                                  ctypes.byref(_GUID.of(IID_IMMDeviceEnumerator)), ctypes.byref(enum)):
            return {}
        return {what: _default_name(enum, flow, role) for what, (flow, role) in ROLES.items()}
    except (OSError, ValueError):
        return {}
    finally:
        _release(enum)
        if hr_init in (0, 1):
            ole32.CoUninitialize()


def switched_to_controller(read: Callable[[], dict[str, str]] = default_devices) -> list[str]:
    """The roles Windows has given to the controller, main ones first ("speaker", "microphone", …)."""
    return [what for what, name in read().items() if name and is_controller(name)]


WORDS = {"speaker": mark("speaker"), "microphone": mark("microphone")}  # the main roles, as shown in a sentence


def switched_text(roles: list[str]) -> str:
    """One plain sentence for the app's passing message, '' when nothing to say."""
    main = [r for r in roles if r in ("speaker", "microphone")]
    calls = [r for r in roles if r.startswith("calls ")]
    if not main and not calls:
        return ""
    if main:
        if len(main) == 2:
            what = tr("speaker and microphone") if main[0] == "speaker" else tr("microphone and speaker")
        else:
            what = tr(WORDS[main[0]])
        return (tr("Windows made the controller your PC's {what}.", what=what) + " "
                + tr("If you didn't mean that, change it in Windows' Sound settings."))
    return (tr("Windows made the controller your PC's speaker and microphone for calls.") + " "
            + tr("If you didn't mean that, change it in Windows' Sound settings."))
