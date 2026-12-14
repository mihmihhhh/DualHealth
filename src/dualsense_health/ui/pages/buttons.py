"""Buttons: the controller on the stage, one number underneath. The bounce test detects which button you tap."""

from __future__ import annotations

import math
import time

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QLabel, QSizePolicy, QToolTip, QVBoxLayout, QWidget

from ...diagnostics import cause as cz
from ...diagnostics.buttons import ButtonTracker, chatter_summary
from ...protocol.input_report import ControllerState
from .. import theme
from ..cue_flow import CueFlow
from ..design import Pill
from ..hub import ControllerHub
from ..widgets.glyphs import DPAD, FACE, H, InputConstellation, W
from .common import actions_bar, clear_badge, label, prose, set_prose, status_slot, verdict_badge
from .haptics import StatusFlash, centred

BUTTONS = [
    ("cross", "Cross"), ("circle", "Circle"), ("square", "Square"), ("triangle", "Triangle"),  # words (§71)
    ("dpad_up", "D-pad up"), ("dpad_down", "D-pad down"), ("dpad_left", "D-pad left"), ("dpad_right", "D-pad right"),
    ("l1", "L1"), ("r1", "R1"), ("l2", "L2"), ("r2", "R2"),
    ("l3", "L3"), ("r3", "R3"), ("create", "Create"), ("options", "Options"),
    ("ps", "PS"), ("touchpad", "Touchpad click"), ("mute", "Mute"),
]
NAMES = dict(BUTTONS)
WORDS = {"cross": "Cross", "circle": "Circle", "square": "Square", "triangle": "Triangle"}  # in sentences, a bare
# "✕ · check again" read like a failure mark (final audit N-12)
CHATTER_TAPS = 20


def _part_boxes() -> dict[str, QRectF]:
    """Where each input is drawn in the constellation's own 1000×520 space (same numbers as its paintEvent), so a
    part can be named on hover and pulsed while it is still untested (UX explore #19)."""
    boxes = {"l2": (230, 55, 44, 35), "r2": (770, 55, 44, 35), "l1": (230, 114, 54, 8), "r1": (770, 114, 54, 8),
             "create": (362, 165, 6, 15), "options": (638, 165, 6, 15), "touchpad": (500, 194, 108, 54),
             "l3": (410, 340, 50, 50), "r3": (590, 340, 50, 50), "ps": (500, 318, 11, 11), "mute": (500, 355, 16, 5)}
    for name, (dx, dy) in DPAD.items():
        boxes[name] = (230 + dx * 38, 236 + dy * 38, 22, 22)
    for name, (dx, dy) in FACE.items():
        boxes[name] = (770 + dx * 46, 236 + dy * 46, 21, 21)
    return {k: QRectF(cx - hw, cy - hh, hw * 2, hh * 2) for k, (cx, cy, hw, hh) in boxes.items()}


PART_BOXES = _part_boxes()
ART_H = 410.0  # the drawing ends at y≈395 of the constellation's 520: the rest is empty padding, cropped (below)


class Cropped(QWidget):
    """Shows the top ART_H of a constellation, so the counter sits right under the drawing instead of ~100 px lower
    (UX explore #19): the child is laid out at full height and the bottom, which is empty, is clipped."""

    def __init__(self, inner: QWidget) -> None:
        super().__init__()
        self.inner = inner
        inner.setParent(self)
        self.setMinimumSize(420, 200)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        scale = min(self.width() / W, self.height() / ART_H)
        full = round(H * scale)
        self.inner.setGeometry(0, round((self.height() - ART_H * scale) / 2), self.width(), full)


