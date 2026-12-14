"""Shared constants for the Blender build of the DualSense (no bpy import here: also used by the numpy checks).

Coordinate systems (keep them straight; most bugs in this pipeline will be axis bugs):
  glTF / viewer : metres, +Y up (the face), -Z forward (trigger edge, toward the TV), +X player's right.
  Blender       : metres, +Z up, +Y forward (= glTF -Z), +X right. Helpers: gl_to_bl / bl_to_gl.
  plan (ANALYSIS.md): mm, X from the centre line, Z from the rear edge toward the player, H above the lowest grip point.
                  glTF mm = (X, H - 33, Z - 53).
The Blender glTF exporter (export_yup=True) maps Blender (x, y, z) -> glTF (x, z, -y).
"""

from __future__ import annotations

import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
HOME = os.path.expanduser("~")

# ------------------------------------------------------------------------------------------------ paths
SRC_DIR = os.path.join(HOME, "side-projects", "dualsense-3d-src", "sketchfab_878c1f")   # base model (outside repo)
WORK_DIR = os.path.join(HOME, "side-projects", "dualsense-3d-src", "work")              # .blend + bakes (outside repo)
BLEND_OUT = os.path.join(WORK_DIR, "dualsense_blender_v8.blend")      # v1 (s5) .. v7 (s15) kept
ASSET_DIR = os.path.join(REPO, "src", "dualsense_health", "ui", "assets", "model")
GLB_OUT = os.path.join(ASSET_DIR, "dualsense.glb")
GLB_SDF_BACKUP = os.path.join(ASSET_DIR, "dualsense_sdf_v0.glb")
GLB_STAGING = os.path.join(WORK_DIR, "dualsense_blender_v8.glb")        # export here first; copy to GLB_OUT after QA
GLB_V1_BACKUP = os.path.join(ASSET_DIR, "dualsense_blender_v1.glb")    # session-5 GLB, kept before the v2 install
GLB_V2_BACKUP = os.path.join(ASSET_DIR, "dualsense_blender_v2.glb")    # session-7 GLB, kept before the v3 install
GLB_V3_BACKUP = os.path.join(ASSET_DIR, "dualsense_blender_v3.glb")    # session-9 GLB, kept before the v4 install
GLB_V4_BACKUP = os.path.join(ASSET_DIR, "dualsense_blender_v4.glb")    # session-10 GLB, kept before the v5 install
GLB_V5_BACKUP = os.path.join(ASSET_DIR, "dualsense_blender_v5.glb")    # session-13 GLB, kept before the v6 install
GLB_V6_BACKUP = os.path.join(ASSET_DIR, "dualsense_blender_v6.glb")    # session-14 GLB, kept before the v7 install
GLB_V7_BACKUP = os.path.join(ASSET_DIR, "dualsense_blender_v7.glb")    # session-15 GLB, kept before the v8 install
MODEL_VERSION = 8                                                         # root extras.model_version (export.py)
MEDIA_FACE = os.path.join(HOME, ".local-tools", "media", "dualsense3d", "blender", "face_buttons")
MEDIA_POLISH = os.path.join(HOME, ".local-tools", "media", "dualsense3d", "blender", "polish")
CREDITS = os.path.join(ASSET_DIR, "CREDITS.md")
MEDIA = os.path.join(HOME, ".local-tools", "media", "dualsense3d", "blender")
CONTRACT = os.path.join(HERE, "contract_sdf_v0.json")
LABEL_SVG = os.path.join(HERE, "back_label_paths.svg")     # outlined variant: Blender's SVG importer ignores <text>
BLENDER = os.path.join(HOME, "Applications", "Blender.app", "Contents", "MacOS", "Blender")
RENDER_LOCK = os.path.join(HOME, "blender-mcp", "bin", "render_lock.sh")
QA_SCRIPTS = os.path.join(HOME, ".agents", "skills", "blender-asset-qa", "scripts")
EXPORT_SCRIPTS = os.path.join(HOME, ".agents", "skills", "blender-export-pipelines", "scripts")

