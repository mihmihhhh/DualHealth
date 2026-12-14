"""leakview.py OUT.jpg DIR : for each leak record in DIR/summary-*.json, a tile of [on | diff x10] cropped around the first leak pixel."""
import json, os, sys, glob
import numpy as np
from PySide6.QtGui import QGuiApplication, QImage, QPainter, QColor
app = QGuiApplication(["x", "-platform", "offscreen"])
out, d = sys.argv[1], sys.argv[2]
tiles = []
for sf in sorted(glob.glob(d + "/summary-*.json")):
    S = json.load(open(sf))
    for r in S["runs"]:
        if not r.get("leak_cells"): continue
        x, y = r["worst"][0][0], r["worst"][0][1]
        on = QImage(f"{d}/leaks/{r['files']}-on.png").convertToFormat(QImage.Format.Format_RGBA8888)
        off = QImage(f"{d}/leaks/{r['files']}-off.png").convertToFormat(QImage.Format.Format_RGBA8888)
        def arr(im): return np.frombuffer(im.constBits(), dtype=np.uint8).reshape(im.height(), im.width(), 4)[..., :3].astype(np.int16)
        a, b = arr(on), arr(off)
        R = 90
        x0, y0 = max(0, min(a.shape[1] - 2 * R, x - R)), max(0, min(a.shape[0] - 2 * R, y - R))
        ca, df = a[y0:y0 + 2 * R, x0:x0 + 2 * R], np.clip(np.abs(a - b)[y0:y0 + 2 * R, x0:x0 + 2 * R] * 10, 0, 255)
        t = np.concatenate([ca, df], 1).astype(np.uint8)
        t = np.ascontiguousarray(np.concatenate([t, np.full(t.shape[:2] + (1,), 255, np.uint8)], 2))
        tiles.append((QImage(t.data, t.shape[1], t.shape[0], t.strides[0], QImage.Format.Format_RGBA8888).copy(), f"{r['cw'] if 'cw' in r else ''} {r['pose']} @({x},{y}) {r['worst'][0][3][:34]}"))
tiles = tiles[:int(os.environ.get("MAXT", "20"))]
W = 2 * 180 * 2 + 4
cols = 2; rows = (len(tiles) + 1) // 2
sh = QImage(W, rows * 205, QImage.Format.Format_RGB32); sh.fill(QColor("#202020"))
p = QPainter(sh)
for k, (im, lab) in enumerate(tiles):
    xx, yy = (k % cols) * (W // 2), (k // cols) * 205
    p.drawImage(xx, yy + 14, im.scaledToWidth(W // 2 - 4)); p.setPen(QColor("white")); p.drawText(xx + 3, yy + 11, lab)
p.end(); sh.save(out, "JPG", 80); print("tiles", len(tiles))
