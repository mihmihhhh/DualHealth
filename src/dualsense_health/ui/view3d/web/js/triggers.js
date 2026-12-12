// Adaptive triggers, drawn PS5-quiet (PROJECT_NOTES §16.6, §25.6, §25.7, §32.5). Nothing shows while no effect is on.
//
// Per trigger (L2/R2), from the payload:
//   <t>_fx      the effect block the app sent, decoded: mode, start/end zone, strength 0-8, frequency, zones[10]
//   <t>_zone    readback: where the motor arm sits (0-9, 9 = parked); it steps ~12 ms per zone
//   <t>_status  readback: Feedback/Vibration 0 before / 1 inside the zone; Weapon 0 before / 1 inside / 2 fired
//   <t>_effect  readback: active effect type (0 off, 1 feedback, 2 weapon, 3 vibration)
//
// Visuals (v4, owner: "that weird blue effect close to R2 and L2" - the v2/v3 resistance FAN, and then a track along
// the tip's path, both hung in the open air below the trigger). Now nothing is ever drawn off the trigger:
//  - no effect on: nothing at all, and never a stop: the drawn trigger always follows the reported analog value;
//  - an effect on: a slim bar ON the paddle's outer face (a child of the trigger, so it moves with it), radial from
//    mid-paddle to just short of the tip. It idles barely visible ("armed"), glows with the resistance of the zone the
//    trigger is in (per-zone strength, so Slope / Multiple-position keep their shape), and pulses once when the trigger
//    reaches the wall (the effect's start zone) - and again, white, when a Weapon effect breaks;
//  - Vibration (and the Galloping/Machine extras) inside the zone: a fine buzz of the trigger, amplitude and rate from
//    the effect, and a slow shimmer along the bar;
//  - "show mechanism": the model's trigger_*_arm nodes drawn through the shell; the bar shows the arm's zone (no fan).
// The trigger's angle comes from the rig; this module only adds a small extra angle (kick + buzz) to it.
import * as THREE from "three";
import { ARM_S_PER_ZONE } from "./rig.js";

const D2R = Math.PI / 180;
const SIDE_GAP_M = 0.0007; // the fan sits this far outside the paddle's outer face
const BAR_FROM = 0.52, BAR_TO = 0.95; // the bar spans this part of the hinge-to-tip radius on the paddle's outer face
const BAR_HALF_W = 0.0007; // half width (m)
const ACCENT = new THREE.Color(0x8ea6e6); // a quiet, slightly desaturated PS blue-white
const KICK_DEG = 1.6;
const BUZZ_DEG = 0.35;

const BAND_VS = `
attribute float aTravel; attribute float aAcross;
varying float vTravel; varying float vAcross;
void main() {
  vTravel = aTravel; vAcross = aAcross;
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
}`;
const BAND_FS = `
uniform float uLevel; uniform float uArmed; uniform float uWall; uniform float uFlash; uniform float uShimmer;
uniform float uTime; uniform float uMech; uniform float uOpacity; uniform vec3 uColor;
varying float vTravel; varying float vAcross;
void main() {
  float f = vTravel;                                                  // 0 = mid-paddle .. 1 = near the tip
  float along = smoothstep(0.0, 0.18, f) * (1.0 - smoothstep(0.82, 1.0, f));
  float across = 1.0 - smoothstep(0.35, 1.0, abs(vAcross));
  // quiet (owner, v4): armed ~ a hairline, a zone's full resistance stays a soft tint; only the wall pulse and a
  // Weapon break read clearly, and they fade in ~0.4 s
  float a = 0.04 * uArmed + 0.14 * uLevel + 0.4 * uWall + 0.5 * uFlash + 0.25 * uMech;
  if (uShimmer > 0.0) a *= 1.0 - 0.4 * uShimmer * (0.5 + 0.5 * sin(f * 18.0 - uTime * 9.0));
  float alpha = clamp(a * along * across * uOpacity, 0.0, 0.6);
  vec3 col = mix(uColor, vec3(1.0), clamp(0.6 * uWall + uFlash, 0.0, 1.0));
  gl_FragColor = vec4(col * alpha, alpha);
  #include <colorspace_fragment>
}`;

const smooth01 = (x) => Math.min(1, Math.max(0, x));
const MODE_ID = { off: 0, feedback: 1, weapon: 2, vibration: 3, bow: 1, galloping: 3, machine: 3, unknown: 0 };
const TYPE_NAME = ["off", "feedback", "weapon", "vibration"];

