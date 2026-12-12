#!/usr/bin/env python3
"""Build the DualSense (CFI-ZCT1W) GLB from signed distance fields defined in code (no Blender).

    uv run --with numpy python tools/model3d/build_model.py              # final quality
    uv run --with numpy python tools/model3d/build_model.py --draft      # ~4x faster, coarser

Every part is an SDF in millimetres in *model* coordinates (x right, y up = face, z toward the player; origin =
controller bbox centre). Each part is meshed on its own (mesher.py), moved into its pivot frame, and written as one
glTF node. Sizes come from docs/3d/ANALYSIS.md (plan coordinates X, Z = mm from the rear edge, H = mm above the
lowest grip point): x = X, y = H - HC, z = Z - ZC.
"""

from __future__ import annotations

import argparse
import json
import os
import struct
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mesher as M  # noqa: E402
import sdf as S  # noqa: E402
import textures as TX  # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
OUT = os.path.join(ROOT, "src", "dualsense_health", "ui", "assets", "model", "dualsense.glb")

HC, ZC = 33.0, 53.0          # bbox centre in plan coordinates (H, Z)
GAP = 0.35                    # panel seam width (mm)
G2 = GAP / 2


def lerp(a, b, t):
    return a + (b - a) * t


def smooth_curve(xs, ys, sigma=2.0, step=0.05):
    """Piecewise-linear table -> Gaussian-smoothed dense table (C1-ish), so the SDF has no creases at the knots."""
    g = np.arange(xs[0] - 3 * sigma, xs[-1] + 3 * sigma + step, step)
    v = np.interp(g, xs, ys)
    k = np.exp(-0.5 * (np.arange(-3 * sigma, 3 * sigma + step / 2, step) / sigma) ** 2)
    k /= k.sum()
    m = len(k) // 2
    vs = np.convolve(np.pad(v, m, mode="edge"), k, mode="valid")

    def f(q):
        return np.interp(q, g, vs)
    return f


def XZH(x, y, z):
    return x, z + ZC, y + HC


def world(X, H, Z):
    """plan -> model mm"""
    return np.array([X, H - HC, Z - ZC], dtype=np.float64)


# ======================================================================== plan outline (ANALYSIS §2)
_R = [(0, 1.0), (16, 1.1), (28, 1.6), (38, 1.3), (46, 0.9), (51, 1.0), (54.4, 1.4), (56.7, 2.3), (59.0, 3.4),
      (60.5, 4.6), (63.4, 8), (65.9, 12.6), (69.3, 20.6), (73.1, 30.9), (76.0, 40), (78.3, 50), (79.6, 60),
      (80.6, 70), (80.9, 80), (80.3, 86), (79.2, 90), (77.7, 96), (76.2, 100), (73.5, 103), (69.3, 105.4),
      (64.9, 106.6), (60.8, 106.9), (57.6, 106.0), (55.4, 103.2), (53.3, 99.7), (51.4, 95), (49.5, 90.5),
      (47.5, 84.8), (46.0, 80.2), (44.5, 76.8), (42.4, 73.3), (39.9, 71.0), (36.3, 69.9), (25, 69.8), (12, 69.8)]
_POLY = _R + [(0, 69.8)] + [(-x, z) for x, z in reversed(_R[1:])]

# touchpad (ANALYSIS §4): half width vs Z, straight rear edge, rounded front
# refinement (crop touchpad_lightbar_f1001 + drawing): rear edge bows back to Z 1.1 at the centre, front corners are a
# big U (r ~9 mm) instead of a square-ish trapezoid
PAD_Z = [2.4, 6, 18, 27, 31, 33.9]
PAD_HW = [31.8, 31.0, 29.0, 26.6, 24.6, 21.5]
_PADR = [(0, 1.1), (16, 1.3), (28, 2.0), (31.8, 2.6), (31.0, 6), (29.0, 18), (26.6, 27), (24.6, 31), (21.5, 33.9),
         (16, 35.5), (8, 36.1), (0, 36.25)]
_PADPOLY = _PADR + [(-x, z) for x, z in reversed(_PADR[1:-1])]


def padhw(Z):
    return np.interp(Z, PAD_Z, PAD_HW)


_fields = {}


PLAN_SX = 80.0 / 80.93   # the drawing outline includes the line width (~0.9 mm): scale to 160.0 mm


def _smooth_closed(pts, sigma_pts):
    k = np.exp(-0.5 * (np.arange(-3 * sigma_pts, 3 * sigma_pts + 1) / sigma_pts) ** 2)
    k /= k.sum()
    m = len(k) // 2
    out = np.empty_like(pts)
    for a in range(2):
        v = np.concatenate([pts[-m:, a], pts[:, a], pts[:m, a]])
        out[:, a] = np.convolve(v, k, mode="valid")
    return out


def plan2(X, Z):
    if "plan" not in _fields:
        pts = S.catmull_rom(_POLY, samples_per_seg=24)
        pts = _smooth_closed(pts, 6)          # ~2 mm: removes polyline kinks / measuring wiggle
        _fields["plan"] = S.Field2D(pts, -90, 90, -12, 118, h=0.25)
    return _fields["plan"](X / PLAN_SX, Z) * PLAN_SX


def pad2(X, Z):
    if "pad" not in _fields:
        pts = S.catmull_rom(_PADPOLY, samples_per_seg=8)
        _fields["pad"] = S.Field2D(pts, -40, 40, -4, 42, h=0.15)
    return _fields["pad"](X, Z)


# ======================================================================== side profile (ANALYSIS §5)
TG_Z = [-5, 3, 6, 9, 12, 18, 30, 36, 42, 50, 56, 60, 63, 66, 69, 72, 75, 78, 81, 84, 87, 90, 93, 96, 99, 102,
        105, 110]
TG_H = [54.5, 55.2, 56.1, 56.8, 57.6, 59.1, 59.8, 59.5, 59.5, 59.3, 58.8, 58.0, 56.8, 53.0, 49.6, 47.7, 46.2, 44.7,
        42.8, 40.9, 39.0, 36.7, 34.8, 33.0, 29.9, 26.5, 20.5, 12.0]
TC_Z = [-5, 5, 9, 12, 18, 27, 36, 42, 50, 60, 72]
TC_H = [55.0, 55.8, 56.8, 57.6, 59.1, 59.8, 59.6, 58.4, 57.4, 57.0, 56.5]
BG_Z = [-5, 10, 18, 30, 36, 39, 42, 45, 48, 51, 54, 57, 60, 63, 66, 69, 72, 75, 78, 81, 84, 88.5, 93, 96, 99, 102,
        105, 110]
# refinement: grip tip extended (spin 1001/1010 fitted-camera deltas: tips -2…-4 mm) -> lower H near Z 96-110
BG_H = [16.5, 16.5, 16.2, 16.8, 16.3, 15.5, 14.4, 13.3, 11.7, 10.2, 9.1, 8.0, 6.8, 5.7, 4.5, 3.4, 2.7, 1.9, 1.1,
        0.6, 0.15, 0.0, 0.1, 0.4, 1.1, 2.6, 5.6, 12.0]
# refinement: centre underside raised (side frame 1010 waist under the triggers: model was +2.4…+2.9 mm too deep)
BC_Z = [-5, 20, 40, 72]
BC_H = [16.8, 17.0, 16.0, 13.5]


_TG = smooth_curve(TG_Z, TG_H, 2.2)
_TC = smooth_curve(TC_Z, TC_H, 2.5)
_BG = smooth_curve(BG_Z, BG_H, 2.2)
_BC = smooth_curve(BC_Z, BC_H, 3.0)


def top_H(X, Z):
    wt = S.smoothstep(30, 50, np.abs(X))
    return lerp(_TC(Z), _TG(Z), wt)


