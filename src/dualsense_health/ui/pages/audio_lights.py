"""Audio and lights: the speaker, the headphone jack, the microphone, the lightbar, the five player LEDs and the
mute LED. One calm stage, three outlines: a speaker that sends out rings, the lights as outlines that fill with the
live colour, a microphone with a level meter.

- Check (primary) = the automatic speaker → microphone test: no human judgement.
- Audio ⌃ / Lights ⌃ = the tests that need your ears and eyes ("Did you hear it?").
- Speaker, headphone and microphone tests need the USB cable (over Bluetooth the audio would travel in output report
  0x32/0x34, not implemented yet). Lights and the mute LED use the same output block on both transports.
- Everything is put back: leaving the page, unplugging, closing the app or a failed test stops the sound, releases the
  speaker routing and restores the lights (diagnostics/audio.py, diagnostics/lights.py).
"""

from __future__ import annotations

import math
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPainterPathStroker, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QStackedLayout, QVBoxLayout, QWidget

from ...diagnostics import audio, lights
from ...diagnostics.sticks import Verdict
from ...i18n import mark, store, tr
from ...lights import palette
from ...sound import player
from .. import theme
from ..design import Chip, Pill, StepDots, glow, mix
from ..hub import ControllerHub
from ..widgets.lightbar_row import LightBarRow
from ..widgets.lightbar_row import bus as lightbar_bus
from .common import actions_bar, menu_pill, status_slot
from .haptics import RESULT_WORDS, StatusFlash

TICK_MS = 33
MIC_DB_FLOOR, MIC_DB_SPAN = -66.0, 50.0  # meter: -66 dBFS = empty, -16 dBFS = full
MUTE_ORANGE = "#FF9F1C"
METER_SEGMENTS = 14
USB_ONLY = tr("Speaker, headphone and microphone checks need the USB cable.")  # BT_MESSAGE minus the report numbers
IDLE_LINE = tr("Pick a test from Audio or Lights")
IDLE_NEEDS_CABLE = tr("Tests need the USB cable")  # the idle line when the sound checks can't run over Bluetooth
ICONS_MAX_W = 900  # the three icons sit in one centred block, never spread across a wide window (Mac UX #17)
PERMANENT = (audio.SIM_MESSAGE,)  # causes no cable or wait can fix: the "Check sound" button goes, not greys out


def icon_xs(width: float) -> tuple[float, float, float]:
    """Centres of the speaker, lights and microphone: equal gaps inside a block at most ICONS_MAX_W wide."""
    block = min(width, ICONS_MAX_W)
    gap = block * 0.32
    mid = width / 2
    return mid - gap, mid, mid + gap


def meter_fraction(level: float) -> float:
    return max(0.0, min(1.0, (audio.to_db(level) - MIC_DB_FLOOR) / MIC_DB_SPAN))


