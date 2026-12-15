"""Spatial glyphs: the controller as a constellation of outlined inputs (no body; the 3D model comes later),
a large trigger outline that fills with pressure, and the overview's orbit (an attitude ring driven by the
controller's own motion sensor).
"""

from __future__ import annotations

import math
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from ...protocol.input_report import ControllerState
from .. import theme
from ..design import glow, mix

W, H = 1000.0, 520.0
DECAY = 0.22  # seconds for a press to fade out
ATTACK = 0.07  # seconds to light fully: a press starts at 40 % and swells, instead of a hard flash (UX audit P3-4)
FACE = {"triangle": (0, -1), "circle": (1, 0), "cross": (0, 1), "square": (-1, 0)}
DPAD = {"dpad_up": (0, -1), "dpad_right": (1, 0), "dpad_down": (0, 1), "dpad_left": (-1, 0)}


def trigger_path(r: QRectF) -> QPainterPath:
    """Outline of a trigger seen from the front: rounded top, straight sides, soft bottom."""
    p = QPainterPath()
    top = r.top() + r.width() * 0.32
    p.moveTo(r.left(), r.bottom() - 8)
    p.lineTo(r.left(), top)
    p.quadTo(r.left(), r.top(), r.center().x(), r.top())
    p.quadTo(r.right(), r.top(), r.right(), top)
    p.lineTo(r.right(), r.bottom() - 8)
    p.quadTo(r.right(), r.bottom(), r.right() - 8, r.bottom())
    p.lineTo(r.left() + 8, r.bottom())
    p.quadTo(r.left(), r.bottom(), r.left(), r.bottom() - 8)
    p.closeSubpath()
    return p


def draw_symbol(p: QPainter, name: str, c: QPointF, s: float) -> None:
    if name == "triangle":
        t = QPainterPath()
        t.moveTo(c.x(), c.y() - s)
        t.lineTo(c.x() + s * 0.95, c.y() + s * 0.7)
        t.lineTo(c.x() - s * 0.95, c.y() + s * 0.7)
        t.closeSubpath()
        p.drawPath(t)
    elif name == "circle":
        p.drawEllipse(c, s * 0.85, s * 0.85)
    elif name == "cross":
        p.drawLine(c + QPointF(-s * 0.75, -s * 0.75), c + QPointF(s * 0.75, s * 0.75))
        p.drawLine(c + QPointF(-s * 0.75, s * 0.75), c + QPointF(s * 0.75, -s * 0.75))
    elif name == "square":
        p.drawRect(QRectF(c.x() - s * 0.7, c.y() - s * 0.7, s * 1.4, s * 1.4))


