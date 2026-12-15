"""Touch & motion: the touchpad as the hero (paint it with a finger), the motion check as a quiet action."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ...diagnostics.motion import analyse_motion
from ...diagnostics.touchpad import COLS, ROWS, TouchCoverage, jitter_px
from ...i18n import mark, tr
from ...protocol.constants import TOUCHPAD_HEIGHT, TOUCHPAD_WIDTH
from ...protocol.input_report import ControllerState
from .. import theme
from ..cue_flow import CueFlow
from ..cue_menu import CueMenu
from ..design import Chip, Pill, glow
from ..hub import ControllerHub
from .common import actions_bar, label, menu_pill, prose, set_prose, status_slot, verdict_badge
from .haptics import RESULT_WORDS, StatusFlash, centred

IDLE_LINE = tr("Touch the pad")
MOTION_SECONDS = 5
JITTER_SECONDS = 3


class PadView(QWidget):
    """The touchpad, drawn to fill its own rectangle (16:9). PadWithDial sizes it, so pad and dial can sit as one
    centred pair."""

    def __init__(self) -> None:
        super().__init__()
        self.setLayoutDirection(Qt.LayoutDirection.LeftToRight)  # physical: never mirrored (RTL)
        self.coverage = TouchCoverage()
        self.fingers: list[tuple[int, int]] = []

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(self.rect()).adjusted(1, 1, -1, -1)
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
            glow(p, c, 34, theme.TEXT, 0.18)  # ink, not blue (UX explore #8)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.TEXT))
            p.drawEllipse(c, 5, 5)


class TiltDial(QWidget):
    """How the controller is tilted, as a bubble in a ring (UX explore #27). Fed by the accelerometer in g; the raw
    numbers live in the tooltip, not on the page."""

    def __init__(self) -> None:
        super().__init__()
        self.setLayoutDirection(Qt.LayoutDirection.LeftToRight)  # physical: never mirrored (RTL)
        self.tilt = (0.0, 0.0)  # (right-left, front-back) in g
        self._shown = (0.0, 0.0)
        self.setMinimumSize(110, 130)

    def set_tilt(self, x: float, z: float) -> None:
        self.tilt = (max(-1.0, min(1.0, x)), max(-1.0, min(1.0, z)))
        # follow gently, repaint only when the bubble really moved
        nx = self._shown[0] + (self.tilt[0] - self._shown[0]) * 0.4
        nz = self._shown[1] + (self.tilt[1] - self._shown[1]) * 0.4
        if abs(nx - self._shown[0]) > 0.004 or abs(nz - self._shown[1]) > 0.004:
            self._shown = (nx, nz)
            self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        d = min(self.width(), self.height() - 22) - 2
        c = QPointF(self.width() / 2, 1 + d / 2)
        p.setPen(QPen(QColor(theme.OUTLINE), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(c, d / 2, d / 2)
        p.setPen(QPen(QColor(theme.HAIRLINE), 1))
        p.drawLine(QPointF(c.x() - d / 2 + 8, c.y()), QPointF(c.x() + d / 2 - 8, c.y()))
        p.drawLine(QPointF(c.x(), c.y() - d / 2 + 8), QPointF(c.x(), c.y() + d / 2 - 8))
        b = QPointF(c.x() + self._shown[0] * (d / 2 - 12), c.y() + self._shown[1] * (d / 2 - 12))
        glow(p, b, 20, theme.TEXT, 0.14)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.TEXT))
        p.drawEllipse(b, 5, 5)
        f = theme.label_font(10)
        if theme.tracking_ok():
            f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 2)
        p.setFont(f)
        p.setPen(QColor(theme.MUTED))
        p.drawText(QRectF(0, self.height() - 18, self.width(), 16), Qt.AlignmentFlag.AlignCenter, tr("Tilt").upper())


class PadWithDial(QWidget):
    """The touchpad and the tilt dial as ONE centred pair: the block of both is centred, the pad as wide as the room
    allows (16:9), the dial beside it (UX explore #27)."""

    GAP = 48

    def __init__(self, pad: PadView, dial: TiltDial) -> None:
        super().__init__()
        self.setLayoutDirection(Qt.LayoutDirection.LeftToRight)  # physical: never mirrored (RTL)
        self.pad, self.dial = pad, dial
        pad.setParent(self)
        dial.setParent(self)
        self.setMinimumSize(520, 190)

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        w, h = self.width(), self.height()
        dd = max(110, min(190, round(h * 0.45)))
        pad_w = min(w - dd - self.GAP - 8, (h - 8) * 16 / 9)
        pad_w = max(240.0, pad_w)
        pad_h = pad_w * 9 / 16
        x0 = (w - (pad_w + self.GAP + dd)) / 2
        self.pad.setGeometry(round(x0), round((h - pad_h) / 2), round(pad_w), round(pad_h))
        dh = dd + 22
        self.dial.setGeometry(round(x0 + pad_w + self.GAP), round((h - dh) / 2), dd, dh)


class SensorsPage(QWidget):
    def __init__(self, hub: ControllerHub) -> None:
        super().__init__()
        self.hub = hub
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 22, 0, 0)  # air under the health note (#30), no reserved top line (#5)
        lay.setSpacing(12)
        self.pad = PadView()
        self.dial = TiltDial()
        lay.addWidget(PadWithDial(self.pad, self.dial), 1)
        # ONE instruction line under the hero, the same place on every page (UX explore #5/#9)
        self.status = label("", "instruction")
        slot, idle = status_slot(self.status, IDLE_LINE)
        self.flash = StatusFlash(self.status, idle=idle)
        lay.addWidget(slot)

        chips = QHBoxLayout()
        chips.setSpacing(36)
        chips.addStretch(1)
        self.chip_cover = Chip(tr("Covered {pct}%", pct=0), "todo")
        self.chip_two = Chip(tr("Two fingers"), "todo")
        self.chip_click = Chip(tr("Click"), "todo")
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

        clear = Pill(tr("Clear"))
        clear.setObjectName("secondary")
        self.jitter_btn = Pill(tr("Check steadiness"))
        self.jitter_btn.setObjectName("secondary")
        self.motion_btn = Pill(tr("Check motion"))
        self.motion_btn.setToolTip(tr("Controller flat on a table, hands off."))
        self.more = menu_pill(tr("More"), [], kind="ghost")  # holds the light-cue choice, as the other pages' lists do
        self.cue_menu = CueMenu(hub, self.more.menu_, self.more)
        self.actions = actions_bar(self.more, clear, self.jitter_btn, self.motion_btn)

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
        self._cue = CueFlow(hub, "touch_motion")  # optional light-bar guidance (Settings ▸ Light cues)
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
        self.chip_cover.set(tr("Covered {pct}%", pct=pct), "good" if pct >= 100 else "todo")
        self.chip_two.set(tr("Two fingers"), "good" if two else "todo")
        self.chip_click.set(tr("Click"), "good" if click else "todo")
        self.pad_info.setText(tr("Covered {pct}% · two fingers {state} · clicks {clicks}", pct=pct,
                                 state=tr("seen") if two else tr("not yet"), clicks=c.clicks))

    def on_state(self, s: ControllerState) -> None:
        if not self.isVisible():
            return  # hidden page: skip per-frame UI work
        pts = [(t.x, t.y) for t in s.touch if t.active]
        self.pad.fingers = pts
        self.pad.coverage.feed(pts, s.buttons.touchpad)
        self.pad.update()
        self._update_pad_info()
        cal = self.hub.info.calibration if self.hub.info else None
        if cal is not None:
            a = cal.accel_g(s.accel_raw)
            self.dial.set_tilt(a[0], a[2])
            self._frame = getattr(self, "_frame", 0) + 1
            if self._frame % 8 == 0:  # the raw numbers, for those who ask: in the tooltip, not on the page (#27)
                g = cal.gyro_dps(s.gyro_raw)
                tip = tr("Tilt. Gyro {gx:.1f}  {gy:.1f}  {gz:.1f} °/s\nAccelerometer {ax:.2f}  {ay:.2f}  {az:.2f} g",
                         gx=g[0], gy=g[1], gz=g[2], ax=a[0], ay=a[1], az=a[2])
                self.dial.setToolTip(tip)
                self.pad.setToolTip("")

    RESERVE_BIAS = 44  # px: the rows reserved below the content (results, explanation) are empty at rest

    def resizeEvent(self, e) -> None:  # noqa: N802
        """On a tall window, lower the content by half of that empty reserve, so what you see is centred rather than
        the reserve (UX explore #5). A short window needs every pixel and gets none."""
        super().resizeEvent(e)
        top = 22 + (self.RESERVE_BIAS if self.height() >= 560 else 0)
        m = self.layout().contentsMargins()
        if m.top() != top:
            self.layout().setContentsMargins(0, top, 0, m.bottom())

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        self.flash.clear_flash()

    def hideEvent(self, e) -> None:  # noqa: N802
        self._cue.end()  # leaving the page puts the light back
        super().hideEvent(e)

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
        self._cue.end()
        if self._mode is None:
            return
        self.timer.stop()
        self.hub.end_recording()
        self._mode = None
        self._say(tr("Disconnected during the test, so there's no result. Reconnect and try again."), flash=True)

    def _timed(self, mode: str, seconds: int) -> None:
        if self.hub.ds is None:
            self._say(tr("Connect the controller first."), flash=True)
            return
        if self._mode is not None:
            return  # already running (double click)
        self._mode = mode
        self.hub.begin_recording()
        self._result(self.jitter_result if mode == "jitter" else self.motion_result)
        if mode == "motion":
            self.motion_detail.setText("")
            self.motion_detail.setToolTip("")
        self._say(tr("Hold one finger still on the pad.") if mode == "jitter" else tr("Controller flat. Hands off."))
        # steadiness: white, then blue while a finger is held; motion: white, then red (hands off)
        self._cue.begin("ready", then="go" if mode == "jitter" else "stop")
        self.timer.start(seconds * 1000)

    def _finish(self) -> None:
        samples = self.hub.end_recording()
        mode, self._mode = self._mode, None
        self._say("")
        if mode == "jitter":
            pts = [(t.x, t.y) for s in samples for t in s.touch[:1] if t.active]
            if len(pts) < 50:
                self._cue.end()
                self._say(tr("No finger found. Hold one finger still and try again."), flash=True)
                return
            j = jitter_px(pts)
            verdict = "good" if j < 4 else "watch" if j < 10 else "bad"
            self._result(self.jitter_result, verdict, tr("Steadiness · {verdict}", verdict=RESULT_WORDS[verdict]),
                         tr("The finger wandered {px:.1f} px while held still.", px=j))  # unit in the tooltip (P2-13)
            self._cue.done()
            from ...health import issues

            issues.report_result(
                self.hub,
                "touch:steadiness",
                verdict,
                mark("Touchpad reads a still finger steadily")
                if verdict == "good"
                else mark("Touchpad reading wanders"),
                f"{j:.1f} px while held still",
                "touch_motion_test",
            )
            return
        cal = self.hub.info.calibration if self.hub.info else None
        if not cal or not samples:
            self._cue.end()
            self._say(tr("The controller didn't send motion data."), flash=True)
            return
        r = analyse_motion([cal.gyro_dps(s.gyro_raw) for s in samples], [cal.accel_g(s.accel_raw) for s in samples])
        text = (tr("Motion · retest") if r.moved
                else tr("Motion · {verdict}", verdict=RESULT_WORDS[r.verdict.value]))
        self._result(self.motion_result, "watch" if r.moved else r.verdict.value, text, r.summary())
        if r.moved:
            plain = r.summary()
        elif r.verdict.value == "good":
            plain = tr("The motion sensors sit still and read gravity correctly.")
        else:
            plain = tr("The motion sensors drift while the controller is still. Gyro aiming may wander.")
        set_prose(self.motion_detail, plain)
        if r.moved:
            self._cue.end()  # a moved controller is a retest: no green
        else:
            self._cue.done()
        if not r.moved:  # a moved controller is a retest, not a finding
            from ...health import issues

            issues.report_result(self.hub, "motion:sensors", r.verdict.value,
                                 (mark("Motion sensors steady") if r.verdict.value == "good"
                                 else mark("Motion sensors drift")),
                                 r.summary(), "touch_motion_test")
        self.motion_detail.setToolTip(r.summary())  # gyro drift, noise and gravity in numbers, for those who ask
