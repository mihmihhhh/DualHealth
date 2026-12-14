"""Make the shipped 2K model from the 4K original (the app's default model; the 4K stays the optional HD download).

    uv run python tools/model3d/shrink_textures.py [src.glb] [out.glb]

Defaults: assets/model-hd/dualsense_4k.glb -> src/dualsense_health/ui/assets/model/dualsense.glb.

Only the biggest maps shrink: 1002_normal and 1001_baseColor 4096 -> 2048, 1002_baseColor (a near-flat base colour)
2048 -> 1024. Everything else, the geometry, the materials and the extensions, is copied byte for byte. Decoded
textures go from 219 MB to 106 MB and the file from 17.2 MB to 10.3 MB; the only visible difference is the fine grip
texture on the back and the face-button side, close up (owner's side-by-side, 2026-12-14). Needs PySide6 (QImage).
"""

from __future__ import annotations

import json
import struct
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QImage

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "assets" / "model-hd" / "dualsense_4k.glb"
OUT = REPO / "src" / "dualsense_health" / "ui" / "assets" / "model" / "dualsense.glb"
TARGET = {"1002_normal": 2048, "1001_baseColor": 2048, "1002_baseColor": 1024}


def shrink(src: Path, out: Path) -> str:
    b = src.read_bytes()
    jlen = struct.unpack_from("<I", b, 12)[0]
    gj = json.loads(b[20:20 + jlen])
    bin0 = 20 + jlen + 8
    views = gj["bufferViews"]
    blobs = [b[bin0 + v.get("byteOffset", 0): bin0 + v.get("byteOffset", 0) + v["byteLength"]] for v in views]
    before = after = 0
    for im in gj.get("images", []):
        i = im["bufferView"]
        q = QImage.fromData(blobs[i])
        before += q.width() * q.height() * 4
        side = TARGET.get(im.get("name", ""))
        if side and max(q.width(), q.height()) > side:
            s = q.scaled(side, side * q.height() // q.width(), Qt.AspectRatioMode.IgnoreAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)
            ba = QByteArray()
            buf = QBuffer(ba)
            buf.open(QIODevice.OpenModeFlag.WriteOnly)
            jpeg = im.get("mimeType") == "image/jpeg"
            s.save(buf, "JPG" if jpeg else "PNG", 95 if jpeg else -1)
            blobs[i] = bytes(ba)
            print(f"{im['name']}: {q.width()}x{q.height()} -> {s.width()}x{s.height()}")
            q = s
        after += q.width() * q.height() * 4
    data = b""
    for v, blob in zip(views, blobs, strict=True):
        data += b"\0" * (-len(data) % 4)
        v["byteOffset"] = len(data)
        v["byteLength"] = len(blob)
        data += blob
    data += b"\0" * (-len(data) % 4)
    gj["buffers"][0]["byteLength"] = len(data)
    js = json.dumps(gj, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    total = 12 + 8 + len(js) + 8 + len(data)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, total))
        f.write(struct.pack("<II", len(js), 0x4E4F534A) + js)
        f.write(struct.pack("<II", len(data), 0x004E4942) + data)
    return (f"decoded textures: {before / 1e6:.0f} MB -> {after / 1e6:.0f} MB; file {len(b) / 1e6:.1f} MB -> "
            f"{total / 1e6:.1f} MB; wrote {out}")


def main(argv: list[str]) -> None:
    src = Path(argv[0]) if argv else SRC
    out = Path(argv[1]) if len(argv) > 1 else OUT
    print(shrink(src, out))


if __name__ == "__main__":
    main(sys.argv[1:])
