"""Export the built DualSense to a three.js-ready GLB, then re-apply the viewer contract to the node extras.

Inside Blender (export + patch):
    $B -b ~/side-projects/dualsense-3d-src/work/dualsense_blender_v1.blend --factory-startup --python-exit-code 1 \
        -P tools/model3d/blender/export.py -- [--out ~/side-projects/dualsense-3d-src/work/dualsense_blender_v1.glb] \
        2>&1 | tail -30
Outside Blender (patch / inspect an existing GLB; numpy-free, stdlib only):
    python3 tools/model3d/blender/export.py --patch-only PATH.glb

Export settings (blender-export-pipelines, web/three.js): GLB, +Y up, metres (Blender units = m), apply modifiers,
custom properties -> extras, tangents on (normal maps), no animations/skins/morphs/cameras/lights, images kept as
PNG/JPEG for the validator and the numpy checker. Compression (meshopt + WebP/KTX2) is a separate, LAST step on the
copy that ships (gltf-transform), after check_blender_glb.py has passed on the uncompressed file (the numpy checker
cannot read meshopt). KHR_materials_clearcoat / _transmission / _emissive_strength are written by the exporter
from the Principled BSDF (Coat Weight, Transmission Weight, Emission Strength > 1).

Contract patch: node extras for every node in contract_sdf_v0.json are replaced by the SDF GLB's extras (motion /
emissive / touch / emitter, same schema as tools/model3d/build_model.py), the root gets units/axes/source/credit,
light materials get their emissive_on extras. So the viewer sees exactly the same contract as with the SDF GLB.
"""

from __future__ import annotations

import argparse
import json
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402

try:
    import bpy  # noqa: F401
    IN_BLENDER = True
except ImportError:
    IN_BLENDER = False

EXPORT_KW = dict(
    export_format="GLB", export_yup=True, export_apply=True, export_extras=True,
    export_texcoords=True, export_normals=True, export_tangents=True, export_materials="EXPORT",
    export_image_format="AUTO", export_cameras=False, export_lights=False, export_animations=False,
    export_skins=False, export_morph=False, export_draco_mesh_compression_enable=False,
    use_selection=False, use_visible=True, use_renderable=False,
)


def export_blender(out):
    import bpy
    os.makedirs(os.path.dirname(out), exist_ok=True)
    props = set(bpy.ops.export_scene.gltf.get_rna_type().properties.keys())
    kw = {k: v for k, v in EXPORT_KW.items() if k in props}
    dropped = sorted(set(EXPORT_KW) - set(kw))
    if dropped:
        print("@@EXPORT dropped unknown exporter options for this Blender:", dropped)
    # hide helper objects (guides, reference planes) from the export
    for ob in bpy.data.objects:
        if ob.name.startswith(("REF_", "GUIDE_", "CAM_", "LIGHT_")):
            ob.hide_set(True)
    r = bpy.ops.export_scene.gltf(filepath=out, **kw)
    assert r == {"FINISHED"}, r
    print("@@EXPORT wrote", out, os.path.getsize(out))


# ------------------------------------------------------------------------------------------------ GLB JSON patch
def read_glb(path):
    with open(path, "rb") as fh:
        data = fh.read()
    magic, ver, total = struct.unpack_from("<III", data, 0)
    assert magic == 0x46546C67, "not a GLB"
    jlen, jtype = struct.unpack_from("<II", data, 12)
    js = json.loads(data[20:20 + jlen].decode("utf-8"))
    rest = data[20 + jlen:]
    return js, rest


