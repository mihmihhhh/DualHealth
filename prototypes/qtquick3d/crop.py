"""crop.py x0 y0 x1 y1 (fractions) FILE... : mean RGB / HSV-S / luminance p5/p50/p95 inside the crop of each image."""
import os, sys
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np
from PySide6.QtGui import QGuiApplication, QImage
app = QGuiApplication([])
x0, y0, x1, y1 = (float(v) for v in sys.argv[1:5])
for f in sys.argv[5:]:
    im = QImage(f).convertToFormat(QImage.Format.Format_RGBA8888)
    a = np.frombuffer(im.constBits(), dtype=np.uint8).reshape(im.height(), im.width(), 4)[..., :3].astype(np.float32) / 255
    h, w = a.shape[:2]
    c = a[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)].reshape(-1, 3)
    mx, mn = c.max(1), c.min(1)
    lum = c @ np.array([0.2126, 0.7152, 0.0722])
    print(os.path.basename(f)[:40].ljust(40), "mean", (c.mean(0) * 255).round().astype(int).tolist(), "sat %.2f" % np.mean((mx - mn) / np.maximum(mx, 1e-6)),
          "lum p5/50/95 %.2f/%.2f/%.2f" % tuple(np.percentile(lum, [5, 50, 95])))