CREDITS_TEXT = (
    '"Playstation 5 Dualsense" by AHarmlessPotato (https://sketchfab.com/AHarmlessPotato), licensed CC BY 4.0\n'
    "(https://creativecommons.org/licenses/by/4.0/). Modified: split into moving parts, rigged pivots, new materials,\n"
    "emissive lights, back label.\n"
    "Source: https://sketchfab.com/3d-models/playstation-5-dualsense-878c1f882808477ab81c2fe86d5a3936\n")

# ------------------------------------------------------------------------------------------------ target size
TARGET_MM = {"width_x": 160.0, "height_y": 66.0, "depth_z": 106.0}     # glTF axes (ANALYSIS §1)
SIZE_TOL_MM = 2.0
TRI_BUDGET = (50_000, 150_000)


def gl_to_bl(v):
    """glTF vector -> Blender vector."""
    x, y, z = v
    return (x, -z, y)


def bl_to_gl(v):
    x, y, z = v
    return (x, z, -y)


def plan_to_gl_mm(X, Z, H):
    return (X, H - 33.0, Z - 53.0)


# ------------------------------------------------------------------------------------------------ the contract
def load_contract(path=CONTRACT):
    with open(path) as fh:
        c = json.load(fh)
    c["by_name"] = {n["name"]: n for n in c["nodes"]}
    return c


REQUIRED = (["dualsense", "body_shell_white", "body_core_black", "back_shell", "touchpad", "touch_point_0",
             "touch_point_1", "lightbar_left", "lightbar_right", "mute_led", "actuator_left", "actuator_right",
             "btn_ps", "btn_create", "btn_options", "btn_mute", "btn_l1", "btn_r1", "trigger_l2", "trigger_r2",
             "stick_left", "stick_right"] + [f"btn_{n}" for n in ("cross", "circle", "square", "triangle")]
            + [f"dpad_{n}" for n in ("up", "down", "left", "right")] + [f"player_led_{i}" for i in range(5)])
NEW_NODES = ["back_label"]                    # decal mesh, static, child of back_shell
LIGHT_NODES = ["lightbar_left", "lightbar_right", "mute_led"] + [f"player_led_{i}" for i in range(5)]
EMPTY_NODES = ["actuator_left", "actuator_right", "touch_point_0", "touch_point_1"]
PARENT_OVERRIDES = {"mute_led": "btn_mute", "touch_point_0": "touchpad", "touch_point_1": "touchpad",
                    "back_label": "back_shell", "mute_led_glow": "btn_mute"}

# ------------------------------------------------------------------------------------------------ polish pass (v2)
# New nodes (session 7, PROJECT_NOTES §32.4). Glow helpers: thin additive halo meshes the viewer renders with the
# light's live colour (COLOR_0 = baked intensity); shipped with an invisible placeholder material (BLEND, alpha 0).
GLOW_NODES = {"lightbar_left_glow": "lightbar_left", "lightbar_right_glow": "lightbar_right",
              **{f"player_led_{i}_glow": f"player_led_{i}" for i in range(5)}, "mute_led_glow": "mute_led"}
# Adaptive-trigger motor arms (HANDOFF §4, optional): inside the trigger housing, hidden by default.
ARM_NODES = {"trigger_l2_arm": "trigger_l2", "trigger_r2_arm": "trigger_r2"}
POLISH_NODES = list(GLOW_NODES) + list(ARM_NODES)
# extras keys the build may ADD on top of the frozen contract (export.py keeps them, check_blender_glb.py allows them)
EXTRA_KEYS = {"trigger_l2": ("zones",), "trigger_r2": ("zones",),
              "lightbar_left": ("uv", "fade", "glow"), "lightbar_right": ("uv", "fade", "glow"),
              **{f"player_led_{i}": ("glow",) for i in range(5)}, "mute_led": ("glow",)}
