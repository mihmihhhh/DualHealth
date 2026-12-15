"""Build the interactive DualSense from the Sketchfab base model, reproducibly (bpy, headless).

    B=~/Applications/Blender.app/Contents/MacOS/Blender
    uv run --with pillow --with numpy python tools/model3d/blender/prep_textures.py        # once: WORK_DIR/tex
    $B -b --factory-startup --python-exit-code 1 -P tools/model3d/blender/build.py -- \
        [--steps all|import,normalise,split,body,polish_geo,cap,pivots,hierarchy,materials,face_raise,lights,glow,arms,label,save] \
        [--glb PATH] [--config tools/model3d/blender/build_config.json] [--out .blend] 2>&1 | grep @@BUILD

Pipeline (BLENDER_PLAN.md §3-§12, adapted to the real base model, see docs/3d/PROGRESS.md "Blender build"):
  import     glTF (scene.gltf + scene.bin) -> 3 meshes, renamed base_1011 / base_1001 / base_1002 (material tiles)
  normalise  bake transforms, axis_fix_matrix (Rz180 * Rx90 for this model), uniform scale to 160 mm, centre bbox
  split      every moving part is a set of LOOSE ISLANDS in the base -> "isl:<tile>:<ids>" rules (build_config.json);
             island ids = bmesh flood-fill order on the untouched mesh (same numbering as inventory.py)
  body       leftovers -> body_core_black (1011 core + 1001 small parts), body_shell_white (1011 wings), back_shell (1002)
  cap        no open holes in the base (parts sit in closed wells); adds a dark backing sphere under each stick dome so a
             20 deg tilt never shows the shell interior
  pivots     origins on the real pivots (rules in common.PIVOT, implemented below), node frames for the press axes
  hierarchy  root `dualsense`, parent overrides, contract extras as custom props (export.py re-applies them anyway)
  materials  opaque base materials (alpha only where the base really has glass), gloss/clearcoat copies per gloss node,
             glass shells (base alpha 51/255) kept as BLEND + clearcoat
  face_raise v3: face-button clear caps + symbol cores raised along the press axis (glass wall stretched down to its
             old foot, core outer band inset to clear it); origins follow the cap tops (build_config polish.face_raise)
  lights     lightbar_left/right = the base's UV-emissive faces (cut out of the touchpad surround), mute_led = top
             faces of the mute button (child of btn_mute), player_led_0..4 = new conformal strips in the slit under
             the touchpad lip. Each light: own node + own emissive material (KHR_materials_emissive_strength)
  label      back_label = conformal grid patch ray-cast onto back_shell (+0.04 mm), planar UV, ink RGBA texture, MASK
  save       .blend in WORK_DIR (outside the repo); touch map sidecar WORK_DIR/touch_map.json for export.py

Rules followed (blender-core): data API + bmesh over operators, numpy foreach_get, explicit names, 1 unit = 1 m.
"""

from __future__ import annotations

import argparse
import glob
import json
import math
import os
import re
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402

STEPS = ["import", "normalise", "split", "body", "polish_geo", "cap", "pivots", "hierarchy", "materials", "face_raise",
         "face_gloss", "lights", "glow", "arms", "liner", "bay", "wells", "label", "save"]
SHELLS = ("body_shell_white", "body_core_black", "back_shell")


def log(*a):
    print("@@BUILD", *a, flush=True)


def todo(msg):
    print("@@BUILD TODO", msg, flush=True)


# ================================================================================================ context / config
class Ctx:
    def __init__(self, a):
        self.a = a
        self.contract = C.load_contract()
        self.cfg = {}
        if a.config and os.path.exists(a.config):
            with open(a.config) as fh:
                self.cfg = json.load(fh)
        else:
            todo(f"no build_config.json ({a.config}); using common.py fallbacks.")
        self.parts = {}          # node name -> bpy object
        self.base = []           # remaining base-model mesh objects
        self.info = {}           # facts measured during the build (written to WORK_DIR/build_info.json)


def parse():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--steps", default="all")
    ap.add_argument("--glb")
    ap.add_argument("--config", default=os.path.join(C.HERE, "build_config.json"))
    ap.add_argument("--out", default=C.BLEND_OUT)
    return ap.parse_args(argv)


# ================================================================================================ helpers
def gl_mm_to_bl(p):
    """glTF mm point -> Blender metres Vector"""
    x, y, z = C.gl_to_bl(p)
    return Vector((x / 1000.0, y / 1000.0, z / 1000.0))


def bl_to_gl_mm(v):
    x, y, z = C.bl_to_gl(tuple(v))
    return np.array([x, y, z]) * 1000.0


def verts_world(ob):
    me = ob.data
    co = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3).astype(np.float64)
    M = np.array(ob.matrix_world)
    return co @ M[:3, :3].T + M[:3, 3]


def face_centres_world(ob):
    me = ob.data
    c = np.empty(len(me.polygons) * 3, np.float32)
    me.polygons.foreach_get("center", c)
    c = c.reshape(-1, 3).astype(np.float64)
    M = np.array(ob.matrix_world)
    return c @ M[:3, :3].T + M[:3, 3]


def face_normals_world(ob):
    me = ob.data
    n = np.empty(len(me.polygons) * 3, np.float32)
    me.polygons.foreach_get("normal", n)
    n = n.reshape(-1, 3).astype(np.float64)
    M = np.array(ob.matrix_world)[:3, :3]
    n = n @ np.linalg.inv(M)                     # normal transform (inverse transpose)
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)


def face_uv_centres(ob):
    me = ob.data
    uv = np.empty(len(me.loops) * 2, np.float32)
    me.uv_layers[0].data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 2)
    ls = np.empty(len(me.polygons), np.int32)
    lt = np.empty(len(me.polygons), np.int32)
    me.polygons.foreach_get("loop_start", ls)
    me.polygons.foreach_get("loop_total", lt)
    out = np.zeros((len(me.polygons), 2))
    for k in range(int(lt.max())):
        m = lt > k
        out[m] += uv[ls[m] + k]
    return out / lt[:, None]


def image_array(img, size=1024):
    """RGBA float array (rows top->bottom like the file) of an image, downscaled copy (keeps memory small)."""
    im = img.copy()
    if im.size[0] != size:
        im.scale(size, size)
    px = np.empty(size * size * 4, np.float32)
    im.pixels.foreach_get(px)
    bpy.data.images.remove(im)
    return px.reshape(size, size, 4)[::-1]          # Blender pixels start bottom-left


def sample_uv(arr, uv):
    h, w = arr.shape[:2]
    x = np.clip((uv[:, 0] % 1.0 * w).astype(int), 0, w - 1)
    y = np.clip(((1.0 - uv[:, 1] % 1.0) * h).astype(int), 0, h - 1)
    return arr[y, x]


def bake_transform(ob):
    """apply the object's world matrix to its mesh and clear parent + transform (keeps the world shape)."""
    if ob.type != "MESH":
        return
    mw = ob.matrix_world.copy()
    ob.parent = None
    ob.data.transform(mw)
    ob.matrix_world = Matrix.Identity(4)


def split_faces(ob, face_mask, name, keep_in_source=False):
    """Copy the faces in face_mask (bool per polygon) into a new object `name`; delete them from `ob` unless
    keep_in_source. Materials, UVs, attributes and custom normals travel with the faces."""
    me_new = ob.data.copy()
    me_new.name = name
    new = bpy.data.objects.new(name, me_new)
    for coll in ob.users_collection:
        coll.objects.link(new)
    new.matrix_world = ob.matrix_world.copy()
    idx = np.nonzero(face_mask)[0]
    keep = set(idx.tolist())
    bm = bmesh.new()
    bm.from_mesh(me_new)
    bm.faces.ensure_lookup_table()
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.index not in keep], context="FACES")
    bm.to_mesh(me_new)
    bm.free()
    if not keep_in_source:
        bm = bmesh.new()
        bm.from_mesh(ob.data)
        bm.faces.ensure_lookup_table()
        bmesh.ops.delete(bm, geom=[bm.faces[i] for i in idx], context="FACES")
        bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
        bm.to_mesh(ob.data)
        bm.free()
    return new


def islands_of(ob):
    """loose-part id per polygon (bmesh flood fill over shared vertices); same numbering as inventory.py."""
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


def join(objs, name):
    """join objects into objs[0] (keeps material slots), rename."""
    objs = [o for o in objs if o is not None]
    if len(objs) > 1:
        with bpy.context.temp_override(active_object=objs[0], selected_editable_objects=objs, object=objs[0],
                                       selected_objects=objs):
            r = bpy.ops.object.join()
            assert r == {"FINISHED"}, r
    ob = objs[0]
    ob.name = name
    ob.data.name = name
    return ob


def set_origin(ob, pivot_bl, R_bl=None):
    """Move the object origin to pivot_bl (world) with orientation R_bl (columns = local axes, Blender world)
    without moving the geometry."""
    R = R_bl if R_bl is not None else Matrix.Identity(3)
    M = Matrix.Translation(pivot_bl) @ R.to_4x4()
    ob.data.transform(M.inverted() @ ob.matrix_world)
    ob.matrix_world = M


def frame_from_up(up_bl):
    """rotation whose local +Z (= glTF local +Y) is `up`, local +X stays close to world +X."""
    z = Vector(up_bl).normalized()
    x = Vector((1.0, 0.0, 0.0))
    x = (x - z * x.dot(z)).normalized()
    y = z.cross(x)
    return Matrix((x, y, z)).transposed()


def bvh_of(objs):
    """BVH over several objects in world space."""
    verts, polys = [], []
    off = 0
    for ob in objs:
        P = verts_world(ob)
        verts.extend(map(tuple, P))
        for p in ob.data.polygons:
            polys.append([off + i for i in p.vertices])
        off += len(P)
    return BVHTree.FromPolygons(verts, polys)


def new_material(name):
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    return m


def principled(mat):
    return next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)


def conformal_patch(name, bvh, centre_gl, ex_gl, ey_gl, size_mm, ray_dir_gl, offset_mm, n=(40, 20), uv=True):
    """Grid patch in the plane (centre, ex, ey) of size_mm, every vertex ray-cast onto the surface along ray_dir
    (glTF), then pushed out by offset_mm along the hit normal. -> object (Blender), planar UV in [0,1]^2
    (u along ex, v = 1 at the -ey edge so image rows run along +ey)."""
    c, ex, ey = (np.asarray(v, float) for v in (centre_gl, ex_gl, ey_gl))
    d = Vector(C.gl_to_bl(ray_dir_gl)).normalized()
    W, H = size_mm
    nx, ny = n
    verts, uvs, miss = [], [], 0
    for j in range(ny + 1):
        for i in range(nx + 1):
            u, v = i / nx, j / ny
            p = c + (u - 0.5) * W * ex + (v - 0.5) * H * ey
            o = gl_mm_to_bl(p) - d * 0.06
            hit = bvh.ray_cast(o, d, 0.12)
            if hit[0] is None:
                miss += 1
                q = gl_mm_to_bl(p)
                nrm = -d
            else:
                q, nrm = hit[0], hit[1]
                if nrm.dot(d) > 0:
                    nrm = -nrm
            verts.append(q + nrm * (offset_mm / 1000.0))
            uvs.append((u, 1.0 - v))
    faces = []
    for j in range(ny):
        for i in range(nx):
            a = j * (nx + 1) + i
            faces.append((a, a + 1, a + nx + 2, a + nx + 1))
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(v) for v in verts], [], faces)
    # winding: make normals face against the ray (outwards)
    me.update()
    nz = np.mean([p.normal.dot(d) for p in me.polygons])
    if nz > 0:
        me.flip_normals()
    if uv:
        lay = me.uv_layers.new(name="UVMap")
        for p in me.polygons:
            for li in p.loop_indices:
                lay.data[li].uv = uvs[me.loops[li].vertex_index]
    for p in me.polygons:
        p.use_smooth = True
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob, miss


# ================================================================================================ steps
def step_import(ctx):
    path = ctx.a.glb or ctx.cfg.get("glb")
    path = os.path.expanduser(path) if path else None
    if not path:
        hits = sorted(glob.glob(os.path.join(C.SRC_DIR, "**", "*.glb"), recursive=True)
                      + glob.glob(os.path.join(C.SRC_DIR, "**", "*.gltf"), recursive=True))
        if not hits:
            raise SystemExit(f"no GLB/glTF under {C.SRC_DIR}")
        path = hits[0]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    r = bpy.ops.import_scene.gltf(filepath=path)
    assert r == {"FINISHED"}, r
    ctx.base = [o for o in bpy.data.objects if o.type == "MESH"]
    for ob in ctx.base:
        tile = ob.material_slots[0].material.name
        ob.name = f"base_{tile}"
        ob.data.name = ob.name
    # textures: point every image at the prepared copy in WORK_DIR/tex (prep_textures.py) when it exists
    tex = os.path.join(C.WORK_DIR, "tex")
    man = os.path.join(tex, "manifest.json")
    manifest = json.load(open(man)) if os.path.exists(man) else {}
    for img in bpy.data.images:
        f = os.path.basename(bpy.path.abspath(img.filepath))
        alt = manifest.get(f, "")
        if alt and os.path.exists(alt):
            if img.packed_file:
                img.unpack(method="REMOVE")
            img.name = os.path.basename(alt)
            img.filepath = alt
            img.reload()
            log(f"texture {f}: {img.size[0]} px (prepared copy)")
        else:
            log(f"texture {f}: {img.size[0]} px (source)")
    log("imported", path, "meshes", [o.name for o in ctx.base])


