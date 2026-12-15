"""The repo's social preview (docs/assets/social-preview.png, 1280×640): the card GitHub shows when the link is shared.
The icon, the name, one line, and the Overview picture. Re-run after tools/readme_shots.py.

    uv run python tools/social_preview.py

Upload it in the repo's Settings ▸ General ▸ Social preview (GitHub has no file convention for it).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "docs" / "assets"
os.environ.setdefault("QT_QPA_PLATFORM", "windows" if sys.platform == "win32" else "cocoa")


def main() -> None:
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter, QPainterPath, QRadialGradient

    QGuiApplication.instance() or QGuiApplication([])
    w, h = 1280, 640
    img = QImage(w, h, QImage.Format.Format_ARGB32)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    shot = QImage(str(ASSETS / "screens" / "overview-dark.png"))
    p.fillRect(0, 0, w, h, shot.pixelColor(4, 4))  # the app's own background: the picture blends in
    crop = shot.copy(360, 175, 560, 370).convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)  # the controller
    mask = QPainter(crop)
    fade = QRadialGradient(QPointF(crop.width() / 2, crop.height() / 2), crop.width() * 0.62)
    fade.setColorAt(0.55, QColor(0, 0, 0, 255))
    fade.setColorAt(0.98, QColor(0, 0, 0, 0))
    mask.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
    mask.fillRect(crop.rect(), fade)
    mask.end()
    target = QRectF(660, (h - 560 * crop.height() / crop.width()) / 2, 560, 560 * crop.height() / crop.width())
    p.drawImage(target, crop)

    icon = QImage(str(ASSETS / "icon.png"))
    p.drawImage(QRectF(80, 140, 104, 104), icon)

    def text(x, y, size, weight, colour, s, width=600):
        f = QFont("Segoe UI" if sys.platform == "win32" else "Helvetica Neue")
        f.setPixelSize(size)
        f.setWeight(weight)
        p.setFont(f)
        p.setPen(QColor(colour))
        r = QRectF(x, y, width, 400)
        p.drawText(r, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap), s)

    text(80, 270, 72, QFont.Weight.DemiBold, "#FFFFFF", "DualHealth")
    text(82, 372, 26, QFont.Weight.Normal, "#C9C9CF", "A health check for your\nPS5 DualSense controller.")
    text(82, 462, 19, QFont.Weight.Normal, "#8A8A93",
         "Test every part · Fix stick drift\nTrack its health over time · 12 languages")

    path = QPainterPath()
    path.addRoundedRect(QRectF(82, 540, 250, 42), 21, 21)
    p.fillPath(path, QColor("#FFFFFF"))
    f = QFont("Segoe UI" if sys.platform == "win32" else "Helvetica Neue")
    f.setPixelSize(17)
    f.setWeight(QFont.Weight.DemiBold)
    p.setFont(f)
    p.setPen(QColor("#0E0E10"))
    p.drawText(QRectF(82, 540, 250, 42), int(Qt.AlignmentFlag.AlignCenter), "Windows · macOS · Free")
    p.end()
    img.save(str(ASSETS / "social-preview.png"))
    print("saved", ASSETS / "social-preview.png")


if __name__ == "__main__":
    main()
