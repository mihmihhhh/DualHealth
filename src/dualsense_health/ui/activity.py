"""Is anyone looking? One app-wide answer, so everything that animates or polls can back off together (§44).

    FRONT   the window is visible and the app is active: full rate
    BEHIND  visible, but another app is in front: animation slows right down, the music fades away
    AWAY    minimised, hidden or completely covered by other windows: nothing animates, nothing plays, the UI
            hears from the controller a few times a second. Health recording (reader thread) carries on as before.

Covered windows: macOS tells Qt when a window is fully occluded, and Qt reports it as "not exposed"; that is the
signal used here, so a window buried under others costs the same as a minimised one. Windows never reports that, so
there a full-screen app in front, on the same screen, counts as AWAY too: a game played over the open app
(rechecked every COVER_CHECK_MS while BEHIND, since a game can go full screen without a focus change).

Usage:  from .activity import activity, AWAY
        activity().changed.connect(lambda level: ...)   # FRONT / BEHIND / AWAY
        activity().level
The 3D view follows it too (main_window._on_activity → view.set_activity: lower frame cap BEHIND, paused AWAY, released
after minutes AWAY, §95). Polling timers that only keep the UI fresh use park_while_away() and rest while AWAY.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QApplication, QWidget

FRONT, BEHIND, AWAY = "front", "behind", "away"
SETTLE_MS = 250  # a window flickering through states (minimise animation, Space switch) settles before we act
COVER_CHECK_MS = 2000  # Windows, while BEHIND: is a full-screen app now covering our screen?


def covered_by_fullscreen(window: QWidget) -> bool:
    """Windows: the app in front fills the whole screen our window is on (a full-screen game). Never raises."""
    import sys

    if sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32")
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.MonitorFromWindow.restype = wintypes.HANDLE
        user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
        user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                        ("dwFlags", wintypes.DWORD)]

        user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MONITORINFO)]
        front = user32.GetForegroundWindow()
        ours = int(window.winId())
        if not front or front == ours:
            return False
        mon = user32.MonitorFromWindow(front, 2)  # MONITOR_DEFAULTTONEAREST
        if not mon or mon != user32.MonitorFromWindow(ours, 2):
            return False  # the game is on another screen: we're still in view
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        rect = wintypes.RECT()
        if not user32.GetMonitorInfoW(mon, ctypes.byref(info)) or not user32.GetWindowRect(front, ctypes.byref(rect)):
            return False
        m = info.rcMonitor
        return rect.left <= m.left and rect.top <= m.top and rect.right >= m.right and rect.bottom >= m.bottom
    except Exception:  # noqa: BLE001 - a guess at being covered must never break the window
        return False


class Activity(QObject):
    changed = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.level = FRONT
        self._window: QWidget | None = None
        self._parked: list[tuple[QTimer, object]] = []  # (timer, unless): polling timers that rest while AWAY (§95)
        self._resting: list[QTimer] = []  # the ones actually stopped by the current AWAY
        self._settle = QTimer(self, singleShot=True, interval=SETTLE_MS)
        self._settle.timeout.connect(self._update)
        self._cover = QTimer(self, interval=COVER_CHECK_MS)  # Windows only runs it, and only while BEHIND/covered
        self._cover.timeout.connect(self._update)
        app = QApplication.instance()
        if app is not None:
            app.applicationStateChanged.connect(lambda _s: self._update())

    def watch(self, window: QWidget) -> None:
        """The main window: its state, visibility and exposure decide the level."""
        self._window = window
        window.installEventFilter(self)
        self._update()

    def eventFilter(self, obj, ev) -> bool:  # noqa: N802
        try:
            return self._filter(obj, ev)
        except RuntimeError:  # the window was deleted while closing (shiboken): nothing left to watch
            self._window = None
            return False

    def _filter(self, obj, ev) -> bool:
        if ev.type() in (QEvent.Type.WindowStateChange, QEvent.Type.Show, QEvent.Type.Hide, QEvent.Type.Expose):
            self._settle.start()  # coalesce bursts of events; act on where things land
        if ev.type() == QEvent.Type.WinIdChange or (ev.type() == QEvent.Type.Show and obj is self._window):
            self._watch_handle()
        return False

    def _watch_handle(self) -> None:
        """Exposure events arrive on the native QWindow, not the widget."""
        handle = self._window.windowHandle() if self._window is not None else None
        if handle is not None and not getattr(handle, "_dsh_watched", False):
            handle._dsh_watched = True
            handle.installEventFilter(self)

    def compute(self) -> str:
        w = self._window
        if w is None:
            return FRONT
        handle = w.windowHandle()
        minimised = bool(w.windowState() & Qt.WindowState.WindowMinimized)
        exposed = handle.isExposed() if handle is not None else w.isVisible()
        if minimised or not w.isVisible() or not exposed:
            return AWAY
        app = QApplication.instance()
        active = app is None or app.applicationState() == Qt.ApplicationState.ApplicationActive
        if active:
            return FRONT
        return AWAY if covered_by_fullscreen(w) else BEHIND

    def _update(self) -> None:
        import sys

        level = self.compute()
        app = QApplication.instance()
        inactive = app is not None and app.applicationState() != Qt.ApplicationState.ApplicationActive
        visible = self._window is not None and self._window.isVisible() and not (
            self._window.windowState() & Qt.WindowState.WindowMinimized)
        if sys.platform == "win32" and inactive and visible:  # behind something: watch for a full-screen game
            if not self._cover.isActive():
                self._cover.start()
        else:
            self._cover.stop()
        self._set(level)

    def force(self, level: str) -> None:
        """Tests and tools: pretend (offscreen windows can't be covered or truly minimised)."""
        self._settle.stop()
        self._set(level)

    def _set(self, level: str) -> None:
        if level == self.level:
            return
        self.level = level
        self._rest_parked(level == AWAY)  # before anyone else hears of it: a listener sees the timers already quiet
        self.changed.emit(level)

    def park_while_away(self, timer: QTimer, unless=None) -> None:
        """A polling timer that only keeps the UI up to date (Cancel button, page sync, presence poll):
        nobody is looking while AWAY, so it stops, and on return it starts again and fires once to catch up (§95: each
        was a wake-up several times a second while the window stayed hidden). `unless()` true = keep it running."""
        self._parked.append((timer, unless))
        timer.destroyed.connect(lambda _o=None, t=timer: self._forget(t))
        if self.level == AWAY and timer.isActive() and not (unless and unless()):
            timer.stop()
            self._resting.append(timer)

    def _forget(self, timer: QTimer) -> None:
        self._parked = [p for p in self._parked if p[0] is not timer]
        self._resting = [t for t in self._resting if t is not timer]

    def _rest_parked(self, away: bool) -> None:
        if away:
            for timer, unless in list(self._parked):
                try:
                    if timer.isActive() and not (unless and unless()):
                        timer.stop()
                        self._resting.append(timer)
                except RuntimeError:  # the timer's owner was deleted
                    self._forget(timer)
        else:
            resting, self._resting = self._resting, []
            for timer in resting:
                try:
                    timer.start()
                    QTimer.singleShot(0, timer.timeout.emit)
                except RuntimeError:
                    self._forget(timer)


_activity: Activity | None = None


def activity() -> Activity:
    global _activity
    if _activity is None:
        _activity = Activity()
    return _activity
