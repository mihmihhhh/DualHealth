// The motion rig: every moving node is driven ONLY from its glTF extras.motion (the model contract,
// docs/PROJECT_NOTES.md §32 / tools/model3d/blender/contract_sdf_v0.json). No hard-coded transforms here:
// axes are node-local, angles/distances come from the file, the rest pose is whatever the GLB ships.
//
//   translate {axis, mm, field}                  press along a local axis (buttons)
//   rotate    {axis, max_deg, field, range?}     hinge; with range -> analog (L2/R2), else a press (L1/R1, touchpad)
//                                                a *_zone field (adaptive-trigger motor arm, optional node) steps at
//                                                the motor's real ~12 ms per zone; `angles` (10 values) if present
//   rocker    {axis, max_deg, mm, field}         D-pad arm: tilt toward the pressed side + sink
//   stick     {tilt_x_axis, tilt_y_axis, max_deg, press_mm, fields:[x, y, press]}
//
// Feel (docs/inspiration-analysis.md §5), all time-based and frame-rate independent:
//  - analog inputs (sticks, triggers) are SAMPLES on the payload's own timeline. The rig renders them a little in
//    the past (`tRender` = now - ~1 payload period) and interpolates between the two samples around it, so payload
//    bursts or gaps never show as jerks; a critically damped spring (exact closed form) smooths the corners.
//  - presses: eased, ~35 ms down + ~50 ms up; a tap shorter than that still shows the full press (latch).
import * as THREE from "three";
import { glassify } from "./glass.js";
import { inkify } from "./ink.js";
import { STICK_MAX_DEG, stickUnit, tiltDegrees } from "./stick.js";

// Test-mode highlight needs a material of its own per moving part (materials are shared with static parts). The clone
// keeps the glass-cap / symbol-ink shaders and remembers its source (_hlSource): a colourway easing the source eases
// the clone too, and a colourway that swaps the source for a new variant gets a fresh clone on the next frame.
function hlClone(src) {
  const c = src.clone();
  c.name = src.name;
  if (src.userData.dsGlass) glassify(c);
  if (src._dsInk) { c._dsInk = src._dsInk; inkify(c, src._dsInkOpts); }
  c._hlSource = src;
  return c;
}

const D2R = Math.PI / 180;
export const PRESS_DOWN_S = 0.035; // a tap = 35 + 50 ms ≈ the video's 70-100 ms, eased both ways
export const PRESS_UP_S = 0.05;
const STICK_OMEGA = 55; // rad/s, critically damped: ~18 ms lag, no overshoot
const TRIGGER_OMEGA = 60;
export const ARM_S_PER_ZONE = 0.012; // the arm steps ~12 ms per zone (PROJECT_NOTES §25.6)
const HOLD_GAP_MS = 60; // a sample after a longer quiet spell starts from "held still until one period ago"
const NOMINAL_MS = 1000 / 60;

export function field(payload, path) {
  let v = payload;
  for (const k of path.split(".")) {
    if (v == null) return undefined;
    v = v[k];
  }
  return v;
}

const ease = (t) => t * t * (3 - 2 * t); // smoothstep: ease-in-out

class Press {
  constructor() { this.v = 0; this.target = 0; this.latch = false; }
  set(on) { if (on && !this.target) this.latch = true; this.target = on ? 1 : 0; }
  update(dt) {
    if (this.v >= 1) this.latch = false;
    const goal = this.target || this.latch ? 1 : 0;
    if (this.v === goal) return false;
    if (goal > this.v) this.v = Math.min(1, this.v + dt / PRESS_DOWN_S);
    else this.v = Math.max(0, this.v - dt / PRESS_UP_S);
    return true;
  }
  get out() { return ease(this.v); }
}

