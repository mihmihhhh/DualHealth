#!/usr/bin/env python3
"""Downscale / re-encode the base model's textures for the GLB (outside Blender, outside the repo).

    uv run --with pillow --with numpy python tools/model3d/blender/prep_textures.py [--src DIR] [--out DIR]

Writes WORK_DIR/tex/<same file name> for every texture in build_config.json "texture_sizes" (default 2048 px).
build.py repoints the imported images to these copies, so the exporter embeds them as they are (PNG/JPEG, AUTO).
Normal maps are renormalised after the resize (Lanczos blurs the vectors short). Nothing in the source folder is touched.

Why not 2K everywhere (owner priority 5, BLENDER_BRIEF §2.5):
  1002_normal  = the grip micro-pattern (△○✕□, ~1 mm glyphs at ~13 px/mm on the 4K tile). At 2K the glyph shapes
                 alias into noise, so it stays 4K, re-encoded as JPEG q95 4:4:4 (19.6 MB PNG -> 7.9 MB; mean abs error
                 1.15/255, p99 9/255 - invisible on a normal map).
  1001_baseColor = the face-button / D-pad symbols; flat colours -> 4K PNG is only ~1.4 MB, so it stays 4K (crisp
                 symbols in macro). Everything else -> 2K.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

import numpy as np
from PIL import Image

Image.MAX_IMAGE_PIXELS = None
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import common as C  # noqa: E402

DEFAULT_SIZES = {"1002_normal.png": 4096, "1001_baseColor.png": 4096}
DEFAULT_JPEG = {"1002_normal.png": 95}

# ------------------------------------------------------------------------------------------------ polish (session 7)
# White balance: the Sketchfab whites are lilac (brightest areas sRGB ~231/225/237 on 1011/1002, ~233/232/238 on 1001).
# Glacier White is a neutral, faintly cool white. Only the lilac-white pixels are corrected (weight = luminance ramp x
# lilac-cast ramp), so the black core, the grey glass, the symbols and the SONY ink keep their colour. Gains are linear,
# per tile, so that the corrected white = (m, m, m * WB_COOL) with m = the tile's own linear red mean (the red channel
# is the reference, like the viewer's old whiteBalance(): 231/225/237 -> 231/231/234).
WB_TILES = ("1001_baseColor.png", "1011_baseColor.png", "1002_baseColor.jpeg")
WB_COOL = 1.012
# Face-button / D-pad symbols on 1001: grey line art (L ~150-165) inside lilac-white islands. Re-inked darker so they
# read as crisp grey line art under the clear caps (owner photos); anti-aliasing kept via a coverage ramp.
GLYPH_TILE = "1001_baseColor.png"
GLYPH_INK_SRGB = (112, 112, 116)


def _srgb_to_lin(c):
    c = c / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def _lin_to_srgb(c):
    c = np.clip(c, 0, 1)
    return 255.0 * np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def _smooth(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0, 1)
    return t * t * (3 - 2 * t)


def _box(m, r):
    """mean of m over a (2r+1)^2 window (summed-area table, edges clamped)."""
    c = np.pad(m.astype(np.float64), ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    h, w = m.shape
    y0 = np.clip(np.arange(h) - r, 0, h)
    y1 = np.clip(np.arange(h) + r + 1, 0, h)
    x0 = np.clip(np.arange(w) - r, 0, w)
    x1 = np.clip(np.arange(w) + r + 1, 0, w)
    s = c[y1][:, x1] - c[y0][:, x1] - c[y1][:, x0] + c[y0][:, x0]
    return s / ((y1 - y0)[:, None] * (x1 - x0)[None, :])


def _lilac_mask(rgb, alpha=None):
    L = rgb.mean(-1)
    w = _smooth(170.0, 205.0, L) * _smooth(1.0, 4.0, rgb[..., 2] - rgb[..., 1])
    if alpha is not None:
        w = w * _smooth(150.0, 220.0, alpha)          # glass (alpha ~51) is grey, not white: left alone
    return w


def white_balance(im, name, report):
    """neutralise the lilac whites of one baseColor tile (PIL image, RGB or RGBA) -> PIL image."""
    a = np.asarray(im).astype(np.float64)
    rgb = a[..., :3]
    alpha = a[..., 3] if a.shape[-1] == 4 else None
    w = _lilac_mask(rgb, alpha)
    core = w > 0.95
    lin = _srgb_to_lin(rgb)
    m = lin[core].mean(0)
    gain = np.array([1.0, m[0] / m[1], m[0] * WB_COOL / m[2]])
    g = 1.0 + w[..., None] * (gain - 1.0)
    out = rgb.copy()
    out[...] = _lin_to_srgb(lin * g)
    before = rgb[core].mean(0)
    after = out[core].mean(0)
    report[name] = {"white_px": int(core.sum()), "gain_linear": np.round(gain, 4).tolist(),
                    "white_srgb_before": np.round(before, 1).tolist(), "white_srgb_after": np.round(after, 1).tolist()}
    print(f"white balance {name}: {core.sum()} white px, gain {np.round(gain, 4).tolist()}, "
          f"sRGB {np.round(before, 1).tolist()} -> {np.round(after, 1).tolist()}")
    a[..., :3] = out
    return Image.fromarray(np.clip(a + 0.5, 0, 255).astype(np.uint8), im.mode), w


def reink_glyphs(im, name, report, ink=GLYPH_INK_SRGB):
    """darken the grey symbols that sit inside lilac-white islands (face buttons, D-pad arrows) of the ORIGINAL tile
    colours (call before white_balance), keeping the anti-aliased edges via a coverage ramp."""
    a = np.asarray(im).astype(np.float64)
    rgb, al = a[..., :3], a[..., 3]
    L = rgb.mean(-1)
    chroma = rgb.max(-1) - rgb.min(-1)
    white = (L > 205) & (rgb[..., 2] - rgb[..., 1] > 3) & (al > 100)
    near_white = _box(white, 20) > 0.12              # stroke centres of thick glyphs see little white
    core = (al > 100) & (chroma < 14) & (L > 120) & (L < 172) & near_white
    region = _box(core, 3) > 0                       # glyph cores dilated by 3 px = the anti-aliased rim
    Lw = 232.0                                       # local white luminance (lilac white mean, sRGB)
    Lg = float(np.median(L[core])) if core.any() else 157.0
    # coverage ramp: the source strokes have a lighter rim (L ~175-195) around the L ~158 core; anything darker than
    # 200 inside the glyph region is stroke (full ink), 200..232 is the anti-aliased edge
    k = np.clip((Lw - L) / (Lw - 200.0), 0.0, 1.0) * region
    # stroke joints (triangle/square corners) are a little lighter in the source: a morphological closing of the
    # glyph cores (dilate 5 px, erode 5 px) is inked solid so the corners don't show light blobs
    closed = _box(_box(core, 5) > 0, 5) > 0.999
    k = np.maximum(k, closed.astype(np.float64))
    # white part of the mix = the pixel's own colour pushed back to the local white (keeps the tile's tint; the white
    # balance step neutralises it afterwards)
    wcol = np.array([233.5, 231.7, 238.0])
    ink_c = np.array(ink, float)
    new = wcol * (1 - k[..., None]) + ink_c * k[..., None]
    sel = region & (al > 100)                       # (the source has thin alpha-seam lines through some strokes)
    rgb[sel] = new[sel]
    a[..., :3] = rgb
    report[name + "_glyphs"] = {"glyph_core_px": int(core.sum()), "glyph_px": int(sel.sum()),
                                "glyph_L_before": round(Lg, 1), "ink_srgb": list(ink)}
    print(f"glyphs {name}: core {core.sum()} px (median L {Lg:.1f}), recoloured {sel.sum()} px -> ink {ink}")
    return Image.fromarray(np.clip(a + 0.5, 0, 255).astype(np.uint8), "RGBA")


def _svg_circle(path, cid):
    import re
    txt = open(path, encoding="utf-8").read()
    m = re.search(r'<circle[^>]*id="%s"[^>]*>' % re.escape(cid), txt)
    return None if not m else tuple(float(re.search(r'\b%s="([-0-9.]+)"' % k, m.group(0)).group(1))
                                    for k in ("cx", "cy", "r"))


def ink_texture(alpha_png, out_png, ink_hex, hole_rgb=(10, 10, 12), width_px=None):
    """back-label decal: RGB = the SONY-logo ink (sRGB), alpha = coverage from the SVG raster (preview_back_label.py).
    The reset hole (SVG guide_reset_hole; the base model has no hole there) is painted as an opaque near-black disc
    with an anti-aliased edge, so the decal stays ONE primitive (no extra coplanar geometry)."""
    src = Image.open(alpha_png).convert("RGBA")
    if width_px and src.size[0] != width_px:        # v4: 4096 x 2048 -> 2048 x 1024 (48 px/mm on the 42 mm decal)
        src = src.resize((int(width_px), int(round(width_px * src.size[1] / src.size[0]))), Image.LANCZOS)
    im = np.asarray(src).copy()
    rgb = [int(ink_hex[i:i + 2], 16) for i in (1, 3, 5)]
    im[:, :, :3] = rgb
    hole = _svg_circle(C.LABEL_SVG, "guide_reset_hole")
    if hole:
        h, w = im.shape[:2]
        sx, sy = w / C.LABEL["size_mm"][0], h / C.LABEL["size_mm"][1]
        cx, cy, r = hole[0] * sx, hole[1] * sy, hole[2] * sx
        y0, y1, x0, x1 = int(cy - r - 3), int(cy + r + 4), int(cx - r - 3), int(cx + r + 4)
        yy, xx = np.mgrid[y0:y1, x0:x1]
        cov = np.clip(r - np.hypot(xx + 0.5 - cx, yy + 0.5 - cy) + 0.5, 0, 1)[..., None]
        reg = im[y0:y1, x0:x1].astype(np.float32)
        reg[..., :3] = reg[..., :3] * (1 - cov) + np.array(hole_rgb) * cov
        reg[..., 3:] = np.maximum(reg[..., 3:], cov * 255)
        im[y0:y1, x0:x1] = np.clip(reg + 0.5, 0, 255).astype(np.uint8)
        print(f"reset hole painted: centre {hole[0]:.2f},{hole[1]:.2f} mm  d {2 * hole[2]:.2f} mm ({2 * r:.0f} px)")
    Image.fromarray(im, "RGBA").save(out_png, optimize=True)
    print(f"label ink texture {out_png} ink {ink_hex} {os.path.getsize(out_png) / 1e6:.2f} MB")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=os.path.join(C.SRC_DIR, "textures"))
    ap.add_argument("--out", default=os.path.join(C.WORK_DIR, "tex"))
    ap.add_argument("--config", default=os.path.join(HERE, "build_config.json"))
    ap.add_argument("--no-polish", action="store_true", help="skip white balance + symbol re-ink (v1 textures)")
    a = ap.parse_args()
    sizes = dict(DEFAULT_SIZES)
    jpeg = dict(DEFAULT_JPEG)
    cfg = json.load(open(a.config)) if os.path.exists(a.config) else {}
    sizes.update(cfg.get("texture_sizes", {}))
    jpeg.update(cfg.get("texture_jpeg", {}))
    os.makedirs(a.out, exist_ok=True)
    total = 0
    manifest = {}
    report = {}
    polish = not a.no_polish
    for f in sorted(os.listdir(a.src)):
        if "emissive" in f:
            continue                       # the lightbar glow becomes live emissive materials (build.py step_lights)
        im = Image.open(os.path.join(a.src, f))
        if polish and f == GLYPH_TILE:
            im = reink_glyphs(im.convert("RGBA"), f, report)
        if polish and f in WB_TILES:
            im, _ = white_balance(im.convert("RGBA" if im.mode in ("RGBA", "LA") else "RGB"), f, report)
        want = int(sizes.get(f, 2048))
        if im.size[0] != want:
            mode = im.mode
            im = im.convert("RGBA" if mode in ("RGBA", "LA") else "RGB").resize((want, want), Image.LANCZOS)
            if "normal" in f:
                n = np.asarray(im).astype(np.float32)[:, :, :3] / 127.5 - 1.0
                n /= np.maximum(np.linalg.norm(n, axis=2, keepdims=True), 1e-6)
                im = Image.fromarray(np.clip((n + 1.0) * 127.5 + 0.5, 0, 255).astype(np.uint8), "RGB")
        if f in jpeg:
            out = os.path.join(a.out, os.path.splitext(f)[0] + ".jpg")
            im.convert("RGB").save(out, quality=int(jpeg[f]), optimize=True, subsampling=0)
        elif f.lower().endswith((".jpg", ".jpeg")):
            out = os.path.join(a.out, f)
            im.convert("RGB").save(out, quality=92, optimize=True)
        else:
            out = os.path.join(a.out, f)
            im.save(out, optimize=True)
        manifest[f] = out
        sz = os.path.getsize(out)
        total += sz
        print(f"{f:28s} {im.size[0]:5d} px  {sz / 1e6:6.2f} MB  -> {os.path.basename(out)}")
    with open(os.path.join(a.out, "manifest.json"), "w") as fh:
        json.dump(manifest, fh, indent=1)
    with open(os.path.join(a.out, "polish_report.json"), "w") as fh:
        json.dump({"white_balanced": polish, **report}, fh, indent=1)
    print(f"total {total / 1e6:.2f} MB -> {a.out}")
    alpha = os.path.join(C.WORK_DIR, "back_label_alpha_4096.png")
    if os.path.exists(alpha):
        ink_texture(alpha, os.path.expanduser(cfg.get("label_texture", os.path.join(C.WORK_DIR, "back_label_ink_4096.png"))),
                    cfg.get("sony_logo_ink_srgb", "#8D8D8D"), width_px=cfg.get("label_texture_px"))


if __name__ == "__main__":
    main()
