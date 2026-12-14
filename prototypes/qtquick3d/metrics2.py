"""metrics2.py DIRA DIRB NAME... : per-image colour statistics of the controller pixels, A (stable, app-*.png) vs B (latest, proto-*.png).
Controller pixels = those differing from the corner background (same rule as metrics.py), restricted to the shell-ish range.
Prints mean RGB, mean saturation (HSV S), mean value, luminance p5/p50/p95 and the ratio B/A for mean, saturation and range."""
import colorsys
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np
from PySide6.QtGui import QGuiApplication, QImage

app = QGuiApplication([])


def load(f):
    im = QImage(f).convertToFormat(QImage.Format.Format_RGBA8888)
    return np.frombuffer(im.constBits(), dtype=np.uint8).reshape(im.height(), im.width(), 4)[..., :3].astype(np.float32)


def stat(a):
    bg = a[2:8, 2:8].reshape(-1, 3).mean(0)
    mask = np.abs(a - bg).sum(-1) > 60
    p = a[mask] / 255.0
    mx, mn = p.max(1), p.min(1)
    sat = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1e-6), 0)
    lum = p @ np.array([0.2126, 0.7152, 0.0722])
    return dict(n=int(mask.sum()), mean=(p.mean(0) * 255).round().astype(int).tolist(), sat=float(sat.mean()), val=float(mx.mean()),
                p5=float(np.percentile(lum, 5)), p50=float(np.percentile(lum, 50)), p95=float(np.percentile(lum, 95)))


A, B = sys.argv[1], sys.argv[2]
for name in sys.argv[3:]:
    a, b = stat(load(f"{A}/app-{name}.png")), stat(load(f"{B}/proto-{name}.png"))
    r = lambda x, y: round(y / x, 2) if x else 0  # noqa: E731
    print(f"{name:26s} S mean{a['mean']} sat{a['sat']:.2f} v{a['val']:.2f} lum{a['p5']:.2f}/{a['p50']:.2f}/{a['p95']:.2f} | "
          f"L mean{b['mean']} sat{b['sat']:.2f} v{b['val']:.2f} lum{b['p5']:.2f}/{b['p50']:.2f}/{b['p95']:.2f} | "
          f"ratio lum50 {r(a['p50'], b['p50'])} sat {r(a['sat'], b['sat'])} range {r(a['p95'] - a['p5'], b['p95'] - b['p5'])}")