def step_normalise(ctx):
    """bake transforms, drop wrapper empties, fix axes, scale to 160 mm width, centre the bbox."""
    for ob in list(ctx.base):
        bake_transform(ob)
    for ob in [o for o in bpy.data.objects if o.type == "EMPTY"]:
        bpy.data.objects.remove(ob)
    Mfix = ctx.cfg.get("axis_fix_matrix")
    if Mfix:
        R = Matrix([list(r) for r in Mfix]).to_4x4()
        assert abs(R.to_3x3().determinant() - 1.0) < 1e-6, "axis fix must be a rotation (no mirror)"
        for ob in ctx.base:
            ob.data.transform(R)
    else:
        todo("axis_fix_matrix not set")
    P = np.concatenate([verts_world(o) for o in ctx.base])
    lo, hi = P.min(0), P.max(0)
    s = ctx.cfg.get("scale_override") or (C.TARGET_MM["width_x"] / 1000.0) / (hi[0] - lo[0])
    c = (lo + hi) / 2
    M = Matrix.Diagonal((s, s, s, 1.0)) @ Matrix.Translation(Vector(-c))
    for ob in ctx.base:
        ob.data.transform(M)
    P = np.concatenate([verts_world(o) for o in ctx.base])
    dims = (P.max(0) - P.min(0)) * 1000
    ctx.info["scale"] = s
    ctx.info["dims_bl_mm"] = dims.round(2).tolist()
    log(f"scale x{s:.5f}; dims Blender XYZ mm = {np.round(dims, 2).tolist()} "
        f"(want {C.TARGET_MM['width_x']}, {C.TARGET_MM['depth_z']}, {C.TARGET_MM['height_y']})")
    for want, got, ax in ((C.TARGET_MM["depth_z"], dims[1], "Y depth"), (C.TARGET_MM["height_y"], dims[2], "Z height")):
        if abs(want - got) > C.SIZE_TOL_MM + 0.05:
            todo(f"{ax} = {got:.1f} mm vs {want} mm (uniform scale kept)")


def _rule_mask(ctx, ob, rule, labels):
    """face mask on base object `ob` for one rule string, or None if the rule is not about this object."""
    kind, _, arg = rule.partition(":")
    if kind == "isl":
        tile, _, ids = arg.partition(":")
        if ob.name != f"base_{tile}":
            return None
        return np.isin(labels[ob.name], [int(i) for i in ids.split(",")])
    if kind == "emissive":                       # emissive:<tile>:<island>:<xsign>  (UV emissive texture > 0.15)
        tile, isl, sign = arg.split(":")
        if ob.name != f"base_{tile}":
            return None
        mat = ob.material_slots[0].material
        b = principled(mat)
        src = b.inputs["Emission Color"].links[0].from_node if b.inputs["Emission Color"].is_linked else None
        if src is None or src.type != "TEX_IMAGE":
            todo(f"{rule}: no emissive texture on {mat.name}")
            return None
        arr = image_array(src.image, 1024)
        e = sample_uv(arr, face_uv_centres(ob))[:, :3].max(1)
        fc = face_centres_world(ob)
        allowed = (labels[ob.name] == int(isl)) & (np.sign(fc[:, 0]) == int(sign))
        m = allowed & (e > 0.15)
        # v5 (session 13): a face is tested at its UV centre only, so the long thin fan triangles at the strip's lower
        # end (centre on a dark texel) stayed in the black surround: a V notch in the strip (owner: "a little chip of
        # black that stops the light"). Close it: claim any same-island face that shares >= 2 edges with the strip.
        filled = _fill_notches(ob, m, allowed)
        if filled.any():
            log(f"{rule}: notch fill +{int(filled.sum())} faces at gl mm "
                f"{[tuple(round(float(v) * 1000, 1) for v in (c[0], c[2], -c[1])) for c in fc[filled][:6]]}")
        return m | filled
    raise ValueError(rule)


def _fill_notches(ob, mask, allowed, passes=6):
    """faces (within `allowed`, not in `mask`) enclosed by `mask` on >= 2 of their edges, grown to a fixpoint."""
    me = ob.data
    face_of_edge: dict = {}
    for p in me.polygons:
        for k in p.edge_keys:
            face_of_edge.setdefault(k, []).append(p.index)
    sel = mask.copy()
    added = np.zeros_like(mask)
    for _ in range(passes):
        new = []
        for p in me.polygons:
            i = p.index
            if sel[i] or not allowed[i]:
                continue
            shared = sum(1 for k in p.edge_keys if any(sel[j] for j in face_of_edge[k] if j != i))
            if shared >= 2:
                new.append(i)
        if not new:
            break
        sel[new] = True
        added[new] = True
    return added


def step_split(ctx):
    """cut every moving part (and the lightbars) out of the base meshes by explicit island rules."""
    rules = ctx.cfg["split"]
    labels = {ob.name: islands_of(ob) for ob in ctx.base}
    for ob in ctx.base:
        log(f"islands {ob.name}: {labels[ob.name].max() + 1}")
    # tag every face with its target node first (masks are computed on the untouched meshes), then cut
    names = list(rules)
    for ob in ctx.base:
        tag = np.full(len(ob.data.polygons), -1, np.int32)
        for k, node in enumerate(names):
            for rule in rules[node]:
                m = _rule_mask(ctx, ob, rule, labels)
                if m is None:
                    continue
                clash = m & (tag >= 0)
                if clash.any():
                    todo(f"{node}: {int(clash.sum())} faces already claimed by {names[tag[clash][0]]}")
                tag[m & (tag < 0)] = k
        a = ob.data.attributes.new("ds_part", "INT", "FACE")
        a.data.foreach_set("value", tag)
    for k, node in enumerate(names):
        pieces = []
        for ob in ctx.base:
            tag = np.empty(len(ob.data.polygons), np.int32)
            ob.data.attributes["ds_part"].data.foreach_get("value", tag)
            m = tag == k
            if m.any():
                pieces.append((ob.name, int(m.sum()), split_faces(ob, m, node + "__" + ob.name)))
        if not pieces:
            todo(f"split {node}: no faces")
            continue
        ob = join([p[2] for p in pieces], node)
        ctx.parts[node] = ob
        log(f"split {node:15s} <- {[(p[0], p[1]) for p in pieces]}")


def step_body(ctx):
    """leftovers: base_1002 -> back_shell; base_1011 islands in body.white_islands -> body_shell_white;
    the rest of base_1011 + base_1001 -> body_core_black."""
    rule = ctx.cfg.get("body", {})
    by = {o.name: o for o in ctx.base}
    back = by.pop("base_1002")
    back.name = back.data.name = "back_shell"
    ctx.parts["back_shell"] = back
    core = by["base_1011"]
    lab = islands_of(core)
    # island ids were assigned on the full mesh; after the split the leftover numbering changed -> select by geometry:
    # the white top wings are the two big islands with |x| centre > 40 mm and > 3000 faces
    fc = face_centres_world(core)
    white = np.zeros(len(lab), bool)
    for k in np.unique(lab):
        s = lab == k
        cx = fc[s, 0].mean() * 1000
        if s.sum() > rule.get("wing_min_faces", 3000) and abs(cx) > 40:
            white |= s
    wings = split_faces(core, white, "body_shell_white")
    ctx.parts["body_shell_white"] = wings
    core = join([core, by["base_1001"]], "body_core_black")
    ctx.parts["body_core_black"] = core
    ctx.base = []
    for n in SHELLS:
        log(f"body {n}: {len(ctx.parts[n].data.polygons)} faces")


def _island_verts(ob, lab):
    """vertex index sets per island label"""
    out = {}
    for p in ob.data.polygons:
        out.setdefault(int(lab[p.index]), set()).update(p.vertices)
    return {k: np.array(sorted(v)) for k, v in out.items()}


def step_polish_geo(ctx):
    """v2 polish: PS button. The base's PS logo stands ~1.0 mm proud of the button's recess floor (too tall in
    close-up). Keep the logo (owner), compress only the part ABOVE the floor plane so it sits like the real one: a
    subtle raised logo in a shallow recess (build_config polish.ps_logo_height_mm, default 0.35 mm)."""
    cfg = ctx.cfg.get("polish", {})
    keep = cfg.get("ps_logo_height_mm", 0.35) is None        # v4 (owner): the v1 height, proud at rest
    target = 1.0 if keep else cfg.get("ps_logo_height_mm", 0.35) / 1000.0
    ob = ctx.parts["btn_ps"]
    lab = islands_of(ob)
    iv = _island_verts(ob, lab)
    P = verts_world(ob)
    foot = {k: float(np.ptp(P[v][:, :2], axis=0).max()) for k, v in iv.items()}
    disc_w = max(foot.values())
    logo = [k for k, w in foot.items() if w < 0.75 * disc_w]
    fn, fc = face_normals_world(ob), face_centres_world(ob)
    me = ob.data
    area = np.empty(len(me.polygons), np.float32)
    me.polygons.foreach_get("area", area)
    # recess floor = up-facing faces of the non-logo 1001 islands (the disc); press axis = their mean normal
    mi = np.empty(len(me.polygons), np.int32)
    me.polygons.foreach_get("material_index", mi)
    i1001 = [i for i, s in enumerate(ob.material_slots) if s.material and s.material.name.endswith("1001")]
    disc = np.isin(mi, i1001) & ~np.isin(lab, logo) & (fn[:, 2] > 0.9)
    n = (fn[disc] * area[disc, None]).sum(0)
    n /= np.linalg.norm(n)
    # floor plane: keep the upper sheet of the disc (its top), least squares h = (p - c).n
    h = fc[disc] @ n
    top = disc.copy()
    top[disc] = h > h.max() - 0.0006
    c = fc[top].mean(0)
    Lv = np.concatenate([iv[k] for k in logo])
    hv = (P[Lv] - c) @ n
    hmax = float(hv.max())
    k = target / hmax if hmax > target else 1.0
    new = P[Lv] - np.outer(np.where(hv > 0, hv * (1.0 - k), 0.0), n)
    co = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    Mi = np.array(ob.matrix_world.inverted())
    co[Lv] = (new @ Mi[:3, :3].T + Mi[:3, 3]).astype(np.float32)
    me.vertices.foreach_set("co", co.ravel())
    me.update()
    ctx.info["ps_logo"] = {"logo_islands": logo, "height_before_mm": round(hmax * 1000, 3),
                           "height_after_mm": round(min(hmax, target) * 1000, 3), "floor_faces": int(top.sum()),
                           "axis_bl": np.round(n, 4).tolist()}
    ctx.info["ps_logo"]["kept_base_height"] = keep
    log(f"polish PS logo: islands {logo} stood {hmax * 1000:.2f} mm over the recess floor -> {min(hmax, target) * 1000:.2f} mm "
        f"(scale x{k:.3f} above the floor, {len(Lv)} verts){' = base (v1) height kept' if keep else ''}")


def dome_sphere(ob, below_top_mm):
    """least-squares sphere through the stick's dome vertices (all verts lower than top - below_top_mm)."""
    P = verts_world(ob)
    z = P[:, 2]
    low = P[z < z.max() - below_top_mm / 1000.0]
    A = np.c_[2 * low, np.ones(len(low))]
    sol, *_ = np.linalg.lstsq(A, (low ** 2).sum(1), rcond=None)
    c, r = sol[:3], math.sqrt(sol[3] + (sol[:3] ** 2).sum())
    resid = np.abs(np.linalg.norm(low - c, axis=1) - r)
    return c, r, resid, low


def step_cap(ctx):
    """The base model's parts sit in closed wells (no open boundary behind a split part), so buttons/D-pad/touchpad
    need no caps. Sticks: a dark backing sphere under each dome fills the well when the dome slides at 20 deg tilt.
    Its radius is r_dome - (L3 press 1.5 mm + 0.3 mm) so the pressed dome never dips under it."""
    core = ctx.parts["body_core_black"]
    m = new_material("well_dark")
    b = principled(m)
    b.inputs["Base Color"].default_value = (0.022, 0.023, 0.03, 1.0)
    b.inputs["Roughness"].default_value = 0.6
    for node in ("stick_left", "stick_right"):
        st = ctx.parts[node]
        c, r, resid, low = dome_sphere(st, ctx.cfg.get("stick_dome_below_top_mm", 6.9))
        rim = low[np.argmax(np.linalg.norm(low[:, :2] - c[:2], axis=1))]
        rim_ang = math.degrees(math.atan2(np.linalg.norm(rim[:2] - c[:2]), rim[2] - c[2]))
        ctx.info[node + "_dome"] = {"centre_gl_mm": bl_to_gl_mm(c).round(2).tolist(), "r_mm": round(r * 1000, 2),
                                    "resid_mm": round(float(resid.mean()) * 1000, 3), "rim_deg": round(rim_ang, 1)}
        log(f"cap {node}: dome sphere centre gl {bl_to_gl_mm(c).round(2).tolist()} r {r * 1000:.2f} mm "
            f"resid {resid.mean() * 1000:.3f} mm, rim at {rim_ang:.1f} deg from the axis")
        rb = r - ctx.cfg.get("stick_backing_inset_mm", 1.8) / 1000.0
        a1 = min(rim_ang + 22.0, 80.0)
        bm = bmesh.new()
        rings, segs = 14, 48
        vs = [[bm.verts.new((c[0], c[1], c[2] + rb))]]
        for i in range(1, rings + 1):
            th = math.radians(a1) * i / rings
            row = []
            for j in range(segs):
                ph = 2 * math.pi * j / segs
                row.append(bm.verts.new((c[0] + rb * math.sin(th) * math.cos(ph), c[1] + rb * math.sin(th) * math.sin(ph),
                                         c[2] + rb * math.cos(th))))
            vs.append(row)
        for j in range(segs):
            bm.faces.new((vs[0][0], vs[1][j], vs[1][(j + 1) % segs]))
        for i in range(1, rings):
            for j in range(segs):
                bm.faces.new((vs[i][j], vs[i + 1][j], vs[i + 1][(j + 1) % segs], vs[i][(j + 1) % segs]))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        me = bpy.data.meshes.new(node + "_well")
        bm.to_mesh(me)
        bm.free()
        for p in me.polygons:
            p.use_smooth = True
        me.materials.append(m)
        uvl = me.uv_layers.new(name="UVMap")      # keeps every primitive with TEXCOORD_0 (uniform attributes)
        w = bpy.data.objects.new(node + "_well", me)
        bpy.context.scene.collection.objects.link(w)
        core = join([core, w], "body_core_black")
        log(f"cap {node}: backing sphere r {rb * 1000:.2f} mm to {a1:.0f} deg ({len(me.polygons)} faces)")
    ctx.parts["body_core_black"] = core


# ---------------------------------------------------------------- pivot rules (common.PIVOT)
def pivot_contract(ctx, node, ob):
    """SDF pivot + orientation (node-local glTF +Y -> Blender local +Z)."""
    n = ctx.contract["by_name"][node]
    p = gl_mm_to_bl(n["pivot_world_mm"])
    cols = np.array(n["world_axes_cols"])
    up_bl = Vector(C.gl_to_bl(cols[:, 1]))
    R = frame_from_up(up_bl) if (up_bl - Vector((0, 0, 1))).length > 1e-6 else Matrix.Identity(3)
    return p, R


