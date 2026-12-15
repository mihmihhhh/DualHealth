"""The Xbox translator inside the app (§85): starts and stops with the setting, follows the controller, and sends a
game's rumble to the DualSense from the window's thread (engine.pump, rate-limited). While it runs, the real
DualSense is hidden from games through HidHide when that's installed (§87–90; rarely needed: only a game that also
reads the DualSense would see two controllers). The screens (ui/translator_sheet.py, the Compatibility page) call:

    win.translator.set_enabled(True)    # after notice.accept(); returns (ok, plain words)
    win.translator.set_enabled(False)
    win.translator.set_hide(True)       # hiding on/off (off by default; the page asks first)
    win.translator.set_kind("playstation")  # what games see: "xbox" or "playstation" (a PS4 controller, §98)
    win.translator.status()             # (state, words) for the switch's line
    win.translator.hide_status()        # (state, words) for the hiding part of the switch's line
    win.translator.changed              # Signal: refresh the switches

Who runs the pad (§99): on Windows the BACKGROUND TRACKER does, whenever it can, window open or closed, so opening or
closing the window changes nothing a game can see. This class then only asks (settings.json) and reads what the tracker
says (translator/shared.py). If there is no tracker to hand it to, the window runs the pad itself ("local" mode, the
only mode on a Mac, where there is no translator) and, on closing, asks whether to hand it over. Never on the
simulator.
"""

from __future__ import annotations

import time

from PySide6.QtCore import QObject, QTimer, Signal

from ..diagnostics.lights import DEFAULT_LIGHTBAR
from ..i18n import tr
from . import hidhide, notice, shared
from .engine import Translator
from .vigem import VigemError

PUMP_MS = 15  # stale check + rumble (the engine limits rumble to RUMBLE_HZ)
LIGHT_BACK = DEFAULT_LIGHTBAR  # after a PS4 game coloured the light bar and nothing of ours was set
POLL_MS = 500  # how often the window reads what the tracker says
TRACKER_WAIT_S = 10.0  # no word from the tracker this long (starting, or gone): the window runs the pad itself
RESTART_AFTER_S = 3.0  # …but first it asks for a tracker once more
HANDOVER_WAIT_S = 8.0  # closing with "keep it running": how long the tracker has to plug its pad in


