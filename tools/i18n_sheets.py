"""Contact sheets for a human eye: one JPG per language from the audit's screenshots (Qt only, no Pillow).

    uv run python tools/i18n_sheets.py SHOTS_DIR OUT_DIR lang [lang ...]
    SHOTS_DIR/<lang>/*.png  ->  OUT_DIR/<lang>-sheet.jpg   (key pages; 2 columns, each tile 760 px wide)

Key pages are picked by name; any other PNG is skipped. A caption with the view name sits under each tile.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QRect, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter  # noqa: E402

KEY = [
    "page_Overview",
    "page_Sticks",
    "page_Buttons",
    "page_Triggers",
    "page_Haptics",
    "page_Sound_&_light",
    "page_Touch_&_motion",
    "page_History",
    "page_Help",
    "page_Settings",
    "history-known-issues",
    "menu-pages",
    "sheet-welcome",
    "sheet-about",
    "sheet-register",
    "sheet-translator",
    "confirm_0",
    "running-Sticks",
]
TILE_W = 760
COLS = 2


def sheet(src: Path, out: Path, names: list[str] | None = None) -> bool:
    files = []
    for key in names or KEY:
        for cand in (src / f"{key}.png", src / f"{key.replace(':', '-')}.png"):
            if cand.exists():
                files.append((key, cand))
                break
    if not files:
        return False
    tiles = []
    for key, f in files:
        img = QImage(str(f))
        if img.isNull():
            continue
        tiles.append((key, img.scaledToWidth(TILE_W, Qt.TransformationMode.SmoothTransformation)))
    rows = (len(tiles) + COLS - 1) // COLS
    row_h = [max(t[1].height() for t in tiles[r * COLS : (r + 1) * COLS]) + 22 for r in range(rows)]
    canvas = QImage(COLS * TILE_W + (COLS + 1) * 8, sum(row_h) + 8, QImage.Format.Format_RGB32)
    canvas.fill(QColor("#202226"))
    p = QPainter(canvas)
    p.setPen(QColor("#9aa0aa"))
    p.setFont(QFont("Helvetica", 11))
    y = 8
    for r in range(rows):
        for c in range(COLS):
            i = r * COLS + c
            if i >= len(tiles):
                break
            x = 8 + c * (TILE_W + 8)
            p.drawImage(x, y, tiles[i][1])
            p.drawText(QRect(x, y + tiles[i][1].height(), TILE_W, 20), Qt.AlignmentFlag.AlignLeft, tiles[i][0])
        y += row_h[r]
    p.end()
    out.parent.mkdir(parents=True, exist_ok=True)
    return canvas.save(str(out), "JPG", 80)


if __name__ == "__main__":
    app = QGuiApplication([])
    shots, outdir, langs = Path(sys.argv[1]).expanduser(), Path(sys.argv[2]).expanduser(), sys.argv[3:]
    for lang in langs:
        ok = sheet(shots / lang, outdir / f"{lang}-sheet.jpg")
        print(lang, "ok" if ok else "no shots")
