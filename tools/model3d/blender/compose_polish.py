#!/usr/bin/env python3
"""Before/after sheet of the v2 polish pass (outside Blender).

    uv run --with pillow --with numpy python tools/model3d/blender/compose_polish.py [--dir <local media folder>/dualsense3d/blender/polish]

Reads DIR/before/sheet_pol_*.png (v1 GLB) and DIR/after/sheet_pol_*.png (v2 GLB), both from render_sheet.py --polish,
writes DIR/compare_<view>.png (side by side, labelled), DIR/polish_sheet.png (all pairs) + a JPEG preview, and
DIR/white_patch.json (mean sRGB of the white grip patch in pol_white_patch before/after).
"""

from __future__ import annotations

import argparse
import json
import os

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT = os.path.expanduser("<local media folder>/dualsense3d/blender/polish")
ORDER = ["pol_face_top", "pol_face_angle", "pol_face_grazing", "pol_ps_close", "pol_ps_side", "pol_white_front",
         "pol_white_patch", "pol_lightbar", "pol_lightbar_top", "pol_player_leds", "pol_mute",
         "pol_arm_l2_parked", "pol_arm_l2_zone4", "pol_arm_l2_zone0", "pol_arm_rear", "pol_arm_hidden"]
TITLES = {"pol_face_top": "face buttons, straight on", "pol_face_angle": "face buttons, 45 deg",
          "pol_face_grazing": "face buttons, grazing (shell vs symbol)", "pol_ps_close": "PS button",
          "pol_ps_side": "PS button, grazing (logo height)", "pol_white_front": "white balance, hero",
          "pol_white_patch": "white balance, grip top", "pol_lightbar": "lightbar + glow (PS blue)",
          "pol_lightbar_top": "lightbar fade along the strip", "pol_player_leds": "player LEDs (all on)",
          "pol_mute": "mute LED", "pol_arm_l2_parked": "L2 arm parked (zone 9), trigger 100 %",
          "pol_arm_l2_zone4": "L2 arm zone 4, trigger 4/9", "pol_arm_l2_zone0": "L2 arm zone 0, trigger at rest",
          "pol_arm_rear": "L2 arm zone 0, seen from inside the body",
          "pol_arm_hidden": "L2 arm zone 0 with the shells on (hidden?)"}


def font(sz):
    for f in ("/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/System/Library/Fonts/Helvetica.ttc"):
        if os.path.exists(f):
            return ImageFont.truetype(f, sz)
    return ImageFont.load_default()


def label(im, text, sz=30):
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, im.width, sz + 16], fill=(0, 0, 0))
    d.text((12, 6), text, fill=(255, 255, 255), font=font(sz))
    return im


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=DEFAULT)
    a = ap.parse_args()
    pairs = []
    for v in ORDER:
        b, f = (os.path.join(a.dir, s, f"sheet_{v}.png") for s in ("before", "after"))
        if not os.path.exists(f):
            continue
        A = Image.open(f).convert("RGB")
        B = Image.open(b).convert("RGB") if os.path.exists(b) else Image.new("RGB", A.size, (40, 40, 40))
        if not os.path.exists(b):
            ImageDraw.Draw(B).text((40, A.height // 2), "(no such node in v1)", fill=(200, 200, 200), font=font(40))
        w, h = A.size
        pair = Image.new("RGB", (2 * w + 8, h), (255, 255, 255))
        pair.paste(label(B.copy(), f"BEFORE v1 - {TITLES.get(v, v)}"), (0, 0))
        pair.paste(label(A.copy(), f"AFTER v2 - {TITLES.get(v, v)}"), (w + 8, 0))
        p = os.path.join(a.dir, f"compare_{v}.png")
        pair.save(p, optimize=True)
        pairs.append(pair)
        print("wrote", p)
    if pairs:
        w, h = pairs[0].size
        sheet = Image.new("RGB", (w, h * len(pairs) + 8 * (len(pairs) - 1)), (255, 255, 255))
        for i, p in enumerate(pairs):
            sheet.paste(p, (0, i * (h + 8)))
        sp = os.path.join(a.dir, "polish_sheet.png")
        sheet.save(sp, optimize=True)
        sheet.resize((w // 3, sheet.height // 3), Image.LANCZOS).save(os.path.join(a.dir, "polish_sheet_web.jpg"), quality=86)
        print("wrote", sp, sheet.size)
    # white patch numbers (centre 30 % of pol_white_patch)
    out = {}
    for s in ("before", "after"):
        p = os.path.join(a.dir, s, "sheet_pol_white_patch.png")
        if os.path.exists(p):
            im = np.asarray(Image.open(p).convert("RGB")).astype(float)
            h, w = im.shape[:2]
            c = im[int(h * .35):int(h * .65), int(w * .35):int(w * .65)].reshape(-1, 3)
            out[s] = {"mean_srgb": np.round(c.mean(0), 1).tolist(),
                      "b_minus_g": round(float(c[:, 2].mean() - c[:, 1].mean()), 1),
                      "r_minus_g": round(float(c[:, 0].mean() - c[:, 1].mean()), 1)}
    if out:
        json.dump(out, open(os.path.join(a.dir, "white_patch.json"), "w"), indent=1)
        print("white patch", out)


if __name__ == "__main__":
    main()