def pivot_cap_top_centre(ctx, node, ob):
    """cap centre = bbox centre in plan; press axis = area-weighted normal of the up-facing faces in the top 40 % of
    the cap (the caps are domed/sloped, so a 'top 15 % of verts' fit drifts to one side); origin = where that axis
    leaves the cap (ray-cast from above)."""
    P = verts_world(ob)
    lo, hi = P.min(0), P.max(0)
    me = ob.data
    fn = face_normals_world(ob)
    fc = face_centres_world(ob)
    area = np.empty(len(me.polygons), np.float32)
    me.polygons.foreach_get("area", area)
    # press axis = extrusion axis of the cap's side walls: wall normals are perpendicular to it, so it is the
    # smallest-eigenvalue eigenvector of sum(area * n n^T) over the wall faces (|n_z| < 0.5)
    wall = np.abs(fn[:, 2]) < 0.5
    n = None
    if wall.sum() > 20:
        Mw = (fn[wall, :, None] * fn[wall, None, :] * area[wall, None, None]).sum(0)
        w, V = np.linalg.eigh(Mw)
        if w[0] < 0.15 * w[1]:
            n = V[:, 0] * np.sign(V[2, 0] or 1.0)
    if n is None:
        sel = (fn[:, 2] > 0.8) & (fc[:, 2] > hi[2] - 0.4 * (hi[2] - lo[2]))
        n = (fn[sel] * area[sel, None]).sum(0)
        n = n / np.linalg.norm(n) if sel.any() else np.array([0.0, 0.0, 1.0])
    c = (lo + hi) / 2
    nv = Vector(n.tolist())
    bvh = bvh_of([ob])
    hit = bvh.ray_cast(Vector((c[0], c[1], hi[2])) + nv * 0.02, -nv, 0.05)
    top = hit[0] if hit[0] is not None else Vector((c[0], c[1], hi[2]))
    return top, frame_from_up(nv)


def pivot_rocker_centre(ctx, node, ob):
    arms = [ctx.parts[f"dpad_{d}"] for d in ("up", "down", "left", "right") if f"dpad_{d}" in ctx.parts]
    P = np.concatenate([verts_world(a) for a in arms])
    lo, hi = P.min(0), P.max(0)
    c = (lo + hi) / 2
    return Vector((c[0], c[1], hi[2] - 0.003)), pivot_contract(ctx, node, ob)[1]


def pivot_sphere_fit(ctx, node, ob):
    """stick: sphere fit of the dome; the node frame's up = the stick axis (cap-top normal)."""
    c, r, resid, low = dome_sphere(ob, ctx.cfg.get("stick_dome_below_top_mm", 6.9))
    P = verts_world(ob)
    z = P[:, 2]
    top = P[z > z.max() - 0.0012]
    axis = Vector((top.mean(0) - c).tolist()).normalized()
    if resid.mean() < 0.0004 and 0.006 < r < 0.03:
        return Vector(c.tolist()), frame_from_up(axis)
    todo(f"{node}: dome sphere fit poor (resid {resid.mean() * 1000:.3f} mm, r {r * 1000:.1f}) -> cap top - 18.8 mm")
    return Vector(top.mean(0).tolist()) - axis * 0.0188, frame_from_up(axis)


def pivot_hinge_front_edge(ctx, node, ob):
    """L1/R1: hinge along X, 3.5 mm past the cap toward the player (Blender -Y), at the SDF height."""
    P = verts_world(ob)
    lo, hi = P.min(0), P.max(0)
    p_sdf, _ = pivot_contract(ctx, node, ob)
    off = ctx.cfg.get("l1_hinge_past_cap_mm", 3.5) / 1000.0
    return Vector(((lo[0] + hi[0]) / 2, lo[1] - off, p_sdf.z)), Matrix.Identity(3)


def pivot_hinge_top(ctx, node, ob):
    """L2/R2: pin near the top of the lever, inside the body (base has no pin): SDF hinge, x snapped to the part,
    optional override from build_config.trigger_hinge_gl_mm [y, z]."""
    P = verts_world(ob)
    p_sdf, _ = pivot_contract(ctx, node, ob)
    yz = ctx.cfg.get("trigger_hinge_gl_mm")
    x = (P[:, 0].min() + P[:, 0].max()) / 2
    if yz:
        return gl_mm_to_bl((x * 1000, yz[0], yz[1])), Matrix.Identity(3)
    return Vector((x, p_sdf.y, p_sdf.z)), Matrix.Identity(3)


def pivot_hinge_rear_edge(ctx, node, ob):
    """touchpad: hinge along X at the rear edge (Blender max Y), 1.8 mm under the pad's top."""
    P = verts_world(ob)
    return Vector((0.0, P[:, 1].max(), P[:, 2].max() - 0.0018)), Matrix.Identity(3)


def pivot_part_centre(ctx, node, ob):
    P = verts_world(ob)
    return Vector(((P.min(0) + P.max(0)) / 2).tolist()), pivot_contract(ctx, node, ob)[1]


PIVOT_FN = {"contract": pivot_contract, "cap_top_centre": pivot_cap_top_centre,
            "rocker_centre": pivot_rocker_centre, "sphere_fit": pivot_sphere_fit,
            "hinge_front_edge": pivot_hinge_front_edge, "hinge_top": pivot_hinge_top,
            "hinge_rear_edge": pivot_hinge_rear_edge, "part_centre": pivot_part_centre}


def step_pivots(ctx):
    """set every moving node's origin on its pivot; report the distance to the SDF pivot."""
    piv = {}
    for node, ob in list(ctx.parts.items()):
        rule = ctx.cfg.get("pivots", {}).get(node, C.PIVOT.get(node))
        if not rule or node in C.LIGHT_NODES:
            continue
        p, R = PIVOT_FN[rule](ctx, node, ob)
        set_origin(ob, p, R)
        g = bl_to_gl_mm(p)
        d = float(np.linalg.norm(g - np.array(ctx.contract["by_name"][node]["pivot_world_mm"])))
        up = bl_to_gl_mm(R.col[2]) / 1000.0
        piv[node] = {"rule": rule, "pivot_gl_mm": g.round(2).tolist(), "up_gl": np.round(up, 4).tolist(),
                     "sdf_delta_mm": round(d, 2)}
        log(f"pivot {node:16s} {rule:16s} gl mm {np.round(g, 2).tolist()} up {np.round(up, 3).tolist()} "
            f"(SDF delta {d:.2f} mm)")
    ctx.info["pivots"] = piv
    # empties: actuators from the contract; touch points on the pad surface (pad centre)
    tp = ctx.parts["touchpad"]
    P = verts_world(tp)
    bvh = bvh_of([tp])
    cz = (P[:, 1].min() + P[:, 1].max()) / 2
    hit = bvh.ray_cast(Vector((0.0, cz, 0.08)), Vector((0, 0, -1)), 0.2)
    for node in C.EMPTY_NODES:
        e = bpy.data.objects.new(node, None)
        bpy.context.scene.collection.objects.link(e)
        if node.startswith("touch_point") and hit[0] is not None:
            p = hit[0]
        else:
            p, _ = pivot_contract(ctx, node, None)
        e.matrix_world = Matrix.Translation(p)
        e.empty_display_size = 0.003
        ctx.parts[node] = e
        log(f"empty {node:14s} at gl mm {bl_to_gl_mm(p).round(2).tolist()}")
    # touch map: pad top surface height along z at x = 0 (11 samples, rear -> front), x/z extents of the pad top
    top = P[P[:, 2] > P[:, 2].max() - 0.004]
    xs = (float(top[:, 0].min() * 1000) + 0.6, float(top[:, 0].max() * 1000) - 0.6)
    zs_gl = sorted((-float(P[:, 1].max() * 1000) + 0.6, -float(P[:, 1].min() * 1000) - 0.6))
    table = []
    for z in np.linspace(zs_gl[0], zs_gl[1], 11):
        h = bvh.ray_cast(gl_mm_to_bl((0.0, 60.0, z)), Vector((0, 0, -1)), 0.2)
        if h[0] is not None:
            table.append([round(float(z), 2), round(float(h[0].z * 1000), 2)])
    ctx.info["touch_map"] = {"x_mm": [round(xs[0], 1), round(xs[1], 1)],
                             "z_mm": [round(zs_gl[0] + 53.0, 1), round(zs_gl[1] + 53.0, 1)],
                             "surface_y_mm_by_z": table}
    log("touch map", json.dumps(ctx.info["touch_map"]))


def step_hierarchy(ctx):
    """root `dualsense` at the origin; everything under it; overrides from common.PARENT_OVERRIDES; extras."""
    root = bpy.data.objects.get("dualsense") or bpy.data.objects.new("dualsense", None)
    if root.name not in bpy.context.scene.collection.objects:
        bpy.context.scene.collection.objects.link(root)
    root.matrix_world = Matrix.Identity(4)
    for node, ob in ctx.parts.items():
        par = bpy.data.objects.get(C.PARENT_OVERRIDES.get(node, "dualsense")) or root
        mw = ob.matrix_world.copy()
        ob.parent = par
        ob.matrix_parent_inverse = par.matrix_world.inverted()
        ob.matrix_world = mw
        extras = ctx.contract["by_name"].get(node, {}).get("extras")
        if extras:
            for k, v in extras.items():
                ob[k] = v
    root["units"] = "metres"
    missing = [n for n in C.REQUIRED if not bpy.data.objects.get(n)]
    log("hierarchy done; missing nodes:", missing)


# ---------------------------------------------------------------- materials
def _unlink(nt, sock):
    for lk in list(sock.links):
        nt.links.remove(lk)


def make_opaque(m):
    b = principled(m)
    _unlink(m.node_tree, b.inputs["Alpha"])
    b.inputs["Alpha"].default_value = 1.0
    m.surface_render_method = "DITHERED"


def gloss_copy(base, name, spec, glass=False, const_rough=False):
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = base.copy()
    m.name = name
    b = principled(m)
    if not glass:
        make_opaque(m)
    else:
        m.surface_render_method = "BLENDED"
    if const_rough:
        for s in ("Roughness", "Metallic"):
            _unlink(m.node_tree, b.inputs[s])
        b.inputs["Metallic"].default_value = 0.0
        b.inputs["Roughness"].default_value = spec["roughness"]
    b.inputs["Coat Weight"].default_value = spec.get("coat_weight", 0.0)
    b.inputs["Coat Roughness"].default_value = spec.get("coat_roughness", 0.03)
    b.inputs["IOR"].default_value = spec.get("ior", 1.5)
    return m


def step_materials(ctx):
    """base materials opaque (+ no emissive: the glow is the new light nodes); gloss copies per gloss node."""
    names = ctx.cfg.get("material_names", {})
    base = {}
    pristine = {}
    for tile in ("1011", "1001", "1002"):
        m = bpy.data.materials[tile]
        pristine[tile] = m.copy()                 # keeps the base alpha wiring for the glass shells
        pristine[tile].name = f"_pristine_{tile}"
        m.name = names.get(tile, f"base_{tile}")
        make_opaque(m)
        b = principled(m)
        _unlink(m.node_tree, b.inputs["Emission Color"])
        b.inputs["Emission Strength"].default_value = 0.0
        b.inputs["Emission Color"].default_value = (0, 0, 0, 1)
        base[tile] = m
        log(f"material {tile} -> {m.name} (opaque, no emission)")
    # alpha (glass) per face from the 1001 base colour alpha
    bc = next(n for n in base["1001"].node_tree.nodes if n.type == "TEX_IMAGE" and n.image
              and any(l.to_socket.name == "Base Color" for o in n.outputs for l in o.links))
    alpha_arr = image_array(bc.image, 1024)[:, :, 3]
    use_tx = ctx.cfg.get("use_transmission", False)
    for node, key in C.GLOSS_NODES.items():
        ob = ctx.parts.get(node)
        if not ob:
            continue
        spec = C.MATERIALS[key]
        me = ob.data
        a = sample_uv(alpha_arr[:, :, None], face_uv_centres(ob))[:, 0]
        mi = np.empty(len(me.polygons), np.int32)
        me.polygons.foreach_get("material_index", mi)
        slot_mats = [s.material for s in ob.material_slots]
        new_idx = mi.copy()
        mats = []
        for si, sm in enumerate(slot_mats):
            tile = next((t for t, bm_ in base.items() if bm_ == sm), None)
            stem = key.replace("_glass", "")
            if tile == "1001":
                glass_faces = (mi == si) & (a < 0.5)
                core = gloss_copy(sm, f"{stem}_core", spec, glass=False, const_rough=False)
                mats.append(core)
                new_idx[(mi == si)] = mats.index(core)
                if glass_faces.any():
                    if ctx.cfg.get("polish", {}).get("clear_glass", True):
                        gl = clear_glass_material(f"{stem}_glass")
                    else:                                   # v1: the base texture's 20 % alpha, double-sided
                        gl = gloss_copy(pristine["1001"], f"{stem}_glass", spec, glass=True)
                        gb = principled(gl)
                        _unlink(gl.node_tree, gb.inputs["Emission Color"])
                        gb.inputs["Emission Strength"].default_value = 0.0
                    if use_tx and spec.get("transmission_try"):
                        principled(gl).inputs["Transmission Weight"].default_value = spec["transmission_try"]
                    mats.append(gl)
                    new_idx[glass_faces] = mats.index(gl)
            else:
                cm = gloss_copy(sm, f"{stem}_{tile}", spec, glass=False, const_rough=True)
                mats.append(cm)
                new_idx[mi == si] = mats.index(cm)
        me.materials.clear()
        for m in mats:
            me.materials.append(m)
        me.polygons.foreach_set("material_index", new_idx)
        me.update()
        log(f"gloss {node:12s} -> {[m.name for m in mats]}  glass faces {int((a < 0.5).sum())}")
        if ctx.cfg.get("polish", {}).get("clear_glass", True) and any(m.name.endswith("_glass") for m in mats):
            remove_glass_ceiling(ctx, node, ob, [i for i, m in enumerate(mats) if m.name.endswith("_glass")])
            for m in mats:
                if m.name.endswith("_core"):
                    satin_print_plane(m)


def satin_print_plane(m):
    """the symbol core under a clear cap is the PRINT plane: no clearcoat, satin, low specular. Its own coat +
    glossy texture roughness mirrored the key light and washed the symbols out at 45 deg (diagnostic renders,
    PROGRESS session 7); the gloss belongs to the clear dome above it."""
    if m.get("satin_print"):
        return
    spec = C.MATERIALS["print_plane"]
    b = principled(m)
    for s in ("Roughness", "Metallic"):
        _unlink(m.node_tree, b.inputs[s])
    b.inputs["Metallic"].default_value = 0.0
    b.inputs["Roughness"].default_value = spec["roughness"]
    b.inputs["Coat Weight"].default_value = 0.0
    b.inputs["Specular IOR Level"].default_value = spec["specular_level"]
    m["satin_print"] = True


