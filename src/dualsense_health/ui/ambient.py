"""Ambient space behind every page: the PlayStation feeling (PROJECT_NOTES §28.4).

Three slow layers on a black (or white) field, inspired by the consoles' own system UIs:
  • haze    — a few very faint deep-blue light pools drifting slowly (PS5's quiet depth)
  • dust    — particles at three depths, drifting and twinkling (PS4's floating particles)
  • ribbon  — thin flowing light lines low on the screen (the PS3 menu's waves)
It reacts to the real controller: tilting it shifts the layers with parallax; a button press sends a soft
brightening pulse through the dust. Everything is slow and low-contrast so text stays effortless to read.
"""

from __future__ import annotations

import math
import os
import random
import time

from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import QWidget

from . import theme

FPS = 60
HAZE_SCALE = 4  # the haze layer is rendered at 1/4 size...
HAZE_EVERY_S = 0.2  # ...and refreshed 5 times a second (it moves a few pixels a second)
IDLE_FPS = 8  # when the app isn't the active window


class AmbientStage(QWidget):
    def __init__(self, parent: QWidget | None = None, seed: int = 11) -> None:
        super().__init__(parent)
        rng = random.Random(seed)
        # particles: (x 0..1, y 0..1, depth 0..1, phase, speed)
        self.dust = [(rng.random(), rng.random(), rng.choice((0.25, 0.55, 1.0)), rng.uniform(0, 6.28),
                      rng.uniform(0.004, 0.012)) for _ in range(120)]
        self.haze = [(0.28, 0.32, 0.55, 0.0), (0.74, 0.58, 0.48, 2.1), (0.52, 0.86, 0.62, 4.0)]
        self._t0 = time.monotonic()
        self._tilt = [0.0, 0.0]  # eased parallax from the controller's tilt
        self._tilt_target = (0.0, 0.0)
        self._pulse = 0.0  # brightening after a button press
        self._frame: QPixmap | None = None  # the last drawn frame (see paintEvent)
        self._frame_key: tuple = ()
        self._frame_due = True
        self._haze: QImage | None = None
        self._haze_key: tuple = ()
        self._haze_t = -1.0
        self._haze_pres = -1.0
        self.presence = 0.0  # 0 → 1 as the app opens: the space blooms in with the opening sound (§38)
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)  # even frame pacing (a coarse timer wobbles ±5 %)
        self._timer.timeout.connect(self._tick)
        self._last_tick = time.monotonic()
        self._base: QPixmap | None = None  # field + haze: changes 5× a second, copied into every frame
        self._base_key: tuple = ()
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

    def _haze_image(self, w: int, h: int, t: float, dark: bool, pres: float) -> QImage:
        dpr = self.devicePixelRatioF()
        key = (w, h, dark, dpr)
        stale = (self._haze is None or self._haze_key != key or t - self._haze_t >= HAZE_EVERY_S
                 or abs(pres - self._haze_pres) > 0.02)
        if not stale:
            return self._haze
        sw, sh = max(1, w // HAZE_SCALE), max(1, h // HAZE_SCALE)
        img = QImage(sw, sh, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(Qt.GlobalColor.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(sw / w, sh / h)
        tx, tz = self._tilt
        for i, (hx, hy, size, ph) in enumerate(self.haze):
            cx = (hx + 0.06 * math.sin(t * 0.05 + ph) - tx * 0.03 * (i + 1)) * w
            cy = (hy + 0.05 * math.cos(t * 0.04 + ph) + tz * 0.03 * (i + 1)) * h
            r = size * max(w, h) * (0.95 + 0.05 * math.sin(t * 0.1 + ph))
            g = QRadialGradient(QPointF(cx, cy), r)
            col = QColor("#1546C8" if dark else "#9FB8FF")
            col.setAlphaF((0.065 if dark else 0.09) * (0.8 + 0.2 * math.sin(t * 0.13 + ph)) * pres)
            g.setColorAt(0.0, col)
            edge = QColor(col)
            edge.setAlphaF(0.0)
            g.setColorAt(1.0, edge)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(g)
            p.drawEllipse(QPointF(cx, cy), r, r)

        p.end()
        # scaled up once per refresh (not per frame): the frame then copies it 1:1
        full = img.scaled(round(w * dpr), round(h * dpr), Qt.AspectRatioMode.IgnoreAspectRatio,
                          Qt.TransformationMode.SmoothTransformation)
        full.setDevicePixelRatio(dpr)
        self._haze, self._haze_key, self._haze_t, self._haze_pres = full, key, t, pres
        return full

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

        # field + haze: faint light pools, drifting on long loops. Soft and slow, so the haze is drawn at a quarter
        # of the size and only a few times a second, then scaled up; field and haze together are kept as one
        # pixmap (a plain copy per frame: an image drawn onto a pixmap is converted every time, ~0.7 ms)
        haze = self._haze_image(w, h, t, dark, pres)
        key = (self._haze_t, self._haze_pres, self._haze_key, theme.BG)
        if self._base is None or self._base_key != key:
            dpr = self.devicePixelRatioF()
            base = QPixmap(round(w * dpr), round(h * dpr))
            base.setDevicePixelRatio(dpr)
            bp = QPainter(base)
            bp.fillRect(self.rect(), QColor(theme.BG))
            bp.drawImage(0, 0, haze)
            bp.end()
            self._base, self._base_key = base, key
        p.drawPixmap(0, 0, self._base)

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
            col = QColor("#6FA3FF" if dark else "#5B7FD6")
            col.setAlphaF(((0.045 if dark else 0.06) + 0.012 * math.sin(t * 0.5 + k)) * pres)
            p.setPen(QPen(col, 1.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)

        # dust: three depths, slow upward drift, twinkle, parallax with tilt, pulse on press
        p.setPen(Qt.PenStyle.NoPen)
        for x0, y0, depth, ph, speed in self.dust:
            x = ((x0 + math.sin(t * 0.03 + ph) * 0.01 - tx * 0.02 * depth) % 1.0) * w
            y = ((y0 - t * speed * depth) % 1.0) * h + tz * 14 * depth
            twinkle = 0.55 + 0.45 * math.sin(t * (0.6 + depth) + ph)
            a = (0.10 + 0.30 * depth) * twinkle * (1.0 + 1.6 * self._pulse)
            col = QColor("#CFE0FF" if dark else "#7F95C4")
            col.setAlphaF(min(0.85, a if dark else a * 0.7) * pres)
            p.setBrush(col)
            r = 0.5 + 1.1 * depth
            p.drawEllipse(QPointF(x, y), r, r)
