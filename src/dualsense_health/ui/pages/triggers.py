from __future__ import annotations

import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QSizePolicy,
    QSlider,
    QStackedLayout,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ... import i18n
from ...diagnostics import cause as cz
from ...diagnostics.trigger_motor import ZONES, MotorStep, analyse_motor, reached
from ...diagnostics.triggers import analyse_trigger
from ...i18n import mark, store, tr
from ...protocol import trigger_effects as te
from ...protocol.input_report import ControllerState
from ..cue_flow import CueFlow
from ..cue_menu import CueMenu
from ..design import Pill, fade_in
from ..hub import ControllerHub
from ..widgets.glyphs import TriggerGlyph
from .common import actions_bar, flat_combo, label, menu_pill, status_slot, verdict_badge, why
from .haptics import RESULT_WORDS, StatusFlash

EFFECT_NAMES = {0: mark("none"), 1: mark("resistance"), 2: mark("gun trigger"), 3: mark("vibration")}
VERDICT_LABELS = RESULT_WORDS  # good · worth a look · needs attention, the same words on every page (P2-11)
IDLE_LINE = tr("Pick an effect, then press a trigger")
FX_SLOT_H = 124  # effect picker and custom editor share this height: picker row + note + ask, or mode row + 2 sliders
STEP_TIMEOUT_S = 0.6
TOUCH_LIMIT = 40  # trigger value above this during the hands-off motor check = a finger was on it: retest

# Custom editor: mode → list of (label, min, max, default)
# The mode names are ids (compared in build_custom) and shown through tr(); the slider names likewise.
CUSTOM = {
    mark("Resistance"): [(mark("Start point"), 0, 9, 3), (mark("Strength"), 1, 8, 5)],  # "zone" was jargon (UX #11)
    mark("Gun trigger"): [(mark("Start point"), 2, 7, 4), (mark("Break point"), 3, 8, 7), (mark("Strength"), 1, 8, 7)],
    mark("Vibration"): [(mark("Start point"), 0, 9, 2), (mark("Amplitude"), 1, 8, 5),
                        (mark("Frequency"), 1, 255, 30)],
    mark("Ramp (slope)"): [
        (mark("From point"), 0, 8, 0), (mark("To point"), 1, 9, 9), (mark("Start strength"), 1, 8, 1),
        (mark("End strength"), 1, 8, 8),
    ],
}
TARGETS = (mark("Both triggers"), mark("L2 only"), mark("R2 only"))  # ids; shown through tr()


def _fill(combo, ids) -> None:
    """Drop-down items: the English id is the item's data (code compares it), tr(id) is what is shown."""
    for i in ids:
        combo.addItem(tr(i), i)


def build_custom(mode: str, v: list[int]) -> bytes:
    if mode == "Resistance":
        return te.feedback(v[0], v[1])
    if mode == "Gun trigger":
        return te.weapon(v[0], max(v[1], v[0] + 1), v[2])
    if mode == "Vibration":
        return te.vibration(v[0], v[1], v[2])
    return te.slope_feedback(v[0], max(v[1], v[0] + 1), v[2], v[3])


def _plain_motor(r) -> str:
    """A non-good motor result in words; counts and milliseconds stay in the tooltip (UX audit P2-13)."""
    if r.reached == 0:
        return tr("{name} motor didn't move. It may be dead or disconnected, or another app is overriding the "
                  "triggers.", name=r.name)
    if r.reached < len(r.steps):
        return tr("{name} motor missed some positions. It may be weak or slipping. Check it again to confirm.",
                  name=r.name)
    return tr("{name} motor reached every position, but slowly. Keep an eye on it.", name=r.name)


