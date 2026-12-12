#!/usr/bin/env python3
"""Freeze the viewer contract of a GLB (node names, hierarchy, pivots, node-local rotations, extras, material
extras) into JSON. Run once on the SDF GLB; the Blender build reuses it as (a) the fallback pivot table and (b) the
exact `extras` schema, and export.py re-applies it so the viewer contract stays byte-for-byte identical.

    uv run --with numpy python tools/model3d/blender/extract_contract.py \
        [src/dualsense_health/ui/assets/model/dualsense.glb] [--out tools/model3d/blender/contract_sdf_v0.json]

No bpy, no Blender. Coordinates in the JSON are glTF (metres -> stored as mm): +Y up, -Z forward, +X right.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import glbview as G  # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
DEFAULT = os.path.join(ROOT, "src", "dualsense_health", "ui", "assets", "model", "dualsense.glb")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("glb", nargs="?", default=DEFAULT)
    ap.add_argument("--out", default=os.path.join(HERE, "contract_sdf_v0.json"))
    a = ap.parse_args()
    g = G.GLB(a.glb)
    fr = g.world_frames()
    parent = {}
    for i, n in enumerate(g.nodes):
        for c in n.get("children", []):
            parent[c] = n.get("name")
    nodes = []
    for i, n in enumerate(g.nodes):
        R, t = fr[i]
        mats = []
        if "mesh" in n:
            for p in g.json["meshes"][n["mesh"]]["primitives"]:
                if "material" in p:
                    mats.append(g.json["materials"][p["material"]]["name"])
        nodes.append({
            "name": n["name"],
            "parent": parent.get(i),
            "has_mesh": "mesh" in n,
            "materials": mats,
            "pivot_world_mm": np.round(t * 1000.0, 3).tolist(),
            "rotation_local_xyzw": [round(v, 6) for v in n.get("rotation", [0, 0, 0, 1])],
            "world_axes_cols": np.round(R, 6).tolist(),     # columns = node-local X, Y, Z in world (glTF) axes
            "extras": n.get("extras", {}),
        })
    mats = [{"name": m["name"], "extras": m.get("extras", {}),
             "emissiveFactor": m.get("emissiveFactor"),
             "extensions": m.get("extensions", {})} for m in g.json["materials"]]
    out = {"source": os.path.relpath(a.glb, ROOT), "units": "mm (glTF axes: +Y up, -Z forward, +X right)",
           "root": "dualsense", "nodes": nodes, "materials": mats,
           "extensionsUsed": g.json.get("extensionsUsed", [])}
    with open(a.out, "w") as fh:
        json.dump(out, fh, indent=1, ensure_ascii=False)
    print(f"{len(nodes)} nodes, {len(mats)} materials -> {a.out}")


if __name__ == "__main__":
    main()