def clear_glass_material(name):
    """v2 clear cap: constant colour/alpha (C.MATERIALS['clear_glass']), BLEND, single-sided, clearcoat."""
    spec = C.MATERIALS["clear_glass"]
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    b = principled(m)
    b.inputs["Base Color"].default_value = (*spec["base"], 1.0)
    b.inputs["Alpha"].default_value = spec["alpha"]
    b.inputs["Roughness"].default_value = spec["roughness"]
    b.inputs["Metallic"].default_value = 0.0
    b.inputs["Coat Weight"].default_value = spec["coat_weight"]
    b.inputs["Coat Roughness"].default_value = spec["coat_roughness"]
    b.inputs["IOR"].default_value = spec["ior"]
    m.surface_render_method = "BLENDED"
    m.use_backface_culling = True                  # glTF doubleSided false: no second veil from the far side
    return m


def remove_glass_ceiling(ctx, node, ob, glass_idx):
    """The base's clear cap is a closed cup over the symbol core; its inner ceiling (down-facing faces in the upper
    half of the glass island) sits ~0.05 mm over the core top: a second milky layer + near-coplanar faces that clip
    the symbol at grazing angles. Delete the ceiling (the core top is the print plane under the clear dome)."""
    me = ob.data
    mi = np.empty(len(me.polygons), np.int32)
    me.polygons.foreach_get("material_index", mi)
    g = np.isin(mi, glass_idx)
    if not g.any():
        return
    fn = np.empty(len(me.polygons) * 3, np.float32)
    me.polygons.foreach_get("normal", fn)
    fn = fn.reshape(-1, 3)                          # object-local: +Z = the button's press axis (step_pivots frame)
    fc = np.empty(len(me.polygons) * 3, np.float32)
    me.polygons.foreach_get("center", fc)
    fc = fc.reshape(-1, 3)
    # ceiling = down-facing glass faces with the symbol core's top right under them (ray along local -Z < 0.5 mm)
    core_f = [p for p in me.polygons if not g[p.index] and p.normal.z > 0.5]
    verts = [v.co.copy() for v in me.vertices]
    cbvh = BVHTree.FromPolygons(verts, [list(p.vertices) for p in core_f]) if core_f else None
    cand = np.nonzero(g & (fn[:, 2] < -0.5))[0]
    ceil = np.zeros(len(g), bool)
    gaps = []
    for i in cand:
        if cbvh is None:
            break
        hit = cbvh.ray_cast(Vector(fc[i].tolist()), Vector((0, 0, -1)), 0.0005)
        if hit[0] is not None:
            ceil[i] = True
            gaps.append(hit[3])
    gap = float(np.median(gaps)) * 1000 if gaps else None
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.faces.ensure_lookup_table()
    idx = np.nonzero(ceil)[0]
    bmesh.ops.delete(bm, geom=[bm.faces[i] for i in idx], context="FACES")
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
    bm.to_mesh(me)
    bm.free()
    me.update()
    ctx.info.setdefault("glass_ceiling", {})[node] = {"faces_removed": int(ceil.sum()),
                                                     "gap_to_core_mm": None if gap is None else round(gap, 3)}
    log(f"glass {node:12s}: removed {int(ceil.sum())} inner-ceiling faces (gap to the symbol core was "
        f"{'?' if gap is None else f'{gap:.3f}'} mm)")


# ---------------------------------------------------------------- v3: taller face buttons
def _bin_min(theta, h, nbins):
    """min h per angular bin (circular), empty bins filled from the nearest filled neighbour."""
    b = (theta / (2 * math.pi) * nbins).astype(int) % nbins
    out = np.full(nbins, np.nan)
    for k in range(nbins):
        s = b == k
        if s.any():
            out[k] = h[s].min()
    ok = np.nonzero(~np.isnan(out))[0]
    for k in np.nonzero(np.isnan(out))[0]:
        d = np.minimum(np.abs(ok - k), nbins - np.abs(ok - k))
        out[k] = out[ok[np.argmin(d)]]
    return out


def step_face_raise(ctx):
    """v3 (owner addendum 2): the face-button caps stand taller so their side walls and top edge carry the gloss like
    the D-pad keys. Per face button, in the node frame (+Z = press axis, origin = cap top centre, step_pivots):
      * clear cap (glass): every vertex moves up raise_mm EXCEPT its foot ring (within glass_foot_keep_mm of the
        glass bottom at that angle) -> the vertical glass wall is stretched downward to its old foot (~ the shell lip),
        top + rounded edge move rigidly (edge profile, custom normals and the open v2 cup are unchanged);
      * symbol core: moves up rigidly (print plane, UVs -> symbols unchanged, still 0.05 mm under the cap top); its
        outer band (core_inset_band_mm) is compressed radially by core_inset_mm so the raised core wall sits just
        INSIDE the stretched glass wall (they were at the same radius: coplanar = z-fight). Symbols are inside the
        untouched centre;
      * the 1011 well skirt stays (the shell/well relation is unchanged; the cap's foot never moves at rest).
    The node origin follows the cap top (pivot rule cap_top_centre); extras.motion (1 mm press) is unchanged."""
    cfg = ctx.cfg.get("polish", {}).get("face_raise", {})
    d = cfg.get("raise_mm", 0.0) / 1000.0
    if d <= 0:
        log("face_raise: raise_mm 0 -> skipped")
        return
    keep = cfg.get("glass_foot_keep_mm", 0.08) / 1000.0
    inset = cfg.get("core_inset_mm", 0.25) / 1000.0
    band = cfg.get("core_inset_band_mm", 0.8) / 1000.0
    nb = int(cfg.get("angle_bins", 72))
    info = {"raise_mm": round(d * 1000, 3), "nodes": {}}
    for node in C.FACE_BUTTONS:
        ob = ctx.parts[node]
        me = ob.data
        mats = [s.material.name if s.material else "" for s in ob.material_slots]
        nv = len(me.vertices)
        co = np.empty(nv * 3, np.float32)
        me.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3).astype(np.float64)
        is_g = np.zeros(nv, bool)
        is_c = np.zeros(nv, bool)
        for p in me.polygons:
            m = mats[p.material_index]
            if m.endswith("_glass"):
                is_g[list(p.vertices)] = True
            elif m.endswith("_core"):
                is_c[list(p.vertices)] = True
        shared = int((is_g & is_c).sum())
        if shared:
            todo(f"face_raise {node}: {shared} verts shared by glass and core faces (treated as glass)")
            is_c &= ~is_g
        r = np.hypot(co[:, 0], co[:, 1])
        th = np.arctan2(co[:, 1], co[:, 0]) % (2 * math.pi)
        # glass foot = lowest glass vertex per angle among the outer-wall vertices
        rg = r[is_g].max()
        wall = is_g & (r > rg - 0.00015)
        foot = _bin_min(th[wall], co[wall, 2], nb)
        fb = (th / (2 * math.pi) * nb).astype(int) % nb
        g_keep = wall & (co[:, 2] < foot[fb] + keep)
        g_move = is_g & ~g_keep
        # core: rigid raise + radial compression of the outer band so its wall clears the glass wall
        rc = r[is_c].max()
        ra = rc - band
        k = (rc - inset - ra) / (rc - ra)
        outer = is_c & (r > ra)
        scale = np.ones(nv)
        scale[outer] = (ra + (r[outer] - ra) * k) / r[outer]
        co[outer, 0] *= scale[outer]
        co[outer, 1] *= scale[outer]
        co[g_move | is_c, 2] += d
        me.vertices.foreach_set("co", co.astype(np.float32).ravel())
        me.update()
        # origin follows the cap top (cap_top_centre rule); geometry stays put in the world
        R = ob.matrix_world.to_3x3().normalized()
        set_origin(ob, ob.matrix_world @ Vector((0.0, 0.0, d)), R)
        g = bl_to_gl_mm(ob.matrix_world.translation)
        if "pivots" in ctx.info and node in ctx.info["pivots"]:
            ctx.info["pivots"][node]["pivot_gl_mm"] = g.round(2).tolist()
            ctx.info["pivots"][node]["raised_mm"] = round(d * 1000, 3)
        rec = {"glass_verts_moved": int(g_move.sum()), "glass_foot_kept": int(g_keep.sum()),
               "core_verts": int(is_c.sum()), "core_inset_verts": int(outer.sum()),
               "glass_r_mm": round(rg * 1000, 3), "core_r_mm": round(rc * 1000, 3),
               "core_r_after_mm": round((rc - inset) * 1000, 3),
               "foot_h_mm": [round(float(foot.min()) * 1000, 2), round(float(foot.max()) * 1000, 2)],
               "pivot_gl_mm": g.round(2).tolist()}
        info["nodes"][node] = rec
        log(f"face_raise {node:12s} +{d * 1000:.2f} mm: glass {rec['glass_verts_moved']} moved / "
            f"{rec['glass_foot_kept']} foot kept (foot h {rec['foot_h_mm']} mm), core {rec['core_verts']} "
            f"(outer {rec['core_inset_verts']} inset "
            f"{inset * 1000:.2f} mm: r {rc * 1000:.3f} -> {(rc - inset) * 1000:.3f} vs glass {rg * 1000:.3f}), "
            f"pivot gl {rec['pivot_gl_mm']}")
    ctx.info["face_raise"] = info
    if "protrusion_after_mm" in cfg:
        info["protrusion_after_mm"] = cfg["protrusion_after_mm"]


