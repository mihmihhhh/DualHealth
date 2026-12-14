#!/usr/bin/env python3
"""Verify a Blender-built DualSense GLB against the viewer contract (adapted from tools/model3d/check_model.py).

    uv run --with numpy python tools/model3d/blender/check_blender_glb.py [GLB] [--out DIR] [--penetration]
    (--penetration needs: --with trimesh --with rtree --with scipy)

Differences to check_model.py (which is tied to the SDF build):
  * no SDF envelope: interference is tested against the static shell meshes (trimesh signed distance; optional)
  * multi-primitive nodes (Blender writes one primitive per material) are concatenated
  * the stick test checks the pivot against a sphere fit of the stick's lowest vertices instead of the SDF dome r 13
  * contract checks: every REQUIRED node, pivots vs contract_sdf_v0.json (warn > 6 mm), extras.motion present and
    identical in schema, every light node has its OWN emissive material, gloss nodes have KHR_materials_clearcoat,
    bbox vs 160 x 66 x 106 mm, triangles within 50-150 k, node scale == 1 (glbview ignores node scale)
Writes check_report.json to --out (default <local media folder>/dualsense3d/blender/). Exit code 1 on any failure.
Runs fine on the SDF GLB too (self-test: python check_blender_glb.py src/.../dualsense.glb).
"""

from __future__ import annotations

import argparse
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))
import common as C  # noqa: E402
import glbview as G  # noqa: E402


def _schema(v):
    """key structure of an extras value (dict keys recursively; lists/scalars -> type name)."""
    if isinstance(v, dict):
        return {k: _schema(x) for k, x in v.items()}
    return type(v).__name__


def extras_match(nm, got, want):
    """exact match, except two documented, schema-preserving differences of the Blender GLB:
    - root `dualsense`: contract keys (motion/units/axes) equal; `source` may differ and a CC-BY `credit` is added
    - touch_point_*: same keys/types; map values re-measured on the Blender pad (export.py touch_map.json)"""
    if got == want:
        return True
    if not isinstance(got, dict):
        return False
    if C.EXTRA_KEYS.get(nm) and {k: v for k, v in got.items() if k not in C.EXTRA_KEYS[nm]} == want:
        return True                                   # v2 additions (zones / uv / fade / glow) on top of the contract
    if nm == "dualsense":
        return all(got.get(k) == v for k, v in want.items() if k != "source") and "credit" in got
    if nm.startswith("touch_point"):
        return got.get("touch") == want.get("touch") and _schema(got) == _schema(want)
    return False


def node_local_verts(g, i):
    n = g.nodes[i]
    P = [g.accessor(p["attributes"]["POSITION"]).astype(np.float64) for p in g.json["meshes"][n["mesh"]]["primitives"]]
    return np.concatenate(P)


def node_verts(g, name, pose=None):
    fr = g.world_frames(pose)
    i = g.node_index(name)
    R, t = fr[i]
    return (node_local_verts(g, i) @ R.T + t) * 1000.0


def pose_for(g, name, amount=1.0, which=None):
    """same semantics as check_model.pose_for (reads extras.motion)."""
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


def shell_sdf(g, names=("body_shell_white", "body_core_black", "back_shell")):
    """-> f(points mm) = signed distance to the union of the static shells (+ outside), or None if trimesh missing."""
    try:
        import trimesh
    except ImportError:
        return None
    meshes = []
    fr = g.world_frames()
    for nm in names:
        if nm not in g.names:
            continue
        i = g.node_index(nm)
        R, t = fr[i]
        for p in g.json["meshes"][g.nodes[i]["mesh"]]["primitives"]:
            V = (g.accessor(p["attributes"]["POSITION"]).astype(np.float64) @ R.T + t) * 1000
            F = g.accessor(p["indices"]).reshape(-1, 3)
            meshes.append(trimesh.Trimesh(V, F, process=False))
    if not meshes:
        return None
    m = trimesh.util.concatenate(meshes)

    def f(P):
        return -trimesh.proximity.signed_distance(m, P)     # trimesh: + inside -> flip to SDF convention
    return f


