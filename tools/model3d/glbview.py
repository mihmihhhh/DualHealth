"""Load a GLB back (own parser) and render it offscreen with a small numpy rasteriser.

Used to verify the exported model: node names / hierarchy / pivots (pose any node), triangle count, bbox, and to
render orthographic check sheets.  No GPU, no extra deps (numpy + Pillow for PNG output).
"""

from __future__ import annotations

import json
import struct

import numpy as np

_CT = {5126: np.float32, 5125: np.uint32, 5123: np.uint16}
_NC = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}


def quat_mat(q):
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def axis_angle(axis, deg):
    a = np.asarray(axis, dtype=np.float64)
    a = a / np.linalg.norm(a)
    t = np.radians(deg)
    K = np.array([[0, -a[2], a[1]], [a[2], 0, -a[0]], [-a[1], a[0], 0]])
    return np.eye(3) + np.sin(t) * K + (1 - np.cos(t)) * K @ K


class GLB:
    def __init__(self, path):
        with open(path, "rb") as fh:
            data = fh.read()
        magic, ver, length = struct.unpack_from("<III", data, 0)
        assert magic == 0x46546C67 and ver == 2 and length == len(data), "bad GLB header"
        jl, jt = struct.unpack_from("<II", data, 12)
        assert jt == 0x4E4F534A
        self.json = json.loads(data[20:20 + jl])
        bl, bt = struct.unpack_from("<II", data, 20 + jl)
        assert bt == 0x004E4942
        self.bin = data[28 + jl:28 + jl + bl]
        self.nodes = self.json["nodes"]
        self.names = [n.get("name") for n in self.nodes]

    def accessor(self, i):
        a = self.json["accessors"][i]
        v = self.json["bufferViews"][a["bufferView"]]
        n = _NC[a["type"]]
        arr = np.frombuffer(self.bin, dtype=_CT[a["componentType"]], count=a["count"] * n,
                            offset=v.get("byteOffset", 0) + a.get("byteOffset", 0))
        return arr.reshape(a["count"], n) if n > 1 else arr

    def node_index(self, name):
        return self.names.index(name)

    def world_frames(self, pose=None):
        """-> {node index: (R 3x3, t 3)} in metres; pose = {name: (R_delta, t_delta)} applied in node-local space."""
        pose = pose or {}
        out = {}

        def walk(i, R0, t0):
            n = self.nodes[i]
            R = quat_mat(n["rotation"]) if "rotation" in n else np.eye(3)
            t = np.array(n.get("translation", [0, 0, 0]), dtype=np.float64)
            Rw = R0 @ R
            tw = R0 @ t + t0
            if n.get("name") in pose:
                Rd, td = pose[n["name"]]
                tw = tw + Rw @ np.asarray(td, dtype=np.float64)
                Rw = Rw @ Rd
            out[i] = (Rw, tw)
            for c in n.get("children", []):
                walk(c, Rw, tw)
        for r in self.json["scenes"][self.json.get("scene", 0)]["nodes"]:
            walk(r, np.eye(3), np.zeros(3))
        return out

    def texture(self, ti):
        """decode texture ti -> (float RGB array HxWx3 in 0..1, wrapS, wrapT)."""
        import io
        from PIL import Image
        if not hasattr(self, "_tex"):
            self._tex = {}
        if ti not in self._tex:
            t = self.json["textures"][ti]
            img = self.json["images"][t["source"]]
            v = self.json["bufferViews"][img["bufferView"]]
            raw = self.bin[v.get("byteOffset", 0):v.get("byteOffset", 0) + v["byteLength"]]
            arr = np.asarray(Image.open(io.BytesIO(raw)).convert("RGB"), dtype=np.float64) / 255.0
            smp = self.json.get("samplers", [{}])[t.get("sampler", 0)] if "sampler" in t else {}
            self._tex[ti] = (arr, smp.get("wrapS", 10497), smp.get("wrapT", 10497))
        return self._tex[ti]

    def scene(self, pose=None, hide=()):
        """World-space triangle soup with per-vertex colour / roughness / emissive (mm), plus normal-map data
        (uv, tangent, texture id per vertex; -1 = none) in self.last_nmap."""
        frames = self.world_frames(pose)
        mats = self.json["materials"]
        Vs, Ns, Ts, Cs, Rs, Es, UVs, TGs, TIs, off = [], [], [], [], [], [], [], [], [], 0
        for i, n in enumerate(self.nodes):
            if "mesh" not in n or n["name"] in hide:
                continue
            R, t = frames[i]
            for prim in self.json["meshes"][n["mesh"]]["primitives"]:
                P = self.accessor(prim["attributes"]["POSITION"]).astype(np.float64)
                N = self.accessor(prim["attributes"]["NORMAL"]).astype(np.float64)
                I = self.accessor(prim["indices"]).astype(np.int64).reshape(-1, 3)
                m = mats[prim["material"]]
                base = np.array(m.get("pbrMetallicRoughness", {}).get("baseColorFactor", [1.0, 1.0, 1.0, 1.0])[:3])
                col = np.tile(base, (len(P), 1))
                if "COLOR_0" in prim["attributes"]:
                    col = col * self.accessor(prim["attributes"]["COLOR_0"])[:, :3]
                em = np.array(m.get("emissiveFactor", [0, 0, 0])) * \
                    m.get("extensions", {}).get("KHR_materials_emissive_strength", {}).get("emissiveStrength", 1.0)
                Vs.append((P @ R.T + t) * 1000.0)
                Ns.append(N @ R.T)
                Ts.append(I + off)
                Cs.append(col)
                Rs.append(np.full(len(P), m.get("pbrMetallicRoughness", {}).get("roughnessFactor", 1.0)))
                Es.append(np.tile(em, (len(P), 1)))
                if "normalTexture" in m and "TEXCOORD_0" in prim["attributes"] and "TANGENT" in prim["attributes"]:
                    UVs.append(self.accessor(prim["attributes"]["TEXCOORD_0"]).astype(np.float64))
                    tg = self.accessor(prim["attributes"]["TANGENT"]).astype(np.float64)
                    TGs.append(np.concatenate([tg[:, :3] @ R.T, tg[:, 3:]], 1))
                    TIs.append(np.full(len(P), m["normalTexture"]["index"]))
                else:
                    UVs.append(np.zeros((len(P), 2)))
                    TGs.append(np.zeros((len(P), 4)))
                    TIs.append(np.full(len(P), -1))
                off += len(P)
        self.last_nmap = (np.concatenate(UVs), np.concatenate(TGs), np.concatenate(TIs))
        sc = _Scene((np.concatenate(Vs), np.concatenate(Ns), np.concatenate(Ts), np.concatenate(Cs),
                     np.concatenate(Rs), np.concatenate(Es)))
        sc.nmap = self.last_nmap
        sc.glb = self
        return sc


