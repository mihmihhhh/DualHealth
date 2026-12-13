"""Touch & motion: the touchpad as the hero (paint it with a finger), the motion check as a quiet action."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ...diagnostics.motion import analyse_motion
from ...diagnostics.touchpad import COLS, ROWS, TouchCoverage, jitter_px
from ...protocol.constants import TOUCHPAD_HEIGHT, TOUCHPAD_WIDTH
from ...protocol.input_report import ControllerState
from .. import theme
from ..design import Chip, Pill, glow
from ..hub import ControllerHub
from .common import actions_bar, hint, label, prose, set_prose, verdict_badge
from .haptics import RESULT_WORDS, StatusFlash, centred

MOTION_SECONDS = 5
JITTER_SECONDS = 3


class PadView(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.coverage = TouchCoverage()
        self.fingers: list[tuple[int, int]] = []
        self.setMinimumSize(380, 190)  # the pad keeps its proportions inside whatever room it gets

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = min(self.width() - 20, (self.height() - 40) * 16 / 9)
        h = w * 9 / 16
        box = QRectF((self.width() - w) / 2, 8, w, h)
        p.setPen(QPen(QColor(theme.OUTLINE), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(box, 26, 26)
        cw, ch = box.width() / COLS, box.height() / ROWS
        fill = QColor(theme.TEXT)
        fill.setAlphaF(0.07)
        p.setBrush(fill)
        clip = QRectF(box)
        p.save()
        path = QPainterPath()
        path.addRoundedRect(clip, 26, 26)
        p.setClipPath(path)
        for c, r in self.coverage.visited:
            p.drawRect(QRectF(box.left() + c * cw, box.top() + r * ch, cw + 0.5, ch + 0.5))
        p.restore()
        dot = QColor(theme.FAINT)
        p.setBrush(dot)
        for c in range(1, COLS):
            for r in range(1, ROWS):
                p.drawEllipse(QPointF(box.left() + c * cw, box.top() + r * ch), 1.1, 1.1)
        for x, y in self.fingers:
            c = QPointF(box.left() + x / TOUCHPAD_WIDTH * box.width(), box.top() + y / TOUCHPAD_HEIGHT * box.height())
            glow(p, c, 34, theme.ACCENT, 0.45)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.ACCENT))
            p.drawEllipse(c, 5, 5)


class SensorsPage(QWidget):
    def __init__(self, hub: ControllerHub) -> None:
        super().__init__()
        self.hub = hub
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 8, 0, 0)
        lay.setSpacing(14)
        self.status = label("", "instruction")
        self.status.setMinimumHeight(36)  # one 18 px line, so text appearing moves nothing
        self.flash = StatusFlash(self.status)
        lay.addWidget(self.status)
        self.pad = PadView()
        lay.addWidget(self.pad, 1)

        chips = QHBoxLayout()
        chips.setSpacing(36)
        chips.addStretch(1)
        self.chip_cover = Chip("Covered 0%", "todo")
        self.chip_two = Chip("Two fingers", "todo")
        self.chip_click = Chip("Click", "todo")
        for c in (self.chip_cover, self.chip_two, self.chip_click):
            chips.addWidget(c)
        chips.addStretch(1)
        lay.addLayout(chips)
        self.pad_info = QLabel("")  # summary text (tools/tests)
        self.pad_info.hide()

        results = QHBoxLayout()
        results.setContentsMargins(0, 0, 0, 0)
        results.setSpacing(36)
        results.addStretch(1)
        self.jitter_result = QLabel("")
        self.motion_result = QLabel("")
        for lab in (self.jitter_result, self.motion_result):
            lab.hide()  # an empty label must not claim space or push the others off-centre (like UX audit N-8)
            results.addWidget(lab)
        results.addStretch(1)
        results_slot = QWidget()
        results_slot.setLayout(results)
        results_slot.setFixedHeight(30)  # reserved: a result appearing moves nothing (UX audit P2-2 pattern)
        lay.addWidget(results_slot)
        self.motion_detail = prose("", "faint", align=Qt.AlignmentFlag.AlignHCenter)
        self.motion_detail.setMinimumHeight(46)  # a line reserved (a prose line is ~35 px + its 10 px paragraph gap)
        lay.addWidget(centred(self.motion_detail))
        self.live_motion = label("", "faint")
        self.live_motion.setMinimumHeight(20)
        lay.addWidget(self.live_motion)

        clear = Pill("Clear")
        clear.setObjectName("secondary")
        self.jitter_btn = Pill("Check steadiness")
        self.jitter_btn.setObjectName("secondary")
        self.motion_btn = Pill("Check motion")
        self.motion_btn.setToolTip("Controller flat on a table, hands off.")
        self.actions = actions_bar(clear, self.jitter_btn, self.motion_btn)
        self.hint = hint("Paint the whole pad with one finger.\nCheck motion: controller flat, hands off.")

        clear.clicked.connect(self.clear)
        self.jitter_btn.clicked.connect(lambda: self._timed("jitter", JITTER_SECONDS))
        self.motion_btn.clicked.connect(lambda: self._timed("motion", MOTION_SECONDS))
        hub.state.connect(self.on_state)
        hub.disconnected.connect(self._on_disconnected)
        hub.connected.connect(lambda _i: self.flash.clear_flash())
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._finish)
        self._mode: str | None = None
        self.clear()

    def clear(self) -> None:
        self.pad.coverage = TouchCoverage()
        self.pad.update()
        self._last_info = None
        self._update_pad_info()

    def _update_pad_info(self) -> None:
        c = self.pad.coverage
        info = (round(c.coverage_pct), c.two_finger_seen, c.clicks > 0)
        if info == getattr(self, "_last_info", None):
            return
        self._last_info = info
        pct, two, click = info
        self.chip_cover.set(f"Covered {pct}%", "good" if pct >= 100 else "todo")
        self.chip_two.set("Two fingers", "good" if two else "todo")
        self.chip_click.set("Click", "good" if click else "todo")
        self.pad_info.setText(f"Covered {pct}% · two fingers {'seen' if two else 'not yet'} · clicks {c.clicks}")

    def on_state(self, s: ControllerState) -> None:
        if not self.isVisible():
            return  # hidden page: skip per-frame UI work
        pts = [(t.x, t.y) for t in s.touch if t.active]
        self.pad.fingers = pts
        self.pad.coverage.feed(pts, s.buttons.touchpad)
        self.pad.update()
        self._update_pad_info()
        cal = self.hub.info.calibration if self.hub.info else None
        if not (cal and getattr(self, "_mode", None) == "motion"):
            if self.live_motion.text():
                self.live_motion.setText("")  # raw numbers only while the motion test runs: otherwise just noise
        else:
            g = cal.gyro_dps(s.gyro_raw)
            a = cal.accel_g(s.accel_raw)
            self.live_motion.setText(f"gyro {g[0]:5.1f}  {g[1]:5.1f}  {g[2]:5.1f} °/s      "
                                     f"accel {a[0]:4.2f}  {a[1]:4.2f}  {a[2]:4.2f} g")

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        self.flash.clear_flash()

    def _say(self, text: str, flash: bool = False) -> None:
        self.flash.say(text, flash)

    def _result(self, lab: QLabel, verdict: str = "", text: str = "", tip: str = "") -> None:
        if not text:
            lab.clear()
            lab.hide()
            return
        lab.show()
        verdict_badge(lab, verdict, text)
        lab.setToolTip(tip)

    def _on_disconnected(self, _reason: str) -> None:
        """A disconnect mid-test must not turn into a result (or a "no finger" error)."""
        if self._mode is None:
            return
        self.timer.stop()
        self.hub.end_recording()
        self._mode = None
        self._say("Disconnected during the test, so there's no result. Reconnect and try again.", flash=True)

    def _timed(self, mode: str, seconds: int) -> None:
        if self.hub.ds is None:
            self._say("Connect the controller first.", flash=True)
            return
        if self._mode is not None:
            return  # already running (double click)
        self._mode = mode
        self.hub.begin_recording()
        self._result(self.jitter_result if mode == "jitter" else self.motion_result)
        if mode == "motion":
            self.motion_detail.setText("")
            self.motion_detail.setToolTip("")
        self._say("Hold one finger still on the pad." if mode == "jitter" else "Controller flat. Hands off.")
        self.timer.start(seconds * 1000)

    def _finish(self) -> None:
        samples = self.hub.end_recording()
        mode, self._mode = self._mode, None
        self._say("")
        if mode == "jitter":
            pts = [(t.x, t.y) for s in samples for t in s.touch[:1] if t.active]
            if len(pts) < 50:
                self._say("No finger found. Hold one finger still and try again.", flash=True)
                return
            j = jitter_px(pts)
            verdict = "good" if j < 4 else "watch" if j < 10 else "bad"
            self._result(self.jitter_result, verdict, "Steadiness · " + RESULT_WORDS[verdict],
                         f"The finger wandered {j:.1f} px while held still.")  # the unit lives in the tooltip (P2-13)
            return
        cal = self.hub.info.calibration if self.hub.info else None
        if not cal or not samples:
            self._say("The controller didn't send motion data.", flash=True)
            return
        r = analyse_motion([cal.gyro_dps(s.gyro_raw) for s in samples], [cal.accel_g(s.accel_raw) for s in samples])
        text = "Motion · retest" if r.moved else "Motion · " + RESULT_WORDS[r.verdict.value]
        self._result(self.motion_result, "watch" if r.moved else r.verdict.value, text, r.summary())
        if r.moved:
            plain = r.summary()
        elif r.verdict.value == "good":
            plain = "The motion sensors sit still and read gravity correctly."
        else:
            plain = "The motion sensors drift while the controller is still. Gyro aiming may wander."
        set_prose(self.motion_detail, plain)
        self.motion_detail.setToolTip(r.summary())  # gyro drift, noise and gravity in numbers, for those who ask
