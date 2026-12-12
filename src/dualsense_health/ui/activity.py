"""Is anyone looking? One app-wide answer, so everything that animates or polls can back off together (§44).

    FRONT   the window is visible and the app is active: full rate
    BEHIND  visible, but another app is in front: animation slows right down, the music fades away
    AWAY    minimised, hidden or completely covered by other windows: nothing animates, nothing plays, the UI
            hears from the controller a few times a second. Health recording (reader thread) carries on as before.

Covered windows: macOS tells Qt when a window is fully occluded, and Qt reports it as "not exposed"; that is the
signal used here, so a window buried under others costs the same as a minimised one.

Usage:  from .activity import activity, AWAY
        activity().changed.connect(lambda level: ...)   # FRONT / BEHIND / AWAY
        activity().level
The 3D view (ui/view3d) pauses itself on minimise; on integration, also call view.set_paused(level == AWAY).
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QApplication, QWidget

FRONT, BEHIND, AWAY = "front", "behind", "away"
SETTLE_MS = 250  # a window flickering through states (minimise animation, Space switch) settles before we act


class Activity(QObject):
    changed = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.level = FRONT
        self._window: QWidget | None = None
        self._settle = QTimer(self, singleShot=True, interval=SETTLE_MS)
        self._settle.timeout.connect(self._update)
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
        return FRONT if active else BEHIND

    def _update(self) -> None:
        level = self.compute()
        if level != self.level:
            self.level = level
            self.changed.emit(level)

    def force(self, level: str) -> None:
        """Tests and tools: pretend (offscreen windows can't be covered or truly minimised)."""
        self._settle.stop()
        if level != self.level:
            self.level = level
            self.changed.emit(level)


_activity: Activity | None = None


def activity() -> Activity:
    global _activity
    if _activity is None:
        _activity = Activity()
    return _activity
