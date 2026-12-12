"""Guided on-controller stick RANGE calibration: fixes a stick that doesn't reach the edge in some directions.

Flow (as dualshock-tools, MIT): measure reach → begin → user circles both sticks along the edge until each has done
4 full circles (or 15 s) → store (temporary) → user circles once more → before/after reach → keep or undo.
Run the centre calibration first.
"""

from __future__ import annotations

import math
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMessageBox, QProgressBar

from ...device import DeviceError
from ...diagnostics.sticks import SECTORS, analyse_circularity
from ...protocol.constants import Transport
from ...protocol.input_report import ControllerState
from ...storage import calibration_log
from ..design import Pill
from ..hub import ControllerHub
from .common import Card, clear_badge, verdict_badge
from .fine_centre import FineCentreRunner
from .persist import PersistCheck

# dualshock-tools counts a sector above 0.80, but then a stick that stops short (the case this fixes; the owner's
# left stick reaches ~0.69 upward) can never fill its bar. Count above 0.60 and also unlock Done after 15 s.
EXTREME = 0.60
FILL = 0.95  # share of sectors needed for one full circle
CIRCLES = 4
MIN_SECONDS = 15
CHECK_SECONDS = 8


def sector(x: int, y: int) -> tuple[int, float]:
    ux, uy = (x - 127.5) / 127.5, (y - 127.5) / 127.5
    ang = (math.degrees(math.atan2(-uy, ux)) + 360) % 360
    return int(ang // (360 / SECTORS)) % SECTORS, math.hypot(ux, uy)


def worst_direction(sector_radius: tuple[float, ...]) -> str:
    names = ["right", "up-right", "up", "up-left", "left", "down-left", "down", "down-right"]
    i = min(range(len(sector_radius)), key=lambda k: sector_radius[k] or 9)
    return names[int(((i + 0.5) * 360 / SECTORS + 22.5) // 45) % 8]


class RangeCard(Card):
    def __init__(self, hub: ControllerHub) -> None:
        super().__init__("")
        self.hub = hub
        intro = QLabel("Teaches the controller where each stick's edge is, so a stick that stops short in some "
                       "direction reaches 100% again. Do the centre calibration first. Like the centre fix, it is "
                       "temporary until you keep it.")
        intro.setObjectName("muted")
        intro.setWordWrap(True)
        self.setToolTip(intro.text())
        self.lay.setSpacing(14)
        self.step = QLabel("")
        self.step.setWordWrap(True)
        self.step.setObjectName("instruction")
        self.step.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lay.addWidget(self.step)
        prow = QHBoxLayout()
        self.prog = {}
        for side in ("left", "right"):
            bar = QProgressBar()
            bar.setRange(0, CIRCLES * 100)
            bar.setFormat(f"{side.capitalize()}: %v")
            bar.setTextVisible(True)
            self.prog[side] = bar
            prow.addWidget(bar)
            bar.hide()
        self.lay.addLayout(prow)
        self.result = QLabel("")
        self.result.setObjectName("muted")
        self.result.setWordWrap(True)
        self.result.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lay.addWidget(self.result)
        row = QHBoxLayout()
        self.go = Pill("Start")
        self.keep = Pill("Keep")
        self.undo = Pill("Undo")
        self.undo.setObjectName("secondary")
        self.badge = QLabel("")
        row.addStretch(1)
        for w in (self.undo, self.go, self.keep, self.badge):
            row.addWidget(w)
        row.addStretch(1)
        self.lay.addLayout(row)
        self.keep.hide()
        self.undo.hide()
        self.go.clicked.connect(self.advance)
        self.keep.clicked.connect(self.make_permanent)
        self.undo.clicked.connect(self.revert)
        hub.state.connect(self.on_state)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        # the controller's range calibration also moves the centre (seen on the owner's right stick, 2026-12-12),
        # so we re-centre automatically right after it
        self._fine = FineCentreRunner(hub)
        self._fine.status.connect(lambda t: self.step.setText("Re-centring… thumbs off."))
        self._fine.finished.connect(self._recentred)
        self._stage = "idle"
        self._persisting = False
        self._undoing = False
        hub.disconnected.connect(self._on_disconnected)
        self._before: dict[str, tuple[float, ...]] = {}

    # ------------------------------------------------------------------------------------------- flow
    def _reset_tracking(self) -> None:
        self._seen = {s: [0.0] * SECTORS for s in ("left", "right")}
        self._circles = {"left": 0, "right": 0}
        self._points = {"left": [], "right": []}
        self._t0 = time.monotonic()

    def advance(self) -> None:
        ds = self.hub.ds
        if ds is None:
            self.step.setText("Connect the controller first.")
            return
        if ds.transport is not Transport.USB:
            self.step.setText("Range calibration needs the USB cable for now.")
            return
        try:
            if self._stage in ("idle", "done"):
                self._log_before, self._log_after = {}, {}
                self._stage = "measure_before"
                self.keep.hide()
                self.undo.hide()
                self.badge.setText("")
                self.badge.setStyleSheet("")
                self.result.setText("")
                self._reset_tracking()
                self.step.setText("Circle both sticks slowly along the edge.")
                self.go.setEnabled(False)
                self.timer.start(100)
            elif self._stage == "rotating":
                ds.calib_range_end()
                self.timer.stop()
                for bar in self.prog.values():
                    bar.hide()
                self._stage = "recentre"
                self.go.setEnabled(False)
                self._fine.start()
        except DeviceError as exc:
            self._fail(str(exc))

    def _recentred(self, ok: bool, before: dict, after: dict, original: dict) -> None:
        self._recentre_note = (f" Centre re-tuned: right stick {before.get('RX', 128):.0f}/{before.get('RY', 128):.0f}"
                               f" → {after.get('RX', 128):.0f}/{after.get('RY', 128):.0f}, left "
                               f"{before.get('LX', 128):.0f}/{before.get('LY', 128):.0f} → "
                               f"{after.get('LX', 128):.0f}/{after.get('LY', 128):.0f}." if before else "")
        self._stage = "measure_after"
        self._reset_tracking()
        self.step.setText("Now circle both sticks once more, to compare.")
        self.timer.start(100)

    def busy(self) -> bool:
        return self._stage not in ("idle", "done")

    def hideEvent(self, e) -> None:  # noqa: N802
        """Leaving the page pauses the flow (UX audit P1-1): circles made elsewhere don't count."""
        super().hideEvent(e)
        if not self.busy() or getattr(self, "_paused", False) or self._persisting:
            return
        self._paused = True
        self._was_ticking = self.timer.isActive()
        self.timer.stop()
        self._fine.pause()

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        if not getattr(self, "_paused", False):
            return
        self._paused = False
        self._fine.resume()
        if self._stage in ("measure_before", "measure_after"):
            self._reset_tracking()  # measure again from the start
            self.step.setText("Circle both sticks slowly along the edge, again.")
        else:
            self._t0 = time.monotonic() - getattr(self, "_elapsed_at_pause", 0.0)
        if self._was_ticking:
            self.timer.start(100)

    def on_state(self, s: ControllerState) -> None:
        if self._stage not in ("measure_before", "rotating", "measure_after") or getattr(self, "_paused", False):
            return
        for side, x, y in (("left", s.left_x, s.left_y), ("right", s.right_x, s.right_y)):
            self._points[side].append((x, y))
            if self._stage == "rotating":
                i, r = sector(x, y)
                if r > EXTREME:
                    self._seen[side][i] = 1.0
                if sum(self._seen[side]) >= FILL * SECTORS:
                    self._circles[side] += 1
                    self._seen[side] = [0.0] * SECTORS

    def _tick(self) -> None:
        elapsed = time.monotonic() - self._t0
        if self._stage == "measure_before" and elapsed >= CHECK_SECONDS:
            self.timer.stop()
            self._before = {s: analyse_circularity(self._points[s]).sector_radius for s in ("left", "right")}
            try:
                self.hub.ds.calib_range_begin()
            except (DeviceError, AttributeError) as exc:
                self._fail(str(exc))
                return
            self._stage = "rotating"
            self._reset_tracking()
            for bar in self.prog.values():
                bar.setValue(0)
                bar.show()
            self.step.setText("Keep circling both sticks along the edge.")
            self.go.setText("Done")
            self.timer.start(100)
            return
        if self._stage == "rotating":
            ready = True
            for side, bar in self.prog.items():
                partial = sum(self._seen[side]) / SECTORS
                value = min(CIRCLES * 100, int((self._circles[side] + partial) * 100))
                bar.setValue(value)
                bar.setFormat(f"{side.capitalize()}: {self._circles[side]}/{CIRCLES} circles")
                ready &= self._circles[side] >= CIRCLES
            def covered(sd: str) -> int:
                return sum(1 for r in analyse_circularity(self._points[sd][-1500:]).sector_radius if r > 0)

            moved = all(covered(sd) >= 0.9 * SECTORS for sd in ("left", "right"))
            ready |= elapsed >= MIN_SECONDS and moved
            self.go.setEnabled(ready)
            if all(self._circles[sd] >= CIRCLES for sd in ("left", "right")):
                self.advance()  # smart: finish by itself once both sticks have done their circles
            return
        if self._stage == "measure_after" and elapsed >= CHECK_SECONDS:
            self.timer.stop()
            self._finish()

    def _finish(self) -> None:
        self._stage = "done"
        self.go.setText("Again")
        self.go.setObjectName("secondary")
        self.go.setEnabled(True)
        lines, improved = [], True
        for side in ("left", "right"):
            before = self._before.get(side) or ()
            after = analyse_circularity(self._points[side]).sector_radius
            b_min = min((r for r in before if r > 0), default=0)
            a_min = min((r for r in after if r > 0), default=0)
            lines.append(f"{side.capitalize()}: weakest {b_min * 100:.0f}% ({worst_direction(before)}) → "
                         f"now {a_min * 100:.0f}% ({worst_direction(after)}).")
            improved &= a_min >= b_min - 0.03
            self._log_before = {**getattr(self, "_log_before", {}), side: round(b_min * 100)}
            self._log_after = {**getattr(self, "_log_after", {}), side: round(a_min * 100)}
        self.result.setText("\n".join(lines))
        self.result.setToolTip("Anything from ~95% reaches the edge in games." + getattr(self, "_recentre_note", ""))
        self.step.setText("Range fixed. Keep it?" if improved
                          else "No improvement. Undo, then circle more slowly.")
        verdict_badge(self.badge, "good" if improved else "watch",
                      "Temporary: lost on unplug" if improved else "Not improved")
        self.keep.show()
        self.undo.show()

    def _on_disconnected(self, _reason: str) -> None:
        """Unplugged mid-flow: a temporary calibration is gone with the power, so nothing changed. The restart
        that the 'did it stick?' check causes on purpose is ignored."""
        if self._persisting:
            return
        # a pause from leaving the page belongs to the flow that just ended: never resume it on return
        self._paused = False
        self._resume, self._remeasure, self._was_ticking = [], False, False
        # isHidden, not isVisible: Keep is "not visible" whenever this PAGE is hidden, even with a result waiting
        if not self.keep.isHidden():  # a result waiting for Keep: gone with the power, Keep would save the wrong one
            self.keep.hide()
            self.undo.hide()
            clear_badge(self.badge)
            self.result.setText("")
            self.step.setText("The controller restarted, so the temporary calibration is gone. Nothing was changed.")
            return
        if self._stage in ("idle", "done"):
            return
        for t in [x for x in (getattr(self, n, None) for n in ("_timer", "timer", "_settle", "_watch"))
                  if x is not None]:
            t.stop()
        self.hub.end_recording()
        self._fail("the controller disconnected")

    def _fail(self, message: str) -> None:
        self.timer.stop()
        self._stage = "idle"
        self.go.setText("Start")
        self.go.setObjectName("")
        self.go.setEnabled(True)
        for bar in self.prog.values():
            bar.hide()
        self.step.setText(f"Stopped: {message}. Nothing was changed.")

    def make_permanent(self) -> None:
        ds = self.hub.ds
        if ds is None:
            return
        answer = QMessageBox.question(
            self, "Keep this calibration permanently?",
            "This writes the current stick calibration (centre and range) into the controller's memory.\n\n"
            "• Keep the USB cable plugged in and don't touch it for a few seconds.\n"
            "• Afterwards the app restarts the controller (like unplugging it) and checks the calibration survived.\n"
            "• You can always calibrate again later to overwrite it.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,  # writing to permanent memory needs a deliberate Yes
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        if self.hub.ds is not ds or not self.keep.isVisible():  # unplugged while the question was open
            self.step.setText("The controller disconnected, so nothing was saved.")
            return
        try:
            ds.save_calibration_permanently()
        except (DeviceError, OSError, ValueError) as exc:
            self.step.setText(str(exc) or "Saving failed. Nothing was changed.")
            return
        self.keep.hide()
        self.undo.hide()
        if self.hub.info:
            calibration_log.append_quietly(self.hub.info.mac, calibration_log.CalibrationEntry(
                kind="range", before=getattr(self, "_log_before", {}), after=getattr(self, "_log_after", {}),
                permanent=True))
        self._persisting = True
        self.go.setEnabled(False)  # "Again" mid-verification would corrupt the measurement
        self._check = PersistCheck(self.hub, "range")
        self._check.status.connect(self.step.setText)
        self._check.finished.connect(self._persist_done)
        self._check.start()

    def _persist_done(self, ok: bool, msg: str, data: dict) -> None:
        self._persisting = False
        self.go.setEnabled(True)
        self.step.setText(msg)
        verdict_badge(self.badge, "good" if ok else "watch", "Saved + verified" if ok else "Check again")
        if self.hub.info:
            try:
                calibration_log.update_last(self.hub.info.mac, verified_after_restart=ok, rest_after=data)
            except OSError:
                pass

    def _back_after_undo(self, _info) -> None:
        if not self._undoing:
            return
        self._undoing = False
        self.hub.connected.disconnect(self._back_after_undo)
        self.step.setText("Back to the saved calibration. Nothing was changed.")
        QTimer.singleShot(4000, lambda: self.step.setText("") if self._stage == "idle" else None)

    def revert(self) -> None:
        if self.hub.ds is None:
            return
        self.hub.ds.reboot()
        self.step.setText("Restarting the controller…")
        self.result.setText("")  # the undone calibration's numbers must not stay on screen (UX audit P1-4)
        clear_badge(self.badge)
        if not self._undoing:  # pressed twice before the controller is back: still one handler
            self._undoing = True
            self.hub.connected.connect(self._back_after_undo)
        self.keep.hide()
        self.undo.hide()
        self._stage = "idle"
        self.go.setText("Start")
        self.go.setObjectName("")