POLISH_NODE_KEYS = ("glow", "motion", "visible_default", "mechanism", "uv", "note")
# Contract VALUE changes with evidence (BLENDER_BRIEF §1b, inspiration-video check, PROGRESS session 7). Merged into
# extras.motion of the contract node; schema unchanged.
# v7 (owner, PROJECT_NOTES §32.12): 255 = the FIRST STOP, the ONE trigger-travel value. Measured on the ORIGINAL v5
# shells (work/s15/rim_x.py): up to 23 deg every trigger/shell contact stays in the recess rim band (max 3.0 mm
# from the shell's open edge, = at rest); from 24 deg the paddle cuts into the grip's outer surface (3.3, 3.5, ...
# 6.3 mm at 40). v3 was 20, v4-v6 36 (the deep bay).
# v8 (s16b): the owner's reference video measured the real full R2 pull = 20.1 deg (+-3; first stop 10.3) ->
# docs/3d/trigger_video_result.md. The v8 trigger is trimmed for 0..20 (+0.5 pad).
TRIGGER_MAX_DEG = 23.0   # v9c (s22): owner "it can still go a little more down"; video 20.1 +- 3 deg
MOTION_OVERRIDES = {
    **{n: {"max_deg": 15.0,
           "note": "x>128 tilts toward +X, y>128 (stick pulled toward the player) toward +Z; max 15 deg = the "
                   "inspiration video's clamp (cap circles at 40 px = 6.0 mm on a 23.8 mm lever)"}
       for n in ("stick_left", "stick_right")},
    # v4 (owner: "the actual controller goes much further down"): full travel = the paddle's real bottom-out. No
    # pressed reference exists; the stop is the contact geometry (the paddle's lower band meets the grip cavity at
    # 38.0 deg in work/v4/trigger_sweep_v3.json; on the fitted Sony spin-set side frames 1010/1028 the lip's path meets
    # the grip outline at the same angle) minus ~1 mm of lip clearance -> 36 deg (tip chord 9.2 -> 16.3 mm).
    # v9 (s20, owner's annotated arc, OWNER_FEEDBACK 2026-12-13 03:06): the hinge is the paddle's TOP-FRONT corner
    # (build_config.trigger_hinge_gl_mm), so the bottom tip sweeps UP and INTO the grip (v8: the hinge sat 12.8 mm
    # behind the tip and the tip dropped 3 mm into the grip below the slot). Axis/sign unchanged.
    **{n: {"max_deg": TRIGGER_MAX_DEG,
           "note": f"angle = -(value/255)*{TRIGGER_MAX_DEG:g} deg about local +X; hinge = the paddle's top-front "
                   "corner, so the tip moves up (+Y) and back into the grip (+Z); "
                   "255 = the first stop (the paddle meets the grip's outer surface beyond its recess rim). "
                   "Adaptive effects never stop the drawn trigger: it follows the reported analog value"}
       for n in ("trigger_l2", "trigger_r2")},
    # v9 (s20, owner): L1/R1 = a plain press button. The contract's 6-deg front-edge hinge is REPLACED (type change):
    # 1.2 mm along minus the cap's area-weighted front+top normal (work/s20/l1_axis.py: n = (-+0.13, 0.52, -0.84);
    # the x part is dropped so both bumpers press straight in).
    # v9d (s28): 1.2 mm on (0,-0.529,0.849) left the pressed L1/R1 only 0.06 mm above the L2/R2 paddle top (v9c too);
    # 1.0 mm (owner range 1.0-1.5) on an axis tipped 3.2 deg further inward (y -0.48) gives >= 0.2 mm (work/s28/l1probe.py).
    # v10 (s30): the front+top average was WRONG (the top face pulled it ~30 deg DOWN; owner: "pushed down, not in").
    # The finger face is the FRONT cluster only (work/s30/bumper_axis.py: 342 mm2, normal (-+0.08, 0.073, -0.994),
    # ~vertical as in reference bumper_l1_side) -> axis = its reverse, 4.2 deg below horizontal. work/s30/bprobe.py:
    # 0 crossings vs the L2/R2 paddle 0..24 deg, back_shell clearance 0.022 mm, 61 new body_core_black contacts (hidden
    # core; the v9c axis had 175).
    **{n: {"type": "translate", "axis": [0.0, -0.073, 0.997], "mm": 1.0, "field": f"buttons.{n[4:]}",
           "note": "press button: 1.0 mm INTO the body along the reversed front-face normal (4 deg below horizontal)"}
       for n in ("btn_l1", "btn_r1")},
}