def bot_H(X, Z):
    wb = S.smoothstep(34, 56, np.abs(X))
    # the back of the centre body is domed (spin frame 1019), ~3.5 mm lower on the centre line
    # (refinement: 3.5 -> 0.8 mm; the deeper dome broke the side-view waist, spin 1010)
    dome = 0.8 * np.clip(1 - (X / 42.0) ** 2, 0, 1) ** 2 * S.smoothstep(4, 20, Z)
    return lerp(_BC(Z) - dome, _BG(Z), wb)


def face_normal(X, Z):
    e = 0.5
    dTdX = (top_H(X + e, Z) - top_H(X - e, Z)) / (2 * e)
    dTdZ = (top_H(X, Z + e) - top_H(X, Z - e)) / (2 * e)
    n = np.array([-dTdX, 1.0, -dTdZ])
    return n / np.linalg.norm(n)


# edge radius along Z. Refinement: rear edge rounder (back view 1019 / ortho 05: no flat square top edge), outer top
# edge at Z 25-45 rounder (side 1010: +1…+2 mm), tip slightly tighter so the tip reaches further (1001/1019 deltas)
# grips: radius close to the 0.45*(T-B) cap -> near-elliptical section (crop grip_side_seam_f1031: no flat side wall)
_ER = smooth_curve([-5, 8, 25, 40, 55, 70, 85, 100, 110], [6.5, 6.5, 8.5, 11.0, 15.0, 17.0, 17.0, 13.0, 11.0], 4.0)
# centre rear wall Z vs H. Refinement: near-vertical (< 16 deg: in spin 1019 the rear wall, USB-C and lightbar are NOT
# visible under the 16.4 deg lean) with a large radius into the back (round_intersect r 6 in body())
_RZC = smooth_curve([0, 12, 16, 25, 40, 55, 62, 70], [7.0, 5.2, 4.5, 3.2, 2.0, 1.1, 1.0, 1.0], 2.5)
_RZT = smooth_curve([0, 15, 30, 45, 55, 62, 70], [19, 18, 14, 9.5, 6.7, 6.5, 6.5], 2.0)


def edge_r(X, Z, T, B):
    rg = _ER(Z)
    r = lerp(4.0, rg, S.smoothstep(25, 50, np.abs(X)))
    return np.minimum(r, 0.45 * (T - B))


def rear_Z(X, H):
    """Rear wall (slanted under the face edge; deeper in the trigger columns, ANALYSIS §5)."""
    aX = np.abs(X)
    # trigger columns: the L1 level is cut back (drawing side view: the L1 cap is fully exposed); below it the shell
    # wraps the L2 paddle and the paddle sits in its own rounded pocket (trigger_room) -- spin 1019 / ortho 05 show one
    # continuous rounded shell around L2, no rectangular bay.
    # only behind the L1 cap (|X| ~40-61): shoulders stay (spin 1019) and the plate behind Create/Options stays
    # (crops create/options_button_f1001: white plate up to the top edge beside the pad)
    bx = S.smoothstep(37.5, 41.0, aX) * (1 - S.smoothstep(60.5, 64.5, aX))
    bh = S.smoothstep(35.5, 39.5, H)
    return lerp(_RZC(H), _RZT(H), bx * bh)


# inner contour (crotch + inner grip walls), |X| vs Z, from the plan outline table _R (drawing)
_CIN = smooth_curve([60, 69.9, 71.0, 73.3, 76.8, 80.2, 84.8, 90.5, 95, 99.7, 103.2, 106.0],
                    [36.3, 36.3, 39.9, 42.4, 44.5, 46.0, 47.5, 49.5, 51.4, 53.3, 55.4, 57.6], 1.0)


def inner_undercut(X, Z, H, T):
    """Shrink of the plan outline along the inner contour, growing toward the back: the face-side edge stays on the
    drawing line, the back-side edge sits ~0.1 x depth further out (spin 1001/1019 with the fitted camera: crotch
    silhouette +5 mm, inner grip silhouette +2.5...+4 mm; the drawing plan only gives the face-side edge)."""
    m = S.smoothstep(57, 65, Z) * (1 - S.smoothstep(_CIN(Z) + 4.0, _CIN(Z) + 11.0, np.abs(X))) * S.smoothstep(106, 99, Z)
    return m * 0.105 * np.clip(T - H, 0, None)


def body(x, y, z):
    X, Z, H = XZH(x, y, z)
    T, B = top_H(X, Z), bot_H(X, Z)
    d2 = plan2(X, Z) + inner_undercut(X, Z, H, T)
    e = 0.4
    gT = np.hypot(top_H(X + e, Z) - top_H(X - e, Z), top_H(X, Z + e) - top_H(X, Z - e)) / (2 * e)
    gB = np.hypot(bot_H(X + e, Z) - bot_H(X - e, Z), bot_H(X, Z + e) - bot_H(X, Z - e)) / (2 * e)
    s = np.maximum((H - T) / np.sqrt(1 + gT * gT), (B - H) / np.sqrt(1 + gB * gB))
    d = S.round_intersect(d2, s, edge_r(X, Z, T, B))
    dr = (rear_Z(X, H) - Z) * 0.85
    d = S.round_intersect(d, dr, 6.0)
    return S.round_subtract(d, trigger_room(X, Z, H), 1.2)


# ======================================================================== part regions (seams)
_HS = smooth_curve([-5, 7, 49, 76, 104, 115], [45, 45, 40, 30, 17, 12], 4.0)
_HC = smooth_curve([-5, 6, 20, 49, 76, 115], [52, 52, 44, 40, 30, 12], 4.0)


def seam_H(X, Z):
    hs = _HS(Z)
    hc = _HC(Z)
    return lerp(hc, hs, S.smoothstep(32, 42, np.abs(X)))


# beside the touchpad the white plate hugs the lightbar strip (crops touchpad_lightbar / create / options_button_f1001:
# pad edge -> ~1.7 mm blue strip -> plate, no black band) = pad half-width + 2.1; below the pad: drawing line (sec. 3)
CORE_Z = [-5, 2.4, 6, 18, 27, 31, 34, 36.5, 38, 40, 44, 48, 52, 56, 60, 64, 68, 72, 76, 80, 84, 88, 92, 96, 100, 102,
          105, 110]
CORE_X = [34.0, 33.9, 33.1, 31.1, 28.7, 27.4, 27.6, 31.0, 33.1, 34.8, 38.1, 40.9, 43.5, 45.9, 48.2, 50.2, 52.3, 54.0,
          55.7, 57.3, 58.7, 60.0, 61.4, 62.8, 64.1, 65.2, 75, 90]


_CB = smooth_curve(CORE_Z, CORE_X, 1.5)


def core_b(X, Z):
    """< 0 inside the black core (|X| < b(Z)), approx. distance."""
    return (np.abs(X) - _CB(Z)) * 0.8


def tip_t(X, Y, Z, H):
    """> 0 in the black grip-tip cap."""
    return 0.2 * (np.abs(X) - 66) + 0.8 * (Z - 102) - 0.55 * (H - 14) - 0.5


# ======================================================================== feature positions (ANALYSIS §4)
FACE = {"btn_triangle": (49.45, 19.0), "btn_square": (37.75, 30.7), "btn_circle": (61.15, 30.7),
        "btn_cross": (49.45, 42.4)}
DPAD_C = (-49.5, 30.7)
STICKS = {"stick_left": (-25.45, 52.4), "stick_right": (25.45, 52.4)}
STICK_DROP = 9.8          # pivot below the local face height
PS_C = (0.0, 51.0)
MUTE_C = (0.0, 61.0)
CREATE_C, OPTIONS_C = (-37.15, 13.3), (37.15, 13.3)
PILL_TILT = np.radians(10.0)
# speaker grille: 5 + 4 staggered holes, d 1.45, pitch 2.66, rows 2.4 apart (crop grille_ps_mute_mic_f1001, 17.3 px/mm)
GRILLE = ([(x, 41.4) for x in (-5.32, -2.66, 0.0, 2.66, 5.32)] + [(x, 43.8) for x in (-3.99, -1.33, 1.33, 3.99)])
MIC_C = (0.0, 67.8)
# player LEDs: hidden in a slit just under the touchpad's front lip; only their glow shows (crop grille_ps_mute_mic)
LED_C = [(-6.0 + 3.0 * i, 36.9) for i in range(5)]
TRIG_X = 49.4


