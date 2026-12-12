"""Procedural normal maps + UV/tangent helpers for the DualSense GLB (no reference pixels are ever used).

Both maps are generated from scratch (numpy + Pillow) from measurements written down in docs/3d/ANALYSIS.md:
  * grip micro-pattern: tiny raised outline glyphs (triangle / circle / cross / square, ~0.95 mm, random rotation,
    Poisson-ish spacing ~1.35 mm) on a faint pebble grain -- measured on owner_supplied/06 and the spin crops
    grip_back_texture_l/r_f1019, grip_side_seam_f1031. Tileable, 10 x 10 mm per tile.
  * stick knurl: triangular-pyramid lattice (pitch ~0.95 mm) on the rim and the outer band of the cap top, flat in
    the dish centre -- crops stick_*_top_f1001, stick_*_34_f1004, sticks_profile_f1031.
Normal maps follow glTF (tangent space, +X = +U, +Y = image up, OpenGL style); tangents are written explicitly.
"""

from __future__ import annotations

import io

import numpy as np

GRIP_TILE_MM = 10.0
GRIP_PX = 1024
KNURL_PERIODS = 52          # knurl periods around the cap (pitch ~1.0 mm at the rim crest)
KNURL_S_MAX = 16.0          # profile coordinate range mapped to v = 0..1 (mm)
KNURL_W, KNURL_H = 96, 1024


def _blur(a, sigma):
    """separable gaussian blur with wrap-around (keeps tiles seamless)."""
    if sigma <= 0:
        return a
    r = int(np.ceil(3 * sigma))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    k /= k.sum()
    out = a
    for ax in (0, 1):
        acc = np.zeros_like(out)
        for i, w in enumerate(k):
            acc += w * np.roll(out, i - r, axis=ax)
        out = acc
    return out


