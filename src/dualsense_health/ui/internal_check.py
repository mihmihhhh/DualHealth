"""Runs the internal health check (diagnostics/internals.py) against the connected controller, without blocking the
window: ~3 s of reports at rest, ~24 command round trips, then the memory and identity reads on a worker thread.
The result is kept in the history (event "internal_check") so changes over time show up there (§39)."""

from __future__ import annotations

import threading
import time

from PySide6.QtCore import QObject, QTimer, Signal

from ..diagnostics import internals as ic
from ..i18n import tr
from ..protocol.calibration import NvsStatus
from ..protocol.constants import Transport

REST_S = 3.0
ROUND_TRIPS = 24
ECHO_TIMEOUT_S = 0.3


class InternalCheckRunner(QObject):
    progress = Signal(str)
    finished = Signal(object)  # internals.Report, or None when it couldn't run
    failed = Signal(str)
    _memory_done = Signal(object)

    def __init__(self, hub) -> None:
        super().__init__(hub)
        self.hub = hub
        self.running = False
        self._phase = ""
        self._rest: list[ic.RestSample] = []
        self._lat: list[float | None] = []
        self._want: bool | None = None
        self._t0 = 0.0
        self._echo: float | None = None
        self._orig_mute = False
        self._run = 0  # each run's number: a memory thread from a stopped run must not finish the next one
        self._worker: threading.Thread | None = None
        self._nudged = False  # the test value is in the controller's working memory right now
        hub.add_listener(self._feed)
        hub.disconnected.connect(self._on_disconnected)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._memory_done.connect(self._finish)

    # ------------------------------------------------------------------------------------------ flow
    def start(self) -> None:
        if self.running:
            return
        if self.hub.ds is None or self.hub.info is None:
            self.failed.emit(tr("Connect the controller first."))
            return
        if self._worker is not None and self._worker.is_alive():
            self._worker.join(2.0)  # the previous run's memory step must finish its restore before we touch memory
            if self._worker.is_alive():
                self.failed.emit(tr("The previous check is still finishing. Try again in a moment."))
                return
        self._run += 1
        self.running = True
        self._rest, self._lat = [], []
        latest = self.hub.latest()
        self._orig_mute = bool(latest.mic_muted) if latest is not None else False
        self._phase = "rest"
        self._phase_until = time.monotonic() + REST_S
        self.progress.emit(tr("Measuring at rest… leave the controller still on a table."))
        self._timer.start(5)

    def stop(self) -> None:
        """Abort quietly (the Checkup's Stop): the microphone goes back exactly as it was if we were toggling it."""
        if not self.running:
            return
        was_echo = self._phase == "echo"
        self.running = False
        self._phase = ""
        self._timer.stop()
        if was_echo and self.hub.ds is not None:
            self._set_mute(self._orig_mute)

    def _feed(self, s, _t) -> None:  # reader thread: keep it tiny
        if not self.running:
            return
        if self._phase == "rest":
            cal = self.hub.info.calibration if self.hub.info else None
            if cal is None:
                return
            down = len(s.buttons.pressed())
            self._rest.append(ic.RestSample(s.seq, s.sensor_timestamp, cal.accel_g(s.accel_raw),
                                            cal.gyro_dps(s.gyro_raw), s.accel_raw, s.gyro_raw,
                                            (s.left_x, s.left_y, s.right_x, s.right_y), (s.l2, s.r2), down))
        elif self._phase == "echo" and self._want is not None and self._echo is None and s.mic_muted == self._want:
            self._echo = (time.perf_counter() - self._t0) * 1000

    def _tick(self) -> None:
        now = time.monotonic()
        if self._phase == "rest" and now >= self._phase_until:
            self._phase = "echo"
            self.progress.emit(tr("Timing the controller's responses…"))
            self._next_echo()
        elif self._phase == "echo":
            waited = time.perf_counter() - self._t0
            if self._echo is not None or waited >= ECHO_TIMEOUT_S:
                self._lat.append(self._echo)
                if len(self._lat) >= ROUND_TRIPS:
                    self._timer.stop()
                    self._set_mute(self._orig_mute)  # leave the microphone exactly as it was
                    self._phase = "memory"
                    self.progress.emit(tr("Checking the calibration memory…"))
                    self._worker = threading.Thread(target=self._memory_work, args=(self._run,), daemon=True)
                    self._worker.start()
                else:
                    self._next_echo()

    def _next_echo(self) -> None:
        self._want = len(self._lat) % 2 == 0 if not self._orig_mute else len(self._lat) % 2 == 1
        self._echo = None
        self._t0 = time.perf_counter()
        if not self._set_mute(self._want):
            self._echo = None

    def _set_mute(self, muted: bool) -> bool:
        # microphone mute only (no LED change): the bit comes straight back in the controller's own status byte
        return self.hub.send(self.hub.output.with_(mic_mute=muted))

    # ------------------------------------------------------------------------------------------ memory (thread)
    def _memory_work(self, run: int) -> None:
        try:
            result = self._probe_memory()
        except Exception as exc:  # noqa: BLE001 - a failed read is a result, never a crash
            result = exc
        self._memory_done.emit((run, result))

    def _probe_memory(self):
        from ..storage import calibration_log

        ds, info = self.hub.ds, self.hub.info
        if ds is None or info is None:
            raise RuntimeError("disconnected")
        a = ds.read_calibration_values()
        b = ds.read_calibration_values()
        writeback = nudge = restored = None
        locked = ds.nvs_status() is NvsStatus.LOCKED  # only then is a working-memory write guaranteed temporary
        if a is not None and locked:  # works over Bluetooth too (device._set_feature adds the CRC)
            try:
                ds.write_calibration_values(a)  # same values back: working memory only, nothing saved
                writeback = ds.read_calibration_values() == a
                nudged = dict(a, LX=a["LX"] + 1 if a["LX"] < 0xFFFF else a["LX"] - 1)
                self._nudged = True
                ds.write_calibration_values(nudged)
                nudge = ds.read_calibration_values() == nudged
            finally:  # whatever happened above, the controller gets its own values back
                ds.write_calibration_values(a)
            restored = ds.read_calibration_values() == a
            self._nudged = not restored
        prev = getattr(self.hub, "cal_previous", None)
        prev_values = prev["values"] if prev else None
        prev_when = prev["when"] if prev else None
        ours = any(e.when >= (prev_when or 0) for e in calibration_log.load(info.mac)) if prev_when else False
        nvs = ds.nvs_status().value
        at_connect = getattr(self.hub, "cal_at_connect", None)
        memory = ic.MemoryProbe(a, b, writeback, nudge, restored, nvs, prev_values, prev_when, ours)
        # compare what the controller booted with (at connect) to last time, not a calibration made just now
        memory_for_storage = ic.MemoryProbe(at_connect or a, at_connect or a, writeback, nudge, restored, nvs,
                                            prev_values, prev_when, ours)
        fw_a, fw_b = ds.firmware(), ds.firmware()
        return memory, memory_for_storage, fw_a, fw_b, info.calibration

    def _finish(self, done) -> None:
        run, result = done
        if not self.running or run != self._run:  # a stopped run's late result
            return
        self.running = False
        self._phase = ""
        if isinstance(result, Exception):
            self.failed.emit(tr("Stopped: the controller stopped answering during the check.") + self._leftover())
            return
        memory, storage_view, fw_a, fw_b, motion_cal = result
        usb = self.hub.ds is not None and self.hub.ds.transport is Transport.USB
        report = ic.build_report(self._rest, self._lat, memory, fw_a, fw_b, motion_cal, usb)
        report.checks[3] = ic.storage_check(storage_view)  # permanent memory: judged on the values it booted with
        self._store(report)
        self.finished.emit(report)

    def _store(self, report: ic.Report) -> None:
        info = self.hub.info
        if info is None:
            return
        try:
            from ..storage.history import HistoryStore

            store = HistoryStore()
            try:
                store.add_event(info.mac, time.time(), "internal_check", report.to_dict())
            finally:
                store.close()
        except Exception:  # noqa: BLE001 - the check result still shows even if it can't be saved
            pass
        from ..health import issues

        issues.report_found(self.hub, issues.from_internal(report.to_dict()), "internal")  # known issues

    def _leftover(self) -> str:
        """If the run ended between the test nudge and its restore, say so: a dropped Bluetooth link leaves the
        controller ON, with the +1 test value in its working memory until it restarts. Nothing permanent changes."""
        if not self._nudged:
            return ""
        self._nudged = False
        return " " + tr("The test value may still be in the controller's working memory: restart the controller "
                        "(hold PS for 10 seconds, then press PS) to clear it. Nothing permanent was changed.")

    def _on_disconnected(self, _reason: str) -> None:
        if self.running:
            self.running = False
            self._phase = ""
            self._timer.stop()
            left = self._leftover()
            self.failed.emit(tr("Stopped: the controller disconnected.") + (left or " " + tr("Nothing was changed.")))