class AudioLightsView(QWidget):
    """Speaker · lights · microphone, as outlines. Pure drawing: the page sets the fields and calls tick()."""

    def __init__(self) -> None:
        super().__init__()
        self.setLayoutDirection(Qt.LayoutDirection.LeftToRight)  # physical: never mirrored (RTL)
        self.speaker_on = False  # rings travel outwards while the speaker plays
        self.jack = False  # something is plugged into the 3.5 mm jack
        self.lightbar: tuple[int, int, int] | None = None
        self.leds = 0  # 5-bit mask
        self.mute_led = 0  # 0 off, 1 on, 2 pulse
        self.mic_level = 0.0  # 0..1, already smoothed
        self.mic_live = False
        self._t0 = time.monotonic()
        self.setMinimumSize(560, 215)

    def set_lights(self, lightbar, leds, mute_led) -> None:
        self.lightbar, self.leds, self.mute_led = lightbar, leds or 0, mute_led or 0
        self.update()

    def feed_mic(self, level: float) -> None:
        v = meter_fraction(level)
        self.mic_level = v if v > self.mic_level else self.mic_level * 0.86 + v * 0.14

    def animating(self) -> bool:
        return self.speaker_on or self.mute_led == 2 or self.mic_live or self.mic_level > 0.01

    def tick(self) -> bool:
        """Advance one frame. Returns False when nothing moves any more (the page stops its timer)."""
        if not self.mic_live and self.mic_level > 0:
            self.mic_level = self.mic_level * 0.85 if self.mic_level > 0.01 else 0.0
        if self.isVisible():
            self.update()
        return self.animating()

    # ------------------------------------------------------------------------------------------ drawing
    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        cy = h * 0.46
        t = time.monotonic() - self._t0
        xs = icon_xs(w)
        self._speaker(p, QPointF(xs[0], cy), t)
        self._lights(p, QPointF(xs[1], cy), t)
        self._mic(p, QPointF(xs[2], cy))
        p.setFont(theme.label_font(11))
        p.setPen(QColor(theme.MUTED))
        for x, name in zip(xs, (tr("Speaker").upper(), tr("Lights").upper(), tr("Microphone").upper()), strict=True):
            p.drawText(QRectF(x - 100, cy + 100, 200, 20), Qt.AlignmentFlag.AlignCenter, name)

    def _speaker(self, p: QPainter, c: QPointF, t: float) -> None:
        body = QPainterPath()
        body.moveTo(c.x() - 40, c.y() - 13)
        body.lineTo(c.x() - 20, c.y() - 13)
        body.lineTo(c.x() + 6, c.y() - 34)
        body.lineTo(c.x() + 6, c.y() + 34)
        body.lineTo(c.x() - 20, c.y() + 13)
        body.lineTo(c.x() - 40, c.y() + 13)
        body.closeSubpath()
        mid = QPointF(c.x() + 6, c.y())
        if self.speaker_on:
            glow(p, mid, 110, theme.ACCENT, 0.16)
        for k in range(3):
            if self.speaker_on:
                phase = (t * 1.1 + k / 3) % 1.0
                radius, alpha = 20 + phase * 56, 0.55 * (1 - phase)
            else:
                radius, alpha = 22 + k * 17, 0.16
            col = QColor(theme.TEXT)
            col.setAlphaF(alpha)
            p.setPen(QPen(col, 1.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawArc(QRectF(mid.x() - radius, mid.y() - radius, radius * 2, radius * 2), -42 * 16, 84 * 16)
        p.setPen(QPen(QColor(theme.TEXT), 1.3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                      Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(body)
        # the 3.5 mm jack: a small ring, lit when something is plugged in
        j = QPointF(c.x(), c.y() + 66)
        p.setPen(QPen(QColor(theme.GLYPH_LIT if self.jack else theme.GLYPH), 1.2))
        p.setBrush(QColor(theme.ACCENT) if self.jack else Qt.BrushStyle.NoBrush)
        p.drawEllipse(j, 4.5, 4.5)

    def _lights(self, p: QPainter, c: QPointF, t: float) -> None:
        """The DualSense face as it really is: the touchpad, the lightbar as TWO strips curving down either side of
        it, the five player lights under it and the mute light below those."""
        pad = QRectF(c.x() - 78, c.y() - 74, 156, 82)
        lit = bool(self.lightbar and any(self.lightbar))
        col = QColor(*self.lightbar) if lit else QColor(theme.GLYPH)
        stroker = QPainterPathStroker()
        stroker.setWidth(5)
        stroker.setCapStyle(Qt.PenCapStyle.RoundCap)
        for side in (-1, 1):
            x = pad.left() - 13 if side < 0 else pad.right() + 13
            strip = QPainterPath(QPointF(x - 3 * side, pad.top() + 6))
            strip.cubicTo(QPointF(x + 2 * side, pad.top() + 30), QPointF(x + 1 * side, pad.bottom() - 6),
                          QPointF(x - 14 * side, pad.bottom() + 16))
            shape = stroker.createStroke(strip)
            if lit:
                glow(p, QPointF(x, pad.center().y() + 6), 70, col, 0.30)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(col)
            else:
                p.setPen(QPen(QColor(theme.GLYPH), 1.1))
                p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(shape)
        p.setPen(QPen(QColor(theme.GLYPH), 1.2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(pad, 14, 14)
        for i, bit in enumerate(lights.PLAYER_LED_BITS):
            centre = QPointF(c.x() + (i - 2) * 16, pad.bottom() + 22)
            on = bool(self.leds & bit)
            if on:
                glow(p, centre, 14, theme.GLYPH_LIT, 0.30)
            p.setPen(QPen(QColor(theme.GLYPH_LIT if on else theme.GLYPH), 1.1))
            p.setBrush(QColor(theme.GLYPH_LIT) if on else Qt.BrushStyle.NoBrush)
            p.drawEllipse(centre, 3.6, 3.6)
        m = QRectF(c.x() - 9, pad.bottom() + 46, 18, 6)  # the mute button's light is a short bar
        level = 0.0 if not self.mute_led else 1.0 if self.mute_led == 1 else 0.5 + 0.5 * math.sin(t * 5.0)
        if level > 0:
            glow(p, m.center(), 22, MUTE_ORANGE, 0.35 * level)
        p.setPen(QPen(mix(theme.GLYPH, MUTE_ORANGE, level), 1.1))
        fill = QColor(MUTE_ORANGE)
        fill.setAlphaF(level)
        p.setBrush(fill if level > 0 else Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(m, 3, 3)

    def _mic(self, p: QPainter, c: QPointF) -> None:
        live = self.mic_level > 0.02
        capsule = QRectF(c.x() - 14, c.y() - 58, 28, 56)
        p.setPen(QPen(QColor(theme.TEXT if live else theme.GLYPH_LIT), 1.3, Qt.PenStyle.SolidLine,
                      Qt.PenCapStyle.RoundCap))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(capsule, 14, 14)
        p.drawArc(QRectF(c.x() - 26, c.y() - 40, 52, 56), 200 * 16, 140 * 16)
        p.drawLine(QPointF(c.x(), c.y() + 16), QPointF(c.x(), c.y() + 26))
        # level meter: segments fill from the left
        lit = round(self.mic_level * METER_SEGMENTS)
        for i in range(METER_SEGMENTS):
            seg = QRectF(c.x() - 74 + i * 10.6, c.y() + 44, 7, 5)
            on = i < lit
            col = QColor(theme.ACCENT if on and i >= METER_SEGMENTS - 3 else theme.TEXT if on else theme.FAINT)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawRoundedRect(seg, 2, 2)


class AudioLightsPage(QWidget):
    def __init__(self, hub: ControllerHub) -> None:
        super().__init__()
        self.hub = hub
        self.tester = audio.AudioTester(hub)
        self.mute = audio.MuteButton()
        self._task: str | None = None
        self._seq: lights.LightSequence | None = None
        self._job: audio.Job | None = None
        self._ask_key: str | None = None
        self._jack_key: tuple | None = None
        self._limit = ""
        self._say_base = ""
        self._until = 0.0  # monotonic time a timed task ends
        self._question = ""

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 0)
        lay.setSpacing(6)
        # step dots for the light sequences; the slot keeps its height so showing them moves nothing (P3-12)
        self.dots = StepDots(4)
        self.dots.setVisible(False)
        dots_row = QHBoxLayout()
        dots_row.setContentsMargins(0, 0, 0, 0)
        dots_row.addStretch(1)
        dots_row.addWidget(self.dots)
        dots_row.addStretch(1)
        dots_slot = QWidget()
        dots_slot.setLayout(dots_row)
        dots_slot.setFixedHeight(10)
        lay.addWidget(dots_slot)
        self.view = AudioLightsView()
        lay.addWidget(self.view, 1)

        # ONE line under the hero (Mac UX #17, the other pages' rule): progress, results and findings use it, a quiet
        # idle line shows while it is empty, and an open question takes its place, never sits next to it. One slot of
        # fixed height, so the three icons above never move (UX audit N-11).
        self.status = QLabel("")
        self.status.setObjectName("instruction")
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status.setWordWrap(True)
        status_box, self.idle = status_slot(self.status, IDLE_LINE)
        self.flash = StatusFlash(self.status, idle=self.idle)
        self.ask_row = QWidget()
        ask = QHBoxLayout(self.ask_row)
        ask.setContentsMargins(0, 0, 0, 0)
        ask.setSpacing(10)
        ask.addStretch(1)
        self.ask_text = QLabel("")
        self.yes_btn, self.no_btn = Pill(tr("Yes")), Pill(tr("No"))
        self.no_btn.setObjectName("secondary")
        # the safe / negative answer on the left (secondary), the positive one on the right (primary): the same
        # order as every other pair in the app (UX audit P3-6b)
        for wdg in (self.ask_text, self.no_btn, self.yes_btn):
            ask.addWidget(wdg)
        ask.addStretch(1)
        self.ask_row.hide()
        line = QWidget()
        line.setFixedHeight(max(34, status_box.height()))
        self._line = QStackedLayout(line)
        self._line.setContentsMargins(0, 0, 0, 0)
        self._line.addWidget(status_box)
        self._line.addWidget(self.ask_row)
        lay.addWidget(line)

        self.chips = {k: Chip("", "") for k in ("jack", "speaker", "headphones", "mic", "loopback",
                                                "lightbar", "players", "mute")}
        for keys in (("jack", "speaker", "headphones", "mic", "loopback"), ("lightbar", "players", "mute")):
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(30)
            row.addStretch(1)
            for k in keys:
                row.addWidget(self.chips[k])
            row.addStretch(1)
            chip_slot = QWidget()
            chip_slot.setLayout(row)
            chip_slot.setFixedHeight(24)
            lay.addWidget(chip_slot)
        # the light bar's colour, picked here too (the Overview has the same row): off, colours, two whites. Separate
        # from the side-light TEST above and its question: that one still unlocks the light cues.
        self.bar_row = LightBarRow(size=20, gap=11, pad=5)
        bar_caption = QLabel(tr("Light bar colour"))
        bar_caption.setObjectName("faint")
        bar_caption.setFont(theme.ui_font(11))
        bar_box = QHBoxLayout()
        bar_box.setContentsMargins(0, 0, 0, 0)
        bar_box.setSpacing(10)
        bar_box.addStretch(1)
        bar_box.addWidget(bar_caption)
        bar_box.addWidget(self.bar_row)
        bar_box.addStretch(1)
        bar_slot = QWidget()
        bar_slot.setLayout(bar_box)
        bar_slot.setFixedHeight(self.bar_row.height())
        lay.addWidget(bar_slot)
        self.bar_row.picked.connect(self._pick_bar)

        self.check_btn = Pill(tr("Check sound"))
        audio_menu = [(tr("Speaker tone"), self.test_speaker), (tr("Headphone tone"), self.test_headphones),
                      (tr("Microphone"), self.test_mic)]
        light_menu = [(tr("Test side lights"), self.test_lightbar), (tr("Test player lights"), self.test_players),
                      (tr("Test mute light"), self.test_mute_led), ("-", None),
                      (tr("Battery on the lights"), self.show_battery), (tr("Reset lights"), self.reset_lights)]
        self.audio_btn = menu_pill(tr("Audio"), audio_menu)
        self.lights_btn = menu_pill(tr("Lights"), light_menu)
        for pill in (self.audio_btn, self.lights_btn):
            pill.menu_.setToolTipsVisible(True)
        self._add_light_pickers(self.lights_btn.menu_)
        self.actions = actions_bar(self.audio_btn, self.lights_btn, self.check_btn)

        self.check_btn.clicked.connect(self.start_check)
        self.yes_btn.clicked.connect(lambda: self._answer(True))
        self.no_btn.clicked.connect(lambda: self._answer(False))
        hub.state.connect(self._on_state)
        hub.disconnected.connect(self._on_disconnected)
        hub.connected.connect(self._on_connected)

        self._timer = QTimer(self)
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self._tick)
        self._step_timer = QTimer(self)
        self._step_timer.setSingleShot(True)
        self._step_timer.timeout.connect(self._next_light)

    # ------------------------------------------------------------------------------------------ helpers
    def _busy(self) -> bool:
        if self._task is not None:
            self._say(tr("One test at a time. Wait a moment."), flash=True)
            return True
        return False

    def _say(self, text: str, flash: bool = False) -> None:
        """Progress and result lines stay until replaced; a one-off message (flash) fades after ~6 s (P2-4)."""
        self.flash.say(text, flash)

    def _set_detail(self, text: str = "", tip: str = "") -> None:
        """A result's finding goes on the one line (it stays until replaced); its numbers in the tooltip."""
        self._say(text)
        self.status.setToolTip(tip if text else "")

    def _show_idle(self) -> None:
        """The quiet line under the hero: what to do, or why the sound checks can't run (Mac UX #17)."""
        why = self._limit
        self.idle.setText(IDLE_NEEDS_CABLE if why == USB_ONLY else IDLE_LINE if not why or why in PERMANENT else why)
        self.idle.setToolTip(self._limit)
        self.idle.setVisible(not self.status.text() and self._line.currentIndex() == 0)

    def _limit_reason(self) -> str:
        """Why the audio checks can't run right now ('' when they can), in plain words (UX audit P2-21)."""
        why = self.tester.unavailable_reason()
        if not why:
            return ""
        return USB_ONLY if why == audio.BT_MESSAGE else why

    def _refresh_availability(self) -> None:
        """Explain before the click: the speaker, headphone and microphone checks are greyed out with the reason
        beside them whenever they can't work (Bluetooth, simulated, no audio device), not only after a click
        (UX audit P2-21). Lights work on both transports."""
        reason = self._limit_reason()
        self._limit = reason
        for act in self.audio_btn.menu_.actions():
            act.setEnabled(not reason)
            act.setToolTip(reason)
        free = self._task is None
        self.check_btn.setVisible(reason not in PERMANENT)  # no dead grey button for what can never work here
        self.check_btn.setEnabled(free and not reason)
        self.check_btn.setToolTip(reason)
        self.audio_btn.setEnabled(free)
        self.lights_btn.setEnabled(free)
        no_pad = self.hub.ds is None
        self.bar_row.setEnabled(free and not no_pad)
        self.bar_row.setToolTip(tr("Connect the controller first.") if no_pad else "")
        for act in self.lights_btn.menu_.actions():
            act.setEnabled(not no_pad)
            act.setToolTip(tr("Connect the controller first.") if no_pad else "")
        self._show_idle()

    def _result(self, key: str, text: str, verdict: str, tip: str = "") -> None:
        self.chips[key].set(text, verdict)
        self.chips[key].setToolTip(tip)

    def _verdict(self, v: Verdict) -> str:
        return v.value

    def _kick(self) -> None:
        if self._task in ("speaker", "headphones", "mic", "loopback"):
            player().duck(True)  # the app's music must not leak into a listening test (or over its tone)
        if not self._timer.isActive():
            self._timer.start()

    def _need_controller(self) -> bool:
        if self.hub.ds is None:
            self._say(tr("Connect the controller first."), flash=True)
            return False
        return True

    def _need_audio(self) -> bool:
        why = self.tester.unavailable_reason()
        if why:
            self._say(why, flash=True)
            return False
        return True

    def _show_out(self) -> None:
        out = self.hub.output
        self.view.set_lights(out.lightbar, out.player_leds, out.mute_led)

    # ------------------------------------------------------------------------------------------ live input
    def _on_connected(self, _info) -> None:
        self.mute = audio.MuteButton()  # a fresh controller is unmuted
        self._jack_key = None
        self.flash.clear_flash()
        self._show_out()
        self._refresh_availability()

    def _on_state(self, s) -> None:
        if not self.isVisible():
            return
        key = (s.headphones, s.mic_plugged)
        if key != self._jack_key:
            self._jack_key = key
            jack = audio.jack_of(s)
            self.chips["jack"].set(jack.text, "good" if jack.headphones else "")
            self.view.jack = jack.headphones
            self.view.update()
        if self._task is None and self.mute.feed(s.buttons.mute):
            if self.hub.send(self.hub.output.with_(**self.mute.patch())):
                self._show_out()
                self._say(tr("Microphone muted.") if self.mute.muted else tr("Microphone on."), flash=True)
            else:
                self.mute.muted = not self.mute.muted

    # ------------------------------------------------------------------------------------------ clean-up
    def _stop_everything(self) -> None:
        player().duck(False)
        self._step_timer.stop()
        self._timer.stop()
        self.tester.abort()
        if self._seq is not None:
            self._seq.restore()
            self._seq = None
        self._job = None
        self._task = None
        self._clear_question()
        self.dots.setVisible(False)
        self.view.speaker_on = False
        self.view.mic_live = False
        self.view.mic_level = 0.0
        self._refresh_availability()

    def _release_mute(self) -> None:
        """Leaving the page: the mute button's effects don't outlive it."""
        if self.mute.muted:
            self.mute.muted = False
            self.hub.send(self.hub.output.with_(mic_mute=False, mute_led=0))
            self.hub.send(self.hub.output.with_(mic_mute=None, mute_led=None))

    def shutdown(self) -> None:
        """Put everything back. The main window calls this before the controller is closed; never raises."""
        try:
            self._stop_everything()
            self._release_mute()
            self._show_out()
        except Exception:  # noqa: BLE001 - closing must never fail
            pass

    def hideEvent(self, e) -> None:  # noqa: N802
        self.shutdown()
        super().hideEvent(e)

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        self.flash.clear_flash()
        self._refresh_availability()
        self._jack_key = None
        s = self.hub.latest()
        if s is not None:
            self._on_state(s)
        self._show_out()

    def _on_disconnected(self, _reason: str) -> None:
        busy = self._task is not None
        self._stop_everything()
        self.mute = audio.MuteButton()
        self.view.set_lights(None, 0, 0)
        self.view.jack = False
        self.chips["jack"].set("", "")
        self._jack_key = None
        if busy:
            self._say(audio.DISCONNECTED, flash=True)

    # ------------------------------------------------------------------------------------------ questions
    def _clear_question(self) -> None:
        """A question belongs to the test that asked it: resetting the lights or starting another test drops it."""
        self._ask_key = None
        self.ask_row.hide()
        self._line.setCurrentIndex(0)

    def _ask(self, key: str, question: str) -> None:
        self._ask_key = key
        self.ask_text.setText(question)
        self._say("")
        self._line.setCurrentIndex(1)  # the question takes the line's place
        self.ask_row.show()

    def _answer(self, yes: bool) -> None:
        key = self._ask_key
        self._clear_question()
        names = {"speaker": mark("Speaker"), "headphones": mark("Headphones"), "lightbar": mark("Side lights"),
                 "players": mark("Player lights"), "mute": mark("Mute light")}
        problem = {"speaker": mark("You didn't hear the speaker."), "headphones": mark("You didn't hear both ears."),
                   "lightbar": mark("A colour was missing on a side light."),
                   "players": mark("One of the player lights stayed dark."),
                   "mute": mark("The mute light didn't come on.")}
        if key == "lightbar":  # the light-bar cues are only offered on a controller whose light bar was seen working
            from ...diagnostics import light_cues

            light_cues.confirm(self.hub, yes)
        if key in names:
            from ...health import issues

            issues.report_result(self.hub, {"speaker": "sound:speaker", "headphones": "sound:headphones",
                                            "lightbar": "lights:lightbar", "players": "lights:players",
                                            "mute": "lights:mute"}[key], "good" if yes else "bad",
                                 store("{name} works", name=names[key]) if yes else problem[key], "",
                                 "lights_test" if key in ("lightbar", "players", "mute") else "sound_test")
            tip = ""
            if key == "speaker" and not yes:
                tip = tr("Nothing plugged into the jack? Then the speaker or its connection may be faulty.")
            verdict = "good" if yes else "bad"
            self._result(key, tr("{name} · {verdict}", name=tr(names[key]), verdict=RESULT_WORDS[verdict]), verdict,
                         tip or ("" if yes else tr(problem[key])))
            if not yes:  # the specific finding in words, where you can see it (P2-11)
                self._set_detail(tr(problem[key]), tip)

    # ------------------------------------------------------------------------------------------ speaker, jack
    def test_speaker(self) -> None:
        if self._busy() or not self._need_audio():
            return
        self._play("speaker", self.tester.play_speaker, tr("Listen to the speaker."), tr("Did you hear it?"))

    def test_headphones(self) -> None:
        if self._busy() or not self._need_audio():
            return
        self._play("headphones", self.tester.play_headphones, tr("Listen: left ear, then right ear."),
                   tr("Did you hear both ears?"))

    def _play(self, task: str, start, say: str, question: str) -> None:
        self._clear_question()
        try:
            seconds = start()
        except audio.AudioError as exc:
            self.tester.finish()
            self._say(str(exc), flash=True)
            return
        self._task = task
        self._question = question
        self.view.speaker_on = task == "speaker"
        self._until = time.monotonic() + seconds + 0.15
        self._say(say)
        self._kick()

    def _finish_play(self) -> None:
        task, self._task = self._task, None
        self.tester.finish()
        self.view.speaker_on = False
        self._ask(task, self._question)

    # ------------------------------------------------------------------------------------------ microphone
    def test_mic(self) -> None:
        if self._busy() or not self._need_audio():
            return
        if self.mute.muted:
            self._say(tr("The microphone is muted. Press the mute button first."), flash=True)
            return
        self._clear_question()
        try:
            self.tester.start_mic()
        except audio.AudioError as exc:
            self._say(str(exc), flash=True)
            return
        self._task = "mic"
        self.view.mic_live = True
        self._say(tr("Stay quiet for a second…"))
        self._kick()

    def _tick_mic(self) -> None:
        self.view.feed_mic(self.tester.mic_level)
        el = self.tester.mic_elapsed()
        if el < audio.MIC_QUIET_S:
            return
        self._say(tr("Now speak or tap near the mic."))
        if el >= 1.4 and self.tester.mic_peak < 1e-9:  # not a single non-zero sample: don't make anyone talk to it
            self._finish_mic()
        elif el >= audio.MIC_TOTAL_S:
            self._finish_mic()

    def _finish_mic(self) -> None:
        self._task = None
        self.view.mic_live = False
        res = self.tester.finish_mic(muted=self.mute.muted)
        self._result("mic", tr("Microphone · {verdict}", verdict=RESULT_WORDS[res.verdict.value]), res.verdict.value,
                     res.message)
        if not res.silent:  # all-zero input = blocked or no permission: a retest, not the microphone itself
            from ...health import issues

            issues.report_result(self.hub, "sound:mic", res.verdict.value,
                                 mark("Microphone hears clearly") if res.verdict is Verdict.GOOD else res.message, "",
                                 "sound_test")
        self._say(res.message if res.verdict is not Verdict.GOOD else "")
        if not res.silent:  # the dB readings go in the tooltip; the line says it in words (P2-13)
            self._set_detail(tr("The microphone hears your voice clearly.") if res.verdict is Verdict.GOOD else
                             tr("The microphone hears you, but only faintly."),
                             tr("Room {room:.0f} dB · voice {voice:.0f} dB · +{rise:.0f} dB",
                                room=res.floor_db, voice=res.peak_db, rise=res.rise_db))

    # ------------------------------------------------------------------------------------------ automatic check
    def start_check(self) -> None:
        if self._busy() or not self._need_audio():
            return
        if self.mute.muted:
            self._say(tr("The microphone is muted. Press the mute button first."), flash=True)
            return
        self._clear_question()
        try:
            self._job = self.tester.start_loopback()
        except audio.AudioError as exc:
            self.tester.finish()
            self._say(str(exc), flash=True)
            return
        self._task = "loopback"
        self.view.speaker_on = True
        self.check_btn.setEnabled(False)
        self._say(tr("Listening to the speaker…"))
        self._set_detail("")
        self._kick()

    def _finish_loopback(self) -> None:
        job, self._job, self._task = self._job, None, None
        self.tester.finish()
        self.view.speaker_on = False
        self._refresh_availability()
        self._say("")
        if job is None or job.cancelled:
            return
        if job.error:  # the measurement was disturbed, not the hardware: retest
            self._result("loopback", tr("Speaker → mic · retest"), "watch", job.error)
            self._say(job.error)
            return
        r = job.result
        if r.silent:
            self._result("loopback", tr("Speaker → mic · retest"), "watch", audio.MIC_BLOCKED)
            self._say(audio.MIC_BLOCKED)
        elif r.detected:
            from ...health import issues

            issues.report_result(
                self.hub, "sound:loopback", "good", mark("The microphone hears the speaker"), r.summary(), "sound_test"
            )
            self._result("loopback", tr("Speaker → mic · {verdict}", verdict=RESULT_WORDS["good"]), "good", r.summary())
            self._set_detail(tr("The microphone heard the speaker's test tone clearly."), r.summary())
        else:
            from ...health import issues

            issues.report_result(self.hub, "sound:loopback", "bad", mark("The microphone didn't hear the speaker"),
                                 r.summary(), "sound_test")
            self._result("loopback", tr("Speaker → mic · {verdict}", verdict=RESULT_WORDS["bad"]), "bad", r.summary())
            self._say(r.summary())

    # ------------------------------------------------------------------------------------------ lights
    def _run_lights(self, task: str, steps: list[lights.LightStep], say: str) -> None:
        if self._busy() or not self._need_controller():
            return
        self._clear_question()
        self._task = task
        self.bar_row.setEnabled(False)  # a pick must not fight the test's own colours (back on when it ends)
        self._seq = lights.LightSequence(self.hub, steps)
        self._say_base = say
        many = len(steps) > 1
        self.dots.set(0, len(steps))
        self.dots.setVisible(many)
        self._say(say)
        self._kick()
        self._next_light()

    def test_lightbar(self) -> None:
        self._run_lights("lightbar", lights.lightbar_steps(),
                         tr("Watch the light strips on both sides of the touchpad."))

    def test_players(self) -> None:
        self._run_lights("players", lights.player_steps(), tr("Watch the five lights under the touchpad."))

    def test_mute_led(self) -> None:
        self._run_lights("mute", lights.mute_led_steps(), tr("Watch the orange light on the mute button."))

    def show_battery(self) -> None:
        s = self.hub.latest()
        if s is None:
            self._say(tr("Connect the controller first."), flash=True)
            return
        step = lights.battery_step(s.battery_level)
        self._run_lights("battery", [step], tr("Battery {label}: {count} of 5 lights.", label=s.battery_label,
                                               count=lights.led_count(step.player_leds)))

    def _next_light(self) -> None:
        seq = self._seq
        if seq is None:
            return
        step = seq.advance()
        self._show_out()
        if step is not None:
            if len(seq.steps) > 1:  # "3 of 7": a longer sequence says how far along it is (UX audit P3-12)
                self.dots.set(seq.index)
                self._say(tr("{say}  {step} of {total}", say=self._say_base, step=seq.index + 1, total=len(seq.steps)))
            self._step_timer.start(int(step.seconds * 1000))
            return
        task, failed = self._task, seq.failed
        self._seq, self._task = None, None
        self.dots.setVisible(False)
        self._show_out()
        self._refresh_availability()
        if failed:
            self._say(audio.DISCONNECTED, flash=True)
            return
        self._say("")
        if task == "battery":
            return
        self._ask(task, {"lightbar": tr("Did both side strips show every colour?"),
                         "players": tr("Did each light come on in turn?"),
                         "mute": tr("Did the orange light come on, then pulse?")}[task])

    def _add_light_pickers(self, menu) -> None:
        """The controller's other lights, picked here as well as on the Overview (and on the only page there is in the
        Lite edition): the five player lights and the mute light, as submenus of Lights, the current one ticked."""
        from PySide6.QtGui import QActionGroup
        from PySide6.QtWidgets import QMenu

        from .common import flat_menu

        first = menu.actions()[0]
        sub_players = flat_menu(QMenu(tr("Player lights"), menu))
        sub_mute = flat_menu(QMenu(tr("Mute light"), menu))
        menu.insertMenu(first, sub_players)  # the "set" things on top, under a rule the tests below
        menu.insertMenu(first, sub_mute)
        menu.insertSeparator(first)
        self.player_menu, self.mute_menu = sub_players, sub_mute
        for text, mask in palette.PLAYER_PATTERNS:
            act = sub_players.addAction(tr(text))
            act.setCheckable(True)
            act.setData(mask)
            act.triggered.connect(lambda _=False, m=mask: self._pick_players(m))
        for text, value in palette.MUTE_CHOICES:
            act = sub_mute.addAction(tr(text))
            act.setCheckable(True)
            act.setData(value)
            act.triggered.connect(lambda _=False, v=value: self._pick_mute(v))
        for sub in (sub_players, sub_mute):
            group = QActionGroup(sub)
            group.setExclusive(True)
            for act in sub.actions():
                group.addAction(act)
            sub.aboutToShow.connect(self._tick_light_pickers)

    def _tick_light_pickers(self) -> None:
        leds, mute = palette.led_state(self.hub)
        for act in self.player_menu.actions():
            act.setChecked(leds == act.data())
        for act in self.mute_menu.actions():
            act.setChecked(mute == act.data())

    def _pick_players(self, mask: int) -> None:
        if self._task is not None or not self._need_controller():
            return
        palette.set_players(self.hub, mask)
        self._show_out()
        self._say(tr("Player lights set."), flash=True)

    def _pick_mute(self, value: int) -> None:
        if self._task is not None or not self._need_controller():
            return
        palette.set_mute_light(self.hub, value)
        self._show_out()
        self._say(tr("Mute light on.") if value else tr("Mute light off."), flash=True)

    def _pick_bar(self, key: str) -> None:
        """A light-bar colour from the row: remembered, sent to the controller, shown in the picture above."""
        if self._task is not None or not self._need_controller():
            return
        palette.remember(key)
        palette.apply(self.hub, key)
        self._show_out()
        self._say(tr("Light bar: {colour}.", colour=tr(palette.label_of(key))), flash=True)

    def reset_lights(self) -> None:
        if self._busy() or not self._need_controller():
            return
        self._clear_question()
        lights.reset_state(self.hub)
        palette.remember(None)  # the defaults are the defaults: no colour of ours to put back
        lightbar_bus().changed.emit(palette.DEFAULT)
        self._show_out()
        self._say(tr("Lights back to the defaults."), flash=True)

    # ------------------------------------------------------------------------------------------ frame
    def _tick(self) -> None:
        if not self.isVisible():
            self._timer.stop()
            return
        if self._task in ("speaker", "headphones") and time.monotonic() >= self._until:
            self._finish_play()
        elif self._task == "mic":
            self._tick_mic()
        elif self._task == "loopback":
            if self._job is not None and self._job.done.is_set():
                self._finish_loopback()
        if self._task is None:
            player().duck(False)
        if not self.view.tick() and self._task is None:
            self._timer.stop()


__all__ = ["AudioLightsPage", "AudioLightsView"]
