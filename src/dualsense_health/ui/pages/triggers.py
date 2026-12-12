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
    QVBoxLayout,
    QWidget,
)

from ...diagnostics import cause as cz
from ...diagnostics.trigger_motor import ZONES, MotorStep, analyse_motor, reached
from ...diagnostics.triggers import analyse_trigger
from ...protocol import trigger_effects as te
from ...protocol.input_report import ControllerState
from ..design import Pill, fade_in
from ..hub import ControllerHub
from ..widgets.glyphs import TriggerGlyph
from .common import actions_bar, flat_combo, hint, label, menu_pill, verdict_badge

EFFECT_NAMES = {0: "none", 1: "resistance", 2: "gun trigger", 3: "vibration"}
VERDICT_LABELS = {"good": "OK", "watch": "check again", "bad": "problem"}
STEP_TIMEOUT_S = 0.6

# Custom editor: mode → list of (label, min, max, default)
CUSTOM = {
    "Resistance": [("Starts at zone", 0, 9, 3), ("Strength", 1, 8, 5)],
    "Gun trigger": [("Starts at zone", 2, 7, 4), ("Breaks at zone", 3, 8, 7), ("Strength", 1, 8, 7)],
    "Vibration": [("Starts at zone", 0, 9, 2), ("Amplitude", 1, 8, 5), ("Frequency", 1, 255, 30)],
    "Ramp (slope)": [
        ("From zone", 0, 8, 0), ("To zone", 1, 9, 9), ("Start strength", 1, 8, 1), ("End strength", 1, 8, 8),
    ],
}


def build_custom(mode: str, v: list[int]) -> bytes:
    if mode == "Resistance":
        return te.feedback(v[0], v[1])
    if mode == "Gun trigger":
        return te.weapon(v[0], max(v[1], v[0] + 1), v[2])
    if mode == "Vibration":
        return te.vibration(v[0], v[1], v[2])
    return te.slope_feedback(v[0], max(v[1], v[0] + 1), v[2], v[3])