class InputConstellation(QWidget):
    """Every input as an outline. Pressing lights it up (instant on, soft fade out). Inputs you've used stay
    brighter, so untested ones stand out without any text."""

    def __init__(self, parent: QWidget | None = None, track_tested: bool = True) -> None:
        super().__init__(parent)
        self.setLayoutDirection(Qt.LayoutDirection.LeftToRight)  # physical: never mirrored (RTL)
        self.state: ControllerState | None = None
        self.track_tested = track_tested
        self.tested: set[str] = set()
        self._lit: dict[str, float] = {}
        self._seen: tuple = ()
        self._last = time.monotonic()
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)  # even 60 fps pacing
        self._timer.timeout.connect(self._tick)
        self.setMinimumSize(420, 240)

    def reset(self) -> None:
        self.tested.clear()
        self._seen = ()
        self.update()

    def set_state(self, s: ControllerState) -> None:
        self.state = s
        pressed = set(s.buttons.pressed())
        if s.l2 > 15:
            pressed.add("l2")
        if s.r2 > 15:
            pressed.add("r2")
        from .. import theme

        for name in pressed:
            if theme.REDUCED_MOTION:
                self._lit[name] = 1.0
            else:
                self._lit[name] = max(self._lit.get(name, 0.0), 0.4)  # visible at once, full a moment later
            if self.track_tested:
                self.tested.add(name)
        if self._lit and not self._timer.isActive():
            self._last = time.monotonic()
            self._timer.start(16)
        # 60 states a second, but most look identical: repaint only when something drawn changed
        seen = (frozenset(pressed), s.l2, s.r2, tuple((t.x, t.y) for t in s.touch if t.active))
        if seen != self._seen:
            self._seen = seen
            self.update()

    def _tick(self) -> None:
        now = time.monotonic()
        dt, self._last = now - self._last, now
        held = set(self.state.buttons.pressed()) if self.state else set()
        for k in list(self._lit):
            if k in held or (k in ("l2", "r2") and self._lit[k] < 1.0 and self._seen and k in self._seen[0]):
                self._lit[k] = min(1.0, self._lit[k] + dt / ATTACK)
                continue
            self._lit[k] = max(0.0, self._lit[k] - dt / DECAY)
            if self._lit[k] == 0:
                del self._lit[k]
        if not self._lit:
            self._timer.stop()
        self.update()

    # ------------------------------------------------------------------------------------------ paint
    def _pen(self, name: str) -> tuple[QPen, QColor]:
        lit = self._lit.get(name, 0.0)
        base = theme.TEXT if name in self.tested else theme.GLYPH
        stroke = mix(base, theme.GLYPH_LIT, lit)
        fill = QColor(theme.GLYPH_LIT)
        fill.setAlphaF(0.72 * lit)  # softer lit fill: present, not shouting (UX audit P3-5)
        return QPen(stroke, 1.3), fill

    def _shape(self, p: QPainter, name: str, draw) -> None:
        pen, fill = self._pen(name)
        p.setPen(pen)
        p.setBrush(fill)
        draw()

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        scale = min(self.width() / W, self.height() / H)
        p.translate((self.width() - W * scale) / 2, (self.height() - H * scale) / 2)
        p.scale(scale, scale)
        s = self.state

        # triggers: outline that fills from the bottom with pressure
        for name, x, val in (("l2", 230, s.l2 if s else 0), ("r2", 770, s.r2 if s else 0)):
            r = QRectF(x - 44, 20, 88, 70)
            path = trigger_path(r)
            pen, _ = self._pen(name)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
            if val:
                p.save()
                p.setClipPath(path)
                fill = QColor(theme.GLYPH_LIT)
                fill.setAlphaF(0.9)
                p.fillRect(QRectF(r.left(), r.bottom() - r.height() * val / 255, r.width(), r.height()), fill)
                p.restore()
        for name, x in (("l1", 230), ("r1", 770)):
            self._shape(p, name, lambda x=x: p.drawRoundedRect(QRectF(x - 54, 106, 108, 16), 8, 8))

        # create / options / touchpad
        self._shape(p, "create", lambda: p.drawRoundedRect(QRectF(356, 150, 12, 30), 6, 6))
        self._shape(p, "options", lambda: p.drawRoundedRect(QRectF(632, 150, 12, 30), 6, 6))
        pad = QRectF(392, 140, 216, 108)
        self._shape(p, "touchpad", lambda: p.drawRoundedRect(pad, 18, 18))
        if s:
            for t in s.touch:
                if t.active:
                    c = QPointF(pad.left() + t.x / 1920 * pad.width(), pad.top() + t.y / 1080 * pad.height())
                    glow(p, c, 16, theme.ACCENT, 0.5)
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QColor(theme.ACCENT))
                    p.drawEllipse(c, 4, 4)

        # d-pad: four soft-pointed keys
        cx, cy = 230, 236
        for name, (dx, dy) in DPAD.items():
            ang = math.atan2(dy, dx)
            path = QPainterPath()
            tip = QPointF(cx + dx * 18, cy + dy * 18)
            far = QPointF(cx + dx * 58, cy + dy * 58)
            nx, ny = -math.sin(ang), math.cos(ang)
            path.moveTo(tip)
            path.lineTo(QPointF(tip.x() + nx * 17 + dx * 12, tip.y() + ny * 17 + dy * 12))
            path.lineTo(QPointF(far.x() + nx * 17, far.y() + ny * 17))
            path.lineTo(QPointF(far.x() - nx * 17, far.y() - ny * 17))
            path.lineTo(QPointF(tip.x() - nx * 17 + dx * 12, tip.y() - ny * 17 + dy * 12))
            path.closeSubpath()
            self._shape(p, name, lambda path=path: p.drawPath(path))

        # face buttons
        fx, fy = 770, 236
        for name, (dx, dy) in FACE.items():
            c = QPointF(fx + dx * 46, fy + dy * 46)
            lit = self._lit.get(name, 0.0)
            self._shape(p, name, lambda c=c: p.drawEllipse(c, 21, 21))
            p.setPen(QPen(mix(theme.TEXT if name in self.tested else theme.GLYPH, theme.BG, lit), 1.3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            draw_symbol(p, name, c, 8)

        # sticks: outer ring, cap that follows the real stick
        for name, (sx, sy), (x, y) in (("l3", (410, 340), (s.left_x, s.left_y) if s else (128, 128)),
                                       ("r3", (590, 340), (s.right_x, s.right_y) if s else (128, 128))):
            pen, fill = self._pen(name)
            p.setPen(QPen(QColor(theme.HAIRLINE if theme.MODE == "dark" else theme.FAINT), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(sx, sy), 50, 50)
            c = QPointF(sx + (x - 128) / 127.5 * 26, sy + (y - 128) / 127.5 * 26)
            moved = abs(x - 128) > 12 or abs(y - 128) > 12
            p.setPen(QPen(mix(pen.color(), theme.GLYPH_LIT, 0.6 if moved else 0.0), 1.3))
            p.setBrush(fill)
            p.drawEllipse(c, 24, 24)

        # PS + mute
        self._shape(p, "ps", lambda: p.drawEllipse(QPointF(500, 318), 11, 11))
        self._shape(p, "mute", lambda: p.drawRoundedRect(QRectF(484, 350, 32, 10), 5, 5))


class TriggerGlyph(QWidget):
    """One big trigger outline: fills with pressure; zone ticks show where an effect pushes back."""

    def __init__(self, name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setLayoutDirection(Qt.LayoutDirection.LeftToRight)  # physical: never mirrored (RTL)
        self.name = name
        self.value = 0
        self.shown = 0.0
        self.zone: int | None = None  # where the motor arm sits (0..9), None = parked
        self.setMinimumSize(120, 170)
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)  # even 60 fps pacing
        self._timer.timeout.connect(self._tick)

    def set_value(self, v: int, zone: int | None) -> None:
        self.value, self.zone = v, zone
        if not self._timer.isActive():
            self._timer.start(16)

    def _tick(self) -> None:
        self.shown += (self.value - self.shown) * 0.35  # smooth follow
        if abs(self.value - self.shown) < 0.3:
            self.shown = float(self.value)
            self._timer.stop()
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = min(self.width() * 0.6, self.height() * 0.55)
        r = QRectF((self.width() - w) / 2, 6, w, w * 1.45)
        path = trigger_path(r)
        if self.shown > 0.5:
            p.save()
            p.setClipPath(path)
            fill = QColor(theme.GLYPH_LIT)
            fill.setAlphaF(0.72)  # softer fill (UX audit P3-5)
            h = r.height() * self.shown / 255
            p.fillRect(QRectF(r.left(), r.bottom() - h, r.width(), h), fill)
            p.restore()
        p.setPen(QPen(QColor(theme.TEXT), 1.3))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        # resistance zone: a short ink line where the motor arm sits (zone 0 = top of travel)
        if self.zone is not None and self.zone < 9:
            y = r.bottom() - r.height() * (self.zone + 0.5) / 10
            pen = QPen(QColor(theme.ACCENT), 2)
            p.setPen(pen)
            p.drawLine(QPointF(r.left() - 12, y), QPointF(r.left() - 4, y))
            p.drawLine(QPointF(r.right() + 4, y), QPointF(r.right() + 12, y))


class OrbitView(QWidget):
    """Overview hero until the 3D model exists: an orbit ring that tilts with the real controller (from its
    accelerometer), around a softly breathing core. Reserved space for the 3D DualSense."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setLayoutDirection(Qt.LayoutDirection.LeftToRight)  # physical: never mirrored (RTL)
        self.pitch = 0.0
        self.roll = 0.0
        self._target = (0.0, 0.0)
        self._t0 = time.monotonic()
        self.live = False
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._tick)  # 60 fps while shown; stopped while hidden or nobody's looking
        self._last = time.monotonic()
        self.setMinimumSize(360, 260)

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        from ..activity import AWAY, activity

        if not getattr(self, "_watching", False):
            self._watching = True
            activity().changed.connect(self._on_level)  # a bound slot: disconnected automatically with the widget
        if activity().level != AWAY:
            self._timer.start(self._interval(activity().level))

    @staticmethod
    def _interval(level: str) -> int:
        from ..activity import BEHIND

        return 66 if level == BEHIND else 16  # another app in front: 15 fps, still alive, a quarter of the work

    def _on_level(self, level: str) -> None:
        from ..activity import AWAY

        if level == AWAY:
            self._timer.stop()
        elif self.isVisible():
            self._timer.start(self._interval(level))

    def hideEvent(self, e) -> None:  # noqa: N802
        self._timer.stop()
        super().hideEvent(e)

    def set_accel(self, ax: float, ay: float, az: float) -> None:
        # DualSense resting flat: gravity on +Y. Pitch = tilt forward/back, roll = side to side.
        pitch = math.atan2(az, ay) if (ay or az) else 0.0
        roll = math.atan2(ax, ay) if (ax or ay) else 0.0
        self._target = (max(-1.2, min(1.2, pitch)), max(-1.2, min(1.2, roll)))
        self.live = True

    def _tick(self) -> None:
        if not self.isVisible():
            return  # hidden page: no work at all
        now = time.monotonic()
        dt, self._last = min(0.1, now - self._last), now
        ease = 1.0 - (1.0 - 0.12) ** (dt * 30)  # tuned per 1/30 s step: same feel at any frame rate
        self.pitch += (self._target[0] - self.pitch) * ease
        self.roll += (self._target[1] - self.roll) * ease
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = QPointF(self.width() / 2, self.height() / 2)
        rad = min(self.width(), self.height() * 1.6) * 0.36
        breathe = 0.5 + 0.5 * math.sin((time.monotonic() - self._t0) * 1.4)
        glow(p, c, rad * 0.5, theme.MUTED, 0.06 + 0.04 * breathe)  # neutral: no blue glow (owner, 2026-12-13)
        p.save()
        p.translate(c)
        p.rotate(math.degrees(self.roll))
        squash = 0.22 + 0.6 * abs(math.sin(self.pitch + 0.25))
        for i, (k, a) in enumerate(((1.0, 0.55), (0.72, 0.28), (1.28, 0.14))):
            col = QColor(theme.TEXT)
            col.setAlphaF(a)
            p.setPen(QPen(col, 1.0 if i else 1.2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(0, 0), rad * k, rad * k * squash)
        # a satellite point riding the main orbit
        ang = (time.monotonic() - self._t0) * 0.6
        sat = QPointF(math.cos(ang) * rad, math.sin(ang) * rad * squash)
        glow(p, sat, 10, theme.TEXT, 0.35)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.TEXT))
        p.drawEllipse(sat, 2.4, 2.4)
        p.restore()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.TEXT))
        p.drawEllipse(c, 2.0, 2.0)