def expected_extras(name, contract=None):
    """the contract extras of `name` with MOTION_OVERRIDES applied (deep copy), or None."""
    con = contract or load_contract()
    n = con["by_name"].get(name)
    if not n or not n.get("extras"):
        return None
    ex = json.loads(json.dumps(n["extras"]))
    if name in MOTION_OVERRIDES and "motion" in ex:
        o = MOTION_OVERRIDES[name]
        if o.get("type", ex["motion"].get("type")) != ex["motion"].get("type"):
            ex["motion"] = {"field": ex["motion"].get("field")}   # type change: no stale keys (max_deg, ...)
        ex["motion"].update(o)
    return ex

# ------------------------------------------------------------------------------------------------ split specs
# How each moving/light part is cut out of the base mesh. Strategies are tried in order until one yields faces:
#   object:<regex>    an imported object whose name matches (the C4D export may already have separate objects)
#   material:<regex>  faces whose material name matches
#   loose             loose parts (mesh islands) whose bbox centre lies inside `vol`
#   volume            faces whose centroid lies inside `vol` (last resort; needs a cap afterwards)
# `vol` = fallback selection volume in glTF mm, from ANALYSIS §4/§8 and the SDF pivots:
#   ("cyl", centre(x, z), radius, y_min, y_max)   vertical cylinder (along glTF Y)
#   ("box", (x0, y0, z0), (x1, y1, z1))
# All regexes are PLACEHOLDERS until inventory.py has listed the real names (BLENDER_PLAN step 2).
FACE_Y = 26.5   # face-button cap top height in the SDF model (glTF mm); re-measure on the base model

