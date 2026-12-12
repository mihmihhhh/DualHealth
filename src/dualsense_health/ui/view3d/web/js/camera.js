// Camera: orbit with damping and limits, presets from the inspiration video (Studio, Front, Back, Top, Bottom, Side,
// Left trigger, Right trigger) plus two macros, and a 0.3-0.6 s ease-in-out fly-to (inspiration-analysis.md §5).
// Model space: metres, +Y = the face, -Z = toward the TV (trigger edge), +X = the player's right; ~160 x 66 x 104 mm.
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";

// Names follow the video's product-photo convention (the controller "stands" facing you): front = the face,
// back = the underside with the label, top = the trigger edge (USB-C, lightbar), bottom = the edge toward the
// player (3.5 mm jack, extension port). The tiny ±Z offsets on the straight-on views keep the TV edge up on screen.
export const PRESETS = {
  studio:        { pos: [0.15, 0.215, 0.29], target: [0, -0.008, 0.004] },
  front:         { pos: [0.0, 0.33, 0.0015], target: [0, 0.0, 0.0] },
  back:          { pos: [0.0, -0.33, -0.0015], target: [0, 0.0, 0.0] },
  top:           { pos: [0.0, 0.075, -0.32], target: [0, -0.002, 0.0] },
  bottom:        { pos: [0.0, 0.03, 0.32], target: [0, -0.006, 0.0] },
  side:          { pos: [0.33, 0.06, 0.03], target: [0, -0.004, 0.0] },
  left_trigger:  { pos: [-0.175, 0.045, -0.105], target: [-0.05, 0.004, -0.03] },
  right_trigger: { pos: [0.175, 0.045, -0.105], target: [0.05, 0.004, -0.03] },
  macro_buttons: { pos: [0.082, 0.098, 0.03], target: [0.048, 0.022, -0.02] },
  macro_sticks:  { pos: [-0.01, 0.1, 0.085], target: [-0.012, 0.012, -0.002] },
};
export const DEFAULT_PRESET = "studio";
export const FLY_S = 0.5;

const LIMITS = { minDistance: 0.07, maxDistance: 0.6, target: new THREE.Box3(new THREE.Vector3(-0.085, -0.04, -0.07),
                                                                              new THREE.Vector3(0.085, 0.045, 0.07)) };
const easeInOut = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);

export class CameraRig {
  constructor(camera, dom, onUser) {
    this.camera = camera;
    const c = (this.controls = new OrbitControls(camera, dom));
    c.enableDamping = true;
    c.dampingFactor = 0.085;
    c.rotateSpeed = 0.7;
    c.zoomSpeed = 0.9;
    c.panSpeed = 0.6;
    c.screenSpacePanning = true;
    c.zoomToCursor = true; // scroll toward what you point at: macro inspection
    c.minDistance = LIMITS.minDistance;
    c.maxDistance = LIMITS.maxDistance;
    c.autoRotateSpeed = 0.55; // ≈ 1 turn / 110 s, only in idle mode when enabled
    c.addEventListener("start", () => { this.fly = null; this.user = true; onUser && onUser(); });
    c.addEventListener("end", () => { this.user = false; });
    c.addEventListener("change", () => { c.target.clamp(LIMITS.target.min, LIMITS.target.max); });
    this.fly = null;
    this.user = false;
    this.current = DEFAULT_PRESET;
    this.jump(DEFAULT_PRESET);
  }

  jump(name) {
    const p = PRESETS[name] || PRESETS[DEFAULT_PRESET];
    this.fly = null;
    this.current = name;
    this.camera.position.set(...p.pos);
    this.controls.target.set(...p.target);
    this.controls.update();
  }

  // an exact pose (screenshots, close-ups): position + target in model metres
  jumpTo(pos, target) {
    this.fly = null;
    this.current = "custom";
    this.camera.position.set(...pos);
    this.controls.target.set(...target);
    this.controls.update();
  }

  flyTo(name, seconds = FLY_S) {
    const p = PRESETS[name];
    if (!p) return false;
    if (seconds <= 0) { this.jump(name); return true; }
    const c = this.controls;
    const t0 = c.target.clone(), t1 = new THREE.Vector3(...p.target);
    const o0 = this.camera.position.clone().sub(t0), o1 = new THREE.Vector3(...p.pos).sub(t1);
    // rotate the offset (never move through the model) and lerp its length
    const q = new THREE.Quaternion().setFromUnitVectors(o0.clone().normalize(), o1.clone().normalize());
    this.fly = { t: 0, dur: seconds, t0, t1, o0, r0: o0.length(), r1: o1.length(), q, name };
    this.current = name;
    return true;
  }

  // returns true while the camera is moving (fly-to, damping, auto-rotate)
  update(dt) {
    const c = this.controls;
    if (this.fly) {
      const f = this.fly;
      f.t = Math.min(1, f.t + dt / f.dur);
      const k = easeInOut(f.t);
      const q = new THREE.Quaternion().slerp(f.q, k);
      const off = f.o0.clone().normalize().applyQuaternion(q).multiplyScalar(THREE.MathUtils.lerp(f.r0, f.r1, k));
      c.target.lerpVectors(f.t0, f.t1, k);
      this.camera.position.copy(c.target).add(off);
      this.camera.lookAt(c.target);
      if (f.t >= 1) { this.fly = null; c.update(); }
      return true;
    }
    return c.update(dt) || c.autoRotate;
  }
}
