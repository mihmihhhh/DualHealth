"""The guide's pictures: a real screenshot with its annotations painted over it, and the drawn controller (front
and back).

Annotations are painted at run time, in the app's colours for the theme showing (the ink: white on dark, black
on light), with a thin halo in the page colour so they read on both the dark and the light parts of a
screenshot. The screenshots are the app as it looks in English, left to right: they are pictures, so a
mirrored (Arabic, Hebrew) window never flips them, and the marks keep their place on them. `paint_marks(...,
mirrored=True)` is for a picture that was itself taken in a mirrored window. The drawn controller is a
physical thing ("Create is the small button left of the touchpad" is true in every language), so it is never
mirrored either.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from ...i18n import tr
from .. import theme
from ..design import eased, run
from . import spec

BADGE_D = 20  # px: the number badge
STROKE = 2.4  # px: rings and arrows
HALO = 2.6  # px: the page-colour edge round every stroke, on each side
_IMAGES: dict[tuple[str, str, str], QImage] = {}


def _ink() -> QColor:
    return QColor(theme.ACCENT)


def _halo() -> QColor:
    c = QColor(theme.BG)
    c.setAlphaF(0.78)
    return c


def _pt(rect: QRectF, xy, mirrored: bool) -> QPointF:
    x = 1.0 - xy[0] if mirrored else xy[0]
    return QPointF(rect.left() + x * rect.width(), rect.top() + xy[1] * rect.height())


def ring_rect(rect: QRectF, mark: dict, mirrored: bool = False) -> QRectF:
    x, y, w, h = mark["rect"]
    if mirrored:
        x = 1.0 - (x + w)
    return QRectF(rect.left() + x * rect.width(), rect.top() + y * rect.height(), w * rect.width(), h * rect.height())


def ring_radius(r: QRectF) -> float:
    """Small things get a round ring, a pill a stadium; a big area (a whole drawing) a softly rounded frame."""
    return min(min(r.width(), r.height()) / 2, 26.0)


def badge_centre(rect: QRectF, mark: dict, mirrored: bool = False) -> QPointF:
    """Where a ring's number sits: given, or on the ring's upper corner (45° up and away from the centre)."""
    if "badge" in mark:
        return _pt(rect, mark["badge"], mirrored)
    r = ring_rect(rect, mark, mirrored)
    rad = ring_radius(r)
    c = QPointF(r.left() + rad, r.top() + rad)  # the rounded corner's centre
    k = math.sqrt(0.5) * rad
    return QPointF(c.x() - k, c.y() - k)


def _stroke(p: QPainter, path: QPainterPath) -> None:
    for colour, width in ((_halo(), STROKE + 2 * HALO), (_ink(), STROKE)):
        p.setPen(QPen(colour, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)


def _badge(p: QPainter, centre: QPointF, n: int) -> None:
    p.setPen(QPen(_halo(), HALO * 1.2))
    p.setBrush(_ink())
    p.drawEllipse(centre, BADGE_D / 2, BADGE_D / 2)
    p.setPen(QColor(theme.BG))
    p.setFont(theme.ui_font(12, QFont.Weight.Bold))
    p.drawText(QRectF(centre.x() - BADGE_D / 2, centre.y() - BADGE_D / 2, BADGE_D, BADGE_D),
               int(Qt.AlignmentFlag.AlignCenter), str(n))


def paint_marks(p: QPainter, rect: QRectF, marks: list[dict], opacity: float = 1.0, mirrored: bool = False) -> None:
    """Paint rings, arrows and number badges over `rect`, the picture's rectangle (badges last, on top)."""
    if not marks or opacity <= 0:
        return
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setOpacity(opacity)
    badges: list[tuple[QPointF, int]] = []
    for m in marks:
        kind = m.get("kind")
        if kind == "ring":
            r = ring_rect(rect, m, mirrored)
            path = QPainterPath()
            path.addRoundedRect(r, ring_radius(r), ring_radius(r))
            _stroke(p, path)
            if "n" in m:
                badges.append((badge_centre(rect, m, mirrored), int(m["n"])))
        elif kind == "arrow":
            a, b = _pt(rect, m["from"], mirrored), _pt(rect, m["to"], mirrored)
            dx, dy = b.x() - a.x(), b.y() - a.y()
            length = math.hypot(dx, dy) or 1.0
            bend = float(m.get("bend", 0.25)) * (-1 if mirrored else 1)
            ctrl = QPointF((a.x() + b.x()) / 2 - dy * bend, (a.y() + b.y()) / 2 + dx * bend)
            path = QPainterPath(a)
            path.quadTo(ctrl, b)
            tx, ty = b.x() - ctrl.x(), b.y() - ctrl.y()  # the tangent where it lands
            tl = math.hypot(tx, ty) or 1.0
            tx, ty = tx / tl, ty / tl
            head = min(11.0, length * 0.4)
            for ang in (math.radians(28), -math.radians(28)):
                hx = tx * math.cos(ang) - ty * math.sin(ang)
                hy = tx * math.sin(ang) + ty * math.cos(ang)
                path.moveTo(b)
                path.lineTo(b.x() - hx * head, b.y() - hy * head)
            _stroke(p, path)
        elif kind == "badge":
            badges.append((_pt(rect, m["at"], mirrored), int(m["n"])))
    for centre, n in badges:
        _badge(p, centre, n)
    p.restore()


