"""DualHealth brand: the DualSense outline icon (assets/brand/dualsense.svg, SVG Repo) tinted to the theme, and the
wordmark. Flat, one colour, no effects (§36/§38)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QWidget

from . import theme

APP_NAME = "DualHealth"
_SVG = Path(__file__).parent / "assets" / "brand" / "dualsense.svg"
VIEW = QRectF(6, 25.5, 116, 77)  # the controller inside the icon's 128 × 128 box, without the empty margin
ASPECT = VIEW.width() / VIEW.height()


@lru_cache(maxsize=8)
def _renderer(colour: str) -> QSvgRenderer:
    svg = _SVG.read_text(encoding="utf-8").replace("#000000", colour)
    r = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    r.setViewBox(VIEW)
    return r


def paint_icon(p: QPainter, rect: QRectF, colour: str | QColor, opacity: float = 1.0) -> None:
    """Draw the DualSense outline fitted (aspect kept) and centred in rect."""
    w = min(rect.width(), rect.height() * ASPECT)
    h = w / ASPECT
    target = QRectF(rect.center().x() - w / 2, rect.center().y() - h / 2, w, h)
    p.save()
    p.setOpacity(p.opacity() * opacity)
    _renderer(QColor(colour).name()).render(p, target)
    p.restore()


def wordmark_font(size: float, light: bool = False) -> QFont:
    return theme.ui_font(size, QFont.Weight.Light if light else QFont.Weight.Medium, tracking=size * 0.02)


class BrandMark(QWidget):
    """[controller icon] DualHealth — 'Dual' in medium, 'Health' in light, like a console wordmark."""

    def __init__(self, parent: QWidget | None = None, size: float = 17) -> None:
        super().__init__(parent)
        self.size_ = size
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setToolTip(APP_NAME)
        self.setAccessibleName(APP_NAME)
        self.setFixedSize(self.sizeHint())

    def sizeHint(self) -> QSize:  # noqa: N802
        from PySide6.QtGui import QFontMetrics

        icon_w = round(self.size_ * 1.9)
        text_w = (QFontMetrics(wordmark_font(self.size_)).horizontalAdvance("Dual")
                  + QFontMetrics(wordmark_font(self.size_, True)).horizontalAdvance("Health"))
        return QSize(icon_w + 10 + text_w + 4, round(self.size_ * 1.6))

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        h = self.height()
        icon_w = round(self.size_ * 1.9)
        paint_icon(p, QRectF(0, 0, icon_w, h), theme.TEXT)
        x = icon_w + 10
        p.setPen(QColor(theme.TEXT))
        f1 = wordmark_font(self.size_)
        p.setFont(f1)
        p.drawText(QRectF(x, 0, 300, h), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, "Dual")
        x += p.fontMetrics().horizontalAdvance("Dual")
        p.setFont(wordmark_font(self.size_, True))
        p.drawText(QRectF(x, 0, 300, h), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, "Health")
