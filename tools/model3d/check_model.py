#!/usr/bin/env python3
"""Verify the exported GLB: names, pivots (pose every moving part programmatically), triangle count, bbox,
interference with the shell, and render a check sheet.

    uv run --with numpy --with pillow python tools/model3d/check_model.py [path.glb] [--out DIR] [--no-render]
"""

from __future__ import annotations

import argparse
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_model as B  # noqa: E402
import glbview as G  # noqa: E402

REQUIRED = (["dualsense", "body_shell_white", "body_core_black", "back_shell", "touchpad", "touch_point_0",
             "touch_point_1", "lightbar_left", "lightbar_right", "mute_led", "actuator_left", "actuator_right",
             "btn_ps", "btn_create", "btn_options", "btn_mute", "btn_l1", "btn_r1", "trigger_l2", "trigger_r2",
             "stick_left", "stick_right"] + [f"btn_{n}" for n in ("cross", "circle", "square", "triangle")]
            + [f"dpad_{n}" for n in ("up", "down", "left", "right")] + [f"player_led_{i}" for i in range(5)])


def node_verts(g, name, pose=None):
    fr = g.world_frames(pose)
    i = g.node_index(name)
    n = g.nodes[i]
    prim = g.json["meshes"][n["mesh"]]["primitives"][0]
    P = g.accessor(prim["attributes"]["POSITION"]).astype(np.float64)
    R, t = fr[i]
    return (P @ R.T + t) * 1000.0


def pose_for(g, name, amount=1.0, which=None):
    """Max motion for a node from its extras.motion; returns {name: (R, t_m)} in node-local space."""
    m = g.nodes[g.node_index(name)]["extras"]["motion"]
    if m["type"] == "translate":
        return {name: (np.eye(3), np.array(m["axis"]) * m["mm"] * amount / 1000)}
    if m["type"] == "rotate":
        return {name: (G.axis_angle(m["axis"], m["max_deg"] * amount), np.zeros(3))}
    if m["type"] == "rocker":
        return {name: (G.axis_angle(m["axis"], m["max_deg"] * amount), np.array([0, -m["mm"] * amount / 1000, 0]))}
    if m["type"] == "stick":
        if which == "press":
            return {name: (np.eye(3), np.array([0, -m["press_mm"] / 1000, 0]))}
        ax = m["tilt_x_axis"] if which == "x" else m["tilt_y_axis"]
        return {name: (G.axis_angle(ax, m["max_deg"] * amount), np.zeros(3))}
    raise ValueError(m)


