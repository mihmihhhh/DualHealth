"""Haptics: two actuators in space. Feel the patterns; the check measures each side with the controller's own
accelerometer (rumble, USB + Bluetooth) and confirms HD haptics (audio channels 3/4, USB)."""

from __future__ import annotations

import math
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ...diagnostics import cause as cz
from ...diagnostics.actuators import analyse_actuator, vibration_mg
from ...haptics import audio, waveforms
from ...protocol.constants import Transport
from ...protocol.output_report import OutputState
from .. import theme
from ..design import Chip, Pill, glow
from ..hub import ControllerHub
from .common import actions_bar, hint, label, menu_pill, verdict_badge

RUMBLE = 200
STEP_S = 0.9


class ActuatorView(QWidget):
    """Left and right grips as outlines; rings ripple out from the side that's vibrating."""

    def __init__(self) -> None:
        super().__init__()
        self.level = {"left": 0.0, "right": 0.0}  # 0..1 how hard each side is driven right now
        self._t0 = time.monotonic()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self.setMinimumSize(520, 260)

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
        w, h = self.width(), self.height()
        t = time.monotonic() - self._t0
        for side, cx in (("left", w * 0.32), ("right", w * 0.68)):
            c = QPointF(cx, h * 0.5)
            grip = QPainterPath()
            r = QRectF(c.x() - 46, c.y() - 92, 92, 184)
            grip.addRoundedRect(r, 46, 46)
            lv = self.level[side]
            if lv > 0:
                glow(p, c, 120, theme.ACCENT, 0.18 * lv)
                for k in range(3):  # ripples
                    phase = (t * 1.6 + k / 3) % 1.0
                    col = QColor(theme.TEXT)
                    col.setAlphaF(0.35 * lv * (1 - phase))
                    p.setPen(QPen(col, 1))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    grow = 10 + phase * 70
                    p.drawRoundedRect(r.adjusted(-grow, -grow * 0.8, grow, grow * 0.8), 46 + grow, 46 + grow)
            jitter = math.sin(t * 90) * 1.6 * lv
            p.save()
            p.translate(jitter, 0)
            p.setPen(QPen(QColor(theme.TEXT), 1.3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(grip)
            p.restore()


class HapticsPage(QWidget):
    def __init__(self, hub: ControllerHub) -> None:
        super().__init__()
        self.hub = hub
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 8, 0, 0)
        lay.setSpacing(12)
        self.status = label("", "instruction")
        self.status.setMinimumHeight(28)
        lay.addWidget(self.status)
        self.view = ActuatorView()
        lay.addWidget(self.view, 1)
        row = QHBoxLayout()
        row.setSpacing(36)
        row.addStretch(1)
        self.result = {"left": QLabel(""), "right": QLabel("")}
        row.addWidget(self.result["left"])
        row.addWidget(self.result["right"])
        self.hd_chip = Chip("", "")
        row.addWidget(self.hd_chip)
        row.addStretch(1)
        lay.addLayout(row)
        self.detail = label("", "faint")
        lay.addWidget(self.detail)

        self.check_btn = Pill("Check actuators")
        feel = [("Rumble · left", lambda: self.rumble(RUMBLE, 0)), ("Rumble · right", lambda: self.rumble(0, RUMBLE)),
                ("Rumble · both", lambda: self.rumble(RUMBLE, RUMBLE)), ("-", None)]
        feel += [(f"HD · {name.lower()}", lambda n=name: self.hd(n)) for name in waveforms.PATTERNS]
        self.feel_btn = menu_pill("Feel", feel)
        self.actions = actions_bar(self.feel_btn, self.check_btn)
        self.hint = hint("Put the controller on a table for the check.\nHD haptics work best on the USB cable.")

        self.check_btn.clicked.connect(self.start_check)
        hub.disconnected.connect(self._on_disconnected)
        hub.connected.connect(lambda _i: self._update_hd_chip())
        self._steps: list = []
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._next_step)
        self._stop_timer = QTimer(self)
        self._stop_timer.setSingleShot(True)
        self._stop_timer.timeout.connect(self._stop_feel)
        self._bt_player = None
        self._bt_player_ds = None
        self._link_rate = 0.0
        self.hub.stats.connect(self._on_stats)
        self._update_hd_chip()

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
            return "Connect the controller first."
        if self.hub.simulate is not None:
            return "HD haptics aren't available on a simulated controller."
        if self.hub.ds.transport is Transport.BLUETOOTH:
            return "" if self._bt_streaming() else ("The Bluetooth link isn't carrying data. Restart the controller "
                                                    "(hold PS for 10 s, then press PS).")
        if not audio.available():
            return "The controller's audio device isn't showing up. Unplug and replug the cable."
        return ""

    def _update_hd_chip(self) -> None:
        if self._hd_ready():
            self.hd_chip.set("HD haptics ready", "good")
        elif self.hub.ds is None:
            self.hd_chip.set("", "")
        elif self.hub.simulate is not None:
            self.hd_chip.set("HD haptics: not simulated", "")
        elif self.hub.ds.transport is Transport.BLUETOOTH:
            self.hd_chip.set("HD haptics: Bluetooth link not ready", "watch")
        else:
            self.hd_chip.set("HD haptics: no audio device", "watch")

    # ------------------------------------------------------------------------------------------ feel
    def rumble(self, left: int, right: int, seconds: float = 1.2) -> None:
        if not self.hub.send(self.hub.output.with_(rumble_left=left, rumble_right=right)):
            self.status.setText("Connect the controller first.")
            return
        self.view.set_level("left", left / 255)
        self.view.set_level("right", right / 255)
        self._stop_timer.start(int(seconds * 1000))

    def hd(self, name: str) -> None:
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
            self.status.setText(self._hd_unavailable() or "Playing on the controller failed. Try again.")
            return
        self.view.set_level("left", 0.7)
        self.view.set_level("right", 0.7)
        self._stop_timer.start(int(len(wave) / waveforms.SR * 1000))

    def _stop_feel(self) -> None:
        if self.hub.output.rumble_left or self.hub.output.rumble_right:
            self.hub.send(self.hub.output.with_(rumble_left=0, rumble_right=0))
        self.view.set_level("left", 0)
        self.view.set_level("right", 0)

    def _on_disconnected(self, _reason: str) -> None:
        busy = self._timer.isActive() or bool(self._steps)
        self._timer.stop()
        self._stop_timer.stop()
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
        if busy:
            self.status.setText("Disconnected during the test, so there's no result. Reconnect and try again.")
        self._update_hd_chip()

    # ------------------------------------------------------------------------------------------ check
    def start_check(self) -> None:
        if self._timer.isActive() or self._steps:
            return  # already running (double click)
        if self.hub.ds is None:
            self.status.setText("Connect the controller first.")
            return
        self.check_btn.setEnabled(False)
        self.status.setText("Checking. Leave it on the table.")
        for side in ("left", "right"):
            self.result[side].setText("")
        self.detail.setText("")
        self._data: dict[str, list] = {}
        usb_hd = self._hd_ready()
        self._steps = [("rest", 0, 0), ("left", RUMBLE, 0), ("gap", 0, 0), ("right", 0, RUMBLE), ("gap", 0, 0)]
        if usb_hd:
            self._steps += [("hd_left", 0, 0), ("gap", 0, 0), ("hd_right", 0, 0)]
        self._steps.append(("done", 0, 0))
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
        self.hub.send(self.hub.output.with_(rumble_left=left, rumble_right=right))
        self.view.set_level("left", left / 255 if name != "hd_left" else 0.6)
        self.view.set_level("right", right / 255 if name != "hd_right" else 0.6)
        if name in ("hd_left", "hd_right"):
            wave = waveforms.tone(150, STEP_S)
            audio.play(wave if name == "hd_left" else None, wave if name == "hd_right" else None)
        if name != "gap":
            self.hub.begin_recording()
        self._timer.start(int((0.3 if name == "gap" else STEP_S) * 1000))

    def _finish(self) -> None:
        self.hub.send(self.hub.output.with_(rumble_left=0, rumble_right=0))
        self.view.set_level("left", 0)
        self.view.set_level("right", 0)
        self.check_btn.setEnabled(True)
        self.status.setText("")
        rest = self._data.get("rest", [])
        lines = []
        diags = []
        for side in ("left", "right"):
            r = analyse_actuator(side.capitalize(), rest, self._data.get(side, []))
            diags.append(cz.for_actuator(r))  # hardware or not (§53)
            verdict_badge(self.result[side], r.verdict.value,
                          {"good": f"{side.capitalize()} · works", "watch": f"{side.capitalize()} · weak",
                           "bad": f"{side.capitalize()} · not moving"}[r.verdict.value])
            self.result[side].setToolTip(r.summary())
            lines.append(f"{side.capitalize()} {r.rumble_mg:.0f} mg")
        if "hd_left" in self._data:
            hd = {s: vibration_mg(self._data[f"hd_{s}"]) for s in ("left", "right")}
            rest_mg = max(vibration_mg(rest), 0.5)
            ok = all(v > rest_mg * 2.2 for v in hd.values())
            lines.append(f"HD {hd['left']:.0f} / {hd['right']:.0f} mg")
            self.hd_chip.set("HD haptics respond" if ok else "HD haptics weak", "good" if ok else "watch")
        lines.append(f"resting {vibration_mg(rest):.0f} mg")
        hw = [d.line() for d in diags if d.cause is cz.Cause.HARDWARE]
        self.detail.setText("   ·   ".join(lines) + ("\n" + "\n".join(hw) if hw else ""))


__all__ = ["HapticsPage", "OutputState"]
