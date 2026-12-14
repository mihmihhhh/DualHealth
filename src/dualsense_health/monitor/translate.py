"""The translator inside the background tracker (§99): the virtual Xbox / PS4 pad keeps working after the window closes,
until the person turns it off. Qt-free, Windows only (`notice.wanted` is False anywhere else, so on a Mac this does
nothing at all). It uses the same Qt-free `translator/engine.py` as the window, so the game sees the same pad.

Called by the tracker loop (monitor/tracker.py), all on its one thread:
    sync(cfg)        once a second: should the pad exist? plug it in / unplug it / switch its kind, hide or show the
                     DualSense (HidHide), and say what it is doing (translator/shared.py)
    attach / detach  the DualSense was opened / went away: a neutral pad (nothing held down) on the way out
    feed(raw, off)   every report
    pump()           every ~15 ms: a game that stopped being heard, the game's rumble and light (rate-limited)
    shutdown()       the tracker is leaving: unplug, motors off, the DualSense shown to games again

The game's rumble and light bar reach the DualSense through `DeviceOutput`, built from the same report planner as the
window's (protocol/output_report.plan_reports), with the care the Bluetooth link needs (§§ on the 2026-12-12 freeze):
never more than RUMBLE_HZ writes a second (the engine), no write while the controller has gone quiet or after a slow
write, and a "motors off" that couldn't go out is sent as soon as it can. It sends rumble and the light bar only: a
trigger effect or a colour the window is showing stays as it is.
"""

from __future__ import annotations

import time
from collections.abc import Callable

from ..protocol.constants import FEATURE_FIRMWARE, FEATURE_FIRMWARE_SIZE, Transport
from ..protocol.feature import parse_firmware
from ..protocol.input_report import ReportError, parse_input_report
from ..protocol.output_report import OutputState, build_output_report, plan_reports
from ..translator import notice, shared
from ..translator.engine import Translator
from ..translator.vigem import VigemError

PUMP_S = 0.015  # the window's PUMP_MS: stale check + the game's rumble
PUBLISH_S = 1.0  # at least this often the state file is rewritten (the window treats older than 4 s as gone)
RETRY_PAD_S = 10.0  # a pad that couldn't be plugged in (driver missing or broken) is tried again this often
# The Bluetooth care of tools/_bt_common.py (a test keeps these equal): no write once the controller has gone quiet
# (it is struggling), none after a slow write (the link jammed) until it has drained.
SILENT_S = 0.35
STALL_S = 0.5
DRAIN_S = 2.0
LIGHT_BACK = (0, 0, 128)  # the light bar's own colour when a game's is taken away (diagnostics.lights.DEFAULT_LIGHTBAR)


class DeviceOutput:
    """Rumble and light-bar writes to the open DualSense, from the tracker's thread only."""

    def __init__(self, dev, transport: Transport, clock: Callable[[], float] = time.monotonic,
                 timer: Callable[[], float] = time.perf_counter) -> None:
        self.dev, self.transport, self._clock, self._timer = dev, transport, clock, timer
        self.seq = 0
        self.last_report = clock()  # of the controller's own reports: silence means "don't pile more onto it"
        self.blocked_until = 0.0
        self.broken = False  # a write failed: the tracker's read will see the device go, the next attach is new
        self.writes = 0
        self.worst_ms = 0.0
        self._claimed = False
        self._v2: bool | None = None
        self._want: tuple[int, int] | None = None
        self._sent = (0, 0)
        self._want_light: tuple[int, int, int] | None = None
        self._sent_light: tuple[int, int, int] | None = None

    def report_seen(self) -> None:
        self.last_report = self._clock()

    def _vibration_v2(self) -> bool:
        if self._v2 is None:  # firmware 2.21+ uses the v2 rumble flags (what device.DualSense reads at open)
            try:
                size = FEATURE_FIRMWARE_SIZE + (4 if self.transport is Transport.BLUETOOTH else 0)
                report = bytes(self.dev.get_feature_report(FEATURE_FIRMWARE, size))
                self._v2 = parse_firmware(report).update_version >= 0x0215
            except (OSError, ValueError, ReportError, AttributeError, TypeError, IndexError):
                self._v2 = True
        return self._v2

    def _ok(self, force: bool) -> bool:
        if self.broken:
            return False
        if force:
            return True
        now = self._clock()
        return now >= self.blocked_until and now - self.last_report <= SILENT_S

    def _write(self, state: OutputState, was_rumbling: bool) -> bool:
        reports, self._claimed, _main = plan_reports(state, was_rumbling, self._claimed, self._vibration_v2())
        for st in reports:
            data = build_output_report(st, self.transport, self.seq)
            self.seq = (self.seq + 1) & 0x0F
            t = self._timer()
            try:
                self.dev.write(data)
            except (OSError, ValueError):
                self.broken = True
                return False
            took = (self._timer() - t) * 1000
            self.writes += 1
            self.worst_ms = max(self.worst_ms, took)
            if took >= STALL_S * 1000:
                self.blocked_until = self._clock() + DRAIN_S
        return True

    # the engine calls these (already limited to RUMBLE_HZ); what couldn't go out waits for flush()
    def rumble(self, large: int, small: int) -> None:
        self._want = (large, small)
        self.flush()

    def light(self, colour: tuple[int, int, int] | None) -> None:
        self._want_light = colour if colour is not None else LIGHT_BACK
        self.flush()

    def flush(self, force: bool = False) -> None:
        """Send what was asked and hasn't gone out yet (a stop that had to wait, a colour)."""
        if self._want is not None and self._want != self._sent and self._ok(force):
            large, small = self._want
            if self._write(OutputState(rumble_left=large, rumble_right=small, include_triggers=False),
                           was_rumbling=any(self._sent)):
                self._sent = (large, small)
        if self._want_light is not None and self._want_light != self._sent_light and self._ok(force):
            if self._write(OutputState(lightbar=self._want_light, include_triggers=False, include_rumble=False),
                           was_rumbling=False):
                self._sent_light = self._want_light

    def settled(self) -> bool:
        return (self._want is None or self._want == self._sent) and (
            self._want_light is None or self._want_light == self._sent_light)