def surf_frame(X, Z, drop=0.0, spin_deg=0.0):
    """Frame on the face surface at plan (X, Z) (local Y = face normal), optionally sunk by `drop` mm."""
    T = float(top_H(X, Z))
    n = face_normal(X, Z)
    o = world(X, T, Z) - n * drop
    return S.Frame.from_up(o, n, spin_deg=spin_deg)


def pill_axes(c, sign):
    """unit vector of the create/options pill's long axis in plan (X, Z); leans in along the pad edge."""
    a = PILL_TILT
    return np.array([-sign * np.sin(a), np.cos(a)])


# ------------------------------------------------------------------ cut-outs in the shell
def holes_top(x, y, z):
    """Union of every cavity cut into the top parts (negative inside the cavity)."""
    X, Z, H = XZH(x, y, z)
    T = top_H(X, Z)
    deep = (T - 4.5) - H          # < 0 above the pocket floor
    cuts = []
    for (cx, cz) in FACE.values():
        cuts.append(np.maximum(S.circle2(X - cx, Z - cz, 5.15), deep))
    # D-pad: one pocket per key, 0.55 mm around the key outline (crop dpad_front_f1001: white web between the keys)
    dx, dz = X - DPAD_C[0], Z - DPAD_C[1]
    keys = np.minimum.reduce([dpad_key2(dx * ax + dz * az, dx * (-az) + dz * ax) for ax, az in DPAD_DIRS.values()])
    cuts.append(np.maximum(keys - 0.55, deep))
    # create / options pills
    for c, sg in ((CREATE_C, -1), (OPTIONS_C, 1)):
        u = pill_axes(c, sg)
        a = (c[0] - u[0] * 1.6, c[1] - u[1] * 1.6)
        b = (c[0] + u[0] * 1.6, c[1] + u[1] * 1.6)
        cuts.append(np.maximum(S.capsule2(X, Z, a[0], a[1], b[0], b[1], 2.75), deep))
    return np.minimum.reduce(cuts)


def holes_core(x, y, z):
    X, Z, H = XZH(x, y, z)
    T = top_H(X, Z)
    deep = (T - 4.5) - H
    cuts = []
    for (cx, cz) in STICKS.values():
        pv = world(cx, float(top_H(cx, cz)) - STICK_DROP, cz)
        cuts.append(S.sphere(x - pv[0], y - pv[1], z - pv[2], 13.8))
    cuts.append(np.maximum(S.circle2(X - PS_C[0], Z - PS_C[1], 4.78), deep))
    cuts.append(np.maximum(S.capsule2(X, Z, -2.6, MUTE_C[1], 2.6, MUTE_C[1], 1.75), deep))
    shallow = (T - 2.0) - H
    for (gx, gz) in GRILLE:
        cuts.append(np.maximum(S.circle2(X - gx, Z - gz, 0.72), shallow))
    cuts.append(np.maximum(S.circle2(X - MIC_C[0], Z - MIC_C[1], 0.5), shallow))
    for (lx, lz) in LED_C:
        cuts.append(np.maximum(S.capsule2(X, Z, lx - 0.5, lz, lx + 0.5, lz, 0.38), (T - 1.1) - H))
    return np.minimum.reduce(cuts)


def holes_back(x, y, z):
    X, Z, H = XZH(x, y, z)
    # USB-C on the rear wall, centred, just under the touchpad
    usb = np.maximum(S.rbox2(X, H - 49.0, 4.45, 1.6, 1.5), Z - 9.0)
    # 3.5 mm jack in the crotch wall (faces the player) + extension port slot
    jack = np.maximum(S.circle2(X - 0.0, H - 24.0, 1.8), 62.0 - Z)
    return np.minimum(usb, jack)


def port_colour(x, y, z):
    X, Z, H = XZH(x, y, z)
    c = np.tile(np.array([1.0, 1.0, 1.0]), (len(x), 1))
    dark = ((np.abs(X) < 4.9) & (np.abs(H - 49) < 2.2) & (Z > 1.5)) | ((np.hypot(X, H - 24) < 2.2) & (Z < 69.5))
    c[dark] = (0.05, 0.05, 0.05)
    return c


# ------------------------------------------------------------------ shell parts
def _top_region(x, y, z):
    X, Z, H = XZH(x, y, z)
    return seam_H(X, Z) + G2 - H          # < 0 above the seam


def pad_layer(X, Z, H):
    return np.maximum(pad2(X, Z), (top_H(X, Z) - 3.2) - H)


def part_back(x, y, z):
    X, Z, H = XZH(x, y, z)
    d = S.round_intersect(body(x, y, z), H - (seam_H(X, Z) - G2), 0.45)
    d = S.round_intersect(d, (tip_t(X, y, Z, H) + G2) * 0.9, 0.45)
    return S.round_subtract(d, holes_back(x, y, z), 0.5)


def part_plates(x, y, z):
    X, Z, H = XZH(x, y, z)
    d = S.round_intersect(body(x, y, z), _top_region(x, y, z), 0.45)
    d = S.round_intersect(d, -(core_b(X, Z) - G2), 0.45)
    d = S.round_intersect(d, (tip_t(X, y, Z, H) + G2) * 0.9, 0.45)
    d = S.round_subtract(d, holes_top(x, y, z), 0.45)
    return d


def part_core(x, y, z):
    X, Z, H = XZH(x, y, z)
    T = top_H(X, Z)
    top = S.round_intersect(_top_region(x, y, z), core_b(X, Z) + G2, 0.45)
    region = np.minimum(top, -(tip_t(X, y, Z, H) - G2) * 0.9)
    d = S.round_intersect(body(x, y, z), region, 0.45)
    # touchpad seat + the lightbar channel along the pad's sides
    seat = np.maximum(pad2(X, Z) - G2, (T - 3.2 - G2) - H)
    chan = np.maximum.reduce([(T - 2.6) - H, padhw(Z) - 1.5 - np.abs(X), Z - 35.0, 1.5 - Z])
    d = S.round_subtract(d, np.minimum(seat, chan), 0.3)
    d = S.round_subtract(d, holes_core(x, y, z), 0.5)
    return d


def part_touchpad(x, y, z):
    X, Z, H = XZH(x, y, z)
    d = S.round_intersect(body(x, y, z), pad2(X, Z) + G2, 0.7)
    return np.maximum(d, (top_H(X, Z) - 3.2) - H)


def touchpad_colour(x, y, z):
    return np.tile(np.array([1.0, 1.0, 1.0]), (len(x), 1))


# ------------------------------------------------------------------ lightbars (static)
def lightbar(sign):
    # crop touchpad_lightbar_f1001: a thin (~1.6 mm) strip hugging the pad side, fading at the pad's front corner
    pts = [(sign * (padhw(z) + 1.15), z) for z in (3.6, 17.0, 29.0)]

    def f(x, y, z):
        X, Z, H = XZH(x, y, z)
        d2 = np.minimum(S.capsule2(X, Z, *pts[0], *pts[1], 0.85), S.capsule2(X, Z, *pts[1], *pts[2], 0.85))
        T = top_H(X, Z)
        return S.round_intersect(d2, np.maximum(H - (T - 0.7), (T - 2.6) - H), 0.5)
    return f


# ------------------------------------------------------------------ local part shapes (in their pivot frames)
def sym2(lx, lz, kind):
    w = 0.21      # thin engraved lines (crops face_buttons_front / _34, owner 07)
    if kind == "btn_triangle":
        return S.tri_outline2(lx, lz + 0.35, 2.55, 2 * w)
    if kind == "btn_circle":
        return np.abs(S.circle2(lx, lz, 2.25)) - w
    if kind == "btn_cross":
        k = 1.9
        return np.minimum(S.seg2(lx, lz, -k, -k, k, k), S.seg2(lx, lz, -k, k, k, -k)) - w
    return np.abs(S.rbox2(lx, lz, 1.85, 1.85, 0.2)) - w