// Timestamped samples of one analog value (ms on the page clock). sample(t) = linear interpolation, held at the ends.
export class Track {
  constructor(v0 = 0) { this.s = [[-1e9, v0]]; }
  push(t, v) {
    const s = this.s, last = s[s.length - 1];
    if (t <= last[0]) { last[1] = v; return; } // same instant (or a re-sent payload): latest value wins
    if (t - last[0] > HOLD_GAP_MS) s.push([t - NOMINAL_MS, last[1]]); // it was still until just before this sample
    s.push([t, v]);
    if (s.length > 10) s.splice(0, s.length - 10);
  }
  snap(v) { this.s = [[-1e9, v]]; }
  get last() { return this.s[this.s.length - 1]; }
  sample(t) {
    const s = this.s;
    if (t >= s[s.length - 1][0]) return s[s.length - 1][1];
    for (let i = s.length - 1; i > 0; i--) {
      const a = s[i - 1], b = s[i];
      if (t >= a[0]) return a[1] + ((b[1] - a[1]) * (t - a[0])) / (b[0] - a[0]);
    }
    return s[0][1];
  }
  pending(t) { return t < this.s[this.s.length - 1][0]; } // still interpolating toward a newer sample
  // a newer sample (after t) holds a value other than v: there is still motion to come. A stream of payloads with
  // unchanged analog values (lights animating, §32.18) used to keep the loop at 60 fps for renderLag after each one.
  changes(t, v) { const s = this.s; for (let i = s.length - 1; i >= 0 && s[i][0] > t; i--) if (s[i][1] !== v) return true; return false; }
}

// Critically damped spring, exact for any dt (frame-rate independent, no substeps).
function crit(x, v, target, w, dt) {
  const c1 = x - target, c2 = v + w * c1, e = Math.exp(-w * dt);
  return [target + (c1 + c2 * dt) * e, (c2 - w * (c1 + c2 * dt)) * e];
}

class SmoothAnalog {
  // Track -> spring. out in the same units as the samples (normalised by the caller).
  constructor(w, v0 = 0) { this.w = w; this.track = new Track(v0); this.x = v0; this.v = 0; }
  push(t, v) { this.track.push(t, v); }
  update(dt, tRender) {
    const target = this.track.sample(tRender);
    if (!(this.track.pending(tRender) && this.track.changes(tRender, target)) && Math.abs(target - this.x) < 2e-4 && Math.abs(this.v) < 2e-3) {
      if (this.x === target && this.v === 0) return false;
      this.x = target; this.v = 0;
      return true;
    }
    [this.x, this.v] = crit(this.x, this.v, target, this.w, dt);
    return true;
  }
  get out() { return this.x; }
}

// Adaptive-trigger motor arm: the readback zone is physical; the arm travels one zone per `sPerZone` (the model's
// extras.motion.ms_per_zone, else ARM_S_PER_ZONE).
class ZoneStepper {
  constructor(z0 = 9, sPerZone = ARM_S_PER_ZONE) { this.pos = z0; this.target = z0; this.sPerZone = sPerZone; }
  set(z) { const v = Math.round(+z); this.target = Number.isFinite(v) ? Math.max(0, Math.min(9, v)) : 9; }
  update(dt) {
    const d = this.target - this.pos;
    if (d === 0) return false;
    const step = dt / this.sPerZone;
    this.pos = Math.abs(d) <= step ? this.target : this.pos + Math.sign(d) * step;
    return true;
  }
  get out() { return this.pos; }
}

const axisOf = (a) => new THREE.Vector3(a[0], a[1], a[2]).normalize();
const _q = new THREE.Quaternion();
const _v = new THREE.Vector3();

// position = rest + (rest rotation · local axis) · distance   (axis is node-local, position is in the parent frame)
function offsetAlong(node, rest, axis, dist) {
  node.position.copy(rest.p).add(_v.copy(axis).applyQuaternion(rest.q).multiplyScalar(dist));
}

const isZoneField = (f) => /_zone$/.test(f || "");
export const isArmNode = (o) => /_arm$/.test(o.name || "") || o.userData?.hidden === true ||
  o.userData?.visible === false || o.userData?.visible_default === false;

// Root extras.contract_overrides (v2 models): per-node motion values that win over the node's own extras.motion
// (e.g. {stick_left: {max_deg: 15}}). The v2 export already writes them into the nodes; applying them again keeps
// the viewer right for a model where only the root carries the override.
function motionOf(node, overrides) {
  const m = node.userData && node.userData.motion;
  const o = overrides && overrides[node.name];
  return m && o && typeof o === "object" ? { ...m, ...o } : m;
}

