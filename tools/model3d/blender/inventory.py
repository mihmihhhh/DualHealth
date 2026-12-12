"""Inventory of the Sketchfab base model (or any GLB/.blend): objects, hierarchy, meshes, loose parts, materials,
texture sets, scale and axes. Read-only: it never saves the .blend.

    ~/Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup --python-exit-code 1 \
        -P tools/model3d/blender/inventory.py -- [--glb PATH | --blend PATH] [--out JSON] [--max-islands 400] \
        2>&1 | tail -40

Default input: the first *.glb / *.gltf found under ~/side-projects/dualsense-3d-src/sketchfab_878c1f/.
Writes a JSON report (default ~/side-projects/dualsense-3d-src/work/inventory.json) and prints a short summary
(keep tool output small: ROUND-RULES). The JSON is what BLENDER_PLAN step 3 (part mapping) is decided from:
  - objects: name, type, parent, children, matrix (loc/rot/scale), dimensions, verts/tris, materials, UV maps
  - islands: every loose part with bbox (Blender m + glTF mm), centre, tri count, dominant material  -> splitting
  - materials: Principled inputs, linked image textures (file, size, colour space), alpha/emission, extensions hints
  - scene: unit scale, overall bbox, long/short axis guess, suggested scale factor to 160 mm width
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import sys

import bpy
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402


def args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--glb")
    ap.add_argument("--blend")
    ap.add_argument("--out", default=os.path.join(C.WORK_DIR, "inventory.json"))
    ap.add_argument("--max-islands", type=int, default=400)
    return ap.parse_args(argv)


def find_input(a):
    if a.blend:
        return "blend", a.blend
    if a.glb:
        return "glb", a.glb
    hits = sorted(glob.glob(os.path.join(C.SRC_DIR, "**", "*.glb"), recursive=True)
                  + glob.glob(os.path.join(C.SRC_DIR, "**", "*.gltf"), recursive=True))
    if not hits:
        raise SystemExit(f"no .glb/.gltf under {C.SRC_DIR} (base model not downloaded yet?)")
    return "glb", hits[0]


def load(kind, path):
    if kind == "blend":
        bpy.ops.wm.open_mainfile(filepath=path)
    else:
        bpy.ops.wm.read_factory_settings(use_empty=True)     # fresh headless session (never on a live MCP scene)
        r = bpy.ops.import_scene.gltf(filepath=path)
        assert r == {"FINISHED"}, r


def mesh_arrays(ob):
    me = ob.data
    n = len(me.vertices)
    co = np.empty(n * 3, np.float32)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    me.calc_loop_triangles()
    nt = len(me.loop_triangles)
    tri = np.empty(nt * 3, np.int32)
    me.loop_triangles.foreach_get("vertices", tri)
    tri = tri.reshape(-1, 3)
    mat = np.empty(nt, np.int32)
    me.loop_triangles.foreach_get("material_index", mat)
    M = np.array(ob.matrix_world, dtype=np.float64)
    W = co.astype(np.float64) @ M[:3, :3].T + M[:3, 3]
    return W, tri, mat


def poly_islands(ob):
    """loose-part id per POLYGON, same algorithm and numbering as build.py islands_of() so that
    build_config 'island_ids:<object>:i,j' can quote these ids directly."""
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bm.faces.ensure_lookup_table()
    lab = np.full(len(bm.faces), -1, np.int64)
    k = 0
    for f in bm.faces:
        if lab[f.index] >= 0:
            continue
        stack = [f]
        lab[f.index] = k
        while stack:
            g = stack.pop()
            for v in g.verts:
                for h in v.link_faces:
                    if lab[h.index] < 0:
                        lab[h.index] = k
                        stack.append(h)
        k += 1
    bm.free()
    return lab


def bl_to_gl_mm(P):
    P = np.asarray(P, dtype=np.float64)
    return np.stack([P[..., 0], P[..., 2], -P[..., 1]], axis=-1) * 1000.0


def material_info(m):
    d = {"name": m.name, "users": m.users, "blend_method": getattr(m, "surface_render_method", None), "inputs": {},
         "images": []}
    if not m.node_tree:
        return d
    for n in m.node_tree.nodes:
        if n.type == "BSDF_PRINCIPLED":
            for s in ("Base Color", "Metallic", "Roughness", "Alpha", "Emission Color", "Emission Strength",
                      "Coat Weight", "Transmission Weight", "IOR"):
                if s in n.inputs:
                    i = n.inputs[s]
                    d["inputs"][s] = ("LINKED" if i.is_linked else
                                      (list(i.default_value) if hasattr(i.default_value, "__len__") else i.default_value))
        if n.type == "TEX_IMAGE" and n.image:
            im = n.image
            outs = [l.to_socket.name + "@" + l.to_node.type for o in n.outputs for l in o.links]
            d["images"].append({"image": im.name, "file": im.filepath, "size": list(im.size),
                                "colorspace": im.colorspace_settings.name, "feeds": outs, "packed": bool(im.packed_file)})
    return d


def main():
    a = args()
    kind, path = find_input(a)
    load(kind, path)
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    rep = {"input": path, "blender": bpy.app.version_string,
           "unit_scale": bpy.context.scene.unit_settings.scale_length, "objects": [], "islands": [], "materials": []}
    allP = []
    for ob in bpy.data.objects:
        o = {"name": ob.name, "type": ob.type, "parent": ob.parent.name if ob.parent else None,
             "children": [c.name for c in ob.children], "location": list(ob.location),
             "rotation_euler": list(ob.rotation_euler), "scale": list(ob.scale), "dimensions": list(ob.dimensions)}
        if ob.type == "MESH":
            W, tri, mat = mesh_arrays(ob)
            allP.append(W)
            slots = [s.material.name if s.material else None for s in ob.material_slots]
            o.update(verts=len(W), tris=len(tri), materials=slots, uv_maps=[u.name for u in ob.data.uv_layers],
                     custom_normals=ob.data.has_custom_normals,
                     bbox_gl_mm=[bl_to_gl_mm(W.min(0)).round(2).tolist(), bl_to_gl_mm(W.max(0)).round(2).tolist()])
            plab = poly_islands(ob)
            tri_poly = np.empty(len(tri), np.int32)
            ob.data.loop_triangles.foreach_get("polygon_index", tri_poly)
            isl_t = plab[tri_poly]
            ids = np.unique(plab)
            o["loose_parts"] = int(len(ids))
            for k in ids:
                if len(rep["islands"]) >= a.max_islands:
                    break
                sel = isl_t == k
                vi = np.unique(tri[sel].ravel())
                Q = bl_to_gl_mm(W[vi])
                lo, hi = Q.min(0), Q.max(0)
                mi = np.bincount(mat[sel], minlength=max(1, len(slots))).argmax()
                rep["islands"].append({"object": ob.name, "island": int(k), "tris": int(sel.sum()),
                                       "centre_gl_mm": ((lo + hi) / 2).round(2).tolist(),
                                       "size_gl_mm": (hi - lo).round(2).tolist(),
                                       "material": slots[mi] if slots else None})
        rep["objects"].append(o)
    for m in bpy.data.materials:
        rep["materials"].append(material_info(m))
    rep["images"] = [{"name": i.name, "size": list(i.size), "colorspace": i.colorspace_settings.name,
                      "file": i.filepath} for i in bpy.data.images]
    if allP:
        P = np.concatenate(allP)
        lo, hi = P.min(0), P.max(0)
        dim = hi - lo
        order = np.argsort(dim)[::-1]
        rep["scene"] = {"bbox_bl_m": [lo.tolist(), hi.tolist()], "dims_bl_m": dim.round(5).tolist(),
                        "axes_long_to_short": ["XYZ"[i] for i in order],
                        "expect_bl": "X = width 160 mm, Y = depth 106 mm, Z = height 66 mm",
                        "scale_to_160mm_width": round(0.160 / dim[order[0]], 6),
                        "centre_bl_m": ((lo + hi) / 2).round(5).tolist()}
    rep["totals"] = {"objects": len(bpy.data.objects), "meshes": sum(o["type"] == "MESH" for o in rep["objects"]),
                     "tris": sum(o.get("tris", 0) for o in rep["objects"]), "materials": len(bpy.data.materials),
                     "images": len(bpy.data.images), "islands_listed": len(rep["islands"])}
    with open(a.out, "w") as fh:
        json.dump(rep, fh, indent=1)
    # short summary only
    print("@@INV totals", json.dumps(rep["totals"]))
    print("@@INV scene", json.dumps(rep.get("scene")))
    for o in rep["objects"][:60]:
        print(f"@@INV obj {o['name'][:40]:40s} {o['type']:6s} tris {o.get('tris', 0):7d} parts {o.get('loose_parts', 0):4d} "
              f"mats {o.get('materials', [])}")
    for m in rep["materials"][:40]:
        print(f"@@INV mat {m['name'][:40]:40s} imgs {[(i['size'], i['colorspace'], i['feeds'][:2]) for i in m['images']]}")
    print("@@INV wrote", a.out)


if __name__ == "__main__":
    main()
