"""Ambient space behind every page: the PlayStation feeling (PROJECT_NOTES §28.4).

A plain black (or white) field with one quiet movement: thin flowing lines low on the screen (the PS3 menu's waves),
in neutral ink. The blue light pools and the drifting dust were removed (owner, 2026-12-13). Tilting the real
controller moves the lines a little. Everything is slow and low-contrast so text stays effortless to read.
"""

from __future__ import annotations

import math
import os
import time

from PySide6.QtCore import QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QWidget

from . import theme, waves

FPS = 60
IDLE_FPS = 8  # when the app isn't the active window
TILT_PX = 20  # room above/below the band for the parallax from the controller's tilt
# The ribbon moves at the display rate (60 fps) while someone is there: presenting the window 60 times a second costs
# about +25 % of a core (+40 % with the 3D page), so it holds still once nobody has touched the app for this long (mouse
# movement over the window or a controller button resumes it). DSH_WAVE_ENGAGE_S overrides.
ENGAGE_S = float(os.environ.get("DSH_WAVE_ENGAGE_S", "90"))


class WaveRenderer:
    """The ribbon (ui/waves.py) as cached tiles + a paint call. Used by the stage (every page but the Overview) and by
    the WaveOverlay (the Overview, over the 3D view). The animation slides finished tiles, never redraws lines."""

    def __init__(self, gain: float = 1.0) -> None:
        self.gain = gain  # the opening titles draw the same lines brighter (ui/intro.py)
        self._key: tuple = ()
        self._tiles: list = []

    def tiles(self, w: int, h: int, dpr: float) -> list:
        key = (w, h, dpr, theme.MODE, theme.TEXT, self.gain)
        if self._key == key:
            return self._tiles
        bh = math.ceil(h * waves.BAND)
        dark = theme.MODE == "dark"
        tiles = []
        for lines, per, speed in waves.LAYERS:
            period = waves.period_px(w, per)
            cw = w + period  # the window plus one period to slide through
            pm = QPixmap(round(cw * dpr), round(bh * dpr))
            pm.setDevicePixelRatio(dpr)
            pm.fill(Qt.GlobalColor.transparent)
            q = QPainter(pm)
            q.setRenderHint(QPainter.RenderHint.Antialiasing)
            q.setBrush(Qt.BrushStyle.NoBrush)
            for k in lines:
                path = QPainterPath()
                for sx in range(0, cw + 8, 8):
                    y = waves.line_y(k, sx, period, bh, h)
                    path.moveTo(sx, y) if sx == 0 else path.lineTo(sx, y)
                col = QColor(theme.TEXT)  # neutral ink, no blue
                col.setAlphaF(min(1.0, waves.line_alpha(k, dark) * self.gain))
                q.setPen(QPen(col, 1.0))
                q.drawPath(path)
            q.end()
            tiles.append((pm, period, speed))
        self._key, self._tiles = key, tiles
        return tiles

    def paint(self, p: QPainter, w: int, h: int, dpr: float, x: int, y: int, t: float, alpha: float) -> None:
        """Both layers at time t, the band's top-left at (x, y) in painter coordinates."""
        for pm, period, speed in self.tiles(w, h, dpr):
            # a sub-pixel slide without a transform: Qt rounds a fractional translation to whole pixels (the line would
            # step 1 px every few frames) and a real transform runs bilinear on a thread pool (3x the CPU). Two
            # whole-pixel blits, weighted (1-f) and f, are the same linear interpolation on one thread.
            off = waves.offset(t, speed, period)
            i = int(off)
            f = off - i
            p.setOpacity(alpha * (1.0 - f))
            p.drawPixmap(x - i, y, pm)
            if f > 0.004:
                p.setOpacity(alpha * f)
                p.drawPixmap(x - i - 1, y, pm)


    def _grid(self, w: int, h: int) -> list:
        """Per layer, the trig of the tile's 8 px sample grid, made once: a morphing frame is then a few multiplies per
        point (the sines of u + phase expanded: sin u cos p + cos u sin p), not 2 sin() calls."""
        key = (w, h)
        if getattr(self, "_gkey", None) == key:
            return self._grids
        grids = []
        for lines, per, speed in waves.LAYERS:
            period = waves.period_px(w, per)
            xs = list(range(0, w + period + 8, 8))
            us = [x / period * 2 * math.pi for x in xs]
            trig = [(math.sin(u), math.cos(u), math.sin(2 * u), math.cos(2 * u)) for u in us]
            grids.append((lines, period, speed, xs, trig))
        self._gkey, self._grids = key, grids
        return grids

    def paint_morph(self, p: QPainter, w: int, h: int, x: int, y: int, t: float, alpha: float) -> None:
        """The ribbon while it undulates (the opening titles, waves.morph(t) > 0): every line redrawn as a vector
        path on the tiles' 8 px sample grid (so at e = 0 it is the tile to the sub-pixel). ~9 lines x ~170 points a
        frame: cheap for the few seconds it runs; the background never does this."""
        e = waves.morph(t)
        bh = math.ceil(h * waves.BAND)
        dark = theme.MODE == "dark"
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setOpacity(alpha)
        for lines, period, speed, xs, trig in self._grid(w, h):
            off = waves.offset(t, speed, period)
            n = min(len(xs), int((off + w) // 8) + 3)  # only the columns that can be on screen
            lo = max(0, int(off // 8) - 1)
            for k in lines:
                amp = h * (0.03 + 0.0075 * k) * (1.0 + waves.SWELL * e)
                ph = k * 0.62
                d1, d2 = waves.morph_phases(k)
                a1, a2 = ph - d1 * e, -ph * 1.7 - d2 * e
                c1, s1, c2, s2 = math.cos(a1), math.sin(a1), math.cos(a2), math.sin(a2)
                base = bh / 2 + (k - waves.LINES / 2) * 3.2 + y
                amp2 = amp * 0.45
                path = QPainterPath()
                for i in range(lo, n):
                    su, cu, s2u, c2u = trig[i]
                    yy = base + amp * (su * c1 + cu * s1) + amp2 * (s2u * c2 + c2u * s2)
                    px = x + xs[i] - off
                    path.moveTo(px, yy) if i == lo else path.lineTo(px, yy)
                col = QColor(theme.TEXT)
                col.setAlphaF(min(1.0, waves.line_alpha(k, dark) * self.gain))
                p.setPen(QPen(col, 1.0))
                p.drawPath(path)
        p.restore()


class AmbientStage(QWidget):
    resized = Signal()  # the stage changed size: widgets floating on it (the Overview's view pill) re-seat themselves
    engagedChanged = Signal(bool)  # noqa: N815 - someone is there (True) / nobody for ENGAGE_S: the waves hold still

    def __init__(self, parent: QWidget | None = None, seed: int = 11) -> None:
        super().__init__(parent)
        self._t0 = time.monotonic()
        self._tilt = [0.0, 0.0]  # eased parallax from the controller's tilt
        self._tilt_target = (0.0, 0.0)
        self._pulse = 0.0  # brightening after a button press
        self._renderer = WaveRenderer()
        self.presence = 0.0  # 0 → 1 as the app opens: the space blooms in with the opening sound (§38)
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)  # even frame pacing (a coarse timer wobbles ±5 %)
        self._timer.timeout.connect(self._tick)
        self._last_tick = time.monotonic()
        self.engaged = True  # a start counts as presence
        self._engaged_until = time.monotonic() + ENGAGE_S
        self._cursor = None
        self._watch = QTimer(self)  # 2 Hz: is anyone there? (a global cursor poll costs nothing; an event filter would)
        self._watch.setInterval(500)
        self._watch.timeout.connect(self._poll_presence)
        self._watch.start()
        self._covered = False  # the opening titles hide the whole stage: nothing to repaint (cover)
        self._holds: set[str] = set()  # who asked the waves to hold still (the 3D view while it is being dragged)
        self._backdrop: QWidget | None = None  # the 3D view, a full-window child BEHIND the page (set_backdrop)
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
        activity().park_while_away(self._watch)  # the presence poll has nobody to find while AWAY (§95)

    def _on_level(self, level: str) -> None:
        """§44: full rate in front, a slow drift behind other apps, nothing at all when nobody can see it."""
        from .activity import AWAY

        self._level = level
        self._apply_rate()
        if level != AWAY:
            self._last_tick = time.monotonic()
            self.update()

    def _apply_rate(self) -> None:
        from .activity import AWAY, BEHIND

        # under the 3D view the stage's waves are not seen (the view is opaque and draws its own, web/js/bg.js)
        if (self.reduced_motion or self._level == AWAY or not self.engaged or self.under_3d() or self._covered
                or (self._holds and self.presence >= 0.999)):
            self._timer.stop()
        else:
            self._timer.start(1000 // (IDLE_FPS if self._level == BEHIND else FPS))

    # ------------------------------------------------------------------------------------- 3D backdrop
    def set_backdrop(self, view: QWidget | None) -> None:
        """The 3D view fills the whole window BEHIND the page (so zooming in is never cropped by a cell): a child of
        this stage at the very bottom of the stack. The page, the chrome, the menus and the opening titles draw over
        it. Mouse events that nothing above it wants (the empty parts of the page) are handed to it (`_forward`)."""
        self._backdrop = view
        if view is not None:
            view.lower()
            view.setGeometry(self.rect())
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        else:
            self.unsetCursor()
        self._apply_rate()
        self.update()

    def under_3d(self) -> bool:
        return self._backdrop is not None and self._backdrop.isVisible()

    def refresh_rate(self) -> None:
        """The 3D view was shown or hidden: the waves start or stop (under it the page draws its own, web/js/bg.js)."""
        self._apply_rate()
        if not self.under_3d():
            self._last_tick = time.monotonic()
            self.update()

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        if self._backdrop is not None:
            self._backdrop.setGeometry(self.rect())
        self.resized.emit()

    # a mouse event the page above did not take comes up to the stage: it was meant for the controller. Qt would drop it
    # (the view is a sibling below the page, not a parent), so it is re-sent to the view's own surface. The press is
    # accepted here, which makes the stage the mouse grabber: the drag and the release arrive here too.
    def _forward(self, e) -> bool:
        view = self._backdrop
        if view is None or not view.isVisible():
            return False
        pos = self.mapFromGlobal(e.globalPosition())  # the view is the whole stage: stage coordinates are its own
        if isinstance(e, QMouseEvent):
            ev = QMouseEvent(e.type(), pos, pos, e.globalPosition(), e.button(), e.buttons(), e.modifiers())
            QApplication.sendEvent(view.focusProxy() or view, ev)
        else:
            # a wheel is handed over as a command: the page turns it into its own wheel event (a re-sent Qt wheel event
            # reaches Chromium without the pointing-device details it expects, and crashed it)
            dy = e.angleDelta().y() or e.pixelDelta().y()
            view.run("wheel", dy=-float(dy), x=pos.x(), y=pos.y())
        e.accept()
        return True

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if not self._forward(e):
            super().mousePressEvent(e)

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if not self._forward(e):
            super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        if not self._forward(e):
            super().mouseReleaseEvent(e)

    def mouseDoubleClickEvent(self, e) -> None:  # noqa: N802
        if not self._forward(e):
            super().mouseDoubleClickEvent(e)

    def wheelEvent(self, e) -> None:  # noqa: N802
        if not self._forward(e):
            super().wheelEvent(e)

    def hold(self, who: str, on: bool) -> None:
        """Hold the waves still (one last frame stays) while `who` needs the window quiet: the 3D controller on the
        Overview is a GL surface, and a moving background repaints everything under it (PROJECT_NOTES §32.5). The
        opening bloom finishes first; the waves move again once nobody holds them."""
        (self._holds.add if on else self._holds.discard)(who)
        self._last_tick = time.monotonic()
        self._apply_rate()
        self.update()

    def cover(self, on: bool) -> None:
        """Something opaque (the opening titles) covers the whole stage: its waves are not repainted underneath it. They
        carry on from the same clock (`_t0`) when it thins out, so the titles' copy of the lines lines up with them."""
        self._covered = on
        if on:
            self.presence = 1.0  # the waves are fully there when the cover lifts: it is only a cover, not the bloom
        self._last_tick = time.monotonic()
        self._apply_rate()
        self.update()

    @property
    def held(self) -> bool:
        return bool(self._holds)

    def settle_waves(self) -> None:
        """No opening titles: the whip (waves.clock) is already over, so the app opens on the slow background motion."""
        self._t0 -= waves.SETTLED_S + 1.0

    def set_reduced_motion(self, on: bool) -> None:
        self.reduced_motion = on
        self._apply_rate()
        self.update()

    # ------------------------------------------------------------------------------------- controller
    def set_tilt(self, ax: float, az: float) -> None:
        """Accelerometer in g: x = roll, z = pitch. Small parallax only."""
        self._tilt_target = (max(-1.0, min(1.0, ax)), max(-1.0, min(1.0, az)))

    def pulse(self) -> None:
        self._pulse = 1.0
        self.touch()

    def touch(self) -> None:
        """Someone is there: the waves move for the next ENGAGE_S seconds."""
        self._engaged_until = time.monotonic() + ENGAGE_S
        if not self.engaged:
            self._set_engaged(True)

    def _set_engaged(self, on: bool) -> None:
        self.engaged = on
        self._last_tick = time.monotonic()
        self._apply_rate()
        self.engagedChanged.emit(on)
        self.update()

    def _poll_presence(self) -> None:
        from PySide6.QtGui import QCursor

        pos = QCursor.pos()
        win = self.window()
        if pos != self._cursor:
            if self._cursor is not None and win.isActiveWindow() and win.frameGeometry().contains(pos):
                self.touch()
            self._cursor = pos
        if self.engaged and time.monotonic() > self._engaged_until:
            self._set_engaged(False)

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
        self.update(self._band())  # only the strip the waves live in
        if self._holds and self.presence >= 0.999:
            self._apply_rate()  # the bloom has finished: now hold still

    # ------------------------------------------------------------------------------------- paint
    def _band(self) -> QRect:
        """The strip the waves live in: centred in the WINDOW (waves.CENTRE, as everywhere), with room for the tilt."""
        bh = math.ceil(self.height() * waves.BAND)
        top = round(self.height() * waves.CENTRE - bh / 2) - TILT_PX
        return QRect(0, top, self.width(), bh + 2 * TILT_PX)

    def paintEvent(self, _e) -> None:  # noqa: N802
        """The page, its chips and buttons are see-through, so their own updates (a stick plot at 60 Hz) ask this widget
        to repaint too: the field is one fillRect and the waves are two blits of cached tiles, clipped to what asks.
        With reduced motion: one still frame per size/theme."""
        p = QPainter(self)
        p.fillRect(_e.rect(), QColor(theme.BG))  # a plain field: no light pools, no dust (owner, 2026-12-13)
        band = self._band()
        if not _e.rect().intersects(band):
            return
        t = 40.0 if self.reduced_motion else time.monotonic() - self._t0
        pres = 1.0 if self.reduced_motion else self.presence
        if pres <= 0.002:
            return
        p.setClipRect(_e.rect().intersected(band))
        self._renderer.paint(p, self.width(), self.height(), self.devicePixelRatioF(), 0,
                             band.top() + TILT_PX + round(self._tilt[1] * 18), t, pres)
