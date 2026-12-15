"""The Lite edition's stand-in for the Overview's 3D controller (`widgets/hero3d.ControllerHero`).

Lite has no 3D controller and no Overview page, but the window is built around a "hero" that sequences the opening (the
titles hand their wave lines over, the UI blooms in), answers Esc and the zoom fade. This object answers all of that
with nothing to wait for: the 3D page is "there" at once, so the UI blooms in straight after the opening titles.

It is not a widget and imports neither the 3D viewer nor QtWebEngine. It also keeps the one behaviour the real hero had
besides the picture: when the controller connects, the light-bar colour the person picked comes back on.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, QTimer, Signal

from ..lights import palette


class NoHero(QObject):
    wavesStarted = Signal()  # noqa: N815 - the page's own wave lines have begun (the opening titles thin out)
    entered = Signal()
    zoomChanged = Signal(float)  # noqa: N815 - never emitted: nothing to zoom into

    view = None  # no 3D view (MainWindow._on_activity looks for one)
    orbit = None
    is_3d = False
    has_entered = True  # nothing arrives later: the rest of the UI never waits for a controller

    def __init__(self, hub, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.hub = hub
        hub.connected.connect(self._on_connected)

    def _on_connected(self, *_a) -> None:
        """A controller (re)connected: the remembered light-bar colour goes back on (only if one was ever picked)."""
        palette.reapply(self.hub)

    # ------------------------------------------------------------------------------------ the opening
    def expects_3d(self) -> bool:
        return False

    def preload(self) -> None:
        pass

    def hold_reveal(self, on: bool = True) -> None:
        pass

    def handoff_ready(self) -> bool:
        return True  # the page under the titles is just the stage: ready now

    def show_waves(self, _seconds: float) -> None:
        """The titles hand their lines to the stage's own ribbon (uncovered by MainWindow): nothing more to start."""
        QTimer.singleShot(0, self.wavesStarted.emit)

    def show_chrome(self, on: bool = True) -> None:
        pass

    # ------------------------------------------------------------------------------------ what the page and window call
    def stop_light_edit(self) -> bool:
        return False

    def set_covered(self, covered: bool) -> None:
        pass

    def set_compact(self, on: bool) -> None:
        pass

    def set_reduced_motion(self, on: bool) -> None:
        pass

    def set_accel(self, ax: float, ay: float, az: float) -> None:
        pass


__all__ = ["NoHero"]
