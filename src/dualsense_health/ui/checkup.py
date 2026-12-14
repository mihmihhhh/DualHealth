"""Runs the Checkup (diagnostics/checkup.py) step by step without blocking the window. Each step starts by itself and
ends by itself (hands-on steps finish as soon as they've seen enough, or time out); Skip and Stop are always
possible. The controller's outputs (rumble, trigger effects) are always put back. The result is saved to History."""

from __future__ import annotations

import math
import time

from PySide6.QtCore import QObject, QTimer, Signal

from ..diagnostics import cause as cz
from ..diagnostics import checkup as cu
from ..diagnostics.actuators import analyse_actuator
from ..diagnostics.sticks import analyse_circularity, analyse_rest
from ..diagnostics.trigger_motor import ZONES, MotorStep, analyse_motor, reached
from ..diagnostics.triggers import analyse_trigger
from ..i18n import tr
from ..protocol import trigger_effects as te
from .cue_flow import CueFlow
from .internal_check import InternalCheckRunner

RUMBLE = 200
RUMBLE_S = 0.9
MOTOR_STEP_TIMEOUT_S = 0.6
STICKS_TIMEOUT_S = 15.0
BUTTONS_TIMEOUT_S = 35.0
TRIGGERS_TIMEOUT_S = 12.0
COVERAGE_DONE = 95.0