def write_glb(path, js, rest):
    b = json.dumps(js, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    b += b" " * ((4 - len(b) % 4) % 4)
    total = 12 + 8 + len(b) + len(rest)
    with open(path, "wb") as fh:
        fh.write(struct.pack("<III", 0x46546C67, 2, total))
        fh.write(struct.pack("<II", len(b), 0x4E4F534A))
        fh.write(b)
        fh.write(rest)


def patch(path, touch_map=os.path.join(C.WORK_DIR, "touch_map.json")):
    js, rest = read_glb(path)
    con = C.load_contract()
    by = con["by_name"]
    names = [n.get("name") for n in js.get("nodes", [])]
    tmap = None
    if touch_map and os.path.exists(touch_map):
        with open(touch_map) as fh:
            tmap = json.load(fh) or None
    for n in js.get("nodes", []):
        nm = n.get("name")
        got = n.get("extras") or {}
        if nm in by and by[nm]["extras"]:
            n["extras"] = C.expected_extras(nm, con)             # contract + documented MOTION_OVERRIDES
            for k in C.EXTRA_KEYS.get(nm, ()):                   # v2 additions written by build.py (zones, uv, glow)
                if k in got:
                    n["extras"][k] = got[k]
            if tmap and nm.startswith("touch_point") and "map" in n["extras"]:
                # same schema, values re-measured on the Blender pad (build.py step_pivots)
                for k in ("x_mm", "z_mm", "surface_y_mm_by_z"):
                    if k in tmap:
                        n["extras"]["map"][k] = tmap[k]
        elif nm == "back_label":
            n["extras"] = {"decal": "back regulatory label (static, single ink colour)"}
        elif nm in C.POLISH_NODES:
            n["extras"] = {k: got[k] for k in C.POLISH_NODE_KEYS if k in got}
        else:
            n.pop("extras", None)                  # drop stray Blender custom props
    root = next((n for n in js["nodes"] if n.get("name") == "dualsense"), None)
    if root is not None:
        root["extras"] = {"motion": {"type": "root", "note": "optional live tilt (accel) + idle float"},
                          "units": "metres", "axes": "+Y up (face), -Z forward (trigger edge), +X right",
                          "source": "tools/model3d/blender/build.py",
                          "credit": "\"Playstation 5 Dualsense\" by AHarmlessPotato, CC BY 4.0 (see CREDITS.md)"}
        root["extras"].update(polish_root_extras(names))
    for m in js.get("materials", []):
        spec = C.MATERIALS.get(m.get("name"))
        if spec and spec.get("extras"):
            m["extras"] = spec["extras"]
        elif "extras" in m and not m["extras"]:
            m.pop("extras")
        nm = m.get("name", "")
        if nm in C.GLOW_NODES:
            m["extras"] = {"glow": True, "placeholder": "invisible (alpha 0); render additive with the light colour x COLOR_0"}
        lspec = C.MATERIALS.get(nm)
        if nm.startswith("lightbar_") and lspec and "emissiveTexture" in m:
            # Blender writes the fade map with emissiveFactor [1,1,1]: put the ship colour (PS blue) back
            m["emissiveFactor"] = [round(float(c), 4) for c in lspec["emissive"]]
    js.get("scenes", [{}])[0].pop("extras", None)  # glTF2ExportSettings etc.
    rest = fix_tangents(js, rest)
    rest = drop_unused_tangents(js, rest)
    write_glb(path, js, rest)
    return js, names


def drop_unused_tangents(js, rest):
    """v6 (s14b): TANGENT on a primitive whose material has no normal map is dead weight (validator info
    UNUSED_MESH_TANGENT; the v6 dark liner/skins = 2.6 MB). Drop those attributes, then compact the BIN chunk:
    unreferenced accessors and bufferViews are removed and every index is remapped (meshes, images)."""
    mats = js.get("materials", [])
    dropped = 0
    for m in js.get("meshes", []):
        for pr in m.get("primitives", []):
            mi = pr.get("material")
            if mi is None or "TANGENT" not in pr.get("attributes", {}):
                continue
            mat = mats[mi]
            ext = mat.get("extensions", {}).get("KHR_materials_clearcoat", {})
            if "normalTexture" not in mat and "clearcoatNormalTexture" not in ext:
                pr["attributes"].pop("TANGENT")
                dropped += 1
    if not dropped:
        return rest
    # accessors still referenced
    used_acc = []
    for m in js.get("meshes", []):
        for pr in m.get("primitives", []):
            used_acc += list(pr.get("attributes", {}).values())
            if "indices" in pr:
                used_acc.append(pr["indices"])
            for t in pr.get("targets", []):
                used_acc += list(t.values())
    amap = {old: new for new, old in enumerate(sorted(set(used_acc)))}
    for m in js.get("meshes", []):
        for pr in m.get("primitives", []):
            pr["attributes"] = {k: amap[v] for k, v in pr["attributes"].items()}
            if "indices" in pr:
                pr["indices"] = amap[pr["indices"]]
            if "targets" in pr:
                pr["targets"] = [{k: amap[v] for k, v in t.items()} for t in pr["targets"]]
    js["accessors"] = [js["accessors"][old] for old in sorted(amap)]
    # bufferViews still referenced (accessors + images), rebuilt into a new BIN, 4-byte aligned
    used_bv = sorted({a["bufferView"] for a in js["accessors"] if "bufferView" in a} |
                     {im["bufferView"] for im in js.get("images", []) if "bufferView" in im})
    clen, ctype = struct.unpack_from("<II", rest, 0)
    old = rest[8:8 + clen]
    new = bytearray()
    bmap = {}
    for nb, ob_ in enumerate(used_bv):
        bv = js["bufferViews"][ob_]
        new += b"\0" * ((-len(new)) % 4)
        start = bv.get("byteOffset", 0)
        chunk = old[start:start + bv["byteLength"]]
        bv["byteOffset"] = len(new)
        new += chunk
        bmap[ob_] = nb
    new += b"\0" * ((-len(new)) % 4)
    js["bufferViews"] = [js["bufferViews"][o] for o in used_bv]
    for a in js["accessors"]:
        if "bufferView" in a:
            a["bufferView"] = bmap[a["bufferView"]]
    for im in js.get("images", []):
        if "bufferView" in im:
            im["bufferView"] = bmap[im["bufferView"]]
    js["buffers"][0]["byteLength"] = len(new)
    print(f"@@EXPORT dropped {dropped} unused TANGENT attributes; BIN {clen} -> {len(new)} bytes")
    return struct.pack("<II", len(new), ctype) + bytes(new)


def fix_tangents(js, rest):
    """v6 (s14b): the exporter writes a ZERO tangent where a triangle's UVs are degenerate (the dark liner skins
    have no real UV layout): validator ACCESSOR_VECTOR3_NON_UNIT = an error. Those materials have no normal map, so
    the value is unused: write a valid unit tangent (1, 0, 0, w = +-1) there. Returns the patched BIN chunk."""
    buf = bytearray(rest)
    base = 8                                                      # BIN chunk header
    fixed = 0
    done = set()
    for m in js.get("meshes", []):
        for pr in m.get("primitives", []):
            ai = pr.get("attributes", {}).get("TANGENT")
            if ai is None or ai in done:
                continue
            done.add(ai)
            acc = js["accessors"][ai]
            bv = js["bufferViews"][acc["bufferView"]]
            off = base + bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
            stride = bv.get("byteStride", 16)
            for k in range(acc["count"]):
                o = off + k * stride
                x, y, z, w = struct.unpack_from("<4f", buf, o)
                if abs(x * x + y * y + z * z - 1.0) > 0.01 or abs(abs(w) - 1.0) > 1e-3:
                    struct.pack_into("<4f", buf, o, 1.0, 0.0, 0.0, 1.0 if w >= 0 else -1.0)
                    fixed += 1
    if fixed:
        print(f"@@EXPORT fixed {fixed} non-unit tangents (degenerate UVs, no normal map)")
    return bytes(buf)


def polish_root_extras(names):
    """root extras of the v2 polish: white balance flag + the light/arm conventions (PROJECT_NOTES §32.4)."""
    rep_p = os.path.join(C.WORK_DIR, "tex", "polish_report.json")
    rep = json.load(open(rep_p)) if os.path.exists(rep_p) else {}
    info_p = os.path.join(C.WORK_DIR, "build_info.json")
    info = json.load(open(info_p)) if os.path.exists(info_p) else {}
    out = {"white_balanced": bool(rep.get("white_balanced", False)), "model_version": C.MODEL_VERSION}
    fr = info.get("face_raise")
    if fr:                                         # v3: taller face-button caps (PROJECT_NOTES §32.6)
        out["face_buttons"] = {"raised_mm": fr["raise_mm"], "protrusion_mm": fr.get("protrusion_after_mm"),
                                "note": "clear cap + symbol core raised together along the press axis; glass side "
                                        "wall extended down to the old foot; pivots = new cap tops; motion unchanged"}
    if out["white_balanced"]:
        out["white_balance"] = {k: {"gain_linear": v["gain_linear"], "white_srgb_before": v["white_srgb_before"],
                                    "white_srgb_after": v["white_srgb_after"]}
                                for k, v in rep.items() if isinstance(v, dict) and "gain_linear" in v}
    glow = {g: f for g, f in C.GLOW_NODES.items() if g in names}
    if glow:
        out["glow_nodes"] = glow
        out["lights"] = {
            "lightbar_uv": "lightbar_left/right TEXCOORD_0: u = along the strip (0 = top end at the touchpad's top "
                           "centre x = 0, 1 = bottom end of the side curve), v = across (0 = touchpad side, 1 = outer)",
            "lightbar_fade": "emissiveTexture lightbar_fade.png (256 x 4, along u): even to just past the top corner, "
                             "then smooth fade to 0.15 at the bottom; material.emissive (the app colour) multiplies it",
            "lightbar_u_corner": (info.get("lightbar_fade") or {}).get("u_corner"),
            "glow": "*_glow meshes: additive halo helpers (blending One/One, depthWrite false, depthTest true, "
                    "toneMapped false), colour = their light's live colour x COLOR_0 x intensity; shipped material "
                    "is an invisible placeholder (BLEND, alpha 0). mute_led_glow is a child of btn_mute",
        }
    arms = [a for a in C.ARM_NODES if a in names]
    if arms:
        out["arms"] = ("trigger_l2_arm / trigger_r2_arm: optional adaptive-trigger motor arms inside the housing, "
                       "extras.visible_default false; driven by l2_zone / r2_zone (0-9, 9 = parked = rest pose)")
    if C.MOTION_OVERRIDES:
        out["contract_overrides"] = {k: {kk: vv for kk, vv in v.items() if kk != "note"}
                                     for k, v in C.MOTION_OVERRIDES.items()}
    return out


def summary(js, names):
    missing = [n for n in C.REQUIRED if n not in names]
    tris = 0
    for me in js.get("meshes", []):
        for p in me["primitives"]:
            if "indices" in p:
                tris += js["accessors"][p["indices"]]["count"] // 3
    mats = {m["name"]: sorted(m.get("extensions", {}).keys()) for m in js.get("materials", [])}
    light_mats = {}
    for n in js["nodes"]:
        if n.get("name") in C.LIGHT_NODES and "mesh" in n:
            light_mats[n["name"]] = [js["materials"][p["material"]]["name"]
                                     for p in js["meshes"][n["mesh"]]["primitives"] if "material" in p]
    shared = [k for k, v in light_mats.items() if any(sum(v2.count(x) for v2 in light_mats.values()) > 1 for x in v)]
    print("@@EXPORT nodes", len(names), "missing", missing)
    print("@@EXPORT triangles", tris, "budget", C.TRI_BUDGET)
    print("@@EXPORT extensionsUsed", js.get("extensionsUsed"))
    print("@@EXPORT light materials shared between light nodes (must be empty):", shared)
    for k, v in mats.items():
        if v:
            print(f"@@EXPORT   mat {k[:40]:40s} {v}")
    return {"missing": missing, "tris": tris, "shared_light_materials": shared}


def main():
    if "--" in sys.argv:
        argv = sys.argv[sys.argv.index("--") + 1:]
    else:
        argv = [] if IN_BLENDER else sys.argv[1:]
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=C.GLB_STAGING)
    ap.add_argument("--patch-only")
    a = ap.parse_args(argv)
    path = a.patch_only or a.out
    if not a.patch_only:
        if not IN_BLENDER:
            raise SystemExit("run inside Blender for the export, or use --patch-only PATH")
        export_blender(path)
    js, names = patch(path)
    summary(js, names)


if __name__ == "__main__":
    main()