class TriggersPage(QWidget):
    def __init__(self, hub: ControllerHub) -> None:
        super().__init__()
        self.hub = hub
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 22, 0, 10)  # air under the health note (#30), no reserved top line (#5)
        lay.setSpacing(8)

        # hero: two triggers, a big light number each
        self.status = label("", "instruction")
        row = QHBoxLayout()
        row.setSpacing(120)
        row.addStretch(1)
        self.ui = {}
        for side in i18n.visual(("l2", "r2")):
            col = QVBoxLayout()
            col.setSpacing(4)
            eyebrow = label(side.upper(), "eyebrow")
            glyph = TriggerGlyph(side)
            glyph.setMinimumSize(80, 64)  # scales with the window, like the stick dials
            glyph.setMaximumSize(360, 420)
            glyph.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            value = label("0", "big")
            value.setStyleSheet("font-size: 40px; font-weight: 200;")
            bar = QProgressBar()
            bar.setRange(0, 255)
            bar.hide()
            digital = QLabel("")
            digital.hide()
            motor = label("", "faint")
            verdict, mverdict = QLabel(""), QLabel("")
            detail, mdetail = QLabel(""), QLabel("")
            detail.hide()
            mdetail.hide()
            col.addWidget(glyph, 1)
            for w in (value, eyebrow):
                col.addWidget(w)
            col.addWidget(motor)
            chips = QHBoxLayout()
            chips.setContentsMargins(0, 0, 0, 0)
            chips.setSpacing(8)
            chips.addStretch(1)
            chips.addWidget(verdict)
            chips.addWidget(mverdict)
            chips.addStretch(1)
            chips_slot = QWidget()  # reserved from the start: "Range · good" appearing moves nothing (UX explore #11)
            chips_slot.setLayout(chips)
            chips_slot.setFixedHeight(32)
            col.addSpacing(4)
            col.addWidget(chips_slot)
            holder = QWidget()  # no wider than the trigger, so L2 and R2 stay a pair on wide windows
            holder.setLayout(col)
            holder.setMaximumWidth(340)
            holder.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            row.addWidget(holder, 3)
            self.ui[side] = {"bar": bar, "value": value, "digital": digital, "motor": motor, "verdict": verdict,
                             "detail": detail, "mverdict": mverdict, "mdetail": mdetail, "glyph": glyph}
        row.addStretch(1)
        lay.addLayout(row, 1)  # the hero takes all the room the other rows leave
        # ONE instruction line under the hero, the same place on every page (UX explore #5/#9)
        slot, idle = status_slot(self.status, IDLE_LINE)
        self.flash = StatusFlash(self.status, idle=idle)
        lay.addWidget(slot)

        # The effect picker and the custom editor share ONE reserved slot: opening the editor swaps the picker out
        # instead of squeezing the hero, and its slider rows are fully visible above the bottom fade (UX audit
        # P2-6b). Everything in the slot appears by opacity only.
        self.fx_stack = QStackedWidget()
        self.fx_stack.setFixedHeight(FX_SLOT_H)  # tall enough for the 2-row editor: the hero never shifts
        picker = QWidget()
        pv = QVBoxLayout(picker)
        pv.setContentsMargins(0, 0, 0, 0)
        pv.setSpacing(6)
        fx = QHBoxLayout()
        fx.setSpacing(10)
        fx.addStretch(1)
        self.preset = flat_combo(QComboBox())
        _fill(self.preset, te.PRESETS)
        self.preset.setMinimumWidth(190)
        self.target = flat_combo(QComboBox())
        _fill(self.target, TARGETS)
        fx_label = label(tr("EFFECT"), "eyebrow")
        fx.addWidget(fx_label)
        fx.addSpacing(6)
        fx.addWidget(self.preset)
        fx.addWidget(self.target)
        fx.addStretch(1)
        pv.addLayout(fx)
        self.preset_desc = label(tr(te.PRESETS["Off"][0]), "faint")
        pv.addWidget(self.preset_desc)
        self.applied = QLabel("")  # kept for tools/tests; the dropdowns show what's active
        self.applied.hide()

        # "Did you feel it?" appears after an effect is applied; its answer takes the same slot (one line, no jump)
        self.felt_slot = QWidget()
        self.felt_slot.setFixedHeight(30)
        fl = QStackedLayout(self.felt_slot)
        fl.setStackingMode(QStackedLayout.StackingMode.StackAll)  # question and answer overlay in the same row
        fl.setContentsMargins(0, 0, 0, 0)
        self.felt_box = QWidget()
        felt_row = QHBoxLayout(self.felt_box)
        felt_row.setContentsMargins(0, 0, 0, 0)
        felt_row.addStretch(1)
        felt_row.addWidget(label(tr("Feel it?"), "muted"))
        self._applied_name = ""  # the English effect name behind `applied`, for the "Feel it?" answer
        self.felt: list[tuple[str, str]] = []  # (effect name, answer), saved to History in Phase 4
        # safe / negative answer on the left, secondary; the positive one on the right, primary: same as every other
        # pair in the app (UX audit P3-6b)
        for answer, shown in (("No", mark("No")), ("Weak", mark("Weak")), ("Yes", mark("Yes"))):
            b = Pill(tr(shown))
            if answer != "Yes":
                b.setObjectName("secondary")
            b.clicked.connect(lambda _c=False, a=answer: self.record_felt(a))
            felt_row.addWidget(b)
        felt_row.addStretch(1)
        self.felt_box.hide()
        fl.addWidget(self.felt_box)
        self.felt_result = label("", "faint")
        fl.addWidget(self.felt_result)
        pv.addWidget(self.felt_slot)
        self.fx_stack.addWidget(picker)

        # custom effect: compact, two columns of sliders
        self.custom_box = QWidget()
        cb = QVBoxLayout(self.custom_box)
        cb.setContentsMargins(0, 0, 0, 0)
        cb.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(10)
        top.addStretch(1)
        self.mode = flat_combo(QComboBox())
        _fill(self.mode, CUSTOM)
        back = Pill(tr("Back"))
        back.setObjectName("secondary")
        apply_custom = Pill(tr("Apply"))
        top.addWidget(self.mode)
        top.addWidget(back)
        top.addWidget(apply_custom)
        top.addStretch(1)
        cb.addLayout(top)
        self.sliders_box = QGridLayout()
        self.sliders_box.setHorizontalSpacing(12)
        self.sliders_box.setVerticalSpacing(4)
        holder = QHBoxLayout()
        holder.addStretch(1)
        holder.addLayout(self.sliders_box)
        holder.addStretch(1)
        cb.addLayout(holder)
        self.fx_stack.addWidget(self.custom_box)
        lay.addWidget(self.fx_stack)
        self.sliders: list[tuple[QSlider, QLabel, str]] = []

        self.motor_btn = Pill(tr("Check motors"))
        self.motor_btn.setToolTip(tr("Runs by itself: hands off the triggers."))
        self.range_btn = Pill(tr("Check range"))
        self.range_btn.setObjectName("secondary")
        self.more = menu_pill(tr("More"), [(tr("Custom effect…"), self.toggle_custom),
                                           (tr("Turn effects off"), lambda: self._set_preset("Off"))], kind="ghost")
        self.cue_menu = CueMenu(hub, self.more.menu_, self.more)  # the light-cue choice ends the More list
        self.actions = actions_bar(self.more, self.range_btn, self.motor_btn)

        self.range_btn.clicked.connect(self.toggle_range)
        self.motor_btn.clicked.connect(self.start_motor_test)
        self.preset.currentTextChanged.connect(lambda _t: self._on_preset(self.preset.currentData()))
        self.target.currentTextChanged.connect(lambda _t: self._on_preset(self.preset.currentData()))
        self.mode.currentTextChanged.connect(lambda _t: self.build_sliders(self.mode.currentData()))
        apply_custom.clicked.connect(self.apply_custom)
        back.clicked.connect(self.toggle_custom)
        hub.state.connect(self.on_state)
        hub.connected.connect(self._on_connected)
        hub.disconnected.connect(self._on_disconnected)
        self.build_sliders(self.mode.currentData())

        self.running_range = False
        # optional light-bar guidance (Settings ▸ Light cues)
        self._cue_range = CueFlow(hub, "triggers_range")
        self._cue_motor = CueFlow(hub, "triggers_motor")
        self.motor_timer = QTimer(self)
        self.motor_timer.timeout.connect(self._motor_tick)
        self._latest: ControllerState | None = None

    def _say(self, text: str, flash: bool = False) -> None:
        self.flash.say(text, flash)

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        self.flash.clear_flash()

    def _on_connected(self, _info) -> None:
        self.flash.clear_flash()
        self._set_preset("Off", apply=False)

    def _show_ask(self, on: bool) -> None:
        """The "Feel it?" row, in a slot that is always reserved. Its answer replaces it in the same slot."""
        if on:
            self.felt_result.setText("")
            if not self.felt_box.isVisible():
                self.felt_box.show()
                fade_in(self.felt_box)
        else:
            self.felt_box.hide()
            self.felt_result.setText("")

    def _set_preset(self, name: str, apply: bool = True) -> None:
        self.preset.blockSignals(True)
        self.preset.setCurrentIndex(self.preset.findData(name))
        self.preset.blockSignals(False)
        self.preset_desc.setText(tr(te.PRESETS[name][0]))
        if name == "Off":  # "Feel it?" about an effect that's no longer on makes no sense (audit N-4)
            self._show_ask(False)
        if apply:
            self.apply(te.PRESETS[name][1], name)

    def _on_preset(self, name: str) -> None:
        self.preset_desc.setText(tr(te.PRESETS[name][0]))
        self.apply(te.PRESETS[name][1], name)
        self._show_ask(name != "Off")

    def toggle_custom(self) -> None:
        to_custom = self.fx_stack.currentWidget() is not self.custom_box
        self.fx_stack.setCurrentWidget(self.custom_box if to_custom else self.fx_stack.widget(0))
        fade_in(self.fx_stack.currentWidget())

    # ---------- live ----------
    def on_state(self, s: ControllerState) -> None:
        self._latest = s
        if self.running_range and max(s.l2, s.r2) > 30:
            self._cue_range.show("go")  # blue once a trigger is being pulled
        if not self.isVisible():
            return
        for side, v, d, fb in (("l2", s.l2, s.buttons.l2, s.left_trigger_fb), ("r2", s.r2, s.buttons.r2,
                                                                                 s.right_trigger_fb)):
            u = self.ui[side]
            u["bar"].setValue(v)
            u["glyph"].set_value(v, fb.stop if fb.effect else None)
            if u["value"].text() != str(v):
                u["value"].setText(str(v))
            u["digital"].setText(tr("on") if d else tr("off"))
            word = "" if fb.effect == 0 else tr(  # the zone is jargon:
                "{effect} on", effect=tr(EFFECT_NAMES[fb.effect]) if fb.effect in EFFECT_NAMES else fb.effect)
            if u["motor"].text() != word:  # it lives in the tooltip (UX audit P2-13)
                u["motor"].setText(word)
            u["motor"].setToolTip("" if fb.effect == 0 else tr("Starts at point {stop}", stop=fb.stop))

    # ---------- effects ----------
    def build_sliders(self, mode: str) -> None:
        while self.sliders_box.count():
            w = self.sliders_box.takeAt(0).widget()
            if w:
                w.hide()  # gone at once, not at the next event-loop turn (it would overlay the new rows)
                w.deleteLater()
        self.sliders = []
        items = CUSTOM[mode]
        for i, (name, lo, hi, default) in enumerate(items):
            sl = QSlider(Qt.Orientation.Horizontal)
            sl.setRange(lo, hi)
            sl.setValue(default)
            sl.setMinimumWidth(110)
            val = QLabel(str(default))
            val.setMinimumWidth(24)
            sl.valueChanged.connect(lambda v, lab=val: lab.setText(str(v)))
            cell = QWidget()  # label · slider · value as one unit, so a lone one can be centred as a whole
            ch = QHBoxLayout(cell)
            ch.setContentsMargins(0, 0, 0, 0)
            ch.setSpacing(12)
            ch.addWidget(QLabel(tr(name)))
            ch.addWidget(sl)
            ch.addWidget(val)
            r, c = divmod(i, 2)  # two columns: 4 sliders stay two rows tall (UX audit P2-6b)
            if i == len(items) - 1 and len(items) % 2 == 1 and len(items) > 1:
                self.sliders_box.addWidget(cell, r, 0, 1, 2, Qt.AlignmentFlag.AlignHCenter)  # the lone one: centred
            else:
                self.sliders_box.addWidget(cell, r, c)
            self.sliders.append((sl, val, name))

    def apply_custom(self) -> None:
        mode = self.mode.currentData()
        values = [sl.value() for sl, _v, _l in self.sliders]
        desc = ", ".join(tr("{name} {value}", name=i18n.lower(tr(lab)), value=v)
                         for (_s, _x, lab), v in zip(self.sliders, values, strict=True))
        self.apply(build_custom(mode, values), tr("{mode} ({desc})", mode=tr(mode), desc=desc))

    def apply(self, effect: bytes, name: str, both: bool = False) -> None:
        target = "Both triggers" if both else self.target.currentData()
        out = self.hub.output
        if target in ("Both triggers", "L2 only"):
            out = out.with_(left_trigger=effect)
        if target in ("Both triggers", "R2 only"):
            out = out.with_(right_trigger=effect)
        if self.hub.send(out):
            where = {"Both triggers": "L2 + R2", "L2 only": "L2", "R2 only": "R2"}[target]
            self._applied_name = name
            self.applied.setText(tr("Active on {where}: {name}", where=where, name=tr(name)))
        else:
            self._applied_name = "No controller connected."  # what the old `applied` text gave record_felt
            self.applied.setText(tr("No controller connected."))
            self._say(tr("No controller connected."), flash=True)

    def record_felt(self, answer: str) -> None:
        self.felt.append((self._applied_name, answer))
        if answer == "Yes":
            self.felt_result.setText(tr("Good."))
        elif answer == "Weak":
            self.felt_result.setText(tr("Weak? Compare L2 with R2, then check the motors."))
        else:
            self.felt_result.setText(tr("Check the motors. If they pass, Steam Input or DSX may be overriding it."))
        self.felt_box.hide()  # the answer takes the row's place; pick the effect again to be asked again
        fade_in(self.felt_result)

    # ---------- range check ----------
    def toggle_range(self) -> None:
        if not self.running_range:
            self.running_range = True
            self._cue_range.begin("ready")  # white: get ready; blue at the first pull
            self.hub.begin_recording()  # full 250 Hz
            self.range_btn.setText(tr("Done"))
            self._say(tr("Press both triggers fully, three times."))
            return
        self.running_range = False
        self.range_btn.setText(tr("Check range"))
        samples = self.hub.end_recording()
        if not samples:
            self._cue_range.end()
            self._say(tr("No data. Is the controller connected?"), flash=True)
            return
        pressed = False
        for side in ("l2", "r2"):
            r = analyse_trigger([(getattr(s, side), getattr(s.buttons, side)) for s in samples], side.upper())
            u = self.ui[side]
            verdict_badge(u["verdict"], r.verdict.value,
                          tr("Range · {verdict}", verdict=VERDICT_LABELS[r.verdict.value]))
            diag = cz.for_trigger(r)  # hardware or not (§53)
            counts = tr("Lowest {lo}, highest {hi}, {presses} full press(es), {gaps} skipped value(s).",
                        lo=r.min_value, hi=r.max_value, presses=r.presses, gaps=r.gaps)
            u["detail"].setText(f"{r.summary()}\n{counts}"
                                + (f"\n{diag.line()}" if diag.cause is cz.Cause.HARDWARE else ""))
            u["verdict"].setToolTip(u["detail"].text())  # the numbers live here, not on the main line (P2-13)
            pressed = pressed or bool(r.presses)
            if r.presses:  # pressed at least once: a result (never pressed is a retest, not a finding)
                from ...health import issues

                issues.report_result(
                    self.hub,
                    f"trigger:{side}:range",
                    r.verdict.value,
                    store("{side} doesn't travel fully", side=side.upper())
                    if r.verdict.value != "good"
                    else store("{side} travels fully", side=side.upper()),
                    u["detail"].text(),
                    "triggers_test",
                )
        if pressed:
            self._cue_range.done()
        else:
            self._cue_range.end()  # never pulled: a retest, not a result
        self._say("")

    def hideEvent(self, e) -> None:  # noqa: N802
        """Leaving Triggers switches its effects off: a trigger left stiff after you've moved on reads as a fault
        (UX audit P2-19). A running motor test stops and puts the triggers back as they were."""
        super().hideEvent(e)
        self._cue_range.end()
        self._cue_motor.end()
        if self.motor_timer.isActive():
            self.motor_timer.stop()
            self.motor_btn.setEnabled(True)
            self.range_btn.setEnabled(True)
            self._say(tr("Motor check stopped because you left Triggers."), flash=True)
            self.hub.send(self._saved_output.with_(left_trigger=te.off(), right_trigger=te.off()))
        elif self.hub.ds is not None and (self.hub.output.left_trigger != te.off() or
                                          self.hub.output.right_trigger != te.off()):
            self.hub.send(self.hub.output.with_(left_trigger=te.off(), right_trigger=te.off()))
            self._set_preset("Off", apply=False)
            self.applied.setText(tr("Effects switch off when you leave Triggers."))
        self.fx_stack.setCurrentIndex(0)  # the editor closes with the page

    def _on_disconnected(self, _reason: str) -> None:
        """A disconnect mid-test must never look like a dead motor or a bad trigger."""
        busy = self.motor_timer.isActive() or self.running_range
        self._cue_range.end()
        self._cue_motor.end()
        self.motor_timer.stop()
        if self.running_range:
            self.running_range = False
            self.hub.end_recording()
            self.range_btn.setText(tr("Check range"))
        self.motor_btn.setEnabled(True)
        self.range_btn.setEnabled(True)
        if busy:
            self._say(tr("Disconnected during the test, so there's no result. Reconnect and try again."), flash=True)

    # ---------- motor test ----------
    def start_motor_test(self) -> None:
        if self.motor_timer.isActive():
            return  # already running (double click)
        if self._latest is None or self.hub.ds is None:
            self._say(tr("Connect the controller first."), flash=True)
            return
        self.motor_btn.setEnabled(False)
        self.range_btn.setEnabled(False)
        self._say(tr("Checking the motors. Hands off the triggers."))
        self._cue_motor.begin("ready", then="stop")  # white a moment, then red: hands off while the motors move
        self._saved_output = self.hub.output
        self._zone_idx = 0
        self._steps = {"l2": [], "r2": []}
        self._touched: set[str] = set()  # triggers pressed during this hands-off test (the arm is then pushed by hand)
        self._begin_zone()
        self.motor_timer.start(10)

    def _begin_zone(self) -> None:
        zone = ZONES[self._zone_idx]
        eff = te.feedback(zone, 6)
        self.hub.send(self.hub.output.with_(left_trigger=eff, right_trigger=eff))
        self._zone_t0 = time.monotonic()
        self._settled = {"l2": None, "r2": None}

    def _motor_tick(self) -> None:
        s = self.hub.latest()
        zone = ZONES[self._zone_idx]
        elapsed = time.monotonic() - self._zone_t0
        if s is not None:
            for side, fb in (("l2", s.left_trigger_fb), ("r2", s.right_trigger_fb)):
                if self._settled[side] is None and fb.effect == 1 and reached(zone, fb.stop):
                    self._settled[side] = elapsed
            for side, value in (("l2", s.l2), ("r2", s.r2)):
                if value > TOUCH_LIMIT:
                    self._touched.add(side)
        done = all(v is not None for v in self._settled.values())
        if not done and elapsed < STEP_TIMEOUT_S:
            return
        for side, fb in (("l2", s.left_trigger_fb if s else None), ("r2", s.right_trigger_fb if s else None)):
            self._steps[side].append(MotorStep(zone, fb.stop if fb else 9, self._settled[side]))
        self._zone_idx += 1
        if self._zone_idx < len(ZONES):
            self._begin_zone()
            return
        self.motor_timer.stop()
        self.hub.send(self._saved_output)
        reasons = []
        if self._touched:  # a finger on the trigger moves the arm: the result says nothing about the motor
            for side in ("l2", "r2"):
                u = self.ui[side]
                verdict_badge(u["mverdict"], "watch", tr("Motor · retest"))
                u["mdetail"].setText("")
                u["mverdict"].setToolTip("")
            self._cue_motor.end()  # pressed during the check: a retest, not a result
            touched = sorted(x.upper() for x in self._touched)
            names = tr("{first} and {second}", first=touched[0], second=touched[1]) if len(touched) > 1 else touched[0]
            self._say(tr("{names} was pressed during the check, so it can't judge the motors. Hands off the triggers "
                         "and check again.", names=names))
            self.motor_btn.setEnabled(True)
            self.range_btn.setEnabled(True)
            return
        for side in ("l2", "r2"):
            r = analyse_motor(side.upper(), self._steps[side])
            u = self.ui[side]
            verdict_badge(u["mverdict"], r.verdict.value,
                          tr("Motor · {verdict}", verdict=VERDICT_LABELS[r.verdict.value]))
            diag = cz.for_motor(r)
            text = r.summary() + (f"\n{diag.line()}" if diag.cause is cz.Cause.HARDWARE else "")
            u["mdetail"].setText(text)
            u["mverdict"].setToolTip(text)
            from ...health import issues

            issues.report_result(self.hub, f"trigger:{side}:motor", r.verdict.value,
                                 store("{side} trigger motor is weak", side=side.upper()) if r.verdict.value != "good"
                                 else store("{side} trigger motor works", side=side.upper()), text, "triggers_test")
            if r.verdict.value != "good":
                reasons.append(_plain_motor(r))
        self._cue_motor.done()
        self._say(why(reasons))  # why it isn't good, on the page (was tooltip only)
        self.motor_btn.setEnabled(True)
        self.range_btn.setEnabled(True)
