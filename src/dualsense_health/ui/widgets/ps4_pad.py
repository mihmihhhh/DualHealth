"""The PS4 controller as games see it (Compatibility page, PS4 mode, §98): every input of the DualShock 4, lit from the
very report the translator sends (translator/ds4.from_state, read back with ds4.unpack), so what lights here is exactly
what a game receives. Same language as the Xbox pad (widgets/xbox_pad.py): outlines, pressed = lit, inputs already
seen stay brighter. Drawn in the same 1000 × 520 space, so both pads fill the same slot.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ...i18n import tr
from ...protocol.constants import Hat
from ...translator import ds4
from .. import theme
from .glyphs import draw_symbol, trigger_path
from .xbox_pad import STICK_SEEN, TRIGGER_SEEN, PadBase

# (key, label) of every input the PS4 controller has, in the order a person would try them
INPUTS = (("cross", "Cross"), ("circle", "Circle"), ("square", "Square"), ("triangle", "Triangle"), ("l1", "L1"),
          ("r1", "R1"), ("l2", "L2"), ("r2", "R2"), ("up", "D-pad up"), ("down", "D-pad down"),
          ("left", "D-pad left"), ("right", "D-pad right"), ("ls", "Left stick"), ("rs", "Right stick"),
          ("l3", "L3"), ("r3", "R3"), ("share", "Share"), ("options", "Options"), ("ps", "PS"),
          ("click", "Touchpad click"), ("touch", "Touchpad touch"))
BITS_LOW = {"square": ds4.SQUARE, "cross": ds4.CROSS, "circle": ds4.CIRCLE, "triangle": ds4.TRIANGLE}
BITS_HIGH = {"l1": ds4.L1, "r1": ds4.R1, "share": ds4.SHARE, "options": ds4.OPTIONS, "l3": ds4.L3, "r3": ds4.R3}
HAT = {Hat.N: {"up"}, Hat.NE: {"up", "right"}, Hat.E: {"right"}, Hat.SE: {"down", "right"}, Hat.S: {"down"},
       Hat.SW: {"down", "left"}, Hat.W: {"left"}, Hat.NW: {"up", "left"}}
CENTRE = 128
TOUCH_X, TOUCH_Y = (390.0, 150.0), (220.0, 110.0)  # the touchpad's top-left corner and size in the drawing

NEUTRAL = ds4.unpack(ds4.neutral())


def _tilt(v: int) -> float:
    return (v - CENTRE) / 127.0


def pressed(f: dict) -> set[str]:
    """The inputs held right now in one unpacked PS4 report."""
    on = {k for k, bit in BITS_LOW.items() if f["low"] & bit}
    on |= {k for k, bit in BITS_HIGH.items() if f["high"] & bit}
    if f["high"] & ds4.L2 or f["l2"] > 30:
        on.add("l2")
    if f["high"] & ds4.R2 or f["r2"] > 30:
        on.add("r2")
    if f["special"] & ds4.PS:
        on.add("ps")
    if f["special"] & ds4.TOUCHPAD:
        on.add("click")
    if any(f["touch"]):
        on.add("touch")
    try:
        on |= HAT.get(Hat(f["dpad"]), set())
    except ValueError:
        pass
    for key, (x, y) in (("ls", (f["lx"], f["ly"])), ("rs", (f["rx"], f["ry"]))):
        if max(abs(_tilt(x)), abs(_tilt(y))) > 0.25:
            on.add(key)
    return on


def seen(f: dict) -> set[str]:
    """The inputs this report proves are working: buttons when pressed, triggers and sticks only when pushed far
    (a light touch, or drift, doesn't count as having tried them)."""
    out = {k for k, bit in BITS_LOW.items() if f["low"] & bit}
    out |= {k for k, bit in BITS_HIGH.items() if f["high"] & bit}
    if f["l2"] >= TRIGGER_SEEN:
        out.add("l2")
    if f["r2"] >= TRIGGER_SEEN:
        out.add("r2")
    if f["special"] & ds4.PS:
        out.add("ps")
    if f["special"] & ds4.TOUCHPAD:
        out.add("click")
    if any(f["touch"]):
        out.add("touch")
    try:
        out |= HAT.get(Hat(f["dpad"]), set())
    except ValueError:
        pass
    for key, (x, y) in (("ls", (f["lx"], f["ly"])), ("rs", (f["rx"], f["ry"]))):
        if max(abs(_tilt(x)), abs(_tilt(y))) >= STICK_SEEN:
            out.add(key)
    return out


class Ps4PadView(PadBase):
    """Set a report (the 63 bytes games get) with `set_report`; `tested` holds every input seen so far."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.fields = NEUTRAL
        self.setAccessibleName(tr("PS4 controller as games see it"))

    def set_report(self, report: bytes) -> bool:
        """True when this report showed an input for the first time."""
        f = ds4.unpack(report)
        on = pressed(f)
        new = seen(f) - self.tested
        if f != self.fields or on != self._on or new:
            self.fields, self._on = f, on
            self.tested |= new
            self.update()
        return bool(new)

    # ------------------------------------------------------------------------------------------ painting
    def _symbol(self, p: QPainter, key: str, c: QPointF) -> None:
        pen, fill = self._colours(key)
        p.setPen(pen)
        p.setBrush(fill if fill is not None else Qt.BrushStyle.NoBrush)
        p.drawEllipse(c, 23, 23)
        p.setPen(QPen(QColor(theme.BG) if key in self._on else pen.color(), 1.8))
        p.setBrush(Qt.BrushStyle.NoBrush)
        draw_symbol(p, key, c, 13)

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._fit_view(p)
        f = self.fields

        # triggers: L2 / R2 fill from the bottom with how deep they are pulled
        for key, x, val in (("l2", 250, f["l2"]), ("r2", 750, f["r2"])):
            box = QRectF(x - 44, 20, 88, 70)
            path = trigger_path(box)
            pen, _ = self._colours(key)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
            if val:
                p.save()
                p.setClipPath(path)
                fill = QColor(theme.GLYPH_LIT)
                fill.setAlphaF(0.9)
                p.fillRect(QRectF(box.left(), box.bottom() - box.height() * val / 255, box.width(), box.height()),
                           fill)
                p.restore()
            else:
                self._letter(p, key, key.upper(), QPointF(x, 58), 22)
        for key, x in (("l1", 250), ("r1", 750)):
            self._shape(p, key, lambda x=x: p.drawRoundedRect(QRectF(x - 54, 106, 108, 18), 9, 9))
            self._caption(p, key.upper(), QPointF(x, 142))

        # touchpad: lights when clicked; a finger on it shows as a dot where it is (up to two)
        tx, ty = TOUCH_X
        tw, th = TOUCH_Y
        pad = QRectF(tx, ty, tw, th)
        self._shape(p, "click", lambda: p.drawRoundedRect(pad, 14, 14))
        for finger in f["touch"]:
            if finger:
                fx = pad.left() + 14 + finger[0] / ds4.TOUCH_W * (pad.width() - 28)
                fy = pad.top() + 14 + finger[1] / ds4.TOUCH_H * (pad.height() - 28)
                lit = QColor(theme.GLYPH_LIT)
                p.setPen(QPen(lit, 1.5))
                p.setBrush(lit if "click" not in self._on else QColor(theme.BG))
                p.drawEllipse(QPointF(fx, fy), 9, 9)
                p.setBrush(Qt.BrushStyle.NoBrush)
        if not any(f["touch"]) and "click" not in self._on:
            self._caption(p, tr("Touchpad"), QPointF(pad.center().x(), pad.center().y()))

        # Share · Options beside the touchpad, the PS button under it
        self._shape(p, "share", lambda: p.drawRoundedRect(QRectF(342, 160, 22, 40), 8, 8))
        self._caption(p, tr("Share"), QPointF(353, 224))
        self._shape(p, "options", lambda: p.drawRoundedRect(QRectF(636, 160, 22, 40), 8, 8))
        self._caption(p, tr("Options"), QPointF(647, 224))
        self._shape(p, "ps", lambda: p.drawEllipse(QPointF(500, 318), 22, 22))
        self._letter(p, "ps", "PS", QPointF(500, 318), 16)

        # sticks: side by side and low (PS layout); the cap follows the values games get (down is +)
        for key, click, centre, (x, y) in (("ls", "l3", (385, 380), (f["lx"], f["ly"])),
                                           ("rs", "r3", (615, 380), (f["rx"], f["ry"]))):
            self._stick(p, key, click, centre, (_tilt(x), _tilt(y)))

        # d-pad: a plus of four keys, high on the left (PS layout)
        dx0, dy0 = 225, 240
        for key, (ox, oy) in (("up", (0, -1)), ("down", (0, 1)), ("left", (-1, 0)), ("right", (1, 0))):
            cx, cy = dx0 + ox * 34, dy0 + oy * 34
            self._shape(p, key, lambda cx=cx, cy=cy: p.drawRoundedRect(QRectF(cx - 17, cy - 17, 34, 34), 6, 6))

        # face buttons: triangle top, circle right, cross bottom, square left
        fx, fy = 775, 240
        for key, (ox, oy) in (("triangle", (0, -1)), ("circle", (1, 0)), ("cross", (0, 1)), ("square", (-1, 0))):
            self._symbol(p, key, QPointF(fx + ox * 50, fy + oy * 50))


__all__ = ["INPUTS", "Ps4PadView", "pressed", "seen"]