def face_button(kind):
    def f(lx, ly, lz):
        topc = 1.7 - (lx * lx + lz * lz) / 28.0
        d = S.round_intersect(S.circle2(lx, lz, 4.7), np.maximum(ly - topc, -3.5 - ly), 0.9)
        groove = np.maximum(sym2(lx, lz, kind), (topc - 0.32) - ly)
        return np.maximum(d, -groove)

    def col(lx, ly, lz):
        topc = 1.7 - (lx * lx + lz * lz) / 28.0
        inside = (sym2(lx, lz, kind) < 0.06) & (ly > topc - 0.5)
        c = np.tile(np.array([1.0, 1.0, 1.0]), (len(lx), 1))
        c[inside] = (0.60, 0.62, 0.66)
        return c
    return f, col


DPAD_DIRS = {"dpad_up": (0.0, -1.0), "dpad_down": (0.0, 1.0), "dpad_left": (-1.0, 0.0), "dpad_right": (1.0, 0.0)}
DPAD_DROP = 3.0


def dpad_key2(u, v):
    """Plan outline of one arrow key in its own axes (u outward from the rocker centre, v across).
    Crops dpad_front_f1001 / dpad_34_f1004 + owner 02/09 (refinement): 8.8 mm wide, u 2.0..12.4, straight sides to
    u ~6.8 then a 45 deg blunt point (r ~1.2) toward the centre, outer corners r ~1.8."""
    body = S.rbox2(u - 7.6, v, 4.8, 4.4, 1.8)
    point = (2.0 + 1.0 * np.abs(v) - u) / np.sqrt(2.0)
    return S.round_intersect(body, point, 1.2)


def _dpad_arrow(u, v):
    """small printed triangle near the outer end (crop dpad_front: centred ~9.4 mm out, 1.6 mm wide)"""
    return S.poly2(u, v, [(10.15, 0.0), (8.95, -0.85), (8.95, 0.85)])


def dpad_arm(name):
    ax, az = DPAD_DIRS[name]

    def uv(lx, lz):
        return lx * ax + lz * az, lx * (-az) + lz * ax

    def f(lx, ly, lz):
        u, v = uv(lx, lz)
        a2 = dpad_key2(u, v)
        # top: outer end higher, gently dished across (crop dpad_side_gloss_f1031)
        top = DPAD_DROP + 0.85 + 0.07 * (u - 2.0) - 0.18 * (1 - np.clip(v / 4.4, -1, 1) ** 2)
        d = S.round_intersect(a2, np.maximum(ly - top, 0.6 - ly), 0.9)
        groove = np.maximum(_dpad_arrow(u, v), (top - 0.08) - ly)
        return np.maximum(d, -groove)

    return f


STICK_TOP = 18.8      # cap top (rim crest) above the pivot
STICK_RIM_R = 7.1     # radius of the rim crest (dish edge)


def stick_shape(lx, ly, lz):
    """Thumbstick in its pivot frame (pivot = dome-sphere centre). Refinement, sources: crops stick_*_top / _34 /
    sticks_profile_f1031 (thick cap, fully rounded knurled rim, concave dish), teardown ifixit_stick_cap_removal_05
    (mushroom: cap, ~9 mm neck, bell dome), drawing side view (cap top 8 mm above the well rim)."""
    # bell dome: sphere r 13 about the pivot (keeps the dome-radius pose check), flattened above ly 11.6
    dome = S.round_intersect(S.sphere(lx, ly, lz, 13.0), np.maximum(6.0 - ly, ly - 11.6), 1.0)
    neck = S.cyl_y(lx, ly, lz, 4.5, 8.0, 15.0)
    r = np.hypot(lx, lz)
    cap = S.round_intersect(r - 9.75, np.maximum(ly - STICK_TOP, 13.8 - ly), 2.3)
    # concave dish (1.3 mm deep) inside a raised rim crest at r 7.1
    rd = (STICK_RIM_R ** 2 + 1.3 ** 2) / (2 * 1.3)
    cap = S.round_subtract(cap, S.sphere(lx, ly - (STICK_TOP - 1.3 + rd), lz, rd), 0.9)
    return S.smin(S.smin(dome, neck, 0.9), cap, 0.9)


def ps_button(lx, ly, lz):
    # plain glossy disc (no logo, house rule); low dome, nearly flush like the real logo button (crop grille_ps_mute_mic)
    top = 0.55 - (lx * lx + lz * lz) / 90.0
    return S.round_intersect(S.circle2(lx, lz, 4.5), np.maximum(ly - top, -3.0 - ly), 0.6)


def pill_button(lx, ly, lz):
    top = 1.25 - (lx * lx) / 30.0
    return S.round_intersect(S.capsule2(lx, lz, 0, -1.6, 0, 1.6, 2.3), np.maximum(ly - top, -3.0 - ly), 0.7)


def mute_button(lx, ly, lz):
    top = 0.65
    d = S.round_intersect(S.capsule2(lx, lz, -2.6, 0, 2.6, 0, 1.35), np.maximum(ly - top, -3.0 - ly), 0.5)
    slot = np.maximum(S.capsule2(lx, lz, -2.35, 0, 2.35, 0, 0.38), (top - 0.35) - ly)
    return np.maximum(d, -slot)


def mute_led_shape(lx, ly, lz):
    return S.round_intersect(S.capsule2(lx, lz, -2.3, 0, 2.3, 0, 0.32), np.maximum(ly - 0.6, 0.2 - ly), 0.1)


def player_led_shape(lx, ly, lz):
    return S.round_intersect(S.capsule2(lx, lz, -0.45, 0, 0.45, 0, 0.32), np.maximum(ly + 0.45, -1.0 - ly), 0.1)


TRIG_HINGE = (15.5, 40.0)      # (Z, H): pivot pin under the L1 cap (teardown ifixit_trigger_22: pin at the top of the lever)
L1_HINGE = (12.0, 50.0)
TRIG_MAX = 20.0
TRIG_W = 11.4                  # paddle half width (ortho 05 back view: L2 ~23 mm wide; drawing plan 19.5 visible)
# L2/R2 side profile (Z, H), refinement: a hooked paddle, not a wedge. Sources: teardown ifixit_trigger_22/26 (lever
# side profile: concave finger face, tip curling out, foot running into the bay), drawing side view (tip at H 15.5,
# Z 0.5-4), spin 1010 (beak silhouette), crop triggers_l/r_back (matte upper part, glossy dished scoop).
_TRIG_POLY = [(1.5, 36.4),                                   # top of the finger face, just under the L1 cap
              (1.3, 34.0), (1.7, 31.0), (2.5, 27.5), (3.0, 24.0), (2.9, 21.0), (2.2, 18.6), (1.2, 16.8),
              (0.3, 15.6), (0.25, 14.9),                     # hook tip (curls out toward the rear)
              (1.4, 14.3), (4.0, 14.5), (8.0, 15.6), (12.0, 17.4), (15.5, 19.8),   # underside of the foot
              (17.6, 23.0), (18.2, 28.0), (17.8, 33.5), (16.9, 38.0),            # inner edge, inside the bay
              (15.9, 40.6), (14.0, 40.9),                    # pivot boss (hinge on the surface)
              (9.5, 38.4), (5.0, 36.9)]                      # upper arm, tucked under the L1 cap


