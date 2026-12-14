"""The Xbox translator inside the app (§85): starts and stops with the setting, follows the controller, and carries
a game's rumble to the DualSense on the window's thread. Logic only; the switch and the notice screens are the Mac UI
session's. They call:

    win.translator.set_enabled(True)    # after notice.accept(); returns (ok, plain words)
    win.translator.set_enabled(False)
    win.translator.status()             # (state, words) for the switch's line
    win.translator.changed              # Signal: refresh the switch

It runs only while the app is open (the background tracker only reads). Never on the simulator.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, QTimer, Signal

from . import notice
from .engine import Translator
from .vigem import VigemError

STALE_CHECK_MS = 100


class AppTranslator(QObject):
    changed = Signal()
    _rumble = Signal(int, int)  # from the driver's thread to the window's

    def __init__(self, hub, pad_factory=None) -> None:
        super().__init__(hub)
        self.hub = hub
        self.error = ""
        self.engine = Translator(send_rumble=self._rumble.emit, pad_factory=pad_factory)
        self._rumble.connect(self._apply_rumble)  # queued: the signal comes from another thread
        self._listening = False
        self._timer = QTimer(self)
        self._timer.setInterval(STALE_CHECK_MS)
        self._timer.timeout.connect(self._check_stale)
        hub.connected.connect(self._on_connected)
        hub.disconnected.connect(self._on_disconnected)

    # ------------------------------------------------------------------------------------------ switch
    def resume(self) -> None:
        """At app start: on again if it was left on and still agreed to."""
        from ..monitor import settings

        cfg = settings.load()
        if cfg.get(notice.SETTING) and notice.accepted(cfg):
            self.set_enabled(True, save=False)

    def set_enabled(self, on: bool, save: bool = True) -> tuple[bool, str]:
        from ..monitor import settings

        if on:
            if getattr(self.hub, "simulate", None) is not None:
                return self._fail("Not on a simulated controller.")
            if not notice.accepted():
                return self._fail("Read and accept the notice first.")
            try:
                self.engine.start()
            except VigemError as exc:
                return self._fail(str(exc))
            if not self._listening:
                self.hub.add_listener(self.engine.feed)
                self._listening = True
            self._timer.start()
            self.error = ""
        else:
            self._stop()
        if save:
            settings.save(notice.SETTING, bool(on))
        self.changed.emit()
        return True, notice.status(self.engine.running, self.engine.player())[1]

    def status(self) -> tuple[str, str]:
        if self.error:
            return "error", self.error
        return notice.status(self.engine.running, self.engine.player())

    def shutdown(self) -> None:
        """App closing: unplug the virtual pad, stop the game's rumble."""
        self._stop()

    # ------------------------------------------------------------------------------------------ internals
    def _fail(self, why: str) -> tuple[bool, str]:
        self.error = why
        self.changed.emit()
        return False, why

    def _stop(self) -> None:
        self._timer.stop()
        if self._listening:
            try:
                self.hub._listeners.remove(self.engine.feed)
            except ValueError:
                pass
            self._listening = False
        self.engine.stop()

    def _check_stale(self) -> None:
        self.engine.stale()

    def _on_connected(self, _info) -> None:
        self.changed.emit()

    def _on_disconnected(self, _reason: str) -> None:
        self.engine.neutral()  # nothing held down in the game while the DualSense is gone
        self.changed.emit()

    def _apply_rumble(self, large: int, small: int) -> None:
        if getattr(self.hub, "ds", None) is not None:
            self.hub.send(self.hub.output.with_(rumble_left=large, rumble_right=small))


__all__ = ["AppTranslator"]
