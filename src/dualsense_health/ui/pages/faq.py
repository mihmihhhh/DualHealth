"""Help ▸ Questions (§48): the questions people actually ask, one short answer each, in plain words. Click (or press
✕ on the controller) a question to open it. The USB-or-Bluetooth table lives inside its answer."""

from __future__ import annotations

import sys

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QFont, QPainter
from PySide6.QtWidgets import QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from ... import edition
from ...i18n import tr
from .. import theme
from ..design import eased, fade_in, focus_ring, note_focus, run
from ..keys import key_text
from .games_check import help_prose


def by_system(mac: str, windows: str) -> str:
    """The answer for the computer it's read on: the Mac's wording stays on the Mac (§71)."""
    return mac if sys.platform == "darwin" else windows


QA = (
    (tr("What is DualHealth?"),
     tr("An all-in-one app for your PS5 DualSense.\n\n"
        "Health check: it tests every part, from the sticks and triggers to the speaker and touchpad, and keeps a "
        "history of how the controller is doing over time.\n\n"
        "Calibration: it fixes stick drift and range. Every change is temporary until you press Keep.")
     + "\n\n"
     + by_system(tr("Compatibility is Windows only. Mac games already understand the DualSense, so the Mac doesn't "
                    "need it."),
                 tr("Compatibility: it lets games that don't know the DualSense see it as an Xbox or PS4 "
                    "controller."))),
    (tr("What is the Overview showing?"),
     tr("A 3D model of your controller that shows what yours does: buttons, sticks, triggers and lights. Drag to "
        "turn it and scroll to zoom. The buttons at the bottom right change the view, the lighting and the light "
        "bar, and Tilt lets the model lean with your real controller.\n\n"
        "Underneath you see three things: whether the sticks rest at the centre, whether a calibration is saved, and "
        "how well the connection is doing.\n\n"
        "Checkup runs the full one-minute test. Internals only is the quick 5-second health check.")),
    (tr("What does the Checkup grade mean?"),
     tr("A means healthy. F means several things need attention.\n\n"
        "One broken part caps the grade at C, so a bad part can never hide behind lots of good ones.\n\n"
        "Anything you skipped shows as \"not checked\" and doesn't count.")),
    (tr("Is it broken, or can the app fix it?"),
     tr("Every check ends with \"Hardware or not?\". It gives one of four answers:\n\n"
        "Fixable here: a calibration, a restart or a setting sorts it, and it says which.\n\n"
        "Not the controller: the cable, Bluetooth, the computer or another app.\n\n"
        "Hardware: a part is worn or broken, like a stick that sits far off centre on its own, a button that "
        "bounces, or a motor that doesn't move. No setting fixes that; the part needs a repair.\n\n"
        "Not sure yet: repeat the test as it says.")),
    (tr("What is stick drift, and can it be fixed?"),
     tr("Drift is a stick that doesn't rest at the centre.\n\n"
        "If it always lands in the same off-centre spot, calibration fixes it for good (Sticks ▸ Fix).\n\n"
        "If it lands somewhere different every time, the spring inside is worn. Calibration aims at the average, and "
        "a small deadzone in your games hides the rest. The lasting fix is a new stick module.")),
    (tr("Which calibration should I use?"),
     tr("Pick by what the stick does (Sticks ▸ Fix):\n\n"
        "1. Recalibrate centre: it rests off-centre. Start here; it needs the USB cable.\n"
        "2. Quick fine-tune (hands off, 10 seconds): it rests only slightly off.\n"
        "3. Centre from flicks: it wanders after you use it.\n"
        "4. Recalibrate range: it can't reach its edges.\n\n"
        "Each one is temporary until you press Keep. Undo puts the old one back, and Restore an earlier calibration "
        "brings back any one the app has seen.")),
    (tr("Is calibrating safe?"),
     tr("Yes. Every change is temporary until you choose Keep, and restarting the controller drops it.\n\n"
        "Keep asks you to confirm and wants the USB cable, because a Bluetooth dropout in the middle of a save is "
        "the one real risk.\n\n"
        "Every calibration the app has seen is remembered, so you can restore an earlier one.")),
    (tr("Why does a stick flicker by 1 at rest?"),
     tr("That's normal sensor noise, the same on brand-new controllers.\n\n"
        "Games ignore anything that small.")),
    (tr("What are adaptive triggers, and why do mine feel stiff?"),
     tr("L2 and R2 have small motors that push back against your finger.\n\n"
        "A game that crashed can leave them stiff. Open Help ▸ Triggers stay stiff, or it keeps vibrating, and press "
        "Reset triggers and vibration.\n\n"
        "The Triggers page tests both motors.")),
    (tr("Vibration or haptics: what's the difference?"),
     tr("The DualSense has two precise vibration units instead of old rumble motors, so it can play textures as well "
        "as buzz. The Haptics page tests both sides.")
     + "\n\n"
     + by_system(tr("HD haptics work over USB and Bluetooth. Over Bluetooth on a Mac they are a little less smooth."),
                 tr("HD haptics work over USB and Bluetooth. On a Mac, Bluetooth makes them a little less smooth; on "
                    "Windows they come through in full (measured on a Windows PC)."))),
    (tr("USB or Bluetooth, Mac or Windows: what works where?"), None),  # the live comparison table
    (tr("Turning it off, using it with another device, and a full reset"),
     tr("To turn it off, hold PS for 10 seconds. Over Bluetooth you can also use Settings ▸ Your controller ▸ Turn off "
        "controller.\n\n"
        "It reconnects to the last device it was paired with. To pair a new one, hold Create (the small button left of "
        "the touchpad) and PS until the light bar flashes quickly, then pick DualSense Wireless Controller in that "
        "device's Bluetooth settings.\n\n"
        "For a full reset, find the small hole on the back, next to the SONY lettering. Push a pin in and hold it for "
        "5 seconds, then reconnect with the USB cable and press PS.")),
    (tr("Will my games work with it?"),
     tr("Help ▸ Will games see it? checks this computer the way games do.\n\n"
        "Check a game… reads a game's files and tells you whether it supports the DualSense as it is, or needs "
        "Steam Input.")),
    (tr("Does it work with Steam Input, DSX or DS4Windows?"),
     tr("Yes. They translate the controller for your games; DualHealth checks its health. They run side by side: "
        "DualHealth only reads your controller and never takes it away from your games, unless you turn on "
        "Hide the DualSense from games on the Compatibility page (Windows, needs HidHide).\n\n"
        "If a test looks wrong while one of them runs (Steam Input can take over rumble, triggers or the light), close "
        "it and test again.")),
    (tr("Compatibility: playing as Xbox or PS4"),
     by_system(tr("Compatibility is Windows only. There it lets games that don't know the DualSense see an Xbox or PS4 "
                 "controller. Mac games already understand the DualSense, so there is nothing to switch on here."),
               tr("Some games don't understand the DualSense. The translator, on the Compatibility page, makes "
                  "them see it as an Xbox controller or, if you pick PS4, as a PS4 controller. It is off until you "
                  "switch it on, and then keeps working after you close the window, until you turn it off there. If "
                  "it ever can't carry on without the window, DualHealth asks before closing.\n\n"
                  "Xbox or PS4: pick Xbox for games made for Xbox controllers, and PS4 for games that know "
                  "the PS4 controller but not the DualSense. In PS4 mode games get your own buttons, the touchpad, "
                  "motion and the light bar. Adaptive triggers stay off in both.\n\n"
                  "Anti-cheat: not fully tested. Games with strict anti-cheat may block a virtual controller or flag "
                  "your account. Using it with them is up to you.\n\n"
                  "One controller or two: most games see only the translated one. A game that also reads the "
                  "DualSense directly, or Steam with Steam Input on, may show two. HidHide (optional) hides the "
                  "DualSense from games.\n\n"
                  "What it needs: the ViGEmBus driver (required) and HidHide (optional, for those games), which you "
                  "install yourself from their makers' pages. DualHealth installs nothing: it only shows what is "
                  "already on this PC and where to get the rest.\n\n"
                  "In Xbox mode, PS is the Xbox Guide button: Windows may open the Game Bar."))),
    (tr("What do the History and the health notes do?"),
     tr("While DualHealth is open, or with background tracking on, it quietly records drift, stuck or phantom "
        "buttons, knocks and battery health.\n\n"
        "A single line appears at the top only when something gets worse.")),
    (tr("What are light cues?"),
     tr("An optional help during tests: the controller's light bar tells you what to do. White means get ready, blue "
        "means go, red means hands off, green means done.\n\n"
        "Turn it on from a test page's menu (Fix, More or Feel) or in Settings. It unlocks once you have confirmed in "
        "Sound & light that the side lights show their colours.")),
    (tr("Can I use the app with the controller?"),
     tr("Yes. Here is how:\n\n"
        "1. L1 and R1 change page. On the Buttons page, hold them for a second.\n"
        "2. Options opens the page list; the D-pad moves in it.\n"
        "3. The D-pad moves between buttons. The sticks never move anything.\n"
        "4. Cross presses, Circle goes back.\n\n"
        "It pauses while a test needs your buttons, like the Buttons page or the Checkup.")),
    (tr("Are there keyboard shortcuts?"),
     tr("Yes.\n\n"
        "1. Ctrl+1 to Ctrl+9 open the pages, Overview to Help (Cmd instead of Ctrl on a Mac).\n"
        "2. Ctrl+, opens Settings.\n"
        "3. Ctrl+M turns all sound off or on.\n"
        "4. Esc closes the page list or a note, cancels a running calibration, and ends Move light.\n"
        "5. L opens the lighting presets on the Overview.")),
    (tr("Does the controller's speaker work over Bluetooth?"),
     tr("Over USB, fully.\n\n"
        "Over Bluetooth the controller can play sound sent in its own format. On a Mac it came through clearly "
        "(tested once) after a fault in the app's sound encoder was fixed.")
     + "\n\n"
     + by_system(tr("The app's speaker, headphone and microphone tests still use the cable."),
                 tr("The app's speaker, headphone and microphone tests still use the cable. On Windows the Bluetooth "
                    "speaker came through clearly too (tested once)."))),
    (tr("The sounds are too loud or too quiet."),
     tr("Settings ▸ Sound has separate sliders for sounds and music (50 % is the designed level).")
     + "\n\n"
     + key_text(tr("Ctrl+M turns all sound off or on."))),
)