# ---------------------------------------------------------------- v4: face-button gloss (owner feedback)
def step_face_gloss(ctx):
    """v4 (owner: "the glass/gloss effect still isn't as good as on the D-pad"). Section of v3 (work/v4/keysec_v3):
    the D-pad is a thin glass film 0.15-0.25 mm over a white core whose top edge is rounded (~0.5 mm) - the glossy
    rim is the white rounded edge seen through the film. A face button is a thick clear dome over a flat symbol core
    whose square rim sits 1.0-1.3 mm under the glass: through the dome's rounded edge you look into the dark gap
    around the core (a grey ring, no white highlight). Per face button, node frame (+Z = press axis):
      * lift the core's top toward the glass so the gap is gap_mm everywhere (per vertex: ray up to the glass); the
        core wall stretches over its upper taper_mm (wall foot, skirt and well untouched); symbols ride on the top
        plane (UVs unchanged, still under the glass);
      * round the core's top rim with a fillet of fillet_mm (the existing rim rings are re-spaced on a quarter arc:
        no new geometry), then smooth custom normals on the reshaped core verts (the glass keeps its own).
    Motion, pivots and the glass are unchanged."""
    cfg = ctx.cfg.get("polish", {}).get("face_gloss", {})
    if not cfg or not cfg.get("enabled", True):
        log("face_gloss: off")
        return
    G = cfg.get("gap_mm", 0.38) / 1000.0
    R = cfg.get("fillet_mm", 0.42) / 1000.0
    taper = cfg.get("taper_mm", 1.0) / 1000.0
    nb = int(cfg.get("angle_bins", 72))
    info = {"gap_mm": round(G * 1000, 3), "fillet_mm": round(R * 1000, 3), "nodes": {}}
    for node in C.FACE_BUTTONS:
        ob = ctx.parts[node]
        me = ob.data
        mats = [sl.material.name if sl.material else "" for sl in ob.material_slots]
        nv = len(me.vertices)
        co = np.empty(nv * 3, np.float32)
        me.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3).astype(np.float64)
        is_g = np.zeros(nv, bool)
        is_c = np.zeros(nv, bool)
        gfaces = []
        for p in me.polygons:
            m = mats[p.material_index]
            if m.endswith("_glass"):
                is_g[list(p.vertices)] = True
                gfaces.append(list(p.vertices))
            elif m.endswith("_core"):
                is_c[list(p.vertices)] = True
        is_c &= ~is_g
        gbvh = BVHTree.FromPolygons([Vector(v) for v in co], gfaces)
        r = np.hypot(co[:, 0], co[:, 1])
        th = np.arctan2(co[:, 1], co[:, 0]) % (2 * math.pi)
        fb = (th / (2 * math.pi) * nb).astype(int) % nb
        ci = np.nonzero(is_c)[0]
        # rim per angle bin: outer radius rc and top height zr of the core
        rc = np.full(nb, np.nan)
        zr = np.full(nb, np.nan)
        for k in range(nb):
            s_ = ci[fb[ci] == k]
            if len(s_):
                rc[k] = r[s_].max()
                zr[k] = co[s_[r[s_] > rc[k] - 0.00004], 2].max()
        ok = np.nonzero(np.isfinite(rc))[0]
        for k in np.nonzero(~np.isfinite(rc))[0]:
            j = ok[np.argmin(np.minimum(np.abs(ok - k), nb - np.abs(ok - k)))]
            rc[k], zr[k] = rc[j], zr[j]
        # 1) lift: top verts (z >= rim z - 0.05 mm) by their own gap to the glass, wall verts by their bin's rim lift
        vn0 = np.zeros((nv, 3))
        for p in me.polygons:
            if mats[p.material_index].endswith("_core"):
                for v in p.vertices:
                    vn0[v] += np.array(p.normal) * p.area
        vnz = vn0[:, 2] / (np.linalg.norm(vn0, axis=1) + 1e-12)
        # the print plane = every up-facing core vertex near the top (the plane is tilted against the press axis on
        # some keys, so "at or above the rim height of its angle bin" missed part of it and the lift bent the symbols)
        top = is_c & (vnz > 0.5) & (co[:, 2] > zr.min() - 0.0008)
        # gap to the glass straight above every top vertex, then ONE smooth lift field L(x, y) = c0 + c1 x + c2 y +
        # c3 (x^2 + y^2) fitted to (gap - G) and shifted down so no vertex ends closer than G: the print surface stays
        # smooth (a per-vertex lift made it lumpy and bent the symbols)
        ti = np.nonzero(top)[0]
        gaps = np.full(len(ti), np.nan)
        for j, i in enumerate(ti):
            hit = gbvh.ray_cast(Vector(co[i].tolist()), Vector((0, 0, 1)), 0.004)
            if hit[0] is not None:
                gaps[j] = hit[3]
        ok_ = np.isfinite(gaps)
        X = co[ti, 0]
        Y = co[ti, 1]
        A = np.c_[np.ones(len(ti)), X, Y, X * X + Y * Y]
        coef = np.linalg.lstsq(A[ok_], gaps[ok_] - G, rcond=None)[0]
        Lfit = A @ coef
        shift = max(0.0, float(np.max(Lfit[ok_] - (gaps[ok_] - G))))
        coef[0] -= shift

        def Lxy(x, y, coef=coef):
            return coef[0] + coef[1] * x + coef[2] * y + coef[3] * (x * x + y * y)
        lift = np.zeros(nv)
        lift[ti] = np.maximum(0.0, Lxy(X, Y))
        # rim lift per angle bin = the field at the rim
        ang = (np.arange(nb) + 0.5) / nb * 2 * math.pi
        rim_lift = np.maximum(0.0, Lxy(rc * np.cos(ang), rc * np.sin(ang)))
        wall = is_c & ~top
        depth = np.clip((zr[fb] - co[:, 2]) / taper, 0, 1)
        lift[wall] = rim_lift[fb[wall]] * (1 - depth[wall])
        co[:, 2] += lift
        zr2 = zr + rim_lift
        # 2) rim fillet: path coordinate s along (top band -> corner -> wall band), mapped onto a quarter arc
        moved = np.zeros(nv, bool)
        rcv, zrv = rc[fb], zr2[fb]
        tb = is_c & (co[:, 2] >= zrv - 0.00005) & (r > rcv - R)
        wb = is_c & ~tb & (r > rcv - 0.00006) & (co[:, 2] > zrv - R)
        s_par = np.where(tb, r - (rcv - R), np.where(wb, R + (zrv - co[:, 2]), np.nan))
        sel = tb | wb
        phi = np.clip(s_par[sel] / (2 * R), 0, 1) * (math.pi / 2)
        rn = rcv[sel] - R + R * np.sin(phi)
        zn = zrv[sel] - R + R * np.cos(phi)
        sc = rn / np.maximum(r[sel], 1e-9)
        co[sel, 0] *= sc
        co[sel, 1] *= sc
        co[sel, 2] = zn
        moved |= sel
        moved |= lift > 1e-7
        # clearance: no core vertex closer than min_clear_mm to the glass (QA z-fight eps 0.2 mm) -> lower it
        mc = cfg.get("min_clear_mm", 0.25) / 1000.0
        pushed = 0
        for i in np.nonzero(moved)[0]:
            for _ in range(8):
                d_ = gbvh.find_nearest(Vector(co[i].tolist()))[3]
                if d_ is None or d_ >= mc:
                    break
                co[i, 2] -= (mc - d_) + 0.00001
                pushed += 1
        me.vertices.foreach_set("co", co.astype(np.float32).ravel())
        me.update()
        # 3) normals: smooth (area-weighted, core faces only) on the moved core verts; every other corner keeps its
        #    current (custom) normal
        cn = np.empty(len(me.loops) * 3, np.float32)
        me.corner_normals.foreach_get("vector", cn)
        cn = cn.reshape(-1, 3)
        vn = np.zeros((nv, 3))
        for p in me.polygons:
            if mats[p.material_index].endswith("_core"):
                n_ = np.array(p.normal) * p.area
                for v in p.vertices:
                    vn[v] += n_
        vn /= np.linalg.norm(vn, axis=1)[:, None] + 1e-12
        # only the re-profiled rim gets new normals; the print plane keeps the base's custom normals (recomputing them
        # from its symbol-edge triangulation made the strokes shade wavy; the lift field tilts it < 3 deg)
        refit = np.zeros(nv, bool)
        refit[np.nonzero(sel)[0]] = True
        for p in me.polygons:
            if mats[p.material_index].endswith("_core"):
                for li in p.loop_indices:
                    v = me.loops[li].vertex_index
                    if refit[v]:
                        cn[li] = vn[v]
        me.normals_split_custom_set([tuple(n_) for n_ in cn])
        me.update()
        # clearance to the glass after the change (min over the moved verts, straight up + nearest)
        dmin = min((gbvh.find_nearest(Vector(co[i].tolist()))[3] for i in np.nonzero(moved)[0]), default=None)
        rec = {"lift_field_mm": {"c0": round(coef[0] * 1000, 3), "cx": round(coef[1], 4), "cy": round(coef[2], 4),
                                 "c_r2_per_mm": round(coef[3] / 1000, 4)},
               "core_verts_moved": int(moved.sum()), "rim_lift_mm": [round(float(rim_lift.min()) * 1000, 3),
                                                                     round(float(rim_lift.max()) * 1000, 3)],
               "top_lift_mm_max": round(float(lift[top].max()) * 1000, 3), "fillet_verts": int(sel.sum()),
               "min_clearance_to_glass_mm": None if dmin is None else round(dmin * 1000, 3), "clearance_pushes": pushed}
        info["nodes"][node] = rec
        log(f"face_gloss {node:12s}: core lifted (rim {rec['rim_lift_mm']} mm, top max {rec['top_lift_mm_max']} mm) to a "
            f"{G * 1000:.2f} mm gap, rim fillet r {R * 1000:.2f} mm on {rec['fillet_verts']} verts, min clearance to the "
            f"glass {rec['min_clearance_to_glass_mm']} mm")
    ctx.info["face_gloss"] = info


# ---------------------------------------------------------------- lights
def make_light_material(name):
    spec = C.MATERIALS[name]
    m = new_material(name)
    b = principled(m)
    b.inputs["Base Color"].default_value = (*spec["base"], 1.0)
    b.inputs["Roughness"].default_value = spec["roughness"]
    b.inputs["Emission Color"].default_value = (*spec["emissive"], 1.0)
    b.inputs["Emission Strength"].default_value = spec["strength"] if max(spec["emissive"]) > 0 else 0.0
    if spec.get("extras"):
        for k, v in spec["extras"].items():
            m[k] = v
    return m


def _light_node(ctx, node, ob):
    ob.data.materials.clear()
    ob.data.materials.append(make_light_material(node))
    # light nodes keep their faces but drop every other material index
    mi = np.zeros(len(ob.data.polygons), np.int32)
    ob.data.polygons.foreach_set("material_index", mi)
    ob.data.update()
    p, R = pivot_part_centre(ctx, node, ob)
    set_origin(ob, p, R)
    par = bpy.data.objects.get(C.PARENT_OVERRIDES.get(node, "dualsense"))
    mw = ob.matrix_world.copy()
    ob.parent = par
    ob.matrix_parent_inverse = par.matrix_world.inverted()
    ob.matrix_world = mw
    for k, v in (ctx.contract["by_name"][node].get("extras") or {}).items():
        ob[k] = v
    ctx.parts[node] = ob
    d = float(np.linalg.norm(bl_to_gl_mm(p) - np.array(ctx.contract["by_name"][node]["pivot_world_mm"])))
    log(f"light {node:15s} {len(ob.data.polygons):4d} faces, centre gl {bl_to_gl_mm(p).round(2).tolist()} "
        f"(SDF delta {d:.2f} mm)")


def step_lights(ctx):
    # 1. lightbars: already split (emissive UV faces of the touchpad surround) -> own material
    for node in ("lightbar_left", "lightbar_right"):
        if node in ctx.parts:
            _light_node(ctx, node, ctx.parts[node])
        else:
            todo(f"{node} missing (split rule)")
    # 2. mute LED = the top faces of the mute button cap (1001 faces facing up within 0.35 mm of the top)
    mute = ctx.parts["btn_mute"]
    fc = face_centres_world(mute)
    fn = face_normals_world(mute)
    zt = fc[:, 2].max()
    mi = np.empty(len(mute.data.polygons), np.int32)
    mute.data.polygons.foreach_get("material_index", mi)
    m1001 = [i for i, s in enumerate(mute.material_slots) if s.material and s.material.name.endswith("1001")]
    # whole up-facing top of the cap (normal only: a height cut zig-zags across the domed top's triangles)
    sel = (fn @ np.array([0, 0, 1.0]) > ctx.cfg.get("mute_led_min_normal_z", 0.5)) & np.isin(mi, m1001) \
        & (fc[:, 2] > zt - 0.0015)
    led = split_faces(mute, sel, "mute_led")
    _light_node(ctx, "mute_led", led)
    # 3. player LEDs: conformal strips in the slit under the touchpad's front lip
    cfg = ctx.cfg.get("player_led", {})
    core = ctx.parts["body_core_black"]
    bvh = bvh_of([core])
    tp = verts_world(ctx.parts["touchpad"])
    pad_front_gl_z = -tp[:, 1].min() * 1000
    z_led = cfg.get("z_gl_mm") or pad_front_gl_z + cfg.get("z_after_pad_mm", 1.0)
    W, H = cfg.get("size_mm", [2.2, 0.55])
    pitch = cfg.get("pitch_mm", 3.0)
    prof = []
    for z in np.arange(pad_front_gl_z - 1.0, pad_front_gl_z + 4.01, 0.25):
        h = bvh.ray_cast(gl_mm_to_bl((0.0, 60.0, z)), Vector((0, 0, -1)), 0.2)
        prof.append((round(float(z), 2), round(float(h[0].z * 1000), 2) if h[0] else None))
    log("core profile at x=0 (gl z, surface y) in front of the pad:", prof)
    for i in range(5):
        node = f"player_led_{i}"
        x = (i - 2) * pitch
        ob, miss = conformal_patch(node, bvh, (x, 0.0, z_led), (1, 0, 0), (0, 0, 1), (W, H), (0, -1, 0),
                                   cfg.get("offset_mm", 0.05), n=(8, 2), uv=True)
        if miss:
            todo(f"{node}: {miss} rays missed the core")
        _light_node(ctx, node, ob)
    ctx.info["player_led"] = {"z_gl_mm": round(float(z_led), 2), "pad_front_gl_z": round(float(pad_front_gl_z), 2),
                              "size_mm": [W, H], "pitch_mm": pitch}


# ---------------------------------------------------------------- v2 polish: light UVs, fade map, glow helpers
FADE = {"hold_after_corner": 0.08, "floor": 0.15,
        # v4 (owner, box a): the real light fades out soon after it wraps the top corner; the rear centre is dark
        "top_full_mm": 1.5, "top_dark_mm": 9.0}
LIGHTBAR_LEN_MM = 57.5            # strip length (lightbar_uv measures it; fade_curve needs it before the first strip)


def _dijkstra(nv, edges, lens, seeds):
    import heapq
    adj = [[] for _ in range(nv)]
    for (a, b), l in zip(edges, lens):
        adj[a].append((b, l))
        adj[b].append((a, l))
    d = np.full(nv, np.inf)
    h = []
    for s in seeds:
        d[s] = 0.0
        h.append((0.0, int(s)))
    heapq.heapify(h)
    while h:
        dv, v = heapq.heappop(h)
        if dv > d[v]:
            continue
        for w, l in adj[v]:
            if dv + l < d[w]:
                d[w] = dv + l
                heapq.heappush(h, (d[w], w))
    return d


def fade_curve(u, u_corner, length_mm=None):
    """lightbar intensity along the strip. u = 0 top end (touchpad top centre, x = 0), 1 = bottom end.
    v4: dark along the rear/top edge, rising from top_dark_mm before the top corner to full at top_full_mm before it
    (the light only shows a little past the corner, owner photo + box a); full down the side to just past the corner,
    then the v2 fade toward the bottom of the touchpad curve."""
    L = length_mm or LIGHTBAR_LEN_MM
    u = np.asarray(u, float)
    u0 = min(u_corner + FADE["hold_after_corner"], 0.9)
    t = np.clip((u - u0) / (1.0 - u0), 0, 1)
    side = 1.0 - (1.0 - FADE["floor"]) * t * t * (3 - 2 * t)
    a, b_ = u_corner - FADE["top_dark_mm"] / L, u_corner - FADE["top_full_mm"] / L
    k = np.clip((u - a) / (b_ - a), 0, 1)
    return side * k * k * (3 - 2 * k)


