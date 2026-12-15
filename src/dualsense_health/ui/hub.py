"""ControllerHub: owns connect/reconnect and the reader thread; publishes Qt signals at UI rate."""

from __future__ import annotations

import logging
import os
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QObject, Qt, QTimer, Signal

from .. import appnap, bluetooth_off
from ..device import DeviceError, DualSense, discover, other_pads
from ..diagnostics.buttons import ButtonTracker
from ..i18n import mark, tr
from ..monitor import turnoff
from ..protocol.constants import Transport
from ..protocol.feature import FirmwareInfo, MotionCalibration
from ..protocol.input_report import ControllerState
from ..protocol.output_report import OutputState
from ..reader import LinkStats, Reader

UI_HZ = 60
BEHIND_HZ = 30  # visible behind another app: still live, at half the rate
AWAY_HZ = 4  # nobody looking: the UI only needs to notice connect/disconnect and keep labels roughly current


# shown through tr(); short: fits the 140 px line under the name; the veil says the rest
OTHER_PAD_TEXT = mark("{family} controller: not supported")
LOOKING_TEXT = tr("Looking for a controller…")
NO_DATA_S = 3.0  # connected but no report for this long = the half-working link (orange light, §47)
NO_DATA_TEXT = tr("No data: hold PS 10 s")  # fits under the name; the Help says the rest


@dataclass(frozen=True, slots=True)
class ControllerInfo:
    model: str
    transport: Transport
    mac: str
    firmware: FirmwareInfo
    calibration: MotionCalibration | None

    @property
    def transport_name(self) -> str:
        return "USB" if self.transport is Transport.USB else "Bluetooth"

    @property
    def short_id(self) -> str:
        return "••:••:••:" + self.mac[-8:]


MAX_RECORDED = 120_000  # ~2 min of reports at 1 kHz: a flow left running can't grow without limit