class _Scene(tuple):
    """tuple (V, N, T, C, R, E) that can also carry normal-map data (.nmap, .glb)."""
    nmap = None
    glb = None


def _sample(tex, uv):
    arr, ws, wt = tex
    h, w, _ = arr.shape
    u = uv[:, 0] * w - 0.5
    v = uv[:, 1] * h - 0.5
    x0 = np.floor(u).astype(np.int64)
    y0 = np.floor(v).astype(np.int64)
    fx, fy = (u - x0)[:, None], (v - y0)[:, None]

    def wrap(i, n, mode):
        return np.mod(i, n) if mode == 10497 else np.clip(i, 0, n - 1)
    xa, xb = wrap(x0, w, ws), wrap(x0 + 1, w, ws)
    ya, yb = wrap(y0, h, wt), wrap(y0 + 1, h, wt)
    return (arr[ya, xa] * (1 - fx) * (1 - fy) + arr[ya, xb] * fx * (1 - fy) + arr[yb, xa] * (1 - fx) * fy
            + arr[yb, xb] * fx * fy)


def look(view_dir, up):
    d = np.asarray(view_dir, dtype=np.float64)
    d /= np.linalg.norm(d)
    u = np.asarray(up, dtype=np.float64)
    r = np.cross(d, u)
    r /= np.linalg.norm(r)
    u = np.cross(r, d)
    return r, u, d


