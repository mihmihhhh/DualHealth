"""Ambient space behind every page: the PlayStation feeling (PROJECT_NOTES §28.4).

A plain black (or white) field with one quiet movement: thin flowing lines low on the screen (the PS3 menu's waves),
in neutral ink. The blue light pools and the drifting dust were removed (owner, 2026-12-13). Tilting the real
controller moves the lines a little. Everything is slow and low-contrast so text stays effortless to read.
"""

from __future__ import annotations

import math
import os
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QWidget

from . import theme

FPS = 60
IDLE_FPS = 8  # when the app isn't the active window


class AmbientStage(QWidget):
    def __init__(self, parent: QWidget | None = None, seed: int = 11) -> None:
        super().__init__(parent)
        self._t0 = time.monotonic()
        self._tilt = [0.0, 0.0]  # eased parallax from the controller's tilt
        self._tilt_target = (0.0, 0.0)
        self._pulse = 0.0  # brightening after a button press
        self._frame: QPixmap | None = None  # the last drawn frame (see paintEvent)
        self._frame_key: tuple = ()
        self._frame_due = True
        self.presence = 0.0  # 0 → 1 as the app opens: the space blooms in with the opening sound (§38)
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)  # even frame pacing (a coarse timer wobbles ±5 %)
        self._timer.timeout.connect(self._tick)
        self._last_tick = time.monotonic()
        # reduced motion (accessibility setting, also used by automated tests): one still frame, no animation
        self.reduced_motion = os.environ.get("DSH_REDUCED_MOTION") == "1"
        if not self.reduced_motion:
            try:
                from ..monitor import settings
                from ..storage.jsonfile import read_dict

                chosen = read_dict(settings._file()).get("reduced_motion")
                # never chosen in the app: follow the computer's own "Reduce motion" (UX audit P2-15)
                self.reduced_motion = bool(chosen) if chosen is not None else theme.os_reduce_motion()
            except Exception:  # noqa: BLE001
                pass
        if not self.reduced_motion:
            self._timer.start(1000 // FPS)
        else:
            self.presence = 1.0
        from .activity import activity

        self._level = activity().level
        activity().changed.connect(self._on_level)

    def _on_level(self, level: str) -> None:
        """§44: full rate in front, a slow drift behind other apps, nothing at all when nobody can see it."""
        from .activity import AWAY

        self._level = level
        self._apply_rate()
        if level != AWAY:
            self._frame_due = True
            self._last_tick = time.monotonic()
            self.update()

    def _apply_rate(self) -> None:
        from .activity import AWAY, BEHIND

        if self.reduced_motion or self._level == AWAY:
            self._timer.stop()
        else:
            self._timer.start(1000 // (IDLE_FPS if self._level == BEHIND else FPS))

    def set_reduced_motion(self, on: bool) -> None:
        self.reduced_motion = on
        self._frame_due = True
        self._apply_rate()
        self.update()

    # ------------------------------------------------------------------------------------- controller
    def set_tilt(self, ax: float, az: float) -> None:
        """Accelerometer in g: x = roll, z = pitch. Small parallax only."""
        self._tilt_target = (max(-1.0, min(1.0, ax)), max(-1.0, min(1.0, az)))

    def pulse(self) -> None:
        self._pulse = 1.0

    def _tick(self) -> None:
        now = time.monotonic()
        dt, self._last_tick = min(0.1, now - self._last_tick), now
        if not self.isVisible():
            return
        k = dt * 30  # the easing was tuned per 1/30 s step: the same speed at any frame rate
        ease = 1.0 - (1.0 - 0.06) ** k
        self._tilt[0] += (self._tilt_target[0] - self._tilt[0]) * ease
        self._tilt[1] += (self._tilt_target[1] - self._tilt[1]) * ease
        self._pulse = max(0.0, self._pulse - dt / 0.9)
        if self.presence < 0.999:  # eases in over ~2 s, like the bloom's swell
            self.presence = min(1.0, self.presence + ((1.0 - self.presence) * 0.045 + 0.002) * k)
        self._frame_due = True
        self.update()

    # ------------------------------------------------------------------------------------- paint
    def paintEvent(self, _e) -> None:  # noqa: N802
        """The pages, chips and buttons on top are see-through, so their own updates (a stick plot at 60 Hz) ask
        this widget to repaint too. Those repaints just copy the last frame; a new frame is only drawn when the
        clock ticks (≤ 60 fps), or once per size/theme with reduced motion."""
        dpr = self.devicePixelRatioF()
        key = (self.width(), self.height(), dpr, theme.MODE)
        if self._frame is None or self._frame_key != key or self._frame_due:
            frame = QPixmap(round(self.width() * dpr), round(self.height() * dpr))
            frame.setDevicePixelRatio(dpr)
            fp = QPainter(frame)
            self._draw(fp)
            fp.end()
            self._frame, self._frame_key, self._frame_due = frame, key, False
        QPainter(self).drawPixmap(0, 0, self._frame)

    def _draw(self, p: QPainter) -> None:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        dark = theme.MODE == "dark"
        t = 40.0 if self.reduced_motion else time.monotonic() - self._t0
        tx, tz = self._tilt
        pres = 1.0 if self.reduced_motion else self.presence

        # a plain field: no light pools, no dust (owner, 2026-12-13: "remove the blue gradients and background dots")
        p.fillRect(self.rect(), QColor(theme.BG))

        # ribbon: thin flowing lines in the lower third
        base_y = h * 0.78
        for k in range(9):
            path = QPainterPath()
            amp = h * (0.035 + 0.006 * k)
            ph = t * (0.22 + 0.015 * k) + k * 0.35
            for s in range(0, 61):
                x = w * s / 60
                y = (base_y + k * 3.2 + tz * 18
                     + amp * math.sin(x / w * 2.4 * math.pi + ph)
                     + amp * 0.45 * math.sin(x / w * 5.1 * math.pi - ph * 1.3))
                path.moveTo(x, y) if s == 0 else path.lineTo(x, y)
            col = QColor(theme.TEXT)  # neutral ink, no blue: the ribbon is the one quiet movement left
            # a touch more present than before (owner: "a bit more noticeable, not strong", like the PS3 waves)
            col.setAlphaF(((0.085 if dark else 0.09) + 0.02 * math.sin(t * 0.5 + k)) * pres)
            p.setPen(QPen(col, 1.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)

