#!/usr/bin/env python3
"""Rasterise the back label and compare it with the owner's photo. Writes ONLY to the media folder (never the repo).

    DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib uv run --with cairosvg --with pillow --with numpy \
        python tools/model3d/blender/preview_back_label.py

    ... preview_back_label.py --texture ~/side-projects/dualsense-3d-src/work/back_label_alpha_4096.png
        writes the 4096 x 2048 alpha texture for the Blender decal (from the SVG only; outside the repo).

Outputs (<local media folder>/dualsense3d/blender/):
  back_label_preview.png     the label alone, 40 px/mm, ink on a white-shell grey
  back_label_side_by_side.png rectified photo (private reference, review only) | label | overlay (label in red)
The photo is rectified the same way it was measured (crop 560x460+280+130, rotate 35 deg, x2, crop 1010x560+230+510
-> 24.5 px/mm, label mm = (px - 9.6, py - 15) / 24.5). The photo is only read; it never enters the repo or the SVG.
"""

from __future__ import annotations

import io
import os

import cairosvg
import numpy as np
from PIL import Image, ImageDraw, ImageOps

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
PHOTO = os.path.join(ROOT, "reference", "photos", "owner_supplied", "10_back_label_closeup.jpg")
OUT = os.path.expanduser("<local media folder>/dualsense3d/blender")
SVG = os.path.join(HERE, "back_label_paths.svg")
PX_PER_MM, X_OFF, Y_OFF = 24.5, 9.6, 15.0
W_MM, H_MM = 42.4, 21.2


def rectified_photo():
    im = Image.open(PHOTO).convert("L")
    im = im.crop((280, 130, 280 + 560, 130 + 460))
    im = im.rotate(-35, resample=Image.BICUBIC, expand=True, fillcolor=255)   # PIL: +ccw; ImageMagick -rotate 35 = cw
    im = im.resize((im.width * 2, im.height * 2), Image.LANCZOS)
    im = ImageOps.autocontrast(im, cutoff=1)
    return im


def render_label(px_per_mm, ink_only=False, drop_ids=()):
    """drop_ids: SVG element ids left out of the raster (e.g. reset_hole_ring for the 3D decal, where the hole is
    modelled as a dark disc instead of a printed ring)."""
    import re
    svg = open(SVG, encoding="utf-8").read()
    for i in drop_ids:
        svg, n = re.subn(r'<(path|circle|g)\b[^>]*\bid="%s"[^>]*/>' % re.escape(i), "", svg)
        assert n == 1, f"{i}: {n} matches"
    png = cairosvg.svg2png(bytestring=svg.encode("utf-8"), output_width=int(round(W_MM * px_per_mm)),
                           output_height=int(round(H_MM * px_per_mm)), background_color=None)
    return Image.open(io.BytesIO(png)).convert("RGBA")


def write_texture(path, w=4096, h=2048):
    """Alpha mask for the Blender decal (white ink, alpha = coverage), straight from the vector SVG (no photo)."""
    lab = render_label(w / W_MM, drop_ids=("reset_hole_ring",))   # the hole is a dark disc in build.py
    a = np.asarray(lab)[:, :, 3]
    out = np.zeros((h, w, 4), np.uint8)
    out[:a.shape[0], :a.shape[1], :3] = 255
    out[:a.shape[0], :a.shape[1], 3] = a[:h, :w]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    Image.fromarray(out, "RGBA").save(path)
    print(path, out.shape)


def main():
    import sys
    if "--texture" in sys.argv:
        write_texture(sys.argv[sys.argv.index("--texture") + 1])
        return
    os.makedirs(OUT, exist_ok=True)
    # 1. preview alone
    lab = render_label(40)
    bg = Image.new("RGBA", lab.size, (226, 228, 231, 255))
    bg.alpha_composite(lab)
    big = Image.new("RGB", (bg.width + 80, bg.height + 110), (226, 228, 231))
    big.paste(bg.convert("RGB"), (40, 40))
    d = ImageDraw.Draw(big)
    d.text((40, bg.height + 60), f"back_label.svg  {W_MM} x {H_MM} mm  (40 px/mm)  ink = placeholder mid-grey",
           fill=(60, 60, 60))
    p1 = os.path.join(OUT, "back_label_preview.png")
    big.save(p1)

    # 2. side by side at the photo's scale (24.5 px/mm), aligned via the measured offset
    ph = rectified_photo()
    # rotated image: measure grid used ImageMagick (centre rotation, expand) -> same size as PIL expand; crop region
    x0, y0 = 230, 510
    ph = ph.crop((x0, y0, x0 + 1010, y0 + 560))
    s = 2  # upscale everything x2 for legibility
    lab_p = render_label(PX_PER_MM * s)
    canvas_w, canvas_h = 1010 * s, 560 * s
    labc = Image.new("RGBA", (canvas_w, canvas_h), (226, 228, 231, 255))
    labc.alpha_composite(lab_p, (int(round(X_OFF * s)), int(round(Y_OFF * s))))
    phs = ph.resize((canvas_w, canvas_h), Image.LANCZOS).convert("RGB")
    # overlay: photo grey, label ink in red
    a = np.asarray(lab_p)[:, :, 3].astype(float) / 255
    ov = np.asarray(phs).astype(float).copy()
    ox, oy = int(round(X_OFF * s)), int(round(Y_OFF * s))
    h, w = a.shape
    h, w = min(h, canvas_h - oy), min(w, canvas_w - ox)
    reg = ov[oy:oy + h, ox:ox + w]
    aa = a[:h, :w, None] * 0.75
    reg[:] = reg * (1 - aa) + np.array([230, 20, 20]) * aa
    ovl = Image.fromarray(ov.astype(np.uint8))
    sheet = Image.new("RGB", (canvas_w, canvas_h * 3 + 90), (24, 24, 28))
    dr = ImageDraw.Draw(sheet)
    for i, (lbl, im) in enumerate((("photo (rectified, private reference - review only)", phs),
                                   ("back_label.svg (vector)", labc.convert("RGB")),
                                   ("overlay: label ink in red over the photo", ovl))):
        y = i * (canvas_h + 30)
        dr.text((10, y + 8), lbl, fill=(230, 230, 230))
        sheet.paste(im, (0, y + 30))
    p2 = os.path.join(OUT, "back_label_side_by_side.png")
    sheet.save(p2)
    print(p1)
    print(p2)


if __name__ == "__main__":
    main()
