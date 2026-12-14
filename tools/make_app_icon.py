"""Build the Windows app icon (ui/assets/brand/app_icon.ico) and the Mac one (packaging/macos/DualHealth.icns) from the app's own DualSense outline: the white outline
on a dark rounded tile (owner's choice, 2026-12-13), every size Windows asks for. Below 64 px the line is drawn a
little bolder, or it fades to nothing on the taskbar; the shape is the same.

    uv run python tools/make_app_icon.py

The Mac icon is the same art on the same tile, drawn at 80 % of the canvas with a transparent margin (macOS icons
are not full-bleed; a full tile looks oversized in the Dock), at every size .icns holds, up to 1024 px.
"""

from __future__ import annotations

import struct
import sys
from pathlib import Path

import numpy as np
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPainterPath

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

TILE, LINE = "#0E0E10", "#FFFFFF"
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
WORK = 1024
# extra line half-width at WORK resolution, per output size (0 = the app's own line)
BOLD = {16: 16, 20: 13, 24: 11, 32: 8, 40: 6, 48: 5, 64: 3}
ICNS_OUT = ROOT / "packaging" / "macos" / "DualHealth.icns"
MAC_BODY = 0.8  # the tile's share of the canvas (Apple's template: 824 of 1024 px)
# .icns entry types that hold PNG data: type -> pixel size (the @2x entries are the double-size ones)
ICNS_TYPES = {"icp4": 16, "icp5": 32, "icp6": 64, "ic07": 128, "ic08": 256, "ic09": 512, "ic10": 1024,
              "ic11": 32, "ic12": 64, "ic13": 256, "ic14": 512}
OUT = ROOT / "src" / "dualsense_health" / "ui" / "assets" / "brand" / "app_icon.ico"


def _outline_alpha() -> np.ndarray:
    from dualsense_health.ui import brand

    img = QImage(WORK, WORK, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    brand.paint_icon(p, QRectF(WORK * 0.1, WORK * 0.1, WORK * 0.8, WORK * 0.8), "#000000")
    p.end()
    return np.frombuffer(img.constBits(), np.uint8).reshape(WORK, WORK, 4)[:, :, 3].astype(np.float32) / 255


def _bolder(a: np.ndarray, r: int) -> np.ndarray:
    """Grow the line by r pixels (a round brush), keeping its soft edge."""
    if r <= 0:
        return a
    out = a.copy()
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            if dx * dx + dy * dy <= r * r:
                out = np.maximum(out, np.roll(np.roll(a, dy, 0), dx, 1))
    return out


def icon_image(size: int, line: np.ndarray) -> QImage:
    a = _bolder(line, BOLD.get(size, 0))
    tile = QColor(TILE)
    rgba = np.zeros((WORK, WORK, 4), np.uint8)
    for i, c in enumerate((tile.red(), tile.green(), tile.blue())):
        rgba[:, :, i] = (c * (1 - a) + 255 * a).astype(np.uint8)
    rgba[:, :, 3] = 255
    art = QImage(rgba.data, WORK, WORK, WORK * 4, QImage.Format.Format_RGBA8888).copy()
    big = QImage(WORK, WORK, QImage.Format.Format_ARGB32)
    big.fill(Qt.GlobalColor.transparent)
    p = QPainter(big)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, WORK, WORK), WORK * 0.22, WORK * 0.22)
    p.setClipPath(path)
    p.drawImage(0, 0, art)
    p.end()
    return big.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)


def _png(img: QImage) -> bytes:
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(data)


def write_ico(images: list[QImage], path: Path) -> None:
    """An .ico with PNG entries (Windows Vista and later read these at every size)."""
    blobs = [_png(i) for i in images]
    head = struct.pack("<HHH", 0, 1, len(blobs))
    offset = 6 + 16 * len(blobs)
    entries = b""
    for img, blob in zip(images, blobs, strict=True):
        w = img.width() if img.width() < 256 else 0
        entries += struct.pack("<BBBBHHII", w, w, 0, 0, 1, 32, len(blob), offset)
        offset += len(blob)
    path.write_bytes(head + entries + b"".join(blobs))


def mac_image(size: int, line: np.ndarray) -> QImage:
    """The tile at MAC_BODY of the canvas, centred on a transparent square."""
    body = round(size * MAC_BODY)
    canvas = QImage(size, size, QImage.Format.Format_ARGB32)
    canvas.fill(Qt.GlobalColor.transparent)
    p = QPainter(canvas)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    off = (size - body) // 2
    p.drawImage(off, off, icon_image(body, line))
    p.end()
    return canvas


def write_icns(path: Path, line: np.ndarray) -> int:
    """An .icns with PNG entries (macOS 10.7 and later read these)."""
    cache: dict[int, bytes] = {}
    chunks = b""
    for kind, px in ICNS_TYPES.items():
        blob = cache.setdefault(px, _png(mac_image(px, line)))
        chunks += kind.encode("ascii") + struct.pack(">I", len(blob) + 8) + blob
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"icns" + struct.pack(">I", len(chunks) + 8) + chunks)
    return len(ICNS_TYPES)


def main() -> None:
    QGuiApplication.instance() or QGuiApplication([])
    line = _outline_alpha()
    images = [icon_image(s, line) for s in SIZES]
    write_ico(images, OUT)
    print(f"{OUT.relative_to(ROOT)}: {len(images)} sizes, {OUT.stat().st_size:,} bytes")
    n = write_icns(ICNS_OUT, line)
    print(f"{ICNS_OUT.relative_to(ROOT)}: {n} entries, {ICNS_OUT.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