// "Travel range in zone units" from the model's trigger extras (newer models), any of a few spellings; default 0-9.
function zoneRangeOf(node) {
  // v2 models: trigger extras.zones {zone_deg[10], ...} = zone k at zone_deg[k] of the same rotation as extras.motion
  const z = node.userData?.zones, max = node.userData?.motion?.max_deg;
  if (z && Array.isArray(z.zone_deg) && z.zone_deg.length >= 2 && max > 0) {
    const n = z.zone_deg.length - 1, t0 = z.zone_deg[0] / max, tn = z.zone_deg[n] / max;
    if (tn !== t0) { const span = n / (tn - t0); return [-t0 * span, -t0 * span + span]; }
  }
  const cands = [node.userData, node.userData?.motion, node.userData?.trigger, node.userData?.adaptive];
  for (const c of cands) {
    if (!c || typeof c !== "object") continue;
    for (const [k, v] of Object.entries(c)) {
      if (!/zone/i.test(k)) continue;
      if (Array.isArray(v) && v.length === 2 && v.every(Number.isFinite) && v[0] !== v[1]) return [v[0], v[1]];
      if (v && typeof v === "object") {
        const a = v.min ?? v.start ?? v.from, b = v.max ?? v.end ?? v.to;
        if (Number.isFinite(a) && Number.isFinite(b) && a !== b) return [a, b];
      }
    }
  }
  return [0, 9];
}

// The trigger tip: the vertex farthest from the hinge axis (node-local), and the axial extent of the paddle.
function tipOf(node, axis) {
  node.updateWorldMatrix(true, true);
  const inv = new THREE.Matrix4().copy(node.matrixWorld).invert();
  let best = null, bestR = -1, amin = Infinity, amax = -Infinity;
  const p = new THREE.Vector3(), perp = new THREE.Vector3();
  node.traverse((o) => {
    if (!o.isMesh || /_arm$/.test(o.name)) return;
    const m = new THREE.Matrix4().multiplyMatrices(inv, o.matrixWorld), pos = o.geometry.attributes.position;
    for (let i = 0; i < pos.count; i++) {
      p.fromBufferAttribute(pos, i).applyMatrix4(m);
      const a = p.dot(axis);
      amin = Math.min(amin, a); amax = Math.max(amax, a);
      perp.copy(p).addScaledVector(axis, -a);
      const r = perp.length();
      if (r > bestR) { bestR = r; best = perp.clone(); }
    }
  });
  return best ? { dir: best.normalize(), r: bestR, amin, amax } : null;
}

