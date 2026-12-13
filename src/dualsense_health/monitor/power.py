"""Keep Windows from throttling the background tracker (§71).

Windows 10 (1709+) and 11 can run a background process in "EcoQoS" / efficiency mode: slower cores, stretched
timers. On the Mac the same kind of throttling dropped 0.7–13 % of reports (§31) until the tracker asked for
Interactive priority. Here the tracker opts out with SetProcessInformation(ProcessPowerThrottling): execution speed
throttling off. The tracker sleeps inside blocking HID reads, so this costs no extra CPU.

Whether Windows really throttles it is measured with the controller (WINDOWS_HANDOVER 7D, tools/background_bench.py
--tracker). Set DSH_ALLOW_THROTTLING=1 to leave Windows' default for that comparison.
"""

from __future__ import annotations

import os
import sys

PROCESS_POWER_THROTTLING = 4  # PROCESS_INFORMATION_CLASS.ProcessPowerThrottling
PROCESS_POWER_THROTTLING_CURRENT_VERSION = 1
PROCESS_POWER_THROTTLING_EXECUTION_SPEED = 0x1


def opt_out_of_throttling(kernel32=None, platform: str = sys.platform) -> bool:
    """Ask Windows not to throttle this process. True when Windows accepted; False elsewhere, when switched off by
    DSH_ALLOW_THROTTLING=1, or when this Windows doesn't know the setting (older than 1709). Never raises."""
    if platform != "win32" or os.environ.get("DSH_ALLOW_THROTTLING") == "1":
        return False
    import ctypes
    from ctypes import wintypes

    class ThrottlingState(ctypes.Structure):
        # c_uint32, not wintypes.ULONG: ULONG is 8 bytes on macOS/Linux, so the size test failed there (Windows: same 4)
        _fields_ = [("Version", ctypes.c_uint32), ("ControlMask", ctypes.c_uint32), ("StateMask", ctypes.c_uint32)]

    try:
        if kernel32 is None:
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.GetCurrentProcess.restype = wintypes.HANDLE
            kernel32.SetProcessInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                                       wintypes.DWORD]
            kernel32.SetProcessInformation.restype = wintypes.BOOL
        # ControlMask = "I'm deciding execution speed myself", StateMask 0 = "don't throttle it"
        state = ThrottlingState(PROCESS_POWER_THROTTLING_CURRENT_VERSION, PROCESS_POWER_THROTTLING_EXECUTION_SPEED, 0)
        return bool(kernel32.SetProcessInformation(kernel32.GetCurrentProcess(), PROCESS_POWER_THROTTLING,
                                                   ctypes.byref(state), ctypes.sizeof(state)))
    except (OSError, AttributeError):
        return False