def lite_qa(qa: tuple) -> tuple:
    """DualHealth Lite has no Overview and no 3D controller: the first answer says what the Checkup page shows, and the
    shortcut answer names the pages (and the lights) as they are there. The other answers are the same."""
    out = []
    for question, answer in qa:
        if question == tr("What is the Overview showing?"):
            question = tr("What does the Checkup page show?")
            answer = tr("Three things at a glance: whether the sticks rest at the centre, whether a calibration is "
                        "saved, and how well the connection is doing.\n\n"
                        "Checkup runs the full one-minute test. Internals only is the quick 5-second health check.\n\n"
                        "The light bar, player lights and mute light are under Lights on the Sound & light page.")
        elif question == tr("Are there keyboard shortcuts?"):
            answer = tr("Yes.\n\n"
                        "1. Ctrl+1 to Ctrl+9 open the pages, Sticks to Help (Cmd instead of Ctrl on a Mac).\n"
                        "2. Ctrl+, opens Settings.\n"
                        "3. Ctrl+M turns all sound off or on.\n"
                        "4. Esc closes the page list or a note, and cancels a running calibration.")
        out.append((question, answer))
    return tuple(out)


if edition.lite():
    QA = lite_qa(QA)


GLYPH_W = 24  # the ＋/－ column; answers start at the same x as the question text (one left edge)
MEASURE = 560  # px: questions and answers share the same right edge too
ROW_PAD = 9  # px above and below a question: the same gap between every pair of questions
ANSWER_GAP = 14  # px after an open answer, before the next question


