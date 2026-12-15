"""Haptics: two actuators in space. Feel the patterns; the check measures each side with the controller's own
accelerometer (rumble, USB + Bluetooth) and confirms HD haptics (audio channels 3/4, USB)."""

from __future__ import annotations

import math
import time

from PySide6.QtCore import QPointF, QPropertyAnimation, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QGraphicsOpacityEffect, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ... import i18n
from ...diagnostics import cause as cz
from ...diagnostics.actuators import analyse_actuator, vibration_mg
from ...haptics import audio, waveforms
from ...i18n import mark, store, tr
from ...protocol.constants import Transport
from ...protocol.output_report import OutputState
from .. import theme
from ..cue_flow import CueFlow
from ..cue_menu import CueMenu
from ..design import Chip, Pill, StepDots, glow
from ..hub import ControllerHub
from .common import actions_bar, menu_pill, prose, set_prose, status_slot, verdict_badge, why

RUMBLE = 200
STEP_S = 0.9
RAMP_UP_MS = 200  # rumble eases in and out instead of slamming to 200/255 at once (UX audit P2-19)
RAMP_DOWN_MS = 150
RAMP_TICK_MS = 25
IDLE_LINE = tr("Put it on a table, then Check actuators")
SIDES = {"left": mark("Left"), "right": mark("Right")}  # ids stay English; shown through tr(SIDES[side])
FLASH_MS = 6000  # a one-off status message stays this long (UX audit P2-4)


class StatusFlash:
    """The page's status line, with two kinds of text: progress and result explanations stay until replaced, one-off
    messages ("Not available…", "Disconnected…") fade after FLASH_MS and also go when the page is shown again or the
    controller reconnects, so they never sit there as a permanent headline (UX audit P2-4). The label keeps its height
    (opacity only), so nothing below it moves. Shared by the five test pages."""

    def __init__(self, status: QLabel, fade_ms: int = FLASH_MS, idle: QLabel | None = None) -> None:
        self.status = status
        self.idle = idle  # the quiet line under the hero, shown only while `status` is empty (UX explore #5/#9)
        self.flashing = False
        self._timer = QTimer(status)
        self._timer.setSingleShot(True)
        self._timer.setInterval(fade_ms)
        self._timer.timeout.connect(self._fade)
        self._anim: QPropertyAnimation | None = None

    def say(self, text: str, flash: bool = False) -> None:
        self._drop_fade()
        self._timer.stop()
        self.status.setText(text)
        self.flashing = flash and bool(text)
        if self.flashing:
            self._timer.start()
        self._sync()

    def _sync(self) -> None:
        if self.idle is not None:
            self.idle.setVisible(bool(self.idle.text()) and not self.status.text())

    def clear_flash(self) -> None:
        """Page shown / controller reconnected: a stale one-off message goes (results explanations stay)."""
        if self.flashing:
            self._timer.stop()
            self._drop_fade()
            self.status.setText("")
            self.flashing = False
            self._sync()

    def _drop_fade(self) -> None:
        if self._anim is not None:
            self._anim.stop()
            self._anim = None
        if isinstance(self.status.graphicsEffect(), QGraphicsOpacityEffect):
            self.status.setGraphicsEffect(None)

    def _fade(self) -> None:
        if not self.flashing:
            return
        eff = QGraphicsOpacityEffect(self.status)
        self.status.setGraphicsEffect(eff)
        anim = QPropertyAnimation(eff, b"opacity", self.status, duration=theme.DURATION, startValue=1.0, endValue=0.0)
        anim.finished.connect(self._faded)
        self._anim = anim
        anim.start()

    def _faded(self) -> None:
        self._anim = None
        self.status.setGraphicsEffect(None)
        self.status.setText("")
        self.flashing = False
        self._sync()


