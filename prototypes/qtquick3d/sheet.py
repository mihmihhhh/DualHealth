"""Contact sheet: sheet.py OUT.jpg COLS TILE_W file[:label] ... (tiles keep aspect; jpeg q65)."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter

app = QGuiApplication([])
out, cols, tw = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
items = [a.partition("::") for a in sys.argv[4:]]
imgs = [(QImage(os.path.expanduser(f)), lab) for f, _, lab in items]
th = max(int(i.height() * tw / i.width()) for i, _ in imgs)
rows = (len(imgs) + cols - 1) // cols
sh = QImage(cols * tw, rows * (th + 16), QImage.Format.Format_RGB32)
sh.fill(QColor("#202020"))
p = QPainter(sh)
p.setFont(QFont("Helvetica", 10))
for k, (im, lab) in enumerate(imgs):
    x, y = (k % cols) * tw, (k // cols) * (th + 16)
    p.drawImage(x, y + 16, im.scaledToWidth(tw, Qt.TransformationMode.SmoothTransformation))
    p.setPen(QColor("white"))
    p.drawText(x + 4, y + 12, lab)
p.end()
sh.save(os.path.expanduser(out), "JPG", 65)
print("wrote", out, sh.width(), sh.height())