class TriggersPage(QWidget):
    def __init__(self, hub: ControllerHub) -> None:
        super().__init__()
        self.hub = hub
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 0)
        lay.setSpacing(10)
        self.status = label("", "instruction")
        self.status.setMinimumHeight(28)
        lay.addWidget(self.status)
        lay.addStretch(1)

        # hero: two triggers, a big light number each
        row = QHBoxLayout()
        row.setSpacing(120)
        row.addStretch(1)
        self.ui = {}
        for side in ("l2", "r2"):
            col = QVBoxLayout()
            col.setSpacing(8)
            eyebrow = label(side.upper(), "eyebrow")
            glyph = TriggerGlyph(side)
            glyph.setMinimumSize(110, 120)  # scales with the window, like the stick dials
            glyph.setMaximumSize(320, 360)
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
            chips.setSpacing(8)
            chips.addStretch(1)
            chips.addWidget(verdict)
            chips.addWidget(mverdict)
            chips.addStretch(1)
            col.addSpacing(6)
            col.addLayout(chips)
            holder = QWidget()  # no wider than the trigger, so L2 and R2 stay a pair on wide windows
            holder.setLayout(col)
            holder.setMaximumWidth(340)
            holder.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            row.addWidget(holder, 3)
            self.ui[side] = {"bar": bar, "value": value, "digital": digital, "motor": motor, "verdict": verdict,
                             "detail": detail, "mverdict": mverdict, "mdetail": mdetail, "glyph": glyph}
        row.addStretch(1)
        lay.addLayout(row, 4)  # the hero takes most of a tall window (up to its maximum size)
        lay.addStretch(1)

        # effect picker: two quiet dropdowns, applied as soon as you pick
        fx = QHBoxLayout()
        fx.setSpacing(10)
        fx.addStretch(1)
        self.preset = flat_combo(QComboBox())
        self.preset.addItems(list(te.PRESETS))
        self.preset.setMinimumWidth(190)
        self.target = flat_combo(QComboBox())
        self.target.addItems(["Both triggers", "L2 only", "R2 only"])
        fx_label = label("EFFECT", "eyebrow")
        fx.addWidget(fx_label)
        fx.addSpacing(6)
        fx.addWidget(self.preset)
        fx.addWidget(self.target)
        fx.addStretch(1)
        lay.addLayout(fx)
        self.preset_desc = label(te.PRESETS["Off"][0], "faint")
        lay.addWidget(self.preset_desc)
        self.applied = QLabel("")  # kept for tools/tests; the dropdowns show what's active
        self.applied.hide()

        # "did you feel it?" appears after an effect is applied
        self.felt_box = QWidget()
        felt_row = QHBoxLayout(self.felt_box)
        felt_row.setContentsMargins(0, 0, 0, 0)
        felt_row.addStretch(1)
        felt_row.addWidget(label("Feel it?", "muted"))
        self.felt: list[tuple[str, str]] = []  # (effect name, answer), saved to History in Phase 4
        for answer in ("Yes", "Weak", "No"):
            b = Pill(answer)
            b.setObjectName("ghost")
            b.clicked.connect(lambda _c=False, a=answer: self.record_felt(a))
            felt_row.addWidget(b)
        felt_row.addStretch(1)
        self.felt_box.hide()
        lay.addWidget(self.felt_box)
        self.felt_result = label("", "faint")
        lay.addWidget(self.felt_result)

        # custom effect, tucked away until asked for
        self.custom_box = QWidget()
        cb = QVBoxLayout(self.custom_box)
        cb.setContentsMargins(0, 0, 0, 0)
        top = QHBoxLayout()
        top.addStretch(1)
        self.mode = flat_combo(QComboBox())
        self.mode.addItems(list(CUSTOM))
        apply_custom = Pill("Apply")
        apply_custom.setObjectName("secondary")
        top.addWidget(self.mode)
        top.addWidget(apply_custom)
        top.addStretch(1)
        cb.addLayout(top)
        self.sliders_box = QGridLayout()
        self.sliders_box.setHorizontalSpacing(14)
        holder = QHBoxLayout()
        holder.addStretch(1)
        holder.addLayout(self.sliders_box)
        holder.addStretch(1)
        cb.addLayout(holder)
        self.custom_box.hide()
        lay.addWidget(self.custom_box)
        lay.addStretch(1)
        self.sliders: list[tuple[QSlider, QLabel, str]] = []

        self.motor_btn = Pill("Test motors")
        self.range_btn = Pill("Range test")
        self.range_btn.setObjectName("secondary")
        self.more = menu_pill("More", [("Custom effect…", self.toggle_custom),
                                       ("Turn effects off", lambda: self._set_preset("Off"))], kind="ghost")
        self.actions = actions_bar(self.more, self.range_btn, self.motor_btn)
        self.hint = hint("Pick an effect, then press the trigger.\nThe motor test runs by itself.")

        self.range_btn.clicked.connect(self.toggle_range)
        self.motor_btn.clicked.connect(self.start_motor_test)
        self.preset.currentTextChanged.connect(self._on_preset)
        self.target.currentTextChanged.connect(lambda _t: self._on_preset(self.preset.currentText()))
        self.mode.currentTextChanged.connect(self.build_sliders)
        apply_custom.clicked.connect(self.apply_custom)
        hub.state.connect(self.on_state)
        hub.connected.connect(lambda _i: self._set_preset("Off", apply=False))
        hub.disconnected.connect(self._on_disconnected)
        self.build_sliders(self.mode.currentText())

        self.running_range = False
        self.motor_timer = QTimer(self)
        self.motor_timer.timeout.connect(self._motor_tick)
        self._latest: ControllerState | None = None

    def _set_preset(self, name: str, apply: bool = True) -> None:
        self.preset.blockSignals(True)
        self.preset.setCurrentText(name)
        self.preset.blockSignals(False)
        self.preset_desc.setText(te.PRESETS[name][0])
        if apply:
            self.apply(te.PRESETS[name][1], name)

    def _on_preset(self, name: str) -> None:
        self.preset_desc.setText(te.PRESETS[name][0])
        self.apply(te.PRESETS[name][1], name)
        if name != "Off":
            self.felt_result.setText("")
            if not self.felt_box.isVisible():
                self.felt_box.show()
                fade_in(self.felt_box)
        else:
            self.felt_box.hide()

    def toggle_custom(self) -> None:
        self.custom_box.setVisible(not self.custom_box.isVisible())
        if self.custom_box.isVisible():
            fade_in(self.custom_box)

    # ---------- live ----------
    def on_state(self, s: ControllerState) -> None:
        self._latest = s
        if not self.isVisible():
            return
        for side, v, d, fb in (("l2", s.l2, s.buttons.l2, s.left_trigger_fb), ("r2", s.r2, s.buttons.r2,
                                                                                 s.right_trigger_fb)):
            u = self.ui[side]
            u["bar"].setValue(v)
            u["glyph"].set_value(v, fb.stop if fb.effect else None)
            if u["value"].text() != str(v):
                u["value"].setText(str(v))
            u["digital"].setText("on" if d else "off")
            u["motor"].setText("" if fb.effect == 0 else f"{EFFECT_NAMES.get(fb.effect, fb.effect)} · zone {fb.stop}")

    # ---------- effects ----------
    def build_sliders(self, mode: str) -> None:
        while self.sliders_box.count():
            w = self.sliders_box.takeAt(0).widget()
            if w:
                w.deleteLater()
        self.sliders = []
        for i, (name, lo, hi, default) in enumerate(CUSTOM[mode]):
            sl = QSlider(Qt.Orientation.Horizontal)
            sl.setRange(lo, hi)
            sl.setValue(default)
            val = QLabel(str(default))
            sl.valueChanged.connect(lambda v, lab=val: lab.setText(str(v)))
            self.sliders_box.addWidget(QLabel(name), i, 0)
            self.sliders_box.addWidget(sl, i, 1)
            self.sliders_box.addWidget(val, i, 2)
            self.sliders.append((sl, val, name))

    def apply_custom(self) -> None:
        mode = self.mode.currentText()
        values = [sl.value() for sl, _v, _l in self.sliders]
        desc = ", ".join(f"{lab.lower()} {v}" for (_s, _x, lab), v in zip(self.sliders, values, strict=True))
        self.apply(build_custom(mode, values), f"{mode} ({desc})")

    def apply(self, effect: bytes, name: str, both: bool = False) -> None:
        target = "Both triggers" if both else self.target.currentText()
        out = self.hub.output
        if target in ("Both triggers", "L2 only"):
            out = out.with_(left_trigger=effect)
        if target in ("Both triggers", "R2 only"):
            out = out.with_(right_trigger=effect)
        if self.hub.send(out):
            where = {"Both triggers": "L2 + R2", "L2 only": "L2", "R2 only": "R2"}[target]
            self.applied.setText(f"Active on {where}: {name}")
        else:
            self.applied.setText("No controller connected.")

    def record_felt(self, answer: str) -> None:
        name = self.applied.text().removeprefix("Active on ").strip()
        self.felt.append((name, answer))
        if answer == "Yes":
            self.felt_result.setText("Good.")
        elif answer == "Weak":
            self.felt_result.setText("Try Heavy and compare L2 with R2. One side weaker? Test motors.")
        else:
            self.felt_result.setText("Test motors. If they pass, Steam Input or DSX may be overriding the effect.")

    # ---------- range test ----------
    def toggle_range(self) -> None:
        if not self.running_range:
            self.running_range = True
            self.hub.begin_recording()  # full 250 Hz
            self.range_btn.setText("Done")
            self.status.setText("Press both triggers fully, three times.")
            return
        self.running_range = False
        self.range_btn.setText("Range test")
        samples = self.hub.end_recording()
        if not samples:
            self.status.setText("No data. Is the controller connected?")
            return
        for side in ("l2", "r2"):
            r = analyse_trigger([(getattr(s, side), getattr(s.buttons, side)) for s in samples], side.upper())
            u = self.ui[side]
            verdict_badge(u["verdict"], r.verdict.value, "Range · " + VERDICT_LABELS[r.verdict.value])
            diag = cz.for_trigger(r)  # hardware or not (§53)
            u["detail"].setText(f"{r.summary()}\nLowest {r.min_value}, highest {r.max_value}, "
                                f"{r.presses} full press(es), {r.gaps} skipped value(s)."
                                + (f"\n{diag.line()}" if diag.cause is cz.Cause.HARDWARE else ""))
            u["verdict"].setToolTip(u["detail"].text())
        self.status.setText("")

    def _on_disconnected(self, _reason: str) -> None:
        """A disconnect mid-test must never look like a dead motor or a bad trigger."""
        busy = self.motor_timer.isActive() or self.running_range
        self.motor_timer.stop()
        if self.running_range:
            self.running_range = False
            self.hub.end_recording()
            self.range_btn.setText("Range test")
        self.motor_btn.setEnabled(True)
        self.range_btn.setEnabled(True)
        if busy:
            self.status.setText("Disconnected during the test, so there's no result. Reconnect and try again.")

    # ---------- motor test ----------
    def start_motor_test(self) -> None:
        if self.motor_timer.isActive():
            return  # already running (double click)
        if self._latest is None or self.hub.ds is None:
            self.status.setText("Connect the controller first.")
            return
        self.motor_btn.setEnabled(False)
        self.range_btn.setEnabled(False)
        self.status.setText("Testing the motors. Hands off the triggers.")
        self._saved_output = self.hub.output
        self._zone_idx = 0
        self._steps = {"l2": [], "r2": []}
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
        for side in ("l2", "r2"):
            r = analyse_motor(side.upper(), self._steps[side])
            u = self.ui[side]
            verdict_badge(u["mverdict"], r.verdict.value, "Motor · " + VERDICT_LABELS[r.verdict.value])
            diag = cz.for_motor(r)
            text = r.summary() + (f"\n{diag.line()}" if diag.cause is cz.Cause.HARDWARE else "")
            u["mdetail"].setText(text)
            u["mverdict"].setToolTip(text)
        self.status.setText("")
        self.motor_btn.setEnabled(True)
        self.range_btn.setEnabled(True)
