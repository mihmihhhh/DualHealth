"""Guided on-controller stick centre calibration (the actual FIX for a resting offset).

Flow: measure the current rest → begin → for each corner: user pushes both sticks there and lets go → sample →
store (temporary) → measure again → before/after → keep permanently, or undo (restart controller).
"""

from __future__ import annotations

import math
import time
from collections import deque

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QLabel

from ...device import DeviceError
from ...diagnostics.sticks import analyse_rest
from ...i18n import mark, tr
from ...protocol.calibration import CENTER_STEPS
from ...protocol.constants import Transport
from ...storage import calibration_log, calibration_values
from ..cue_flow import CueFlow
from ..design import Pill, ask, fade_out
from ..hub import ControllerHub
from .common import Card, clear_badge, verdict_badge
from .fine_centre import FineCentreRunner
from .flow_fx import STEP_CSS, button_row, footer, hide_fade, reserve, show_fade
from .landing_centre import LandingCentreRunner
from .persist import PersistCheck

MEASURE_MS = 3000
# Over Bluetooth a restart can come back slowly, or connect to another computer the controller is paired with (the
# owner's went to the Mac, §81): after this long, say what to do instead of "Restarting…" forever.
NOT_BACK_MS = 8000
NOT_BACK_TEXT = tr("The controller hasn't come back yet. Press PS to turn it on. If it keeps blinking, it went back "
                   "to the last computer it was paired with: remove it in Bluetooth settings and pair it again here.")
CENTRED_OK_PCT = 1.6  # a calibrated stick should rest within ~2 counts of 128
SETTLE_REPORTS = 100  # 0.4 s at 250 Hz
SETTLE_SPAN = 2  # max change per axis while "settled" (allows the normal ±1 flicker)
SETTLE_NEAR = 20  # counts from 128: the stick has returned to the middle
SETTLE_TIMEOUT_S = 4.0
# Corner flicks (owner, 2026-12-13: "human error cannot precisely send to the same corner, and it never says when a
# stick went the wrong way"). The firmware only needs each stick to spring back from four different sides, so a flick
# counts when that stick passed FLICK_REACH of its travel and its furthest point lies within CORNER_TOLERANCE_DEG of
# the named corner: a wide 135° wedge, so a slightly-off thumb is fine. Each stick is judged on its own and the card
# says which one still needs it, or where it went instead.
FLICK_REACH = 0.6
CORNER_TOLERANCE_DEG = 67.5
CORNER_VECTORS = {"top-left": (-1, -1), "top-right": (1, -1), "bottom-left": (-1, 1), "bottom-right": (1, 1)}
# the corner ids are shown through tr(CORNER_NAMES[id]) (see corner_name)
CORNER_NAMES = {"top-left": mark("top-left"), "top-right": mark("top-right"), "bottom-left": mark("bottom-left"),
                "bottom-right": mark("bottom-right")}
# where a stick went: the phrase for "Both sticks went …", and the short word for "Left went …, right went …"
DIRECTIONS = [
    (mark("to the right"), mark("right")), (mark("to the top-right"), mark("top-right")), (mark("up"), mark("up")),
    (mark("to the top-left"), mark("top-left")), (mark("to the left"), mark("left")),
    (mark("to the bottom-left"), mark("bottom-left")), (mark("down"), mark("down")),
    (mark("to the bottom-right"), mark("bottom-right")),
]


def corner_name(corner: str) -> str:
    return tr(CORNER_NAMES.get(corner, corner))


def side_word(side: str) -> str:
    """'left' / 'right' (the code's ids) as the word to show inside a sentence."""
    return tr("left") if side == "left" else tr("right")


