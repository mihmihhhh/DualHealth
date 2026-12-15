"""Guided on-controller stick RANGE calibration: fixes a stick that doesn't reach the edge in some directions.

Flow (as dualshock-tools, MIT): measure reach → begin → user circles both sticks along the edge until each has done
4 full circles (or 15 s) → store (temporary) → user circles once more → before/after reach → keep or undo.
Run the centre calibration first.
"""

from __future__ import annotations

import math
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QProgressBar, QVBoxLayout, QWidget

from ... import i18n
from ...device import DeviceError, bt_range_ok
from ...diagnostics.sticks import SECTORS, analyse_circularity
from ...i18n import mark, tr, trn
from ...protocol.constants import Transport
from ...protocol.input_report import ControllerState
from ...storage import calibration_log
from .. import theme
from ..cue_flow import CueFlow
from ..design import Pill, ask, fade_out
from ..hub import ControllerHub
from .common import Card, clear_badge, verdict_badge
from .fine_centre import FineCentreRunner
from .flow_fx import STEP_CSS, button_row, footer, hide_fade, reserve, show_fade
from .persist import PersistCheck

# dualshock-tools counts a sector above 0.80, but then a stick that stops short (the case this fixes; the owner's
# left stick reaches ~0.69 upward) can never fill its bar. Count above 0.60 and also unlock Done after 15 s.
EXTREME = 0.60
FILL = 0.95  # share of sectors needed for one full circle
REACHES_EDGE = 0.95  # weakest direction at or above this reaches the edge in games (see the result tooltip)


def range_verdict(before: float, after: float) -> tuple[bool, bool]:
    """(fine, reaches the edge) for one stick, from its weakest direction before and after (0..1).
    A stick that reaches the edge is fine even when it reads a few points under a perfect "before": one already at
    100 % measures 96 % on the next lap. That is jitter, not a worse calibration (final audit N-2)."""
    full = after >= REACHES_EDGE
    return full or after >= before - 0.03, full
CIRCLES = 4
MIN_SECONDS = 15
CHECK_SECONDS = 8