SPLIT = {
    "btn_triangle": dict(try_=["object:(?i)triangle", "material:(?i)triangle|face.?button", "loose"],
                         vol=("cyl", (49.45, -34.0), 5.6, 18.0, 30.0)),
    "btn_square": dict(try_=["object:(?i)square", "material:(?i)square|face.?button", "loose"],
                       vol=("cyl", (37.75, -22.3), 5.6, 18.0, 30.0)),
    "btn_circle": dict(try_=["object:(?i)circle", "material:(?i)circle|face.?button", "loose"],
                       vol=("cyl", (61.15, -22.3), 5.6, 18.0, 30.0)),
    "btn_cross": dict(try_=["object:(?i)cross|\\bx\\b", "material:(?i)cross|face.?button", "loose"],
                      vol=("cyl", (49.45, -10.6), 5.6, 18.0, 30.0)),
    "dpad_up": dict(try_=["object:(?i)d.?pad.*up", "loose", "volume"], vol=("box", (-54.0, 18.0, -35.0), (-45.0, 30.0, -25.5))),
    "dpad_down": dict(try_=["object:(?i)d.?pad.*down", "loose", "volume"], vol=("box", (-54.0, 18.0, -19.2), (-45.0, 30.0, -9.0))),
    "dpad_left": dict(try_=["object:(?i)d.?pad.*left", "loose", "volume"], vol=("box", (-62.5, 18.0, -26.8), (-52.8, 30.0, -17.8))),
    "dpad_right": dict(try_=["object:(?i)d.?pad.*right", "loose", "volume"], vol=("box", (-46.2, 18.0, -26.8), (-36.5, 30.0, -17.8))),
    "stick_left": dict(try_=["object:(?i)(stick|analog|thumb).*(l|left)", "loose"],
                       vol=("cyl", (-25.45, -0.6), 11.5, 8.0, 34.0)),
    "stick_right": dict(try_=["object:(?i)(stick|analog|thumb).*(r|right)", "loose"],
                        vol=("cyl", (25.45, -0.6), 11.5, 8.0, 34.0)),
    "touchpad": dict(try_=["object:(?i)touch.?pad", "material:(?i)touch", "loose", "volume"],
                     vol=("box", (-32.5, 18.0, -52.5), (32.5, 30.0, -16.5))),
    "btn_ps": dict(try_=["object:(?i)\\bps\\b|home|logo.?button", "loose"], vol=("cyl", (0.0, -2.0), 5.2, 18.0, 28.0)),
    "btn_create": dict(try_=["object:(?i)create|share", "loose"], vol=("cyl", (-37.15, -39.7), 4.6, 18.0, 29.0)),
    "btn_options": dict(try_=["object:(?i)option", "loose"], vol=("cyl", (37.15, -39.7), 4.6, 18.0, 29.0)),
    "btn_mute": dict(try_=["object:(?i)mute", "loose"], vol=("box", (-4.6, 18.0, 6.2), (4.6, 27.0, 9.8))),
    "btn_l1": dict(try_=["object:(?i)(l1|bumper.*l)", "loose"], vol=("box", (-62.0, 8.0, -56.0), (-37.0, 26.0, -44.5))),
    "btn_r1": dict(try_=["object:(?i)(r1|bumper.*r)", "loose"], vol=("box", (37.0, 8.0, -56.0), (62.0, 26.0, -44.5))),
    "trigger_l2": dict(try_=["object:(?i)(l2|trigger.*l)", "loose"], vol=("box", (-62.0, -20.0, -56.0), (-37.0, 9.0, -30.0))),
    "trigger_r2": dict(try_=["object:(?i)(r2|trigger.*r)", "loose"], vol=("box", (37.0, -20.0, -56.0), (62.0, 9.0, -30.0))),
    # lights: thin strips / dots, usually NOT separate in a game-art model -> duplicate faces in the volume, offset out
    "lightbar_left": dict(try_=["object:(?i)light.?bar.*(l|left)", "material:(?i)light.?bar|emiss", "volume"],
                          vol=("box", (-34.5, 20.0, -47.5), (-28.0, 28.0, -22.0))),
    "lightbar_right": dict(try_=["object:(?i)light.?bar.*(r|right)", "material:(?i)light.?bar|emiss", "volume"],
                           vol=("box", (28.0, 20.0, -47.5), (34.5, 28.0, -22.0))),
    "player_led_0": dict(try_=["volume"], vol=("box", (-7.2, 22.0, -16.8), (-4.8, 28.0, -14.0))),
    "player_led_1": dict(try_=["volume"], vol=("box", (-4.2, 22.0, -16.8), (-1.8, 28.0, -14.0))),
    "player_led_2": dict(try_=["volume"], vol=("box", (-1.2, 22.0, -16.8), (1.2, 28.0, -14.0))),
    "player_led_3": dict(try_=["volume"], vol=("box", (1.8, 22.0, -16.8), (4.2, 28.0, -14.0))),
    "player_led_4": dict(try_=["volume"], vol=("box", (4.8, 22.0, -16.8), (7.2, 28.0, -14.0))),
    "mute_led": dict(try_=["material:(?i)mute.*(led|light)|orange", "volume"], vol=("box", (-3.6, 20.0, 6.8), (3.6, 27.0, 9.2))),
}

# ------------------------------------------------------------------------------------------------ pivot rules
# rule names are implemented in build.py (pivot_*). Fallback = the SDF contract pivot (contract_sdf_v0.json).
PIVOT = {
    **{f"btn_{n}": "cap_top_centre" for n in ("cross", "circle", "square", "triangle", "ps", "create", "options", "mute")},
    **{f"dpad_{n}": "rocker_centre" for n in ("up", "down", "left", "right")},
    "stick_left": "sphere_fit", "stick_right": "sphere_fit",
    "btn_l1": "hinge_front_edge", "btn_r1": "hinge_front_edge",
    "trigger_l2": "hinge_top", "trigger_r2": "hinge_top",
    "touchpad": "hinge_rear_edge",
    **{n: "part_centre" for n in LIGHT_NODES},
    **{n: "contract" for n in EMPTY_NODES},
}