def arm_tests(g, fails, warns, env=None):
    """trigger_*_arm: rotate by the per-zone angles; the lever tip (farthest vertex from the gear axis) must reach
    the trigger contact point at zone 0 and stay at the parked point at zone 9; the rig's linear map must stay
    within 0.5 deg of the exact table."""
    out = []
    for arm, trig in C.ARM_NODES.items():
        if arm not in g.names:
            warns.append(f"{arm} missing (optional node)")
            continue
        n = g.nodes[g.node_index(arm)]
        ex = n.get("extras", {})
        m, mech = ex.get("motion", {}), ex.get("mechanism", {})
        res = {"node": arm, "motion": "zones"}
        ok = ex.get("visible_default") is False and m.get("type") == "rotate" and m.get("range") == [9, 0] \
            and m.get("field") in ("l2_zone", "r2_zone") and len(m.get("zones_deg", [])) == 10
        if ok:
            Lv = node_local_verts(g, g.node_index(arm)) * 1000
            k = int(np.argmax(np.linalg.norm(Lv[:, 1:], axis=1)))     # lever pad: farthest from the axis (y-z)
            fr = g.world_frames()
            R0, t0 = fr[g.node_index(arm)]
            tips = []
            for z in (9, 0):
                pose = {arm: (G.axis_angle(m["axis"], m["max_deg"] * (9 - z) / 9), np.zeros(3))}
                tips.append(node_verts(g, arm, pose)[k])
            gap = float(mech.get("arm_len_mm", 7.5)) - float(np.linalg.norm(Lv[k, 1:]))
            # in the arm's plane (y-z): the pad is 3.4 mm wide along the gear axis (x)
            d9 = float(np.linalg.norm((tips[0] - np.array(mech["tip_parked_gl_mm"]))[1:]))
            d0 = float(np.linalg.norm((tips[1] - np.array(mech["tip_zone0_gl_mm"]))[1:]))
            lin = max(abs(m["max_deg"] * (9 - z) / 9 - a) for z, a in enumerate(m["zones_deg"]))
            res.update({"tip_to_parked_mm": round(d9, 3), "tip_to_zone0_contact_mm": round(d0, 3),
                        "tip_gap_mm": round(gap, 3), "linear_vs_table_deg": round(lin, 3),
                        "max_move_mm": round(float(np.linalg.norm(tips[1] - tips[0])), 2),
                        "zone0_deg": m["max_deg"]})
            ok = d9 < gap + 0.6 and d0 < gap + 0.6 and lin < 0.5 and res["max_move_mm"] > 3.0
            if env is not None:
                P1 = node_verts(g, arm, {arm: (G.axis_angle(m["axis"], m["max_deg"]), np.zeros(3))})
                e = env(P1)
                res["outside_shell_verts_zone0"] = int((e > 0.3).sum())
        res["ok"] = bool(ok)
        if not ok:
            fails.append(f"pose test {arm} zones")
        print(f"  {'OK ' if ok else 'BAD'} {arm:14s} zones     " + ", ".join(f"{k} {v}" for k, v in res.items()
                                                                        if k not in ('node', 'motion', 'ok')))
        out.append(res)
    return out