def shot_image(shot: str, mode: str | None = None) -> QImage:
    """The stored picture of a shot for the theme (cached); a null image if the file is not there."""
    mode = mode or theme.MODE
    name = spec.image_name(shot)
    from ... import edition

    key = (edition.name(), mode, name)
    if key not in _IMAGES:
        _IMAGES[key] = QImage(str(spec.image_path(name, mode)))
    return _IMAGES[key]


class _Figure(QWidget):
    """A picture of fixed proportions that grows with its column: width decides, the height follows."""

    ratio = 0.64  # height / width

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        sp = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        sp.setHeightForWidth(True)
        self.setSizePolicy(sp)
        self._reveal = 1.0
        self._anim = eased(self, self._set_reveal, theme.DURATION_SLOW)
        self.mirrored = False

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, w: int) -> int:  # noqa: N802
        return round(w * self.ratio)

    def sizeHint(self):  # noqa: N802
        from PySide6.QtCore import QSize

        return QSize(560, round(560 * self.ratio))

    def minimumSizeHint(self):  # noqa: N802
        from PySide6.QtCore import QSize

        return QSize(240, round(240 * self.ratio))

    def _set_reveal(self, v: float) -> None:
        self._reveal = v
        self.update()

    def start_reveal(self) -> None:
        """The marks come in after the picture, gently; with Reduce motion they are simply there."""
        if theme.REDUCED_MOTION:
            self._anim.stop()
            self._set_reveal(1.0)
            return
        self._reveal = 0.0
        run(self._anim, 0.0, 1.0)

    def picture_rect(self) -> QRectF:
        w = float(self.width())
        return QRectF(0, 0, w, min(float(self.height()), w * self.ratio))