class ControllerHub(QObject):
    connected = Signal(object)  # ControllerInfo
    disconnected = Signal(str)
    state = Signal(object)  # ControllerState, throttled to UI_HZ
    stats = Signal(object)  # LinkStats, 4 Hz
    error = Signal(str)
    _turn_off_done = Signal(object)  # bluetooth_off.Result, from the thread that asked the system (queued to the UI)

    def __init__(self, parent: QObject | None = None, simulate: str | None = None) -> None:
        super().__init__(parent)
        self.simulate = simulate  # scenario name → use the simulated controller (sim/device.py)
        if simulate is not None and "DSH_DATA_DIR" not in os.environ:
            # never mix simulated history/calibrations into the real controller's data
            from ..storage.paths import data_dir

            os.environ["DSH_DATA_DIR"] = str(data_dir() / "simulated")
        if simulate is not None:
            os.environ["DSH_SIMULATED"] = "1"  # never register a login item for the simulator
        self.ds: DualSense | None = None
        self.reader: Reader | None = None
        self.info: ControllerInfo | None = None
        self._last_emitted: ControllerState | None = None
        self._last_new = 0.0  # when the last new report reached the UI
        self._no_data_said = False
        self._ticks = 0
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)  # even 60 fps pacing
        self._timer.timeout.connect(self._tick)
        self._samples: list[ControllerState] = []
        self._recording = False
        self.buttons = ButtonTracker()  # always on, every report
        self.recorder = None  # HealthRecorder: history keeps building while the window holds the controller
        self.cal_at_connect: dict | None = None  # stick calibration read at connect (internal check, §39)
        self.cal_previous: dict | None = None  # the snapshot from before this connection
        self._store = None
        self._listeners: list[Callable[[ControllerState, float], None]] = [self.buttons.feed]
        self._listener_errors = 0
        self._level = "front"
        self._last_try = self._last_stats = 0.0
        self._last_error = ""
        self.other_pad: str | None = None  # a PS4/PS3 controller seen instead of a DualSense (name, for the UI)
        self.holdoff = turnoff.Holdoff()  # after "Turn off controller": not reopened until PS is pressed again
        self._turn_off_cb: Callable[[bluetooth_off.Result], None] | None = None
        self._turn_off_done.connect(self._finish_turn_off)

    def start(self) -> None:
        self._timer.start(1000 // UI_HZ)
        from .activity import activity

        activity().changed.connect(self.set_background_level)

    def set_background_level(self, level: str) -> None:
        """§44: nobody looking (minimised, covered) → the UI hears from the controller AWAY_HZ times a second instead of
        60 (BEHIND_HZ when it's visible behind another app). Reading and health recording are untouched (their own
        thread). A running measurement (recording) keeps the full rate."""
        self._level = level
        self._retime()

    def _retime(self) -> None:
        from .activity import AWAY, BEHIND

        hz = UI_HZ if self._recording else {AWAY: AWAY_HZ, BEHIND: BEHIND_HZ}.get(self._level, UI_HZ)
        # A precise timer keeps Windows' clock at high resolution, which stops the CPU resting in its power-saving
        # states (Microsoft, timeBeginPeriod). Only smooth animation needs it; a few ticks a second while nobody is
        # looking use the ordinary, coalescable timer. Changing the type needs a restart.
        kind = Qt.TimerType.PreciseTimer if hz >= BEHIND_HZ else Qt.TimerType.CoarseTimer
        if not self._timer.isActive():
            return
        if self._timer.timerType() != kind:
            self._timer.stop()
            self._timer.setTimerType(kind)
            self._timer.start(1000 // hz)
        elif self._timer.interval() != 1000 // hz:
            self._timer.setInterval(1000 // hz)

    # --- recording every report (for tests that need full rate, e.g. trigger gaps) ---
    def begin_recording(self) -> None:
        self._samples = []
        self._recording = True
        self._retime()

    def end_recording(self) -> list[ControllerState]:
        self._recording = False
        out, self._samples = self._samples, []
        self._retime()
        return out

    def add_listener(self, fn: Callable[[ControllerState, float], None]) -> None:
        """fn(state, monotonic_time) is called for EVERY report, on the reader thread. Keep it fast."""
        self._listeners = [*self._listeners, fn]  # a new list: the reader thread may be going through the old one

    def remove_listener(self, fn: Callable[[ControllerState, float], None]) -> None:
        """Safe while the reader thread runs (removing in place could skip the next listener for one report)."""
        self._listeners = [f for f in self._listeners if f != fn]  # ==: a bound method is a new object each time

    def _on_report(self, s: ControllerState) -> None:  # reader thread
        t = time.monotonic()
        if self._recording and len(self._samples) < MAX_RECORDED:
            self._samples.append(s)  # list.append is atomic under the GIL
        for fn in self._listeners:
            try:
                fn(s, t)
            except Exception:  # noqa: BLE001 - one bad listener must never look like an unplug (it'd kill the reader)
                self._listener_errors += 1

    def send(self, state: OutputState) -> bool:
        """Apply trigger effects / rumble / LEDs. False when no controller is connected."""
        if self.ds is None:
            return False
        try:
            self.ds.send(state)
        except DeviceError as exc:
            self.error.emit(str(exc))
            return False
        return True

    @property
    def output(self) -> OutputState:
        return self.ds.output if self.ds else OutputState()

    def latest(self) -> ControllerState | None:
        return self.reader.latest if self.reader else None

    def _try_connect(self) -> None:
        found = bool(discover()) if self.simulate is None else True
        if self.holdoff.blocks(found):  # just turned off from here: let the link go down, don't reopen it
            return
        if not found:
            self._say_other_pads()
            return
        ds = None
        try:
            if self.simulate is not None:
                from ..sim.device import SimDualSense

                ds = SimDualSense(self.simulate)
            else:
                ds = DualSense.open_first()
            fw = ds.firmware()
            mac = ds.mac_address()
        except (DeviceError, OSError, ValueError) as exc:
            if ds is not None:  # opened but couldn't be read: never leak the handle (the next retry reopens)
                try:
                    ds.close()
                except Exception:  # noqa: BLE001
                    pass
            self._report_error(str(exc))
            return
        self.ds = ds
        self.info = ControllerInfo(ds.info.model, ds.transport, mac, fw, ds.calibration)
        self._snapshot_calibration(ds, mac)
        self._start_recorder(ds, mac)
        self.reader = Reader(ds, on_state=self._on_report, on_raw=self._on_raw)
        self.reader.start()
        appnap.hold()  # macOS: App Nap must not slow the reader while a controller is connected (§95)
        self._last_new, self._no_data_said = time.monotonic(), False
        self._last_error = ""
        if ds.transport is Transport.USB and self.simulate is None:
            from ..haptics import audio as hd_audio

            hd_audio.devices_changed()  # Windows renumbers the controller's sound devices on every connect (§80)
        self.connected.emit(self.info)

    def _say_other_pads(self) -> None:
        """A PS4 or PS3 controller is plugged in or paired: say so (once), instead of looking for a controller forever.
        When it goes away, back to looking."""
        try:
            pads = other_pads()
        except OSError:
            pads = []
        if pads:
            family, name = pads[0]
            self.other_pad = f"{name} ({family})"
            self._report_error(tr(OTHER_PAD_TEXT, family=family))
        elif self.other_pad:
            self.other_pad = None
            self._report_error(LOOKING_TEXT)

    # --- health history (same recorder as the background tracker, so the record is continuous) ---
    def _start_recorder(self, ds, mac: str) -> None:
        from ..health.recorder import HealthRecorder
        from ..storage.history import HistoryStore

        try:
            if self._store is None:
                self._store = HistoryStore()
            transport = "usb" if ds.transport is Transport.USB else "bt"
            self.recorder = HealthRecorder(self._store, mac, ds.info.product_id, transport, "app")
        except Exception as exc:  # noqa: BLE001 - history must never stop the app from working
            self.recorder = None
            self.error.emit(tr("History is unavailable: {error}", error=exc))

    def _on_raw(self, raw: bytes, off: int) -> None:  # reader thread
        rec = self.recorder
        if rec is not None:
            try:
                rec.feed(raw, off)
            except Exception:  # noqa: BLE001 - a recorder bug must not kill the reader thread
                self.recorder = None

    def _stop_recorder(self, handover: bool) -> None:
        rec, self.recorder = self.recorder, None
        if rec is not None:
            try:
                rec.close(handover=handover)
            except Exception:  # noqa: BLE001
                pass

    def _snapshot_calibration(self, ds, mac: str) -> None:
        """Remember the controller's calibration values whenever they change, so any calibration can be restored.
        Also keeps what it was at this connection and the last time we saw it, for the internal check (§39)."""
        from ..storage import calibration_values

        self.cal_at_connect = self.cal_previous = None
        try:
            values = ds.read_calibration_values()
        except (OSError, ValueError, AttributeError):
            values = None
        if values:
            self.cal_at_connect = values
            try:  # the snapshot is a safety net, never a reason not to connect (full disk, odd file)
                before = calibration_values.snapshots(mac)
                self.cal_previous = before[-1] if before else None
                calibration_values.remember(mac, values, "seen on connect")
            except Exception as exc:  # noqa: BLE001
                self._report_error(tr("Couldn't save a calibration snapshot: {error}", error=exc))

    # --- "Turn off controller" (bluetooth_off.py) ---
    def turn_off(self, done: Callable[[bluetooth_off.Result], None], dry_run: bool = False) -> None:
        """Drops the Bluetooth link so the controller switches itself off, and calls `done(result)` on the UI thread.

        The app and the background tracker treat the controller as gone from then until PS is pressed (turnoff.py).
        A cable can't be turned off (Outcome.USB): nothing is touched. The system call runs on a worker thread (it can
        wait on a permission prompt); a failed call leaves the controller connected and the app as it was."""
        info = self.info
        if info is None or self.ds is None:
            done(bluetooth_off.Result(bluetooth_off.Outcome.NO_CONTROLLER))
            return
        if info.transport is Transport.USB:
            done(bluetooth_off.Result(bluetooth_off.Outcome.USB))
            return
        self._turn_off_cb = done
        if not dry_run:
            turnoff.mark(info.mac)  # before the link drops: the tracker polls on its own clock
        if self.simulate is not None:  # the simulator has no radio: the same path, minus the system call
            self._turn_off_done.emit(bluetooth_off.Result(bluetooth_off.Outcome.DRY_RUN if dry_run
                                                          else bluetooth_off.Outcome.DONE, "simulated"))
            return
        mac = info.mac
        threading.Thread(target=lambda: self._turn_off_done.emit(bluetooth_off.disconnect(mac, dry_run=dry_run)),
                         name="turn-off", daemon=True).start()

    def _finish_turn_off(self, result: bluetooth_off.Result) -> None:  # UI thread
        cb, self._turn_off_cb = self._turn_off_cb, None
        logging.getLogger(__name__).info("turn off: %s (%s)", result.outcome.value, result.detail)  # for the log file
        if result.outcome is bluetooth_off.Outcome.DONE:
            if self.ds is not None:
                self._drop("Controller turned off")
        elif result.outcome is not bluetooth_off.Outcome.DRY_RUN:
            turnoff.clear()  # it is still on: nobody should be kept from it
        if cb is not None:
            cb(result)

    def _report_error(self, text: str) -> None:
        """The same error every half second (controller held by another app) is said once, not 2× a second."""
        if text != self._last_error:
            self._last_error = text
            self.error.emit(text)

    def _drop(self, reason: str) -> None:
        if self.reader:
            self.reader.stop(0.5)
        self._stop_recorder(handover=False)
        if self.ds:
            self.ds.close()
        self.reader = self.ds = self.info = None
        appnap.release()  # nothing to read: macOS may nap an idle app
        self.disconnected.emit(reason)

    def _tick(self) -> None:
        self._ticks += 1
        now = time.monotonic()
        if self.reader is None:
            if now - self._last_try >= 0.5:  # retry twice a second, whatever the tick rate
                self._last_try = now
                self._try_connect()
            return
        if not self.reader._thread.is_alive():
            self._drop("Controller disconnected")
            return
        s = self.reader.latest
        # "is a new report" = a new object. Comparing seq numbers missed real updates: over Bluetooth the counter only
        # counts to 16, and at the minimised tick rate (4 Hz × ~66 reports/s) it lands on the same value half the time.
        if s is not None and s is not self._last_emitted:
            self._last_emitted = s
            self._last_new = now
            self._no_data_said = False
            self.state.emit(s)
        elif now - self._last_new > NO_DATA_S and not self._no_data_said:
            # connected, answering, but nothing arrives: the half-working Bluetooth link (orange light, §47)
            self._no_data_said = True
            self.error.emit(NO_DATA_TEXT)
        if now - self._last_stats >= 0.25:
            self._last_stats = now
            self.stats.emit(self.reader.stats())

    def shutdown(self) -> None:
        """Closing the app must never fail, even if the controller vanished a moment earlier."""
        self._timer.stop()
        if self.reader:
            self.reader.stop()
        appnap.release()
        self._stop_recorder(handover=True)  # background tracking (if on) continues the same battery run
        if self.ds:
            try:
                self.ds.close()
            except (DeviceError, OSError, ValueError):
                pass


__all__ = ["ControllerHub", "ControllerInfo", "LinkStats"]