class Question(QWidget):
    """A question row: a fixed glyph column and the text beside it, so a question that wraps keeps a straight left
    edge and the answer lines up with the text (UX audit: Help readability)."""

    clicked = Signal()

    def __init__(self, text: str) -> None:
        super().__init__()
        self.text_ = text
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, ROW_PAD, 0, ROW_PAD)
        lay.setSpacing(0)
        self.glyph = QLabel("＋")
        self.glyph.setObjectName("muted")
        self.glyph.setFixedWidth(GLYPH_W)
        self.glyph.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.text = QLabel(text)
        self.text.setWordWrap(True)
        self.text.setMaximumWidth(MEASURE - GLYPH_W)
        f = self.text.font()
        f.setWeight(QFont.Weight.Medium)
        self.text.setFont(f)
        for w in (self.glyph, self.text):
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        lay.addWidget(self.glyph)
        lay.addWidget(self.text, 1)
        lay.addStretch(0)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(text)

    def set_open(self, on: bool) -> None:
        self.glyph.setText("－" if on else "＋")

    def mousePressEvent(self, _e) -> None:  # noqa: N802
        self.clicked.emit()

    def keyPressEvent(self, e) -> None:  # noqa: N802
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit()
            return
        super().keyPressEvent(e)

    def focusInEvent(self, e) -> None:  # noqa: N802
        super().focusInEvent(e)
        note_focus(self, e)

    def focusOutEvent(self, e) -> None:  # noqa: N802
        super().focusOutEvent(e)
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        focus_ring(p, QRectF(self.rect()).adjusted(-6, 2, 6, -2), 10, self)