class LabelledConstellation(InputConstellation):
    """The controller drawing, plus: hover a part to read its name; the last few untested parts pulse gently (instead
    of a text list of names nobody can find on the drawing: PS, Mute, Create…)."""

    PULSE_MAX = 4

    def __init__(self) -> None:
        super().__init__()
        self.missing: list[str] = []
        self._hover: str | None = None
        self._t0 = time.monotonic()
        self._pulse = QTimer(self)
        self._pulse.timeout.connect(self.update)
        self.setMouseTracking(True)

    def set_missing(self, keys: list[str]) -> None:
        keys = keys if 0 < len(keys) <= self.PULSE_MAX else []
        if keys != self.missing:
            self.missing = keys
            self._sync_timer()
            self.update()

    def _sync_timer(self) -> None:
        if self.missing and self.isVisible() and not theme.REDUCED_MOTION:
            if not self._pulse.isActive():
                self._pulse.start(50)
        else:
            self._pulse.stop()

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        self._sync_timer()

    def hideEvent(self, e) -> None:  # noqa: N802
        self._pulse.stop()
        super().hideEvent(e)

    def _map(self) -> tuple[float, float, float]:
        scale = min(self.width() / W, self.height() / H)
        return scale, (self.width() - W * scale) / 2, (self.height() - H * scale) / 2

    def _part_at(self, x: float, y: float) -> str | None:
        scale, ox, oy = self._map()
        px, py = (x - ox) / scale, (y - oy) / scale
        best, best_d = None, 1e9
        for key, r in PART_BOXES.items():
            if r.adjusted(-8, -8, 8, 8).contains(px, py):
                d = math.hypot(px - r.center().x(), py - r.center().y())
                if d < best_d:
                    best, best_d = key, d
        return best

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        key = self._part_at(e.position().x(), e.position().y())
        if key != self._hover:
            self._hover = key
            self.update()
        if key is None:
            QToolTip.hideText()

    def leaveEvent(self, e) -> None:  # noqa: N802
        if self._hover is not None:
            self._hover = None
            self.update()
        super().leaveEvent(e)

    def paintEvent(self, e) -> None:  # noqa: N802
        super().paintEvent(e)
        if not self.missing and self._hover is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        scale, ox, oy = self._map()
        p.translate(ox, oy)
        p.scale(scale, scale)
        wave = 0.5 + 0.5 * math.sin((time.monotonic() - self._t0) * 2.8)
        alpha = 0.3 if theme.REDUCED_MOTION else 0.12 + 0.3 * wave  # a slow breath, never a flash
        for key in self.missing:
            r = PART_BOXES[key].adjusted(-6, -6, 6, 6)
            col = QColor(theme.TEXT)
            col.setAlphaF(alpha)
            p.setPen(QPen(col, 1.6))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r, min(r.width(), r.height()) / 2, min(r.width(), r.height()) / 2)
        if self._hover is not None:
            r = PART_BOXES[self._hover]
            text = NAMES.get(self._hover, self._hover)
            if self._hover in ("l2", "r2", "l1", "r1"):
                text = self._hover.upper()
            f = theme.ui_font(14)
            p.setFont(f)
            tw = p.fontMetrics().horizontalAdvance(text) + 8
            above = r.center().y() > 150
            y = r.top() - 30 if above else r.bottom() + 8
            tr = QRectF(r.center().x() - tw / 2, y, tw, 22)
            p.setPen(QColor(theme.TEXT))
            p.drawText(tr, Qt.AlignmentFlag.AlignCenter, text)
        p.end()


