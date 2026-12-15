"""2D DualSense hero (no logos): white shell, black core, floating over a soft contact shadow.

Placeholder for the 3D model (PROJECT_NOTES §20, §28) and its 2D fallback. Inputs press in like the video (subtle),
with a PlayStation-blue fill so a tester can see what registered.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from ...protocol.input_report import ControllerState
from .. import theme
from ..design import contact_shadow, mix

W, H = 1000.0, 700.0  # design space (includes room for the shadow)
HERO_SCALE = 0.78  # leave air around the controller, like the video


def _body() -> QPainterPath:
    p = QPainterPath()
    p.moveTo(318, 118)
    p.lineTo(682, 118)
    p.cubicTo(800, 104, 892, 150, 918, 286)
    p.cubicTo(946, 430, 968, 560, 918, 602)
    p.cubicTo(872, 640, 826, 590, 790, 520)
    p.cubicTo(752, 446, 712, 418, 640, 412)
    p.lineTo(360, 412)
    p.cubicTo(288, 418, 248, 446, 210, 520)
    p.cubicTo(174, 590, 128, 640, 82, 602)
    p.cubicTo(32, 560, 54, 430, 82, 286)
    p.cubicTo(108, 150, 200, 104, 318, 118)
    p.closeSubpath()
    return p


def _core(body: QPainterPath) -> QPainterPath:
    band = QPainterPath()
    band.addPolygon(QPolygonF([QPointF(*xy) for xy in (
        (300, 252), (700, 252), (748, 330), (842, 590), (806, 628), (700, 440),
        (300, 440), (194, 628), (158, 590), (252, 330))]))
    band.closeSubpath()
    return body.intersected(band)


class Controller2D(QWidget):
    def __init__(self, parent: QWidget | None = None, shadow: bool = True) -> None:
        super().__init__(parent)
        self.setLayoutDirection(Qt.LayoutDirection.LeftToRight)  # physical: never mirrored (RTL)
        self.state: ControllerState | None = None
        self.shadow = shadow
        self.setMinimumSize(320, 220)
        self._body = _body()
        self._core = _core(self._body)

    def set_state(self, s: ControllerState) -> None:
        self.state = s
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        scale = min(self.width() / W, self.height() / H) * HERO_SCALE
        p.translate((self.width() - W * scale) / 2, (self.height() - H * scale) / 2)
        p.scale(scale, scale)
        s = self.state
        b = s.buttons if s else None
        accent = QColor(theme.ACCENT)
        key = QColor("#E7E9ED")
        key_line = QColor("#B9BEC7")
        dark = QColor(theme.CORE)
        part = QColor(theme.CORE_PART)

        if self.shadow:
            contact_shadow(p, QPointF(500, 650), 600, 40)

        # shoulders (behind the shell): L1/R1 bumpers + L2/R2 analog fill
        for x, l1, val in ((232, b and b.l1, s.l2 if s else 0), (768, b and b.r1, s.r2 if s else 0)):
            # L2/R2 sink back as they're pulled (analog), L1/R1 in front
            sink = 10 * val / 255
            trig = QRectF(x - 62, 84 + sink, 124, 46)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(mix(dark, accent, val / 255 * 0.85))
            p.drawRoundedRect(trig, 20, 20)
            p.setBrush(accent if l1 else part)
            p.drawRoundedRect(QRectF(x - 70, 108, 140, 20), 10, 10)

        # shell
        g = QLinearGradient(0, 110, 0, 640)
        g.setColorAt(0, QColor("#FFFFFF"))
        g.setColorAt(1, QColor(theme.SHELL))
        p.setPen(QPen(QColor(theme.SHELL_EDGE), 1.4))
        p.setBrush(QBrush(g))
        p.drawPath(self._body)
        p.setPen(QPen(QColor(theme.CORE_PART), 1.2))  # faint rim so the black core reads on a dark stage
        p.setBrush(dark)
        p.drawPath(self._core)

        # touchpad + lightbar
        pad = QRectF(336, 128, 328, 126)
        p.setPen(QPen(QColor("#E1E4E9"), 1.2))
        p.setBrush(accent if (b and b.touchpad) else QColor("#F7F8FA"))
        p.drawRoundedRect(pad, 16, 16)
        if s:
            for t in s.touch:
                if t.active:
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(accent)
                    p.drawEllipse(QPointF(pad.left() + t.x / 1920 * pad.width(),
                                          pad.top() + t.y / 1080 * pad.height()), 9, 9)
        glow = QColor("#3B82F6")
        for x in (329, 671):
            p.setPen(QPen(glow, 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(x, 142), QPointF(x, 244))

        # create / options
        for x, pressed in ((300, b and b.create), (700, b and b.options)):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(accent if pressed else key)
            p.drawRoundedRect(QRectF(x - 8, 150, 16, 36), 8, 8)

        # d-pad
        cx, cy = 222, 262
        for name, (dx, dy) in {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}.items():
            r = QRectF(cx + dx * 40 - 20, cy + dy * 40 - 20, 40, 40)
            p.setPen(QPen(key_line, 1))
            p.setBrush(accent if (b and getattr(b, f"dpad_{name}")) else key)
            p.drawRoundedRect(r, 9, 9)

        # face buttons
        fx, fy = 778, 262
        for name, dx, dy in (("triangle", 0, -1), ("circle", 1, 0), ("cross", 0, 1), ("square", -1, 0)):
            c = QPointF(fx + dx * 50, fy + dy * 50)
            pressed = bool(b and getattr(b, name))
            p.setPen(QPen(key_line, 1))
            p.setBrush(accent if pressed else key)
            p.drawEllipse(c, 24, 24)
            p.setPen(QPen(QColor("white") if pressed else QColor("#8C929C"), 2.2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            if name == "triangle":
                tri = QPainterPath()
                tri.moveTo(c.x(), c.y() - 10)
                tri.lineTo(c.x() + 10, c.y() + 7)
                tri.lineTo(c.x() - 10, c.y() + 7)
                tri.closeSubpath()
                p.drawPath(tri)
            elif name == "circle":
                p.drawEllipse(c, 9, 9)
            elif name == "cross":
                p.drawLine(c + QPointF(-8, -8), c + QPointF(8, 8))
                p.drawLine(c + QPointF(-8, 8), c + QPointF(8, -8))
            else:
                p.drawRect(QRectF(c.x() - 8, c.y() - 8, 16, 16))

        # sticks
        for (sx, sy), (x, y), click in (
            ((380, 336), (s.left_x, s.left_y) if s else (128, 128), b and b.l3),
            ((620, 336), (s.right_x, s.right_y) if s else (128, 128), b and b.r3),
        ):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#0E0F12"))
            p.drawEllipse(QPointF(sx, sy), 54, 54)
            ox, oy = (x - 128) / 127.5 * 24, (y - 128) / 127.5 * 24
            p.setBrush(accent if click else part)
            p.drawEllipse(QPointF(sx + ox, sy + oy), 38, 38)
            p.setPen(QPen(QColor("#3A3E46"), 1.4))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(sx + ox, sy + oy), 30, 30)

        # speaker dots, PS (plain circle, no logo), mute
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#3A3E46"))
        for row in range(2):
            for col in range(5 - row):
                p.drawEllipse(QPointF(476 + col * 12 + row * 6, 272 + row * 10), 2.2, 2.2)
        p.setBrush(accent if (b and b.ps) else part)
        p.drawEllipse(QPointF(500, 330), 17, 17)
        p.setBrush(QColor("#F2994A") if (b and b.mute) else part)
        p.drawRoundedRect(QRectF(480, 364, 40, 12), 6, 6)