def _trig_local(X, Z, H, xc):
    """SDF of one paddle at rest, in plan coordinates."""
    x = X - xc
    # rear outline (looking at the trigger edge): rounded rectangle, big radius at the bottom (ortho 05 / spin 1019)
    hw = TRIG_W - 0.6 * S.smoothstep(30, 40, H) - 2.8 * S.smoothstep(32, 15, H)   # tapers to the hook (crop triggers_*_back)
    rb = np.where(H < 27.0, 6.5, 2.5)
    qx = np.abs(x) - hw + rb
    qy = np.maximum(14.0 - H, H - 41.5) + rb
    d_rear = np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0) - rb
    # finger face dished across X (raised side rims, crop triggers_l_back highlights), only on the glossy scoop
    dish = 0.9 * np.clip(1 - (x / (TRIG_W - 1.0)) ** 2, 0, 1) * S.smoothstep(31.5, 27.0, H) * S.smoothstep(15.5, 19.0, H)
    # upper edge of the paddle arches (crop triggers_l/r_back: convex top under the L1 cap)
    arch = 1.8 * (x / TRIG_W) ** 2 * S.smoothstep(28.0, 34.0, H)
    d_side = S.poly2(Z - dish, H + arch, _TRIG_POLY)
    return S.round_intersect(d_side + 0.0, d_rear, 1.6)


def trigger(sign):
    xc = sign * TRIG_X

    def f(x, y, z):
        X, Z, H = XZH(x, y, z)
        return _trig_local(X, Z, H, xc)
    return f


def trigger_room(X, Z, H):
    """Swept volume of both triggers over their 0..20 deg travel (+0.6 mm clearance); < 0 inside."""
    out = np.full(np.shape(X), 50.0)
    m = (np.abs(np.abs(X) - TRIG_X) < TRIG_W + 3.0) & (Z < 26) & (H < 46) & (H > 6)
    if not m.any():
        return out
    Xm, Zm, Hm = X[m], Z[m], H[m]
    xc = np.sign(Xm) * TRIG_X
    zh, hh = TRIG_HINGE
    yy, zz = Hm - hh, Zm - zh
    best = np.full(len(Xm), 50.0)
    for a in np.radians([0, 4, 8, 12, 16, 20, 23]):
        y2 = yy * np.cos(a) - zz * np.sin(a)
        z2 = yy * np.sin(a) + zz * np.cos(a)
        best = np.minimum(best, _trig_local(Xm, z2 + zh, y2 + hh, xc))
    out[m] = best - 0.6
    return out


# L1/R1 cap. Sources: drawing side view (Z 1-7 visible, H 36-52.5), ortho 05 (rounded rectangle ~22 W, round top
# corners), crop bumper_l1_side_f1031 (top follows the shell's rear outline and curves down at the outer end).
_L1_POLY = [(0.6, 39.0), (0.0, 44.0), (0.3, 48.5), (1.6, 51.4), (3.8, 52.9), (7.0, 53.3), (11.0, 52.2),
            (11.6, 47.0), (10.0, 42.0), (5.5, 38.4), (2.0, 38.2)]
L1_W = 11.0


def _l1_zshift(X):
    """the cap follows the plan's rear outline (it bends forward around the controller's corner)."""
    return np.interp(np.abs(X), [38, 46, 51, 54.4, 56.7, 59.0, 61.0], [0.9, 0.9, 1.0, 1.4, 2.2, 3.3, 4.6]) - 0.9


def bumper(sign):
    xc = sign * TRIG_X

    def f(x, y, z):
        X, Z, H = XZH(x, y, z)
        xl = X - xc
        zs = _l1_zshift(X)
        hs = -1.6 * S.smoothstep(4.0, 11.0, sign * xl)       # outer end dips with the shell (crop bumper_l1_side)
        d_side = S.poly2(Z - zs, H - hs, _L1_POLY)
        return S.round_intersect(d_side, np.abs(xl) - L1_W, 2.6)
    return f


def envelope(x, y, z):
    """Visible envelope: body minus every cavity (holes, wells, ports, lightbar channel, trigger room)."""
    X, Z, H = XZH(x, y, z)
    T = top_H(X, Z)
    chan = np.maximum.reduce([(T - 2.6) - H, np.abs(pad2(X, Z)) - 4.6, Z - 35.5, 1.5 - Z])
    cav = np.minimum.reduce([holes_top(x, y, z), holes_core(x, y, z), holes_back(x, y, z), chan])
    return np.maximum(body(x, y, z), -cav)


def decimate(m, f, target, colour=None):
    """Quadric decimation (fast-simplification) to ~target triangles, then snap back onto the SDF and take exact
    normals / colours from it again."""
    n0 = len(m["indices"])
    if n0 <= target * 1.05:
        return m
    try:
        import fast_simplification as fs
    except ImportError:
        print("    (fast-simplification not available: skipping decimation)")
        return m
    P, T = fs.simplify(m["positions"].astype(np.float64), m["indices"].astype(np.int64),
                       target_reduction=1.0 - target / n0, agg=7)
    P = M.project(f, P, iters=2, h=0.3)
    N = M.gradient(f, P, eps=0.25)
    N /= np.linalg.norm(N, axis=1, keepdims=True) + 1e-12
    fn = np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]])
    wrong = (fn * (N[T[:, 0]] + N[T[:, 1]] + N[T[:, 2]])).sum(1) < 0
    T[wrong] = T[wrong][:, ::-1]
    out = {"positions": P.astype(np.float32), "normals": N.astype(np.float32), "indices": T.astype(np.uint32)}
    if colour is not None:
        out["colors"] = np.clip(colour(P[:, 0], P[:, 1], P[:, 2]), 0, 1).astype(np.float32)
    print(f"    decimated {n0} -> {len(T)} tris")
    return out


def face_normals_at_verts(P, T):
    fn = np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]])          # area-weighted
    acc = np.zeros_like(P)
    for k in range(3):
        np.add.at(acc, T[:, k], fn)
    return acc / (np.linalg.norm(acc, axis=1, keepdims=True) + 1e-12)


def fix_normals(m, skin=False, max_deg=35.0):
    """Shading clean-up (review item 7: streaks along the seams after decimation).
    skin=True: vertices on the outer skin (|envelope| < 0.12 mm) take the normal of the *unsplit* envelope, so the
    shading is continuous across part splits and not driven by each part's 0.45 mm seam bevel. Then any vertex normal
    deviating > max_deg from its area-weighted face normal (sliver triangles from QEM spanning a bevel) is replaced."""
    P = m["positions"].astype(np.float64)
    N = m["normals"].astype(np.float64)
    T = m["indices"].astype(np.int64)
    if skin:
        e = envelope(P[:, 0], P[:, 1], P[:, 2])
        on = np.abs(e) < 0.12
        if on.any():
            Ne = M.gradient(envelope, P[on], eps=0.2)
            Ne /= np.linalg.norm(Ne, axis=1, keepdims=True) + 1e-12
            N[on] = Ne
    Nf = face_normals_at_verts(P, T)
    bad = (N * Nf).sum(1) < np.cos(np.radians(max_deg))
    N[bad] = Nf[bad]
    m["normals"] = N.astype(np.float32)
    return int(bad.sum())


def cull_hidden(m, depth=1.4):
    """Drop triangles whose three vertices all lie deeper than `depth` inside the envelope (internal split caps)."""
    P = m["positions"].astype(np.float64)
    e = envelope(P[:, 0], P[:, 1], P[:, 2])
    deep = e < -depth
    T = m["indices"]
    keep = ~(deep[T[:, 0]] & deep[T[:, 1]] & deep[T[:, 2]])
    T = T[keep]
    used = np.zeros(len(P), dtype=bool)
    used[T.ravel()] = True
    remap = -np.ones(len(P), dtype=np.int64)
    remap[used] = np.arange(used.sum())
    out = {k: v[used] for k, v in m.items() if k != "indices"}
    out["indices"] = remap[T].astype(np.uint32)
    return out


# ======================================================================== assembly
def localise(shape, frame):
    def f(x, y, z):
        return shape(*frame.to_local(x, y, z))
    return f