function makeDriver(node, overrides) {
  const m = motionOf(node, overrides);
  if (!m || m.type === "root") return null;
  const rest = { p: node.position.clone(), q: node.quaternion.clone() };
  const d = { node, rest, type: m.type, level: 0, fields: [], extra: 0, _extra: 0, motion: m };
  switch (m.type) {
    case "translate": {
      const axis = axisOf(m.axis), dist = (m.mm || 0) / 1000, press = new Press();
      d.fields = [m.field];
      d.input = (p) => press.set(!!field(p, m.field));
      d.step = (dt) => { const c = press.update(dt); if (c) offsetAlong(node, rest, axis, dist * press.out); d.level = press.out; return c; };
      break;
    }
    case "rotate": {
      const f = m.field || (m.fields && m.fields[0]);
      const axis = axisOf(m.axis || [1, 0, 0]), max = (m.max_deg || 0) * D2R;
      const zone = isZoneField(f), analog = !zone && Array.isArray(m.range);
      const lo = Array.isArray(m.range) ? m.range[0] : zone ? 0 : 0, hi = Array.isArray(m.range) ? m.range[1] : zone ? 9 : 1;
      // exact per-zone angles, index = zone (v2 arms: zones_deg[0] = zone 0 = the arm tip on the trigger)
      const table = m.zones_deg || m.angles;
      const angles = Array.isArray(table) && table.length >= 2 ? table.map((a) => a * D2R) : null;
      const sPerZone = Number.isFinite(m.ms_per_zone) && m.ms_per_zone > 0 ? m.ms_per_zone / 1000 : ARM_S_PER_ZONE;
      const drv = zone ? new ZoneStepper(9, sPerZone) : analog ? new SmoothAnalog(TRIGGER_OMEGA) : new Press();
      d.fields = [f];
      d.analog = analog;
      d.zone = zone;
      d.maxRad = max;
      d.axis = axis;
      d.input = (p, ts) => {
        const v = field(p, f);
        if (zone) drv.set(v ?? 9);
        else if (analog) drv.push(ts, Math.min(1, Math.max(0, ((+v || 0) - lo) / (hi - lo))));
        else drv.set(!!v);
      };
      const angle = () => {
        if (zone && angles) { // per-zone table (0..9)
          const z = drv.out, i = Math.min(angles.length - 2, Math.floor(z)), k = z - i;
          return angles[i] + (angles[i + 1] - angles[i]) * k;
        }
        if (zone) return max * Math.min(1, Math.max(0, (drv.out - lo) / (hi - lo)));
        return max * drv.out;
      };
      d.step = (dt, tR) => {
        let c = drv.update(dt, tR);
        if (d.extra !== d._extra) { d._extra = d.extra; c = true; }
        if (c) node.quaternion.copy(rest.q).multiply(_q.setFromAxisAngle(axis, angle() + d.extra));
        d.level = zone ? 1 - drv.out / 9 : drv.out;
        d.angle = angle();
        return c;
      };
      d.travel = () => (zone ? drv.out : drv.out); // analog 0..1 for triggers, zone for arms
      break;
    }
    case "rocker": {
      const axis = axisOf(m.axis), max = (m.max_deg || 0) * D2R, dist = (m.mm || 0) / 1000;
      const down = new THREE.Vector3(0, -1, 0), press = new Press();
      d.fields = [m.field];
      d.input = (p) => press.set(!!field(p, m.field));
      d.step = (dt) => {
        const c = press.update(dt);
        if (c) {
          node.quaternion.copy(rest.q).multiply(_q.setFromAxisAngle(axis, max * press.out));
          offsetAlong(node, rest, down, dist * press.out);
        }
        d.level = press.out;
        return c;
      };
      break;
    }
    case "stick": {
      // the full lean comes from stick.js (a real DualSense: ~22 deg), not the model's 15 (a video's clamp)
      const ax = axisOf(m.tilt_x_axis), ay = axisOf(m.tilt_y_axis), maxDeg = Math.max(m.max_deg || 0, STICK_MAX_DEG);
      const dist = (m.press_mm || 0) / 1000, down = new THREE.Vector3(0, -1, 0);
      const sx = new SmoothAnalog(STICK_OMEGA), sy = new SmoothAnalog(STICK_OMEGA), press = new Press();
      const tilt = new THREE.Vector3();
      const [fx, fy, fp] = m.fields;
      d.fields = m.fields.slice();
      d.input = (p, ts) => {
        const [x, y] = stickUnit(field(p, fx), field(p, fy)); // a raw 0 is full deflection, not "no data"
        sx.push(ts, x); sy.push(ts, y);
        press.set(!!field(p, fp));
      };
      d.step = (dt, tR) => {
        const c1 = sx.update(dt, tR), c2 = sy.update(dt, tR), c3 = press.update(dt);
        if (c1 || c2 || c3) {
          const x = sx.out, y = sy.out, r = Math.hypot(x, y);
          node.quaternion.copy(rest.q);
          if (r > 1e-5) {
            tilt.copy(ax).multiplyScalar(x).addScaledVector(ay, y).normalize();
            node.quaternion.multiply(_q.setFromAxisAngle(tilt, tiltDegrees(x, y, maxDeg) * D2R));
          }
          offsetAlong(node, rest, down, dist * press.out);
        }
        d.level = Math.max(press.out, Math.min(1, Math.hypot(sx.out, sy.out)));
        return c1 || c2 || c3;
      };
      break;
    }
    default:
      console.warn("unknown motion type", m.type, node.name);
      return null;
  }
  return d;
}