def lightbar_uv(ctx, node, ob):
    """TEXCOORD_0 of a lightbar strip: u = arc length from the top end (x = 0, the touchpad's top centre) / total,
    v = across (0 = touchpad side, 1 = outer side). Blender stores v' = 1 - v (the glTF exporter flips V).
    Returns the per-vertex (u, v), world positions, the corner u and the centreline samples for the glow."""
    me = ob.data
    P = verts_world(ob)
    E = np.array([e.vertices[:] for e in me.edges])
    lens = np.linalg.norm(P[E[:, 0]] - P[E[:, 1]], axis=1)
    seeds = np.nonzero(np.abs(P[:, 0]) < np.abs(P[:, 0]).min() + 0.0004)[0]
    d = _dijkstra(len(P), E, lens, seeds)
    u = d / d.max()
    # boundary verts (edges with one face) -> inner (closest to the touchpad) / outer per u bin
    nf = np.zeros(len(E), int)
    ek = {tuple(sorted(e.vertices)): i for i, e in enumerate(me.edges)}
    for p in me.polygons:
        for k in p.edge_keys:
            nf[ek[tuple(sorted(k))]] += 1
    bverts = np.unique(E[nf == 1].ravel())
    bverts = bverts[(u[bverts] > 0.02) & (u[bverts] < 0.98)]
    tp_bvh = bvh_of([ctx.parts["touchpad"]])
    dtp = np.array([(tp_bvh.find_nearest(Vector(P[i]))[3] or 1.0) for i in bverts])
    inner, outer = [], []
    bins = np.minimum((u[bverts] * 24).astype(int), 23)
    for b in np.unique(bins):
        s = bins == b
        med = np.median(dtp[s])
        inner += bverts[s][dtp[s] <= med].tolist()
        outer += bverts[s][dtp[s] > med].tolist()
    di = _dijkstra(len(P), E, lens, inner)
    do = _dijkstra(len(P), E, lens, outer)
    v = np.where(np.isfinite(di + do), di / np.maximum(di + do, 1e-9), 0.5)
    lay = me.uv_layers[0] if me.uv_layers else me.uv_layers.new(name="UVMap")
    for p in me.polygons:
        for li in p.loop_indices:
            vi = me.loops[li].vertex_index
            lay.data[li].uv = (float(u[vi]), 1.0 - float(v[vi]))
    # centreline (48 samples): mean of the middle third across, normal = mean face normal nearby
    fn = face_normals_world(ob)
    fcu = np.array([u[list(p.vertices)].mean() for p in me.polygons])
    cl = []
    is_out = np.isin(np.arange(len(P)), outer)
    is_in = np.isin(np.arange(len(P)), inner)

    def _win(mask_fn):
        for w in (0.025, 0.05, 0.08, 0.12, 0.2):         # widen until non-empty (the ends have few verts)
            m = mask_fn(w)
            if m.any():
                return m
        return None
    for k in range(49):
        uk = k / 48
        sel = _win(lambda w: (np.abs(u - uk) < w) & (v > 0.3) & (v < 0.7))
        if sel is None:
            sel = _win(lambda w: np.abs(u - uk) < w)
        c = P[sel].mean(0)
        fs = _win(lambda w: np.abs(fcu - uk) < w)
        n = fn[fs].mean(0)
        n /= np.linalg.norm(n)
        so = _win(lambda w: is_out & (np.abs(u - uk) < w))
        si = _win(lambda w: is_in & (np.abs(u - uk) < w))
        o_dir = (P[so].mean(0) - P[si].mean(0)) if so is not None and si is not None else None
        half = (np.linalg.norm(o_dir) / 2) if o_dir is not None else 0.0013
        cl.append({"u": uk, "c": c, "n": n, "out": o_dir, "half": half})
    assert all(np.isfinite(q["c"]).all() and np.isfinite(q["n"]).all() for q in cl), "lightbar centreline NaN"
    # smooth the centreline (window 7 samples ~ 8 mm; the mid-band means wobble with the triangulation)
    def _sm(A, k=3):
        A = np.asarray(A, float)
        Ap = np.concatenate([A[:1].repeat(k, 0), A, A[-1:].repeat(k, 0)])
        return np.array([Ap[i:i + 2 * k + 1].mean(0) for i in range(len(A))])
    Cs, Ns = _sm([q["c"] for q in cl]), _sm([q["n"] for q in cl])
    Hs = _sm([[q["half"]] for q in cl])[:, 0]
    for q, c_, n_, h_ in zip(cl, Cs, Ns, Hs):
        q["c"], q["n"], q["half"] = c_, n_ / np.linalg.norm(n_), h_
    # corner = first u where the strip's tangent turns more along Blender Y than X (top edge -> side)
    T = np.gradient(np.array([q["c"] for q in cl]), axis=0)
    turn = np.nonzero(np.abs(T[:, 1]) > np.abs(T[:, 0]))[0]
    u_corner = float(cl[int(turn[0])]["u"]) if len(turn) else 0.5
    length = float(d.max() * 1000)
    ctx.info.setdefault("lightbar_uv", {})[node] = {"length_mm": round(length, 2), "u_corner": round(u_corner, 3),
                                                   "width_mm": round(float(np.median([q['half'] for q in cl]) * 2000), 2)}
    log(f"lightbar uv {node}: strip {length:.1f} mm, corner at u {u_corner:.3f}, "
        f"width {np.median([q['half'] for q in cl]) * 2000:.2f} mm, inner/outer boundary verts {len(inner)}/{len(outer)}")
    return u_corner, length, cl


def fade_image(u_corner, length_mm=None):
    """256 x 4 sRGB greyscale emissive map along u (shared by both lightbar materials)."""
    name = "lightbar_fade"
    img = bpy.data.images.get(name) or bpy.data.images.new(name, 256, 4, alpha=False)
    f = fade_curve((np.arange(256) + 0.5) / 256, u_corner, length_mm)
    s = np.where(f <= 0.0031308, f * 12.92, 1.055 * f ** (1 / 2.4) - 0.055)
    px = np.ones((4, 256, 4), np.float32)
    px[..., 0] = px[..., 1] = px[..., 2] = s[None, :]
    img.pixels.foreach_set(px.ravel())
    path = os.path.join(C.WORK_DIR, "tex", "lightbar_fade.png")
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    img.filepath = path
    img.colorspace_settings.name = "sRGB"
    return img


def add_fade_map(mat, img):
    """Emission Color = fade map x the light colour (exporter: emissiveTexture + emissiveFactor)."""
    nt = mat.node_tree
    b = principled(mat)
    col = tuple(b.inputs["Emission Color"].default_value)
    t = nt.nodes.new("ShaderNodeTexImage")
    t.image = img
    t.extension = "EXTEND"
    t.interpolation = "Linear"
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs["Factor"].default_value = 1.0
    nt.links.new(t.outputs["Color"], mix.inputs[6])
    mix.inputs[7].default_value = col
    nt.links.new(mix.outputs[2], b.inputs["Emission Color"])


def glow_material(name):
    """invisible placeholder (BLEND, alpha 0) that carries COLOR_0 into the GLB (the exporter writes vertex colours
    only when a material reads them). The viewer swaps in an additive material: colour = light x COLOR_0."""
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    nt = m.node_tree
    b = principled(m)
    ca = nt.nodes.new("ShaderNodeVertexColor")
    ca.layer_name = "glow"
    nt.links.new(ca.outputs["Color"], b.inputs["Base Color"])
    b.inputs["Alpha"].default_value = 0.0
    b.inputs["Roughness"].default_value = 1.0
    m.surface_render_method = "BLENDED"
    m.use_backface_culling = True
    m["glow"] = True
    return m


def glow_object(name, verts, faces, inten, parent_name, extras):
    assert np.isfinite(np.asarray(verts, float)).all(), f"{name}: non-finite glow vertices"
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(v) for v in verts], [], faces)
    me.update()
    for p in me.polygons:
        p.use_smooth = True
    lay = me.uv_layers.new(name="UVMap")
    uvs = extras.pop("_uv", None)
    if uvs is not None:
        for p in me.polygons:
            for li in p.loop_indices:
                lay.data[li].uv = uvs[me.loops[li].vertex_index]
    ca = me.color_attributes.new("glow", "FLOAT_COLOR", "POINT")
    col = np.ones((len(verts), 4), np.float32)
    col[:, :3] = np.clip(np.asarray(inten, np.float32), 0, 1)[:, None]
    ca.data.foreach_set("color", col.ravel())
    me.materials.append(glow_material(name))
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    P = np.asarray(verts)
    set_origin(ob, Vector(((P.min(0) + P.max(0)) / 2).tolist()))
    par = bpy.data.objects.get(C.PARENT_OVERRIDES.get(name, "dualsense"))
    mw = ob.matrix_world.copy()
    ob.parent = par
    ob.matrix_parent_inverse = par.matrix_world.inverted()
    ob.matrix_world = mw
    for k, v in extras.items():
        ob[k] = v
    return ob


def _grid_faces(nu, nv):
    f = []
    for i in range(nu - 1):
        for j in range(nv - 1):
            a = i * nv + j
            f.append((a, a + nv, a + nv + 1, a + 1))
    return f


def step_glow(ctx):
    """lightbar UVs + fade map; additive glow helper meshes for the lightbars, player LEDs and the mute LED.
    Offset 0.25 mm over the surface: clear of the QA z-fight epsilon (0.2 mm); additive + no depth write anyway."""
    cfg = ctx.cfg.get("polish", {}).get("glow", {})
    off = cfg.get("offset_mm", 0.25) / 1000.0
    surf = [ctx.parts[n] for n in ("touchpad", "body_core_black", "body_shell_white", "lightbar_left", "lightbar_right")]
    bvh = bvh_of(surf)
    img = None
    for node in ("lightbar_left", "lightbar_right"):
        ob = ctx.parts[node]
        u_corner, length, cl = lightbar_uv(ctx, node, ob)
        if img is None:
            img = fade_image(u_corner, length)
            ctx.info["lightbar_fade"] = {"u_corner": round(u_corner, 3), "length_mm": round(length, 2), **FADE}
        add_fade_map(ob.material_slots[0].material, img)
        fade = {"curve": ("0 along the rear/top edge up to top_dark_mm before the top corner, smoothstep to 1 at "
                          "top_full_mm before it; 1 to u_corner + hold_after_corner, then smoothstep down to floor at u = 1"),
                "u_corner": round(u_corner, 3), "hold_after_corner": FADE["hold_after_corner"], "floor": FADE["floor"],
                "top_dark_mm": FADE["top_dark_mm"], "top_full_mm": FADE["top_full_mm"],
                "baked_in": "emissiveTexture (lightbar_fade.png, 256 x 4, sampled along u); the app colour multiplies it"}
        ob["uv"] = {"u": "along the strip: 0 = top end (touchpad top edge at x = 0), 1 = bottom end of the side curve",
                    "v": "across: 0 = touchpad side, 1 = outer side", "length_mm": round(length, 2),
                    "u_corner": round(u_corner, 3)}
        ob["fade"] = fade
        ob["glow"] = f"{node}_glow"
        # glow strip: conformal band across the centreline (touchpad side wider: the light bleeds onto the pad edge)
        w_in, w_out = cfg.get("lightbar_in_mm", 1.8) / 1000, cfg.get("lightbar_out_mm", 2.0) / 1000
        sig_in, sig_out = cfg.get("lightbar_sigma_in_mm", 0.9) / 1000, cfg.get("lightbar_sigma_out_mm", 0.8) / 1000
        nv_ = 15
        verts, inten, uvs = [], [], []
        ext = cfg.get("lightbar_end_ext_mm", 2.5) / 1000
        samples = list(cl)
        last = cl[-1]
        tdir = cl[-1]["c"] - cl[-3]["c"]
        tdir /= np.linalg.norm(tdir)
        for e in (0.5, 1.0):
            samples.append({**last, "c": last["c"] + tdir * ext * e, "u": 1.0 + e * ext * 1000 / length})
        for q in samples:
            n = q["n"]
            o = q["out"] if q["out"] is not None else np.cross(n, tdir)
            a = o - n * o.dot(n)
            a /= np.linalg.norm(a)
            half = q["half"]
            for j, s in enumerate(np.linspace(-(half + w_in), half + w_out, nv_)):
                p = q["c"] + a * s
                o_ = Vector((p + n * 0.004).tolist())
                hit = bvh.ray_cast(o_, Vector((-n).tolist()), 0.008)
                jump = cfg.get("max_depth_jump_mm", 0.9) / 1000      # a hit deep in the pad gap -> stay on the plane
                good = hit[0] is not None and abs(hit[3] - 0.004) < jump
                pv = (np.array(hit[0]) + np.array(hit[1]) * off) if good else p + n * off
                verts.append(pv)
                ex = max(abs(s) - half, 0.0)
                sig = sig_in if s < 0 else sig_out
                along = fade_curve(min(q["u"], 1.0), u_corner, length) * (1.0 if q["u"] <= 1.0 else
                                                                           max(0.0, 1 - (q["u"] - 1.0) * length / (ext * 1000)))
                # v4: a halo vertex with no surface under it (a gap / the Create-Options well) gets no light: it sat
                # on the centreline plane and showed as bright patches through and over the shell near the buttons
                inten.append(math.exp(-(ex / sig) ** 2) * along * (1.0 if good else 0.0))
                uvs.append((q["u"], 1.0 - j / (nv_ - 1)))          # u > 1 on the 2.5 mm end extension
        # v4: drop the dark part of the halo (the rear/top edge before the fade): rows whose whole band is ~0
        rows = np.asarray(inten).reshape(len(samples), nv_).max(1)
        keep = np.nonzero(rows > 0.002)[0]
        k0 = max(0, int(keep.min()) - 1) if len(keep) else 0
        verts, inten, uvs = verts[k0 * nv_:], inten[k0 * nv_:], uvs[k0 * nv_:]
        samples = samples[k0:]
        ctx.info.setdefault("lightbar_glow_rows", {})[node] = {"rows_dropped": k0, "rows_kept": len(samples),
                                                               "zero_jump_verts": int(sum(1 for x in inten if x == 0.0))}
        g = glow_object(f"{node}_glow", verts, _grid_faces(len(samples), nv_), inten, None, {
            "_uv": uvs,
            "glow": {"for": node, "blend": "additive", "intensity": "COLOR_0.rgb (linear 0..1): across falloff x the along fade",
                     "uv": "u = along (same as the strip, 0 top .. 1 bottom; the halo continues ~2.5 mm past the bottom end with u up to ~1.04), v = across (0 = touchpad side edge of the halo, 1 = outer edge)",
                     "offset_mm": round(off * 1000, 2), "halo_mm": [cfg.get("lightbar_in_mm", 1.8), cfg.get("lightbar_out_mm", 2.0)],
                     "note": "render additive (One/One), depthWrite off, colour = the lightbar's live colour"}})
        ctx.parts[g.name] = g
        log(f"glow {g.name}: {len(verts)} verts, {len(g.data.polygons)} faces")
    # player LEDs: one soft halo per LED, wide enough (sigma 1.8 mm vs 3 mm pitch) to merge into a smooth band
    core_bvh = bvh_of([ctx.parts["body_core_black"]])
    pl = ctx.info.get("player_led", {})
    z_led = pl.get("z_gl_mm")
    pitch = pl.get("pitch_mm", 3.0)
    sx, sz = cfg.get("led_sigma_x_mm", 1.6), cfg.get("led_sigma_z_mm", 0.6)
    W, H = cfg.get("led_size_mm", [9.0, 2.4])
    for i in range(5):
        node = f"player_led_{i}"
        x = (i - 2) * pitch
        nx_, nz_ = 25, 9
        verts, inten, uvs = [], [], []
        for a_ in range(nx_):
            for b_ in range(nz_):
                dx = (a_ / (nx_ - 1) - 0.5) * W
                dz = (b_ / (nz_ - 1) - 0.5) * H
                p = gl_mm_to_bl((x + dx, 60.0, z_led + dz))
                hit = core_bvh.ray_cast(p, Vector((0, 0, -1)), 0.2)
                q = (np.array(hit[0]) + np.array(hit[1]) * off) if hit[0] is not None else np.array(p)
                verts.append(q)
                inten.append(math.exp(-(dx / sx) ** 2) * math.exp(-(dz / sz) ** 2))
                uvs.append((a_ / (nx_ - 1), 1.0 - b_ / (nz_ - 1)))
        g = glow_object(f"{node}_glow", verts, _grid_faces(nx_, nz_), inten, None, {
            "_uv": uvs,
            "glow": {"for": node, "blend": "additive", "intensity": f"COLOR_0.rgb: gaussian, sigma x {sx} / z {sz} mm",
                     "note": "overlaps its neighbours (pitch 3 mm): all five on = one smooth band in the slit under the touchpad lip"}})
        ctx.parts[g.name] = g
        ctx.parts[node]["glow"] = g.name
    log(f"glow player LEDs: 5 x {nx_ * nz_} verts at gl z {z_led} mm, sigma {sx}/{sz} mm")
    # mute LED: pill halo around the cap top (child of btn_mute, moves with the press)
    led = ctx.parts["mute_led"]
    Pm = verts_world(led)
    lo, hi = Pm.min(0), Pm.max(0)
    cx, cy = (lo[:2] + hi[:2]) / 2
    hl, r = (hi[0] - lo[0]) / 2, (hi[1] - lo[1]) / 2
    seg = max(hl - r, 0.0)
    m_bvh = bvh_of([ctx.parts["btn_mute"], led, ctx.parts["body_core_black"]])
    mx_ = cfg.get("mute_margin_mm", 2.4) / 1000
    msig = cfg.get("mute_sigma_mm", 0.9) / 1000
    inner_i = cfg.get("mute_inner", 0.6)
    nx_, ny_ = 37, 15
    verts, inten, uvs = [], [], []
    for a_ in range(nx_):
        for b_ in range(ny_):
            x = cx + (a_ / (nx_ - 1) - 0.5) * 2 * (hl + mx_)
            y = cy + (b_ / (ny_ - 1) - 0.5) * 2 * (r + mx_)
            hit = m_bvh.ray_cast(Vector((x, y, hi[2] + 0.01)), Vector((0, 0, -1)), 0.03)
            q = (np.array(hit[0]) + np.array(hit[1]) * off) if hit[0] is not None else np.array((x, y, hi[2]))
            verts.append(q)
            dd = math.hypot(max(abs(x - cx) - seg, 0.0), y - cy) - r
            inten.append(inner_i * math.exp(-(max(dd, 0.0) / msig) ** 2))
            uvs.append((a_ / (nx_ - 1), 1.0 - b_ / (ny_ - 1)))
    g = glow_object("mute_led_glow", verts, _grid_faces(nx_, ny_), inten, "btn_mute", {
        "_uv": uvs,
        "glow": {"for": "mute_led", "blend": "additive", "intensity": f"COLOR_0.rgb: {inner_i} over the pill, gaussian halo (sigma {msig * 1000:.1f} mm) outside",
                 "note": "child of btn_mute (moves with the press); soft orange pill + halo"}})
    ctx.parts[g.name] = g
    led["glow"] = g.name
    log(f"glow mute_led_glow: pill {2 * hl * 1000:.2f} x {2 * r * 1000:.2f} mm + {mx_ * 1000:.1f} mm halo")


