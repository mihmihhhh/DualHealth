"""The Xbox translator inside the app (§85): starts and stops with the setting, follows the controller, and sends a
game's rumble to the DualSense from the window's thread (engine.pump, rate-limited). While it runs, the real
DualSense is hidden from games through HidHide when that's installed (§87–90; rarely needed: only a game that also
reads the DualSense would see two controllers). The screens (ui/translator_sheet.py, the PS to Xbox page) call:

    win.translator.set_enabled(True)    # after notice.accept(); returns (ok, plain words)
    win.translator.set_enabled(False)
    win.translator.set_hide(True)       # hiding on/off (off by default; the page asks first)
    win.translator.set_kind("playstation")  # what games see: "xbox" or "playstation" (a PS4 controller, §98)
    win.translator.status()             # (state, words) for the switch's line
    win.translator.hide_status()        # (state, words) for the hiding part of the switch's line
    win.translator.changed              # Signal: refresh the switches

It runs only while the app is open (the background tracker only reads). Never on the simulator.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, QTimer, Signal

from ..diagnostics.lights import DEFAULT_LIGHTBAR
from ..i18n import tr
from . import hidhide, notice
from .engine import Translator
from .vigem import VigemError

PUMP_MS = 15  # stale check + rumble (the engine limits rumble to RUMBLE_HZ)
LIGHT_BACK = DEFAULT_LIGHTBAR  # after a PS4 game coloured the light bar and nothing of ours was set


class AppTranslator(QObject):
    changed = Signal()

    def __init__(self, hub, pad_factory=None, cloak=None, device_ids=None, not_attached=None,
                 can_still_see=None) -> None:
        super().__init__(hub)
        self.hub = hub
        self.error = ""
        self.hide_error = ""
        self._cloak = cloak  # hidhide.Cloak, made on first use (a fake in tests)
        self._device_ids = device_ids or hidhide.dualsense_ids
        fake = cloak is not None  # tests: never ask the real system
        self._not_attached = not_attached or ((lambda _ids: []) if fake else hidhide.not_attached)
        self._can_still_see = can_still_see or ((lambda: True) if fake else hidhide.can_still_see)
        self.hide_pending: list[str] = []  # hidden in HidHide's list, but HidHide isn't on the device yet
        self.engine = Translator(send_rumble=self._apply_rumble, pad_factory=pad_factory, kind=self._engine_kind(),
                                 send_light=self._apply_light)
        self._light_before: tuple[int, int, int] | None = None  # our own light-bar colour, given back on stop
        self._light_taken = False  # a game's colour is on the light bar (so _light_before is meaningful)
        self._listening = False
        self._timer = QTimer(self)
        self._timer.setInterval(PUMP_MS)
        self._timer.timeout.connect(self.engine.pump)  # window thread: the only place rumble is sent from
        hub.connected.connect(self._on_connected)
        hub.disconnected.connect(self._on_disconnected)
        self._recover()  # a crash last time may have left the DualSense hidden from games: take that back first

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
                return self._fail(tr("Not on a simulated controller."))
            if not notice.accepted():
                return self._fail(tr("Read and accept the notice first."))
            if not self.engine.running:
                self.engine.kind = self._engine_kind()
            try:
                self.engine.start()
            except VigemError as exc:
                return self._fail(str(exc))
            if not self._listening:
                self.hub.add_listener(self.engine.feed)
                self._listening = True
            self._timer.start()
            self.error = ""
            self._apply_hide()
        else:
            self._stop()
        if save:
            settings.save(notice.SETTING, bool(on))
        self.changed.emit()
        return True, self.status()[1]

    def set_kind(self, kind: str) -> tuple[bool, str]:
        """Xbox or PlayStation. While on, the virtual pad is swapped: the old one unplugged, the new one plugged in."""
        from ..monitor import settings

        if kind not in (notice.XBOX, notice.PLAYSTATION):
            return False, tr("Unknown controller.")
        settings.save(notice.KIND_SETTING, kind)
        # on, or meant to be on but the last switch couldn't plug its pad in (the person never turned it off)
        meant_on = self.engine.running or bool(self.error and settings.load().get(notice.SETTING))
        if not meant_on:
            self.engine.kind = self._engine_kind()
            self.changed.emit()
            return True, self.status()[1]
        self._stop()
        return self.set_enabled(True, save=False)

    @staticmethod
    def _engine_kind() -> str:
        return "ds4" if notice.kind() == notice.PLAYSTATION else "x360"

    def set_hide(self, on: bool) -> None:
        from ..monitor import settings

        settings.save(notice.HIDE_SETTING, bool(on))
        if on:
            self._apply_hide()
        else:
            self._show()
        self.changed.emit()

    def hide_status(self) -> tuple[str, str]:
        """(state, words): unsupported | not_installed | off | waiting | hidden | replug | error."""

        if not self._hide_possible():
            return ("not_installed", notice.HIDE_NOT_INSTALLED) if self._windows() else ("unsupported", "")
        if not notice.hide_wanted():
            return "off", notice.HIDE_OFF
        if self.hide_error:
            return "error", self.hide_error
        if self._cloak is not None and self._cloak.hidden and self.hide_pending:
            return "replug", notice.HIDE_REPLUG
        if self._cloak is not None and self._cloak.hidden:
            return "hidden", notice.HIDE_ON
        return "waiting", notice.HIDE_WAITING

    def status(self) -> tuple[str, str]:
        if self.error:
            return "error", self.error
        kind = notice.PLAYSTATION if self.engine.kind == "ds4" else notice.XBOX
        return notice.status(self.engine.running, self.engine.player(), kind)

    def shutdown(self) -> None:
        """App closing: unplug the virtual pad, stop the game's rumble."""
        self._stop()

    def close_needs_asking(self) -> bool:
        """Closing the window now would take a game's controller away: the person is asked first (item 18)."""
        return bool(self.engine.running)

    def can_keep_running(self) -> bool:
        """Whether the translator can carry on after the window closes (the background tracker; not yet)."""
        return False

    def keep_running_after_close(self) -> bool:
        """The person chose to keep it running: True when the window may close."""
        return True

    def close_anyway(self) -> None:
        """The person chose to close with the translator on: it stops with the window (the setting stays on, so it
        comes back the next time the window opens)."""

    # ------------------------------------------------------------------------------------------ internals
    def _fail(self, why: str) -> tuple[bool, str]:
        self.error = why
        self.changed.emit()
        return False, why

    # ------------------------------------------------------------------------------------------ hiding (HidHide)
    @staticmethod
    def _windows() -> bool:
        import sys

        return sys.platform == "win32"

    def _hide_possible(self) -> bool:
        return self._cloak is not None or hidhide.installed()

    def _cloak_obj(self):
        if self._cloak is None:
            self._cloak = hidhide.Cloak()
        return self._cloak

    def _real_controller(self) -> bool:
        """Only a real DualSense is ever hidden: never on the simulator, never a test's stand-in."""
        if getattr(self.hub, "simulate", None) is not None:
            return False
        if self._cloak is not None:  # injected (tests): trust it
            return getattr(self.hub, "ds", None) is not None
        from ..device import DualSense

        return isinstance(getattr(self.hub, "ds", None), DualSense)

    def _apply_hide(self) -> None:

        if not (self.engine.running and self._hide_possible() and self._real_controller()
                and notice.hide_wanted()):
            return
        try:
            ids = list(self._device_ids())
            if not self._cloak_obj().hide(ids):
                return
            if not self._can_still_see():  # HidHide didn't let DualHealth through: take it all back now
                self._cloak.show()
                self.hide_pending = []
                self.hide_error = notice.HIDE_BLOCKED_US
                return
            self.hide_pending = self._not_attached(self._cloak.hidden)
            self.hide_error = ""
        except (hidhide.HidHideError, OSError) as exc:
            self.hide_error = str(exc)

    def _show(self) -> None:
        if self._cloak is None:
            return
        try:
            self._cloak.show()
            self.hide_pending = []
            self.hide_error = ""
        except (hidhide.HidHideError, OSError) as exc:
            self.hide_error = tr("Couldn't show the DualSense to games again: {reason}", reason=str(exc))

    def _recover(self) -> None:
        if not self._hide_possible():
            return
        try:
            self._cloak_obj().recover()
        except Exception:  # noqa: BLE001 - a damaged journal must never stop the window opening; the tracker retries
            pass

    def _stop(self) -> None:
        self._show()  # first: games get the DualSense back even if unplugging the virtual pad goes wrong
        self._timer.stop()
        if self._listening:
            self.hub.remove_listener(self.engine.feed)
            self._listening = False
        self.engine.stop()

    def _on_connected(self, _info) -> None:
        self._apply_hide()  # a reconnect (USB ↔ Bluetooth) is a new device to Windows: hide that one too
        self.changed.emit()

    def _on_disconnected(self, _reason: str) -> None:
        self.engine.neutral()  # nothing held down in the game while the DualSense is gone
        self.changed.emit()

    def _apply_light(self, colour: tuple[int, int, int] | None) -> None:
        """A PS4 game's light-bar colour on the DualSense; None gives our own colour back (translator stopped)."""
        if getattr(self.hub, "ds", None) is None:
            return
        if colour is None:
            if self._light_taken:
                back, self._light_before, self._light_taken = self._light_before, None, False
                self.hub.send(self.hub.output.with_(lightbar=back or LIGHT_BACK))
            return
        if not self._light_taken:  # the first colour from the game: remember ours (only then, never the game's)
            self._light_before, self._light_taken = self.hub.output.lightbar, True
        self.hub.send(self.hub.output.with_(lightbar=colour))

    def _apply_rumble(self, large: int, small: int) -> None:
        if getattr(self.hub, "ds", None) is not None:
            self.hub.send(self.hub.output.with_(rumble_left=large, rumble_right=small))


__all__ = ["AppTranslator"]
