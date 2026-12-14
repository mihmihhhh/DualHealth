"""The Xbox controller as games see it (Compatibility page): every input of the Xbox 360 pad, lit from the very report
the translator sends (translator/xusb.from_state), so what lights here is exactly what a game receives.

Same language as the DualSense constellation (widgets/glyphs.py): outlines, pressed = lit, inputs already seen stay
brighter, so the ones not yet tried stand out without any text. Drawn in its own 1000 × 520 space.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ...i18n import tr
from ...translator import xusb
from .. import theme
from ..design import mix
from .glyphs import trigger_path

X0, X1, Y1 = 170.0, 830.0, 440.0  # the drawing's own extent in its 1000-wide space: crop the empty sides

STICK_SEEN = 0.6  # of full tilt: a stick counts as working once it has gone this far
TRIGGER_SEEN = 200  # of 255: a trigger counts once it has been pulled this deep

# (key, label) of every input the Xbox pad has, in the order a person would try them
INPUTS = (("a", "A"), ("b", "B"), ("x", "X"), ("y", "Y"), ("lb", "LB"), ("rb", "RB"), ("lt", "LT"), ("rt", "RT"),
          ("up", "D-pad up"), ("down", "D-pad down"), ("left", "D-pad left"), ("right", "D-pad right"),
          ("ls", "Left stick"), ("rs", "Right stick"), ("l3", "Left stick click"), ("r3", "Right stick click"),
          ("back", "Back"), ("start", "Start"), ("guide", "Guide"))
BITS = {"a": xusb.A, "b": xusb.B, "x": xusb.X, "y": xusb.Y, "lb": xusb.LEFT_SHOULDER, "rb": xusb.RIGHT_SHOULDER,
        "up": xusb.DPAD_UP, "down": xusb.DPAD_DOWN, "left": xusb.DPAD_LEFT, "right": xusb.DPAD_RIGHT,
        "l3": xusb.LEFT_THUMB, "r3": xusb.RIGHT_THUMB, "back": xusb.BACK, "start": xusb.START, "guide": xusb.GUIDE}
# where the DualSense input that makes each one sits (for the hover text and the page's line)
FROM = {"a": "Cross", "b": "Circle", "x": "Square", "y": "Triangle", "lb": "L1", "rb": "R1", "lt": "L2", "rt": "R2",
        "up": "D-pad up", "down": "D-pad down", "left": "D-pad left", "right": "D-pad right", "ls": "Left stick",
        "rs": "Right stick", "l3": "L3", "r3": "R3", "back": "Create or touchpad click", "start": "Options",
        "guide": "PS"}


def pressed(r: xusb.XusbReport) -> set[str]:
    """The inputs held right now in one Xbox report."""
    on = {k for k, bit in BITS.items() if r.buttons & bit}
    if r.left_trigger > 30:
        on.add("lt")
    if r.right_trigger > 30:
        on.add("rt")
    for key, (x, y) in (("ls", (r.lx, r.ly)), ("rs", (r.rx, r.ry))):
        if max(abs(x), abs(y)) > 32767 * 0.25:
            on.add(key)
    return on


def seen(r: xusb.XusbReport) -> set[str]:
    """The inputs this report proves are working: buttons when pressed, triggers and sticks only when pushed far
    (a light touch, or drift, doesn't count as having tried them)."""
    out = {k for k, bit in BITS.items() if r.buttons & bit}
    if r.left_trigger >= TRIGGER_SEEN:
        out.add("lt")
    if r.right_trigger >= TRIGGER_SEEN:
        out.add("rt")
    for key, (x, y) in (("ls", (r.lx, r.ly)), ("rs", (r.rx, r.ry))):
        if max(abs(x), abs(y)) >= 32767 * STICK_SEEN:
            out.add(key)
    return out


class PadBase(QWidget):
    """What both pads share: the inputs seen so far (`tested`), the lit ones (`_on`), the pens, letters and captions.
    A pad is physical: it is drawn left to right in every language, Arabic included."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.tested: set[str] = set()
        self._on: set[str] = set()
        self.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.setMinimumSize(420, 230)

    def reset(self) -> None:
        self.tested.clear()
        self.update()

    def _colours(self, key: str) -> tuple[QPen, QColor | None]:
        base = theme.TEXT if key in self.tested else theme.GLYPH
        if key in self._on:
            return QPen(QColor(theme.GLYPH_LIT), 2.0), QColor(theme.GLYPH_LIT)
        return QPen(QColor(base), 1.3), None

    def _shape(self, p: QPainter, key: str, draw) -> None:
        pen, fill = self._colours(key)
        p.setPen(pen)
        p.setBrush(fill if fill is not None else Qt.BrushStyle.NoBrush)
        draw()

    def _letter(self, p: QPainter, key: str, text: str, c: QPointF, size: float = 26) -> None:
        f = QFont(theme.ui_font(size, QFont.Weight.Medium))
        p.setFont(f)
        colour = QColor(theme.BG) if key in self._on else QColor(theme.TEXT if key in self.tested else theme.GLYPH)
        p.setPen(colour)
        # the rect is taller than the ink so the font's whole line box fits (the fit audit measures it)
        p.drawText(QRectF(c.x() - 30, c.y() - 24, 60, 48), Qt.AlignmentFlag.AlignCenter, text)

    def _caption(self, p: QPainter, text: str, c: QPointF) -> None:
        f = QFont(theme.ui_font(19))
        p.setFont(f)
        p.setPen(QColor(theme.MUTED))
        p.drawText(QRectF(c.x() - 70, c.y() - 20, 140, 40), Qt.AlignmentFlag.AlignCenter, text)

    def _stick(self, p: QPainter, key: str, click: str, centre: tuple[float, float], tilt: tuple[float, float]) -> None:
        """A stick: the ring it moves in, and the cap following the values games get (tilt is -1…1, down is +)."""
        hair = QColor(theme.HAIRLINE if theme.MODE == "dark" else theme.FAINT)
        sx, sy = centre
        p.setPen(QPen(hair, 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QPointF(sx, sy), 50, 50)
        c = QPointF(sx + tilt[0] * 26, sy + tilt[1] * 26)
        pen, fill = self._colours(click)
        moved, _ = self._colours(key)
        p.setPen(QPen(mix(moved.color(), theme.GLYPH_LIT, 0.6 if key in self._on else 0.0), 1.3)
                 if fill is None else pen)
        p.setBrush(fill if fill is not None else Qt.BrushStyle.NoBrush)
        p.drawEllipse(c, 24, 24)

    def _fit_view(self, p: QPainter) -> None:
        """Scale the drawing's own X0..X1 × 0..Y1 space into the widget, centred."""
        w, h = X1 - X0, Y1
        scale = min(self.width() / w, self.height() / h)
        p.translate((self.width() - w * scale) / 2, (self.height() - h * scale) / 2)
        p.scale(scale, scale)
        p.translate(-X0, 0)


class XboxPadView(PadBase):
    """Set a report with `set_report`; `tested` holds every input seen so far (`reset` clears it)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.report = xusb.XusbReport()
        self.setAccessibleName(tr("Xbox controller as games see it"))

    def set_report(self, r: xusb.XusbReport) -> bool:
        """True when this report showed an input for the first time."""
        on = pressed(r)
        new = seen(r) - self.tested
        if r != self.report or on != self._on or new:
            self.report, self._on = r, on
            self.tested |= new
            self.update()
        return bool(new)

    # ------------------------------------------------------------------------------------------ painting
    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._fit_view(p)
        r = self.report

        # triggers: LT / RT fill from the bottom with how deep they are pulled
        for key, x, val in (("lt", 230, r.left_trigger), ("rt", 770, r.right_trigger)):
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
            if not val:
                self._letter(p, key, key.upper(), QPointF(x, 58), 22)
        for key, x in (("lb", 230), ("rb", 770)):
            self._shape(p, key, lambda x=x: p.drawRoundedRect(QRectF(x - 54, 106, 108, 18), 9, 9))
            self._caption(p, key.upper(), QPointF(x, 142))

        # Back · Guide · Start
        self._shape(p, "back", lambda: p.drawRoundedRect(QRectF(405, 166, 30, 18), 9, 9))
        self._caption(p, tr("Back"), QPointF(420, 204))
        self._shape(p, "guide", lambda: p.drawEllipse(QPointF(500, 175), 24, 24))
        self._caption(p, tr("Guide"), QPointF(500, 218))
        self._shape(p, "start", lambda: p.drawRoundedRect(QRectF(565, 166, 30, 18), 9, 9))
        self._caption(p, tr("Start"), QPointF(580, 204))

        # sticks: the left one high (Xbox layout), the right one low; the cap follows the values games get
        for key, click, centre, (x, y) in (("ls", "l3", (265, 255), (r.lx, r.ly)),
                                           ("rs", "r3", (625, 380), (r.rx, r.ry))):
            self._stick(p, key, click, centre, (x / 32767, -y / 32767))  # XInput up is +: the screen's up is -

        # d-pad: a plus of four keys, low on the left (Xbox layout)
        dx0, dy0 = 375, 380
        for key, (ox, oy) in (("up", (0, -1)), ("down", (0, 1)), ("left", (-1, 0)), ("right", (1, 0))):
            cx, cy = dx0 + ox * 34, dy0 + oy * 34
            self._shape(p, key, lambda cx=cx, cy=cy: p.drawRoundedRect(QRectF(cx - 17, cy - 17, 34, 34), 6, 6))

        # face buttons: Y top, B right, A bottom, X left
        fx, fy = 770, 255
        for key, (ox, oy) in (("y", (0, -1)), ("b", (1, 0)), ("a", (0, 1)), ("x", (-1, 0))):
            c = QPointF(fx + ox * 50, fy + oy * 50)
            self._shape(p, key, lambda c=c: p.drawEllipse(c, 23, 23))
            self._letter(p, key, key.upper(), c)