# ---------------------------------------------------------------- v2 polish: adaptive-trigger motor arms
def _prism(bm, poly_yz, x0, x1, xform):
    """closed prism from a 2D polygon (node-local Y, Z in metres) between local x0..x1; xform maps local -> world."""
    a = [bm.verts.new(xform((x0, y, z))) for y, z in poly_yz]
    b = [bm.verts.new(xform((x1, y, z))) for y, z in poly_yz]
    n = len(poly_yz)
    bm.faces.new(a[::-1])
    bm.faces.new(b)
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((a[i], a[j], b[j], b[i]))


def step_arms(ctx):
    """trigger_l2_arm / trigger_r2_arm: a simplified motor arm (sector gear + lever + pad) on its gear axis inside the
    trigger housing. Rest pose = PARKED (zone 9). The lever tip follows the trigger's inner end E: at zone z it sits
    where E is when the trigger is pulled z/9 of its travel. The gear axis G lies on the perpendicular bisector of
    E's zone-0/zone-9 positions (that bisector passes through the trigger hinge), arm length R, so the tip matches E
    exactly at zones 0 and 9 and within the chord/arc sag in between."""
    cfg = ctx.cfg.get("polish", {}).get("arms", {})
    R = cfg.get("arm_len_mm", 7.5) / 1000
    m = new_material("trigger_arm")
    spec = C.MATERIALS["trigger_arm"]
    b = principled(m)
    b.inputs["Base Color"].default_value = (*spec["base"], 1.0)
    b.inputs["Metallic"].default_value = spec["metallic"]
    b.inputs["Roughness"].default_value = spec["roughness"]
    out = {}
    for arm, trig in C.ARM_NODES.items():
        tr = ctx.parts[trig]
        mo = C.expected_extras(trig, ctx.contract)["motion"]     # v4: contract + MOTION_OVERRIDES (36 deg travel)
        max_deg = float(mo["max_deg"])
        ax_bl = Vector(C.gl_to_bl(mo["axis"])).normalized()
        H = tr.matrix_world.translation.copy()
        P = verts_world(tr)
        xc = float((P[:, 0].min() + P[:, 0].max()) / 2)
        band = np.abs(P[:, 0] - xc) < 0.003
        E = Vector(P[band][np.argmin(P[band][:, 1])].tolist())
        E.x = xc                                      # the inner end spans the blade width: use the arm's plane

        def T(deg, E=E, H=H, ax=ax_bl):
            return H + Matrix.Rotation(math.radians(deg), 3, ax) @ (E - H)
        T0, T9 = T(0.0), T(max_deg)
        assert T9.y < T0.y, "trigger pull must move the inner end toward the player (Blender -Y)"
        Mid = (T0 + T9) / 2
        half = (T9 - T0).length / 2
        q = (H - Mid)
        q.x = 0.0
        q.normalize()
        G = Mid + q * math.sqrt(max(R * R - half * half, 1e-8))
        G.x = xc
        # exact zone angles about +X (Blender) from the parked direction
        d9 = (T9 - G)
        d9.x = 0

        def ang(v, d9=d9):
            v = v.copy()
            v.x = 0
            return math.degrees(math.atan2(d9.cross(v).x, d9.dot(v)))
        zones = [ang(T(max_deg * z / 9) - G) for z in range(10)]
        phi0 = zones[0]
        sgn = 1.0 if phi0 > 0 else -1.0
        lin = [abs(phi0) * (9 - z) / 9 for z in range(10)]
        lin_err = max(abs(abs(a) - l) for a, l in zip(zones, lin))
        tip_err = max(abs((T(max_deg * z / 9) - G).length - R) for z in range(10)) * 1000
        # geometry in a local frame: origin G, local Y' = unit along the lever (parked), local Z' = X x Y'
        ydir = d9.normalized()
        zdir = Vector((1, 0, 0)).cross(ydir).normalized()
        xs = 1.0 if xc < 0 else -1.0                  # gear beside the lever, toward the body centre

        def xf(p, G=G, ydir=ydir, zdir=zdir):
            return G + Vector((p[0], 0, 0)) + ydir * p[1] + zdir * p[2]
        bm = bmesh.new()
        L = R - cfg.get("tip_gap_mm", 0.35) / 1000
        w = cfg.get("lever_w_mm", 1.6) / 1000
        hw = cfg.get("lever_thick_mm", 3.4) / 2000
        pr = cfg.get("pad_r_mm", 0.9) / 1000
        lever = [(0.0, -w / 2), (L - pr, -w / 2)] + \
                [((L - pr) + pr * math.cos(t), pr * math.sin(t)) for t in np.linspace(-math.pi / 2, math.pi / 2, 9)] + \
                [(L - pr, w / 2), (0.0, w / 2), (-1.2e-3, w * 0.9), (-1.2e-3, -w * 0.9)]
        _prism(bm, lever, -hw, hw, xf)
        # sector gear: radius 4.2 mm root / 4.8 mm tip, 120 deg span centred opposite the lever, 11 teeth
        rr, rt = cfg.get("gear_r_mm", 4.2) / 1000, cfg.get("gear_tip_mm", 4.8) / 1000
        span = math.radians(120)
        teeth = 11
        pts = [(0.0, 0.0)]
        nt = teeth * 4
        for i in range(nt + 1):
            t = math.pi - span / 2 + span * i / nt
            r_ = rt if (i % 4) in (1, 2) else rr
            pts.append((r_ * math.cos(t), r_ * math.sin(t)))
        # gear sinks 0.5 mm into the lever and the axle sticks 0.6 mm out of both: no coplanar cap faces (QA eps 0.2)
        g0, g1 = xs * (hw - 0.5e-3), xs * (hw + 2.4e-3)
        _prism(bm, pts, min(g0, g1), max(g0, g1), xf)
        # axle
        ra = 0.9e-3
        circ = [(ra * math.cos(t), ra * math.sin(t)) for t in np.linspace(0, 2 * math.pi, 16, endpoint=False)]
        a0, a1 = min(-hw, g0, g1) - 0.6e-3, max(hw, g0, g1) + 0.6e-3
        _prism(bm, circ, a0, a1, xf)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 4])
        me = bpy.data.meshes.new(arm)
        bm.to_mesh(me)
        bm.free()
        me.materials.append(m)
        me.uv_layers.new(name="UVMap")
        ob = bpy.data.objects.new(arm, me)
        bpy.context.scene.collection.objects.link(ob)
        set_origin(ob, G)
        root = bpy.data.objects["dualsense"]
        mw = ob.matrix_world.copy()
        ob.parent = root
        ob.matrix_parent_inverse = root.matrix_world.inverted()
        ob.matrix_world = mw
        field = "l2_zone" if "l2" in trig else "r2_zone"
        ax_gl = [sgn, 0, 0]
        ob["visible_default"] = False
        ob["motion"] = {
            "type": "rotate", "axis": ax_gl, "max_deg": round(abs(phi0), 3), "field": field, "range": [9, 0],
            "zones_deg": [round(abs(a), 3) for a in zones], "parked_zone": 9, "ms_per_zone": 12,
            "note": (f"adaptive-trigger motor arm. Rest pose = PARKED (zone 9). angle = max_deg * (9 - zone) / 9 about "
                     f"local {ax_gl} (linear; exact per-zone angles in zones_deg, max deviation {lin_err:.2f} deg). "
                     f"Zone 0 = arm tip on the trigger at rest. The real arm steps ~12 ms per zone, parked -> top "
                     f"~0.17 s; a zone read from below reports zone - 1 (PROJECT_NOTES 25.6)")}
        ob["mechanism"] = {"for": trig, "gear_axis_gl_mm": bl_to_gl_mm(G).round(2).tolist(),
                           "tip_zone0_gl_mm": bl_to_gl_mm(T0).round(2).tolist(),
                           "tip_parked_gl_mm": bl_to_gl_mm(T9).round(2).tolist(), "arm_len_mm": round(R * 1000, 2),
                           "tip_follow_err_mm": round(tip_err, 3),
                           "note": "simplified: sector gear + lever + pad; the real motor/gear train is not modelled"}
        ctx.parts[arm] = ob
        # trigger extras: travel in zone units so the viewer can draw resistance zones along the arc
        tip = P[np.argmin(P[:, 2])]
        tr["zones"] = {"count": 10, "field": field, "parked": 9, "deg_per_zone": round(max_deg / 9, 4),
                       "zone_deg": [round(max_deg * z / 9, 3) for z in range(10)],
                       "band_edges_deg": [round(max(0.0, min(max_deg, max_deg * (z - 0.5) / 9)), 3) for z in range(11)],
                       "arc_radius_mm": round(float(np.linalg.norm(tip - np.array(H))) * 1000, 2),
                       "tip_rest_gl_mm": bl_to_gl_mm(tip).round(2).tolist(),
                       "note": ("zone k (0-9) = the trigger at k/9 of its travel, i.e. the same rotation as "
                                "extras.motion (axis, angle from 0 to max_deg); resistance bands span band_edges_deg[k].."
                                "band_edges_deg[k+1]. Zones are firmware positions along the travel (PROJECT_NOTES "
                                "25.6/25.7); the linear zone-to-angle map is an approximation")}
        out[arm] = {"gear_axis_gl_mm": bl_to_gl_mm(G).round(2).tolist(), "zones_deg": [round(abs(a), 2) for a in zones],
                    "lin_err_deg": round(lin_err, 3), "tip_err_mm": round(tip_err, 3), "faces": len(me.polygons)}
        log(f"arm {arm}: gear axis gl {bl_to_gl_mm(G).round(2).tolist()} mm, R {R * 1000:.1f} mm, zone 0 = "
            f"{abs(phi0):.2f} deg (linear err {lin_err:.2f} deg, tip follow err {tip_err:.2f} mm), {len(me.polygons)} faces")
    ctx.info["arms"] = out


