"""Windows log off / shut down: save before Windows ends the process (§71).

On the Mac, logout sends the tracker SIGTERM (saved, §56). On Windows a process without a window is simply ended at
log off, losing the minute in memory. Windows asks every top-level window first: WM_QUERYENDSESSION ("may I?"), then
WM_ENDSESSION with wParam TRUE ("it's happening"); the process ends right after that message returns. So:
  - the tracker (no Qt) runs a hidden top-level window on its own thread (watch()), and saves on WM_ENDSESSION;
  - the app (Qt) watches the same message with a native event filter (ui/session_end.py).
WM_QUERYENDSESSION is answered "yes" and nothing is saved there: another app can still cancel the log off.
Message-only windows (HWND_MESSAGE) never get these broadcasts, so this is a real, never-shown window.
"""

from __future__ import annotations

import sys
import threading
from collections.abc import Callable

WM_QUERYENDSESSION = 0x0011
WM_ENDSESSION = 0x0016
WM_CLOSE = 0x0010
WM_DESTROY = 0x0002


def is_session_ending(message: int, wparam: int) -> bool:
    """WM_ENDSESSION with wParam TRUE: the session really ends (FALSE = it was cancelled)."""
    return message == WM_ENDSESSION and bool(wparam)


class Watcher:
    """The hidden window and its thread. `hwnd` for tests; stop() closes it."""

    def __init__(self, on_end: Callable[[], None]) -> None:
        self.on_end = on_end
        self.hwnd = 0
        self.ended = False
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run, name="session-end", daemon=True)

    def start(self) -> Watcher:
        self._thread.start()
        self._ready.wait(5)
        return self

    def stop(self) -> None:
        """Close the window and end its thread. Never raises: it runs in the tracker's cleanup (§80)."""
        try:
            if self.hwnd:
                import ctypes
                from ctypes import wintypes

                user32 = ctypes.WinDLL("user32", use_last_error=True)  # own copy: typed, not windll's shared one
                user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
                user32.PostMessageW.restype = wintypes.BOOL
                user32.PostMessageW(self.hwnd, WM_CLOSE, 0, 0)
            self._thread.join(2)
        except Exception:  # noqa: BLE001 - a window we can't close dies with the process anyway
            pass

    def _run(self) -> None:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        LRESULT = ctypes.c_ssize_t  # noqa: N806 - Win32 names
        WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)  # noqa: N806

        class WNDCLASSW(ctypes.Structure):
            _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                        ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
                        ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
                        ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR)]

        user32.DefWindowProcW.restype = LRESULT
        user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user32.CreateWindowExW.restype = wintypes.HWND
        user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                           ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND,
                                           wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
        user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
        kernel32.GetModuleHandleW.restype = wintypes.HMODULE

        def proc(hwnd, msg, wparam, lparam):
            if msg == WM_QUERYENDSESSION:
                return 1  # yes: nothing to save yet, the log off may still be cancelled
            if is_session_ending(msg, wparam):
                if not self.ended:
                    self.ended = True
                    try:
                        self.on_end()  # must finish its save before returning: Windows ends us right after
                    except Exception:  # noqa: BLE001 - a failed save must still let Windows log off
                        pass
                return 0
            if msg == WM_DESTROY:
                user32.PostQuitMessage(0)
                return 0
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        self._proc = WNDPROC(proc)  # kept alive as long as the window
        hinst = kernel32.GetModuleHandleW(None)
        cls = WNDCLASSW(lpfnWndProc=self._proc, hInstance=hinst, lpszClassName=f"DualHealthSessionEnd{id(self)}")
        if not user32.RegisterClassW(ctypes.byref(cls)):
            self._ready.set()
            return
        self.hwnd = user32.CreateWindowExW(0, cls.lpszClassName, "DualHealth", 0, 0, 0, 0, 0, None, None, hinst,
                                           None) or 0  # WS_OVERLAPPED, never shown
        self._ready.set()
        if not self.hwnd:
            return
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        self.hwnd = 0


def watch(on_end: Callable[[], None], platform: str = sys.platform) -> Watcher | None:
    """Windows: call on_end() (synchronously, before Windows ends this process) when the session ends. None elsewhere
    or if the window can't be made; never raises."""
    if platform != "win32":
        return None
    try:
        w = Watcher(on_end).start()
    except (OSError, AttributeError):
        return None
    return w if w.hwnd else None