class ButtonsPage(QWidget):
    def __init__(self, hub: ControllerHub) -> None:
        super().__init__()
        self.hub = hub
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 22, 0, 8)  # air under the health note (#30), no reserved top line (#5)
        lay.setSpacing(6)
        # one centred column, all close together: drawing → counter → instruction → verdict (UX explore #19)
        self.ctrl = LabelledConstellation()
        lay.addWidget(Cropped(self.ctrl), 1)
        self.count = label("0 / 19", "eyebrow")
        lay.addWidget(self.count)
        self.instruction = label("", "instruction")  # the bounce test's prompt; its idle line is the counter above
        slot, _idle = status_slot(self.instruction)
        self.flash = StatusFlash(self.instruction)
        lay.addWidget(slot)
        self.bounce_result = QLabel("")
        self.bounce_result.setMinimumHeight(28)  # reserved for the verdict (opacity only)
        self.bounce_detail = prose("", "muted", 600, align=Qt.AlignmentFlag.AlignHCenter)
        self.bounce_detail.setMinimumHeight(46)  # a line reserved, so a short explanation moves nothing
        lay.addWidget(self.bounce_result, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addWidget(centred(self.bounce_detail))

        self.bounce_btn = Pill("Check bounce")
        reset = Pill("Reset")
        reset.setObjectName("secondary")
        reset.clicked.connect(self.reset_all)
        self.actions = actions_bar(reset, self.bounce_btn)

        self.bounce_btn.clicked.connect(self.toggle_bounce)
        self._bounce: ButtonTracker | None = None
        self._cue = CueFlow(hub, "buttons_bounce")  # optional light-bar guidance (Settings ▸ Light cues)
        self._seen: set[str] = set()
        self.progress = self.count  # compatibility (tools/tests read .progress)
        self.reset_all()
        hub.state.connect(self.on_state)
        hub.connected.connect(lambda _i: self.flash.clear_flash())
        self.refresh = QTimer(self)
        self.refresh.timeout.connect(self._refresh_counts)  # 5×/s while the page is shown, never otherwise

    def _say(self, text: str, flash: bool = False) -> None:
        self.flash.say(text, flash)

    RESERVE_BIAS = 36  # px: the rows reserved below the content (results, explanation) are empty at rest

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
        self.flash.clear_flash()  # a one-off message doesn't wait for you (UX audit P2-4)
        self.refresh.start(200)
        self._refresh_counts()

    def hideEvent(self, e) -> None:  # noqa: N802
        self.refresh.stop()
        self._cue.end()  # leaving the page puts the light back
        super().hideEvent(e)

    def reset_all(self) -> None:
        self._seen = set()
        if hasattr(self, "ctrl"):
            self.ctrl.reset()
        self.hub.buttons.reset()
        self._update_progress()

    def _update_progress(self) -> None:
        done = len(self._seen)
        # nothing pressed yet: the counter itself says what to do (the bottom-left hint is gone, owner 2026-12-13)
        text = ("PRESS EVERY BUTTON ONCE" if done == 0 else f"{done} / {len(BUTTONS)} TESTED" if done < len(BUTTONS)
                else "ALL 19 WORK")
        if self.count.text() != text:
            self.count.setText(text)
        left = [key for key, _name in BUTTONS if key not in self._seen]
        self.ctrl.set_missing(left if done else [])  # the last few untested parts pulse on the drawing
        tip = self._details()
        if 0 < len(left) <= 4:
            tip = "Still to press: " + ", ".join(NAMES[k] for k in left) + ("\n" + tip if tip else "")
        self.count.setToolTip(tip)

    def _details(self) -> str:
        rows = []
        for key, st in sorted(self.hub.buttons.snapshot().items()):
            flags = (" · bounced" if st.chatter else "") + (" · too short" if st.too_short else "")
            rows.append(f"{NAMES.get(key, key)}: ×{st.presses}, avg {st.mean_ms:.0f} ms{flags}")
        return "\n".join(rows)

    def _refresh_counts(self) -> None:
        for key, st in self.hub.buttons.snapshot().items():
            if st.presses and key in NAMES:
                self._seen.add(key)
        self._update_progress()
        if self._bounce is not None:  # live: which button it hears and how many taps, so a wrong button shows at once
            stats = {k: v for k, v in self._bounce.snapshot().items() if v.presses}
            if not stats:
                return
            key = max(stats, key=lambda k: stats[k].presses)
            name = WORDS.get(key, NAMES.get(key, key))
            others = [k for k in stats if k != key and stats[k].presses >= 2]
            if others:
                other = WORDS.get(others[0], NAMES.get(others[0], others[0]))
                self._say(f"Tap only one button: it hears {name} and {other}.")
                self._cue.show("go")
            else:
                self._say(f"Tap {name} about {CHATTER_TAPS} times.   {stats[key].presses}")
                # blue while tapping; red (hands off) once there are enough taps to judge
                self._cue.show("stop" if stats[key].presses >= CHATTER_TAPS else "go")

    def on_state(self, s: ControllerState) -> None:
        if not self.isVisible():
            return  # hidden page: skip per-frame UI work
        self.ctrl.set_state(s)

    def toggle_bounce(self) -> None:
        if self._bounce is None:
            self._bounce = ButtonTracker()
            self.hub.add_listener(self._bounce.feed)
            self._cue.begin("ready")  # white: get ready; blue at the first tap
            self.bounce_btn.setText("Done")
            self._say(f"Tap one button {CHATTER_TAPS} times.")
            clear_badge(self.bounce_result)
            self._detail("")
            return
        tracker, self._bounce = self._bounce, None
        self.hub._listeners.remove(tracker.feed)
        self.bounce_btn.setText("Check bounce")
        self._say("")
        stats = tracker.snapshot()
        if not stats:
            self._cue.end()
            self._say("No button was tapped.", flash=True)
            return
        key = max(stats, key=lambda k: stats[k].presses)  # the button you were testing
        name = WORDS.get(key, NAMES.get(key, key))
        verdict, text = chatter_summary(name, CHATTER_TAPS, stats[key])
        others = [k for k in stats if k != key and stats[k].presses >= 2]
        if others and verdict != "bad":  # a second button was heard: the test is void, not "worth a look"
            verdict = "watch"
            text = f"{name} and {WORDS.get(others[0], NAMES.get(others[0], others[0]))} were both tapped."
        # "watch" here always means "not enough to judge": say retest, like the other pages (UX explore #19)
        verdict_badge(self.bounce_result, verdict, {"good": f"{name} · clean",
                                                    "watch": f"{name} · retest",
                                                    "bad": f"{name} · bouncing"}[verdict])
        if verdict == "watch":
            self._cue.end()  # a retest is no result: no green
        else:
            self._cue.done()
        diag = cz.for_button(name, verdict, text)  # hardware or not (§53)
        plain = {"good": "Every tap counted once.", "watch": "Not enough to judge. Tap just one button, then check "
                 "again.", "bad": "Some taps counted twice."}[verdict]
        if diag.cause is cz.Cause.HARDWARE:
            plain += " Cleaning the contact can help; a worn one needs replacing."
        self._detail(plain)
        self.bounce_result.setToolTip(text)  # the tap counts, for those who want them (UX audit P2-13)
        if verdict != "watch":  # "watch" here means "retest", not a finding: only a clear result goes on record
            from ...health import issues

            issues.report_result(self.hub, f"button:{key}:bounce", verdict,
                                 f"{name} is bouncing" if verdict == "bad" else f"{name} clean in the bounce test",
                                 text, "buttons_test")

    def _detail(self, text: str) -> None:
        """The explanation under the verdict gets the height it needs; the controller drawing above gives way
        (it was squeezed to one cut-off line at 1280×820: UX audit P2-6). Two lines are always reserved."""
        set_prose(self.bounce_detail, text)
        w = min(600, max(200, self.width() - 40))
        self.bounce_detail.setMinimumHeight(max(46, self.bounce_detail.heightForWidth(w)) if text else 46)
