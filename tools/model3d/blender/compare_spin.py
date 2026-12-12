"""Side-by-side of the exported GLB (EEVEE, textured) against the PRIVATE Sony spin-set frames, with the fitted
spin-set camera of tools/model3d/compare_ref.py (lean 16.44 deg, 14.947 px/mm, perspective 425 mm).

    ~/blender-mcp/bin/render_lock.sh ~/Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup \
        --python-exit-code 1 -P tools/model3d/blender/compare_spin.py -- [--glb PATH] [--frames 1001 1010 1019]

Reads reference/photos/online/sony_spinset/frame_<n>.jpg at run time (never copied, never a texture) and writes ONLY
to <local media folder>/dualsense3d/blender/: compare_spin_<n>.png per frame + compare_spinset.png (rows: reference |
model | 50 % overlay). Memory guard as render_sheet.py.
"""

from __future__ import annotations

import argparse
import math
import os
import sys

import bpy
import numpy as np
from mathutils import Matrix, Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402
from render_sheet import mem_free_pct, MIN_FREE  # noqa: E402

SPIN = os.path.join(C.REPO, "reference", "photos", "online", "sony_spinset")
CAM = dict(LEAN=16.44, ELEV=-0.10, S=14.947, YAW0=-0.034, DIST=425.0, CX=239.5 * 8, CY=123.4 * 8, W=3840, H=2160)
BOX = (int(CAM["CX"] - 1350), int(CAM["CY"] - 1000), int(CAM["CX"] + 1350), int(CAM["CY"] + 1050))


def axis_angle(axis, deg):
    return np.array(Matrix.Rotation(math.radians(deg), 3, Vector(axis)))


def model_to_world(frame):
    """same as compare_ref.model_to_world (glTF model coords -> camera world: camera looks along -Z, +Y up)."""
    M0 = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]], float)
    yaw = (-10.0 * (frame - 1001)) % 360.0 + CAM["YAW0"]
    return axis_angle([1, 0, 0], CAM["ELEV"]) @ axis_angle([0, 1, 0], yaw) @ axis_angle([1, 0, 0], -CAM["LEAN"]) @ M0


def gl_to_bl(v):
    return Vector((v[0], -v[2], v[1]))


