"""evidence.py WORK OUT : builds the before/after evidence (named files + contact sheets) from the fidshots outputs.
WORK/stable/{close,sheet}/app-*.png (master), WORK/before/{close,sheet}/proto-*.png, WORK/after/{close,sheet}/proto-*.png."""
import os
import shutil
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter

app = QGuiApplication([])
W, OUT = Path(sys.argv[1]).expanduser(), Path(sys.argv[2]).expanduser()
OUT.mkdir(parents=True, exist_ok=True)
CWS = ["white", "midnight_black", "cosmic_red", "volcanic_red", "cobalt_blue", "starlight_blue", "nova_pink", "galactic_purple", "sterling_silver", "anniversary_30th"]
S = lambda kind, n: W / "stable" / kind / f"app-{n}.png"  # noqa: E731
B = lambda kind, n: W / "before" / kind / f"proto-{n}.png"  # noqa: E731
A = lambda kind, n: W / "after" / kind / f"proto-{n}.png"  # noqa: E731


def sheet(path, items, cols, tw, quality=72):
    imgs = [(QImage(str(f)), lab) for f, lab in items]
    th = max(int(i.height() * tw / i.width()) for i, _ in imgs)
    rows = (len(imgs) + cols - 1) // cols
    sh = QImage(cols * tw, rows * (th + 18), QImage.Format.Format_RGB32)
    sh.fill(QColor("#202020"))
    p = QPainter(sh)
    p.setFont(QFont("Helvetica", 10))
    for k, (im, lab) in enumerate(imgs):
        x, y = (k % cols) * tw, (k // cols) * (th + 18)
        p.drawImage(x, y + 18, im.scaledToWidth(tw, Qt.TransformationMode.SmoothTransformation))
        p.setPen(QColor("white"))
        p.drawText(x + 5, y + 13, lab)
    p.end()
    sh.save(str(path), "JPG", quality)


# named before / after pairs (+ stable) for each complaint
pairs = {
    "back": "back-white", "lightbar-end-top": "lbtop-galactic_purple", "lightbar-end-bottom": "lbbot-galactic_purple",
    "lightbar-end-top-white": "lbtop-white", "lightbar-end-bottom-white": "lbbot-white", "lightbar-30th": "lbtop-anniversary_30th",
    "metallic-volcanic_red": "shell-volcanic_red", "metallic-cobalt_blue": "shell-cobalt_blue", "metallic-sterling_silver": "shell-sterling_silver",
    "shell-galactic_purple": "shell-galactic_purple",
}
for nm, key in pairs.items():
    for tag, f in (("before", B("close", key)), ("after", A("close", key)), ("stable", S("close", key))):
        if f.exists():
            shutil.copy(f, OUT / f"{nm}-{tag}.png")
    if all(f.exists() for f in (S("close", key), B("close", key), A("close", key))):
        sheet(OUT / f"{nm}-compare.jpg", [(S("close", key), "STABLE (three.js)"), (B("close", key), "LATEST before"), (A("close", key), "LATEST after")], 3, 640)
# all colourways, stable | latest-after
for pose in ("front", "34"):
    items = []
    for cw in CWS:
        items += [(S("sheet", f"{cw}-{pose}"), f"{cw} STABLE"), (A("sheet", f"{cw}-{pose}"), f"{cw} LATEST")]
    sheet(OUT / f"all-colourways-{pose if pose == '34' else 'front'}.jpg", items, 4, 400)
# metallic sheet: front, 34, shell close-up for the three metals
items = []
for cw in ("volcanic_red", "cobalt_blue", "sterling_silver"):
    for kind, key in (("sheet", f"{cw}-front"), ("sheet", f"{cw}-34"), ("close", f"shell-{cw}")):
        sf = S(kind, key)
        af = A(kind, key)
        items += [(sf, f"{cw} {key.split('-')[-1]} STABLE"), (af, "LATEST")]
sheet(OUT / "metallic-sheet.jpg", items, 6, 330)
print("evidence in", OUT)
