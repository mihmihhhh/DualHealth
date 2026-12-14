"""Hands-off fine centre: adjust the controller's stored centre values until both sticks rest at exactly 128."""

from __future__ import annotations

import time
from collections import deque

from PySide6.QtCore import QObject, QTimer, Signal

from ...device import DeviceError
from ...diagnostics.fine_centre import GOOD_ENOUGH, corrected_values, worst_offset
from ...i18n import tr
from ..hub import ControllerHub

SETTLE_REPORTS = 100  # 0.4 s at 250 Hz
MEASURE_REPORTS = 400  # 1.6 s
MAX_PASSES = 4
# Owner's PC (§81): after the range calibration, thumbs still moving went into the "rest" average (only the last
# 0.4 s had to be still), a large wrong correction was written, the sticks then rested far off and the step waited
# forever. Now: the whole window must be still, a correction is never bigger than a fine-tune could need, and it
# gives up after GIVE_UP_S, putting back the values it started from.
STILL_SPAN = 2  # counts: resting jitter is ±1
MAX_CORRECTION = 12  # counts of output (~9 %): a range calibration shifted a centre by ~4; more = a thumb on it
GIVE_UP_S = 15.0
GAVE_UP_TEXT = tr("Couldn't re-centre: the sticks didn't rest. Nothing was changed. Thumbs off and try again.")


class FineCentreRunner(QObject):
    status = Signal(str)
    finished = Signal(bool, dict, dict, dict)  # ok, rest_before, rest_after, original_values

    def __init__(self, hub: ControllerHub) -> None:
        super().__init__(hub)
        self.hub = hub
        self._buf: deque[tuple[int, int, int, int]] = deque(maxlen=MEASURE_REPORTS)
        self._active = False
        hub.add_listener(self._feed)
        hub.disconnected.connect(self._on_disconnected)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)

    def _on_disconnected(self, _reason: str) -> None:
        self._paused = False  # never carried into the next run
        if self._active:
            self._timer.stop()
            self._active = False
            self.status.emit(tr("Stopped: the controller disconnected. Nothing was changed."))
            self.finished.emit(False, {}, {}, {})

    def pause(self) -> None:
        """The page went out of view: stop measuring (thumbs elsewhere would be read as the stick's rest)."""
        if self._active:
            self._timer.stop()
            self._paused = True

    def resume(self) -> None:
        if getattr(self, "_paused", False) and self._active:
            self._paused = False
            self._buf.clear()  # measure again from fresh reports
            self._timer.start(100)

    def _feed(self, s, _t) -> None:
        if self._active and not getattr(self, "_paused", False):
            self._buf.append((s.left_x, s.left_y, s.right_x, s.right_y))

    def start(self) -> None:
        self._paused = False
        ds = self.hub.ds
        if ds is None:
            self.finished.emit(False, {}, {}, {})
            return
        self.original = ds.read_calibration_values()
        if self.original is None:
            self.status.emit(tr("This controller didn't return its calibration values."))
            self.finished.emit(False, {}, {}, {})
            return
        self.values = dict(self.original)
        self.passes = 0
        self.before: dict[str, float] = {}
        self._buf.clear()
        self._since = time.monotonic()
        self._active = True
        self.status.emit(tr("Fine-tuning the centre… thumbs off both sticks."))
        self._timer.start(100)

    def _rest(self) -> dict[str, float] | None:
        vals = list(self._buf)
        if len(vals) < MEASURE_REPORTS:
            return None
        for axis in range(4):  # moving at any point of the window, or held off centre → wait
            col = [v[axis] for v in vals]
            if max(col) - min(col) > STILL_SPAN or abs(sum(col) / len(col) - 128) > MAX_CORRECTION:
                return None
        return {k: sum(v[i] for v in vals) / len(vals) for i, k in enumerate(("LX", "LY", "RX", "RY"))}

    def _tick(self) -> None:
        rest = self._rest()
        if rest is None:
            if time.monotonic() - self._since > GIVE_UP_S:
                self._give_up()
            return
        if not self.before:
            self.before = rest
        if worst_offset(rest) < GOOD_ENOUGH or self.passes >= MAX_PASSES:
            self._timer.stop()
            self._active = False
            self.finished.emit(worst_offset(rest) < 1.0, self.before, rest, self.original)
            return
        self.values = corrected_values(self.values, rest)
        try:
            self.hub.ds.write_calibration_values(self.values)
        except (DeviceError, AttributeError) as exc:
            self._timer.stop()
            self._active = False
            self.status.emit(str(exc))
            self.finished.emit(False, self.before, rest, self.original)
            return
        self.passes += 1
        self._since = time.monotonic()
        self._buf.clear()  # measure again from fresh reports

    def _give_up(self) -> None:
        """No clean rest in GIVE_UP_S: put back the values from the start (temporary write) and say so."""
        self._timer.stop()
        self._active = False
        try:
            if self.values != self.original:
                self.hub.ds.write_calibration_values(self.original)
        except (DeviceError, AttributeError):
            pass
        self.status.emit(GAVE_UP_TEXT)
        self.finished.emit(False, {}, {}, self.original)