export class Rig {
  constructor(model) {
    this.model = model;
    this.drivers = [];
    this.overrides = (model.userData && model.userData.contract_overrides) || null;
    model.traverse((o) => { const d = makeDriver(o, this.overrides); if (d) this.drivers.push(d); });
    this.byName = new Map(this.drivers.map((d) => [d.node.name, d]));
    this.highlight = 0; // 0 = off (motion only, like the video); >0 = test-mode tint strength
    this._hlMats = null;
    // adaptive-trigger motor arms (optional nodes in newer models): hidden until "show mechanism"
    this.arms = [];
    model.traverse((o) => { if (o !== model && isArmNode(o)) this.arms.push(o); });
    for (const a of this.arms) a.visible = false;
    this.mechanism = false;
  }

  // every payload field the model asks for (tests check the Python side provides them)
  fields() { return [...new Set(this.drivers.flatMap((d) => d.fields))].sort(); }

  input(payload, ts) { for (const d of this.drivers) d.input(payload, ts); }

  update(dt, tRender) {
    let moving = false;
    for (const d of this.drivers) if (d.step(dt, tRender)) moving = true;
    if (moving && this.highlight) this._applyHighlight();
    return moving;
  }

  trigger(name) { return this.byName.get(name) || null; }
  arm(side) { return this.arms.find((a) => a.name.startsWith(`trigger_${side}`)) || null; }

  // Mechanism view: the arms are drawn through the shell (x-ray), with a quiet accent material.
  setMechanism(on) {
    this.mechanism = !!on;
    for (const a of this.arms) {
      a.visible = this.mechanism;
      a.traverse((o) => {
        if (!o.isMesh) return;
        if (!o.userData.xray) {
          o.userData.xray = new THREE.MeshBasicMaterial({ color: 0x9fb6ff, transparent: true, opacity: 0.55,
                                                          depthTest: false, depthWrite: false });
          o.userData.solid = o.material;
        }
        o.material = this.mechanism ? o.userData.xray : o.userData.solid;
        o.renderOrder = 12;
      });
    }
  }

  // Optional test-mode highlight (HANDOFF §6): a faint accent tint on parts that are pressed. Materials are shared
  // between parts in the GLB, so each moving node gets its own clones the first time (same draw-call count).
  setHighlight(strength, color = 0x2f6bff) {
    this.highlight = strength;
    if (!this._hlMats) {
      this._hlMats = [];
      for (const d of this.drivers) {
        if (d.zone) continue; // the motor arms are not inputs
        const entries = [];
        const visit = (o) => {
          if (o !== d.node && this.byName.has(o.name)) return; // a nested moving part has its own driver
          if (o.userData.emissiveLight || o.userData.glowMesh) return; // LEDs + their halos keep their own material
          if (o.isMesh && o.material && o.material.emissive) { o.material = hlClone(o.material); entries.push({ mesh: o, mat: o.material }); }
          for (const c of o.children) visit(c);
        };
        visit(d.node);
        this._hlMats.push([d, entries]);
      }
    }
    this._hlColor = new THREE.Color(color);
    this._applyHighlight();
  }

  _applyHighlight() {
    if (!this._hlMats) return;
    for (const [d, entries] of this._hlMats) {
      // sticks: only a clear push (or a click) lights up, so a resting thumb doesn't tint them
      const lv = d.type === "stick" ? Math.max(0, Math.min(1, (d.level - 0.3) / 0.7)) * 0.6 : d.level;
      const k = this.highlight * lv;
      for (const e of entries) {
        if (e.mesh.material !== e.mat) { e.mat = hlClone(e.mesh.material); e.mesh.material = e.mat; } // colourway swap
        e.mat.emissive.copy(this._hlColor); e.mat.emissiveIntensity = 0.4 * k;
      }
    }
  }
}