def step_liner(ctx):
    """v4: with the full trigger travel (36 deg) the paddle's top edge swings down out of the slot under L1 and
    opened a gap into the hollow shell interior (work/v4/trig_reveal.py: 70 mm^2 of interior faces seen at 20 deg,
    257 mm^2 at 36 deg). A static dark liner closes it: a conformal grid lying liner_gap_mm OVER the trigger's top at
    rest (ray-cast down onto the trigger), from just behind the hinge to front_margin_mm short of the top's front
    edge, across the trigger's width + side_mm. At rest it is hidden between the trigger top and L1; when the trigger
    is pressed it is what you see through the gap (a dark cavity, like the real slot). Joined into body_core_black
    (static, the core's dark well material)."""
    cfg = ctx.cfg.get("polish", {}).get("liner", {})
    if not cfg or not cfg.get("enabled", True):
        log("liner: off")
        return
    gap = cfg.get("liner_gap_mm", 0.3) / 1000
    side = cfg.get("side_mm", 0.8) / 1000
    back = cfg.get("behind_hinge_mm", 1.5) / 1000
    fm = cfg.get("front_margin_mm", 0.6) / 1000
    nx, ny = int(cfg.get("nx", 14)), int(cfg.get("ny", 22))
    l1_clear = cfg.get("min_l1_clear_mm", 0.2) / 1000
    m = bpy.data.materials.get("well_dark")
    core = ctx.parts["body_core_black"]
    out = {}
    objs = []
    for trig, l1 in (("trigger_l2", "btn_l1"), ("trigger_r2", "btn_r1")):
        tr = ctx.parts[trig]
        H = np.array(tr.matrix_world.translation)
        P = verts_world(tr)
        tb = bvh_of([tr])
        # L1/R1 at rest AND fully pressed (its rear drops ~2 mm): the liner must stay under both
        lo = ctx.parts[l1]
        lm = C.expected_extras(l1, ctx.contract)["motion"]
        M0 = lo.matrix_world.copy()
        ax_w = (M0.to_3x3() @ Vector(C.gl_to_bl(lm["axis"]))).normalized()
        piv = M0.translation.copy()
        if lm["type"] == "translate":   # v9: L1/R1 = a press button (1.2 mm inward, no tilt)
            Mp = Matrix.Translation(ax_w * (lm["mm"] / 1000.0)) @ M0
        else:
            Mp = Matrix.Translation(piv) @ Matrix.Rotation(math.radians(lm["max_deg"]), 4, ax_w) @ Matrix.Translation(-piv) @ M0
        lpolys = [list(p_.vertices) for p_ in lo.data.polygons]
        lbs = [bvh_of([lo]), BVHTree.FromPolygons([Mp @ v.co for v in lo.data.vertices], lpolys)]
        x0, x1 = P[:, 0].min() - side, P[:, 0].max() + side
        # the trigger's TOP face (hit normal up), in front of the hinge: its front end per x, median -> y_front
        y_back = H[1] - back
        fronts = []
        for i in range(nx):
            x = x0 + (x1 - x0) * i / (nx - 1)
            ys = [y for y in np.linspace(H[1], H[1] + 0.025, 101)
                  if (lambda h: h[0] is not None and h[1].z > 0.6)(tb.ray_cast(Vector((x, y, H[2] + 0.004)),
                                                                               Vector((0, 0, -1)), 0.012))]
            if ys:
                fronts.append(max(ys))
        if not fronts:
            todo(f"liner {trig}: no up-facing trigger top found")
            continue
        y_front = float(np.median(fronts)) - fm
        verts, faces = [], []
        zs = np.full((nx, ny), np.nan)
        for i in range(nx):
            for j in range(ny):
                x = x0 + (x1 - x0) * i / (nx - 1)
                y = y_back + (y_front - y_back) * j / (ny - 1)
                # v6: the max of the trigger top over this vertex's cell neighbourhood (7 x 7 samples over +-1.5 cells), so the
                # piecewise-linear liner stays above the curved top between grid vertices
                dx, dy = (x1 - x0) / (nx - 1), (y_front - y_back) / (ny - 1)
                best = None
                for ox in np.linspace(-1.5 * dx, 1.5 * dx, 7):
                    for oy in np.linspace(-1.5 * dy, 1.5 * dy, 7):
                        hit = tb.ray_cast(Vector((x + ox, y + oy, H[2] + 0.004)), Vector((0, 0, -1)), 0.012)
                        if hit[0] is not None and hit[1].z > 0.6 and (best is None or hit[0].z > best):
                            best = hit[0].z
                if best is not None:
                    zs[i, j] = best + gap
        # holes (behind the trigger's top / outside its width): fill from the nearest valid row value, clamp to <=
        # the valid max so the plate never rises into the shell above
        valid = np.isfinite(zs)
        if not valid.any():
            todo(f"liner {trig}: no trigger top under the grid")
            continue
        zfill = np.nanmax(zs)
        for i in range(nx):
            row = zs[i]
            if np.isfinite(row).any():
                jj = np.nonzero(np.isfinite(row))[0]
                for j in range(ny):
                    if not np.isfinite(row[j]):
                        row[j] = row[jj[np.argmin(np.abs(jj - j))]]
        for j in range(ny):
            col = zs[:, j]
            if not np.isfinite(col).all():
                ii = np.nonzero(np.isfinite(col))[0]
                for i in range(nx):
                    if not np.isfinite(col[i]):
                        col[i] = col[ii[np.argmin(np.abs(ii - i))]] if len(ii) else zfill
        clamped = 0
        for i in range(nx):
            for j in range(ny):
                x = x0 + (x1 - x0) * i / (nx - 1)
                y = y_back + (y_front - y_back) * j / (ny - 1)
                z = zs[i, j]
                for lb in lbs:
                    up = lb.ray_cast(Vector((x, y, z - 0.004)), Vector((0, 0, 1)), 0.012)
                    if up[0] is not None and up[0].z - z < l1_clear + cfg.get("thick_mm", 0.15) / 1000:
                        z = up[0].z - l1_clear - cfg.get("thick_mm", 0.15) / 1000
                        clamped += 1
                # v6: never below the trigger's top + min_trigger_gap_mm (the trigger must not cross the liner at
                # rest; L1 pressed may graze its hidden top instead)
                z = max(z, zs[i, j] - gap + cfg.get("min_trigger_gap_mm", 0.12) / 1000)
                verts.append((x, y, z))
        # a thin CLOSED slab (bottom = the grid, seen through the gap; top thick_mm higher, hidden under L1/R1), so
        # it is a proper volume: an open plate made the checker's signed distance call points above it "inside"
        th = cfg.get("thick_mm", 0.15) / 1000
        nb_ = len(verts)
        verts = verts + [(x, y, z + th) for x, y, z in verts]
        g = _grid_faces(nx, ny)
        faces = [tuple(f) for f in g] + [tuple(v + nb_ for v in reversed(f)) for f in g]
        ring = [i * ny for i in range(nx)] + [(nx - 1) * ny + j for j in range(1, ny)] + \
               [i * ny + ny - 1 for i in range(nx - 2, -1, -1)] + [j for j in range(ny - 2, 0, -1)]
        for k in range(len(ring)):
            a_, b2 = ring[k], ring[(k + 1) % len(ring)]
            faces.append((a_, b2, b2 + nb_, a_ + nb_))
        me = bpy.data.meshes.new(f"{trig}_liner")
        me.from_pydata(verts, [], faces)
        me.update()
        bm = bmesh.new()
        bm.from_mesh(me)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)       # outward: the bottom faces down (-Z)
        bm.to_mesh(me)
        bm.free()
        for p in me.polygons:
            p.use_smooth = abs(p.normal.z) > 0.5
        me.materials.append(m)
        me.uv_layers.new(name="UVMap")
        ob = bpy.data.objects.new(f"{trig}_liner", me)
        bpy.context.scene.collection.objects.link(ob)
        objs.append(ob)
        x0, x1, y_back, y_front = float(x0), float(x1), float(y_back), float(y_front)
        out[trig] = {"x_mm": [round(x0 * 1000, 2), round(x1 * 1000, 2)], "y_mm": [round(y_back * 1000, 2), round(y_front * 1000, 2)],
                     "z_mm": [round(float(np.nanmin(zs)) * 1000, 2), round(float(np.nanmax(zs)) * 1000, 2)],
                     "faces": len(faces), "l1_clamped_verts": clamped}
        log(f"liner {trig}: {nx} x {ny} grid, x {out[trig]['x_mm']} y {out[trig]['y_mm']} z {out[trig]['z_mm']} mm "
            f"(Blender), {clamped} verts clamped under {l1}")
    if objs:
        ctx.parts["body_core_black"] = join([core] + objs, "body_core_black")
    ctx.info["liner"] = out


def step_bay(ctx):
    """v6: L2/R2 slot in the recess wall + dark pocket + the trigger's closed back (closure.py)."""
    import closure
    closure.step_bay(ctx, sys.modules[__name__])


def step_wells(ctx):
    """v6: dark cups under every pressed part + stick sockets (closure.py): a closed device in every pose."""
    import closure
    closure.step_wells(ctx, sys.modules[__name__])


def step_label(ctx):
    """back label = conformal patch on back_shell (ray-cast from below), planar UV, ink RGBA texture, MASK."""
    L = C.LABEL
    back = ctx.parts["back_shell"]
    W, H = L["size_mm"]
    cX, cZ = ctx.cfg.get("label_centre_plan_XZ", L["centre_plan_XZ"])
    c_gl = (cX, 0.0, cZ - 53.0)
    bvh = bvh_of([back])
    ob, miss = conformal_patch("back_label", bvh, c_gl, L["svg_x_dir_gl"], L["svg_y_dir_gl"], (W, H), (0, 1, 0),
                               ctx.cfg.get("label_offset_mm", L["offset_mm"]), n=(64, 32))
    if miss:
        todo(f"label: {miss} rays missed back_shell (label overhangs the shell?)")
    m = new_material("back_label_ink")
    b = principled(m)
    b.inputs["Roughness"].default_value = C.MATERIALS["back_label_ink"]["roughness"]
    tex_path = os.path.expanduser(ctx.cfg.get("label_texture", os.path.join(C.WORK_DIR, "back_label_ink_4096.png")))
    if not os.path.exists(tex_path):
        raise SystemExit(f"label texture missing: {tex_path} (make_label_texture in build_config / plan step 11)")
    img = bpy.data.images.load(tex_path)
    img.colorspace_settings.name = "sRGB"
    nt = m.node_tree
    t = nt.nodes.new("ShaderNodeTexImage")
    t.image = img
    t.interpolation = "Linear"
    rnd = nt.nodes.new("ShaderNodeMath")
    rnd.operation = "ROUND"                       # exporter: [Math:Round] -> alphaMode MASK, cutoff 0.5
    nt.links.new(t.outputs["Color"], b.inputs["Base Color"])
    nt.links.new(t.outputs["Alpha"], rnd.inputs[0])
    nt.links.new(rnd.outputs[0], b.inputs["Alpha"])
    m.surface_render_method = "DITHERED"
    ob.data.materials.append(m)
    # reset hole: the base has no hole there. Default: painted near-black into the ink texture (prep_textures.py,
    # one primitive, no coplanar extra geometry). build_config "reset_hole": "disc" -> dark conformal disc instead.
    hole = _svg_circle(C.LABEL_SVG, "guide_reset_hole") if ctx.cfg.get("reset_hole") == "disc" else None
    if hole:                     # optional; default = painted into the ink texture by prep_textures.py
        hx, hy, hr = hole
        ex, ey = np.array(L["svg_x_dir_gl"]), np.array(L["svg_y_dir_gl"])
        hc = np.array(c_gl) + (hx - W / 2) * ex + (hy - H / 2) * ey
        disc = conformal_disc("reset_hole", bvh, hc, ex, ey, hr, (0, 1, 0), ctx.cfg.get("label_offset_mm", 0.04) + 0.02)
        hm = new_material("reset_hole_dark")
        hb = principled(hm)
        hb.inputs["Base Color"].default_value = (0.012, 0.012, 0.014, 1.0)
        hb.inputs["Roughness"].default_value = 0.8
        disc.data.materials.append(hm)
        ob = join([ob, disc], "back_label")
        ctx.info["reset_hole_gl_mm"] = np.round(hc, 2).tolist()
        log(f"reset hole disc Ø {2 * hr:.2f} mm at gl {np.round(hc, 2).tolist()}")
    P = verts_world(ob)
    par = back
    ob.parent = par
    ob.matrix_parent_inverse = par.matrix_world.inverted()
    ob["decal"] = "back regulatory label (static, single ink colour)"
    ctx.parts["back_label"] = ob
    g = np.array([bl_to_gl_mm(p) for p in P])
    ctx.info["label"] = {"centre_plan_XZ": [cX, cZ], "bbox_gl_mm": [g.min(0).round(2).tolist(), g.max(0).round(2).tolist()],
                         "texture": tex_path}
    log(f"label decal: {len(ob.data.polygons)} faces, gl bbox {g.min(0).round(1).tolist()} .. {g.max(0).round(1).tolist()}")


def _svg_circle(path, cid):
    """(cx, cy, r) in mm of <circle id=cid> in the label SVG, or None."""
    if not os.path.exists(path):
        return None
    txt = open(path, encoding="utf-8").read()
    m = re.search(r'<circle[^>]*id="%s"[^>]*>' % re.escape(cid), txt)
    if not m:
        return None
    g = {k: float(re.search(r'\b%s="([-0-9.]+)"' % k, m.group(0)).group(1)) for k in ("cx", "cy", "r")}
    return g["cx"], g["cy"], g["r"]


def conformal_disc(name, bvh, centre_gl, ex, ey, r_mm, ray_dir_gl, offset_mm, seg=24):
    """disc of radius r_mm in the plane (ex, ey) around centre_gl, ray-cast onto the surface + offset."""
    d = Vector(C.gl_to_bl(ray_dir_gl)).normalized()
    pts = [np.asarray(centre_gl, float)] + [np.asarray(centre_gl, float) + r_mm * (math.cos(t) * np.asarray(ex) +
                                            math.sin(t) * np.asarray(ey))
                                            for t in np.linspace(0, 2 * math.pi, seg, endpoint=False)]
    verts = []
    for p in pts:
        o = gl_mm_to_bl(p) - d * 0.06
        hit = bvh.ray_cast(o, d, 0.12)
        q, nrm = (hit[0], hit[1]) if hit[0] is not None else (gl_mm_to_bl(p), -d)
        if nrm.dot(d) > 0:
            nrm = -nrm
        verts.append(q + nrm * (offset_mm / 1000.0))
    faces = [(0, 1 + i, 1 + (i + 1) % seg) for i in range(seg)]
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(v) for v in verts], [], faces)
    me.update()
    if np.mean([p.normal.dot(d) for p in me.polygons]) > 0:
        me.flip_normals()
    lay = me.uv_layers.new(name="UVMap")
    for p in me.polygons:
        for li in p.loop_indices:
            lay.data[li].uv = (0.0, 0.0)
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def step_save(ctx):
    # tidy: drop unused materials/images, check transforms
    for ob in bpy.data.objects:
        if ob.type == "MESH" and ob.data.attributes.get("ds_part"):
            ob.data.attributes.remove(ob.data.attributes["ds_part"])
    for m in list(bpy.data.materials):
        if m.users == 0:
            bpy.data.materials.remove(m)
    for im in list(bpy.data.images):
        if im.users == 0:
            bpy.data.images.remove(im)
    os.makedirs(os.path.dirname(ctx.a.out), exist_ok=True)
    tris = 0
    for ob in bpy.data.objects:
        if ob.type == "MESH":
            ob.data.calc_loop_triangles()
            tris += len(ob.data.loop_triangles)
    ctx.info["tris"] = tris
    ctx.info["nodes"] = sorted(o.name for o in bpy.data.objects)
    with open(os.path.join(C.WORK_DIR, "build_info.json"), "w") as fh:
        json.dump(ctx.info, fh, indent=1)
    with open(os.path.join(C.WORK_DIR, "touch_map.json"), "w") as fh:
        json.dump(ctx.info.get("touch_map", {}), fh, indent=1)
    bpy.ops.wm.save_as_mainfile(filepath=ctx.a.out, compress=True)
    log("saved", ctx.a.out, "tris", tris, "objects", len(bpy.data.objects))


def main():
    a = parse()
    ctx = Ctx(a)
    steps = STEPS if a.steps == "all" else a.steps.split(",")
    for s in steps:
        log("step", s)
        globals()["step_" + s](ctx)


if __name__ == "__main__":
    main()