def setup(glb, q):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    assert bpy.ops.import_scene.gltf(filepath=glb) == {"FINISHED"}
    sc = bpy.context.scene
    sc.render.engine = "BLENDER_EEVEE"
    sc.view_settings.view_transform = "Khronos PBR Neutral"
    sc.render.resolution_x, sc.render.resolution_y = int(CAM["W"] * q), int(CAM["H"] * q)
    sc.render.film_transparent = True            # alpha -> silhouette bbox; composited on white below
    sc.render.image_settings.color_mode = "RGBA"
    w = bpy.data.worlds.new("w")
    sc.world = w
    bg = w.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = (1, 1, 1, 1)          # white sweep like the spin set
    bg.inputs["Strength"].default_value = 0.55
    for name, loc, e in (("LIGHT_key", (0.3, -0.35, 0.45), 5.0), ("LIGHT_fill", (-0.4, -0.25, 0.2), 2.0),
                         ("LIGHT_top", (0.0, 0.1, 0.6), 3.0)):
        ld = bpy.data.lights.new(name, "AREA")
        ld.energy, ld.size = e, 0.4
        ob = bpy.data.objects.new(name, ld)
        sc.collection.objects.link(ob)
        f = (-Vector(loc)).normalized()
        r = f.cross(Vector((0, 0, 1))).normalized()
        u = r.cross(f)
        ob.matrix_world = Matrix.Translation(Vector(loc)) @ Matrix((r, u, -f)).transposed().to_4x4()
    cam = bpy.data.objects.new("CAM_spin", bpy.data.cameras.new("CAM_spin"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cd = cam.data
    cd.sensor_fit = "HORIZONTAL"
    cd.sensor_width = 36.0
    cd.lens = CAM["S"] * CAM["DIST"] * 36.0 / CAM["W"]          # f_px = S * DIST
    # the model origin projects to (CX, CY) in frame pixels (y down): shift the window, units of the sensor width
    cd.shift_x = (CAM["W"] / 2 - CAM["CX"]) / CAM["W"]
    cd.shift_y = (CAM["CY"] - CAM["H"] / 2) / CAM["W"]
    cd.clip_start, cd.clip_end = 0.01, 5.0
    return sc, cam


def place(cam, frame):
    R = model_to_world(frame)
    vd = R.T @ np.array([0, 0, -1.0])             # view direction in model (glTF) coords
    up = R.T @ np.array([0, 1.0, 0])
    eye = -vd * CAM["DIST"] / 1000.0
    f, u = gl_to_bl(vd).normalized(), gl_to_bl(up).normalized()
    r = f.cross(u).normalized()
    u = r.cross(f)
    cam.matrix_world = Matrix.Translation(gl_to_bl(eye)) @ Matrix((r, u, -f)).transposed().to_4x4()


def load_rgba(path):
    im = bpy.data.images.load(path)
    a = np.array(im.pixels[:], np.float32).reshape(im.size[1], im.size[0], 4)[::-1]   # top-down
    bpy.data.images.remove(im)
    return a


def crop(a, x0, y0, x1, y1, fill=1.0):
    """crop with white padding where the box leaves the frame (the fitted box starts above the frame top)."""
    p = max(0, -x0, -y0, x1 - a.shape[1], y1 - a.shape[0])
    if p:
        a = np.pad(a, ((p, p), (p, p), (0, 0)), constant_values=fill)
    return a[y0 + p:y1 + p, x0 + p:x1 + p]


def resize_nn(a, h, w):
    ys = (np.arange(h) * a.shape[0] / h).astype(int)
    xs = (np.arange(w) * a.shape[1] / w).astype(int)
    return a[ys][:, xs]


def save(a, path):
    h, w = a.shape[:2]
    img = bpy.data.images.new(os.path.basename(path), w, h, alpha=True)
    img.pixels = np.ascontiguousarray(a[::-1]).ravel()
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--glb", default=C.GLB_STAGING)
    ap.add_argument("--frames", nargs="*", type=int, default=[1001, 1010, 1019])
    ap.add_argument("--q", type=float, default=0.25)
    ap.add_argument("--out", default=C.MEDIA)
    a = ap.parse_args(argv)
    free = mem_free_pct()
    if free is None or free < MIN_FREE:
        raise SystemExit(f"memory guard: free {free} % < {MIN_FREE} %")
    os.makedirs(a.out, exist_ok=True)
    sc, cam = setup(a.glb, a.q)
    x0, y0, x1, y1 = (int(v * a.q) for v in BOX)
    rows = []
    for f in a.frames:
        place(cam, f)
        tmp = os.path.join(C.WORK_DIR, f"_spin_{f}.png")
        sc.render.filepath = tmp
        bpy.ops.render.render(write_still=True)
        mod = crop(load_rgba(tmp), x0, y0, x1, y1, fill=0.0)
        al = mod[..., 3:4]
        mod = mod * al + (1.0 - al)                       # over white like the spin-set sweep
        mod[..., 3] = 1.0
        ref = load_rgba(os.path.join(SPIN, f"frame_{f}.jpg"))
        ref = crop(resize_nn(ref, int(CAM["H"] * a.q), int(CAM["W"] * a.q)), x0, y0, x1, y1)
        os.remove(tmp)
        ys, xs = np.nonzero(al[..., 0] > 0.5)
        ys2, xs2 = np.nonzero(ref[..., :3].min(2) < 0.85)
        print(f"@@SPIN {f} silhouette bbox px  model x {xs.min()}-{xs.max()} y {ys.min()}-{ys.max()}   "
              f"reference x {xs2.min()}-{xs2.max()} y {ys2.min()}-{ys2.max()}  (scale {a.q * CAM['S']:.2f} px/mm)")
        ov = ref * 0.5 + mod * 0.5
        row = np.concatenate([ref, mod, ov], axis=1)
        row[..., 3] = 1.0
        save(row, os.path.join(a.out, f"compare_spin_{f}.png"))
        rows.append(row)
        print("@@SPIN", f)
    save(np.concatenate(rows, axis=0), os.path.join(a.out, "compare_spinset.png"))
    print("@@SPIN wrote", os.path.join(a.out, "compare_spinset.png"), "(columns: reference | model | overlay)")


if __name__ == "__main__":
    main()
