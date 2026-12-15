"""DualHealth brand: the DualSense outline icon (assets/brand/dualsense.svg, SVG Repo) tinted to the theme, and the
wordmark. Flat, one colour, no effects (§36/§38)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QWidget

from .. import edition
from . import theme

APP_NAME = edition.app_name()  # "DualHealth Lite" in the Lite edition (edition.py)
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


def lite_font(size: float) -> QFont:
    """The small "LITE" after the wordmark (Lite edition only): quiet capitals, not a second logo."""
    return theme.ui_font(max(8.0, size * 0.58), QFont.Weight.Medium, tracking=size * 0.12)


def wordmark_font(size: float, light: bool = False) -> QFont:
    return theme.ui_font(size, QFont.Weight.Light if light else QFont.Weight.Medium, tracking=size * 0.02)


class BrandMark(QWidget):
    """[controller icon] DualHealth — 'Dual' in medium, 'Health' in light, like a console wordmark."""

    def __init__(self, parent: QWidget | None = None, size: float = 17) -> None:
        super().__init__(parent)
        self.size_ = size
        self._lite = edition.lite()  # asked once: paintEvent must not read the edition marker on every repaint
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setToolTip(APP_NAME)
        self.setAccessibleName(APP_NAME)
        self.setFixedSize(self.sizeHint())

    def sizeHint(self) -> QSize:  # noqa: N802
        from PySide6.QtGui import QFontMetrics

        icon_w = round(self.size_ * 1.9)
        text_w = (QFontMetrics(wordmark_font(self.size_)).horizontalAdvance("Dual")
                  + QFontMetrics(wordmark_font(self.size_, True)).horizontalAdvance("Health"))
        return QSize(icon_w + 10 + text_w + 4 + self._lite_width(), round(self.size_ * 1.6))

    def _lite_width(self) -> int:
        """Room for the "LITE" tag (0 in the full edition)."""
        if not self._lite:
            return 0
        return 7 + QFontMetrics(lite_font(self.size_)).horizontalAdvance("LITE")

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        h = self.height()
        icon_w = round(self.size_ * 1.9)
        # the wordmark is Latin and read left to right in every language; in a right-to-left window the whole mark
        # sits at the start (right) edge with the icon first, and the text is placed by absolute position
        # (a plain AlignLeft would be flipped to the right by Qt and drawn outside the widget)
        rtl = self.isRightToLeft()
        f1, f2 = wordmark_font(self.size_), wordmark_font(self.size_, True)
        w1 = QFontMetrics(f1).horizontalAdvance("Dual")
        w2 = QFontMetrics(f2).horizontalAdvance("Health")
        tag_w = self._lite_width()
        icon_x = self.width() - icon_w if rtl else 0
        x = (self.width() - icon_w - 10 - (w1 + w2 + tag_w)) if rtl else icon_w + 10
        paint_icon(p, QRectF(icon_x, 0, icon_w, h), theme.TEXT)
        p.setPen(QColor(theme.TEXT))
        flags = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignAbsolute
        p.setFont(f1)
        p.drawText(QRectF(x, 0, w1 + 4, h), flags, "Dual")
        p.setFont(f2)
        p.drawText(QRectF(x + w1, 0, w2 + 4, h), flags, "Health")
        if tag_w:
            tag = QColor(theme.TEXT)
            tag.setAlphaF(0.55)
            p.setPen(tag)
            p.setFont(lite_font(self.size_))
            p.drawText(QRectF(x + w1 + w2 + 7, 0, tag_w, h), flags, "LITE")