def build(draft=False, out=OUT, only=None):
    q = 1.9 if draft else 1.0
    parts = []   # dicts: name, f(world), lo, hi, h, frame, material, colour(world)|None, extras, parent

    ident = S.Frame(np.zeros(3))
    BIG_LO, BIG_HI = (-84, -36, -57), (84, 32, 57)

    parts += [
        dict(name="back_shell", f=part_back, lo=BIG_LO, hi=BIG_HI, h=1.0 * q, frame=ident, mat="shell_white_back",
             colour=port_colour, cull=True),
        dict(name="body_shell_white", f=part_plates, lo=BIG_LO, hi=BIG_HI, h=0.95 * q, frame=ident,
             mat="shell_white", cull=True),
        dict(name="body_core_black", f=part_core, lo=BIG_LO, hi=BIG_HI, h=0.9 * q, frame=ident,
             mat="core_black", cull=True),
    ]
    # touchpad: rear-edge hinge
    tp_o = world(0.0, float(top_H(0.0, 2.4)) - 1.8, 2.4)
    tp_frame = S.Frame(tp_o)
    parts.append(dict(name="touchpad", f=part_touchpad, lo=(-34, 17, -53), hi=(34, 29, -15), h=0.75 * q,
                      frame=tp_frame, mat="touchpad",
                      extras={"motion": {"type": "rotate", "axis": [1, 0, 0], "max_deg": 1.4,
                                         "field": "buttons.touchpad", "note": "rear-edge hinge; front edge drops ~0.8 mm"}}))
    for nm, sign in (("lightbar_left", -1), ("lightbar_right", 1)):
        c = world(sign * (padhw(18.0) + 2.15), float(top_H(sign * 31, 18.0)) - 1.6, 18.0)
        parts.append(dict(name=nm, f=lightbar(sign), lo=(sign * 33 - 4, 18, -51), hi=(sign * 33 + 4, 28, -20),
                          h=0.3 * q, frame=S.Frame(c), mat=nm, extras={"emissive": "lightbar [r,g,b]"}))
    # face buttons
    for nm, (cx, cz) in FACE.items():
        fr = surf_frame(cx, cz)
        f, col = face_button(nm)
        o = fr.o
        parts.append(dict(name=nm, f=localise(f, fr), lo=o - 6.5, hi=o + 6.5, h=0.27 * q, frame=fr, mat="face_button",
                          colour=localise_col(col, fr),
                          extras={"motion": {"type": "translate", "axis": [0, -1, 0], "mm": 1.0,
                                             "field": "buttons." + nm[4:]}}))
    # D-pad: all four arms share the rocker centre
    dfr = surf_frame(*DPAD_C, drop=DPAD_DROP)
    tilt_axis = {"dpad_up": [-1, 0, 0], "dpad_down": [1, 0, 0], "dpad_left": [0, 0, 1], "dpad_right": [0, 0, -1]}
    for nm in DPAD_DIRS:
        ax, az = DPAD_DIRS[nm]
        o = dfr.o + np.array([ax, 0, az]) * 7.4
        parts.append(dict(name=nm, f=localise(dpad_arm(nm), dfr), lo=o - 8, hi=o + 8, h=0.3 * q, frame=dfr,
                          mat="dpad", colour=localise_col(dpad_col(nm), dfr),
                          extras={"motion": {"type": "rocker", "axis": tilt_axis[nm], "max_deg": 4.0, "mm": 0.6,
                                             "field": "buttons." + nm,
                                             "note": "origin = rocker centre; rotate about axis + translate -Y"}}))
    # sticks
    for nm, (cx, cz) in STICKS.items():
        fr = surf_frame(cx, cz, drop=STICK_DROP)
        o = fr.o
        side = nm.split("_")[1]
        parts.append(dict(name=nm, f=localise(stick_shape, fr), lo=o + np.array([-14, 5, -14]),
                          hi=o + np.array([14, 20.5, 14]), h=0.45 * q, frame=fr, mat="stick_rubber",
                          extras={"motion": {"type": "stick", "tilt_x_axis": [0, 0, -1], "tilt_y_axis": [1, 0, 0],
                                             "max_deg": 20.0, "press_mm": 1.5,
                                             "fields": [f"{side}_x", f"{side}_y", "buttons." + ("l3" if side == "left" else "r3")],
                                             "note": "x>128 tilts toward +X, y>128 (stick pulled toward the player) toward +Z"}}))
    # PS / create / options / mute
    fr = surf_frame(*PS_C)
    parts.append(dict(name="btn_ps", f=localise(ps_button, fr), lo=fr.o - 6, hi=fr.o + 6, h=0.25 * q, frame=fr,
                      mat="ps_button", extras={"motion": {"type": "translate", "axis": [0, -1, 0], "mm": 0.8,
                                                          "field": "buttons.ps"}}))
    for nm, c, sg in (("btn_create", CREATE_C, -1), ("btn_options", OPTIONS_C, 1)):
        spin = -sg * np.degrees(PILL_TILT)
        fr = surf_frame(*c, spin_deg=spin)
        parts.append(dict(name=nm, f=localise(pill_button, fr), lo=fr.o - 6, hi=fr.o + 6, h=0.25 * q, frame=fr,
                          mat="small_button", extras={"motion": {"type": "translate", "axis": [0, -1, 0], "mm": 0.8,
                                                                 "field": "buttons." + nm[4:]}}))
    mfr = surf_frame(*MUTE_C)
    parts.append(dict(name="btn_mute", f=localise(mute_button, mfr), lo=mfr.o - 5, hi=mfr.o + 5, h=0.2 * q,
                      frame=mfr, mat="mute_button",
                      extras={"motion": {"type": "translate", "axis": [0, -1, 0], "mm": 0.6, "field": "buttons.mute"}}))
    parts.append(dict(name="mute_led", f=localise(mute_led_shape, mfr), lo=mfr.o - 4, hi=mfr.o + 4, h=0.12 * q,
                      frame=mfr, mat="mute_led", parent="btn_mute",
                      extras={"emissive": "mute_led: 0 off / 1 on / 2 pulse (orange)"}))
    for i, (lx, lz) in enumerate(LED_C):
        fr = surf_frame(lx, lz)
        parts.append(dict(name=f"player_led_{i}", f=localise(player_led_shape, fr), lo=fr.o - 2.5, hi=fr.o + 2.5,
                          h=0.12 * q, frame=fr, mat=f"player_led_{i}",
                          extras={"emissive": f"player_leds bit {i} (white)"}))
    # triggers + bumpers
    for side, sign in (("l", -1), ("r", 1)):
        xc = sign * TRIG_X
        hz, hh = TRIG_HINGE
        fr = S.Frame(world(xc, hh, hz))
        parts.append(dict(name=f"trigger_{side}2", f=trigger(sign), lo=(xc - 13, -20, -55), hi=(xc + 13, 9.5, -31),
                          h=0.8 * q, frame=fr, mat="trigger_black",
                          extras={"motion": {"type": "rotate", "axis": [-1, 0, 0], "max_deg": TRIG_MAX,
                                             "field": f"{side}2", "range": [0, 255],
                                             "note": "angle = -(value/255)*20 deg about local +X (tip moves toward +Z)"}}))
        bz, bh = L1_HINGE
        fr = S.Frame(world(xc, bh, bz))
        parts.append(dict(name=f"btn_{side}1", f=bumper(sign), lo=(xc - 13, 3, -55), hi=(xc + 13, 23, -36),
                          h=0.7 * q, frame=fr, mat="trigger_black",
                          extras={"motion": {"type": "rotate", "axis": [-1, 0, 0], "max_deg": 6.0,
                                             "field": f"buttons.{side}1", "note": "front-edge hinge; rear face drops ~1 mm"}}))

    # final resolution: mesh fine, then decimate to a per-part triangle budget (total ~135 k)
    budget = {"back_shell": (0.6, 32000), "body_shell_white": (0.5, 24000), "body_core_black": (0.5, 26000),
              "touchpad": (0.6, 4000), "lightbar": (0.3, 1200), "btn_triangle": (0.22, 2400),
              "btn_square": (0.22, 2400), "btn_circle": (0.22, 2400), "btn_cross": (0.22, 2400), "dpad": (0.2, 2600),
              "stick": (0.28, 6500), "btn_ps": (0.25, 1500), "btn_create": (0.25, 1200), "btn_options": (0.25, 1200),
              "btn_mute": (0.18, 1400), "mute_led": (0.12, 400), "player_led": (0.12, 200), "trigger": (0.45, 4000),
              "btn_l1": (0.38, 3200), "btn_r1": (0.38, 3200)}
    if not draft:
        for p in parts:
            for k, (h, tgt) in budget.items():
                if p["name"].startswith(k):
                    p["h"], p["target"] = h, tgt
                    break

    if only:
        parts = [p for p in parts if p["name"] in only or p.get("parent") in only]

    meshes = {}
    t0 = time.time()
    for p in parts:
        print(f"[{time.time() - t0:6.1f}s] {p['name']}  h={p['h']:.2f}")
        m = M.mesh(p["f"], p["lo"], p["hi"], p["h"], color_fn=p.get("colour"))
        if p.get("cull"):
            n0 = len(m["indices"])
            m = cull_hidden(m)
            print(f"    culled hidden interior: {n0} -> {len(m['indices'])} tris")
        if p.get("target") and not draft:
            m = decimate(m, p["f"], p["target"], p.get("colour"))
        nb = fix_normals(m, skin=bool(p.get("cull")))
        if nb:
            print(f"    normals: {nb} outlier vertices re-shaded from faces")
        # world -> local
        fr = p["frame"]
        m["positions"] = ((m["positions"].astype(np.float64) - fr.o) @ fr.R).astype(np.float32)
        m["normals"] = (m["normals"].astype(np.float64) @ fr.R).astype(np.float32)
        meshes[p["name"]] = m

    # ---------------------------------------------------------------- UVs + normal maps (review item 8)
    if "back_shell" in meshes:
        meshes["back_shell"] = split_grip_texture(meshes["back_shell"])
    for nm in ("stick_left", "stick_right"):
        if nm in meshes:
            add_stick_uv(meshes[nm])

    # empties
    empties = []
    for nm, sign in (("actuator_left", -1), ("actuator_right", 1)):
        empties.append(dict(name=nm, frame=S.Frame(world(sign * 60.0, 28.0, 78.0)),
                            extras={"emitter": f"rumble.{nm.split('_')[1]} (0-255)"}))
    tz = [1.1 + i * 3.515 for i in range(11)]
    ty = [float(top_H(0.0, zz)) for zz in tz]
    touch_map = {"x_mm": [-31.8, 31.8], "z_mm": [1.1, 36.25],
                 "surface_y_mm_by_z": [[round(a - ZC, 2), round(b - HC, 2)] for a, b in zip(tz, ty)],
                 "note": "touch x 0..1919 -> x_mm, y 0..1079 -> z_mm (model mm, rear->front); raycast onto the "
                         "touchpad mesh for the exact height"}
    for i in range(2):
        o = world(0.0, float(top_H(0.0, 19.0)) + 0.05, 19.0)
        empties.append(dict(name=f"touch_point_{i}", frame=S.Frame(o), parent="touchpad",
                            extras={"touch": f"touch[{i}]", "map": touch_map}))

    nodes = []
    for p in parts:
        nodes.append(dict(name=p["name"], frame=p["frame"], mesh=p["name"], mat=p["mat"], parent=p.get("parent"),
                          extras=p.get("extras")))
    for e in empties:
        if only and e.get("parent") and e["parent"] not in only:
            continue
        nodes.append(dict(name=e["name"], frame=e["frame"], mesh=None, parent=e.get("parent"), extras=e["extras"]))

    tris = sum(len(m["indices"]) for m in meshes.values())
    print(f"total triangles: {tris}   ({time.time() - t0:.1f}s)")
    write_glb(out, nodes, meshes)
    print("wrote", out, f"{os.path.getsize(out) / 1e6:.2f} MB")
    return tris


