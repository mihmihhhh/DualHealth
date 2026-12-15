#!/usr/bin/env python3
"""VOID TEST: is the DualSense a closed device in every pose? (session 14, PROJECT_NOTES §32.11)

    uv run --with scipy --with pillow python tools/model3d/void_test.py [--model dualsense_blender_v5.glb] \
        [--out DIR] [--json OUT.json] [--sheet SHEET.jpg] [--size 640x420]

Runs the REAL viewer (Qt WebEngine, three.js, the shipped rig) offscreen-ish (a normal demo window; only the canvas
is read, never the desktop) and, for every pose x camera:
  * every mesh gets a flat diagnostic material: front faces = grey (luminance of the part's own colour, simple
    Lambert), BACK faces = pure yellow (a back face seen from outside = the inside of a shell), except the dark
    interior liner (material well_dark: wells, pockets, sockets, cups), which is dark from both sides in the viewer;
  * clear glass caps and the additive glow helpers are hidden (you see through them on the real controller, so what
    lies behind them is what counts); the motor arms stay hidden (as in the viewer);
  * clear colour = pure magenta, no environment, no stage;
  * renders into an offscreen render target (no MSAA: hard pixels) and classifies each pixel in the page.
Counts (Python, scipy): the silhouette = non-magenta pixels, closed (disk r CLOSE_PX = 4 px) + holes filled, eroded
3 px (the outline is never counted; r 14 px bridged the open notch between a stick cap and the body's horizon). void px = magenta inside it (background seen THROUGH the device); interior px = yellow
inside it (the inside of a shell seen through a gap). Target: 0 / 0.
Poses: rest; both sticks at full tilt in 8 directions; both sticks pressed (L3/R3); every button pressed (face,
D-pad x4, L1/R1, PS, Create, Options, mute, touchpad click) + L2/R2 100 %; L2/R2 50 %; L2/R2 100 %.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))

# glTF mm (model space): +Y up (the face), -Z toward the TV (triggers), +X player's right.
# name: (camera position, target)
CAMS: dict[str, tuple[tuple[float, float, float], tuple[float, float, float]]] = {
    "top": ((0, 260, 40), (0, 0, -5)),
    "q_front_left": ((-150, 150, -150), (0, 5, -10)),
    "q_front_right": ((150, 150, -150), (0, 5, -10)),
    "q_player_left": ((-160, 130, 170), (0, 5, 0)),
    "q_player_right": ((160, 130, 170), (0, 5, 0)),
    "graze_left": ((-230, 42, 0), (0, 20, -10)),
    "graze_right": ((230, 42, -20), (0, 20, -10)),
    "graze_front": ((0, 40, -230), (0, 18, -10)),
    "back_3q_low": ((130, -45, -190), (35, -5, -35)),       # owner photo 03: three-quarter back, triggers
    "below": ((0, -260, 20), (0, 0, 0)),
    "side_right": ((240, 0, -40), (40, -5, -35)),
    "stick_l_close": ((-75, 70, 45), (-25.5, 21, -0.6)),
    "stick_r_close": ((75, 70, 45), (25.5, 21, -0.6)),
    "stick_l_graze": ((-25.5, 36, -75), (-25.5, 20, -0.6)),
    "stick_r_graze": ((90, 34, -0.6), (25.5, 20, -0.6)),
    "face_close": ((85, 80, 20), (49.5, 22, -22)),
    "dpad_close": ((-85, 80, 20), (-49.5, 22, -22)),
    "centre_close": ((0, 75, 65), (0, 20, -12)),
    "bumper_r_close": ((95, 35, -115), (48, 2, -42)),
    "trigger_l_below": ((-85, -70, -105), (-48, -6, -40)),
}

CLOSE_PX = 4        # silhouette closing radius: bridges slits < 8 px; enclosed holes of any size are filled anyway
DIRS8 = {"N": (0, -1), "NE": (1, -1), "E": (1, 0), "SE": (1, 1), "S": (0, 1), "SW": (-1, 1), "W": (-1, 0),
         "NW": (-1, -1)}
BUTTONS = ["btn_cross", "btn_circle", "btn_square", "btn_triangle", "dpad_up", "dpad_down", "dpad_left", "dpad_right",
           "btn_l1", "btn_r1", "btn_ps", "btn_create", "btn_options", "btn_mute", "touchpad"]


def poses(tilt: float = 1.0, each: bool = False) -> dict[str, dict]:
    out: dict[str, dict] = {"rest": {}}
    if each:                                         # diagnostics: one pressed part per pose (--each)
        for b in BUTTONS:
            out[f"press_{b}"] = {b: 1}
    for k, (x, y) in DIRS8.items():
        r = (x * x + y * y) ** 0.5
        s = {"x": x / r * tilt, "y": y / r * tilt, "p": 0}
        out[f"sticks_{k}"] = {"stick_left": s, "stick_right": s}
    out["sticks_pressed"] = {"stick_left": {"x": 0, "y": 0, "p": 1}, "stick_right": {"x": 0, "y": 0, "p": 1}}
    out["buttons_all"] = {**{b: 1 for b in BUTTONS}, "trigger_l2": 1, "trigger_r2": 1}
    out["triggers_50"] = {"trigger_l2": 0.5, "trigger_r2": 0.5}
    out["triggers_100"] = {"trigger_l2": 1, "trigger_r2": 1}
    return out


JS_SETUP = r"""
(() => {
  const { THREE, scene, renderer } = dsh._debug;
  const model = dsh._debug.model, rig = dsh._debug.rig;
  if (window.__void) return "again";
  // keep only the chain scene -> ... -> model visible
  const keep = new Set();
  for (let o = model; o; o = o.parent) keep.add(o);
  const hideSiblings = (o) => { for (const c of o.children) if (!keep.has(c)) c.visible = false; };
  for (let o = model.parent; o; o = o.parent) hideSiblings(o);
  scene.environment = null;
  scene.fog = null;
  const vs = `varying vec3 vN; void main(){ vN = normalize(normalMatrix * normal);
              gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`;
  const fs = `uniform float uL; uniform float uId; uniform float uDark; varying vec3 vN; void main(){
      if (!gl_FrontFacing && uDark < 0.5) { gl_FragColor = vec4(1.0, 1.0, uId / 255.0, 1.0); return; }
      float d = max(dot(normalize(vN), normalize(vec3(0.35, 0.75, 0.55))), 0.0);
      float l = clamp(uL * (0.45 + 0.55 * d), 0.08, 0.95);
      gl_FragColor = vec4(vec3(l), 1.0); }`;
  let hidden = 0, swapped = 0;
  const idNames = [""];
  // the dark interior liner (wells, pocket, sockets, cups) is double-sided dark in the viewer: seeing its back IS
  // seeing the dark inside of a closed device, so its back faces count as front faces here
  const DARK = /^well_dark/;
  model.traverse((o) => {
    if (!o.isMesh) return;
    const mats = Array.isArray(o.material) ? o.material : [o.material];
    const m0 = mats[0] || {};
    const nm = (o.name || "") + " " + (m0.name || "");
    if (/glow|glass|_arm\b|_arm_/.test(nm) || m0.transparent || m0.blending === THREE.AdditiveBlending ||
        (m0.opacity !== undefined && m0.opacity < 0.99)) {
      o.visible = false; o.userData.voidHidden = true; hidden++; return;
    }
    let lum = 0.6;
    if (m0.color) lum = 0.2126 * m0.color.r + 0.7152 * m0.color.g + 0.0722 * m0.color.b;
    lum = 0.25 + 0.7 * Math.sqrt(Math.max(0, Math.min(1, lum)));
    let nodeName = o.name;
    for (let p = o; p && p !== model; p = p.parent) if (p.userData && p.userData.motion || /^(body_|back_|btn_|dpad_|stick_|trigger_|touchpad|lightbar|player_led|mute)/.test(p.name)) { nodeName = p.name; break; }
    idNames.push(nodeName + ":" + (m0.name || "?"));
    const id = Math.min(50, idNames.length - 1);
    o.material = new THREE.ShaderMaterial({ vertexShader: vs, fragmentShader: fs, side: THREE.DoubleSide,
                                            uniforms: { uL: { value: lum }, uId: { value: id }, uDark: { value: DARK.test(m0.name || "") ? 1 : 0 } },
                                            toneMapped: false });
    swapped++;
  });
  for (const a of rig.arms) a.visible = false;
  const cam = new THREE.PerspectiveCamera(32, 1, 0.002, 5);
  let rt = null;
  const D2R = Math.PI / 180, q = new THREE.Quaternion(), v = new THREE.Vector3();
  const ax = (a) => new THREE.Vector3(a[0], a[1], a[2]).normalize();
  const along = (n, rest, axis, dist) => n.position.copy(rest.p).add(v.copy(axis).applyQuaternion(rest.q).multiplyScalar(dist));
  window.__void = {
    hidden, swapped, idNames, lastIds: {},
    pose(spec) {
      this.spec = spec;   // shoot() re-applies it: the rig loop can run between JS calls
      for (const d of rig.drivers) { d.node.position.copy(d.rest.p); d.node.quaternion.copy(d.rest.q); }
      for (const [name, val] of Object.entries(spec)) {
        const d = rig.byName.get(name);
        if (!d) continue;
        const m = d.motion, n = d.node, rest = d.rest;
        if (m.type === "translate") along(n, rest, ax(m.axis), (m.mm || 0) / 1000 * val);
        else if (m.type === "rotate") n.quaternion.copy(rest.q).multiply(q.setFromAxisAngle(ax(m.axis || [1, 0, 0]), (m.max_deg || 0) * D2R * val));
        else if (m.type === "rocker") {
          n.quaternion.copy(rest.q).multiply(q.setFromAxisAngle(ax(m.axis), (m.max_deg || 0) * D2R * val));
          along(n, rest, new THREE.Vector3(0, -1, 0), (m.mm || 0) / 1000 * val);
        } else if (m.type === "stick") {
          const r = Math.hypot(val.x, val.y);
          n.quaternion.copy(rest.q);
          if (r > 1e-6) {
            const t = ax(m.tilt_x_axis).multiplyScalar(val.x).add(ax(m.tilt_y_axis).multiplyScalar(val.y)).normalize();
            n.quaternion.multiply(q.setFromAxisAngle(t, (m.max_deg || 0) * D2R * r));
          }
          along(n, rest, new THREE.Vector3(0, -1, 0), (m.press_mm || 0) / 1000 * (val.p || 0));
        }
      }
      model.updateMatrixWorld(true);
      return true;
    },
    shoot(posMm, tgtMm, w, h) {
      if (this.spec) this.pose(this.spec);
      if (!rt || rt.width !== w || rt.height !== h) {
        if (rt) rt.dispose();
        rt = new THREE.WebGLRenderTarget(w, h, { samples: 0 });
      }
      const p = model.localToWorld(new THREE.Vector3(...posMm).multiplyScalar(0.001));
      const t = model.localToWorld(new THREE.Vector3(...tgtMm).multiplyScalar(0.001));
      cam.aspect = w / h; cam.position.copy(p); cam.up.set(0, 1, 0);
      if (Math.abs(p.clone().sub(t).normalize().y) > 0.97) cam.up.set(0, 0, -1);
      cam.lookAt(t); cam.updateProjectionMatrix(); cam.updateMatrixWorld(true);
      const bg = scene.background, tm = renderer.toneMapping, prevRT = renderer.getRenderTarget();
      scene.background = new THREE.Color(1, 0, 1);
      renderer.toneMapping = THREE.NoToneMapping;
      renderer.setRenderTarget(rt);
      renderer.setClearColor(0xff00ff, 1);
      renderer.clear();
      renderer.render(scene, cam);
      const buf = new Uint8Array(w * h * 4);
      renderer.readRenderTargetPixels(rt, 0, 0, w, h, buf);
      renderer.setRenderTarget(prevRT);
      scene.background = bg; renderer.toneMapping = tm;
      const cls = new Uint8Array(w * h);
      const ids = {};
      for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
        const i = ((h - 1 - y) * w + x) * 4, r = buf[i], g = buf[i + 1], b = buf[i + 2];
        const back = r > 200 && g > 200 && b < 60;
        if (back) ids[b] = (ids[b] || 0) + 1;
        cls[y * w + x] = (r > 200 && g < 60 && b > 200) ? 0 : back ? 1 : Math.max(2, g);
      }
      this.lastIds = ids;
      let s = "";
      for (let i = 0; i < cls.length; i += 0x8000) s += String.fromCharCode.apply(null, cls.subarray(i, i + 0x8000));
      return btoa(s);
    },
  };
  return JSON.stringify({ hidden, swapped });
})()
"""


def analyse(cls: np.ndarray) -> dict:
    from scipy import ndimage as ndi

    obj = cls != 0
    yy, xx = np.mgrid[-CLOSE_PX:CLOSE_PX + 1, -CLOSE_PX:CLOSE_PX + 1]
    disk = (xx * xx + yy * yy) <= CLOSE_PX * CLOSE_PX
    pad = CLOSE_PX + 2
    o = np.pad(obj, pad)
    closed = ndi.binary_closing(o, structure=disk)[pad:-pad, pad:-pad]
    filled = ndi.binary_fill_holes(closed)
    yy3, xx3 = np.mgrid[-3:4, -3:4]
    inside = ndi.binary_erosion(filled, structure=(xx3 * xx3 + yy3 * yy3) <= 9)
    void = (cls == 0) & inside
    interior = (cls == 1) & inside
    return {"void": int(void.sum()), "interior": int(interior.sum()), "object": int(obj.sum()),
            "_void": void, "_interior": interior}


def to_rgb(cls: np.ndarray, void: np.ndarray, interior: np.ndarray) -> np.ndarray:
    g = cls.astype(np.float32)
    rgb = np.stack([g, g, g], -1)
    rgb[cls == 0] = (255, 0, 255)
    rgb[cls == 1] = (255, 230, 0)
    rgb[void] = (255, 0, 160)
    rgb[interior] = (255, 140, 0)
    return rgb.clip(0, 255).astype(np.uint8)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="", help="a GLB file name in ui/assets/model (default: the shipped one)")
    ap.add_argument("--out", type=Path, default=None, help="save per-shot PNGs of the classified frames")
    ap.add_argument("--json", type=Path, default=None)
    ap.add_argument("--sheet", type=Path, default=None, help="worst shot per pose, one JPEG sheet")
    ap.add_argument("--size", default="640x420")
    ap.add_argument("--tilt", type=float, default=1.0, help="stick tilt as a fraction of max_deg (1.15 = overshoot)")
    ap.add_argument("--cams", default="", help="comma list (default: all)")
    ap.add_argument("--poses", default="", help="comma list (default: all)")
    ap.add_argument("--cam", action="append", default=[], metavar="NAME=px,py,pz,tx,ty,tz",
                    help="extra camera (glTF mm); with --cam only these cameras run")
    ap.add_argument("--hide", default="", help="comma list of node names to hide (diagnostics)")
    ap.add_argument("--no-dark", action="store_true", help="hide the dark interior liner (well_dark): compare "
                    "silhouettes with/without it to find liner poking OUT of the shell")
    ap.add_argument("--each", action="store_true", help="also one pose per pressed button (press_<name>)")
    ap.add_argument("--ids", action="store_true", help="report which node:material owns the visible back faces")
    a = ap.parse_args(argv)
    if a.model:
        os.environ["DUALSENSE3D_MODEL"] = a.model
    from PIL import Image
    from PySide6.QtWidgets import QApplication

    from dualsense_health_dev.view3d.demo import DemoWindow, js, wait

    w, h = (int(v) for v in a.size.split("x"))
    app = QApplication.instance() or QApplication(sys.argv[:1])
    win = DemoWindow(theme="dark", run_sim=False)
    win.resize(900, 600)
    win.show()
    v = win.view
    if not wait(app, 60, lambda: v.is_ready):
        print("viewer never became ready", flush=True)
        return 2
    v.set_idle(False)
    wait(app, 1.0)
    info = json.loads(js(v, app, JS_SETUP))
    model_name = js(v, app, "dsh.info ? JSON.stringify((dsh.info().model || dsh.info().modelUrl || '')) : ''")
    print("setup", info, "model", model_name, flush=True)
    cams = {k: CAMS[k] for k in (a.cams.split(",") if a.cams else CAMS)}
    if a.cam:
        cams = {}
        for c in a.cam:
            nm, vals = c.split("=")
            v6 = [float(x) for x in vals.split(",")]
            cams[nm] = (tuple(v6[:3]), tuple(v6[3:]))
    if a.no_dark:
        js(v, app, "(() => { let n = 0; dsh._debug.model.traverse((o) => { if (o.isMesh && o.material.uniforms && "
                   "o.material.uniforms.uDark.value === 1) { o.visible = false; n++; } }); return n; })()")
    if a.hide:
        js(v, app, "(() => { const m = dsh._debug.model; for (const n of %s) { const o = m.getObjectByName(n); "
                   "if (o) o.visible = false; } return 1; })()" % json.dumps(a.hide.split(",")))
    P = poses(a.tilt, a.each)
    if a.poses:
        P = {k: P[k] for k in a.poses.split(",")}
    rep: dict = {"model": a.model or "dualsense.glb", "size": [w, h], "tilt": a.tilt, "hidden_meshes": info["hidden"],
                 "poses": {}}
    worst: dict[str, tuple[int, str, np.ndarray]] = {}
    t0 = time.time()
    for pn, spec in P.items():
        js(v, app, f"window.__void.pose({json.dumps(spec)})")
        row = {}
        for cn, (pos, tgt) in cams.items():
            b64 = js(v, app, f"window.__void.shoot({list(pos)}, {list(tgt)}, {w}, {h})", 30)
            cls = np.frombuffer(base64.b64decode(b64), np.uint8).reshape(h, w)
            r = analyse(cls)
            row[cn] = {"void": r["void"], "interior": r["interior"]}
            if a.ids and r["interior"]:
                ids = json.loads(js(v, app, "JSON.stringify(window.__void.lastIds)"))
                names = json.loads(js(v, app, "JSON.stringify(window.__void.idNames)"))
                top = sorted(((int(c), names[int(k)] if int(k) < len(names) else k) for k, c in ids.items()), reverse=True)[:4]
                row[cn]["backface_owners"] = top
                print(f"   {pn}/{cn}: interior {r['interior']} owners {top}", flush=True)
            score = r["void"] + r["interior"]
            if a.out:
                a.out.mkdir(parents=True, exist_ok=True)
                Image.fromarray(to_rgb(cls, r["_void"], r["_interior"])).save(a.out / f"{pn}__{cn}.png")
            if pn not in worst or score > worst[pn][0]:
                worst[pn] = (score, cn, to_rgb(cls, r["_void"], r["_interior"]))
        tv = sum(c["void"] for c in row.values())
        ti = sum(c["interior"] for c in row.values())
        rep["poses"][pn] = {"void_total": tv, "interior_total": ti, "per_cam": row}
        print(f"{pn:15s} void {tv:7d}  interior {ti:7d}  worst cam {worst[pn][1]}", flush=True)
    rep["void_total"] = sum(p["void_total"] for p in rep["poses"].values())
    rep["interior_total"] = sum(p["interior_total"] for p in rep["poses"].values())
    rep["seconds"] = round(time.time() - t0, 1)
    print("TOTAL void", rep["void_total"], "interior", rep["interior_total"], f"({rep['seconds']} s)", flush=True)
    if a.json:
        a.json.parent.mkdir(parents=True, exist_ok=True)
        a.json.write_text(json.dumps(rep, indent=1))
    if a.sheet:
        from PIL import ImageDraw

        tiles = []
        for pn, (score, cn, rgb) in worst.items():
            im = Image.fromarray(rgb).resize((w // 2, h // 2), Image.BILINEAR)
            d = ImageDraw.Draw(im)
            d.rectangle([0, 0, w // 2, 13], fill=(0, 0, 0))
            p = rep["poses"][pn]
            d.text((3, 1), f"{pn} @ {cn}: void {p['void_total']} / int {p['interior_total']}", fill=(255, 255, 255))
            tiles.append(im)
        cols = 4
        rows = (len(tiles) + cols - 1) // cols
        sheet = Image.new("RGB", (cols * (w // 2), rows * (h // 2)), (20, 20, 20))
        for i, t in enumerate(tiles):
            sheet.paste(t, ((i % cols) * (w // 2), (i // cols) * (h // 2)))
        a.sheet.parent.mkdir(parents=True, exist_ok=True)
        sheet.save(a.sheet, quality=85)
    win.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
