"""Bake the lightbar glow shells' COLOR_0 (the master's soft halo falloff) into LUT textures indexed by the shell's UV.
The Qt importer + CustomMaterial cannot read COLOR_0, so the falloff is rasterised once here:  halo_left.png / halo_right.png
(256x64, grey = intensity, u in [U0,U1] x v in [0,1])."""
import json, struct, sys
from pathlib import Path
import numpy as np
from PySide6.QtGui import QImage

HERE = Path(__file__).parent
GLB = HERE.parent.parent / "src/dualsense_health/ui/assets/model/dualsense.glb"
f = GLB.read_bytes(); l = struct.unpack("<I", f[12:16])[0]; j = json.loads(f[20:20 + l]); bin_ = f[20 + l + 8:]
U0, U1, W, H = 0.39, 1.05, 256, 64


def acc(i):
    a = j["accessors"][i]; bv = j["bufferViews"][a["bufferView"]]
    nc = {"SCALAR": 1, "VEC2": 2, "VEC3": 3}[a["type"]]
    dt = {5126: np.float32, 5123: np.uint16, 5125: np.uint32}[a["componentType"]]
    st = bv.get("byteStride", 0) or nc * np.dtype(dt).itemsize
    base = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
    return np.stack([np.frombuffer(bin_[base + k * st: base + k * st + nc * np.dtype(dt).itemsize], dtype=dt) for k in range(a["count"])])


for side in ("left", "right"):
    n = [x for x in j["nodes"] if x["name"] == f"lightbar_{side}_glow"][0]
    pr = j["meshes"][n["mesh"]]["primitives"][0]
    uv = acc(pr["attributes"]["TEXCOORD_0"]); col = acc(pr["attributes"]["COLOR_0"])[:, 0]; idx = acc(pr["indices"]).ravel()
    img = np.zeros((H, W), np.float32)
    P = np.stack([(uv[:, 0] - U0) / (U1 - U0) * (W - 1), uv[:, 1] * (H - 1)], 1)
    for t in range(0, len(idx), 3):
        a, b, c = idx[t:t + 3]
        A, B, C = P[a], P[b], P[c]
        d = (B[1] - C[1]) * (A[0] - C[0]) + (C[0] - B[0]) * (A[1] - C[1])
        if abs(d) < 1e-9:
            continue
        x0, x1 = int(max(0, np.floor(min(A[0], B[0], C[0])))), int(min(W - 1, np.ceil(max(A[0], B[0], C[0]))))
        y0, y1 = int(max(0, np.floor(min(A[1], B[1], C[1])))), int(min(H - 1, np.ceil(max(A[1], B[1], C[1]))))
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                w0 = ((B[1] - C[1]) * (x - C[0]) + (C[0] - B[0]) * (y - C[1])) / d
                w1 = ((C[1] - A[1]) * (x - C[0]) + (A[0] - C[0]) * (y - C[1])) / d
                w2 = 1 - w0 - w1
                if min(w0, w1, w2) >= -1e-4:
                    img[y, x] = max(img[y, x], w0 * col[a] + w1 * col[b] + w2 * col[c])
    q = QImage(W, H, QImage.Format.Format_Grayscale8)
    for y in range(H):
        for x in range(W):
            v = int(round(min(1.0, img[y, x]) * 255)); q.setPixel(x, y, (v << 16) | (v << 8) | v | 0xff000000)
    q.save(str(HERE / f"halo_{side}.png"))
    print(side, "uv", uv.min(0), uv.max(0), "filled", float((img > 0).mean()))