class AppTranslator(QObject):
    changed = Signal()

    def __init__(self, hub, pad_factory=None, cloak=None, device_ids=None, not_attached=None,
                 can_still_see=None, link=None) -> None:
        super().__init__(hub)
        self.hub = hub
        self.error = ""
        self._link = link  # the tracker (translator/remote.TrackerLink; a fake in tests); None = no tracker on this OS
        if self._link is None and notice.background_supported():
            from .remote import TrackerLink

            self._link = TrackerLink()
        self._mode = "off"  # "off" | "tracker" (the tracker's pad) | "local" (this window's own pad)
        self._remote: dict | None = None  # what the tracker last said
        self._silent_since: float | None = None
        self._restarted = False
        self._was_running = False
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
        self._poll = QTimer(self)
        self._poll.setInterval(POLL_MS)
        self._poll.timeout.connect(self._poll_tracker)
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
            if self._mode == "tracker":
                return True, self.status()[1]
            if self._link is not None and self._mode != "local":
                handed = self._hand_to_tracker()
                if handed is not None:
                    return handed
            self._start_local()
            if self.error:
                return False, self.error
        else:
            self._stop()
        if save:
            settings.save(notice.SETTING, bool(on))
        self.changed.emit()
        return True, self.status()[1]

    def _start_local(self) -> None:
        """This window plugs in the pad itself (no tracker to hand it to): the only way on a Mac, and the fallback."""
        if not self.engine.running:
            self.engine.kind = self._engine_kind()
        try:
            self.engine.start()
        except VigemError as exc:
            self._fail(str(exc))
            return
        self._mode = "local"
        shared.local_claim()  # the tracker keeps its hands off while this window holds a pad of its own
        if not self._listening:
            self.hub.add_listener(self.engine.feed)
            self._listening = True
        self._timer.start()
        self.error = ""
        self._apply_hide()

    def _hand_to_tracker(self) -> tuple[bool, str] | None:
        """Switch on through the tracker: it plugs the pad in, this window only asks and reads. None = no tracker
        could be started: the caller carries on locally."""
        from ..monitor import settings
        from . import vigem

        if not vigem.driver_installed():
            return self._fail(tr(vigem.ERRORS[0xE0000001]))
        if not self._link.ensure():
            return None
        settings.save(notice.SETTING, True)  # the tracker reads this
        self.engine.kind = self._engine_kind()
        self._mode, self._remote = "tracker", None
        self._silent_since, self._restarted, self._was_running = time.monotonic(), False, False
        self.error = ""
        self._poll.start()
        self.changed.emit()
        return True, self.status()[1]

    def set_kind(self, kind: str) -> tuple[bool, str]:
        """Xbox or PlayStation. While on, the virtual pad is swapped: the old one unplugged, the new one plugged in."""
        from ..monitor import settings

        if kind not in (notice.XBOX, notice.PLAYSTATION):
            return False, tr("Unknown controller.")
        settings.save(notice.KIND_SETTING, kind)
        if self._mode == "tracker":  # the tracker swaps the pad itself within a second (§99)
            self.engine.kind = self._engine_kind()
            self.changed.emit()
            return True, self.status()[1]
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
        if self._mode == "tracker":
            st = self._remote or {}
            if st.get("hide_error"):
                return "error", st["hide_error"]
            if st.get("hidden") and st.get("pending"):
                return "replug", notice.HIDE_REPLUG
            return ("hidden", notice.HIDE_ON) if st.get("hidden") else ("waiting", notice.HIDE_WAITING)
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
        if self._mode == "tracker":
            return notice.status(True, (self._remote or {}).get("player"), kind)
        return notice.status(self.engine.running, self.engine.player(), kind)

    @property
    def running(self) -> bool:
        """The translator is on, wherever the pad is: this window's own, or the tracker's."""
        return self.engine.running or self._mode == "tracker"

    def shutdown(self) -> None:
        """App closing. The tracker's pad is not ours to unplug: it carries on. This window's own pad goes."""
        if self._mode == "tracker":
            self._poll.stop()
            self._mode = "off"
            return
        self._stop()

    def close_needs_asking(self) -> bool:
        """Closing the window now would take a game's controller away (only this window's own pad does): ask first."""
        return bool(self.engine.running) and self._mode != "tracker"

    def can_keep_running(self) -> bool:
        """The tracker can take this window's pad over when it closes."""
        return self._link is not None and bool(self.engine.running) and self._mode != "tracker"

    def keep_running_after_close(self) -> bool:
        """The person chose to keep it running: the tracker plugs its pad in, then this window lets go of its own
        (so a game never sees two pads for more than a moment, and never none). True when the window may close."""
        from ..monitor import settings

        settings.save(notice.SETTING, True)
        if not self._link.ensure():
            self.error = tr("Couldn't start the background tracker, so the translator stays with this window.")
            self.changed.emit()
            return False
        shared.handover_ask()
        deadline = time.monotonic() + HANDOVER_WAIT_S
        try:
            while time.monotonic() < deadline:
                st = self._link.state()
                if st and st.get("running") and st.get("handover"):
                    self._stop()  # our pad and our HidHide entries first; the tracker hides after we've let go
                    return True
                self._pump_events()
                time.sleep(0.05)
        finally:
            shared.handover_clear()
        self.error = tr("The background tracker didn't take over, so the translator stays with this window.")
        self.changed.emit()
        return False

    @staticmethod
    def _pump_events() -> None:
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is not None:
            app.processEvents()

    def close_anyway(self) -> None:
        """The person chose to close with the translator on: it ends with the window and stays off (on Windows the
        tracker would otherwise carry on at once; elsewhere it comes back the next time the window opens)."""
        if notice.background_supported():
            self.set_enabled(False)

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
        if self._mode == "tracker":  # switched off: the tracker sees the setting and unplugs its pad within a second;
            self._mode, self._remote = "off", None  # the poll goes on until it has, then the light bar is ours again
            self._silent_since = time.monotonic()
            return
        was_local = self._mode == "local"
        self._mode = "off"
        self._show()  # first: games get the DualSense back even if unplugging the virtual pad goes wrong
        self._timer.stop()
        if self._listening:
            self.hub.remove_listener(self.engine.feed)
            self._listening = False
        self.engine.stop()
        if was_local:
            shared.local_release()  # last: the tracker keeps its hands off until this window's pad and hiding are gone

    def _poll_tracker(self) -> None:
        """Every POLL_MS: read the tracker. Starting up, it is given a few seconds; gone for good, the window carries
        the translator itself (and the tracker, if it comes back, keeps off while the window holds its own pad)."""
        now = time.monotonic()
        st = self._link.state() if self._link is not None else None
        if self._mode == "off":  # switched off from here: wait for the pad to be gone, then take the light bar back
            if st is None or not st.get("running") or now - (self._silent_since or now) > TRACKER_WAIT_S:
                self._poll.stop()
                self._give_light_back()
            return
        if st is None:
            gone = now - (self._silent_since or now)
            if gone > RESTART_AFTER_S and not self._restarted:
                self._restarted = True
                self._link.ensure()  # a tracker that crashed is started again, once
            if gone > TRACKER_WAIT_S:
                self._poll.stop()
                self._remote = None
                self._start_local()  # no tracker answers: this window plugs the pad in itself
                self.changed.emit()
            return
        self._silent_since, self._restarted = now, False  # a later silence is counted from the last word
        changed = st != self._remote
        self._remote = st
        self.error = st["error"] if st.get("error") and not st.get("running") else ""
        if self._was_running and not st.get("running") and not self.error:
            self._give_light_back()
        self._was_running = bool(st.get("running"))
        if changed:
            self.changed.emit()

    def _give_light_back(self) -> None:
        """The tracker's pad is gone: the window's own light and rumble state goes back to the DualSense."""
        if getattr(self.hub, "ds", None) is not None:
            try:
                self.hub.send(self.hub.output)
            except Exception:  # noqa: BLE001 - never let this raise out of a timer
                pass
        self.changed.emit()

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
