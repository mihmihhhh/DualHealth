"""Port of the master's v6/v8 lightbar light (lights.js: LightbarHalo + dsFade) to the Qt prototype.

Writes:
  halo_patches.glb      the triangles of the slot's own surfaces (core, touchpad, shells) within reach of a lit stretch of strip,
                        in glTF root space (load under the same Node as the model: scale 100, rotate 90 deg about X)
  shaders/lbhalo.frag   CustomMaterial fragment shader: the line-light halo (per fragment, sum of smooth terms: no quads, no
                        seams, no hard end), with the strip centreline + fade baked in as constants (the strip is static)
  lb_fade.png           the strip emission fade along u (linear fade value, sRGB-encoded 8-bit, 1024 x 4)
  lb_dim.png            the strip's diffuse dimming where lit (1 - STRIP_DIM * fade), sRGB-encoded
Constants come straight from lights.js (LIGHTBAR_FADE, LB_HALO, STRIP_DIM)."""
from __future__ import annotations

import json
import struct
from pathlib import Path

import numpy as np
from PySide6.QtGui import QImage

HERE = Path(__file__).parent
GLB = HERE.parent.parent / "src/dualsense_health/ui/assets/model/dualsense.glb"
# lights.js
LIGHTBAR_FADE = dict(gamma=1.6, tailFrom=0.9, tailEnd=0.98, topDarkMm=9.0, topFullMm=1.5)
LB_HALO = dict(points=33, halfWidthMm=0.9, sigmaMm=1.0, alongSigmaMm=1.6, reachMm=4.0, awayFloor=0.2)
STRIP_DIM = 0.85
# round 2: the strip itself is a receiver too (its unlit tail must take the halo like the slot around it)
SLOT_END_DIM = 0.55  # strip base colour x this at the end of the leg (matches the slot around it)
RECEIVERS = {"body_core_black", "body_shell_white", "back_shell", "touchpad", "lightbar_left", "lightbar_right"}

raw = GLB.read_bytes()
jl = struct.unpack("<I", raw[12:16])[0]
J = json.loads(raw[20:20 + jl])
BIN = raw[20 + jl + 8:]


def acc(i):
    a = J["accessors"][i]; bv = J["bufferViews"][a["bufferView"]]
    nc = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[a["type"]]
    dt = np.dtype({5126: np.float32, 5123: np.uint16, 5125: np.uint32, 5121: np.uint8}[a["componentType"]])
    st = bv.get("byteStride", 0) or nc * dt.itemsize
    base = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
    if st == nc * dt.itemsize:
        return np.frombuffer(BIN, dtype=dt, count=a["count"] * nc, offset=base).reshape(a["count"], nc).astype(np.float64)
    return np.stack([np.frombuffer(BIN, dtype=dt, count=nc, offset=base + k * st) for k in range(a["count"])]).astype(np.float64)