def render(scene, view_dir, up, center=(0, 0, 0), width_mm=180.0, px=900, aspect=1.0, ss=2, bg=(0.93, 0.94, 0.95),
           light_dir=None, persp=None, offset=(0.0, 0.0)):
    """persp = camera distance in mm from `center` (perspective); None = orthographic. offset = (right, down) mm shift
    of the image window in the plane through `center` (used to frame off-centre windows under perspective)."""
    V, N, T, C, Rg, E = scene
    r, u, d = look(view_dir, up)
    W = px * ss
    Hh = int(round(px * aspect)) * ss
    s = W / width_mm
    c = np.asarray(center, dtype=np.float64)
    P = V - c
    sz = P @ d                     # larger = farther
    k = 1.0 if persp is None else persp / (persp + sz)
    sx = (P @ r * k - offset[0]) * s + W / 2
    sy = (-(P @ u) * k - offset[1]) * s + Hh / 2
    # back-face cull using geometric normals
    a, b, cc = T[:, 0], T[:, 1], T[:, 2]
    area2 = (sx[b] - sx[a]) * (sy[cc] - sy[a]) - (sx[cc] - sx[a]) * (sy[b] - sy[a])
    keep = area2 < -1e-9          # screen y is flipped -> front faces are negative
    T = T[keep]
    x0 = np.floor(np.minimum.reduce([sx[T[:, 0]], sx[T[:, 1]], sx[T[:, 2]]])).astype(np.int64)
    y0 = np.floor(np.minimum.reduce([sy[T[:, 0]], sy[T[:, 1]], sy[T[:, 2]]])).astype(np.int64)
    x1 = np.ceil(np.maximum.reduce([sx[T[:, 0]], sx[T[:, 1]], sx[T[:, 2]]])).astype(np.int64)
    y1 = np.ceil(np.maximum.reduce([sy[T[:, 0]], sy[T[:, 1]], sy[T[:, 2]]])).astype(np.int64)
    ext = np.maximum(x1 - x0, y1 - y0) + 1
    zbuf = np.full(W * Hh, np.inf)
    tri_at = np.full(W * Hh, -1, dtype=np.int64)
    bary = np.zeros((W * Hh, 3))
    for lo_e, hi_e in ((0, 4), (4, 8), (8, 16), (16, 32), (32, 64), (64, 128), (128, 4096)):
        sel = np.nonzero((ext > lo_e) & (ext <= hi_e))[0]
        if len(sel) == 0:
            continue
        n = hi_e if hi_e < 4096 else int(ext[sel].max())
        chunk = max(1, 4_000_000 // (n * n))
        g = np.arange(n)
        for s0 in range(0, len(sel), chunk):
            ti = sel[s0:s0 + chunk]
            tri = T[ti]
            px_ = x0[ti, None, None] + g[None, None, :] + 0.5
            py_ = y0[ti, None, None] + g[None, :, None] + 0.5
            ax, ay = sx[tri[:, 0]][:, None, None], sy[tri[:, 0]][:, None, None]
            bx, by = sx[tri[:, 1]][:, None, None], sy[tri[:, 1]][:, None, None]
            cx, cy = sx[tri[:, 2]][:, None, None], sy[tri[:, 2]][:, None, None]
            den = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
            w0 = ((by - cy) * (px_ - cx) + (cx - bx) * (py_ - cy)) / den
            w1 = ((cy - ay) * (px_ - cx) + (ax - cx) * (py_ - cy)) / den
            w2 = 1 - w0 - w1
            inside = (w0 >= -1e-6) & (w1 >= -1e-6) & (w2 >= -1e-6)
            inside &= (px_ >= 0) & (px_ < W) & (py_ >= 0) & (py_ < Hh)
            k, j, i = np.nonzero(inside)
            if len(k) == 0:
                continue
            tt = tri[k]
            b0, b1, b2 = w0[k, j, i], w1[k, j, i], w2[k, j, i]
            z = b0 * sz[tt[:, 0]] + b1 * sz[tt[:, 1]] + b2 * sz[tt[:, 2]]
            pix = (py_[k, j, 0].astype(np.int64)) * W + px_[k, 0, i].astype(np.int64)
            o = np.lexsort((z, pix))
            pix, z, k, b0, b1, b2 = pix[o], z[o], k[o], b0[o], b1[o], b2[o]
            first = np.ones(len(pix), dtype=bool)
            first[1:] = pix[1:] != pix[:-1]
            pix, z, k, b0, b1, b2 = pix[first], z[first], k[first], b0[first], b1[first], b2[first]
            better = z < zbuf[pix]
            pix = pix[better]
            zbuf[pix] = z[better]
            tri_at[pix] = ti[k[better]]
            bary[pix] = np.stack([b0[better], b1[better], b2[better]], 1)
    img = np.tile(np.asarray(bg, dtype=np.float64), (W * Hh, 1))
    hit = np.nonzero(tri_at >= 0)[0]
    tt = T[tri_at[hit]]
    bb = bary[hit]

    def interp(A):
        return (A[tt[:, 0]] * bb[:, 0:1] + A[tt[:, 1]] * bb[:, 1:2] + A[tt[:, 2]] * bb[:, 2:3])
    n = interp(N)
    n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-12
    nm = getattr(scene, "nmap", None)
    if nm is not None and (nm[2] >= 0).any():
        UV, TG, TI = nm
        tid = TI[tt[:, 0]]
        for ti in np.unique(tid[tid >= 0]):
            sel = tid == ti
            uv = (UV[tt[sel, 0]] * bb[sel, 0:1] + UV[tt[sel, 1]] * bb[sel, 1:2] + UV[tt[sel, 2]] * bb[sel, 2:3])
            tg = (TG[tt[sel, 0]] * bb[sel, 0:1] + TG[tt[sel, 1]] * bb[sel, 1:2] + TG[tt[sel, 2]] * bb[sel, 2:3])
            nn = n[sel]
            t3 = tg[:, :3] - nn * (tg[:, :3] * nn).sum(1, keepdims=True)
            t3 /= np.linalg.norm(t3, axis=1, keepdims=True) + 1e-12
            w = np.sign(tg[:, 3:4])
            w[w == 0] = 1
            b3 = np.cross(nn, t3) * w
            tex = scene.glb.texture(int(ti))
            c = _sample(tex, uv) * 2 - 1
            npert = t3 * c[:, 0:1] + b3 * c[:, 1:2] + nn * c[:, 2:3]
            n[sel] = npert / (np.linalg.norm(npert, axis=1, keepdims=True) + 1e-12)
    col = interp(C)
    rough = interp(Rg[:, None])[:, 0]
    em = interp(E)
    vdir = -d
    # studio lights (camera-relative so every view reads): key upper-left, fill right, rim from behind
    lights = [(-0.5 * r + 0.7 * u + 0.6 * vdir, 1.0), (0.8 * r + 0.1 * u + 0.5 * vdir, 0.35),
              (0.2 * r + 0.6 * u - 0.8 * vdir, 0.5)]
    if light_dir is not None:
        lights = [(np.asarray(light_dir, dtype=np.float64), 1.0)]
    out = 0.22 * col * (0.6 + 0.4 * (n @ u)[:, None] * 0.5 + 0.2)
    for L, k in lights:
        L = L / np.linalg.norm(L)
        nd = np.clip(n @ L, 0, None)[:, None]
        h = (L + vdir)
        h /= np.linalg.norm(h)
        shin = 2.0 / np.maximum(rough, 0.05) ** 4
        spec = (np.clip(n @ h, 0, None) ** shin) * (1 - rough) ** 2 * 1.2
        out += k * (col * nd * 0.85 + spec[:, None])
    # fresnel-ish rim
    fr = (1 - np.clip(n @ vdir, 0, 1)) ** 4
    out += 0.12 * fr[:, None] * (1 - rough[:, None])
    out += em
    img[hit] = out
    img = img.reshape(Hh, W, 3)
    if ss > 1:
        img = img.reshape(Hh // ss, ss, W // ss, ss, 3).mean(axis=(1, 3))
    img = np.clip(img, 0, 1) ** (1 / 1.25)
    return (img * 255 + 0.5).astype(np.uint8)


VIEWS = {
    # name: (view_dir, up)   view_dir = direction the camera looks
    "front": ((0, -1, 0), (0, 0, -1)),      # onto the face, triggers at the top (like spin frame 1001)
    "back": ((0, 1, 0), (0, 0, -1)),        # onto the back shell (frame 1019)
    "side_right": ((-1, 0, 0), (0, 0, -1)),  # from +X (frame 1010/1028 family)
    "side_left": ((1, 0, 0), (0, 0, -1)),
    "rear": ((0, 0, 1), (0, 1, 0)),          # trigger edge (drawing back view, flipped)
    "bottom": ((0, 0, -1), (0, 1, 0)),       # grip tips toward the camera
    "three_quarter": ((-0.55, -0.75, 0.35), (0, 0.3, -1)),
}