class ActuatorView(QWidget):
    """Left and right grips as outlines, LEFT / RIGHT under each (UX explore #10). The live rumble level fills the
    grip from the bottom; rings ripple out from the side that is vibrating. Each side's verdict sits under its own
    name, so it is centred under the thing it describes whatever the window width (UX audit N-8)."""

    GRIP_X = {"left": 0.32, "right": 0.68}

    def __init__(self) -> None:
        super().__init__()
        self.setLayoutDirection(Qt.LayoutDirection.LeftToRight)  # physical: never mirrored (RTL)
        self.level = {"left": 0.0, "right": 0.0}  # 0..1 how hard each side is driven right now
        self._t0 = time.monotonic()
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)  # even 60 fps pacing
        self._timer.timeout.connect(self._tick)
        self.setMinimumSize(520, 270)
        self.result = {"left": QLabel(self), "right": QLabel(self)}
        for lab in self.result.values():
            lab.hide()

    def geometry_for(self) -> tuple[float, float, float]:
        """(centre y, grip half-height, y of the name under the grips): the grips shrink in a short window so the
        name and the verdict below them always fit."""
        h = self.height()
        half = max(56.0, min(92.0, (h - 100) / 2))
        cy = (h - 76) / 2 + 4 if h < 380 else h * 0.5 - 20
        return cy, half, cy + half + 14

    def place_results(self) -> None:
        _cy, _half, name_y = self.geometry_for()
        for side, lab in self.result.items():
            lab.adjustSize()
            lab.move(round(self.width() * self.GRIP_X[side] - lab.width() / 2), round(name_y + 20))

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self.place_results()

    def _tick(self) -> None:
        if self.isVisible():
            self.update()

    def set_level(self, side: str, v: float) -> None:
        if self.level.get(side) != v:
            self.update()
        self.level[side] = max(0.0, min(1.0, v))
        # the ripples animate only while something vibrates: no timer at rest
        moving = any(self.level.values())
        if moving and not self._timer.isActive():
            self._timer.start(16)
        elif not moving:
            self._timer.stop()

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        t = time.monotonic() - self._t0
        cy, half, name_y = self.geometry_for()
        for side, cx in ((s, w * x) for s, x in self.GRIP_X.items()):
            c = QPointF(cx, cy)
            grip = QPainterPath()
            r = QRectF(c.x() - half / 2, c.y() - half, half, half * 2)
            grip.addRoundedRect(r, half / 2, half / 2)
            lv = self.level[side]
            if lv > 0:
                glow(p, c, half * 1.3, theme.TEXT, 0.07 * lv)
                for k in range(3):  # ripples
                    phase = (t * 1.6 + k / 3) % 1.0
                    col = QColor(theme.TEXT)
                    col.setAlphaF(0.35 * lv * (1 - phase))
                    p.setPen(QPen(col, 1))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    grow = 10 + phase * 70
                    p.drawRoundedRect(r.adjusted(-grow, -grow * 0.8, grow, grow * 0.8), half / 2 + grow,
                                      half / 2 + grow)
                p.save()  # the live level, inside the grip: it fills from the bottom like the trigger glyphs
                p.setClipPath(grip)
                fill = QColor(theme.TEXT)
                fill.setAlphaF(0.16)
                p.fillRect(QRectF(r.left(), r.bottom() - r.height() * lv, r.width(), r.height() * lv), fill)
                p.restore()
            jitter = math.sin(t * 90) * 1.6 * lv
            p.save()
            p.translate(jitter, 0)
            p.setPen(QPen(QColor(theme.TEXT), 1.3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(grip)
            p.restore()
            f = theme.label_font(11)
            if theme.tracking_ok():
                f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 2)
            p.setFont(f)
            p.setPen(QColor(theme.MUTED))
            p.drawText(QRectF(cx - 60, name_y, 120, 18), Qt.AlignmentFlag.AlignCenter, tr(SIDES[side]).upper())


def centred(lab: QLabel) -> QWidget:
    """A prose label centred as a block that fills up to its 600 px measure (a bare AlignHCenter in a box layout
    shrinks the label to its narrowest guess, which wraps the text into a tall thin column)."""
    row = QWidget()
    h = QHBoxLayout(row)
    h.setContentsMargins(0, 0, 0, 0)
    h.addStretch(1)
    h.addWidget(lab, 100)
    h.addStretch(1)
    return row


def _plain_actuator(r) -> str:
    """The non-good result in words, numbers left out (they live in the tooltip): UX audit P2-13."""
    if r.verdict.value == "bad":
        return tr("{side} actuator didn't move. It may be faulty or disconnected.", side=tr(r.side))
    return tr("{side} actuator is weak. Put the controller on a table and check again.", side=tr(r.side))


class HapticsPage(QWidget):
    def __init__(self, hub: ControllerHub) -> None:
        super().__init__()
        self.hub = hub
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 22, 0, 0)  # air under the health note (#30), no reserved top line (#5)
        lay.setSpacing(8)
        self.view = ActuatorView()
        self.result = self.view.result
        lay.addWidget(self.view, 1)
        # ONE instruction line under the hero, the same place on every page (UX explore #5/#9): progress and results
        # use it, and when it is empty a quiet line says what to do
        self.status = QLabel("")
        self.status.setObjectName("instruction")
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status.setWordWrap(True)
        slot, idle = status_slot(self.status, IDLE_LINE)
        self.flash = StatusFlash(self.status, idle=idle)
        lay.addWidget(slot)
        # step dots for the longer check; the slot keeps its height so showing them moves nothing (P3-12)
        self.dots = StepDots(3)
        self.dots.setVisible(False)
        dots_row = QHBoxLayout()
        dots_row.addStretch(1)
        dots_row.addWidget(self.dots)
        dots_row.addStretch(1)
        dots_slot = QWidget()
        dots_slot.setLayout(dots_row)
        dots_slot.setFixedHeight(10)
        dots_row.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(dots_slot)
        # the HD chip gets its own centred row, fixed height so it appearing moves nothing (N-8)
        hd_row = QHBoxLayout()
        hd_row.setContentsMargins(0, 0, 0, 0)
        hd_row.addStretch(1)
        self.hd_chip = Chip("", "")
        hd_row.addWidget(self.hd_chip)
        hd_row.addStretch(1)
        hd_slot = QWidget()
        hd_slot.setLayout(hd_row)
        hd_slot.setFixedHeight(26)
        lay.addWidget(hd_slot)
        self.detail = prose("", "faint", align=Qt.AlignmentFlag.AlignHCenter)
        self.detail.setMinimumHeight(46)  # a line + its paragraph gap reserved: the text never pushes the grips
        lay.addWidget(centred(self.detail))

        self.check_btn = Pill(tr("Check actuators"))
        self.check_btn.setToolTip(
            tr("Put the controller flat on a table, hands off. HD haptics work best on the cable."))
        feel = [(tr("Rumble · left"), lambda: self.rumble(RUMBLE, 0)),
                (tr("Rumble · right"), lambda: self.rumble(0, RUMBLE)),
                (tr("Rumble · both"), lambda: self.rumble(RUMBLE, RUMBLE)), ("-", None)]
        feel += [(tr("HD · {pattern}", pattern=i18n.lower(tr(name))), lambda n=name: self.hd(n))
                 for name in waveforms.PATTERNS]
        self._hd_labels = {lab for lab, _fn in feel[4:]}  # the HD entries, found by label (not by English text)
        self.feel_btn = menu_pill(tr("Feel"), feel)
        self.feel_btn.menu_.setToolTipsVisible(True)
        self.cue_menu = CueMenu(hub, self.feel_btn.menu_, self.feel_btn)  # the light-cue choice ends the Feel list
        self.actions = actions_bar(self.feel_btn, self.check_btn)

        self.check_btn.clicked.connect(self.start_check)
        hub.disconnected.connect(self._on_disconnected)
        hub.connected.connect(self._on_connected)
        self._steps: list = []
        self._total = 0
        self._done = 0
        self._cue = CueFlow(hub, "haptics_check")  # optional light-bar guidance (Settings ▸ Light cues)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._next_step)
        self._stop_timer = QTimer(self)
        self._stop_timer.setSingleShot(True)
        self._stop_timer.timeout.connect(self._stop_feel)
        self._rec_timer = QTimer(self)  # recording starts after the ramp, so the ramp doesn't dilute the reading
        self._rec_timer.setSingleShot(True)
        self._rec_timer.timeout.connect(self.hub.begin_recording)
        self._ramp_timer = QTimer(self)
        self._ramp_timer.setInterval(RAMP_TICK_MS)
        self._ramp_timer.timeout.connect(self._ramp_tick)
        self._ramp: tuple[float, int, tuple[int, int], tuple[int, int]] | None = None
        self._bt_player = None
        self._bt_player_ds = None
        self._link_rate = 0.0
        self._hd_tried = False
        self.hub.stats.connect(self._on_stats)
        self._update_hd_chip()

    # ------------------------------------------------------------------------------------------ status
    def _say(self, text: str, flash: bool = False) -> None:
        self.flash.say(text, flash)

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        self.flash.clear_flash()

    def _on_connected(self, _info) -> None:
        self.flash.clear_flash()
        self._update_hd_chip()

    def _set_result(self, side: str, verdict: str = "", text: str = "", tip: str = "") -> None:
        lab = self.result[side]
        if not text:
            lab.clear()
            lab.hide()
            return
        lab.show()
        verdict_badge(lab, verdict, text)
        lab.setToolTip(tip)
        self.view.place_results()

    def _on_stats(self, st) -> None:
        was = self._hd_ready()
        self._link_rate = getattr(st, "rate_hz", 0.0)
        if self._hd_ready() != was:
            self._update_hd_chip()

    def _bt_streaming(self) -> bool:
        """Bluetooth can come up half-working (answers, but carries nothing either way): only play on a link that
        is actually delivering reports (§49)."""
        return self._link_rate >= 20

    def _hd_ready(self) -> bool:
        """HD haptics: the USB audio device, or report 0x32 over a working Bluetooth link (never simulated)."""
        if self.hub.simulate is not None or self.hub.ds is None:
            return False
        if self.hub.ds.transport is Transport.BLUETOOTH:
            return self._bt_streaming()
        return audio.available()

    def _hd_unavailable(self) -> str:
        """Why HD haptics can't play right now, in words ('' when they can)."""
        if self.hub.ds is None:
            return tr("Connect the controller first.")
        if self.hub.simulate is not None:
            return tr("HD haptics aren't available on a simulated controller.")
        if self.hub.ds.transport is Transport.BLUETOOTH:
            return "" if self._bt_streaming() else tr(
                "The Bluetooth link isn't carrying data. Restart the controller (hold PS for 10 s, then press PS).")
        if not audio.available():
            if audio.starting():
                from ...diagnostics.audio import SOUND_STARTING

                return SOUND_STARTING
            return tr("The controller's audio device isn't showing up. Unplug and replug the cable.")
        return ""

    def _update_hd_chip(self) -> None:
        if self._hd_ready():
            self.hd_chip.set(tr("HD haptics ready"), "good")
        elif self.hub.ds is None:
            self.hd_chip.set("", "")
        elif self.hub.simulate is not None:
            # a dev detail: said only once someone tries HD, never on the idle page (UX explore #10)
            self.hd_chip.set(tr("HD haptics: not simulated") if self._hd_tried else "", "")
        elif self.hub.ds.transport is Transport.BLUETOOTH:
            self.hd_chip.set(tr("HD haptics: Bluetooth link not ready"), "watch")
        else:
            self.hd_chip.set(tr("HD haptics: no audio device"), "watch")
        reason = self._hd_unavailable()
        self.hd_chip.setToolTip(reason)
        # explained before the click, not after: the HD patterns are greyed out with the reason as their tooltip
        # (UX audit P2-21)
        for act in self.feel_btn.menu_.actions():
            if act.text() in self._hd_labels:
                act.setEnabled(not reason)
                act.setToolTip(reason)

    # ------------------------------------------------------------------------------------------ ramp
    def _ramp_to(self, left: int, right: int, ms: int) -> bool:
        """Move the rumble motors to (left, right) over `ms`; False when there's no controller. A jump from 0 to 200
        feels like a jolt and reads as a fault (UX audit P2-19)."""
        out = self.hub.output
        self._ramp = (time.monotonic(), ms, (out.rumble_left, out.rumble_right), (left, right))
        ok = self._ramp_tick()
        if ok and self._ramp is not None and not self._ramp_timer.isActive():
            self._ramp_timer.start()
        return ok

    def _ramp_tick(self) -> bool:
        if self._ramp is None:
            self._ramp_timer.stop()
            return True
        t0, ms, (a_l, a_r), (b_l, b_r) = self._ramp
        f = 1.0 if ms <= 0 else min(1.0, (time.monotonic() - t0) * 1000 / ms)
        left, right = round(a_l + (b_l - a_l) * f), round(a_r + (b_r - a_r) * f)
        if not self.hub.send(self.hub.output.with_(rumble_left=left, rumble_right=right)):
            self._ramp = None
            self._ramp_timer.stop()
            return False
        self.view.set_level("left", left / 255)
        self.view.set_level("right", right / 255)
        if f >= 1.0:
            self._ramp = None
            self._ramp_timer.stop()
        return True

    # ------------------------------------------------------------------------------------------ feel
    def rumble(self, left: int, right: int, seconds: float = 1.2) -> None:
        if not self._ramp_to(left, right, RAMP_UP_MS):
            self._say(tr("Connect the controller first."), flash=True)
            return
        self._stop_timer.start(int(seconds * 1000) + RAMP_UP_MS)

    def hd(self, name: str) -> None:
        self._hd_tried = True
        self._update_hd_chip()
        wave = waveforms.PATTERNS[name]()
        if self._hd_ready() and self.hub.ds.transport is Transport.BLUETOOTH:
            from ...haptics import bt

            if self._bt_player is None or self._bt_player_ds is not self.hub.ds:
                self._bt_player, self._bt_player_ds = bt.BtHapticsPlayer(self.hub.ds.write), self.hub.ds
            self._bt_player.play(bt.to_blocks(wave, wave, src_rate=waveforms.SR))
            self.view.set_level("left", 0.7)
            self.view.set_level("right", 0.7)
            self._stop_timer.start(int(len(wave) / waveforms.SR * 1000))
            return
        if not self._hd_ready() or not audio.play(wave, wave):
            self._say(self._hd_unavailable() or tr("Playing on the controller failed. Try again."), flash=True)
            return
        self.view.set_level("left", 0.7)
        self.view.set_level("right", 0.7)
        self._stop_timer.start(int(len(wave) / waveforms.SR * 1000))

    def _stop_feel(self) -> None:
        if self.hub.output.rumble_left or self.hub.output.rumble_right:
            self._ramp_to(0, 0, RAMP_DOWN_MS)
        else:
            self.view.set_level("left", 0)
            self.view.set_level("right", 0)

    def hideEvent(self, e) -> None:  # noqa: N802
        self._cue.end()  # the check goes on, but the light goes back when you leave the page
        super().hideEvent(e)

    def _on_disconnected(self, _reason: str) -> None:
        busy = self._timer.isActive() or bool(self._steps)
        self._cue.end()
        self._timer.stop()
        self._stop_timer.stop()
        self._rec_timer.stop()
        self._ramp = None
        self._ramp_timer.stop()
        self._steps = []
        self._current = None
        self.hub.end_recording()
        audio.stop()
        if self._bt_player is not None:
            self._bt_player.stop()
            self._bt_player = None
        self._link_rate = 0.0  # the next link must prove itself: a reconnect can come up half-working (§49)
        self.view.set_level("left", 0)
        self.view.set_level("right", 0)
        self.check_btn.setEnabled(True)
        self.dots.setVisible(False)
        if busy:
            self._say(tr("Disconnected during the test, so there's no result. Reconnect and try again."), flash=True)
        self._update_hd_chip()

    # ------------------------------------------------------------------------------------------ check
    def start_check(self) -> None:
        if self._timer.isActive() or self._steps:
            return  # already running (double click)
        if self.hub.ds is None:
            self._say(tr("Connect the controller first."), flash=True)
            return
        self.check_btn.setEnabled(False)
        for side in ("left", "right"):
            self._set_result(side)
        self.detail.setText("")
        self.detail.setToolTip("")
        self._data: dict[str, list] = {}
        usb_hd = self._hd_ready()
        self._steps = [("rest", 0, 0), ("left", RUMBLE, 0), ("gap", 0, 0), ("right", 0, RUMBLE), ("gap", 0, 0)]
        if usb_hd:
            self._steps += [("hd_left", 0, 0), ("gap", 0, 0), ("hd_right", 0, 0)]
        self._steps.append(("done", 0, 0))
        self._total = sum(1 for n, _l, _r in self._steps if n not in ("gap", "done"))
        self._done = 0
        self.dots.set(0, self._total)
        self.dots.setVisible(True)
        self._cue.begin("ready", then="stop")  # white a moment, then red: it must lie still, hands off
        self._next_step()

    def _next_step(self) -> None:
        cal = self.hub.info.calibration if self.hub.info else None
        if hasattr(self, "_current") and self._current not in ("gap", None):
            samples = self.hub.end_recording()
            if cal:
                self._data[self._current] = [cal.accel_g(s.accel_raw) for s in samples]
        name, left, right = self._steps.pop(0)
        self._current = name
        if name == "done":
            self._current = None
            self._finish()
            return
        if name != "gap":
            self._done += 1
            self.dots.set(self._done - 1)
            self._say(tr("Checking, step {done} of {total}. Leave it on the table.",
                         done=self._done, total=self._total))
        ramp_up = name in ("left", "right")
        if ramp_up or name == "gap":
            self._ramp_to(left, right, RAMP_UP_MS if ramp_up else RAMP_DOWN_MS)
        else:
            self._ramp = None
            self._ramp_timer.stop()
            self.hub.send(self.hub.output.with_(rumble_left=left, rumble_right=right))
        if name not in ("gap", "left", "right"):
            self.view.set_level("left", 0.6 if name == "hd_left" else 0)
            self.view.set_level("right", 0.6 if name == "hd_right" else 0)
        if name in ("hd_left", "hd_right"):
            wave = waveforms.tone(150, STEP_S)
            self._check_hd(wave if name == "hd_left" else None, wave if name == "hd_right" else None)
        if ramp_up:
            self._rec_timer.start(RAMP_UP_MS)  # measure the steady buzz, not the ramp
        elif name != "gap":
            self.hub.begin_recording()
        self._timer.start(int((0.3 if name == "gap" else STEP_S + (RAMP_UP_MS / 1000 if ramp_up else 0)) * 1000))

    def _check_hd(self, left, right) -> None:
        """The check's HD step: report 0x32 over Bluetooth (the pattern buttons' player), the USB audio device
        otherwise. It played USB audio only, so over Bluetooth nothing moved and the check said "weak" (§80)."""
        if self.hub.ds is not None and self.hub.ds.transport is Transport.BLUETOOTH:
            from ...haptics import bt

            if self._bt_player is None or self._bt_player_ds is not self.hub.ds:
                self._bt_player, self._bt_player_ds = bt.BtHapticsPlayer(self.hub.ds.write), self.hub.ds
            self._bt_player.play(bt.to_blocks(left, right, src_rate=waveforms.SR))
        else:
            audio.play(left, right)

    def _finish(self) -> None:
        self._ramp = None
        self._ramp_timer.stop()
        self.hub.send(self.hub.output.with_(rumble_left=0, rumble_right=0))
        self.view.set_level("left", 0)
        self.view.set_level("right", 0)
        self.check_btn.setEnabled(True)
        self.dots.setVisible(False)
        rest = self._data.get("rest", [])
        if vibration_mg(rest) > REST_MAX_MG:  # held or moving: the motors can't be told apart from the hand
            self._cue.end()  # held or moving: a retest, not a result
            for side in ("left", "right"):
                self._set_result(side, "watch", tr("{side} · retest", side=tr(SIDES[side])), "")
            set_prose(self.detail, "")
            self.detail.setToolTip(tr("resting {mg:.0f} mg (a table reads about 3)", mg=vibration_mg(rest)))
            self._say(tr("The controller wasn't still, so it can't judge the motors. Put it flat on a table, "
                         "hands off, and check again."))
            return
        numbers = []
        diags = []
        reasons = []
        worst = "good"
        for side in ("left", "right"):
            r = analyse_actuator(side.capitalize(), rest, self._data.get(side, []))
            diags.append(cz.for_actuator(r))  # hardware or not (§53)
            self._set_result(side, r.verdict.value,
                             tr("{side} · {verdict}", side=tr(SIDES[side]), verdict=RESULT_WORDS[r.verdict.value]),
                             r.summary())
            from ...health import issues

            issues.report_result(
                self.hub,
                f"haptics:{side}",
                r.verdict.value,
                store("{side} motor is weak", side=side.capitalize())
                if r.verdict.value == "watch"
                else store("{side} motor didn't buzz", side=side.capitalize())
                if r.verdict.value == "bad"
                else store("{side} motor buzzes clearly", side=side.capitalize()),
                r.summary(),
                "haptics_test",
            )
            if r.verdict.value != "good":
                reasons.append(_plain_actuator(r))
                worst = "bad" if r.verdict.value == "bad" else worst if worst == "bad" else "watch"
            numbers.append(tr("{side} {mg:.0f} mg", side=tr(SIDES[side]), mg=r.rumble_mg))
        hd_ok = None
        if "hd_left" in self._data:
            hd = {s: vibration_mg(self._data[f"hd_{s}"]) for s in ("left", "right")}
            rest_mg = max(vibration_mg(rest), 0.5)
            hd_ok = all(v > rest_mg * 2.2 for v in hd.values())
            numbers.append(tr("HD {left:.0f} / {right:.0f} mg", left=hd["left"], right=hd["right"]))
            self.hd_chip.set(tr("HD haptics respond") if hd_ok else tr("HD haptics weak"), "good" if hd_ok else "watch")
            from ...health import issues

            issues.report_result(self.hub, "haptics:hd", "good" if hd_ok else "watch",
                                 mark("HD haptics respond") if hd_ok else mark("HD haptics weak"),
                                 f"HD {hd['left']:.0f} / {hd['right']:.0f} mg", "haptics_test")
        numbers.append(tr("resting {mg:.0f} mg", mg=vibration_mg(rest)))
        hw = any(d.cause is cz.Cause.HARDWARE for d in diags)
        plain = {"good": tr("Both sides buzz clearly."), "watch": tr("At least one side is weaker than it should be."),
                 "bad": tr("At least one side didn't buzz.")}[worst]
        if hw:  # a measured hardware fault: say what to do about it, in one line
            plain = tr("It may be faulty or unplugged inside. It needs a repair or a replacement part.")
        set_prose(self.detail, plain)
        self._cue.done()
        self.detail.setToolTip("   ·   ".join(numbers))  # the raw readings, for those who want them (P2-13)
        self._say(why(reasons))  # why it isn't good, on the page (was tooltip only)


RESULT_WORDS = {"good": tr("good"), "watch": tr("worth a look"), "bad": tr("needs attention")}
REST_MAX_MG = 15.0  # resting vibration above this = held or moving (a controller flat on a table reads ~3 mg, §39)

__all__ = ["HapticsPage", "OutputState", "StatusFlash"]