class TriggerSide {
  constructor(side, rig, model) {
    this.side = side;
    this.driver = rig.trigger(`trigger_${side}`);
    this.ok = !!(this.driver && this.driver.analog);
    this.fx = { mode: "off", start: 0, end: 0, strength: 0, frequency: 0, zones: new Array(10).fill(0) };
    this.status = 0; this.effect = 0; this.zone = 9; this.prevStatus = 0;
    this.armPos = 9; this.opacity = 0; this.targetOpacity = 0;
    this.kickT = 1; this.kickAmp = 0; this.flash = 0; this.buzzAmp = 0; this.buzzHz = 0;
    if (!this.ok) return;
    const node = this.driver.node, axis = this.driver.axis;
    this.zr = zoneRangeOf(node);
    const tip = tipOf(node, axis);
    if (!tip) { this.ok = false; return; }
    // the bar lives ON the trigger (node-local = its rest frame), on the paddle's outer face: it moves with the paddle
    // and can never hang in the air below it
    const outLocal = new THREE.Vector3(Math.sign(this.driver.rest.p.x) || 1, 0, 0)
      .applyQuaternion(this.driver.rest.q.clone().invert());
    const sgn = axis.dot(outLocal) >= 0 ? 1 : -1;
    const aOut = (sgn > 0 ? tip.amax : tip.amin) + sgn * SIDE_GAP_M;
    const N = 24, R = tip.r;
    const acrossDir = new THREE.Vector3().crossVectors(axis, tip.dir).normalize(); // in the swing plane, across the bar
    const pos = [], trav = [], across = [], idx = [], v = new THREE.Vector3();
    for (let i = 0; i <= N; i++) {
      const f = i / N, r = R * (BAR_FROM + (BAR_TO - BAR_FROM) * f);
      for (const s of [-1, 1]) {
        v.copy(tip.dir).multiplyScalar(r).addScaledVector(acrossDir, s * BAR_HALF_W).addScaledVector(axis, aOut);
        pos.push(v.x, v.y, v.z); trav.push(f); across.push(s);
      }
      if (i < N) { const a = 2 * i; idx.push(a, a + 1, a + 2, a + 1, a + 3, a + 2); }
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
    g.setAttribute("aTravel", new THREE.Float32BufferAttribute(trav, 1));
    g.setAttribute("aAcross", new THREE.Float32BufferAttribute(across, 1));
    g.setIndex(idx);
    this.u = {
      uLevel: { value: 0 }, uArmed: { value: 0 }, uWall: { value: 0 }, uFlash: { value: 0 }, uShimmer: { value: 0 },
      uTime: { value: 0 }, uMech: { value: 0 }, uOpacity: { value: 0 }, uColor: { value: ACCENT.clone() },
    };
    this.mat = new THREE.ShaderMaterial({ uniforms: this.u, vertexShader: BAND_VS, fragmentShader: BAND_FS,
                                          transparent: true, depthWrite: false, side: THREE.DoubleSide,
                                          premultipliedAlpha: true, blending: THREE.NormalBlending });
    this.band = new THREE.Mesh(g, this.mat);
    this.band.renderOrder = 11;
    this.band.userData.glowMesh = true; // not a part: highlight/colourways leave it alone
    this.band.visible = false;
    node.add(this.band);
    this.wall = 0; this.wasInside = false;
  }

  // zone (in the model's zone units) -> travel fraction 0..1
  travelOf(z) { return smooth01((z - this.zr[0]) / (this.zr[1] - this.zr[0])); }

  input(p) {
    const s = this.side;
    const live = p.live !== false;
    const fx = live && p[`${s}_fx`] && typeof p[`${s}_fx`] === "object" ? p[`${s}_fx`] : null;
    this.effect = live ? (p[`${s}_effect`] | 0) : 0;
    this.status = live ? (p[`${s}_status`] | 0) : 0;
    this.zone = live && Number.isFinite(p[`${s}_zone`]) ? p[`${s}_zone`] : 9;
    let mode = fx ? fx.mode : "off";
    let f = fx;
    if ((!f || mode === "off" || mode === "unknown") && this.effect > 0) {
      // the controller reports an effect the payload didn't describe (another app, or the readback came first):
      // draw a generic one from the arm's zone to the end
      mode = TYPE_NAME[this.effect] || "feedback";
      const st = Math.min(9, Math.max(0, this.zone | 0));
      f = { mode, start: st, end: 9, strength: 4, frequency: 0, zones: Array.from({ length: 10 }, (_, i) => (i >= st ? 4 : 0)) };
    }
    if (!f || MODE_ID[mode] === 0) {
      this.targetOpacity = 0;
      this.mode = "off";
    } else {
      this.mode = mode;
      this.fx = f;
      this.targetOpacity = 1;
    }
    // Weapon break: status 1 -> 2 ("fired"). Only Weapon reports 2 (§25.7).
    if (this.status === 2 && this.prevStatus !== 2 && (this.mode === "weapon" || this.effect === 2)) {
      this.kickT = 0;
      this.kickAmp = 0.45 + 0.55 * Math.min(1, (this.fx.strength || 4) / 8);
      this.flash = 1;
    }
    this.prevStatus = this.status;
  }

  // inside the effect zone? trust the controller's status when it reports this effect, else estimate from travel
  inside(travel) {
    if (this.effect > 0) return this.status >= 1;
    return travel >= this.travelOf(this.fx.start) - 1e-3;
  }

  update(dt, t, opts) {
    if (!this.ok) return false;
    let moving = false;
    const travel = this.driver.travel(); // 0..1, smoothed like the drawn trigger
    // fade in/out
    if (this.opacity !== this.targetOpacity) {
      const step = opts.reduced ? 1 : dt / 0.2;
      this.opacity = this.targetOpacity > this.opacity ? Math.min(1, this.opacity + step) : Math.max(0, this.opacity - step);
      moving = true;
    }
    // the arm marker steps at the motor's pace
    const zt = Math.max(0, Math.min(9, Math.round(this.zone)));
    if (this.armPos !== zt) {
      const st = dt / ARM_S_PER_ZONE, d = zt - this.armPos;
      this.armPos = Math.abs(d) <= st ? zt : this.armPos + Math.sign(d) * st;
      moving = true;
    }
    // kick (weapon fired) + buzz (vibrating modes inside their zone): an extra angle on the trigger
    let extra = 0;
    if (this.kickT < 1) {
      this.kickT = Math.min(1, this.kickT + dt / 0.16);
      const tt = this.kickT * 0.16;
      extra += (opts.reduced ? 0 : 1) * KICK_DEG * D2R * this.kickAmp * Math.exp(-tt / 0.03) * Math.sin((2 * Math.PI * tt) / 0.075);
      moving = true;
    }
    if (this.flash > 0) { this.flash = Math.max(0, this.flash - dt / 0.35); moving = true; }
    const vib = this.mode === "vibration" || this.mode === "galloping" || this.mode === "machine";
    const buzzing = this.enabled && vib && this.opacity > 0 && this.inside(travel);
    if (buzzing) {
      const amp = Math.min(1, (this.fx.strength || 0) / 8), hz = Math.max(1, this.fx.frequency || 20);
      // low rates (Galloping ~4 Hz) are drawn as a visible pulse; fast ones as a fine aliased buzz
      const w = hz <= 12 ? Math.max(0, Math.sin(2 * Math.PI * hz * t)) ** 3
                         : 0.6 * Math.sin(2 * Math.PI * hz * t) + 0.4 * Math.sin(2 * Math.PI * hz * 1.37 * t + 1);
      if (!opts.reduced) extra += BUZZ_DEG * D2R * amp * w;
      moving = true;
    }
    this.driver.extra = this.enabled ? extra : 0;

    // the wall: a single pulse when the trigger reaches the effect's start zone (the analog value keeps driving the
    // trigger - the pulse is the only sign of the wall); then the bar holds the zone's resistance while inside
    const active = this.enabled && this.opacity > 0 && this.mode !== "off";
    const insideNow = active && this.inside(travel) && !(this.mode === "weapon" && this.status === 2);
    if (insideNow && !this.wasInside && !opts.reduced) this.wall = 1;
    this.wasInside = insideNow;
    if (this.wall > 0) { this.wall = Math.max(0, this.wall - dt / 0.45); moving = true; }
    let level = 0;
    if (insideNow) {
      const z = Math.max(0, Math.min(9, Math.round(this.zr[0] + travel * (this.zr[1] - this.zr[0]))));
      level = Math.min(1, (this.fx.zones?.[z] || this.fx.strength || 0) / 8);
    }
    if (this.level === undefined) this.level = 0;
    if (Math.abs(level - this.level) > 1e-3) { // ease the level (no pop when crossing zones)
      this.level += (level - this.level) * Math.min(1, dt / 0.12);
      moving = true;
    } else this.level = level;

    // band uniforms
    if (this.band) {
      const vis = this.enabled && (this.opacity > 0 || opts.mechanism);
      this.band.visible = vis;
      if (vis) {
        const u = this.u;
        u.uArmed.value = this.opacity > 0 ? 1 : 0;
        u.uLevel.value = this.level;
        u.uWall.value = this.wall * this.wall; // quick rise, soft tail
        u.uFlash.value = this.flash;
        u.uTime.value = t; u.uShimmer.value = buzzing && !opts.reduced ? 1 : 0;
        // mechanism view: the bar shows the motor arm's zone (brighter as the arm comes down onto the trigger)
        u.uMech.value = opts.mechanism ? 1 - this.travelOf(this.armPos) * 0.7 : 0;
        u.uOpacity.value = Math.max(this.opacity, opts.mechanism ? 0.8 : 0) * (opts.theme === "light" ? 1.3 : 1);
        u.uColor.value.copy(ACCENT);
        this.mat.depthTest = !opts.mechanism; // mechanism view = x-ray
      }
    }
    return moving;
  }
}

export class TriggerFX {
  constructor(rig, model) {
    this.rig = rig;
    this.sides = ["l2", "r2"].map((s) => new TriggerSide(s, rig, model));
    this.enabled = true;
    this.mechanism = false;
    this.reduced = false;
    this.theme = "dark";
  }
  get ok() { return this.sides.some((s) => s.ok); }
  input(p) { for (const s of this.sides) if (s.ok) s.input(p); }
  setMechanism(on) { this.mechanism = !!on; this.rig.setMechanism(on); }
  update(dt, t) {
    let moving = false;
    for (const s of this.sides) {
      s.enabled = this.enabled;
      if (s.update(dt, t, { reduced: this.reduced, mechanism: this.mechanism, theme: this.theme })) moving = true;
    }
    return moving;
  }
  // for the shader pre-warm: everything visible once
  bands() { return this.sides.filter((s) => s.band).map((s) => s.band); }
  state() {
    return this.sides.map((s) => ({ side: s.side, ok: s.ok, mode: s.mode || "off", opacity: +s.opacity.toFixed(2),
                                    arm: +s.armPos.toFixed(2), zoneRange: s.zr, extraDeg: s.driver ? +(s.driver.extra / D2R).toFixed(3) : 0 }));
  }
}
