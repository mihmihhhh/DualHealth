"""Centre from flicks (§46): for sticks that rest somewhere slightly different once they've been moved.

The hands-off fine centre measures one resting moment, usually right after a restart, so a stick whose spring lets it
land a little off after real use drifts again (owner's right stick: 128/128 at rest after saving, 126/124 after use).
Here the user flicks each stick to the edge and lets go a few times; the centre is set to the AVERAGE landing, then
checked with a few more flicks. Same signals as FineCentreRunner, so the card's Keep/Undo flow is shared.
"""

from __future__ import annotations

import time

from PySide6.QtCore import QObject, QTimer, Signal

from ...device import DeviceError
from ...diagnostics.fine_centre import AXES, GOOD_ENOUGH, corrected_values, worst_offset
from ...diagnostics.sticks import ReturnTracker
from ...i18n import tr, trn
from ...protocol.constants import Transport
from ..hub import ControllerHub

FLICKS = 8  # per stick, first round
CHECK_FLICKS = 6  # per stick, each check round
MAX_PASSES = 2  # rounds after the first: every landing so far is pooled, so two checks are plenty
ROUND_TIMEOUT_S = 90
DONE_WITHIN = 0.75  # counts: the average landing is this close to 128 on every axis


class LandingCentreRunner(QObject):
    status = Signal(str)
    progress = Signal(int, int, int)  # left landings, right landings, needed
    finished = Signal(bool, dict, dict, dict)  # ok, landing_before, landing_after, original_values

    def __init__(self, hub: ControllerHub) -> None:
        super().__init__(hub)
        self.hub = hub
        self._active = False
        self._paused = False
        self._buf: list[tuple[int, int, int, int]] = []  # filled on the reader thread, drained on ours
        self._trackers = {"left": ReturnTracker(), "right": ReturnTracker()}
        hub.add_listener(self._feed)
        hub.disconnected.connect(self._on_disconnected)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)

    @property
    def active(self) -> bool:
        return self._active

    def _feed(self, s, _t) -> None:  # reader thread: tiny
        if self._active and not self._paused:
            self._buf.append((s.left_x, s.left_y, s.right_x, s.right_y))  # list.append: atomic under the GIL

    def start(self) -> None:
        self._paused = False  # a pause left over from a run that ended while the page was hidden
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
        self._pooled: list[tuple[str, float, dict]] = []  # (axis, landing output, values in force then)
        self._new_round(FLICKS)
        self._active = True
        self._timer.start(200)

    def stop(self) -> None:
        """Abandon: the controller goes back to the values it had before."""
        if not self._active:
            return
        self._timer.stop()
        self._active = False
        self._restore()
        self.status.emit(tr("Stopped. Nothing was changed."))
        self.finished.emit(False, {}, {}, {})

    def pause(self) -> None:
        self._paused = True

    def resume(self) -> None:
        if self._paused and self._active:
            self._paused = False
            self._new_round(self._need)  # flicks seen while hidden might be thumbs elsewhere: count afresh

    def _rate(self) -> float:
        """Reports a second on this link: a landing is 'still for 0.25 s', whatever the transport."""
        reader = getattr(self.hub, "reader", None)
        rate = reader.stats().rate_hz if reader is not None else 0.0
        if rate >= 20:
            return rate
        ds = self.hub.ds
        return 66.0 if ds is not None and ds.transport is Transport.BLUETOOTH else 250.0

    def _new_round(self, need: int) -> None:
        self._need = need
        self._buf = []
        rate = self._rate()
        self._trackers = {"left": ReturnTracker(rate), "right": ReturnTracker(rate)}
        self._round_t0 = time.monotonic()
        first = not self.before
        self.status.emit(
            trn("Flick each stick out and let go, {n} time. Any direction.",
                "Flick each stick out and let go, {n} times. Any direction.", need)
            if first else trn("Checking: {n} more flick per stick.", "Checking: {n} more flicks per stick.", need))

    def _landings(self) -> dict[str, list[tuple[float, float]]]:
        batch, self._buf = self._buf, []
        left, right = self._trackers["left"], self._trackers["right"]
        for lx, ly, rx, ry in batch:
            left.feed(lx, ly)
            right.feed(rx, ry)
        return {"left": left.landings, "right": right.landings}

    def _tick(self) -> None:
        if self._paused:
            return
        lands = self._landings()
        nl, nr = len(lands["left"]), len(lands["right"])
        self.progress.emit(nl, nr, self._need)
        if nl < self._need or nr < self._need:
            if time.monotonic() - self._round_t0 > ROUND_TIMEOUT_S and self.before:
                # a check round ran out: keep what the earlier rounds (and this one's flicks) already established
                self._pool(lands)
                self._finish(self._check_avg(lands))
                return
            if time.monotonic() - self._round_t0 > ROUND_TIMEOUT_S:
                self._timer.stop()
                self._active = False
                self._restore()
                which = "left" if nl < self._need and nr >= self._need else \
                    "right" if nr < self._need and nl >= self._need else "both"
                self.status.emit({
                    "left": tr("Too few flicks on the left stick. Nothing was changed. Let go fully each time."),
                    "right": tr("Too few flicks on the right stick. Nothing was changed. Let go fully each time."),
                    "both": tr("Too few flicks on the both sticks. Nothing was changed. Let go fully each time."),
                }[which])
                self.finished.emit(False, {}, {}, {})
            return
        avg = self._check_avg(lands)
        self._pool(lands)
        if not self.before:
            self.before = avg
        # Every landing so far, translated to what it would have been under the ORIGINAL values, then averaged:
        # a stick whose landing varies a few counts is aimed at its long-run average, not chased round by round.
        at_original = {axis: self._at_original(axis) for axis in AXES}
        target = corrected_values(self.original, at_original)
        if self.passes >= MAX_PASSES or (target == self.values and worst_offset(avg) < DONE_WITHIN):
            self._finish(avg)
            return
        self.values = target
        try:
            self.hub.ds.write_calibration_values(self.values)
        except (DeviceError, AttributeError, OSError) as exc:
            self._timer.stop()
            self._active = False
            self._restore()
            self.status.emit(str(exc))
            self.finished.emit(False, self.before, avg, self.original)
            return
        self.passes += 1
        self._new_round(CHECK_FLICKS)

    def _check_avg(self, lands) -> dict[str, float]:
        avg = {}
        for side, p in (("left", "L"), ("right", "R")):
            for i, axis in enumerate((p + "X", p + "Y")):
                col = [pt[i] for pt in lands[side]]
                avg[axis] = sum(col) / len(col) if col else 128.0
        return avg

    def _pool(self, lands) -> None:
        for side, p in (("left", "L"), ("right", "R")):
            for i, axis in enumerate((p + "X", p + "Y")):
                self._pooled += [(axis, pt[i], dict(self.values)) for pt in lands[side]]

    def _finish(self, _last_round: dict[str, float]) -> None:
        """Set the best centre from every landing seen, and report where the sticks now land on average."""
        self._timer.stop()
        self._active = False
        at_original = {axis: self._at_original(axis) for axis in AXES}
        target = corrected_values(self.original, at_original)
        if target != self.values:
            try:
                self.hub.ds.write_calibration_values(target)
                self.values = target
            except (DeviceError, AttributeError, OSError):
                pass
        expected = {a: self._predicted(a, at_original[a]) for a in AXES}
        self.finished.emit(worst_offset(expected) < 1.5, self.before, expected, self.original)

    def _span(self, axis: str, values: dict, delta: float) -> float:
        c, neg, pos = AXES[axis]
        return (values[pos] - values[c]) if delta > 0 else (values[c] - values[neg])

    def _at_original(self, axis: str) -> float:
        """Average landing output this axis would have shown under the original values (output falls by
        Δcentre × 127.5 / span when a centre value rises; the model fine_centre.py already relies on)."""
        c = AXES[axis][0]
        vals = []
        for a, landing, values in self._pooled:
            if a != axis:
                continue
            moved = values[c] - self.original[c]
            span = self._span(axis, self.original, moved) or 1
            vals.append(landing + moved * 127.5 / span)
        return sum(vals) / len(vals)

    def _predicted(self, axis: str, at_original: float) -> float:
        c = AXES[axis][0]
        moved = self.values[c] - self.original[c]
        span = self._span(axis, self.original, moved) or 1
        return at_original - moved * 127.5 / span

    def _restore(self) -> None:
        ds = self.hub.ds
        if ds is not None and getattr(self, "original", None) and self.values != self.original:
            try:
                ds.write_calibration_values(self.original)
            except Exception:  # noqa: BLE001 - restoring is best effort; a restart drops temporary values anyway
                pass

    def _on_disconnected(self, _reason: str) -> None:
        self._paused = False
        if self._active:
            self._timer.stop()
            self._active = False
            self.status.emit(tr("Stopped: the controller disconnected. Nothing was changed."))
            self.finished.emit(False, {}, {}, {})


__all__ = ["GOOD_ENOUGH", "LandingCentreRunner"]
