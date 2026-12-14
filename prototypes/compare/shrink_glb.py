"""Write a copy of the app's dualsense.glb with smaller textures (the 'texture shrink' test).

    uv run python prototypes/compare/shrink_glb.py [out.glb]

Only the biggest maps shrink (4096 -> 2048, a near-flat 2048 base colour -> 1024); everything else is copied as is.
The geometry, materials and extensions are untouched.
"""
from __future__ import annotations

import json
import os
import struct
import sys

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QImage

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
SRC = os.path.join(REPO, "src/dualsense_health/ui/assets/model/dualsense.glb")
TARGET = {"1002_normal": 2048, "1001_baseColor": 2048, "1002_baseColor": 1024}


def main() -> None:
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "dualsense_shrink.glb")
    b = open(SRC, "rb").read()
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
    with open(out, "wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, total))
        f.write(struct.pack("<II", len(js), 0x4E4F534A) + js)
        f.write(struct.pack("<II", len(data), 0x004E4942) + data)
    print(f"decoded textures: {before / 1e6:.0f} MB -> {after / 1e6:.0f} MB; file {len(b) / 1e6:.1f} MB -> "
          f"{total / 1e6:.1f} MB; wrote {out}")


if __name__ == "__main__":
    main()