# ------------------------------------------------------------------------------------------------ materials
# Principled BSDF targets (linear base colour unless noted). The base model's own textures (normal maps, symbol
# masks, grip pattern) are KEPT where they exist; these factors override/extend them. glTF extension in [].
MATERIALS = {
    "face_button_glass": dict(roughness=0.06, coat_weight=1.0, coat_roughness=0.03, ior=1.5,
                              transmission=0.0, transmission_try=0.35,     # [KHR_materials_clearcoat/_transmission]
                              note="glossy, slightly translucent; symbols stay crisp (keep base symbol texture)"),
    "dpad_glass": dict(roughness=0.07, coat_weight=1.0, coat_roughness=0.04, ior=1.5),
    "small_button_gloss": dict(roughness=0.10, coat_weight=0.8, coat_roughness=0.05),     # PS / Create / Options
    "lightbar_left": dict(base=(0.30, 0.36, 0.62), roughness=0.45, emissive=(0.06, 0.18, 1.0), strength=3.0,
                          transmission_try=0.5),
    "lightbar_right": dict(base=(0.30, 0.36, 0.62), roughness=0.45, emissive=(0.06, 0.18, 1.0), strength=3.0,
                           transmission_try=0.5),
    "mute_led": dict(base=(0.10, 0.09, 0.085), roughness=0.3, emissive=(0.0, 0.0, 0.0), strength=3.0,
                     extras={"emissive_on": [1.0, 0.42, 0.08], "emissive_strength": 3.0}),
    # off state = the black core's colour (the real LEDs are invisible behind the slit until lit)
    **{f"player_led_{i}": dict(base=(0.028, 0.030, 0.045), roughness=0.45,
                               emissive=(1.0, 1.0, 1.0) if i == 2 else (0.0, 0.0, 0.0), strength=3.0,
                               extras={"emissive_on": [1.0, 1.0, 1.0], "emissive_strength": 3.0}) for i in range(5)},
    "back_label_ink": dict(base="SONY_LOGO_INK", roughness=0.5, alpha_mode="MASK", alpha_cutoff=0.5,
                           note="colour sampled from the base model's SONY logo (plan step 9)"),
    # v2 polish: the face-button / D-pad clear caps. Constant (no base texture alpha: its island edges bled opaque
    # white into the caps), single-sided, inner ceiling removed (it sat 0.05 mm over the symbol core = double veil)
    "clear_glass": dict(base=(0.93, 0.94, 0.96), alpha=0.10, roughness=0.04, coat_weight=1.0, coat_roughness=0.02,
                        ior=1.5),
    "trigger_arm": dict(base=(0.42, 0.43, 0.45), metallic=0.7, roughness=0.32),
    # the symbol core under a clear cap (face buttons, D-pad): satin, no coat (the cap carries the gloss)
    "print_plane": dict(roughness=0.42, specular_level=0.3),
}
FACE_BUTTONS = ["btn_cross", "btn_circle", "btn_square", "btn_triangle"]
GLOSS_NODES = {**{n: "face_button_glass" for n in FACE_BUTTONS},
               **{f"dpad_{n}": "dpad_glass" for n in ("up", "down", "left", "right")},
               "btn_ps": "small_button_gloss", "btn_create": "small_button_gloss", "btn_options": "small_button_gloss"}

# back label placement. Underside centre, read from below with the triggers at the top (as in spin frame 1019):
#   SVG +x (reading direction) -> glTF -X (player's left), SVG +y (down the label) -> glTF +Z (toward the player),
#   label normal ~ glTF -Y (projected onto the curved underside along its local normal).
# Canvas centre ESTIMATE: SONY(R) centred on X = 0 at plan Z ~ 56.6 (frame 1019, rough); SONY sits 8.9 mm below the
# canvas centre -> canvas centre plan Z ~ 47.7. Refine by projecting frame 1019 with the fitted camera
# (compare_ref.py: lean 16.4 deg, yaw 180) onto the base model, plan step 9.
LABEL = dict(size_mm=(42.4, 21.2), centre_plan_XZ=(0.0, 47.7), sony_centre_plan_XZ=(0.0, 56.6),
             svg_x_dir_gl=(-1.0, 0.0, 0.0), svg_y_dir_gl=(0.0, 0.0, 1.0), normal_gl=(0.0, -1.0, 0.0),
             offset_mm=0.04, texture_px=(4096, 2048))