class TrackerTranslator:
    def __init__(self, pad_factory=None, cloak=None, device_ids=None, not_attached=None, can_still_see=None,
                 log: Callable[[str], None] | None = None, clock: Callable[[], float] = time.monotonic) -> None:
        self._factory = pad_factory
        self._log = log or (lambda _text: None)
        self._clock = clock
        self.engine: Translator | None = None
        self.out: DeviceOutput | None = None
        self.error = ""
        self.hide_error = ""
        self.hide_pending: list[str] = []
        self._cloak = cloak  # hidhide.Cloak, made on first use (a fake in tests)
        self._device_ids = device_ids
        self._not_attached = not_attached
        self._can_still_see = can_still_see
        self._hide_applied = False
        self._retry_at = 0.0
        self._next_pump = 0.0
        self._published_at = -1e9
        self._published: dict | None = None
        self._announced = ""  # the last error put in the log: once per distinct problem, not once a second
        self.on_change: Callable[[], None] | None = None  # the tracker's wake-up when the pad's state changed

    # ------------------------------------------------------------------------------------------ state
    @property
    def active(self) -> bool:
        return self.engine is not None and self.engine.running

    def _say(self, text: str) -> None:
        if text != self._announced:
            self._announced = text
            self._log(text)

    # ------------------------------------------------------------------------------------------ once a second
    def sync(self, cfg: dict) -> bool:
        """Make the pad match the settings. True while a pad is plugged in. Never raises."""
        try:
            return self._sync(cfg)
        except Exception as exc:  # noqa: BLE001 - a translator bug must never stop the tracker's own job
            self.error = str(exc) or type(exc).__name__
            self._say(f"translator error: {self.error}")
            return self.active

    def _sync(self, cfg: dict) -> bool:
        if not notice.wanted(cfg):
            self._stop()
            self._retire()
            return False
        if shared.local_active() and not shared.handover_pending():
            self._stop()  # the window holds a pad of its own: never two (it hands over when it closes)
            self._retire()
            return False
        want_kind = "ds4" if notice.kind(cfg) == notice.PLAYSTATION else "x360"
        if self.active and self.engine.kind != want_kind:
            self._stop()  # the other kind: the old pad goes, the new one is plugged in below
        if not self.active and self._clock() >= self._retry_at:
            self._start(want_kind)
        self._hide(cfg)
        self._publish()
        return self.active

    def _start(self, kind: str) -> None:
        if self.engine is None:
            self.engine = Translator(send_rumble=self._rumble, pad_factory=self._factory, kind=kind,
                                     send_light=self._light)
        self.engine.kind = kind
        try:
            self.engine.start()
        except VigemError as exc:
            self.error = str(exc)
            self._retry_at = self._clock() + RETRY_PAD_S
            self._say(f"no virtual pad: {self.error}")
            return
        self.error = ""
        self._announced = ""
        self._log(f"translator on: games see {'a PS4' if kind == 'ds4' else 'an Xbox'} controller")
        if self.out is not None:
            self.engine.device_returned()

    def _stop(self) -> None:
        if self.engine is not None and (self.engine.running or self._hide_applied):
            self._unhide()
            self.engine.stop()
            if self.out is not None:
                self.out.flush(force=True)  # the motors off and the colour given back, even when it is late
            self._log("translator off")
        self.error = ""

    # ------------------------------------------------------------------------------------------ the DualSense
    def attach(self, dev, transport: Transport) -> None:
        self.out = DeviceOutput(dev, transport, self._clock)
        if self.active:
            self.engine.device_returned()
            self._hide_applied = False  # a reconnect (USB ↔ Bluetooth) is a new device to Windows: hide that one too

    def detach(self) -> None:
        """The DualSense went away (unplugged, switched off, link dropped): the game gets a neutral pad."""
        self.out = None
        if self.engine is not None:
            self.engine.neutral()

    def report_seen(self) -> None:
        if self.out is not None:
            self.out.report_seen()

    def feed(self, raw, off: int | None = None) -> None:
        """One input report from the open DualSense (the tracker's read loop)."""
        engine = self.engine
        if engine is None or not engine.running:
            return
        try:
            state = parse_input_report(raw)
        except (ReportError, ValueError, IndexError):
            return
        engine.feed(state)

    def pump(self, now: float | None = None) -> None:
        """At most every PUMP_S: stale check, the game's rumble and light, anything that had to wait."""
        engine = self.engine
        if engine is None or not engine.running:
            return
        now = now if now is not None else self._clock()
        if now < self._next_pump:
            return
        self._next_pump = now + PUMP_S
        engine.pump(now)
        if self.out is not None:
            self.out.flush()

    def _rumble(self, large: int, small: int) -> None:
        if self.out is not None:
            self.out.rumble(large, small)

    def _light(self, colour) -> None:
        if self.out is not None:
            self.out.light(colour)

    # ------------------------------------------------------------------------------------------ HidHide
    def _hide_possible(self) -> bool:
        if self._cloak is not None:
            return True
        from ..translator import hidhide

        return hidhide.installed()

    def _hide(self, cfg: dict) -> None:
        """Hide the DualSense from games while the pad is plugged in, if the person asked for that (and HidHide is
        there). The entries are journalled by the Cloak: a crash is undone by the next tracker or window start."""
        if not (self.active and self.out is not None and notice.hide_wanted(cfg) and self._hide_possible()):
            if self._hide_applied:
                self._unhide()
            return
        if shared.local_active():
            return  # the window's hide-and-show is still running: ours starts when it has let go (hand-over)
        if self._hide_applied and not self.hide_pending:
            return
        from ..translator import hidhide

        try:
            if self._cloak is None:
                self._cloak = hidhide.Cloak()
            ids = list((self._device_ids or hidhide.dualsense_ids)())
            if not self._cloak.hide(ids):
                return
            if not (self._can_still_see or hidhide.can_still_see)():
                self._cloak.show()  # HidHide didn't let us through: take it all back now
                self.hide_pending = []
                self.hide_error = notice.HIDE_BLOCKED_US
                self._hide_applied = True
                return
            self.hide_pending = list((self._not_attached or hidhide.not_attached)(self._cloak.hidden))
            self.hide_error = ""
            self._hide_applied = True
        except (hidhide.HidHideError, OSError) as exc:
            self.hide_error = str(exc)

    def _unhide(self) -> None:
        if self._cloak is not None:
            from ..translator import hidhide

            try:
                self._cloak.show()
                self.hide_error = ""
            except (hidhide.HidHideError, OSError) as exc:
                self.hide_error = str(exc)
        self.hide_pending = []
        self._hide_applied = False

    # ------------------------------------------------------------------------------------------ what the window sees
    def snapshot(self) -> dict:
        engine = self.engine
        return {"running": self.active, "kind": notice.PLAYSTATION if engine is not None and engine.kind == "ds4"
                else notice.XBOX, "player": engine.player() if self.active else None, "error": self.error,
                "device": self.out is not None, "hidden": bool(self._cloak is not None and self._cloak.hidden),
                "pending": list(self.hide_pending), "hide_error": self.hide_error,
                "handover": shared.handover_pending()}

    def _publish(self, force: bool = False) -> None:
        snap = self.snapshot()
        if not force and snap == self._published and self._clock() - self._published_at < PUBLISH_S:
            return
        if not snap["running"] and not self.error and self.engine is None and self._published is None:
            return  # never started and nothing to say: no file at all (a tracker that only records)
        self._published, self._published_at = snap, self._clock()
        shared.publish(snap)

    def _retire(self) -> None:
        if self._published is not None:
            self._published = None
            shared.retract()

    # ------------------------------------------------------------------------------------------ leaving
    def shutdown(self) -> None:
        """The tracker is ending: unplug the pad, motors off, DualSense shown to games again, state file gone."""
        try:
            self._stop()
        except Exception as exc:  # noqa: BLE001
            self._say(f"translator shutdown: {exc}")
        finally:
            self._retire()


__all__ = ["DRAIN_S", "PUMP_S", "SILENT_S", "STALL_S", "DeviceOutput", "TrackerTranslator"]