def _submesh(m, tri_sel):
    T = m["indices"].astype(np.int64)[tri_sel]
    used = np.zeros(len(m["positions"]), dtype=bool)
    used[T.ravel()] = True
    remap = -np.ones(len(used), dtype=np.int64)
    remap[used] = np.arange(used.sum())
    out = {k: v[used] for k, v in m.items() if k not in ("indices", "sub")}
    out["indices"] = remap[T].astype(np.uint32)
    return out


def split_grip_texture(m):
    """back_shell -> two primitives: grips (UV + tangents + the procedural glyph normal map) and the plain centre.
    The micro-pattern covers the grips' backs and sides below the seam (owner 06, crops grip_back_texture_l/r,
    grip_side_seam); the centre back with the label area is smooth (spin 1019)."""
    P = m["positions"].astype(np.float64)
    T = m["indices"].astype(np.int64)
    c = P[T].mean(1)
    grip = (np.abs(c[:, 0]) > 41.0) & (c[:, 2] + ZC > 14.0)
    plain = _submesh(m, ~grip)
    subs = [(plain, "shell_white_back")]
    for sign in (-1, 1):
        g = _submesh(m, grip & (np.sign(c[:, 0]) == sign))
        if len(g["indices"]) == 0:
            continue
        UV = TX.grip_uv(g["positions"].astype(np.float64), sign)
        period = 2 * np.pi * 15.0 / TX.GRIP_TILE_MM
        extra = {"colors": g["colors"]} if "colors" in g else None
        Pp, Nn, Tt, UV, extra = TX.split_wrap(g["positions"], g["normals"], g["indices"].astype(np.int64), UV, period,
                                              extra)
        g = {"positions": Pp, "normals": Nn, "indices": Tt.astype(np.uint32), "uv": UV.astype(np.float32)}
        if extra:
            g.update(extra)
        g["tangents"] = TX.tangents(Pp, Nn.astype(np.float64), Tt, UV)
        subs.append((g, "shell_white_back_grip"))
    return {"sub": subs, "positions": m["positions"], "indices": m["indices"]}


def add_stick_uv(m):
    UV = TX.stick_uv(m["positions"].astype(np.float64))
    P, N, T, UV, _ = TX.split_wrap(m["positions"], m["normals"], m["indices"].astype(np.int64), UV,
                                   float(TX.KNURL_PERIODS))
    m["positions"], m["normals"], m["indices"] = P, N, T.astype(np.uint32)
    m["uv"] = UV.astype(np.float32)
    m["tangents"] = TX.tangents(P, N.astype(np.float64), T, UV)


def localise_col(col, frame):
    def c(x, y, z):
        return col(*frame.to_local(x, y, z))
    return c


def dpad_col(name):
    ax, az = DPAD_DIRS[name]

    def col(lx, ly, lz):
        u = lx * ax + lz * az
        v = lx * (-az) + lz * ax
        c = np.tile(np.array([1.0, 1.0, 1.0]), (len(lx), 1))
        c[(_dpad_arrow(u, v) < 0.06) & (ly > DPAD_DROP)] = (0.45, 0.47, 0.5)
        return c
    return col


