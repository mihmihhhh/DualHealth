// Camera: orbit with damping and limits, presets and a 0.3-0.6 s ease-in-out fly-to (inspiration-analysis.md §5, and
// docs/notes-incoming/2026-12-13-reference-revisit.md for what the reference video does with it).
// Model space: metres, +Y = the face, -Z = toward the TV (trigger edge), +X = the player's right; ~160 x 66 x 104 mm.
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";

// Names follow the video's product-photo convention (the controller "stands" facing you): front = the face,
// back = the underside with the label, top = the trigger edge (USB-C, lightbar), bottom = the edge toward the
// player (3.5 mm jack, extension port). The tiny ±Z offsets on the straight-on views keep the TV edge up on screen.
//
// Every preset also says which way is UP on screen (`up`, default Y). The front, back, grip and stick views stand the
// controller upright, trigger edge at the top of the screen (up = -Z): then the orbit is a turntable about the controller's
// own vertical, so dragging sideways turns it to show its sides, instead of spinning it flat in the screen plane (which
// is what Y-up does when the camera looks straight down at the face). The edge-on views (top, bottom, side) keep Y-up:
// the face stays up in them.
const UPRIGHT = [0, 0, -1];
export const PRESETS = {
  // the Overview's own set (VIEW_SET below): small, calm, every one reachable from the pill in the corner
  front:         { pos: [0.0, 0.33, 0.0], target: [0, 0.0, 0.0], up: UPRIGHT }, // home: centred, straight on
  back:          { pos: [0.0, -0.33, 0.0], target: [0, 0.0, 0.0], up: UPRIGHT }, // the rear shell, the triggers' backs
  top:           { pos: [0.0, 0.075, -0.32], target: [0, -0.002, 0.0] }, // the trigger edge: USB-C, lightbar
  left_grip:     { pos: [-0.2, 0.15, 0.115], target: [-0.05, -0.006, 0.022], up: UPRIGHT },
  right_grip:    { pos: [0.2, 0.15, 0.115], target: [0.05, -0.006, 0.022], up: UPRIGHT },
  sticks:        { pos: [0.0, 0.135, 0.062], target: [0.0, 0.004, 0.012], up: UPRIGHT },
  // the older set (still reachable from Python / tests)
  studio:        { pos: [0.15, 0.215, 0.29], target: [0, -0.008, 0.004] },
  bottom:        { pos: [0.0, 0.03, 0.32], target: [0, -0.006, 0.0] },
  side:          { pos: [0.33, 0.06, 0.03], target: [0, -0.004, 0.0] },
  left_trigger:  { pos: [-0.175, 0.045, -0.105], target: [-0.05, 0.004, -0.03] },
  right_trigger: { pos: [0.175, 0.045, -0.105], target: [0.05, 0.004, -0.03] },
  macro_buttons: { pos: [0.082, 0.098, 0.03], target: [0.048, 0.022, -0.02] },
  macro_sticks:  { pos: [-0.01, 0.1, 0.085], target: [-0.012, 0.012, -0.002] },
};
// what the in-page pill lists, in order (label shown in the pill)
export const VIEW_SET = [["front", "Front"], ["back", "Back"], ["top", "Top"], ["left_grip", "Left grip"],
                         ["right_grip", "Right grip"], ["sticks", "Sticks"]];
export const DEFAULT_PRESET = "front";
export const HOME_DISTANCE = Math.hypot(...PRESETS.front.pos);
const upOf = (p) => new THREE.Vector3(...(p.up || [0, 1, 0]));
export const FLY_S = 0.6;

const LIMITS = { minDistance: 0.07, maxDistance: 0.6, target: new THREE.Box3(new THREE.Vector3(-0.085, -0.04, -0.07),
                                                                              new THREE.Vector3(0.085, 0.045, 0.07)) };
const easeInOut = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
const BASE_DAMPING = 0.085; // per 1/60 s: the same inertia at 30, 60, 120 Hz (see update)

