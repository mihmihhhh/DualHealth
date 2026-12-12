"""v2 | v3 face-button compare sheet (PROJECT_NOTES §32.6). Reads the render_sheet.py --face outputs.

    uv run --with pillow python tools/model3d/blender/compose_face.py [MEDIA_FACE]

Writes MEDIA_FACE/compare_<view>.png (v2 | v3), compare_sheet.png (all views) and compare_web.jpg (< 2500 px).
"""

from __future__ import annotations

import os
import sys

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402

VIEWS = [("fb_0", "0 deg (straight down the face)"), ("fb_45", "45 deg"), ("fb_grazing", "grazing ~20 deg"),
         ("fb_grazing_face", "grazing macro: face buttons"), ("fb_grazing_dpad", "grazing macro: D-pad (unchanged)"),
         ("fb_pressed_grazing", "cross + circle pressed 1 mm"), ("fb_hero", "3/4 hero")]


def font(sz):
    for p in ("/System/Library/Fonts/Supplemental/Arial.ttf", "/System/Library/Fonts/Helvetica.ttc"):
        if os.path.exists(p):
            return ImageFont.truetype(p, sz)
    return ImageFont.load_default()


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else C.MEDIA_FACE
    rows = []
    f, fs = font(34), font(26)
    for v, title in VIEWS:
        a = Image.open(os.path.join(root, "v2", f"sheet_{v}.png")).convert("RGB")
        b = Image.open(os.path.join(root, "v3", f"sheet_{v}.png")).convert("RGB")
        w, h = a.size
        im = Image.new("RGB", (2 * w + 12, h + 54), (18, 18, 22))
        im.paste(a, (0, 54))
        im.paste(b, (w + 12, 54))
        d = ImageDraw.Draw(im)
        d.text((14, 10), f"v2 (before)  -  {title}", fill=(230, 230, 230), font=f)
        d.text((w + 26, 10), f"v3 (face buttons +0.45 mm)  -  {title}", fill=(255, 210, 120), font=f)
        im.save(os.path.join(root, f"compare_{v}.png"))
        rows.append(im)
    W = rows[0].width
    sheet = Image.new("RGB", (W, sum(r.height for r in rows) + 70), (18, 18, 22))
    ImageDraw.Draw(sheet).text((14, 18), "DualSense model v2 -> v3: taller glossy face buttons (D-pad unchanged, for "
                               "comparison). EEVEE, render_sheet.py --face", fill=(200, 200, 200), font=fs)
    y = 70
    for r in rows:
        sheet.paste(r, (0, y))
        y += r.height
    sheet.save(os.path.join(root, "compare_sheet.png"))
    # web: the pairs in 2 columns (keeps the macros legible), longest side < 2500 px
    cols, gap = 2, 16
    nr = (len(rows) + cols - 1) // cols
    rh = max(r.height for r in rows)
    web = Image.new("RGB", (cols * W + (cols - 1) * gap, nr * rh + 70), (18, 18, 22))
    ImageDraw.Draw(web).text((14, 18), "DualSense v2 -> v3: taller glossy face buttons (+0.45 mm). Left of each pair "
                             "= v2, right = v3. D-pad unchanged (reference).", fill=(200, 200, 200), font=f)
    for k, r in enumerate(rows):
        web.paste(r, ((k % cols) * (W + gap), 70 + (k // cols) * rh))
    web.thumbnail((2400, 2400), Image.LANCZOS)
    web.save(os.path.join(root, "compare_web.jpg"), quality=88)
    print("@@FACE", sheet.size, "->", web.size, os.path.join(root, "compare_web.jpg"))


if __name__ == "__main__":
    main()