class CheckupRunner(QObject):
    step = Signal(int, str, str)  # index, title, instruction
    progress = Signal(str)  # live line under the instruction (what's left)
    finished = Signal(object)  # checkup.Result
    failed = Signal(str)

    def __init__(self, hub) -> None:
        super().__init__(hub)
        self.hub = hub
        self.running = False
        self.index = -1
        self._internal = InternalCheckRunner(hub)
        self._internal.finished.connect(self._internals_done)
        self._internal.failed.connect(self._fail)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._cue = CueFlow(hub, "checkup")  # optional light-bar guidance; never during its internal check
        hub.add_listener(self._feed)
        hub.disconnected.connect(
            lambda _r: self._fail(tr("Stopped: the controller disconnected. Nothing was changed.")))

    # ------------------------------------------------------------------------------------------ control
    def start(self) -> None:
        if self.running:
            return
        if self.hub.ds is None or self.hub.info is None:
            self.failed.emit(tr("Connect the controller first."))
            return
        self.running = True
        self.items: list[cu.Item] = []
        self._saved_output = self.hub.output
        self._begin(0)

    def stop(self) -> None:
        if self.running:
            self._fail(tr("Checkup stopped. Nothing was changed."))

    def skip(self) -> None:
        """Skip the current hands-on step: its items become 'not checked'."""
        if self.running and cu.STEPS[self.index][3]:
            self._finish_step(skipped=True)

    def _begin(self, index: int) -> None:
        self.index = index
        key, title, text, _hands = cu.STEPS[index]
        self._t0 = time.monotonic()
        self._buf: list = []
        # set the step up completely before announcing it (a listener may skip it straight away)
        if key == "vibration":
            self._vib_stage, self._vib = "left", {"left": [], "right": []}
        elif key == "motors":
            self._zone_idx, self._motor_steps = 0, {"l2": [], "r2": []}
        elif key == "sticks":
            self._points = {"left": [], "right": []}
        elif key == "buttons":
            self._pressed: set[str] = set()
        elif key == "triggers":
            self._trig = {"l2": [], "r2": []}
            self._trig_full = {"l2": False, "r2": False}
        self._phase = key
        self.step.emit(index, title, text)
        if self._phase != key or not self.running:
            return  # skipped or stopped by a listener
        self._cue_for(key)
        if key == "internals":
            self._internal.start()
            return
        if key == "vibration":
            self._rumble(RUMBLE, 0)
        elif key == "motors":
            self._begin_zone()
        self._timer.start(10 if key == "motors" else 50)

    def _cue_for(self, key: str) -> None:
        """The light follows the steps: nothing during the internal check (owner's rule); white then red for the
        hands-off steps (vibration, trigger motors); white (pick it up) then blue for the hands-on ones."""
        if key == "internals":
            self._cue.end()
        elif key == "vibration":
            self._cue.begin("ready", then="stop")
        elif key == "motors":
            self._cue.show("stop")
        elif key == "sticks":
            self._cue.show("ready", then="go", after_ms=1500)  # "Pick it up", then circle
        else:  # buttons, triggers
            self._cue.show("go")

    def end_cue(self) -> None:
        """The page is left: the light goes back (the checkup itself carries on, as before)."""
        self._cue.end()

    # ------------------------------------------------------------------------------------------ data (reader thread)
    def _feed(self, s, _t) -> None:
        if not self.running:
            return
        phase = getattr(self, "_phase", "")
        if phase == "vibration":
            cal = self.hub.info.calibration if self.hub.info else None
            if cal is not None and self._vib_stage in self._vib:
                self._vib[self._vib_stage].append(cal.accel_g(s.accel_raw))
        elif phase == "sticks":
            self._points["left"].append((s.left_x, s.left_y))
            self._points["right"].append((s.right_x, s.right_y))
        elif phase == "buttons":
            down = s.buttons.pressed()
            if down:
                self._pressed.update(down)
        elif phase == "triggers":
            self._trig["l2"].append((s.l2, s.buttons.l2))
            self._trig["r2"].append((s.r2, s.buttons.r2))

    # ------------------------------------------------------------------------------------------ steps
    def _internals_done(self, report) -> None:
        if not self.running:
            return
        rest = self._internal._rest
        self._rest = rest
        problems = [c for c in report.checks if c.verdict in ("watch", "bad")]
        detail = problems[0].detail if problems else ""
        diags = sorted(report.diagnoses, key=lambda d: cz._RANK[d.cause], reverse=True)
        self.items.append(cu.Item("internals", tr("Internals"), report.verdict,
                                  report.summary, detail).with_diagnosis(diags[0]))
        gyro = [math.sqrt(sum(v * v for v in r.gyro_dps)) for r in rest]
        for i, side in enumerate(("Left", "Right")):
            name = tr("Left stick drift") if i == 0 else tr("Right stick drift")
            stick = tr("Left stick") if i == 0 else tr("Right stick")
            pts = [(r.sticks[2 * i], r.sticks[2 * i + 1]) for r in rest]
            if not pts:
                continue
            res = analyse_rest(pts, gyro)
            verdict = "info" if res.touched else res.verdict.value
            text = (tr("moved during the check") if res.touched else
                    tr("centred") if res.direction == "centred"
                    else tr("{pct:.1f}% off centre", pct=float(res.offset_pct)))
            self.items.append(cu.Item("drift", name, verdict, text,
                                      "" if verdict == "good" else res.summary(stick))
                              .with_diagnosis(cz.for_rest(side, res)))
        self._begin(1)

    def _rumble(self, left: int, right: int) -> None:
        """Starts soft: half strength, full 120 ms later, so the controller never jolts in the hand (UX audit P2-19).
        Stopping is immediate; a pending full-strength step is dropped if the step moved on."""
        from PySide6.QtCore import QTimer

        self._rumble_target = (left, right)
        if left or right:
            self.hub.send(self.hub.output.with_(rumble_left=left // 2, rumble_right=right // 2))
            QTimer.singleShot(120, lambda t=(left, right): self._rumble_full(t))
        else:
            self.hub.send(self.hub.output.with_(rumble_left=0, rumble_right=0))

    def _rumble_full(self, target: tuple[int, int]) -> None:
        if self.running and getattr(self, "_rumble_target", None) == target:
            self.hub.send(self.hub.output.with_(rumble_left=target[0], rumble_right=target[1]))

    def _begin_zone(self) -> None:
        eff = te.feedback(ZONES[self._zone_idx], 6)
        self.hub.send(self.hub.output.with_(left_trigger=eff, right_trigger=eff))
        self._zone_t0 = time.monotonic()
        self._settled = {"l2": None, "r2": None}

    def _tick(self) -> None:
        if not self.running:
            self._timer.stop()
            return
        elapsed = time.monotonic() - self._t0
        phase = self._phase
        if phase == "vibration":
            if self._vib_stage == "left" and elapsed >= RUMBLE_S:
                self._rumble(0, 0)
                self._vib_stage, self._gap_until = "gap", elapsed + 0.3
            elif self._vib_stage == "gap" and elapsed >= self._gap_until:
                self._vib_stage = "right"
                self._rumble(0, RUMBLE)
                self._right_t0 = elapsed
            elif self._vib_stage == "right" and elapsed - self._right_t0 >= RUMBLE_S:
                self._rumble(0, 0)
                self._finish_step()
        elif phase == "motors":
            self._motor_tick()
        elif phase == "sticks":
            cov = {s: analyse_circularity(self._points[s][-3000:]).coverage_pct for s in ("left", "right")}
            left = [s for s, c in cov.items() if c < COVERAGE_DONE]
            if not left:
                self.progress.emit(tr("Done."))
            elif len(left) == 2:
                self.progress.emit(tr("Keep circling: left and right sticks"))
            else:
                self.progress.emit(tr("Keep circling: left stick") if left[0] == "left"
                                   else tr("Keep circling: right stick"))
            if not left or elapsed >= STICKS_TIMEOUT_S:
                self._finish_step()
        elif phase == "buttons":
            missing = cu.missing_buttons(self._pressed)
            names = ", ".join(cu.BUTTON_NAMES[b] for b in missing[:4]) + (" …" if len(missing) > 4 else "")
            self.progress.emit(tr("{n} left: {names}", n=len(missing), names=names) if missing
                               else tr("All buttons respond."))
            if not missing or elapsed >= BUTTONS_TIMEOUT_S:
                self._finish_step()
        elif phase == "triggers":
            for side in ("l2", "r2"):
                vals = self._trig[side]
                if vals and max(v for v, _ in vals) >= 250:
                    self._trig_full[side] = True
            released = all(self._trig_full.values()) and all(v[-1][0] <= 2 for v in self._trig.values() if v)
            todo = [s.upper() for s, full in self._trig_full.items() if not full]
            if not todo:
                self.progress.emit(tr("Now let go."))
            elif len(todo) == 2:
                self.progress.emit(tr("All the way down: L2 and R2"))
            else:
                self.progress.emit(tr("All the way down: {name}", name=todo[0]))
            if released or elapsed >= TRIGGERS_TIMEOUT_S:
                self._finish_step()

    def _motor_tick(self) -> None:
        s = self.hub.latest()
        zone = ZONES[self._zone_idx]
        el = time.monotonic() - self._zone_t0
        if s is not None:
            for side, fb in (("l2", s.left_trigger_fb), ("r2", s.right_trigger_fb)):
                if self._settled[side] is None and fb.effect == 1 and reached(zone, fb.stop):
                    self._settled[side] = el
        if not all(v is not None for v in self._settled.values()) and el < MOTOR_STEP_TIMEOUT_S:
            return
        for side, fb in (("l2", s.left_trigger_fb if s else None), ("r2", s.right_trigger_fb if s else None)):
            self._motor_steps[side].append(MotorStep(zone, fb.stop if fb else 9, self._settled[side]))
        self._zone_idx += 1
        if self._zone_idx < len(ZONES):
            self._begin_zone()
        else:
            self.hub.send(self.hub.output.with_(left_trigger=self._saved_output.left_trigger,
                                                right_trigger=self._saved_output.right_trigger))
            self._finish_step()

    def _finish_step(self, skipped: bool = False) -> None:
        self._timer.stop()
        phase, self._phase = self._phase, ""
        self.progress.emit("")
        if phase == "vibration":
            rest = [r.accel_g for r in self._rest[-225:]]
            for side in ("left", "right"):
                r = analyse_actuator(side.title(), rest, self._vib[side])
                name = tr("Left vibration motor") if side == "left" else tr("Right vibration motor")
                self.items.append(cu.Item("vibration", name, r.verdict.value,
                                          {"good": tr("works"), "watch": tr("weak"),
                                           "bad": tr("not moving")}[r.verdict.value],
                                          "" if r.verdict.value == "good" else r.summary())
                                  .with_diagnosis(cz.for_actuator(r)))
        elif phase == "motors":
            for side in ("l2", "r2"):
                r = analyse_motor(side.upper(), self._motor_steps[side])
                name = tr("L2 trigger motor") if side == "l2" else tr("R2 trigger motor")
                self.items.append(cu.Item("motor", name, r.verdict.value,
                                          tr("reached {n} of {m} positions", n=r.reached, m=len(r.steps)),
                                          "" if r.verdict.value == "good" else r.summary())
                                  .with_diagnosis(cz.for_motor(r)))
        elif phase == "sticks":
            for side in ("left", "right"):
                r = analyse_circularity(self._points[side])
                name = tr("Left stick range") if side == "left" else tr("Right stick range")
                if skipped or r.coverage_pct < 90:
                    self.items.append(cu.Item("range", name, "info", tr("not finished")))
                else:
                    self.items.append(cu.Item("range", name, r.verdict.value,
                                              tr("weakest reach {pct:.0f}%", pct=float(r.min_radius * 100)),
                                              "" if r.verdict.value == "good" else
                                              tr("The stick doesn't reach its full edge everywhere. Sticks → Fix → "
                                                 "Recalibrate range can restore it."))
                                      .with_diagnosis(cz.for_range(side.title(), r)))
        elif phase == "buttons":
            self.items.append(cu.buttons_item(self._pressed, skipped))
        elif phase == "triggers":
            for side in ("l2", "r2"):
                vals = self._trig[side]
                name = tr("L2 range") if side == "l2" else tr("R2 range")
                if skipped or not vals or max(v for v, _ in vals) < 30:
                    self.items.append(cu.Item("triggers", name, "info", tr("not pressed")))
                    continue
                r = analyse_trigger(vals, side.upper())
                self.items.append(cu.Item("triggers", name, r.verdict.value,
                                          f"{r.min_value} → {r.max_value}",
                                          "" if r.verdict.value == "good" else r.summary())
                                  .with_diagnosis(cz.for_trigger(r)))
        if self.index + 1 < len(cu.STEPS):
            self._begin(self.index + 1)
        else:
            self._complete()

    def _complete(self) -> None:
        self.running = False
        self._cue.done()
        self.hub.send(self._saved_output)
        result = cu.Result(self.items)
        try:
            from ..storage.history import HistoryStore

            store = HistoryStore()
            try:
                store.add_event(self.hub.info.mac, time.time(), "checkup", result.to_dict())
            finally:
                store.close()
        except Exception:  # noqa: BLE001 - the result still shows even if it can't be saved
            pass
        from ..health import issues

        issues.report_found(self.hub, issues.from_checkup(result.to_dict()), "checkup")  # known issues (never raises)
        self.finished.emit(result)

    def _fail(self, message: str) -> None:
        self._cue.end()  # stopped, failed or disconnected: the light goes back at once
        if not self.running:
            return
        self.running = False
        self._phase = ""
        self._timer.stop()
        self._internal.stop()  # puts the microphone back if it was mid-echo
        if self.hub.ds is not None:
            self.hub.send(self._saved_output.with_(rumble_left=0, rumble_right=0))
        self.failed.emit(message)
