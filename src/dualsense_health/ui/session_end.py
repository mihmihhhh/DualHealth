"""The app's side of Windows log off / shut down (§71; the why is in monitor/session_end.py).

Qt answers WM_ENDSESSION by calling exit() and, as its own source says, the process is killed straight after, so
closeEvent and aboutToQuit can't be relied on there. A native event filter sees the message first and runs the app's
normal close (sound off, tests put the controller back, recorder closed with handover, lock released) before Qt and
Windows carry on. commitDataRequest (WM_QUERYENDSESSION) isn't used: the log off can still be cancelled then.
"""

from __future__ import annotations

import sys
from collections.abc import Callable

from PySide6.QtCore import QAbstractNativeEventFilter

from ..monitor.session_end import is_session_ending

NATIVE_TYPES = (b"windows_generic_MSG", "windows_generic_MSG", b"windows_dispatcher_MSG", "windows_dispatcher_MSG")


class EndSessionFilter(QAbstractNativeEventFilter):
    def __init__(self, on_end: Callable[[], None]) -> None:
        super().__init__()
        self.on_end = on_end
        self.ended = False

    def nativeEventFilter(self, event_type, message):  # noqa: N802 - Qt's name
        if event_type in NATIVE_TYPES and not self.ended:
            try:
                from ctypes import wintypes

                msg = wintypes.MSG.from_address(int(message))
                if is_session_ending(msg.message, msg.wParam):
                    self.ended = True
                    self.on_end()  # synchronous: done before Windows ends the process
            except Exception:  # noqa: BLE001 - never break Qt's event handling
                pass
        return False, 0  # Qt carries on as usual


def install(app, on_end: Callable[[], None], platform: str = sys.platform) -> EndSessionFilter | None:
    """Windows only. Keep the returned filter alive (Qt doesn't own it)."""
    if platform != "win32" or app is None:
        return None
    f = EndSessionFilter(on_end)
    app.installNativeEventFilter(f)
    return f