def env_at(P):
    """Envelope SDF (shell minus cavities) at world-mm points."""
    return B.envelope(P[:, 0], P[:, 1], P[:, 2])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("glb", nargs="?", default=B.OUT)
    ap.add_argument("--out", default=os.path.expanduser("<local media folder>/dualsense3d"))
    ap.add_argument("--no-render", action="store_true")
    ap.add_argument("--px", type=int, default=900)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    g = G.GLB(a.glb)
    rep = {"file": a.glb, "bytes": os.path.getsize(a.glb)}

    # ---------------------------------------------------------------- names / hierarchy / pivots
    missing = [n for n in REQUIRED if n not in g.names]
    rep["missing_nodes"] = missing
    fr = g.world_frames()
    piv = {}
    for i, n in enumerate(g.nodes):
        R, t = fr[i]
        par = [p.get("name") for p in g.nodes if i in p.get("children", [])]
        piv[n["name"]] = {"pivot_mm": np.round(t * 1000, 2).tolist(), "parent": par[0] if par else None,
                          "mesh": "mesh" in n}
    rep["nodes"] = piv
    V, N, T, C, Rg, E = g.scene()
    rep["triangles"] = int(len(T))
    rep["vertices"] = int(len(V))
    lo, hi = V.min(0), V.max(0)
    rep["bbox_mm"] = {"min": np.round(lo, 2).tolist(), "max": np.round(hi, 2).tolist(),
                      "size_xyz": np.round(hi - lo, 2).tolist(), "centre": np.round((hi + lo) / 2, 2).tolist()}
    print(f"nodes {len(g.nodes)}  missing {missing}  tris {len(T)}  verts {len(V)}")
    print("bbox size (x W, y H, z D) mm:", rep["bbox_mm"]["size_xyz"], " centre", rep["bbox_mm"]["centre"])

    # ---------------------------------------------------------------- pose tests
    tests = []

    def disp(name, pose, which=None):
        P0 = node_verts(g, name)
        P1 = node_verts(g, name, pose)
        d = P1 - P0
        e0 = env_at(P0)
        e1 = env_at(P1)
        newpen = (e1 < -0.3) & (e0 >= -0.3)
        return d, P0, P1, float(-e1[newpen].min()) if newpen.any() else 0.0, int(newpen.sum())

    for nm in [n for n in g.names if n and n.startswith(("btn_", "dpad_", "trigger_", "stick_", "touchpad"))]:
        m = g.nodes[g.node_index(nm)].get("extras", {}).get("motion")
        if not m:
            continue
        for which in (["x", "y", "press"] if m["type"] == "stick" else [None]):
            pose = pose_for(g, nm, 1.0, which)
            d, P0, P1, pen, npen = disp(nm, pose, which)
            dn = np.linalg.norm(d, axis=1)
            # characteristic point: the vertex that moves most
            k = int(np.argmax(dn))
            res = {"node": nm, "motion": which or m["type"], "max_move_mm": round(float(dn.max()), 2),
                   "min_move_mm": round(float(dn.min()), 3), "dir_of_max": np.round(d[k] / (dn[k] + 1e-9), 2).tolist(),
                   "new_penetration_mm": round(pen, 2), "penetrating_verts": npen}
            ok = True
            if m["type"] == "translate":
                ok = abs(dn.max() - m["mm"]) < 0.05 and d[k][1] < -0.9 * m["mm"]
            elif nm.startswith("trigger"):
                tip = int(np.argmin(P0[:, 1]))          # lowest point = trigger tip
                res["tip_move_mm"] = np.round(d[tip], 2).tolist()
                ok = d[tip][2] > 5 and dn.min() < 0.6       # tip goes toward the player, hinge region ~fixed
            elif nm.startswith("stick"):
                top = int(np.argmax(P0[:, 1]))
                res["cap_top_move_mm"] = np.round(d[top], 2).tolist()
                if which == "x":
                    ok = d[top][0] > 4
                elif which == "y":
                    ok = d[top][2] > 4
                else:
                    ok = abs(d[top][1] + 1.5) < 0.05
                # pivot = centre of the stick's dome sphere (r 13 mm): local dome vertices must sit at |p| = 13
                prim = g.json["meshes"][g.nodes[g.node_index(nm)]["mesh"]]["primitives"][0]
                L = g.accessor(prim["attributes"]["POSITION"]).astype(np.float64) * 1000
                dome = L[(L[:, 1] > 6.6) & (L[:, 1] < 10.5) & (np.hypot(L[:, 0], L[:, 2]) > 4.5)]
                rr = np.linalg.norm(dome, axis=1)
                res["dome_radius_about_pivot"] = [round(float(rr.mean()), 3), round(float(rr.std()), 3)]
                ok = ok and abs(rr.mean() - 13.0) < 0.15 and rr.std() < 0.1
            elif nm.startswith("dpad"):
                ok = d[k][1] < 0
            elif nm in ("btn_l1", "btn_r1"):
                ok = d[k][1] < 0 and 0.5 < dn.max() < 2.5
            elif nm == "touchpad":
                ok = d[k][1] < 0 and 0.5 < dn.max() < 1.2 and P0[k][2] > -25
            res["ok"] = bool(ok)
            tests.append(res)
            print(f"  {'OK ' if ok else 'BAD'} {nm:14s} {res['motion']:8s} max {res['max_move_mm']:6.2f} mm  dir "
                  f"{res['dir_of_max']}  new penetration {res['new_penetration_mm']} mm ({npen} v)"
                  + (f"  tip {res.get('tip_move_mm')}" if 'tip_move_mm' in res else "")
                  + (f"  cap {res.get('cap_top_move_mm')}" if 'cap_top_move_mm' in res else ""))
    rep["pose_tests"] = tests
    with open(os.path.join(a.out, "check_report.json"), "w") as fh:
        json.dump(rep, fh, indent=1)
    if a.no_render:
        return

    # ---------------------------------------------------------------- renders
    from PIL import Image, ImageDraw
    px = a.px
    shots = []

    def shot(name, view, pose=None, width=180, center=(0, 0, 0), aspect=0.75, label=None, hide=()):
        sc = g.scene(pose, hide=hide)
        vd, up = G.VIEWS[view] if isinstance(view, str) else view
        img = G.render(sc, vd, up, center=center, width_mm=width, px=px, aspect=aspect)
        im = Image.fromarray(img)
        im.save(os.path.join(a.out, f"view_{name}.png"))
        shots.append((label or name, im))
        print("  rendered", name)

    shot("front", "front", aspect=0.72)
    shot("back", "back", aspect=0.72)
    shot("side_right", "side_right", width=130, aspect=0.95)
    shot("side_left", "side_left", width=130, aspect=0.95)
    shot("rear_triggers", "rear", width=180, aspect=0.5, label="rear (trigger edge)")
    shot("three_quarter", "three_quarter", width=190, aspect=0.72)
    full = {}
    for nm in ("trigger_l2",):
        full.update(pose_for(g, nm, 1.0))
    shot("triggers_side_L2_pressed", "side_left", pose=full, width=60, center=(-50, 10, -40), aspect=1.0,
         label="L2 100% (left side)")
    shot("triggers_side_R2_rest", "side_right", width=60, center=(50, 10, -40), aspect=1.0, label="R2 rest (right)")
    pz = {}
    pz.update(pose_for(g, "stick_left", 1.0, "x"))
    pz.update(pose_for(g, "stick_right", 1.0, "y"))
    pz.update(pose_for(g, "btn_cross", 1.0))
    pz.update(pose_for(g, "dpad_up", 1.0))
    shot("poses_3q", ((-0.45, -0.8, 0.4), (0, 0.4, -1)), pose=pz, width=120, center=(0, 20, 0), aspect=0.72,
         label="L stick +X, R stick +Y, ✕ + D-pad up pressed")
    shot("macro_face_buttons", ((-0.25, -0.9, 0.35), (0, 0.35, -1)), width=40, center=(49.45, 26, -22.3),
         aspect=1.0, label="face buttons")
    shot("macro_sticks", ((-0.3, -0.75, 0.6), (0, 0.6, -1)), width=40, center=(25.45, 24, -0.6), aspect=1.0,
         label="right stick")
    shot("macro_dpad", ((0.25, -0.9, 0.35), (0, 0.35, -1)), width=40, center=(-49.5, 26, -22.3), aspect=1.0,
         label="D-pad")
    shot("macro_centre", "front", width=70, center=(0, 25, -5), aspect=0.75, label="touchpad / PS / mute / grille")

    # contact sheet
    cols = 3
    tw = 600
    tiles = []
    for lab, im in shots:
        im2 = im.resize((tw, int(im.height * tw / im.width)))
        tiles.append((lab, im2))
    rows = [tiles[i:i + cols] for i in range(0, len(tiles), cols)]
    H = sum(max(t[1].height for t in r) + 28 for r in rows)
    sheet = Image.new("RGB", (cols * tw, H), (24, 24, 28))
    y = 0
    dr = ImageDraw.Draw(sheet)
    for r in rows:
        h = max(t[1].height for t in r)
        for c, (lab, im) in enumerate(r):
            sheet.paste(im, (c * tw, y + 28))
            dr.text((c * tw + 8, y + 8), lab, fill=(230, 230, 230))
        y += h + 28
    p = os.path.join(a.out, "check_sheet.png")
    sheet.save(p)
    print("sheet", p)


if __name__ == "__main__":
    main()
