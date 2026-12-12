#!/usr/bin/env python3
"""Side-by-side comparison of the GLB against the PRIVATE Sony spin-set reference, with the spin-set camera fitted.

    uv run --with numpy --with pillow --with opencv-python-headless python tools/model3d/compare_ref.py

Reads reference/photos/online/sony_spinset{,_crops}/ at run time (private, never copied into the repo) and writes
compare_spinset_fitted.png + compare_details.png to <local media folder>/dualsense3d/ (media folder only).

Camera: fitted by silhouette IoU over frames 1001/1010/1019/1028 (see docs/3d/ANALYSIS.md section 10): the controller
stands on its grip tips and leans back LEAN deg (face tilted up); the turntable yaw of frame n is -10*(n-1001) deg;
camera elevation ~0; perspective distance DIST mm; S px/mm at the controller centre (3840x2160 frames).
Detail crops are located in their source frame by exact template matching (they are native-resolution crops).
"""

from __future__ import annotations

import argparse
import glob
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import glbview as G  # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
SPIN = os.path.join(ROOT, "reference", "photos", "online", "sony_spinset")
CROPS = os.path.join(ROOT, "reference", "photos", "online", "sony_spinset_crops")
GLB = os.path.join(ROOT, "src", "dualsense_health", "ui", "assets", "model", "dualsense.glb")
OUT = os.path.expanduser("<local media folder>/dualsense3d")

# fitted camera (refit 2026-12-12 on the refined model, /tmp/ds3r/fitcam.py)
CAM = dict(LEAN=16.44, ELEV=-0.10, S=14.947, YAW0=-0.034, DIST=425.0, CX=239.5 * 8, CY=123.4 * 8)


def model_to_world(frame, cam=CAM):
    M0 = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]], float)      # model -Z (trigger edge) up, face -> camera
    yaw = (-10.0 * (frame - 1001)) % 360.0 + cam["YAW0"]
    return (G.axis_angle([1, 0, 0], cam["ELEV"]) @ G.axis_angle([0, 1, 0], yaw)
            @ G.axis_angle([1, 0, 0], -cam["LEAN"]) @ M0)


def render_frame(scene, frame, box, q, cam=CAM):
    """Render the model for spin frame `frame`, window box=(x0, y0, x1, y1) in frame pixels, output scale q."""
    R = model_to_world(frame, cam)
    vd = R.T @ np.array([0, 0, -1.0])
    up = R.T @ np.array([0, 1.0, 0])
    x0, y0, x1, y1 = box
    q_px = (x1 - x0) * q
    dx = ((x0 + x1) / 2 - cam["CX"]) / cam["S"]
    dy = ((y0 + y1) / 2 - cam["CY"]) / cam["S"]
    img = G.render(scene, vd, up, center=(0, 0, 0), width_mm=(x1 - x0) / cam["S"], px=int(round(q_px)),
                   aspect=(y1 - y0) / (x1 - x0), persp=cam["DIST"], offset=(dx, dy), bg=(1.0, 1.0, 1.0))
    return img


def find_crop(crop_path):
    import cv2
    name = os.path.basename(crop_path)
    f = int(name.rsplit("_f", 1)[1].split(".")[0])
    frame = cv2.imread(os.path.join(SPIN, f"frame_{f}.jpg"), cv2.IMREAD_GRAYSCALE)
    tpl = cv2.imread(crop_path, cv2.IMREAD_GRAYSCALE)
    res = cv2.matchTemplate(frame, tpl, cv2.TM_CCOEFF_NORMED)
    _, score, _, loc = cv2.minMaxLoc(res)
    h, w = tpl.shape
    return f, (loc[0], loc[1], loc[0] + w, loc[1] + h), score


def main():
    from PIL import Image, ImageDraw
    ap = argparse.ArgumentParser()
    ap.add_argument("glb", nargs="?", default=GLB)
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--frames", nargs="*", type=int, default=[1001, 1004, 1010, 1019, 1031])
    ap.add_argument("--no-details", action="store_true")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    g = G.GLB(a.glb)
    scene = g.scene()
    pairs = []
    for f in a.frames:
        ref = Image.open(os.path.join(SPIN, f"frame_{f}.jpg")).convert("RGB")
        box = (int(CAM["CX"] - 1350), int(CAM["CY"] - 1000), int(CAM["CX"] + 1350), int(CAM["CY"] + 1050))
        q = 0.25
        im = render_frame(scene, f, box, q)
        rr = ref.crop(box).resize((im.shape[1], im.shape[0]), Image.LANCZOS)
        pairs.append((f"reference spin frame {f} (private)", rr, f"model, fitted spin camera, frame {f}", Image.fromarray(im)))
    sheet(pairs, os.path.join(a.out, "compare_spinset_fitted.png"))
    if a.no_details:
        return
    pairs = []
    for cp in sorted(glob.glob(os.path.join(CROPS, "*_f10*.png"))):
        f, box, score = find_crop(cp)
        x0, y0, x1, y1 = box
        q = min(2.0, 420.0 / (x1 - x0))
        im = render_frame(scene, f, box, q)
        rr = Image.open(cp).convert("RGB").resize((im.shape[1], im.shape[0]), Image.LANCZOS)
        nm = os.path.basename(cp)[:-4]
        print(f"  {nm}: frame {f} box {box} match {score:.3f}")
        pairs.append((f"crop {nm}", rr, "model (same camera/window)", Image.fromarray(im)))
    sheet(pairs, os.path.join(a.out, "compare_details.png"), tw=360)


def sheet(pairs, path, tw=520):
    from PIL import Image, ImageDraw
    cols = 2 if tw > 400 else 4
    tiles = []
    for la, A, lb, B in pairs:
        for lab, im in ((la, A), (lb, B)):
            tiles.append((lab, im.resize((tw, int(im.height * tw / im.width)))))
    rows = [tiles[i:i + cols] for i in range(0, len(tiles), cols)]
    H = sum(max(t[1].height for t in r) + 22 for r in rows)
    W = max(len(r) for r in rows) * tw
    sh = Image.new("RGB", (W, H), (24, 24, 28))
    dr = ImageDraw.Draw(sh)
    y = 0
    for r in rows:
        h = max(t[1].height for t in r)
        for c, (lab, im) in enumerate(r):
            sh.paste(im, (c * tw, y + 22))
            dr.text((c * tw + 6, y + 5), lab, fill=(230, 230, 230))
        y += h + 22
    sh.save(path)
    print("wrote", path, sh.size)


if __name__ == "__main__":
    main()