class ShotView(_Figure):
    """A real screenshot of the app with the drawn annotations on it."""

    def __init__(self, shot: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.shot = ""
        self.set_shot(shot)

    def set_shot(self, shot: str) -> None:
        self.shot = shot
        img = shot_image(shot) if shot else QImage()
        self.ratio = img.height() / img.width() if not img.isNull() else 820 / 1280
        self.setAccessibleName(shot)
        self.updateGeometry()
        self.update()

    def marks(self) -> list[dict]:
        return spec.marks(self.shot)

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        r = self.picture_rect()
        clip = QPainterPath()
        clip.addRoundedRect(r, 14, 14)
        img = shot_image(self.shot) if self.shot else QImage()
        p.save()
        p.setClipPath(clip)
        if img.isNull():
            p.fillRect(r, QColor(theme.HOVER_FILL))
        else:
            p.drawImage(r, img)
        p.restore()
        p.setPen(QPen(QColor(theme.OUTLINE), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), 14, 14)
        paint_marks(p, r, self.marks(), self._reveal, self.mirrored)


# ---------------------------------------------------------------------------------------------- the drawn controller
VIEW_W, VIEW_H = 240.0, 170.0  # one view's own coordinate box
ART_W, ART_H = 500.0, 200.0  # both views side by side, and their captions
FRONT_AT, BACK_AT = (10.0, 6.0), (260.0, 6.0)


def _local(at: tuple[float, float], x: float, y: float) -> tuple[float, float]:
    """A point of a view (its own box) as a share of the whole drawing."""
    return ((at[0] + x) / ART_W, (at[1] + y) / ART_H)


def _ring_at(at, cx: float, cy: float, w: float, h: float, **extra) -> dict:
    x, y = _local(at, cx - w / 2, cy - h / 2)
    return {"kind": "ring", "rect": [x, y, w / ART_W, h / ART_H], **extra}


def art_marks() -> list[dict]:
    """The drawing's annotations, in the screenshots' format: PS (turn off, pair), Create (pair), the reset hole."""
    return [
        _ring_at(FRONT_AT, 120, 91, 24, 24, n=1, badge=list(_local(FRONT_AT, 104, 75))),
        {"kind": "badge", "n": 2, "at": list(_local(FRONT_AT, 137, 76))},
        _ring_at(FRONT_AT, 68, 45, 24, 17, n=2, badge=list(_local(FRONT_AT, 55, 35))),
        _ring_at(BACK_AT, 88, 70, 20, 20, n=3, badge=list(_local(BACK_AT, 76, 58))),
        {"kind": "arrow", "from": list(_local(BACK_AT, 44, 126)), "to": list(_local(BACK_AT, 80, 82)), "bend": 0.22},
    ]


def body_path() -> QPainterPath:
    """The controller's outline seen from the front or the back: a wide body with two grips (simplified, our own)."""
    path = QPainterPath()
    path.moveTo(52, 24)
    path.cubicTo(90, 14, 150, 14, 188, 24)
    path.cubicTo(214, 28, 228, 60, 226, 100)
    path.cubicTo(224, 140, 214, 156, 198, 156)
    path.cubicTo(182, 156, 174, 142, 166, 126)
    path.cubicTo(148, 138, 92, 138, 74, 126)
    path.cubicTo(66, 142, 58, 156, 42, 156)
    path.cubicTo(26, 156, 16, 140, 14, 100)
    path.cubicTo(12, 60, 26, 28, 52, 24)
    path.closeSubpath()
    return path


class ControllerArt(_Figure):
    """The controller drawn from the front (PS, Create) and the back (the reset hole next to the SONY lettering), with
    the same rings, arrow and numbers as the screenshots. No Sony artwork: outlines and plain words."""

    ratio = ART_H / ART_W

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAccessibleName(tr("Controller"))

    def marks(self) -> list[dict]:
        return art_marks()

    def _outline(self, p: QPainter) -> None:
        p.setPen(QPen(QColor(theme.OUTLINE_HOVER), 1.6))
        p.setBrush(QColor(theme.HOVER_FILL))
        p.drawPath(body_path())

    def _front(self, p: QPainter) -> None:
        self._outline(p)
        muted = QColor(theme.MUTED)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(muted, 1.2))
        p.drawRoundedRect(QRectF(84, 36, 72, 38), 8, 8)  # the touchpad
        p.setPen(QPen(QColor(theme.FAINT), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(80, 40), QPointF(80, 70))  # the light bar, on both sides of the pad
        p.drawLine(QPointF(160, 40), QPointF(160, 70))
        p.setPen(QPen(muted, 1.2))
        p.drawRoundedRect(QRectF(62, 42, 12, 6), 3, 3)  # Create: the small one, left of the touchpad
        p.drawRoundedRect(QRectF(166, 42, 12, 6), 3, 3)  # Options, right of it
        p.drawEllipse(QPointF(120, 91), 6.5, 6.5)  # PS
        p.drawEllipse(QPointF(120, 106), 3, 3)  # Mute
        p.drawEllipse(QPointF(88, 112), 12, 12)  # the sticks
        p.drawEllipse(QPointF(152, 112), 12, 12)
        for dx, dy in ((0, -8), (0, 8), (-8, 0), (8, 0)):  # the D-pad and the face buttons
            p.drawRoundedRect(QRectF(52 + dx - 3.5, 70 + dy - 3.5, 7, 7), 2, 2)
            p.drawEllipse(QPointF(188 + dx, 70 + dy), 3.6, 3.6)
        p.setPen(QColor(theme.TEXT))
        p.setFont(theme.ui_font(10, QFont.Weight.Medium))
        p.drawText(QRectF(137, 83, 30, 16), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), "PS")
        p.setPen(muted)
        p.setFont(theme.ui_font(9))
        p.drawText(QRectF(29, 58, 50, 14), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), "Create")

    def _back(self, p: QPainter) -> None:
        self._outline(p)
        muted = QColor(theme.MUTED)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(muted, 1.2))
        p.drawRoundedRect(QRectF(44, 8, 44, 12), 6, 6)  # the triggers, seen over the top edge
        p.drawRoundedRect(QRectF(152, 8, 44, 12), 6, 6)
        p.drawEllipse(QPointF(120, 128), 7, 3.2)  # the USB-C port, low in the middle
        f = theme.ui_font(11, QFont.Weight.Bold, tracking=2.4)
        p.setFont(f)
        p.setPen(QColor(theme.TEXT))
        p.drawText(QRectF(100, 60, 70, 20), int(Qt.AlignmentFlag.AlignCenter), "SONY")  # plain lettering, no logo
        p.setPen(QPen(QColor(theme.TEXT), 1.2))
        p.setBrush(QColor(theme.BG))
        p.drawEllipse(QPointF(88, 70), 2.6, 2.6)  # the reset hole

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        r = self.picture_rect()
        s = r.width() / ART_W
        p.translate(r.left(), r.top())
        p.scale(s, s)
        for at, draw, caption in ((FRONT_AT, self._front, "Front"), (BACK_AT, self._back, "Back")):
            p.save()
            p.translate(*at)
            draw(p)
            p.restore()
            p.setPen(QColor(theme.MUTED))
            p.setFont(theme.ui_font(11))
            p.drawText(QRectF(at[0], 176, VIEW_W, 20), int(Qt.AlignmentFlag.AlignCenter),
                       tr("Front") if caption == "Front" else tr("Back"))
        p.resetTransform()
        paint_marks(p, r, self.marks(), self._reveal)
