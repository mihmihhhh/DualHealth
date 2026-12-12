"""Measure how far the face buttons and D-pad keys stand above the surrounding shell (session 9, PROGRESS / §32.6).

    $B -b ~/side-projects/dualsense-3d-src/work/dualsense_blender_v3.blend --factory-startup --python-exit-code 1 \
        -P tools/model3d/blender/measure_protrusion.py -- OUT.json 2>&1 | grep @@M

Per node, in its frame (+Z = press axis, origin = pivot), 36 plan directions from the part's plan centre; along each,
the FIRST surface hit looking down the press axis every 0.05 mm (what a top-down viewer sees). Per direction:
  r_out       last sample on the part before the gap (a drop > 0.8 mm = the gap: the D-pad's flange shows there)
  shell       shell TOP height 0.4-1.6 mm past the part (samples < 40 deg off the axis = not a well wall), fitted by a
              line and extrapolated back to r_out (the face is sloped up to 0.3 mm/mm here)
  top_edge    part height at the last sample whose normal is still within 20 deg (+ shell slope) of the axis
  protrusion  top_edge - shell             (the visible side wall + edge roll: what catches the gloss)
  edge_r      rounded-edge size: horizontal run from 20 to 70 deg / 0.6 (circle-equivalent radius)
Summary: face buttons = median over all 36 directions; D-pad keys = median over the outer +-60 deg (the key's free
end; the inner tip dips into the cross centre) and over +-110 deg (outer end + sides).
"""

from __future__ import annotations

import json
import math
import sys

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

SHELL = ("body_core_black", "body_shell_white", "back_shell")
FACE = ["btn_cross", "btn_circle", "btn_square", "btn_triangle"]
DPAD_OUT_DEG = {"dpad_up": 90, "dpad_down": 270, "dpad_left": 180, "dpad_right": 0}   # Blender +Y = up arm


def main():
    out = sys.argv[sys.argv.index("--") + 1] if "--" in sys.argv else None
    objs = [o for o in bpy.data.objects if o.type == "MESH" and not o.name.endswith("_glow") and "_arm" not in o.name
            and "label" not in o.name]
    trees = {o.name: BVHTree.FromPolygons([o.matrix_world @ v.co for v in o.data.vertices],
                                          [list(p.vertices) for p in o.data.polygons]) for o in objs}

    def first_hit(p, d):
        best = None
        for n, t in trees.items():
            h = t.ray_cast(p, d, 0.05)
            if h[0] is not None and (best is None or h[3] < best[1]):
                best = (n, h[3], h[0], h[1])
        return best

    res = {}
    for n in FACE + list(DPAD_OUT_DEG):
        ob = bpy.data.objects[n]
        M = ob.matrix_world
        ax = (M.to_3x3() @ Vector((0, 0, 1))).normalized()
        o = M.translation.copy()
        P = np.array([(M @ v.co)[:] for v in ob.data.vertices])
        c = Vector(P.mean(0).tolist())
        c = c - ax * (c - o).dot(ax)
        e1 = Vector((1, 0, 0))
        e1 = (e1 - ax * e1.dot(ax)).normalized()
        e2 = ax.cross(e1)
        rows = []
        for k in range(36):
            a = 2 * math.pi * k / 36
            d = e1 * math.cos(a) + e2 * math.sin(a)
            S = []
            for s in np.arange(0, 16.0, 0.05):
                h = first_hit(c + d * (s / 1000) + ax * 0.02, -ax)
                if h is None:
                    S.append((s, None, None, None))
                    continue
                S.append((s, h[0], (h[2] - o).dot(ax) * 1000,
                          math.degrees(math.acos(max(-1.0, min(1.0, h[3].dot(ax)))))))
            run = []
            for r in S:
                if r[1] == n and not (run and r[2] < run[-1][2] - 0.8):
                    run.append(r)
                elif run:
                    break
            if not run:
                continue
            r_out = run[-1][0]
            sh_all = [r for r in S if r[0] > r_out and r[1] in SHELL]
            sh = [r for r in sh_all if r_out + 0.4 <= r[0] <= r_out + 1.6 and r[3] is not None and r[3] < 40]
            if len(sh) < 6:
                continue
            A = np.array([(r[0], r[2]) for r in sh])
            m_, b_ = np.linalg.lstsq(np.c_[A[:, 0], np.ones(len(A))], A[:, 1], rcond=None)[0]
            shell_h = float(m_ * r_out + b_)
            slope = math.degrees(math.atan(-m_))
            flat = [r for r in run if r[3] is not None and r[3] < 20 + abs(slope)]
            top_edge = flat[-1][2] if flat else run[-1][2]

            a20, a70 = (next((r for r in run if r[3] is not None and r[3] >= deg and r[0] > run[0][0] + 1.0), None)
                        for deg in (20, 70))
            rows.append(dict(deg=k * 10, r_out=round(r_out, 2), shell=round(shell_h, 3), top_edge=round(top_edge, 3),
                             prot=round(top_edge - shell_h, 3),
                             edge_r=None if not (a20 and a70) else round((a70[0] - a20[0]) / 0.6, 2)))
        er = [r["edge_r"] for r in rows if r["edge_r"] is not None]
        rec = dict(n_dirs=len(rows), edge_r_median=round(float(np.median(er)), 2) if er else None, rows=rows)
        pr = np.array([r["prot"] for r in rows])
        rec.update(prot_median=round(float(np.median(pr)), 3), prot_min=round(float(pr.min()), 3),
                   prot_max=round(float(pr.max()), 3))
        if n in DPAD_OUT_DEG:
            dd = {r["deg"]: abs((r["deg"] - DPAD_OUT_DEG[n] + 180) % 360 - 180) for r in rows}
            rec["prot_outer60_median"] = round(float(np.median([r["prot"] for r in rows if dd[r["deg"]] <= 60])), 3)
            rec["prot_outer110_median"] = round(float(np.median([r["prot"] for r in rows if dd[r["deg"]] <= 110])), 3)
        res[n] = rec
        print("@@M", n, json.dumps({k: v for k, v in rec.items() if k != "rows"}))
    f = [r["prot"] for n in FACE for r in res[n]["rows"]]
    d60 = [res[n]["prot_outer60_median"] for n in DPAD_OUT_DEG]
    d110 = [r["prot"] for n, o_ in DPAD_OUT_DEG.items() for r in res[n]["rows"]
            if abs((r["deg"] - o_ + 180) % 360 - 180) <= 110]
    res["summary"] = {"face_median_mm": round(float(np.median(f)), 3),
                      "dpad_outer60_mean_of_keys_mm": round(float(np.mean(d60)), 3),
                      "dpad_outer60_max_key_mm": round(float(np.max(d60)), 3),
                      "dpad_outer110_median_mm": round(float(np.median(d110)), 3)}
    print("@@M summary", json.dumps(res["summary"]))
    if out:
        with open(out, "w") as fh:
            json.dump(res, fh, indent=1)


main()
