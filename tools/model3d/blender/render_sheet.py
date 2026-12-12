"""EEVEE check sheet of the EXPORTED GLB (what ships), with poses and lights driven from extras like the viewer.

    ~/blender-mcp/bin/render_lock.sh ~/Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup \
        --python-exit-code 1 -P tools/model3d/blender/render_sheet.py -- [--glb PATH] [--px 1200] [--engine EEVEE] \
        2>&1 | tail -20

Memory guard (ROUND-RULES + brief): refuses to render unless `memory_pressure` reports >= 35 % free (TRELLIS jobs
share this Mac). One Blender at a time; run through render_lock.sh. Output: <local media folder>/dualsense3d/blender/
  sheet_<view>.png + check_sheet.png (3 columns). Views: front/back/side/top/rear-triggers + macros (face buttons,
  D-pad, stick, lights on, back label) + a pressed pose (cross, D-pad up, L2 100 %, L stick +X, touchpad).
"""

from __future__ import annotations

import argparse
import math
import os
import re
import subprocess
import sys

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402

MIN_FREE = 35


def mem_free_pct():
    try:
        out = subprocess.run(["memory_pressure"], capture_output=True, text=True, timeout=20).stdout
        m = re.search(r"free percentage:\s*(\d+)%", out)
        return int(m.group(1)) if m else None
    except Exception:
        return None


def args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--glb", default=C.GLB_STAGING)
    ap.add_argument("--px", type=int, default=1200)
    ap.add_argument("--engine", default="BLENDER_EEVEE")
    ap.add_argument("--out", default=C.MEDIA)
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--polish", action="store_true", help="render the POLISH_VIEWS only (before/after macros)")
    ap.add_argument("--face", action="store_true", help="render the FACE_VIEWS only (v2/v3 face-button compare)")
    ap.add_argument("--no-compose", action="store_true")
    return ap.parse_args(argv)


def gl_mm(p):
    x, y, z = C.gl_to_bl(p)
    return Vector((x, y, z)) / 1000.0


def look_at(cam, eye, target, up=None):
    """camera at eye looking at target; image-up = `up` (Blender) projected, default world +Z, or toward the TV
    (Blender +Y) for near-vertical views so the triggers are at the top of the frame."""
    cam.location = eye
    f = (target - eye).normalized()
    if up is None:
        up = Vector((0, 0, 1)) if abs(f.z) < 0.97 else Vector((0, 1, 0))
    r = f.cross(up).normalized()
    u = r.cross(f).normalized()
    cam.rotation_euler = Matrix((r, u, -f)).transposed().to_euler()


