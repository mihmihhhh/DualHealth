"""Buttons: the controller on the stage, one number underneath. The bounce test detects which button you tap."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from ...diagnostics import cause as cz
from ...diagnostics.buttons import ButtonTracker, chatter_summary
from ...protocol.input_report import ControllerState
from ..design import Pill
from ..hub import ControllerHub
from ..widgets.glyphs import InputConstellation
from .common import actions_bar, clear_badge, hint, label, prose, set_prose, verdict_badge
from .haptics import RESULT_WORDS, StatusFlash, centred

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


class ButtonsPage(QWidget):
    def __init__(self, hub: ControllerHub) -> None:
        super().__init__()
        self.hub = hub
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 8, 0, 8)
        lay.setSpacing(6)
        self.instruction = label("", "instruction")
        self.instruction.setMinimumHeight(36)  # one 18 px line, so text appearing moves nothing
        self.flash = StatusFlash(self.instruction)
        lay.addWidget(self.instruction)
        self.ctrl = InputConstellation()
        lay.addWidget(self.ctrl, 1)
        self.count = label("0 / 19", "eyebrow")
        lay.addWidget(self.count)
        self.missing = label("", "faint")
        self.missing.setMinimumHeight(20)  # reserved: the "still to press" line appearing moves nothing
        lay.addWidget(self.missing)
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
        self.hint = hint("Press every button once; untested ones stay dim.\nHold L1 or R1 to change page.")

        self.bounce_btn.clicked.connect(self.toggle_bounce)
        self._bounce: ButtonTracker | None = None
        self._seen: set[str] = set()
        self.progress = self.count  # compatibility (tools/tests read .progress)
        self.reset_all()
        hub.state.connect(self.on_state)
        hub.connected.connect(lambda _i: self.flash.clear_flash())
        self.refresh = QTimer(self)
        self.refresh.timeout.connect(self._refresh_counts)  # 5×/s while the page is shown, never otherwise

    def _say(self, text: str, flash: bool = False) -> None:
        self.flash.say(text, flash)

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        self.flash.clear_flash()  # a one-off message doesn't wait for you (UX audit P2-4)
        self.refresh.start(200)
        self._refresh_counts()

    def hideEvent(self, e) -> None:  # noqa: N802
        self.refresh.stop()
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
        left = [name for key, name in BUTTONS if key not in self._seen]
        self.missing.setText(("Still to press:  " + "   ".join(left)) if 0 < len(left) <= 4 else "")
        self.count.setToolTip(self._details())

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
            else:
                self._say(f"Tap {name} about {CHATTER_TAPS} times.   {stats[key].presses}")

    def on_state(self, s: ControllerState) -> None:
        if not self.isVisible():
            return  # hidden page: skip per-frame UI work
        self.ctrl.set_state(s)

    def toggle_bounce(self) -> None:
        if self._bounce is None:
            self._bounce = ButtonTracker()
            self.hub.add_listener(self._bounce.feed)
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
            self._say("No button was tapped.", flash=True)
            return
        key = max(stats, key=lambda k: stats[k].presses)  # the button you were testing
        name = WORDS.get(key, NAMES.get(key, key))
        verdict, text = chatter_summary(name, CHATTER_TAPS, stats[key])
        verdict_badge(self.bounce_result, verdict, {"good": f"{name} · clean",
                                                    "watch": f"{name} · {RESULT_WORDS['watch']}",
                                                    "bad": f"{name} · bouncing"}[verdict])
        diag = cz.for_button(name, verdict, text)  # hardware or not (§53)
        plain = {"good": "Every tap counted once.", "watch": "A few taps counted more than once. Check it again.",
                 "bad": "Some taps counted twice."}[verdict]
        if diag.cause is cz.Cause.HARDWARE:
            plain += " Cleaning the contact can help; a worn one needs replacing."
        self._detail(plain)
        self.bounce_result.setToolTip(text)  # the tap counts, for those who want them (UX audit P2-13)

    def _detail(self, text: str) -> None:
        """The explanation under the verdict gets the height it needs; the controller drawing above gives way
        (it was squeezed to one cut-off line at 1280×820: UX audit P2-6). Two lines are always reserved."""
        set_prose(self.bounce_detail, text)
        w = min(600, max(200, self.width() - 40))
        self.bounce_detail.setMinimumHeight(max(46, self.bounce_detail.heightForWidth(w)) if text else 46)