def _height_to_normal_png(h, px_per_mm_x, px_per_mm_y, strength_mm):
    """height (0..1, scaled by strength_mm) -> 8-bit RGB tangent-space normal map PNG bytes (wraps at the edges)."""
    from PIL import Image
    hm = h * strength_mm
    dhdx = (np.roll(hm, -1, axis=1) - np.roll(hm, 1, axis=1)) * 0.5 * px_per_mm_x       # per mm, +U (right)
    dhdrow = (np.roll(hm, -1, axis=0) - np.roll(hm, 1, axis=0)) * 0.5 * px_per_mm_y     # per mm, image down
    nx, ny = -dhdx, dhdrow            # +Y = image up => d/dup = -d/drow
    nz = np.ones_like(nx)
    n = np.stack([nx, ny, nz], -1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    rgb = np.clip((n * 0.5 + 0.5) * 255 + 0.5, 0, 255).astype(np.uint8)
    buf = io.BytesIO()
    Image.fromarray(rgb, "RGB").save(buf, format="PNG", optimize=True)
    return buf.getvalue(), n


def grip_normal_png(seed=7):
    from PIL import Image, ImageDraw
    rng = np.random.default_rng(seed)
    N = GRIP_PX
    ppm = N / GRIP_TILE_MM
    # Poisson-ish points on the torus (dart throwing)
    pts = []
    rmin = 1.22
    for _ in range(30000):
        p = rng.random(2) * GRIP_TILE_MM
        ok = True
        for q in pts:
            d = np.abs(p - q)
            d = np.minimum(d, GRIP_TILE_MM - d)
            if d[0] * d[0] + d[1] * d[1] < rmin * rmin:
                ok = False
                break
        if ok:
            pts.append(p)
    ss = 2                                   # supersampled drawing, then downsample
    img = Image.new("L", (N * ss, N * ss), 0)
    dr = ImageDraw.Draw(img)
    lw = max(1, int(round(0.11 * ppm * ss)))
    kinds = rng.integers(0, 4, len(pts))
    for (cx, cy), kd in zip(pts, kinds):
        size = rng.uniform(0.82, 1.02)       # outer extent, mm
        rot = rng.uniform(0, 2 * np.pi)
        for ox in (-GRIP_TILE_MM, 0, GRIP_TILE_MM):
            for oy in (-GRIP_TILE_MM, 0, GRIP_TILE_MM):
                x0, y0 = (cx + ox) * ppm * ss, (cy + oy) * ppm * ss
                if not (-60 < x0 < N * ss + 60 and -60 < y0 < N * ss + 60):
                    continue
                R = size * 0.5 * ppm * ss
                c, s_ = np.cos(rot), np.sin(rot)

                def T(u, v):
                    return (x0 + u * c - v * s_, y0 + u * s_ + v * c)
                if kd == 0:      # triangle outline
                    P = [T(R * np.sin(a), -R * np.cos(a)) for a in (0, 2 * np.pi / 3, 4 * np.pi / 3)]
                    dr.line(P + [P[0]], fill=255, width=lw, joint="curve")
                elif kd == 1:    # circle
                    r = R * 0.9
                    dr.ellipse([x0 - r, y0 - r, x0 + r, y0 + r], outline=255, width=lw)
                elif kd == 2:    # cross
                    k = R * 0.78
                    dr.line([T(-k, -k), T(k, k)], fill=255, width=lw)
                    dr.line([T(-k, k), T(k, -k)], fill=255, width=lw)
                else:            # square
                    k = R * 0.72
                    P = [T(-k, -k), T(k, -k), T(k, k), T(-k, k)]
                    dr.line(P + [P[0]], fill=255, width=lw, joint="curve")
    a = np.asarray(img, dtype=np.float64) / 255.0
    a = a.reshape(N, ss, N, ss).mean(axis=(1, 3))
    glyph = _blur(a, 1.3)
    grain = _blur(rng.standard_normal((N, N)), 5.0)
    grain = (grain - grain.min()) / (np.ptp(grain) + 1e-9)
    h = 0.85 * glyph + 0.35 * grain
    png, _ = _height_to_normal_png(h, ppm, ppm, strength_mm=0.022)
    return png


def knurl_height(xm, sm):
    """triangular-pyramid lattice: x along the circumference (mm, period P), s along the profile (mm)."""
    P = 2 * np.pi * 8.6 / KNURL_PERIODS           # physical period at the rim crest region
    hrow = P * np.sqrt(3) / 2
    # three line families at 0, 60, 120 deg; distance to the nearest line of each family, min -> pyramid per triangle
    d = []
    for ang in (0.0, np.pi / 3, 2 * np.pi / 3):
        n = np.array([-np.sin(ang), np.cos(ang)])
        t = (xm * n[0] + sm * n[1]) / hrow
        d.append(np.abs(t - np.round(t)))
    return np.minimum.reduce(d) * 2.0 / (2.0 / 3.0)   # 0 on the edges, ~1 at the triangle centres


def knurl_normal_png():
    P = 2 * np.pi * 8.6 / KNURL_PERIODS
    W, H = KNURL_W, KNURL_H
    xs = (np.arange(W) + 0.5) / W * P
    ss_ = (np.arange(H) + 0.5) / H * KNURL_S_MAX
    X, Sg = np.meshgrid(xs, ss_)
    # the lattice must tile in x with period P: shift every other row by P/2 is built into the 60-degree families
    h = knurl_height(X, Sg)
    h = np.clip(h, 0, 1)
    # knurl band: from r ~5.9 on the cap top over the rim to the cap underside; flat in the dish centre
    mask = np.clip((Sg - 5.6) / 0.6, 0, 1) * np.clip((15.2 - Sg) / 0.6, 0, 1)
    h = h * mask
    png, _ = _height_to_normal_png(h, W / P, H / KNURL_S_MAX, strength_mm=0.16)
    return png


# --------------------------------------------------------------------------------------------- UV + tangents
def grip_uv(P, sign):
    """cylindrical UV around the grip axis (model mm). The wrap sits on the face side, where back_shell has no
    triangles. Tile = GRIP_TILE_MM."""
    # axis through the grip core: plan (X, Z, H) (+-52, 34, 30) -> (+-61, 100, 13); model y = H - 33, z = Z - 53
    a = np.array([sign * 52.0, 30 - 33.0, 34 - 53.0])
    b = np.array([sign * 61.0, 13 - 33.0, 100 - 53.0])
    ax = (b - a) / np.linalg.norm(b - a)
    up = np.array([0.0, 1.0, 0.0])
    e1 = up - ax * ax.dot(up)
    e1 /= np.linalg.norm(e1)                       # points to the face
    e2 = np.cross(ax, e1)
    d = P - a
    t = d @ ax
    c1, c2 = d @ e1, d @ e2
    ang = np.arctan2(c2, -c1)                      # 0 on the back (bottom), +-pi at the face (wrap)
    R_REF = 15.0
    u = ang * R_REF / GRIP_TILE_MM
    v = t / GRIP_TILE_MM
    return np.stack([u, v], 1)


def stick_uv(L):
    """polar UV on the stick cap in its local frame (mm): u around (repeat, KNURL_PERIODS periods), v = profile
    coordinate s / KNURL_S_MAX (s = radius on the top, + drop below the crest down the rim). Neck/dome: v = 0."""
    from build_model import STICK_TOP
    r = np.hypot(L[:, 0], L[:, 2])
    th = np.arctan2(L[:, 2], L[:, 0])
    u = (th / (2 * np.pi) % 1.0) * KNURL_PERIODS
    s = r + np.clip(STICK_TOP - 0.8 - L[:, 1], 0, None)
    s = np.where(L[:, 1] < 13.4, 0.0, s)
    v = np.clip(s / KNURL_S_MAX, 0, 1)
    return np.stack([u, v], 1)


def split_wrap(P, N, T, UV, period, extra=None):
    """Duplicate vertices of triangles that straddle the u wrap (u jumps by ~period) so UVs are continuous."""
    P, N, UV = P.copy(), N.copy(), UV.copy()
    extra = {k: v.copy() for k, v in (extra or {}).items()}
    T = T.copy()
    u = UV[T, 0]
    span = u.max(1) - u.min(1)
    bad = np.nonzero(span > period * 0.5)[0]
    newmap = {}
    for ti in bad:
        for k in range(3):
            vi = T[ti, k]
            if UV[vi, 0] < period * 0.5:
                if vi not in newmap:
                    newmap[vi] = len(P) + len(newmap)
                T[ti, k] = newmap[vi]
    if newmap:
        src = np.array(list(newmap.keys()))
        P = np.concatenate([P, P[src]])
        N = np.concatenate([N, N[src]])
        uvn = UV[src].copy()
        uvn[:, 0] += period
        UV = np.concatenate([UV, uvn])
        for k in extra:
            extra[k] = np.concatenate([extra[k], extra[k][src]])
    return P, N, T, UV, extra


def tangents(P, N, T, UV):
    """per-vertex glTF tangents (xyz + w) from UV gradients; bitangent = cross(N, T) * w points to image-up (-v)."""
    P = P.astype(np.float64)
    i0, i1, i2 = T[:, 0], T[:, 1], T[:, 2]
    e1, e2 = P[i1] - P[i0], P[i2] - P[i0]
    du1, dv1 = UV[i1, 0] - UV[i0, 0], UV[i1, 1] - UV[i0, 1]
    du2, dv2 = UV[i2, 0] - UV[i0, 0], UV[i2, 1] - UV[i0, 1]
    det = du1 * dv2 - du2 * dv1
    det = np.where(np.abs(det) < 1e-12, 1e-12, det)
    Tu = (e1 * dv2[:, None] - e2 * dv1[:, None]) / det[:, None]       # dP/du
    Tv = (e2 * du1[:, None] - e1 * du2[:, None]) / det[:, None]       # dP/dv
    acc_u = np.zeros_like(P)
    acc_v = np.zeros_like(P)
    for k in range(3):
        np.add.at(acc_u, T[:, k], Tu)
        np.add.at(acc_v, T[:, k], Tv)
    Nn = N / (np.linalg.norm(N, axis=1, keepdims=True) + 1e-12)
    t = acc_u - Nn * (acc_u * Nn).sum(1, keepdims=True)
    ln = np.linalg.norm(t, axis=1, keepdims=True)
    fallback = np.cross(Nn, np.array([0.0, 0.0, 1.0]))
    fallback[np.linalg.norm(fallback, axis=1) < 1e-6] = (1.0, 0.0, 0.0)
    t = np.where(ln > 1e-9, t / np.maximum(ln, 1e-12), fallback / np.linalg.norm(fallback, axis=1, keepdims=True))
    w = np.sign((np.cross(Nn, t) * (-acc_v)).sum(1))
    w[w == 0] = 1.0
    return np.concatenate([t, w[:, None]], 1).astype(np.float32)
