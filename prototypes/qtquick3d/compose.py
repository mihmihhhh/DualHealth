"""Side-by-side images: left = current app (WebEngine/three.js), right = Qt Quick 3D prototype; labelled.

    uv run python prototypes/qtquick3d/compose.py DIR name [name...]     # reads DIR/app-<name>.png + DIR/proto-<name>.png
writes DIR/compare-<name>.png (both inputs scaled to the same height; the app's UI chrome is part of its window)
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter

app = QGuiApplication([])
d = Path(sys.argv[1]).expanduser()
for name in sys.argv[2:]:
    a, b = QImage(str(d / f"app-{name}.png")), QImage(str(d / f"proto-{name}.png"))
    h = 820
    a = a.scaledToHeight(h, Qt.TransformationMode.SmoothTransformation)
    b = b.scaledToHeight(h, Qt.TransformationMode.SmoothTransformation)
    img = QImage(a.width() + b.width() + 6, h + 34, QImage.Format.Format_RGB32)
    img.fill(QColor("#202020"))
    p = QPainter(img)
    p.drawImage(0, 34, a)
    p.drawImage(a.width() + 6, 34, b)
    p.setPen(QColor("white"))
    p.setFont(QFont("Helvetica", 15))
    p.drawText(10, 23, "current app: QtWebEngine + three.js (WebGL)")
    p.drawText(a.width() + 16, 23, "prototype: Qt Quick 3D (Metal RHI)")
    p.end()
    img.save(str(d / f"compare-{name}.png"))
    print("wrote", d / f"compare-{name}.png")