def trigger_crossings(g, fails, rep, n_angles=10):
    """v6 (§32.11): the trigger may swing INTO the body only through the bay's slot. At n_angles across the full
    travel, the (closed) trigger mesh must cross none of the static shells (back_shell, body_shell_white,
    body_core_black incl. liners / pocket): any crossing point is a FAILURE (the slot is a hole, so a point on a
    shell face is by definition outside the opening). Crossings = edges of one mesh through the other's triangles."""
    try:
        import trimesh
    except ImportError:
        return
    fr = g.world_frames()

    def mesh_of(name, pose=None):
        f = g.world_frames(pose) if pose else fr
        i = g.node_index(name)
        R, t = f[i]
        ms = []
        for p in g.json["meshes"][g.nodes[i]["mesh"]]["primitives"]:
            V = (g.accessor(p["attributes"]["POSITION"]).astype(np.float64) @ R.T + t) * 1000
            ms.append(trimesh.Trimesh(V, g.accessor(p["indices"]).reshape(-1, 3), process=False))
        return trimesh.util.concatenate(ms)

    def seg_hits(mesh, A, B):
        d = B - A
        L = np.linalg.norm(d, axis=1)
        ok = L > 1e-9
        A, d, L = A[ok], d[ok] / L[ok, None], L[ok]
        if not len(A):
            return 0
        loc, ri, _ = mesh.ray.intersects_location(A, d, multiple_hits=True)
        if not len(loc):
            return 0
        s_ = np.einsum("ij,ij->i", loc - A[ri], d[ri])
        return int(((s_ > 1e-6) & (s_ < L[ri] - 1e-6)).sum())

    shells = {nm: mesh_of(nm) for nm in ("back_shell", "body_shell_white", "body_core_black") if nm in g.names}
    out = {}
    for tr in ("trigger_l2", "trigger_r2"):
        if tr not in g.names:
            continue
        m = g.nodes[g.node_index(tr)]["extras"]["motion"]
        rows = []
        for deg in np.linspace(0, m["max_deg"], n_angles):
            T = mesh_of(tr, {tr: (G.axis_angle(m["axis"], deg), np.zeros(3))})
            row = {"deg": round(float(deg), 1)}
            for nm, S in shells.items():
                lo, hi = T.bounds[0] - 2, T.bounds[1] + 2
                c = S.triangles_center
                k = np.nonzero(np.all((c > lo) & (c < hi), axis=1))[0]
                if not len(k):
                    row[nm] = 0
                    continue
                Ss = S.submesh([k], append=True)
                e = T.edges_unique
                e2 = Ss.edges_unique
                row[nm] = seg_hits(Ss, T.vertices[e[:, 0]], T.vertices[e[:, 1]]) + \
                    seg_hits(T, Ss.vertices[e2[:, 0]], Ss.vertices[e2[:, 1]])
            rows.append(row)
        total = sum(v for r in rows for k, v in r.items() if k != "deg")
        out[tr] = {"angles": rows, "crossing_points": total}
        print(f"  {'OK ' if total == 0 else 'BAD'} {tr:14s} crossings with the shells over 0-{m['max_deg']:g} deg "
              f"({n_angles} angles): {total}")
        if total:
            worst = max(rows, key=lambda r: sum(v for k, v in r.items() if k != "deg"))
            fails.append(f"{tr}: crosses the shell outside the bay opening ({total} crossing points; worst at "
                         f"{worst['deg']} deg: { {k: v for k, v in worst.items() if k != 'deg'} })")
    rep["trigger_crossings"] = out