def sector(x: int, y: int) -> tuple[int, float]:
    ux, uy = (x - 127.5) / 127.5, (y - 127.5) / 127.5
    ang = (math.degrees(math.atan2(-uy, ux)) + 360) % 360
    return int(ang // (360 / SECTORS)) % SECTORS, math.hypot(ux, uy)


def worst_direction(sector_radius: tuple[float, ...]) -> str:
    names = [tr("right"), tr("up-right"), tr("up"), tr("up-left"), tr("left"), tr("down-left"), tr("down"),
             tr("down-right")]
    i = min(range(len(sector_radius)), key=lambda k: sector_radius[k] or 9)
    return names[int(((i + 0.5) * 360 / SECTORS + 22.5) // 45) % 8]


KEEP_NEEDS_CABLE = tr("Keeping it permanently needs the USB cable (safer than saving over the air). This range "
                      "stays until the controller restarts or turns off.")
RECENTRE_SKIPPED = tr("The sticks didn't rest, so the centre wasn't re-tuned (Quick fine-tune can do it later).")


def side_name(side: str) -> str:
    """'left' / 'right' (the code's ids) as the word to show."""
    return tr("Left") if side == "left" else tr("Right")


def circles_text(side: str, done: int) -> str:
    return trn("{side} · {done} of {n} circle", "{side} · {done} of {n} circles", CIRCLES, side=side_name(side),
               done=done)


class RangeCard(Card):
    def __init__(self, hub: ControllerHub) -> None:
        super().__init__("")
        self.hub = hub
        intro = QLabel(tr("Teaches the controller where each stick's edge is, so a stick that stops short in some "
                          "direction reaches 100% again. Do the centre calibration first. Like the centre fix, it is "
                          "temporary until you keep it."))
        intro.setObjectName("muted")
        intro.setWordWrap(True)
        self.setToolTip(intro.text())
        self.lay.setSpacing(5)
        self.step = QLabel("")
        self.step.setWordWrap(True)
        self.step.setObjectName("instruction")
        self.step.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        self.step.setStyleSheet(STEP_CSS)  # one step down from the page's instruction size (UX explore #22)
        # one line of room (the sentences are short now); a longer one grows into the page's bottom margin
        self.step.setMinimumHeight(self.step.fontMetrics().lineSpacing() + 4)
        self.lay.addWidget(self.step)
        # said on the card, not only in a tooltip (UX audit P2-1)
        self.note = QLabel(tr("Temporary until you press Keep. Unplugging undoes it."))
        self.note.setObjectName("faint")
        self.note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # progress and result share one cell: the bars while circling, the numbers afterwards, nothing moves (P2-2).
        # Each bar has its own label ("Left · 2 of 4 circles"): the theme's bars are bare 2 px lines with no text
        # (UX audit P2-7).
        mid = QGridLayout()
        mid.setContentsMargins(0, 0, 0, 0)
        self.prog_box = QWidget()
        prow = QHBoxLayout(self.prog_box)
        prow.setContentsMargins(0, 0, 0, 0)
        prow.setSpacing(48)
        prow.addStretch(1)
        self.prog = {}
        self.prog_text = {}
        for side in i18n.visual(("left", "right")):
            col = QVBoxLayout()
            col.setSpacing(6)
            text = QLabel(circles_text(side, 0))
            text.setObjectName("muted")
            text.setAlignment(Qt.AlignmentFlag.AlignCenter)
            bar = QProgressBar()
            bar.setRange(0, CIRCLES * 100)
            bar.setFormat(tr("{side}: %v", side=side_name(side)))
            bar.setTextVisible(False)  # the label above says it; the theme draws the text transparent
            col.addWidget(text)
            col.addWidget(bar)
            prow.addLayout(col, 3)
            self.prog[side] = bar
            self.prog_text[side] = text
        prow.addStretch(1)
        self.prog_box.hide()
        self._style_bars()
        self.result = QLabel("")
        self.result.setObjectName("muted")
        self.result.setWordWrap(True)
        self.result.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        self.result.setMinimumHeight(2 * self.result.fontMetrics().lineSpacing() + 6)
        mid.addWidget(self.prog_box, 0, 0, Qt.AlignmentFlag.AlignTop)
        mid.addWidget(self.result, 0, 0)
        self.lay.addLayout(mid)
        self.go = Pill(tr("Start"))
        self.keep = Pill(tr("Keep"))
        self.undo = Pill(tr("Undo"))
        self.undo.setObjectName("secondary")
        self.badge = QLabel("")
        self.cancel_btn = Pill(tr("Cancel"))  # while a flow runs (UX audit P2-8); Esc does the same
        self.cancel_btn.setObjectName("secondary")
        self.cancel_btn.clicked.connect(self.cancel)
        self.cancel_btn.hide()
        self.lay.addWidget(button_row(self.cancel_btn, self.undo, self.go, self.keep))  # one centred group (#7)
        self.lay.addWidget(footer(self.note, self.badge))
        self.keep.hide()
        self.undo.hide()
        reserve(self.note, self.badge)  # the footnote's place never moves
        self.go.clicked.connect(self.advance)
        self.keep.clicked.connect(self.make_permanent)
        self.undo.clicked.connect(self.revert)
        hub.state.connect(self.on_state)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self._cancel_check = QTimer(self, interval=200)  # Cancel shows exactly while something can be cancelled
        self._cancel_check.timeout.connect(lambda: self.cancel_btn.setVisible(self.cancellable()))
        self._cancel_check.start()
        from ..activity import activity

        activity().park_while_away(self._cancel_check)  # UI only: rests while minimised (§95)
        # optional light-bar guidance (Settings ▸ Light cues): follows the stage on the same 200 ms beat
        self._cue = CueFlow(hub, "calibration")
        self._cue_timer = QTimer(self, interval=200)
        self._cue_timer.timeout.connect(self._sync_cue)
        self._cue_timer.start()
        activity().park_while_away(self._cue_timer, unless=lambda: self._cue.active)  # a light cue keeps following
        # the controller's range calibration also moves the centre (seen on the owner's right stick, 2026-12-12),
        # so we re-centre automatically right after it
        self._fine = FineCentreRunner(hub)
        self._fine.status.connect(lambda t: self.step.setText(tr("Re-centring… thumbs off.")))
        self._fine.finished.connect(self._recentred)
        self._stage = "idle"
        self._persisting = False
        self._undoing = False
        hub.disconnected.connect(self._on_disconnected)
        self._before: dict[str, tuple[float, ...]] = {}

    def set_compact(self, on: bool) -> None:
        """Short windows: one line of room for the step instead of two, tighter gaps (UX audit P2-2: the card must
        fit the page's fixed slot instead of running under the bottom bar)."""
        self.lay.setSpacing(3 if on else 5)

    def _style_bars(self) -> None:
        """Readable bars: the theme's are a bare 2 px line. Colours are read now, so a theme switch is followed."""
        css = (f"QProgressBar {{ border: none; background: {theme.OUTLINE}; min-height: 6px; max-height: 6px; "
               f"border-radius: 3px; }} QProgressBar::chunk {{ background: {theme.INK}; border-radius: 3px; }}")
        for bar in self.prog.values():
            bar.setStyleSheet(css)

    # ------------------------------------------------------------------------------------------- flow
    def _reset_tracking(self) -> None:
        self._seen = {s: [0.0] * SECTORS for s in ("left", "right")}
        self._circles = {"left": 0, "right": 0}
        self._points = {"left": [], "right": []}
        self._t0 = time.monotonic()

    def advance(self) -> None:
        ds = self.hub.ds
        if ds is None:
            self.step.setText(tr("Connect the controller first."))
            return
        if ds.transport is not Transport.USB and not bt_range_ok():
            self.step.setText(tr("Range calibration needs the USB cable for now."))
            return
        try:
            if self._stage in ("idle", "done"):
                self._log_before, self._log_after = {}, {}
                self._stage = "measure_before"
                hide_fade(self.keep)
                hide_fade(self.undo)
                self.badge.setText("")
                self.badge.setStyleSheet("")
                self.result.setText("")
                self._reset_tracking()
                self.step.setText(tr("Circle both sticks slowly along the edge."))
                self.go.setEnabled(False)
                self.timer.start(100)
            elif self._stage == "rotating":
                ds.calib_range_end()
                self.timer.stop()
                self.prog_box.hide()
                self._stage = "recentre"
                self.go.setEnabled(False)
                self._fine.start()
        except DeviceError as exc:
            self._fail(str(exc))

    def _recentred(self, ok: bool, before: dict, after: dict, original: dict) -> None:
        self._recentre_note = (" " + tr(
            "Centre re-tuned: right stick {rx0:.0f}/{ry0:.0f} → {rx1:.0f}/{ry1:.0f}, left "
            "{lx0:.0f}/{ly0:.0f} → {lx1:.0f}/{ly1:.0f}.",
            rx0=before.get("RX", 128), ry0=before.get("RY", 128), rx1=after.get("RX", 128),
            ry1=after.get("RY", 128), lx0=before.get("LX", 128), ly0=before.get("LY", 128),
            lx1=after.get("LX", 128), ly1=after.get("LY", 128)) if before else "")
        self._stage = "measure_after"
        self._reset_tracking()
        if before:
            self.step.setText(tr("Now circle both sticks once more, to compare."))
        else:  # the re-centre gave up and put its starting values back (§81): say so, then carry on
            self._recentre_note = " " + RECENTRE_SKIPPED
            self.step.setText(RECENTRE_SKIPPED + " " + tr("Now circle both sticks once more, to compare."))
        self.timer.start(100)

    def busy(self) -> bool:
        return self._stage not in ("idle", "done")

    def cancellable(self) -> bool:
        """Measuring or circling. Not the automatic re-centre (a few seconds, hands off, ends by itself), never while
        a permanent save is verified."""
        return self._stage in ("measure_before", "rotating", "measure_after") and not self._persisting \
            and not self._undoing

    def cancel(self) -> None:
        """Stop. Before the range session opened: nothing changed. After: restart the controller, which comes back
        with its saved calibration (the same safe path as Undo)."""
        if not self.cancellable():
            return
        touched = self._stage != "measure_before"
        self.timer.stop()
        self.hub.end_recording()
        self.prog_box.hide()
        self._stage = "idle"
        self.go.setText(tr("Start"))
        self.go.setObjectName("")
        self.go.setEnabled(True)
        self.result.setText("")
        if touched and self.hub.ds is not None:
            self.revert()
            self.step.setText(tr("Cancelled. Restarting the controller with its saved calibration…"))
        else:
            self.step.setText(tr("Cancelled. Nothing was changed."))
            QTimer.singleShot(2500, self.close_quietly)

    def close_quietly(self) -> None:
        """Nothing left to answer here: fade the card away. The Fix menu opens it again."""
        if self.isVisible() and not self.busy() and self.keep.isHidden() and not self._undoing:
            fade_out(self)

    def _cue_phase(self) -> str | None:
        """Blue while circling (before, during, after), hands off while it re-centres."""
        if getattr(self, "_paused", False) or self._persisting or self._undoing or not self.isVisible():
            return None
        if self._stage == "recentre":
            return "stop"
        if self._stage in ("measure_before", "rotating", "measure_after"):
            return "go"
        return None

    def _sync_cue(self) -> None:
        phase = self._cue_phase()
        self._cue.follow(phase, finished=self.isVisible() and (self._stage == "done" or not self.keep.isHidden()))

    def hideEvent(self, e) -> None:  # noqa: N802
        """Leaving the page pauses the flow (UX audit P1-1): circles made elsewhere don't count."""
        self._cue.end()
        super().hideEvent(e)
        if not self.busy() or getattr(self, "_paused", False) or self._persisting:
            return
        self._paused = True
        self._was_ticking = self.timer.isActive()
        self.timer.stop()
        self._fine.pause()

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        self._style_bars()
        if not getattr(self, "_paused", False):
            return
        self._paused = False
        self._fine.resume()
        if self._stage in ("measure_before", "measure_after"):
            self._reset_tracking()  # measure again from the start
            self.step.setText(tr("Circle both sticks slowly along the edge, again."))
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
            for side, bar in self.prog.items():
                bar.setValue(0)
                self.prog_text[side].setText(circles_text(side, 0))
            self.prog_box.show()
            self.step.setText(tr("Keep circling both sticks along the edge."))
            self.go.setText(tr("Done"))
            self.timer.start(100)
            return
        if self._stage == "rotating":
            ready = True
            for side, bar in self.prog.items():
                partial = sum(self._seen[side]) / SECTORS
                value = min(CIRCLES * 100, int((self._circles[side] + partial) * 100))
                bar.setValue(value)
                done = min(CIRCLES, self._circles[side])
                bar.setFormat(trn("{side}: {done}/{n} circle", "{side}: {done}/{n} circles", CIRCLES,
                                  side=side_name(side), done=done))
                self.prog_text[side].setText(tr("{side} · done", side=side_name(side)) if done >= CIRCLES
                                             else circles_text(side, done))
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
        self.go.setText(tr("Again"))
        self.go.setObjectName("secondary")
        self.go.setEnabled(True)
        lines, ok, full = [], True, True
        for side in ("left", "right"):
            before = self._before.get(side) or ()
            after = analyse_circularity(self._points[side]).sector_radius
            b_min = min((r for r in before if r > 0), default=0)
            a_min = min((r for r in after if r > 0), default=0)
            line_args = {"side": side_name(side), "b": b_min * 100, "b_dir": worst_direction(before),
                         "a": a_min * 100, "a_dir": worst_direction(after)}
            lines.append(tr("{side}: weakest {b:.0f}% ({b_dir}) → now {a:.0f}% ({a_dir})  ·  reaches the edge",
                            **line_args) if a_min >= REACHES_EDGE
                         else tr("{side}: weakest {b:.0f}% ({b_dir}) → now {a:.0f}% ({a_dir})", **line_args))
            side_ok, side_full = range_verdict(b_min, a_min)
            ok &= side_ok
            full &= side_full
            self._log_before = {**getattr(self, "_log_before", {}), side: round(b_min * 100)}
            self._log_after = {**getattr(self, "_log_after", {}), side: round(a_min * 100)}
        self.result.setText("\n".join(lines))
        self.result.setToolTip(tr("Anything from ~95% reaches the edge in games.")
                               + getattr(self, "_recentre_note", ""))
        if ok:
            self.step.setText(tr("Range fixed. Keep it?") if full else
                              tr("Range better, not full yet. Keep it, or try again."))
        else:
            self.step.setText(tr("No improvement. Undo, then circle more slowly."))
        clear_badge(self.badge)  # the step line and the footnote say it all (UX explore #7)
        # the suggested answer is the filled pill: Keep after a good result, Undo after a worse one
        self.keep.setObjectName("" if ok else "secondary")
        self.undo.setObjectName("secondary" if ok else "")
        for pill in (self.keep, self.undo):
            pill.style().unpolish(pill)
            pill.style().polish(pill)
            pill.update()
        show_fade(self.keep)
        show_fade(self.undo)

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
            hide_fade(self.keep)
            hide_fade(self.undo)
            clear_badge(self.badge)
            self.result.setText("")
            self.step.setText(
                tr("The controller restarted, so the temporary calibration is gone. Nothing was changed."))
            return
        if self._stage in ("idle", "done"):
            return
        for t in [x for x in (getattr(self, n, None) for n in ("_timer", "timer", "_settle", "_watch"))
                  if x is not None]:
            t.stop()
        self.hub.end_recording()
        self._fail(tr("the controller disconnected"))

    def _fail(self, message: str) -> None:
        self.timer.stop()
        self._stage = "idle"
        self.go.setText(tr("Start"))
        self.go.setObjectName("")
        self.go.setEnabled(True)
        self.prog_box.hide()
        self.step.setText(tr("Stopped: {message}. Nothing was changed.", message=message))

    def make_permanent(self) -> None:
        ds = self.hub.ds
        if ds is None:
            return
        if ds.transport is not Transport.USB:  # said before the question, not after a "Keep permanently" click
            self.step.setText(KEEP_NEEDS_CABLE)
            return
        if not ask(self, tr("Keep this calibration permanently?"),
                   tr("The centre and range are written into the controller's memory, so PS5, PC and Steam all use "
                      "them.\nLeave the USB cable in for a few seconds. The app then restarts the controller to "
                      "check the save. You can always calibrate again later."),
                   tr("Keep permanently")):  # a deliberate click; Enter/Esc mean "Not now"
            return
        if self.hub.ds is not ds or not self.keep.isVisible():  # unplugged while the question was open
            self.step.setText(tr("The controller disconnected, so nothing was saved."))
            return
        try:
            ds.save_calibration_permanently()
        except (DeviceError, OSError, ValueError) as exc:
            self.step.setText(str(exc) or tr("Saving failed. Nothing was changed."))
            return
        hide_fade(self.keep)
        hide_fade(self.undo)
        if self.hub.info:
            calibration_log.append_quietly(self.hub.info.mac, calibration_log.CalibrationEntry(
                kind="range", before=getattr(self, "_log_before", {}), after=getattr(self, "_log_after", {}),
                permanent=True))
        self._persisting = True
        self.note.hide()  # saved: from here it is no longer temporary
        self.go.setEnabled(False)  # "Again" mid-verification would corrupt the measurement
        self._check = PersistCheck(self.hub, "range")
        self._check.status.connect(self.step.setText)
        self._check.finished.connect(self._persist_done)
        self._check.start()

    def _persist_done(self, ok: bool, msg: str, data: dict) -> None:
        self._persisting = False
        self.go.setEnabled(True)
        self.step.setText(msg)
        verdict_badge(self.badge, "good" if ok else "watch", tr("Saved + verified") if ok else tr("Check again"))
        if self.hub.info:
            try:
                calibration_log.update_last(self.hub.info.mac, verified_after_restart=ok, rest_after=data)
            except OSError:
                pass
        if ok:  # a kept, verified calibration resolves the range issues; new evidence after it reopens them
            from ...health import issues

            for side in ("left", "right"):
                issues.report_pass(self.hub, f"stick:{side}:range", "calibration",
                                   mark("Range recalibrated and kept (verified after a restart)"))

    def _back_after_undo(self, _info) -> None:
        if not self._undoing:
            return
        self._undoing = False
        self.hub.connected.disconnect(self._back_after_undo)
        self.step.setText(tr("Back to the saved calibration. Nothing was changed."))
        QTimer.singleShot(4000, self.close_quietly)  # said it; then the card goes (no bare "Start" left behind)

    def revert(self) -> None:
        if self.hub.ds is None:
            return
        self.hub.ds.reboot()
        self.step.setText(tr("Restarting the controller…"))
        self.result.setText("")  # the undone calibration's numbers must not stay on screen (UX audit P1-4)
        clear_badge(self.badge)
        if not self._undoing:  # pressed twice before the controller is back: still one handler
            self._undoing = True
            self.hub.connected.connect(self._back_after_undo)
        hide_fade(self.keep)
        hide_fade(self.undo)
        self._stage = "idle"
        self.go.setText(tr("Start"))
        self.go.setObjectName("")