export class CameraRig {
  constructor(camera, dom, onUser) {
    this.camera = camera;
    const c = (this.controls = new OrbitControls(camera, dom));
    c.enableDamping = true;
    c.dampingFactor = BASE_DAMPING;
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
    // fly-to scratch objects: nothing is allocated per frame
    this._up = new THREE.Vector3();
    this._q = new THREE.Quaternion();
    this._qid = new THREE.Quaternion();
    this._off = new THREE.Vector3();
    this.jump(DEFAULT_PRESET);
  }

  // which way is up on screen = the orbit axis. OrbitControls caches a quaternion for it; refresh that too.
  setUp(v) {
    const c = this.controls;
    this.camera.up.copy(v).normalize();
    c._quat.setFromUnitVectors(this.camera.up, new THREE.Vector3(0, 1, 0));
    c._quatInverse.copy(c._quat).invert();
  }

  jump(name) {
    const p = PRESETS[name] || PRESETS[DEFAULT_PRESET];
    this.fly = null;
    this.current = name;
    this.setUp(upOf(p));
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
    const o0n = o0.clone().normalize(), o1n = o1.clone().normalize();
    // the screen's up as it is now (always perpendicular to the view), and the one the preset wants
    const u0 = new THREE.Vector3(0, 1, 0).applyQuaternion(this.camera.quaternion);
    const u1 = upOf(p);
    // rotate the offset (never move through the model) and lerp its length
    const q = new THREE.Quaternion().setFromUnitVectors(o0n, o1n);
    // a straight-through rotation (front <-> back) is ambiguous: turn it about the screen's vertical, the way a hand
    // turns a controller over (through its side, never over a pole)
    if (q.w < 0.02) q.setFromAxisAngle(u0, Math.PI);
    // the up vector rides along with the camera (so it stays perpendicular: no flip), and the remaining roll to the
    // preset's own up is spread over the flight
    const u0e = u0.clone().applyQuaternion(q), v1 = o1n.clone().negate();
    const u1p = u1.clone().addScaledVector(v1, -u1.dot(v1)).normalize();
    const roll = Math.atan2(u0e.clone().cross(u1p).dot(v1), u0e.dot(u1p));
    this.fly = { t: 0, dur: seconds, t0, t1, o0: o0n, r0: o0.length(), r1: o1.length(), q, name, u0, u1, roll };
    this.current = name;
    return true;
  }

  // 0 = home framing, 1 = fully zoomed in: how far the camera has come in from the home distance. The Overview uses it
  // to let the rest of the UI step back (fade) while the controller is being looked at closely.
  engagement() {
    const r = this.camera.position.distanceTo(this.controls.target) / HOME_DISTANCE;
    const k = THREE.MathUtils.clamp((0.8 - r) / (0.8 - 0.5), 0, 1);
    return k * k * (3 - 2 * k);
  }

  // returns true while the camera is moving (fly-to, damping, auto-rotate)
  update(dt) {
    const c = this.controls;
    if (this.fly) {
      const f = this.fly;
      f.t = Math.min(1, f.t + dt / f.dur);
      const k = easeInOut(f.t);
      this._q.copy(this._qid).slerp(f.q, k);
      this._off.copy(f.o0).applyQuaternion(this._q).multiplyScalar(THREE.MathUtils.lerp(f.r0, f.r1, k));
      c.target.lerpVectors(f.t0, f.t1, k);
      this.camera.position.copy(c.target).add(this._off);
      this._up.copy(f.u0).applyQuaternion(this._q);
      this._off.negate().normalize(); // the view direction now
      this._up.applyAxisAngle(this._off, f.roll * k);
      this.camera.up.copy(this._up); // the screen's "up" rides with the camera, then settles on the preset's own
      this.camera.lookAt(c.target);
      if (f.t >= 1) { this.fly = null; this.setUp(f.u1); c.update(); }
      return true;
    }
    // inertia by TIME, not by frame: OrbitControls decays its rotation by dampingFactor on every update() call, so a
    // late frame (or a 120 Hz display) would spin faster or slower. 1 - (1 - f)^(dt * 60) gives the same curve at any rate.
    c.dampingFactor = 1 - Math.pow(1 - BASE_DAMPING, Math.min(4, Math.max(0.25, dt * 60)));
    return c.update(dt) || c.autoRotate;
  }
}