def polish_checks(g, mats, fails, warns, rep):
    """v2: white balance flag, glow helpers (own material, COLOR_0, invisible placeholder), lightbar UVs, trigger
    zone extras."""
    root = g.nodes[g.node_index("dualsense")].get("extras", {})
    pc = {"white_balanced": root.get("white_balanced")}
    if root.get("white_balanced") is not True:
        warns.append("root extras.white_balanced is not true (v1 textures)")
    glow_ok = []
    for gn, light in C.GLOW_NODES.items():
        if gn not in g.names:
            fails.append(f"glow node {gn} missing")
            continue
        n = g.nodes[g.node_index(gn)]
        prims = g.json["meshes"][n["mesh"]]["primitives"]
        has_col = all("COLOR_0" in p["attributes"] for p in prims)
        m = mats[prims[0]["material"]]
        inv = m.get("alphaMode") in ("BLEND", "MASK") and (m.get("pbrMetallicRoughness", {}).get("baseColorFactor", [1] * 4)[3] == 0)
        col = np.concatenate([g.accessor(p["attributes"]["COLOR_0"]) for p in prims]) if has_col else None
        peak = float(col[:, 0].max()) if col is not None else 0.0
        ex = n.get("extras", {}).get("glow", {})
        ok = has_col and inv and ex.get("for") == light and peak > 0.3
        if not ok:
            fails.append(f"glow {gn}: COLOR_0 {has_col}, invisible placeholder {inv}, extras.glow.for "
                         f"{ex.get('for')}, peak {peak:.2f}")
        glow_ok.append((gn, ok, round(peak, 2)))
    used = [g.json["meshes"][g.nodes[g.node_index(gn)]["mesh"]]["primitives"][0]["material"]
            for gn in C.GLOW_NODES if gn in g.names]
    if len(set(used)) != len(used):
        fails.append("glow nodes share a material")
    other_col = [n.get("name") for n in g.nodes if "mesh" in n and n.get("name") not in C.GLOW_NODES and any(
        "COLOR_0" in p["attributes"] for p in g.json["meshes"][n["mesh"]]["primitives"])]
    if other_col:
        fails.append(f"COLOR_0 leaked onto non-glow meshes (three.js would tint them): {other_col}")
    pc["glow"] = glow_ok
    for lb in ("lightbar_left", "lightbar_right"):
        n = g.nodes[g.node_index(lb)]
        p = g.json["meshes"][n["mesh"]]["primitives"][0]
        uv = g.accessor(p["attributes"]["TEXCOORD_0"])
        P = g.accessor(p["attributes"]["POSITION"])
        fr = g.world_frames()
        R, t = fr[g.node_index(lb)]
        W = (P @ R.T + t) * 1000
        top = W[uv[:, 0] < 0.03]
        bot = W[uv[:, 0] > 0.97]
        ok = uv[:, 0].min() < 0.01 and uv[:, 0].max() > 0.99 and np.abs(top[:, 0]).mean() < 3.0 \
            and bot[:, 2].mean() > top[:, 2].mean() + 10 and "emissiveTexture" in mats[p["material"]]
        pc[lb] = {"u_range": [round(float(uv[:, 0].min()), 3), round(float(uv[:, 0].max()), 3)],
                  "v_range": [round(float(uv[:, 1].min()), 3), round(float(uv[:, 1].max()), 3)],
                  "u0_mean_x_mm": round(float(top[:, 0].mean()), 2), "u0_z_mm": round(float(top[:, 2].mean()), 2),
                  "u1_z_mm": round(float(bot[:, 2].mean()), 2), "fade_map": "emissiveTexture" in mats[p["material"]]}
        if not ok:
            fails.append(f"{lb}: UV u must run 0 (top centre) -> 1 (bottom, toward the player) + fade map: {pc[lb]}")
    for tr in ("trigger_l2", "trigger_r2"):
        z = g.nodes[g.node_index(tr)].get("extras", {}).get("zones")
        if not z or z.get("count") != 10 or len(z.get("zone_deg", [])) != 10:
            fails.append(f"{tr}: extras.zones missing/incomplete")
    rep["polish"] = pc
    print("  polish:", json.dumps(pc)[:400])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("glb", nargs="?", default=C.GLB_STAGING)
    ap.add_argument("--out", default=C.MEDIA)
    ap.add_argument("--penetration", action="store_true")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    g = G.GLB(a.glb)
    con = C.load_contract()
    fails, warns = [], []
    rep = {"file": a.glb, "bytes": os.path.getsize(a.glb)}

    # ------------------------------------------------------------ names, scale, pivots, extras schema
    missing = [n for n in C.REQUIRED if n not in g.names]
    if missing:
        fails.append(f"missing nodes {missing}")
    scaled = [n.get("name") for n in g.nodes if "scale" in n and np.abs(np.array(n["scale"]) - 1).max() > 1e-4]
    if scaled:
        fails.append(f"nodes with scale != 1 (apply scale before export): {scaled}")
    fr = g.world_frames()
    piv = {}
    for i, n in enumerate(g.nodes):
        nm = n.get("name")
        R, t = fr[i]
        d = None
        if nm in con["by_name"]:
            d = float(np.linalg.norm(t * 1000 - np.array(con["by_name"][nm]["pivot_world_mm"])))
            if d > 6.0 and nm not in ("body_shell_white", "body_core_black", "back_shell"):
                warns.append(f"pivot {nm} is {d:.1f} mm from the SDF pivot (check it is the real hinge)")
            want = C.expected_extras(nm, con)
            if want and not extras_match(nm, n.get("extras"), want):
                fails.append(f"extras of {nm} differ from the contract (run export.py patch)")
        piv[nm] = {"pivot_mm": np.round(t * 1000, 2).tolist(), "delta_sdf_mm": None if d is None else round(d, 2)}
    rep["nodes"] = piv

    # ------------------------------------------------------------ size / triangles
    V, N, T, Cc, Rg, E = g.scene()
    lo, hi = V.min(0), V.max(0)
    size = hi - lo
    rep["bbox_mm"] = {"size_xyz": np.round(size, 2).tolist(), "centre": np.round((hi + lo) / 2, 2).tolist()}
    want = np.array([C.TARGET_MM["width_x"], C.TARGET_MM["height_y"], C.TARGET_MM["depth_z"]])
    if np.abs(size - want).max() > C.SIZE_TOL_MM:
        warns.append(f"bbox {np.round(size, 1).tolist()} mm vs {want.tolist()} (tol {C.SIZE_TOL_MM})")
    if np.abs((hi + lo) / 2).max() > 1.5:
        warns.append(f"bbox centre {np.round((hi + lo) / 2, 2).tolist()} mm is not at the origin")
    rep["triangles"] = int(len(T))
    if not (C.TRI_BUDGET[0] <= len(T) <= C.TRI_BUDGET[1]):
        warns.append(f"triangles {len(T)} outside {C.TRI_BUDGET}")

    # ------------------------------------------------------------ materials: lights own + emissive, gloss clearcoat
    mats = g.json.get("materials", [])

    def node_mats(nm):
        n = g.nodes[g.node_index(nm)]
        return [p.get("material") for p in g.json["meshes"][n["mesh"]]["primitives"]] if "mesh" in n else []
    seen = {}
    for nm in C.LIGHT_NODES:
        if nm not in g.names:
            continue
        ms = node_mats(nm)
        for mi in ms:
            seen.setdefault(mi, []).append(nm)
            m = mats[mi]
            on = (m.get("extras", {}) or {}).get("emissive_on") or m.get("emissiveFactor")
            if not on:
                fails.append(f"{nm}: material {m['name']} has no emissive colour / emissive_on")
    shared = {mats[k]["name"]: v for k, v in seen.items() if len(v) > 1}
    if shared:
        fails.append(f"light nodes sharing a material (app cannot colour them separately): {shared}")
    gloss_missing = []
    for nm in C.GLOSS_NODES:
        if nm in g.names and not any("KHR_materials_clearcoat" in mats[mi].get("extensions", {}) for mi in node_mats(nm)):
            gloss_missing.append(nm)
    if gloss_missing:
        warns.append(f"no KHR_materials_clearcoat on {gloss_missing}")
    rep["extensionsUsed"] = g.json.get("extensionsUsed", [])

    # ------------------------------------------------------------ pose tests
    env = shell_sdf(g) if a.penetration else None
    if a.penetration and env is None:
        warns.append("penetration test skipped (trimesh not available)")
    tests = []
    polish_checks(g, mats, fails, warns, rep)
    for nm in [n for n in g.names if n and n.startswith(("btn_", "dpad_", "trigger_", "stick_", "touchpad"))
               and n not in C.ARM_NODES]:
        m = g.nodes[g.node_index(nm)].get("extras", {}).get("motion")
        if not m:
            fails.append(f"{nm}: no extras.motion")
            continue
        for which in (["x", "y", "press"] if m["type"] == "stick" else [None]):
            pose = pose_for(g, nm, 1.0, which)
            P0 = node_verts(g, nm)
            P1 = node_verts(g, nm, pose)
            d = P1 - P0
            dn = np.linalg.norm(d, axis=1)
            k = int(np.argmax(dn))
            res = {"node": nm, "motion": which or m["type"], "max_move_mm": round(float(dn.max()), 2),
                   "min_move_mm": round(float(dn.min()), 3), "dir_of_max": np.round(d[k] / (dn[k] + 1e-9), 2).tolist()}
            if env is not None:
                e0, e1 = env(P0), env(P1)
                newpen = (e1 < -0.3) & (e0 >= -0.3)
                res["new_penetration_mm"] = round(float(-e1[newpen].min()), 2) if newpen.any() else 0.0
                res["penetrating_verts"] = int(newpen.sum())
            ok = True
            if m["type"] == "translate":
                # v9: the move must follow the DECLARED axis (face buttons [0,-1,0] = the old -Y test; L1/R1 press
                # inward along [0,-0.529,0.849]); node rotation is identity in this model
                ax = np.asarray(m.get("axis", [0, -1, 0]), float)
                ax = ax / (np.linalg.norm(ax) + 1e-12)
                ok = abs(dn.max() - m["mm"]) < 0.05 and float(d[k] @ ax) > 0.85 * m["mm"]
                res["axis"] = np.round(ax, 3).tolist()
            elif nm.startswith("trigger"):
                tip = int(np.argmin(P0[:, 1]))
                res["tip_move_mm"] = np.round(d[tip], 2).tolist()
                # hinge region ~fixed (base trigger may be thicker): 1.5 mm at the v1-v3 20 deg arc, scaled with the
                # arc for v4's full travel (36 deg); the tip must travel > 5 mm toward the player (+Z)
                ok = d[tip][2] > 5 and dn.min() < 1.5 * max(1.0, m["max_deg"] / 20.0)
                res["max_deg"] = m["max_deg"]
            elif nm.startswith("stick"):
                top = int(np.argmax(P0[:, 1]))
                res["cap_top_move_mm"] = np.round(d[top], 2).tolist()
                ok = (d[top][0] > 4) if which == "x" else (d[top][2] > 4) if which == "y" else abs(d[top][1] + m["press_mm"]) < 0.05
                if which == "press":                  # pivot sanity: sphere fit of the lowest 25 % of the stick
                    L = node_local_verts(g, g.node_index(nm)) * 1000
                    low = L[L[:, 1] < np.percentile(L[:, 1], 25)]
                    A = np.c_[2 * low, np.ones(len(low))]
                    sol, *_ = np.linalg.lstsq(A, (low ** 2).sum(1), rcond=None)
                    res["low_sphere_centre_local_mm"] = np.round(sol[:3], 2).tolist()
                    if np.linalg.norm(sol[:3]) > 3.0:
                        warns.append(f"{nm}: pivot is {np.linalg.norm(sol[:3]):.1f} mm from the sphere fit of the "
                                     f"stick base (fine if the base has no dome; check the tilt render)")
            elif nm.startswith("dpad"):
                ok = d[k][1] < 0
            elif nm in ("btn_l1", "btn_r1"):
                ok = d[k][1] < 0 and 0.5 < dn.max() < 2.5
            elif nm == "touchpad":
                ok = d[k][1] < 0 and 0.5 < dn.max() < 1.2 and P0[k][2] > -25
            if res.get("new_penetration_mm", 0) > 0.5 and not nm.startswith("trigger"):
                warns.append(f"{nm} {res['motion']}: enters the shell by {res['new_penetration_mm']} mm")
            res["ok"] = bool(ok)
            if not ok:
                fails.append(f"pose test {nm} {res['motion']}")
            tests.append(res)
            print(f"  {'OK ' if ok else 'BAD'} {nm:14s} {res['motion']:9s} max {res['max_move_mm']:6.2f} mm  dir "
                  f"{res['dir_of_max']}" + (f"  pen {res['new_penetration_mm']}" if 'new_penetration_mm' in res else ""))
    tests += arm_tests(g, fails, warns, env)
    if a.penetration:
        trigger_crossings(g, fails, rep)
    rep["pose_tests"] = tests
    rep["fails"], rep["warns"] = fails, warns
    with open(os.path.join(a.out, "check_report.json"), "w") as fh:
        json.dump(rep, fh, indent=1)
    print(f"nodes {len(g.nodes)}  tris {len(T)}  bbox {rep['bbox_mm']['size_xyz']}  pose tests "
          f"{sum(t['ok'] for t in tests)}/{len(tests)}")
    for w in warns:
        print("WARN", w)
    for f in fails:
        print("FAIL", f)
    print("PASS" if not fails else "FAIL", "->", os.path.join(a.out, "check_report.json"))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
