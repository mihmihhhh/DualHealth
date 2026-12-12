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
from .common import actions_bar, clear_badge, hint, label, verdict_badge

BUTTONS = [
    ("cross", "✕"), ("circle", "○"), ("square", "□"), ("triangle", "△"),
    ("dpad_up", "D-pad up"), ("dpad_down", "D-pad down"), ("dpad_left", "D-pad left"), ("dpad_right", "D-pad right"),
    ("l1", "L1"), ("r1", "R1"), ("l2", "L2"), ("r2", "R2"),
    ("l3", "L3"), ("r3", "R3"), ("create", "Create"), ("options", "Options"),
    ("ps", "PS"), ("touchpad", "Touchpad click"), ("mute", "Mute"),
]
NAMES = dict(BUTTONS)
CHATTER_TAPS = 20


class ButtonsPage(QWidget):
    def __init__(self, hub: ControllerHub) -> None:
        super().__init__()
        self.hub = hub
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 8, 0, 8)
        lay.setSpacing(6)
        self.instruction = label("", "instruction")
        self.instruction.setMinimumHeight(28)
        lay.addWidget(self.instruction)
        self.ctrl = InputConstellation()
        lay.addWidget(self.ctrl, 1)
        self.count = label("0 / 19", "eyebrow")
        lay.addWidget(self.count)
        self.missing = label("", "faint")
        lay.addWidget(self.missing)
        self.bounce_result = QLabel("")
        self.bounce_detail = label("", "muted")
        self.bounce_detail.setMaximumWidth(620)
        lay.addWidget(self.bounce_result, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addWidget(self.bounce_detail, 0, Qt.AlignmentFlag.AlignHCenter)

        self.bounce_btn = Pill("Bounce test")
        reset = Pill("Reset")
        reset.setObjectName("secondary")
        reset.clicked.connect(self.reset_all)
        self.actions = actions_bar(reset, self.bounce_btn)
        self.hint = hint("Press every button once.\nUntested ones stay dim.")

        self.bounce_btn.clicked.connect(self.toggle_bounce)
        self._bounce: ButtonTracker | None = None
        self._seen: set[str] = set()
        self.progress = self.count  # compatibility (tools/tests read .progress)
        self.reset_all()
        hub.state.connect(self.on_state)
        self.refresh = QTimer(self)
        self.refresh.timeout.connect(self._refresh_counts)  # 5×/s while the page is shown, never otherwise

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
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
        text = f"{done} / {len(BUTTONS)} TESTED" if done < len(BUTTONS) else "ALL 19 WORK"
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

    def on_state(self, s: ControllerState) -> None:
        if not self.isVisible():
            return  # hidden page: skip per-frame UI work
        self.ctrl.set_state(s)

    def toggle_bounce(self) -> None:
        if self._bounce is None:
            self._bounce = ButtonTracker()
            self.hub.add_listener(self._bounce.feed)
            self.bounce_btn.setText("Done")
            self.instruction.setText(f"Tap one button {CHATTER_TAPS} times.")
            clear_badge(self.bounce_result)
            self.bounce_detail.setText("")
            return
        tracker, self._bounce = self._bounce, None
        self.hub._listeners.remove(tracker.feed)
        self.bounce_btn.setText("Bounce test")
        self.instruction.setText("")
        stats = tracker.snapshot()
        if not stats:
            self.bounce_detail.setText("No button was tapped.")
            return
        key = max(stats, key=lambda k: stats[k].presses)  # the button you were testing
        verdict, text = chatter_summary(NAMES.get(key, key), CHATTER_TAPS, stats[key])
        verdict_badge(self.bounce_result, verdict, {"good": f"{NAMES.get(key, key)} · clean",
                                                    "watch": f"{NAMES.get(key, key)} · check again",
                                                    "bad": f"{NAMES.get(key, key)} · Bouncing"}[verdict])
        diag = cz.for_button(NAMES.get(key, key), verdict, text)  # hardware or not (§53)
        self.bounce_detail.setText(text + (f"\n{diag.line()}" if diag.cause is cz.Cause.HARDWARE else ""))