def local(n):
    if "matrix" in n:
        return np.array(n["matrix"], dtype=np.float64).reshape(4, 4).T
    t = np.array(n.get("translation", [0, 0, 0])); q = n.get("rotation", [0, 0, 0, 1]); s = np.array(n.get("scale", [1, 1, 1]))
    x, y, z, w = q
    R = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                  [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                  [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    M = np.eye(4); M[:3, :3] = R * s; M[:3, 3] = t
    return M


parent = {}
for i, n in enumerate(J["nodes"]):
    for c in n.get("children", []):
        parent[c] = i
world = {}


def W(i):
    if i not in world:
        world[i] = (W(parent[i]) if i in parent else np.eye(4)) @ local(J["nodes"][i])
    return world[i]


def chain(i):
    out = []
    while i is not None:
        out.append(J["nodes"][i].get("name", ""))
        i = parent.get(i)
    return out


def prims(i):
    n = J["nodes"][i]
    if "mesh" not in n:
        return
    for p in J["meshes"][n["mesh"]]["primitives"]:
        yield p


def descend(i):
    yield i
    for c in J["nodes"][i].get("children", []):
        yield from descend(c)


def ss(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def fade_params(node):
    ex = node.get("extras", {})
    uv, fd = ex.get("uv", {}), ex.get("fade", {})
    uc = uv.get("u_corner", 0.562); L = uv.get("length_mm", 57.5); F = LIGHTBAR_FADE
    return [uc - fd.get("top_dark_mm", F["topDarkMm"]) / L, uc - fd.get("top_full_mm", F["topFullMm"]) / L,
            uc + F["tailFrom"] * (F["tailEnd"] - uc), F["tailEnd"]]


def fade(u, p):
    top = ss(p[0], p[1], u); tail = 1 - ss(p[2], p[3], u)
    return np.maximum(0, top * tail) ** LIGHTBAR_FADE["gamma"]


def centreline(ni, n, nb=48):
    acc_p = np.zeros((nb, 3)); acc_u = np.zeros(nb); cnt = np.zeros(nb)
    for d in descend(ni):
        for p in prims(d):
            if "TEXCOORD_0" not in p["attributes"]:
                continue
            P = acc(p["attributes"]["POSITION"]); U = acc(p["attributes"]["TEXCOORD_0"])
            Pw = (W(d) @ np.c_[P, np.ones(len(P))].T).T[:, :3]
            for k in range(len(P)):
                u, v = U[k]
                if v < 0.25 or v > 0.75 or u < 0 or u > 1:
                    continue
                b = min(nb - 1, int(u * nb)); acc_p[b] += Pw[k]; acc_u[b] += u; cnt[b] += 1
    ok = cnt > 0
    bins_p = acc_p[ok] / cnt[ok, None]; bins_u = acc_u[ok] / cnt[ok]
    us = bins_u[0] + (bins_u[-1] - bins_u[0]) * np.arange(n) / (n - 1)
    pts = np.stack([np.interp(us, bins_u, bins_p[:, k]) for k in range(3)], 1)
    for _ in range(2):
        q = pts.copy(); pts[1:-1] = (q[:-2] + q[2:] + 2 * q[1:-1]) * 0.25
    return pts, us


def qt_world(p):  # glTF metres -> viewer scene cm: modelRoot scale 100, eulerRotation (90, 0, 0)
    return np.stack([100 * p[..., 0], -100 * p[..., 2], 100 * p[..., 1]], -1)


def main() -> None:
    N = LB_HALO["points"]; reach = LB_HALO["reachMm"] / 1000
    strips = []
    for side in ("left", "right"):
        ni = next(i for i, n in enumerate(J["nodes"]) if n["name"] == f"lightbar_{side}")
        pts, us = centreline(ni, N)
        fp = fade_params(J["nodes"][ni])
        strips.append((pts, fade(us, fp), fp))
    segs = []
    for pts, f, _ in strips:
        for i in range(N - 1):
            if 0.5 * (f[i] + f[i + 1]) > 1e-4:
                segs.append((pts[i], pts[i + 1]))
    S = np.array(segs)  # (m, 2, 3)

    def seg_dist(P):  # (k,3) -> min distance to any segment
        a = S[:, 0][None]; b = S[:, 1][None]; p = P[:, None]
        ab = b - a; t = np.clip(((p - a) * ab).sum(-1) / np.maximum((ab * ab).sum(-1), 1e-12), 0, 1)
        return np.linalg.norm(p - (a + ab * t[..., None]), axis=-1).min(1)

    tris_p, tris_n = [], []
    for ni in range(len(J["nodes"])):
        if not (set(chain(ni)) & RECEIVERS):
            continue
        for p in prims(ni):
            mat = J["materials"][p["material"]] if "material" in p else {}
            if mat.get("alphaMode", "OPAQUE") != "OPAQUE" or mat.get("extras", {}).get("glow"):
                continue
            if "NORMAL" not in p["attributes"] or "indices" not in p:
                continue
            P = acc(p["attributes"]["POSITION"]); Nn = acc(p["attributes"]["NORMAL"]); I = acc(p["indices"]).astype(np.int64).ravel()
            M = W(ni); Pw = (M @ np.c_[P, np.ones(len(P))].T).T[:, :3]
            Nw = (np.linalg.inv(M).T[:3, :3] @ Nn.T).T
            Nw /= np.maximum(np.linalg.norm(Nw, axis=1, keepdims=True), 1e-9)
            T = I.reshape(-1, 3); A, B, C = Pw[T[:, 0]], Pw[T[:, 1]], Pw[T[:, 2]]
            e = np.maximum.reduce([np.linalg.norm(A - B, axis=1), np.linalg.norm(B - C, axis=1), np.linalg.norm(C - A, axis=1)])
            lim = reach + 0.5 * e
            keep = ((seg_dist(A) <= lim) | (seg_dist(B) <= lim) | (seg_dist(C) <= lim) | (seg_dist((A + B + C) / 3) <= lim))
            for t in T[keep]:
                tris_p.append(Pw[t]); tris_n.append(Nw[t])
    P = np.concatenate(tris_p).astype(np.float32); Nn = np.concatenate(tris_n).astype(np.float32)
    print("patch triangles", len(P) // 3)
    # ---- glb
    idx = np.arange(len(P), dtype=np.uint32)
    blob = P.tobytes() + Nn.tobytes() + idx.tobytes()
    gj = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"name": "halo_patches", "mesh": 0}],
          "meshes": [{"name": "halo_patches", "primitives": [{"attributes": {"POSITION": 0, "NORMAL": 1}, "indices": 2, "material": 0}]}],
          "materials": [{"name": "halo_patch", "doubleSided": True}],
          "buffers": [{"byteLength": len(blob)}],
          "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": P.nbytes}, {"buffer": 0, "byteOffset": P.nbytes, "byteLength": Nn.nbytes},
                          {"buffer": 0, "byteOffset": P.nbytes + Nn.nbytes, "byteLength": idx.nbytes}],
          "accessors": [{"bufferView": 0, "componentType": 5126, "count": len(P), "type": "VEC3", "min": P.min(0).tolist(), "max": P.max(0).tolist()},
                        {"bufferView": 1, "componentType": 5126, "count": len(P), "type": "VEC3"},
                        {"bufferView": 2, "componentType": 5125, "count": len(idx), "type": "SCALAR"}]}
    js = json.dumps(gj).encode(); js += b" " * (-len(js) % 4); blob += b"\0" * (-len(blob) % 4)
    out = b"glTF" + struct.pack("<II", 2, 12 + 8 + len(js) + 8 + len(blob)) + struct.pack("<I", len(js)) + b"JSON" + js + struct.pack("<I", len(blob)) + b"BIN\0" + blob
    (HERE / "halo_patches.glb").write_bytes(out)
    # ---- shader constants (viewer scene cm)
    def vec4s(pts, f):
        q = qt_world(pts)
        return ",\n    ".join(f"vec4({x:.5f}, {y:.5f}, {z:.5f}, {w:.5f})" for (x, y, z), w in zip(q, f))
    allv = ",\n    ".join([vec4s(strips[0][0], strips[0][1]), vec4s(strips[1][0], strips[1][1])])
    hw = LB_HALO["halfWidthMm"] / 10; inv_sig = 10.0 / LB_HALO["sigmaMm"]; inv_al = 10.0 / LB_HALO["alongSigmaMm"]; rc = LB_HALO["reachMm"] / 10
    frag = f"""// GENERATED by gen_lbhalo.py: lights.js LB_HALO line-light halo, drawn on the slot's own surfaces (halo_patches.glb).
// Per fragment: each strip is a polyline (xyz = scene cm, w = the strip's fade there); per segment a gaussian across (plateau
// over the strip's half width) times the exact integral of a gaussian along it (erf). Smooth terms only: no quad edges, no seam,
// no hard end. Additive, depth-tested, no depth write. Output = a scalar carried in alpha (see below).
const int N = {N};
const vec4 PTS[{2 * N}] = vec4[{2 * N}](
    {allv});
const float HALF_W = {hw:.5f}; const float INV_SIG = {inv_sig:.4f}; const float INV_AL = {inv_al:.4f};
const float AWAY = {LB_HALO["awayFloor"]:.3f}; const float REACH = {rc:.4f};
float erf1(float x) {{
    float a = abs(x);
    float t = 1.0 + a * (0.278393 + a * (0.230389 + a * (0.000972 + a * 0.078108)));
    float r = 1.0 - 1.0 / (t * t * t * t);
    return x < 0.0 ? -r : r;
}}
void MAIN() {{
    BASE_COLOR = vec4(0.0); METALNESS = 0.0; ROUGHNESS = 1.0; SPECULAR_AMOUNT = 0.0;
}}
void POST_PROCESS() {{
    vec3 vW = VAR_WORLD_POSITION;
    vec3 n = normalize(VAR_WORLD_NORMAL) * (gl_FrontFacing ? 1.0 : -1.0);
    float acc = 0.0;
    for (int s = 0; s < 2; s++) {{
        for (int i = 0; i < N - 1; i++) {{
            vec4 a = PTS[s * N + i], b = PTS[s * N + i + 1];
            float f = 0.5 * (a.w + b.w);
            if (f <= 1e-4) continue;
            vec3 ab = b.xyz - a.xyz;
            float L = max(length(ab), 1e-5);
            if (length(vW - 0.5 * (a.xyz + b.xyz)) > 0.5 * L + REACH) continue;
            vec3 dir = ab / L;
            float t = dot(vW - a.xyz, dir);
            vec3 p = a.xyz + dir * clamp(t, 0.0, L);
            float dp = length(vW - (a.xyz + dir * t));
            float x = max(0.0, dp - HALF_W) * INV_SIG;
            float across = exp(-x * x);
            float along = 0.5 * (erf1((L - t) * INV_AL) - erf1(-t * INV_AL));
            vec3 toS = p - vW;
            float dl = length(toS);
            float face = dot(n, toS / max(dl, 1e-6));
            float k = mix(1.0, mix(AWAY, 1.0, smoothstep(-0.6, 0.5, face)), smoothstep(0.0, HALF_W * 1.5, dl));
            acc += f * across * along * k;
        }}
    }}
    // the master adds the halo in DISPLAY space (sRGB-encoded colour x acc x gain, after tone mapping). Here the scalar goes into the ALPHA
    // channel (One/One: 1 + S on an opaque pixel) and shaders/neutral.frag adds encode(haloColor * S) after its own tone map.
    COLOR_SUM = vec4(0.0, 0.0, 0.0, acc * gain);
}}
"""
    (HERE / "shaders/lbhalo.frag").write_text(frag)
    # ---- fade LUTs along u (both strips share the params of the left node; the right one is its mirror)
    fp = strips[0][2]
    Wd = 1024
    us = (np.arange(Wd) + 0.5) / Wd
    f = fade(us, fp)

    def srgb(x):
        x = np.clip(x, 0, 1)
        return np.where(x <= 0.0031308, x * 12.92, 1.055 * np.power(x, 1 / 2.4) - 0.055)

    # round 2 "SlotLink": the master's unlit strip IS the slot (lights.js SlotLink); Qt keeps the JSON tone, which read as a hard-edged GREY patch
    # at the strip's bottom end next to the (darker, halo-lit) slot. The base colour follows the slot's tone from the end of the leg on.
    slot = 1 - (1 - SLOT_END_DIM) * ss(0.86, 0.98, us)
    for name, val in (("lb_fade.png", f), ("lb_dim.png", (1 - STRIP_DIM * f) * slot)):
        q = QImage(Wd, 4, QImage.Format.Format_RGB888)
        e = np.round(srgb(val) * 255).astype(int)
        for y in range(4):
            for x in range(Wd):
                v = int(e[x]); q.setPixel(x, y, 0xFF000000 | (v << 16) | (v << 8) | v)
        q.save(str(HERE / name))
    print("fade params", [round(x, 4) for x in fp], "ok")


if __name__ == "__main__":
    main()