class Faq(QWidget):
    def __init__(self, hub) -> None:
        super().__init__()
        from .connection_compare import ConnectionCompare

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.items: list[tuple[Question, QWidget]] = []
        for q, a in QA:
            question = Question(q)
            if a is None:
                answer = ConnectionCompare(hub)
            else:
                answer = help_prose(a, "muted", MEASURE)
            # the answer starts under the question's text and leaves room before the next question
            m = answer.contentsMargins()
            answer.setContentsMargins(GLYPH_W, m.top(), 0, ANSWER_GAP)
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
            QTimer.singleShot(0, lambda: self.reveal(question, answer))

    def reveal(self, question: QWidget, answer: QWidget) -> None:
        """An answer that opens below the fold scrolls into view, so a click is never silent (UX explore #1)."""
        if answer.isVisible():
            reveal_in_scroll(self, question, answer)


def reveal_in_scroll(owner: QWidget, first: QWidget, last: QWidget) -> None:
    """Scroll the page that holds `owner` so `first`..`last` is in view: all of it when it fits the window, else its
    top (`first`) at the top edge. A smooth glide, a plain jump with reduced motion. Nothing moves when it is already
    in view."""
    area = owner.parentWidget()
    while area is not None and not isinstance(area, QScrollArea):
        area = area.parentWidget()
    if area is None:
        return
    body = area.widget()
    body.layout().activate()  # the open part's height must be counted before the scroll range is read
    bar = area.verticalScrollBar()
    view = area.viewport().height()
    top = first.mapTo(body, first.rect().topLeft()).y() - 14
    bottom = last.mapTo(body, last.rect().bottomLeft()).y() + 14
    here = bar.value()
    if bottom - top > view or top < here:
        target = top
    elif bottom > here + view:
        target = bottom - view
    else:
        return
    target = max(0, target)
    if theme.REDUCED_MOTION:
        bar.setValue(target)
        return
    anim = getattr(area, "_reveal_anim", None)
    if anim is None:
        anim = area._reveal_anim = eased(area, lambda v: bar.setValue(round(v)), theme.DURATION)
    run(anim, float(here), float(target))  # the range may still be growing: setValue follows it each step
