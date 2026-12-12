"""Help ▸ Questions (§48): the questions people actually ask, one short answer each, in plain words. Click (or press
✕ on the controller) a question to open it. The USB-or-Bluetooth table lives inside its answer."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from ..design import fade_in
from .common import label

QA = (
    ("What is the Overview showing?",
     "The rings tilt with your controller in real time. Underneath: whether the sticks rest at the centre, whether a "
     "calibration is saved, and how well the connection is doing. Checkup runs the full one-minute test; "
     "Internals only is the 4-second health check."),
    ("What does the Checkup grade mean?",
     "A is healthy, F means several things need attention. One broken part caps the grade at C, so a bad part can "
     "never hide behind lots of good ones. Anything you skipped shows as \"not checked\" and doesn't count."),
    ("What is stick drift, and can it be fixed?",
     "Drift is a stick that doesn't rest at the centre. If it always lands in the same off-centre spot, calibration "
     "fixes it for good (Sticks ▸ Fix). If it lands somewhere different every time, the spring inside is worn: "
     "calibration aims at the average and a small deadzone in your games hides the rest; the lasting fix is a new "
     "stick module."),
    ("Which calibration should I use?",
     "Quick fine-tune (hands off, 10 s) for a stick that rests slightly off. Centre from flicks for a stick that "
     "wanders after you use it. Recalibrate range if a stick can't reach its edges. Each one is temporary until you "
     "press Keep, and Undo puts the old one back."),
    ("Is calibrating safe?",
     "Yes. Every change is temporary until you choose Keep, and a restart of the controller drops it. Keep asks you "
     "to confirm and wants the USB cable, because a Bluetooth dropout in the middle of a save is the one real risk. "
     "Every calibration ever seen is remembered, so you can restore an earlier one."),
    ("Why does a stick flicker by 1 at rest?",
     "That's normal sensor noise, the same on brand-new controllers. Games ignore anything that small."),
    ("What are adaptive triggers, and why do mine feel stiff?",
     "L2 and R2 have small motors that push back against your finger. A game that crashed can leave them stiff: "
     "Help ▸ Triggers stay stiff resets them. The Triggers page tests both motors."),
    ("Vibration or haptics: what's the difference?",
     "The DualSense has two voice-coil actuators instead of old rumble motors, so it can play textures as well as "
     "buzz. The Haptics page tests both sides. HD haptics work over USB and Bluetooth; over Bluetooth on a Mac "
     "they're a little less smooth."),
    ("USB or Bluetooth, Mac or Windows: what works where?", None),  # the live comparison table
    ("Will my games work with it?",
     "Help ▸ Will games see it? checks this computer the way games do, and Check a game… reads a game's files to tell "
     "you whether it supports the DualSense as-is or needs Steam Input."),
    ("Does DualHealth replace Steam Input, DSX or DS4Windows?",
     "No. It works alongside them and never takes the controller away from your games."),
    ("What does the History and the health notes do?",
     "While DualHealth is open (or with background tracking on), it records drift, stuck or phantom buttons, knocks "
     "and battery health, quietly. A single line appears at the top only when something gets worse."),
    ("Can I use the app with the controller?",
     "Yes: L1 and R1 change page, the D-pad or left stick moves between buttons, ✕ presses, ○ goes back. "
     "It pauses while a test needs your buttons, like the Buttons page or the Checkup."),
    ("Does the controller's speaker work over Bluetooth?",
     "Over USB, fully. Over Bluetooth the controller can play sound sent in its own format, and on a Mac it came "
     "through clearly once a fault in the app's sound encoder was fixed (tested once). The app's speaker, headphone "
     "and microphone tests still use the cable. Windows is tested next."),
    ("The sounds are too loud or too quiet.",
     "Settings ▸ Volume has separate sliders for sounds and music (50 % is the designed level). Ctrl+M turns all "
     "sound off or on."),
)


class Question(QLabel):
    clicked = Signal()

    def __init__(self, text: str) -> None:
        super().__init__(f"＋  {text}")
        self.text_ = text
        self.setWordWrap(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        f = self.font()
        f.setWeight(QFont.Weight.Medium)
        self.setFont(f)
        self.setAccessibleName(text)

    def set_open(self, on: bool) -> None:
        self.setText(f"{'－' if on else '＋'}  {self.text_}")

    def mousePressEvent(self, _e) -> None:  # noqa: N802
        self.clicked.emit()

    def keyPressEvent(self, e) -> None:  # noqa: N802
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit()
            return
        super().keyPressEvent(e)


class Faq(QWidget):
    def __init__(self, hub) -> None:
        super().__init__()
        from .connection_compare import ConnectionCompare

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.items: list[tuple[Question, QWidget]] = []
        for q, a in QA:
            question = Question(q)
            answer = ConnectionCompare(hub) if a is None else label(a, "muted", Qt.AlignmentFlag.AlignLeft)
            answer.hide()
            question.clicked.connect(lambda qq=question, aa=answer: self.toggle(qq, aa))
            lay.addWidget(question)
            lay.addWidget(answer)
            self.items.append((question, answer))

    def toggle(self, question: Question, answer: QWidget) -> None:
        opening = not answer.isVisible()
        for q, a in self.items:  # one answer at a time keeps the list short
            q.set_open(False)
            a.hide()
        if opening:
            question.set_open(True)
            answer.show()
            fade_in(answer)
