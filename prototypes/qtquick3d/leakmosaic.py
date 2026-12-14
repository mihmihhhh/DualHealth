"""leakmosaic.py OUTPREFIX : evidence images for the leak audit (light bar ON-OFF difference, amplified x6, over a dimmed render).
Writes OUTPREFIX-bar.jpg (white: 12 poses incl. behind / under / grazing close-ups, clean) and OUTPREFIX-control.jpg (the same poses with the
deliberate leak injected: the harness lights it up)."""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np  # noqa: E402

import leak as L  # noqa: E402
from PySide6.QtGui import QColor, QFont, QImage, QPainter  # noqa: E402

POSES = [("front", "cam 0 0 40 0 -1.5 0"), ("back", "cam 180 0 40 0 -1.5 0"), ("under", "cam 0 -60 40 0 -1.5 0"), ("over", "cam 0 60 40 0 -1.5 0"),
         ("right side", "cam 90 0 40 0 -1.5 0"), ("left side", "cam 270 0 40 0 -1.5 0"), ("back/below", "cam 210 -30 40 0 -1.5 0"), ("back/above", "cam 150 30 40 0 -1.5 0")]
for nm, t, off, up in (("strip top end, from behind", (-1.2, -4.8, 1.8), (0, -3, -8), "0 1 0"), ("strip bottom end, from under", (-2.8, -2.4, 2.2), (0, 8, -2), "0 0 1"),
                       ("PS button, grazing", (0.0, -1.2, 0.5), (9, 0, 1.2), "0 1 0"), ("mic LED, from behind", (0.0, -3.3, 0.5), (0, -3, -8), "0 1 0")):
    p = tuple(t[i] + off[i] for i in range(3))
    POSES.append((nm, f"look {p[0]} {p[1]} {p[2]} {t[0]} {t[1]} {t[2]} {up}"))


def run(prefix, control):
    os.environ["Q3D_POS"] = "1500,100"
    proc = L.bench.start_child("proto", ["--host", "window"])
    tiles = []
    try:
        time.sleep(9)
        L.send("cw white", 1.2)
        if control:
            L.send("prop leakControl true", 0.5)
        out = Path("/tmp/dslo_mosaic"); out.mkdir(exist_ok=True)
        for name, cam in POSES:
            L.send(cam, 0.5)
            L.send("prop lbLevel 1", 0.4); L.send(f"shot {out}/on.png", 0.6)
            L.send("prop lbLevel 0", 0.4); L.send(f"shot {out}/off.png", 0.6)
            L.send("prop lbLevel 1", 0.1)
            a, b = L.img(out / "on.png"), L.img(out / "off.png")
            dm = np.abs(a - b).max(-1)
            base = (a * 0.35).astype(np.float32)
            base[..., 2] += 0
            hot = np.clip(dm * 6, 0, 255).astype(np.float32)
            t = base.copy(); t[..., 0] += hot; t[..., 1] += hot * 0.15
            t = np.clip(t, 0, 255).astype(np.uint8)
            t = np.ascontiguousarray(np.concatenate([t, np.full(t.shape[:2] + (1,), 255, np.uint8)], 2))
            tiles.append((QImage(t.data, t.shape[1], t.shape[0], t.strides[0], QImage.Format.Format_RGBA8888).copy(), f"{name}: {int((dm > 3).sum())} px changed"))
    finally:
        L.send("quit", 0.5); proc.kill()
    tw, cols = 400, 4
    th = int(tiles[0][0].height() * tw / tiles[0][0].width())
    rows = (len(tiles) + cols - 1) // cols
    sh = QImage(cols * tw, rows * (th + 16), QImage.Format.Format_RGB32); sh.fill(QColor("#202020"))
    p = QPainter(sh); p.setFont(QFont("Helvetica", 10))
    for k, (im, lab) in enumerate(tiles):
        x, y = (k % cols) * tw, (k // cols) * (th + 16)
        p.drawImage(x, y + 16, im.scaledToWidth(tw)); p.setPen(QColor("white")); p.drawText(x + 4, y + 12, lab)
    p.end(); sh.save(prefix, "JPG", 75); print("wrote", prefix)


if __name__ == "__main__":
    run(sys.argv[1], len(sys.argv) > 2 and sys.argv[2] == "control")