# ======================================================================== materials
def materials():
    def pbr(name, rgb, rough, metal=0.0, emissive=None, strength=None, alpha=None, extras=None):
        m = {"name": name, "pbrMetallicRoughness": {"baseColorFactor": list(rgb) + [1.0 if alpha is None else alpha],
                                                     "metallicFactor": metal, "roughnessFactor": rough}}
        if emissive is not None:
            m["emissiveFactor"] = list(emissive)
            if strength and max(emissive) > 0:
                m["extensions"] = {"KHR_materials_emissive_strength": {"emissiveStrength": strength}}
        if alpha is not None and alpha < 1:
            m["alphaMode"] = "BLEND"
        if extras:
            m["extras"] = extras
        return m
    mats = [
        pbr("shell_white", (0.80, 0.81, 0.83), 0.55, extras={"finish": "matte, faint sheen"}),
        pbr("shell_white_back", (0.80, 0.81, 0.83), 0.6, extras={"finish": "matte, smooth centre back"}),
        pbr("shell_white_back_grip", (0.80, 0.81, 0.83), 0.62,
            extras={"finish": "matte; procedural raised glyph micro-pattern (normal map, 10 mm tile)"}),
        pbr("core_black", (0.020, 0.023, 0.030), 0.38, extras={"finish": "satin, faint navy tint (crops grille_ps_mute_mic, sticks_profile)"}),
        pbr("touchpad", (0.84, 0.85, 0.86), 0.8, extras={"finish": "fine matte"}),
        pbr("face_button", (0.72, 0.74, 0.78), 0.07, extras={"finish": "glossy, slightly translucent; engraved symbols"}),
        pbr("dpad", (0.74, 0.76, 0.80), 0.08, extras={"finish": "glossy clear"}),
        pbr("small_button", (0.78, 0.79, 0.82), 0.12),
        pbr("ps_button", (0.02, 0.02, 0.025), 0.12, extras={"finish": "glossy black, plain disc (no logo)"}),
        pbr("mute_button", (0.06, 0.06, 0.07), 0.2),
        pbr("stick_rubber", (0.034, 0.035, 0.040), 0.78, extras={"finish": "soft rubber, knurled rim + dish"}),
        pbr("trigger_black", (0.025, 0.025, 0.028), 0.32,
            extras={"finish": "glossy scoop, matte upper face (crops triggers_l/r_back)"}),
        # crop touchpad_lightbar_f1001: saturated blue glow in a thin frosted strip (not a white glossy bar)
        pbr("lightbar_left", (0.30, 0.36, 0.62), 0.45, emissive=(0.06, 0.18, 1.0), strength=1.0),
        pbr("lightbar_right", (0.30, 0.36, 0.62), 0.45, emissive=(0.06, 0.18, 1.0), strength=1.0),
        pbr("mute_led", (0.10, 0.09, 0.085), 0.3, emissive=(0.0, 0.0, 0.0), strength=3.0,
            extras={"emissive_on": [1.0, 0.42, 0.08], "emissive_strength": 3.0}),
    ] + [pbr(f"player_led_{i}", (0.10, 0.10, 0.11), 0.3, emissive=(1.0, 1.0, 1.0) if i == 2 else (0, 0, 0),
             strength=3.0, extras={"emissive_on": [1.0, 1.0, 1.0], "emissive_strength": 3.0}) for i in range(5)]
    for m in mats:
        if m["name"] == "shell_white_back_grip":
            m["normalTexture"] = {"index": 0, "scale": 1.0}
        if m["name"] == "stick_rubber":
            m["normalTexture"] = {"index": 1, "scale": 1.0}
    return mats


def textures_json():
    """(images bytes, samplers, textures): 0 = grip glyph micro-pattern (repeat), 1 = stick knurl (u repeat, v clamp)."""
    imgs = [("grip_glyph_normal", TX.grip_normal_png()), ("stick_knurl_normal", TX.knurl_normal_png())]
    samplers = [{"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497},
                {"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 33071}]
    textures = [{"sampler": 0, "source": 0, "name": "grip_glyph_normal"},
                {"sampler": 1, "source": 1, "name": "stick_knurl_normal"}]
    return imgs, samplers, textures


# ======================================================================== GLB writer
def write_glb(path, nodes, meshes):
    mats = materials()
    mat_idx = {m["name"]: i for i, m in enumerate(mats)}
    blob = bytearray()
    views, accs = [], []

    def add(arr, target, ctype, typ, minmax=False):
        nonlocal blob
        while len(blob) % 4:
            blob.append(0)
        off = len(blob)
        b = arr.tobytes()
        blob += b
        views.append({"buffer": 0, "byteOffset": off, "byteLength": len(b), "target": target})
        a = {"bufferView": len(views) - 1, "componentType": ctype, "count": int(arr.shape[0]), "type": typ}
        if minmax:
            a["min"] = arr.min(axis=0).astype(float).tolist()
            a["max"] = arr.max(axis=0).astype(float).tolist()
        accs.append(a)
        return len(accs) - 1

    gl_meshes = []
    mesh_idx = {}
    for n in nodes:
        if n["mesh"] is None:
            continue
        m = meshes[n["mesh"]]
        prims = []
        for sm, matname in (m["sub"] if "sub" in m else [(m, n["mat"])]):
            P = (sm["positions"] / 1000.0).astype(np.float32)
            N = sm["normals"].astype(np.float32)
            N /= np.linalg.norm(N, axis=1, keepdims=True) + 1e-12
            I = sm["indices"].astype(np.uint32).reshape(-1)
            attrs = {"POSITION": add(P, 34962, 5126, "VEC3", True), "NORMAL": add(N, 34962, 5126, "VEC3")}
            if "tangents" in sm:
                attrs["TANGENT"] = add(sm["tangents"].astype(np.float32), 34962, 5126, "VEC4")
            if "uv" in sm:
                attrs["TEXCOORD_0"] = add(sm["uv"].astype(np.float32), 34962, 5126, "VEC2")
            if "colors" in sm:
                attrs["COLOR_0"] = add(sm["colors"].astype(np.float32), 34962, 5126, "VEC3")
            ind = add(I, 34963, 5125, "SCALAR")
            prims.append({"attributes": attrs, "indices": ind, "material": mat_idx[matname]})
        mesh_idx[n["name"]] = len(gl_meshes)
        gl_meshes.append({"name": n["name"], "primitives": prims})

    name_idx = {n["name"]: i + 1 for i, n in enumerate(nodes)}
    gl_nodes = [{"name": "dualsense", "children": [],
                 "extras": {"motion": {"type": "root", "note": "optional live tilt (accel) + idle float"},
                            "units": "metres", "axes": "+Y up (face), -Z forward (trigger edge), +X right",
                            "source": "tools/model3d/build_model.py"}}]
    frames = {n["name"]: n["frame"] for n in nodes}
    for n in nodes:
        fr = n["frame"]
        if n.get("parent"):
            pf = frames[n["parent"]]
            o = (fr.o - pf.o) @ pf.R
            R = pf.R.T @ fr.R
            rel = S.Frame(o, R)
        else:
            rel = fr
        g = {"name": n["name"], "translation": (rel.o / 1000.0).tolist()}
        q = rel.quat()
        if abs(q[3]) < 0.999999:
            g["rotation"] = q.tolist()
        if n["mesh"] is not None:
            g["mesh"] = mesh_idx[n["name"]]
        if n.get("extras"):
            g["extras"] = n["extras"]
        gl_nodes.append(g)
    for n in nodes:
        idx = name_idx[n["name"]]
        if n.get("parent"):
            par = gl_nodes[name_idx[n["parent"]]]
            par.setdefault("children", []).append(idx)
        else:
            gl_nodes[0]["children"].append(idx)

    imgs, samplers, textures = textures_json()
    images = []
    for nm, png in imgs:
        while len(blob) % 4:
            blob.append(0)
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(png)})
        blob += png
        images.append({"name": nm, "bufferView": len(views) - 1, "mimeType": "image/png"})
    gltf = {"asset": {"version": "2.0", "generator": "dualsense-health tools/model3d (SDF)"},
            "images": images, "samplers": samplers, "textures": textures,
            "extensionsUsed": ["KHR_materials_emissive_strength"],
            "scene": 0, "scenes": [{"name": "dualsense", "nodes": [0]}], "nodes": gl_nodes, "meshes": gl_meshes,
            "materials": mats, "accessors": accs, "bufferViews": views,
            "buffers": [{"byteLength": len(blob)}]}
    while len(blob) % 4:
        blob.append(0)
    gltf["buffers"][0]["byteLength"] = len(blob)
    js = json.dumps(gltf, separators=(",", ":")).encode()
    js += b" " * ((4 - len(js) % 4) % 4)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(blob)))
        fh.write(struct.pack("<II", len(js), 0x4E4F534A))
        fh.write(js)
        fh.write(struct.pack("<II", len(blob), 0x004E4942))
        fh.write(bytes(blob))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--draft", action="store_true")
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--only", nargs="*")
    a = ap.parse_args()
    build(draft=a.draft, out=a.out, only=a.only)