def setup_scene(a):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    r = bpy.ops.import_scene.gltf(filepath=a.glb)
    assert r == {"FINISHED"}, r
    sc = bpy.context.scene
    try:
        sc.render.engine = a.engine
    except TypeError as e:
        print("@@SHEET engine fallback:", e)
        sc.render.engine = "BLENDER_EEVEE"
    try:
        sc.view_settings.view_transform = "Khronos PBR Neutral"   # glTF / three.js NeutralToneMapping parity
    except TypeError:
        sc.view_settings.view_transform = "AgX"
    sc.render.resolution_x, sc.render.resolution_y = a.px, int(a.px * 0.75)
    sc.render.film_transparent = False
    w = bpy.data.worlds.new("studio")
    sc.world = w
    bg = w.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = (0.045, 0.047, 0.055, 1)     # near-black stage like the app
    bg.inputs["Strength"].default_value = 0.35
    # studio rig for a 160 mm object at ~0.45 m (energies tuned so the white shell sits near 0.8 under PBR Neutral)
    for name, loc, energy, size in (("LIGHT_key", (0.25, -0.30, 0.35), 4.2, 0.25),
                                    ("LIGHT_fill", (-0.35, -0.20, 0.15), 1.5, 0.35),
                                    ("LIGHT_rim", (0.0, 0.40, 0.25), 2.4, 0.30),
                                    ("LIGHT_under", (0.0, 0.0, -0.35), 1.2, 0.40)):
        ld = bpy.data.lights.new(name, "AREA")
        ld.energy, ld.size = energy, size
        ob = bpy.data.objects.new(name, ld)
        sc.collection.objects.link(ob)
        look_at(ob, Vector(loc), Vector((0, 0, 0)))
    cam = bpy.data.objects.new("CAM_sheet", bpy.data.cameras.new("CAM_sheet"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    return sc, cam


def rest_state():
    return {ob.name: (ob.location.copy(), ob.rotation_quaternion.copy()) for ob in bpy.data.objects
            if ob.get("motion")}


def apply_pose(pose):
    """pose = {node: (axis_gl, deg, translate_gl_mm)} applied in node-local glTF space like the viewer does."""
    for nm, (axis, deg, tr) in pose.items():
        ob = bpy.data.objects.get(nm)
        if ob is None:
            continue
        ob.rotation_mode = "QUATERNION"
        q = Quaternion(Vector(C.gl_to_bl(axis)), math.radians(deg)) if deg else Quaternion()
        R0 = ob.rotation_quaternion.to_matrix()       # translate in the pre-rotation node frame (as check_model)
        ob.location = ob.location + R0 @ (Vector(C.gl_to_bl(tr)) / 1000.0)
        ob.rotation_quaternion = ob.rotation_quaternion @ q


def motion_pose(nm, which=None, amount=1.0):
    ob = bpy.data.objects.get(nm)
    m = ob.get("motion") if ob else None
    if not m:
        return {}
    m = m.to_dict() if hasattr(m, "to_dict") else dict(m)
    t = m["type"]
    if t == "translate":
        return {nm: ([1, 0, 0], 0, [v * m["mm"] * amount for v in m["axis"]])}
    if t == "rotate":
        return {nm: (m["axis"], m["max_deg"] * amount, [0, 0, 0])}
    if t == "rocker":
        return {nm: (m["axis"], m["max_deg"] * amount, [0, -m["mm"] * amount, 0])}
    if t == "stick":
        return {nm: (m["tilt_x_axis"] if which == "x" else m["tilt_y_axis"], m["max_deg"] * amount, [0, 0, 0])}
    return {}


GLOW_OF = {v: k for k, v in C.GLOW_NODES.items()}
GLOW_GAIN = 1.1               # sheet only: additive halo strength relative to the light's emission strength / 3


def _emission_target(m):
    """(node, input) that sets a light material's colour: the Principled 'Emission Color' default, or - when the GLB
    has an emissive map (lightbar fade) - our own multiply node between the map and the colour."""
    nt = m.node_tree
    b = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    sock = b.inputs["Emission Color"]
    if not sock.is_linked:
        return sock
    mix = nt.nodes.get("SHEET_mul")
    if mix is None:
        tex = next((n for n in nt.nodes if n.type == "TEX_IMAGE"), None)
        mix = nt.nodes.new("ShaderNodeMix")
        mix.name = "SHEET_mul"
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = 1.0
        nt.links.new(tex.outputs["Color"], mix.inputs[6])
        nt.links.new(mix.outputs[2], sock)
    return mix.inputs[7]


def setup_glow(ob):
    """EEVEE stand-in for the viewer's additive halo: emission x COLOR_0 added over a transparent surface."""
    me = ob.data
    ca = me.color_attributes[0].name if me.color_attributes else None
    m = bpy.data.materials.new("SHEET_" + ob.name)
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    add = nt.nodes.new("ShaderNodeAddShader")
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    em = nt.nodes.new("ShaderNodeEmission")
    em.name = "GLOW_em"
    mul = nt.nodes.new("ShaderNodeMix")
    mul.name = "GLOW_mul"
    mul.data_type = "RGBA"
    mul.blend_type = "MULTIPLY"
    mul.inputs["Factor"].default_value = 1.0
    if ca:
        vc = nt.nodes.new("ShaderNodeVertexColor")
        vc.layer_name = ca
        nt.links.new(vc.outputs["Color"], mul.inputs[6])
    nt.links.new(mul.outputs[2], em.inputs["Color"])
    nt.links.new(tr.outputs[0], add.inputs[0])
    nt.links.new(em.outputs[0], add.inputs[1])
    nt.links.new(add.outputs[0], out.inputs["Surface"])
    m.surface_render_method = "BLENDED"
    me.materials.clear()
    me.materials.append(m)


def set_light(nm, rgb, strength=3.0):
    ob = bpy.data.objects.get(nm)
    if not ob or not ob.material_slots:
        return
    m = ob.material_slots[0].material
    b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    _emission_target(m).default_value = (*rgb, 1)
    b.inputs["Emission Strength"].default_value = strength
    g = bpy.data.objects.get(GLOW_OF.get(nm, ""))
    if g is not None and g.material_slots:
        nt = g.material_slots[0].material.node_tree
        if "GLOW_mul" in nt.nodes:
            nt.nodes["GLOW_mul"].inputs[7].default_value = (*rgb, 1)
            nt.nodes["GLOW_em"].inputs["Strength"].default_value = GLOW_GAIN * strength / 3.0 if max(rgb) > 0 else 0.0


VIEWS = {
    # name: (eye glTF mm, target glTF mm, lens mm)
    "front_hero": ((0, 190, 260), (0, 5, 0), 50),
    "top": ((0, 420, 1), (0, 0, 0), 50),
    "back_underside": ((0, -260, -170), (0, -5, 10), 50),
    "side_left": ((-380, 40, 0), (0, 0, 0), 50),
    "side_right": ((380, 40, 0), (0, 0, 0), 50),
    "rear_triggers": ((0, 40, -380), (0, 0, 0), 50),
    "macro_face_buttons": ((49.45 + 25, 90, -22.3 + 70), (49.45, 24, -22.3), 100),
    "macro_dpad": ((-49.5 - 25, 90, -22.3 + 70), (-49.5, 22, -22.3), 100),
    "macro_stick": ((25.45 + 30, 80, 60), (25.45, 20, -1), 100),
    "macro_lights": ((0, 110, 60), (0, 22, -25), 85),
    "macro_lights_alt": ((0, 110, 60), (0, 22, -25), 85),
    "macro_ps_mute": ((0, 80, 70), (0, 19, 2), 120),
    "lights_on_top": ((0, 330, 70), (0, 10, -12), 60),
    # read like spin frame 1019: from below, from the TV side, triggers at the top of the frame
    "macro_back_label": ((0, -125, -5.3 - 40), (0, -7, -5.3), 100),
    "macro_face_pressed": ((49.45 + 25, 90, -22.3 + 70), (49.45, 24, -22.3), 100),
    "macro_dpad_pressed": ((-49.5 - 25, 90, -22.3 + 70), (-49.5, 22, -22.3), 100),
    "pose_triggers_rear": ((0, 25, -230), (0, 0, -40), 60),
    "pose_pressed": ((-140, 160, 200), (0, 5, 0), 50),
    "pose_l2_side": ((-260, 30, -40), (-50, 5, -40), 85),
}
# v2 polish views (before/after macros; PROJECT_NOTES §32.4). Rendered for both GLBs by --polish.
POLISH_VIEWS = {
    "pol_face_top": ((49.45, 150, -22.3 + 6), (49.45, 24, -22.3), 120),          # straight on (face normal)
    "pol_face_angle": ((49.45 + 25, 90, -22.3 + 70), (49.45, 24, -22.3), 100),
    "pol_face_grazing": ((49.45 + 10, 52, -22.3 + 95), (49.45, 24, -22.3), 120),  # low angle: shell vs symbol
    "pol_ps_close": ((0, 62, 52), (0, 21, 1), 150),
    "pol_ps_side": ((8, 27.5, 48), (0, 21.6, -1.8), 160),                           # grazing: logo height
    "pol_white_front": ((0, 190, 260), (0, 5, 0), 50),
    "pol_white_patch": ((-62, 150, 10), (-62, 20, 10), 120),                       # flat-lit grip top
    "pol_lightbar": ((-95, 120, 60), (-28, 22, -30), 70),
    "pol_lightbar_top": ((0, 175, 25), (0, 22, -32), 70),
    "pol_player_leds": ((0, 78, 42), (0, 23, -16), 120),
    "pol_mute": ((0, 62, 58), (0, 18.5, 8.3), 150),
    "pol_arm_l2_parked": ((-230, -5, -34), (-49, -4, -37), 100),
    "pol_arm_l2_zone0": ((-230, -5, -34), (-49, -4, -37), 100),
    "pol_arm_l2_zone4": ((-230, -5, -34), (-49, -4, -37), 100),
    "pol_arm_rear": ((40, 10, -20), (-49, -5, -36), 70),                            # from inside the body
    "pol_arm_hidden": ((-260, 30, -40), (-50, 5, -40), 85),                         # shells on: arm stays hidden
}
VIEWS.update(POLISH_VIEWS)
# v3 face-button views (taller glossy caps, PROJECT_NOTES §32.6): face buttons AND D-pad in frame, seen from the
# player side at 0 / 45 deg / grazing, + macros of each cluster at grazing, a pressed check and a 3/4 hero.
FACE_VIEWS = {
    "fb_0": ((0, 262, -22 + 8), (0, 24, -22), 58),                      # straight down the face normal
    "fb_45": ((0, 24 + 178, -22 + 178), (0, 24, -22), 60),
    "fb_grazing": ((0, 24 + 82, -22 + 226), (0, 24, -24), 48),            # ~20 deg over the face
    "fb_grazing_face": ((49.45 - 8, 24 + 30, -22.3 + 112), (49.45, 23, -22.3), 120),
    "fb_grazing_dpad": ((-49.9 + 8, 24 + 30, -22.1 + 112), (-49.9, 23, -22.1), 120),
    "fb_pressed_grazing": ((49.45 - 8, 24 + 30, -22.3 + 112), (49.45, 23, -22.3), 120),
    "fb_hero": ((165, 170, 190), (4, 4, -4), 36),
}
VIEWS.update(FACE_VIEWS)
# v4 owner-feedback evidence (PROGRESS session 10): same views for the v3 and v4 GLBs (--only <names>)
FEEDBACK_VIEWS = {
    "v4_rear_box_a": ((0, 22, -250), (0, 2, -40), 55),                 # rear/top edge over SONY/USB-C (owner box a)
    "v4_top_corner": ((-70, 95, -150), (-25, 18, -42), 75),            # the lightbar wrapping the top corner
    "v4_create_corner": ((-95, 120, 60), (-28, 22, -30), 95),          # lightbar next to Create
    "v4_options_corner": ((95, 120, 60), (28, 22, -30), 95),           # lightbar next to Options
    "v4_ps_rest": ((8, 27.5, 48), (0, 21.6, -1.8), 160),               # = pol_ps_side (grazing: logo height)
    "v4_ps_pressed": ((8, 27.5, 48), (0, 21.6, -1.8), 160),
    "v4_mute": ((0, 62, 58), (0, 18.5, 8.3), 150),
    "v4_l2_000": ((-230, -10, -45), (-49, -8, -40), 85),
    "v4_l2_050": ((-230, -10, -45), (-49, -8, -40), 85),
    "v4_l2_100": ((-230, -10, -45), (-49, -8, -40), 85),
    "v4_l2_under_100": ((-90, -200, -110), (-50, -5, -35), 150),      # the gap above the pressed paddle (liner)
}
VIEWS.update(FEEDBACK_VIEWS)
POLISH_LIT = {nm: {"lightbar_left": ((0.06, 0.18, 1.0), 3.0), "lightbar_right": ((0.06, 0.18, 1.0), 3.0),
                   "mute_led": ((1.0, 0.42, 0.08), 3.0), **{f"player_led_{i}": ((1, 1, 1), 3.0) for i in range(5)}}
              for nm in ("pol_lightbar", "pol_lightbar_top", "pol_player_leds", "pol_mute", "v4_rear_box_a", "v4_top_corner",
                         "v4_create_corner", "v4_options_corner", "v4_mute")}
ARM_SHOW = {"trigger_l2", "trigger_l2_arm", "btn_l1"}         # arm views: everything else hidden (mechanism mode)

# lights per view: {node: (rgb, strength)}; anything not listed = ship state (lightbar blue, player_led_2 on)
LIGHTS = {
    "macro_lights": {"lightbar_left": ((1.0, 0.05, 0.55), 3.0), "lightbar_right": ((1.0, 0.05, 0.55), 3.0),
                     "mute_led": ((1.0, 0.42, 0.08), 3.0),
                     **{f"player_led_{i}": ((1, 1, 1), 3.0) for i in range(5)}},
    "macro_lights_alt": {"lightbar_left": ((0.05, 1.0, 0.2), 3.0), "lightbar_right": ((1.0, 0.55, 0.0), 3.0),
                         "mute_led": ((1.0, 0.42, 0.08), 3.0), "player_led_2": ((0, 0, 0), 0.0),
                         **{f"player_led_{i}": ((1, 1, 1), 3.0) for i in (0, 4)}},
    "macro_ps_mute": {"mute_led": ((1.0, 0.42, 0.08), 3.0)},
    "lights_on_top": {"lightbar_left": ((1.0, 0.05, 0.55), 3.0), "lightbar_right": ((1.0, 0.05, 0.55), 3.0),
                      "mute_led": ((1.0, 0.42, 0.08), 3.0),
                      **{f"player_led_{i}": ((1, 1, 1), 3.0) for i in range(5)}},
}

POSES = {
    "pose_pressed": [("btn_cross", None), ("btn_circle", None), ("dpad_up", None), ("stick_left", "x"),
                     ("stick_right", "y"), ("touchpad", None), ("trigger_l2", None), ("btn_l1", None),
                     ("btn_ps", None)],
    "pose_l2_side": [("trigger_l2", None), ("btn_l1", None)],
    "macro_face_pressed": [("btn_cross", None), ("btn_circle", None)],
    "fb_pressed_grazing": [("btn_cross", None), ("btn_circle", None)],
    "macro_dpad_pressed": [("dpad_up", None)],
    "pose_triggers_rear": [("trigger_l2", None), ("btn_r1", None)],
    # arm: amount = (9 - zone) / 9 for the arm; trigger at the matching travel (zone 4 -> 4/9) or at rest
    "pol_arm_l2_zone0": [("trigger_l2_arm", None, 1.0)],
    "pol_arm_l2_zone4": [("trigger_l2_arm", None, 5 / 9), ("trigger_l2", None, 4 / 9)],
    "pol_arm_l2_parked": [("trigger_l2", None, 1.0)],
    "pol_arm_rear": [("trigger_l2_arm", None, 1.0)],
    "pol_arm_hidden": [("trigger_l2_arm", None, 1.0)],
    "v4_ps_pressed": [("btn_ps", None)],
    "v4_l2_050": [("trigger_l2", None, 0.5)],
    "v4_l2_100": [("trigger_l2", None, 1.0)],
    "v4_l2_under_100": [("trigger_l2", None, 1.0)],
}


def render(sc, cam, name, out):
    eye, tgt, lens = VIEWS[name]
    cam.data.lens = lens
    cam.data.clip_start = 0.001
    look_at(cam, gl_mm(eye), gl_mm(tgt))
    sc.render.filepath = os.path.join(out, f"sheet_{name}.png")
    bpy.ops.render.render(write_still=True)
    print("@@SHEET", name)
    return sc.render.filepath


def compose(paths, out, cols=3):
    ims = []
    for p in paths:
        im = bpy.data.images.load(p)
        a = np.array(im.pixels[:], dtype=np.float32).reshape(im.size[1], im.size[0], 4)
        ims.append(a)
        bpy.data.images.remove(im)
    h, w = ims[0].shape[:2]
    rows = (len(ims) + cols - 1) // cols
    sheet = np.zeros((rows * h, cols * w, 4), np.float32)
    sheet[..., 3] = 1
    for k, a in enumerate(ims):
        r, c = divmod(k, cols)
        y0 = (rows - 1 - r) * h                         # Blender images are bottom-up
        sheet[y0:y0 + h, c * w:(c + 1) * w] = a[:h, :w]
    img = bpy.data.images.new("check_sheet", cols * w, rows * h, alpha=True)
    img.pixels = sheet.ravel()
    img.filepath_raw = os.path.join(out, "check_sheet.png")
    img.file_format = "PNG"
    img.save()
    print("@@SHEET wrote", img.filepath_raw)


def main():
    a = args()
    free = mem_free_pct()
    print("@@SHEET memory free %:", free)
    if free is None or free < MIN_FREE:
        raise SystemExit(f"memory guard: free {free} % < {MIN_FREE} % - not rendering (TRELLIS shares this Mac)")
    os.makedirs(a.out, exist_ok=True)
    sc, cam = setup_scene(a)
    for ob in bpy.data.objects:
        if ob.name in C.GLOW_NODES and ob.type == "MESH":
            setup_glow(ob)
    # like the viewer (lights.js: the lightbar diffuser is a neutral milky grey, sRGB 0.62/0.64/0.68): the GLB's
    # bluish base colour read as a lit blue band under the studio light where the emission map is 0 (box a)
    for nm in ("lightbar_left", "lightbar_right"):
        ob = bpy.data.objects.get(nm)
        if ob is not None and ob.material_slots and ob.material_slots[0].material:
            b = next(n for n in ob.material_slots[0].material.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
            if not b.inputs["Base Color"].is_linked:
                b.inputs["Base Color"].default_value = (0.342, 0.367, 0.42, 1.0)  # sRGB 0.62/0.64/0.68 -> linear
    rest = rest_state()
    done = []
    names = a.only or (list(POLISH_VIEWS) if a.polish else list(FACE_VIEWS) if a.face else
                       [v for v in VIEWS if v not in POLISH_VIEWS and v not in FACE_VIEWS and v not in FEEDBACK_VIEWS])
    for nm in names:
        if nm.startswith("pol_arm") and not bpy.data.objects.get("trigger_l2_arm"):
            print("@@SHEET skip", nm, "(no arm node in this GLB)")
            continue
        for k, (loc, q) in rest.items():                # reset every pose
            ob = bpy.data.objects[k]
            ob.rotation_mode = "QUATERNION"
            ob.location, ob.rotation_quaternion = loc.copy(), q.copy()
        for ob in bpy.data.objects:                     # arm views show the mechanism only
            if ob.type == "MESH":
                ob.hide_render = nm.startswith("pol_arm") and nm != "pol_arm_hidden" and ob.name not in ARM_SHOW
        fill = bpy.data.objects.get("LIGHT_armfill")
        if fill is None:
            ld = bpy.data.lights.new("LIGHT_armfill", "AREA")
            ld.energy, ld.size = 2.5, 0.3
            fill = bpy.data.objects.new("LIGHT_armfill", ld)
            sc.collection.objects.link(fill)
        eye, tgt, _ = VIEWS[nm]
        fill.hide_render = not (nm.startswith("pol_arm") and nm != "pol_arm_hidden")
        look_at(fill, gl_mm(eye) * 0.6 + gl_mm((0, 120, 0)) * 0.4, gl_mm(tgt))
        for l in ("lightbar_left", "lightbar_right"):
            set_light(l, (0.06, 0.18, 1.0), 3.0)
        for i in range(5):
            set_light(f"player_led_{i}", (1, 1, 1) if i == 2 else (0, 0, 0), 3.0 if i == 2 else 0.0)
        set_light("mute_led", (0, 0, 0), 0.0)
        for l, (rgb, s) in {**LIGHTS.get(nm, {}), **POLISH_LIT.get(nm, {})}.items():
            set_light(l, rgb, s)
        if nm in POSES:
            pose = {}
            for n, w, *amt in POSES[nm]:
                pose.update(motion_pose(n, w, *(amt or [1.0])))
            apply_pose(pose)
        done.append(render(sc, cam, nm, a.out))
        if mem_free_pct() is not None and mem_free_pct() < MIN_FREE:
            print("@@SHEET memory guard tripped mid-run; stopping (re-run with --only <missing views>)")
            break
    if a.no_compose or a.polish or a.face:
        print("@@SHEET this run:", len(done), "views (no compose)")
        return
    # resumable: compose every view of VIEWS that exists on disk (this run or an earlier one), in VIEWS order
    base = [v for v in VIEWS if v not in POLISH_VIEWS and v not in FACE_VIEWS and v not in FEEDBACK_VIEWS]
    have = [os.path.join(a.out, f"sheet_{v}.png") for v in base if os.path.exists(os.path.join(a.out, f"sheet_{v}.png"))]
    missing = [v for v in base if not os.path.exists(os.path.join(a.out, f"sheet_{v}.png"))]
    print("@@SHEET this run:", len(done), "views; sheet has", len(have), "; missing:", missing)
    compose(have, a.out)


if __name__ == "__main__":
    main()