class CalibrateCard(Card):
    def __init__(self, hub: ControllerHub) -> None:
        super().__init__("")
        self.hub = hub
        intro = QLabel(tr(
            "Teaches the controller where 'centre' really is. The new centre is stored in the controller, so it "
            "fixes the offset everywhere: PC games, Steam and the PS5. It starts as a temporary change (gone when "
            "you unplug or restart the controller); you decide afterwards whether to keep it permanently."
        ))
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
        # what a calibration does, said once on the card itself (it used to be a tooltip only: UX audit P2-1)
        self.note = QLabel(tr("Temporary until you press Keep. Unplugging undoes it."))
        self.note.setObjectName("faint")
        self.note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.result = QLabel("")
        self.result.setObjectName("muted")
        self.result.setWordWrap(True)
        self.result.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        self.result.setMinimumHeight(2 * self.result.fontMetrics().lineSpacing() + 6)  # before → now, two sticks
        self.lay.addWidget(self.result)
        self.go = Pill(tr("Start"))
        self.fine = Pill(tr("Fine-tune centre automatically (~10 s, hands off)"))
        self.fine.setObjectName("secondary")
        self.fine.setToolTip(tr("Nudges the stored centre until both sticks rest dead centre. "
                                "Use it after a calibration, or any time a stick rests slightly off."))
        self.keep = Pill(tr("Keep"))
        self.undo = Pill(tr("Undo"))
        self.undo.setObjectName("secondary")
        self.badge = QLabel("")
        self.cancel_btn = Pill(tr("Cancel"))  # while a flow runs (UX audit P2-8); Esc does the same
        self.cancel_btn.setObjectName("secondary")
        self.cancel_btn.clicked.connect(self.cancel)
        self.cancel_btn.hide()
        self.fine.hide()
        self.lay.addWidget(button_row(self.cancel_btn, self.undo, self.go, self.keep))  # one centred group (#7)
        self.lay.addWidget(footer(self.note, self.badge))
        self.keep.hide()
        self.undo.hide()
        reserve(self.note, self.badge)  # the footnote's place never moves
        self._again = None  # the flow that "Again" repeats (fine-tune, centre from flicks); None = the wizard
        self.go.clicked.connect(self._go)
        self.fine.clicked.connect(self.start_fine)
        self._fine = FineCentreRunner(hub)
        self._fine.status.connect(self.step.setText)
        self._fine.finished.connect(self._fine_done)
        self._landing = LandingCentreRunner(hub)  # centre from flicks (§46): same Keep/Undo ending as fine-tune
        self._landing.status.connect(self.step.setText)
        self._landing.progress.connect(
            lambda nl, nr, need: self.result.setText(
                tr("Left {left}/{need}   ·   Right {right}/{need}", left=min(nl, need), right=min(nr, need),
                   need=need)))
        self._landing.finished.connect(self._landing_done)
        self.keep.clicked.connect(self.make_permanent)
        self.undo.clicked.connect(self.revert)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._measured)
        self._stage = "idle"
        self._persisting = False
        self._undoing = False
        hub.disconnected.connect(self._on_disconnected)
        self._index = 0
        self._before = None
        # every report (reader thread) → recent stick values, to sample only once both sticks have settled
        self._recent: deque[tuple[int, int, int, int]] = deque(maxlen=SETTLE_REPORTS)
        self._paused = False
        self._resume: list = []
        hub.add_listener(lambda st, _t: None if self._paused else
                         self._recent.append((st.left_x, st.left_y, st.right_x, st.right_y)))
        self._settle = QTimer(self)
        self._settle.timeout.connect(self._check_settled)
        # smart flow: notice the flick to the corner, then sample by itself once the sticks settle
        self._flicked = False
        self._peak = {"left": (0.0, 0.0, 0.0), "right": (0.0, 0.0, 0.0)}
        self._wrong_said: set[str] = set()
        self._watch = QTimer(self)
        self._watch.timeout.connect(self._watch_flick)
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

    # --------------------------------------------------------------------------------------------- pause
    def set_compact(self, on: bool) -> None:
        """Short windows: one line of room for the step instead of two, tighter gaps (UX audit P2-2: the card must
        fit the page's fixed slot instead of running under the bottom bar)."""
        self.lay.setSpacing(3 if on else 5)

    def _clear_result(self) -> None:
        self.result.setText("")
        self.result.setToolTip("")  # a tooltip must never outlive the numbers it explained
        self.step.setToolTip("")

    def busy(self) -> bool:
        return self._stage not in ("idle", "done") or self._fine._active or self._landing.active

    def _cue_phase(self) -> str | None:
        """Hands off while it measures or settles (thumbs off), blue while the sticks are being moved (corners,
        centre from flicks); nothing when no step is running or the page is not in front."""
        if self._paused or self._persisting or self._undoing or not self.isVisible():
            return None
        if self._fine._active or self._stage in ("measure_before", "settling", "measure_after", "restore"):
            return "stop"
        if self._stage == "corners" or self._landing.active:
            return "go"
        return None

    def _sync_cue(self) -> None:
        phase = self._cue_phase()
        # a result waiting for Keep / Undo, or the last step done: green; cancelled or failed: just put it back
        self._cue.follow(phase, finished=self.isVisible() and (self._stage == "done" or not self.keep.isHidden()))

    def hideEvent(self, e) -> None:  # noqa: N802
        """Leaving the page pauses the flow: nothing is sampled while the thumbs are busy elsewhere (UX audit P1-1).
        Measurements restart on return; the corner steps simply continue."""
        self._cue.end()
        super().hideEvent(e)
        if not self.busy() or self._paused or self._persisting:
            return
        self._paused = True
        self._resume = [t for t in (self._settle, self._watch) if t.isActive()]
        for t in (self._timer, self._settle, self._watch):
            t.stop()
        self._remeasure = self._stage in ("measure_before", "measure_after", "restore")
        if self._remeasure:
            self.hub.end_recording()
        self._fine.pause()
        self._landing.pause()

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        if not self._paused:
            return
        self._paused = False
        self._recent.clear()
        self._fine.resume()
        self._landing.resume()
        if self._remeasure:
            self.step.setText(tr("Measuring again… thumbs off."))
            self.hub.begin_recording()
            if self._stage == "restore":
                QTimer.singleShot(MEASURE_MS, self._restore_measured)
            else:
                self._timer.start(MEASURE_MS)
        for t in self._resume:
            t.start()
        self._resume = []

    # --------------------------------------------------------------------------------------------- flow
    def _go(self) -> None:
        if self._again is not None and self._stage in ("idle", "done"):
            self._again()  # "Again" after a fine-tune repeats the fine-tune, not the 4-corner wizard
        else:
            self.advance()

    def cancellable(self) -> bool:
        """The 4-corner wizard, a restore check, centre from flicks. Not the hands-off fine-tune (10 s, it ends by
        itself) and never while a permanent save is being verified."""
        if self._persisting or self._undoing or self._fine._active:
            return False
        return self._stage not in ("idle", "done") or self._landing.active

    def cancel(self) -> None:
        """Stop the running flow. Nothing sent to the controller yet: just stop. A calibration session open or a
        temporary value written: restart the controller, which comes back with its saved calibration (Undo's path)."""
        if not self.cancellable():
            return
        for t in (self._timer, self._settle, self._watch):
            t.stop()
        self._paused, self._resume, self._remeasure = False, [], False
        self.hub.end_recording()
        if self._landing.active:
            self._landing.stop()  # puts the values back itself
            self._stage = "idle"
            self.step.setText(tr("Cancelled. Nothing was changed."))
            QTimer.singleShot(2500, self.close_quietly)
            return
        touched = self._stage != "measure_before"  # corners/settling: session open; after/restore: values written
        self._stage = "idle"
        self.go.setText(tr("Start"))
        self.go.setObjectName("")
        self.go.setEnabled(True)
        self._clear_result()
        if touched and self.hub.ds is not None:
            self.revert()
            self.step.setText(tr("Cancelled. Restarting with the saved calibration…"))
        else:
            self.step.setText(tr("Cancelled. Nothing was changed."))
            QTimer.singleShot(2500, self.close_quietly)

    def close_quietly(self) -> None:
        """Nothing left to answer here (undone, or another test starting): fade the card away instead of leaving a
        bare Start under the dials. The Fix menu opens it again."""
        if self.isVisible() and not self.busy() and self.keep.isHidden() and not self._undoing:
            fade_out(self)

    def advance(self) -> None:
        ds = self.hub.ds
        if ds is None:
            self.step.setText(tr("Connect the controller first."))
            return
        if ds.transport is not Transport.USB:
            # a forced line break, so a long word never splits mid-hyphen on the way (UX explore #22)
            self.step.setText(
                tr("Over Bluetooth this needs the USB cable.\nUse Quick fine-tune or Centre from flicks."))
            return
        try:
            if self._stage in ("idle", "done"):
                self._again = None
                self.note.show()
                self._stage = "measure_before"
                self.go.setEnabled(False)
                hide_fade(self.keep)
                hide_fade(self.undo)
                self.badge.setText("")
                self.badge.setStyleSheet("")
                self._clear_result()
                self.step.setText(tr("Thumbs off. Measuring the centre…"))
                self.hub.begin_recording()
                self._timer.start(MEASURE_MS)
            elif self._stage == "corners":
                # don't sample yet: wait until both sticks are back in the middle and holding still
                self._stage = "settling"
                self.go.setEnabled(False)
                self._settle_t0 = time.monotonic()
                self.step.setText(tr("Let go. Sampling when they're still…"))
                self._settle.start(50)
        except DeviceError as exc:
            self._fail(str(exc))

    def _settled(self) -> bool:
        vals = list(self._recent)
        if len(vals) < SETTLE_REPORTS:
            return False
        for axis in range(4):
            col = [v[axis] for v in vals]
            if max(col) - min(col) > SETTLE_SPAN or abs(sum(col) / len(col) - 128) > SETTLE_NEAR:
                return False
        return True

    def _check_settled(self) -> None:
        if not self._settled():
            if time.monotonic() - self._settle_t0 > SETTLE_TIMEOUT_S:
                self.step.setText(tr("Let go of both sticks. Sampling once they are still."))
            return
        self._settle.stop()
        ds = self.hub.ds
        try:
            ds.calib_center_sample()
            self._index += 1
            if self._index < len(CENTER_STEPS):
                self._stage = "corners"
                self._show_corner()
            else:
                ds.calib_center_end()
                self._stage = "measure_after"
                self.step.setText(tr("Checking the new centre… thumbs off."))
                self.hub.begin_recording()
                self._timer.start(MEASURE_MS)
        except (DeviceError, AttributeError) as exc:
            self._fail(str(exc))

    def _watch_flick(self) -> None:
        """Each stick on its own: has it been flicked far enough, towards the named corner, and let go?"""
        if self._stage != "corners":
            self._watch.stop()
            return
        vals = list(self._recent)[-25:]
        if not vals:
            return
        corner = CENTER_STEPS[self._index]
        for side, (ix, iy) in (("left", (0, 1)), ("right", (2, 3))):
            for v in vals:
                x, y = (v[ix] - 128) / 127.5, (v[iy] - 128) / 127.5
                if x * x + y * y > self._peak[side][0]:
                    self._peak[side] = (x * x + y * y, x, y)
        status = {side: flick_status(self._peak[side], corner) for side in ("left", "right")}
        self._wrong_said -= {side for side, st in status.items() if st != "waiting"}  # it moved again: said enough
        self._flicked = any(st != "waiting" for st in status.values())
        self.result.setText(flick_line(status))
        if not self._settled():
            return
        wrong = [side for side, st in status.items() if st not in ("waiting", "ok")]
        if wrong:  # let go after a flick the wrong way: say where it went, and let that stick try again
            self.step.setText(wrong_flick_text({s: direction_name(self._peak[s][1], self._peak[s][2]) for s in wrong},
                                               corner))
            for side in wrong:
                self._peak[side] = (0.0, 0.0, 0.0)
            self._wrong_said |= set(wrong)  # keep that message up until the stick moves again
            return
        if all(st == "ok" for st in status.values()):
            self._watch.stop()
            self._flicked = False
            self.advance()  # same path as pressing "Sample now"
        elif any(st == "ok" for st in status.values()):  # one done, the other not moved yet
            missing = next(side for side, st in status.items() if st != "ok")
            if missing in self._wrong_said:
                return
            self.step.setText(tr("Now the {side} stick too: flick it to the {corner} and let go.",
                                 side=side_word(missing), corner=corner_name(corner)))

    def _show_corner(self) -> None:
        corner = CENTER_STEPS[self._index]
        num = f"{self._index + 1} / {len(CENTER_STEPS)}"
        self.step.setText(tr("Flick both sticks to the {corner} and let go.   {num}", corner=corner_name(corner),
                             num=num))
        self._flicked = False
        self._peak = {"left": (0.0, 0.0, 0.0), "right": (0.0, 0.0, 0.0)}  # (reach², x, y) furthest point per stick
        self._wrong_said: set[str] = set()
        self.result.setText(flick_line({"left": "waiting", "right": "waiting"}))
        self._watch.start(50)
        self.go.setText(tr("Sample now"))
        self.go.setObjectName("secondary")  # a fallback: it samples by itself after the flick
        self.go.setEnabled(True)

    def _measured(self) -> None:
        if self._stage not in ("measure_before", "measure_after"):  # a stale timer after a stop/disconnect
            self.hub.end_recording()
            return
        samples = self.hub.end_recording()
        if not samples:
            self._fail(tr("No data from the controller."))
            return
        left = analyse_rest([(s.left_x, s.left_y) for s in samples])
        right = analyse_rest([(s.right_x, s.right_y) for s in samples])
        if self._stage == "measure_before":
            self._before = (left, right)
            try:
                self.hub.ds.calib_center_begin()
            except (DeviceError, AttributeError) as exc:
                self._fail(str(exc))
                return
            self._stage = "corners"
            self._index = 0
            self._show_corner()
            return
        # after
        bl, br = self._before
        self._stage = "done"
        self.go.setText(tr("Again"))
        self.go.setObjectName("secondary")
        self.go.setEnabled(True)
        improved = left.offset_pct <= CENTRED_OK_PCT and right.offset_pct <= CENTRED_OK_PCT
        off_left, off_right = left.offset_pct > CENTRED_OK_PCT, right.offset_pct > CENTRED_OK_PCT
        if improved:
            not_yet = tr("Both sticks centred. Keep it?")
        elif off_left and off_right:
            not_yet = tr("Not centred yet: left {left:.1f}% off and right {right:.1f}% off. Try again.",
                         left=left.offset_pct, right=right.offset_pct)
        elif off_left:
            not_yet = tr("Not centred yet: left {pct:.1f}% off. Try again.", pct=left.offset_pct)
        else:
            not_yet = tr("Not centred yet: right {pct:.1f}% off. Try again.", pct=right.offset_pct)
        self.step.setText(not_yet)

        def line(name, b, a):
            return tr("{name}   {before:.1f}% off → now {after:.1f}%", name=name, before=b.offset_pct,
                      after=a.offset_pct)

        self._log_before = {"left": round(bl.offset_pct, 1), "right": round(br.offset_pct, 1)}
        self._log_after = {"left": round(left.offset_pct, 1), "right": round(right.offset_pct, 1)}
        self.result.setText(
            f"{line(tr('Left stick'), bl, left)}\n{line(tr('Right stick'), br, right)}\n"
            ""
        )
        clear_badge(self.badge)  # the step line and the footnote say it all (UX explore #7)
        show_fade(self.keep)
        show_fade(self.undo)

    # ------------------------------------------------------------------------------------ fine centre
    def start_fine(self) -> None:
        ds = self.hub.ds
        if ds is None:
            self.step.setText(tr("Connect the controller first."))
            return
        self._again = self.start_fine
        self.go.setEnabled(False)
        self.fine.setEnabled(False)
        hide_fade(self.keep)
        hide_fade(self.undo)
        clear_badge(self.badge)
        self._clear_result()
        self._fine.start()

    def start_landing(self) -> None:
        ds = self.hub.ds
        if ds is None:
            self.step.setText(tr("Connect the controller first."))
            return
        self._again = self.start_landing
        self.go.setEnabled(False)
        self.fine.setEnabled(False)
        hide_fade(self.keep)
        hide_fade(self.undo)
        clear_badge(self.badge)
        self._clear_result()
        self.step.setToolTip(tr("It doesn't have to be exact: about two-thirds out is enough, any direction."))
        self._landing.start()

    def _landing_done(self, ok: bool, before: dict, after: dict, original: dict) -> None:
        self._fine_done(ok, before, after, original)
        if before:
            self.step.setText(tr("Both sticks now land at the centre after a flick. Keep it?") if ok else
                              tr("Closer, not exact. Keep it if it's better."))
            self.step.setToolTip("" if ok else tr("The stick lands somewhere different each time, usually spring "
                                                  "wear. A small deadzone in games hides the rest."))

    def _fine_done(self, ok: bool, before: dict, after: dict, original: dict) -> None:
        self.go.setEnabled(True)
        self.go.setText(tr("Again"))
        self.go.setObjectName("secondary")
        self.fine.setEnabled(True)
        if not before:
            return

        def pct(r, side):
            p = "L" if side == "left" else "R"
            return ((r[p + "X"] - 128) ** 2 + (r[p + "Y"] - 128) ** 2) ** 0.5 / 127.5 * 100

        self._log_before = {s: round(pct(before, s), 1) for s in ("left", "right")}
        self._log_after = {s: round(pct(after, s), 1) for s in ("left", "right")}
        # plain words on the main line, the raw stick counts in the tooltip (UX audit P2-13)
        self.result.setText(
            tr("{name}   {before:.1f}% off → now {after:.1f}%", name=tr("Left stick"),
               before=self._log_before["left"], after=self._log_after["left"]) + "\n"
            + tr("{name}   {before:.1f}% off → now {after:.1f}%", name=tr("Right stick"),
                 before=self._log_before["right"], after=self._log_after["right"]))
        self.result.setToolTip(tr(
            "Stick centre readings (128 is exact). Left {lx0:.0f}/{ly0:.0f} → {lx1:.0f}/{ly1:.0f}, "
            "right {rx0:.0f}/{ry0:.0f} → {rx1:.0f}/{ry1:.0f}.",
            lx0=before["LX"], ly0=before["LY"], lx1=after["LX"], ly1=after["LY"],
            rx0=before["RX"], ry0=before["RY"], rx1=after["RX"], ry1=after["RY"]))
        self.step.setText(tr("Both sticks rest at the centre. Keep it?") if ok else
                          tr("Closer, not exact. Thumbs off and run it again."))
        clear_badge(self.badge)
        show_fade(self.keep)
        show_fade(self.undo)

    # ------------------------------------------------------------------------------------ restore
    def start_restore(self, snapshot: dict) -> None:
        """Write an earlier snapshot of the calibration values back (temporary), check the centre, then Keep/Undo."""
        ds = self.hub.ds
        if ds is None:
            self.step.setText(tr("Connect the controller first."))
            return
        try:
            current = ds.read_calibration_values()
            if current and self.hub.info:  # so this restore can itself be undone later
                calibration_values.remember(self.hub.info.mac, current, "before a restore")
            ds.write_calibration_values(snapshot["values"])
        except (DeviceError, ValueError, KeyError) as exc:
            self._fail(str(exc))
            return
        self._stage = "restore"
        self.go.setEnabled(False)
        hide_fade(self.keep)
        hide_fade(self.undo)
        clear_badge(self.badge)
        self._clear_result()
        self.step.setText(tr("Restored. Thumbs off, checking the centre…"))
        QTimer.singleShot(600, self._restore_measure)

    def _restore_measure(self) -> None:
        if self._stage != "restore":
            return  # unplugged meanwhile
        self.hub.begin_recording()
        QTimer.singleShot(MEASURE_MS, self._restore_measured)

    def _restore_measured(self) -> None:
        if self._stage != "restore":
            return
        samples = self.hub.end_recording()
        self._stage = "done"
        self.go.setEnabled(True)
        if not samples:
            self._fail(tr("no data from the controller"))
            return
        left = analyse_rest([(s.left_x, s.left_y) for s in samples])
        right = analyse_rest([(s.right_x, s.right_y) for s in samples])
        ok = left.offset_pct <= CENTRED_OK_PCT and right.offset_pct <= CENTRED_OK_PCT
        self._log_before = {}
        self._log_after = {"left": round(left.offset_pct, 1), "right": round(right.offset_pct, 1)}
        self.result.setText(tr("Left stick   {pct:.1f}% off", pct=left.offset_pct) + "\n"
                            + tr("Right stick   {pct:.1f}% off", pct=right.offset_pct))
        self.step.setText(tr("The earlier calibration is back. Keep it?") if ok else
                          tr("The earlier calibration is back, but off centre. Keep it or undo."))
        clear_badge(self.badge)
        show_fade(self.keep)
        show_fade(self.undo)

    def _back_after_undo(self, _info) -> None:
        if not self._undoing:
            return
        self._undoing = False
        self.hub.connected.disconnect(self._back_after_undo)
        if hasattr(self, "_not_back"):
            self._not_back.stop()
        self.step.setText(tr("Back to the saved calibration. Nothing was changed."))
        QTimer.singleShot(4000, self.close_quietly)  # said it; then the card goes (no bare "Start" left behind)

    def _still_not_back(self) -> None:
        if self._undoing:
            self.step.setText(NOT_BACK_TEXT)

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
            self._clear_result()
            self.step.setText(tr("Restarted: the temporary calibration is gone. Nothing was changed."))
            return
        if self._stage in ("idle", "done"):
            return
        for t in [x for x in (getattr(self, n, None) for n in ("_timer", "timer", "_settle", "_watch"))
                  if x is not None]:
            t.stop()
        self.hub.end_recording()
        self._fail(tr("the controller disconnected"))

    def _fail(self, message: str) -> None:
        self._stage = "idle"
        self.go.setText(tr("Start"))
        self.go.setObjectName("")
        self.go.setEnabled(True)
        self.step.setText(tr("Stopped: {message}. Nothing was changed.", message=message))

    # ---------------------------------------------------------------------------------------- outcomes
    def make_permanent(self) -> None:
        ds = self.hub.ds
        if ds is None:
            return
        if not ask(self, tr("Keep this centre permanently?"),
                   tr("It is written into the controller's memory, so PS5, PC and Steam all use it.\n"
                      "Leave the USB cable in for a few seconds. The app then restarts the controller to check "
                      "the save. You can always calibrate again later."),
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
        self._persisting = True
        self.note.hide()  # saved: from here it is no longer temporary
        self.go.setEnabled(False)  # "Again" mid-verification would corrupt the measurement
        self._log_permanent()
        self._check = PersistCheck(self.hub, "centre")
        self._check.status.connect(self.step.setText)
        self._check.finished.connect(self._persist_done)
        self._check.start()

    def _log_permanent(self) -> None:
        if self.hub.info:
            calibration_log.append_quietly(self.hub.info.mac, calibration_log.CalibrationEntry(
                kind="centre", before=getattr(self, "_log_before", {}), after=getattr(self, "_log_after", {}),
                permanent=True))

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
        if ok:  # a kept, verified calibration resolves the drift issues; new evidence after it reopens them
            from ...health import issues

            for side in ("left", "right"):
                issues.report_pass(self.hub, f"stick:{side}:drift", "calibration",
                                   mark("Centre recalibrated and kept (verified after a restart)"))

    def revert(self) -> None:
        ds = self.hub.ds
        if ds is None:
            return
        bluetooth = ds.transport is Transport.BLUETOOTH
        ds.reboot()  # the controller drops off USB and comes back with its saved calibration
        self.step.setText(tr("Restarting the controller…"))
        if not hasattr(self, "_not_back"):
            self._not_back = QTimer(self)
            self._not_back.setSingleShot(True)
            self._not_back.timeout.connect(self._still_not_back)
        if bluetooth:
            self._not_back.start(NOT_BACK_MS)
        self._clear_result()  # those numbers were the undone calibration: never leave them on screen
        clear_badge(self.badge)
        if not self._undoing:  # pressed twice before the controller is back: still one handler
            self._undoing = True
            self.hub.connected.connect(self._back_after_undo)
        hide_fade(self.keep)
        hide_fade(self.undo)
        self._stage = "idle"
        self.go.setText(tr("Start"))
        self.go.setObjectName("")


# ------------------------------------------------------------------------------------------------ corner flicks
def direction_name(x: float, y: float) -> str:
    """Where a stick went, in words: 'to the top-right', 'up', 'to the left'… (y grows downwards)."""
    ang = (math.degrees(math.atan2(-y, x)) + 360) % 360
    return tr(DIRECTIONS[int((ang + 22.5) // 45) % 8][0])


def _short_direction(phrase: str) -> str:
    """'to the bottom-right' → 'bottom-right', in the language shown ('down' stays 'down')."""
    return {tr(full): tr(short) for full, short in DIRECTIONS}.get(phrase, phrase)


def wrong_flick_text(went: dict[str, str], corner: str) -> str:
    """Say where each wrong stick went; both sticks are named when both went wrong (UX explore #23)."""
    where_to = corner_name(corner)
    if len(went) == 2:
        if went["left"] == went["right"]:
            return tr("Both sticks went {where}. Flick them to the {corner} and let go.", where=went["left"],
                      corner=where_to)
        return tr("Left went {left}, right went {right}. Flick both to the {corner}.",
                  left=_short_direction(went["left"]), right=_short_direction(went["right"]), corner=where_to)
    (side, where), = went.items()
    return tr("The {side} stick went {where}. Flick it to the {corner} and let go.", side=side_word(side),
              where=where, corner=where_to)


def flick_status(peak: tuple[float, float, float], corner: str) -> str:
    """'waiting' (not pushed far yet) · 'ok' (far enough, towards the corner) · 'wrong' (far enough, elsewhere)."""
    reach2, x, y = peak
    if reach2 < FLICK_REACH ** 2:
        return "waiting"
    cx, cy = CORNER_VECTORS[corner]
    cos = (x * cx + y * cy) / (math.sqrt(reach2) * math.sqrt(2))
    return "ok" if cos >= math.cos(math.radians(CORNER_TOLERANCE_DEG)) else "wrong"


def flick_line(status: dict[str, str]) -> str:
    words = {"waiting": "…", "ok": tr("✓ done"), "wrong": tr("try again")}
    return tr("Left {left}   ·   Right {right}", left=words[status["left"]], right=words[status["right"]])
