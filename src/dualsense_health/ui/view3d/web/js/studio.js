// Studio light (PROJECT_NOTES §32.9): a movable key light for reflections and presentation, user-controllable.
//
// Two parts, both following the same direction (azimuth / elevation around the controller):
//  1. the studio ENVIRONMENT (generated in code, no HDR file): a large soft key panel at the light's direction, a fill
//     and two rim strips that turn with it, a fixed horizon strip and under-horizon band (the old stage.js room). This
//     gives the glossy caps, the clearcoat and the metallic colourways their soft, area-shaped highlights. The room is
//     baked RELATIVE to the key (key at azimuth 0) and turned with scene.environmentRotation: moving the light
//     sideways costs nothing. Elevation / intensity / warmth / preset changes re-bake it (PMREM, ~3.3 ms measured
//     incl. GPU), at most every other frame while easing, once more exactly when it settles; 0 cost at rest.
//  2. two DirectionalLights (key + a cool rim from behind) for form: the shading that makes a dark colourway read on
//     the dark stage. They always exist (intensity may be 0), so moving the light never recompiles a shader.
//
// Control: set({azimuth, elevation, intensity, warmth, preset}) (the widget's set_studio_light), or the light handle on
// the canvas (main.js: the Light button's "Move light", or Option/Alt-drag): a small ring shows where the light is and
// follows the pointer on a dome around the controller. Values ease.
// Angles in degrees. Azimuth 0 = from the player's side (+Z, screen DOWN in the home view), +90 = from the right (+X),
// -134 = the upper left of the home view; elevation 0 = level with the controller, 90 = straight above.
// intensity 1 = the preset's level (0 = no key: the base room only).
// azimuth is where the LIGHT is (directional key, the soft accent, the drop shadow); the reflected room (env panels, rim
// strips) is turned ENV_OFFSET further: the studio room was tuned with its key panel at azimuth 28 and that look is kept.
// warmth -1 cool (7500 K-ish) .. 0 neutral .. +1 warm (3200 K-ish).
import * as THREE from "three";
import { FX_LAYER } from "./lights.js";

// size: key-panel scale, rim/fill: those panels' level relative to the default, dir: the directional key's share,
// scrim: the soft panel opposite the key (what the controller's upward faces mirror toward a 3/4 camera)
export const STUDIO_PRESETS = {
  studio:   { azimuth: -134, elevation: 52, intensity: 1.0, warmth: 0.08, size: 1.0, rim: 1.0, fill: 1.0, dir: 1.0, scrim: 1.0, amb: 1.0, panel: 1.0, env: 1.0 },
  top:      { azimuth: -162, elevation: 88, intensity: 1.0, warmth: -0.12, size: 1.25, rim: 0.85, fill: 0.7, dir: 0.9, scrim: 0.9, amb: 1.0, panel: 1.0, env: 1.0 },
  dramatic: { azimuth: -150, elevation: 22, intensity: 1.3, warmth: -0.2, size: 0.45, rim: 3.0, fill: 0, dir: 1.4, scrim: 0, amb: 0.08, panel: 0, env: 0.6 },
  soft:     { azimuth: -162, elevation: 62, intensity: 0.8, warmth: 0.04, size: 2.4, rim: 0.3, fill: 1.8, dir: 0.3, scrim: 1.9, amb: 1.2, panel: 1.0, env: 1.0 },
  low:      { azimuth: -104, elevation: 14, intensity: 1.05, warmth: 0.16, size: 0.8, rim: 1.25, fill: 0.45, dir: 1.2, scrim: 0.55, amb: 1.0, panel: 1.0, env: 1.0 },
};
export const ENV_OFFSET = 162; // the reflected room's azimuth = the light's + this (keeps the Studio look of the 28° room)
export const DEFAULT_STUDIO = "studio";
export const ELEVATION_RANGE = [5, 90];
export const INTENSITY_RANGE = [0, 2];
const KEYS = ["azimuth", "elevation", "intensity", "warmth", "size", "rim", "fill", "dir", "scrim", "amb", "panel", "env"];
const R_ENV = 3.4; // panel distance in the env scene (its scale is arbitrary: only directions matter)
const KEY_PANEL = { w: 3.0, h: 2.0 }; // at size 1: ~50° x 33° seen from the controller (the v4 overhead box)
const KEY_ENV = { dark: 2.6, light: 3.0 }; // panel radiance at intensity 1
const KEY_DIR = { dark: 0.9, light: 0.6 }; // directional key (three.js units; white shell ≈ +0.23 at 0.9)
const RIM_DIR = { dark: 0.8, light: 0.3 };
const SCRIM = { dark: 1.1, light: 0.8, el: 38, w: 3.4, h: 1.5 }; // the scrim's radiance at scrim 1 + its placement
export const ORB_R = 0.14; // m from the controller's centre: the dome the light handle moves on
const BAKE_EVERY = 2; // frames between env bakes while a bake-relevant value eases (the last one is always exact)
const BAKE_KEYS = ["elevation", "intensity", "warmth", "size", "rim", "fill", "scrim", "amb", "panel"];

const clamp = (x, a, b) => Math.min(b, Math.max(a, x));
const wrap180 = (a) => ((((a + 180) % 360) + 360) % 360) - 180;
const rad = THREE.MathUtils.degToRad;

export function normalise(v) {
  const o = { ...v };
  o.azimuth = wrap180(+o.azimuth || 0);
  o.elevation = clamp(+o.elevation, ...ELEVATION_RANGE);
  o.intensity = clamp(+o.intensity, ...INTENSITY_RANGE);
  o.warmth = clamp(+o.warmth || 0, -1, 1);
  return o;
}
// unit direction toward the light (scene space: +Y up, +Z toward the player)
export function lightDir(az, el, out = new THREE.Vector3()) {
  const a = rad(az), e = rad(el);
  return out.set(Math.sin(a) * Math.cos(e), Math.sin(e), Math.cos(a) * Math.cos(e));
}
// warmth -> linear RGB multiplier (max channel 1)
export function warmthColor(w, out = new THREE.Color()) {
  const cool = [0.82, 0.9, 1.0], warm = [1.0, 0.83, 0.64];
  const t = Math.abs(w), c = w < 0 ? cool : warm;
  return out.setRGB(1 + (c[0] - 1) * t, 1 + (c[1] - 1) * t, 1 + (c[2] - 1) * t);
}

// ring + core + faint halo, white (tinted by the sprite's colour)
let _handleTex = null;
function handleTexture() {
  if (_handleTex) return _handleTex;
  const c = document.createElement("canvas");
  c.width = c.height = 128;
  const g = c.getContext("2d");
  const halo = g.createRadialGradient(64, 64, 8, 64, 64, 62);
  halo.addColorStop(0, "rgba(255,255,255,0.30)");
  halo.addColorStop(1, "rgba(255,255,255,0)");
  g.fillStyle = halo;
  g.fillRect(0, 0, 128, 128);
  g.strokeStyle = "rgba(255,255,255,0.95)";
  g.lineWidth = 4;
  g.beginPath(); g.arc(64, 64, 34, 0, Math.PI * 2); g.stroke();
  g.fillStyle = "rgba(255,255,255,1)";
  g.beginPath(); g.arc(64, 64, 11, 0, Math.PI * 2); g.fill();
  _handleTex = new THREE.CanvasTexture(c);
  _handleTex.colorSpace = THREE.SRGBColorSpace;
  return _handleTex;
}

export class StudioLight {
  constructor(renderer, scene, fxParent, center = new THREE.Vector3()) {
    this.renderer = renderer;
    this.scene = scene;
    this.center = center;
    this.mode = "dark";
    this.preset = DEFAULT_STUDIO;
    this.target = { ...STUDIO_PRESETS[DEFAULT_STUDIO] };
    this.cur = { ...this.target };
    this.tau = 0.3; // s, exponential ease (drag: short, preset: longer)
    this.dirty = true; // env needs a bake
    this.bakes = 0;
    this.bakeMs = 0;
    this.bakedFor = null; // the values the current env was baked for (azimuth excluded: that is the rotation)
    this._sinceBake = 0;
    this._d = new THREE.Vector3();
    this.keyDir = new THREE.Vector3(0, 1, 0);
    this._c = new THREE.Color();
    this.pmrem = new THREE.PMREMGenerator(renderer);
    this.pmrem.compileCubemapShader();
    this._rt = null;
    this._buildEnvScene();
    this.key = new THREE.DirectionalLight(0xffffff, 0);
    this.rim = new THREE.DirectionalLight(0xdde6f6, 0);
    scene.add(this.key, this.rim); // targets stay at the origin (= the controller)
    // the light handle: a thin ring round a soft core, in the stage's ink (white on the black stage, black on the white
    // one: an additive glow would vanish on white); it sits on the dome of radius ORB_R and is drawn over everything
    this.orb = new THREE.Sprite(new THREE.SpriteMaterial({ map: handleTexture(), transparent: true, opacity: 0, depthTest: false,
                                                           depthWrite: false, toneMapped: false }));
    this.orb.scale.setScalar(0.034);
    this.orb.layers.set(FX_LAYER);
    this.orb.visible = false;
    this.orb.renderOrder = 12;
    fxParent.add(this.orb);
    this.orbA = 0;
    this.orbWant = 0;
  }

  // ------------------------------------------------------------------------------- environment room
  _buildEnvScene() {
    const env = new THREE.Scene();
    const room = new THREE.SphereGeometry(5, 32, 16);
    room.setAttribute("color", new THREE.Float32BufferAttribute(new Float32Array(room.attributes.position.count * 3), 3));
    this.room = new THREE.Mesh(room, new THREE.MeshBasicMaterial({ side: THREE.BackSide, vertexColors: true }));
    env.add(this.room);
    const panel = (w, h) => {
      const m = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ side: THREE.DoubleSide }));
      env.add(m);
      return m;
    };
    this.keyPanel = panel(KEY_PANEL.w, KEY_PANEL.h);
    this.scrim = panel(SCRIM.w, SCRIM.h);
    this.fill = panel(1.2, 2.6);
    this.rimR = panel(0.5, 3.2);
    this.rimL = panel(0.5, 3.2);
    this.horizon = panel(4.0, 0.35); // low strip behind: edges the black core
    this.floor = panel(3.5, 3.5); // floor bounce
    this.band = [];
    for (let k = 0; k < 6; k++) this.band.push(panel(3.6, 0.42)); // rim band just below the horizon (underside)
    this.env = env;
    // fixed in the key's frame (the whole room turns with the key's azimuth)
    this._placeAz(this.horizon, 168, 3.4); // v4: behind the player's view (az 180) with the key at az 12
    this._place(this.floor, 0, -3.0, 0);
    this.band.forEach((b, k) => { const a = (k / 6) * Math.PI * 2; this._place(b, Math.sin(a) * 3.3, -0.75, Math.cos(a) * 3.3); });
  }
  _place(m, x, y, z) { m.position.set(x, y, z); m.lookAt(0, 0, 0); }
  _placeAz(m, az, el, r = R_ENV) { lightDir(az, el, this._d).multiplyScalar(r); this._place(m, this._d.x, this._d.y, this._d.z); }
  _setColor(m, hex, k) { m.material.color.set(hex).multiplyScalar(k); }

  // the room for the current (eased) values, in the KEY's frame (key at azimuth 0; scene.environmentRotation turns
  // it to the real azimuth). The old fixed stage (stage.js v4) is this room at azimuth 12°, elevation 66°, size 1,
  // rim 1, fill 1, scrim 0
  _layout() {
    const v = this.cur, light = this.mode === "light";
    const room = this.room.geometry, pos = room.attributes.position, col = room.attributes.color;
    const top = new THREE.Color(light ? 0x8f9194 : 0x15171b), bot = new THREE.Color(light ? 0x6c6d70 : 0x050506);
    for (let i = 0; i < pos.count; i++) {
      const t = clamp(pos.getY(i) / 5 * 0.5 + 0.5, 0, 1);
      const c = this._c.copy(bot).lerp(top, t);
      col.setXYZ(i, c.r * v.amb, c.g * v.amb, c.b * v.amb);
    }
    col.needsUpdate = true;
    // key panel: at the light, scaled by size, its radiance kept ~constant in total (a bigger panel = softer, same
    // light), × intensity, tinted by warmth
    const s = v.size;
    this._placeAz(this.keyPanel, 0, v.elevation);
    this.keyPanel.scale.set(s, s, 1);
    this.keyPanel.material.color.copy(warmthColor(v.warmth, this._c)).multiplyScalar(
      KEY_ENV[light ? "light" : "dark"] * v.intensity * v.panel / Math.pow(s, 1.2));
    this.keyPanel.visible = v.intensity > 0.001;
    // scrim: opposite the key, fairly low: a long soft sheen on the touchpad, grips and shoulders seen from the front
    // (it is what makes Midnight Black read on the dark stage); follows the key's intensity and warmth
    this._placeAz(this.scrim, 180, SCRIM.el);
    this.scrim.material.color.copy(warmthColor(v.warmth * 0.5, this._c)).multiplyScalar(
      SCRIM[light ? "light" : "dark"] * v.scrim * Math.min(1.2, v.intensity));
    this.scrim.visible = v.intensity * v.scrim > 0.001;
    // fill + rim strips: the v4 layout relative to its key azimuth 12°
    this._placeAz(this.fill, -81, 17);
    this._placeAz(this.rimR, 119, 20);
    this._placeAz(this.rimL, -145, 16);
    this._setColor(this.fill, 0xf2f4f8, (light ? 1.1 : 0.6) * v.fill);
    this._setColor(this.rimR, 0xdfe6f5, (light ? 2.0 : 4.0) * v.rim);
    this._setColor(this.rimL, 0xe3e9f6, (light ? 1.5 : 3.2) * v.rim);
    this._setColor(this.horizon, 0xd6def0, (light ? 0.8 : 1.6) * v.amb);
    this._setColor(this.floor, 0xffffff, (light ? 0.45 : 0.1) * v.amb);
    for (const b of this.band) this._setColor(b, 0xdce4f4, (light ? 0.35 : 1.35) * v.amb);
  }
  bake() {
    const t0 = performance.now();
    this._layout();
    const rt = this.pmrem.fromScene(this.env, 0.035);
    const old = this._rt;
    this._rt = rt;
    this.scene.environment = rt.texture;
    if (old) old.dispose();
    this.bakedFor = Object.fromEntries(BAKE_KEYS.map((k) => [k, this.cur[k]]));
    this.bakedFor.mode = this.mode;
    this._sinceBake = 0;
    this.dirty = false;
    this.bakes++;
    this.bakeMs += performance.now() - t0;
  }
  _needsBake() {
    const b = this.bakedFor;
    if (!b || b.mode !== this.mode) return true;
    return BAKE_KEYS.some((k) => Math.abs(b[k] - this.cur[k]) > (k === "elevation" ? 0.05 : 0.0008));
  }
  _lights() {
    const v = this.cur, light = this.mode === "light";
    this.scene.environmentIntensity = v.env; // the whole reflected room (a Rim look is darker overall: only the edges catch light)
    this.scene.environmentRotation.set(0, rad(v.azimuth + ENV_OFFSET), 0); // the baked room (key at az 0) turned to the key
    lightDir(v.azimuth, v.elevation, this.key.position);
    this.keyDir.copy(this.key.position); // unit vector toward the light: the accent and the drop shadow follow it
    this.key.color.copy(warmthColor(v.warmth, this._c));
    this.key.intensity = KEY_DIR[light ? "light" : "dark"] * v.intensity * v.dir;
    // rim: from behind the controller, opposite the key, low; cool
    lightDir(v.azimuth + ENV_OFFSET + 180, 22, this.rim.position);
    this.rim.intensity = RIM_DIR[light ? "light" : "dark"] * v.rim * Math.min(1, v.intensity + 0.25);
    lightDir(v.azimuth, v.elevation, this._d);
    this.orb.position.copy(this.center).addScaledVector(this._d, ORB_R);
  }

  // ------------------------------------------------------------------------------- API
  setTheme(mode) {
    this.mode = mode === "light" ? "light" : "dark";
    this.orb.material.color.set(this.mode === "light" ? 0x111214 : 0xffffff);
    this._lights();
    this.bake();
  }
  // a: {preset?, azimuth?, elevation?, intensity?, warmth?, instant?, drag?}; returns the normalised target
  set(a = {}) {
    if (a.preset != null) {
      const p = STUDIO_PRESETS[a.preset];
      if (!p) throw new Error(`unknown studio preset ${a.preset}`);
      this.preset = a.preset;
      Object.assign(this.target, p);
    }
    for (const k of ["azimuth", "elevation", "intensity", "warmth"]) if (a[k] != null && Number.isFinite(+a[k])) this.target[k] = +a[k];
    this.target = normalise(this.target);
    // shortest way round for the azimuth
    this.target.azimuth = this.cur.azimuth + wrap180(this.target.azimuth - this.cur.azimuth);
    this.tau = a.drag ? 0.07 : 0.32;
    if (a.instant) { this.cur = { ...this.target }; this._lights(); this.bake(); }
    return this.value();
  }
  value() {
    const t = this.target, r = (x, n = 1) => Math.round(x * 10 ** n) / 10 ** n;
    return { preset: this.preset, azimuth: r(wrap180(t.azimuth)), elevation: r(t.elevation), intensity: r(t.intensity, 3),
             warmth: r(t.warmth, 3) };
  }
  showOrb(on) { this.orbWant = on ? 1 : 0; }

  // per frame; returns true while anything is easing (the loop keeps full rate), false at rest (0 fps)
  update(dt) {
    let moving = false;
    const k = 1 - Math.exp(-dt / this.tau);
    for (const key of KEYS) {
      const d = this.target[key] - this.cur[key];
      if (d === 0) continue;
      const eps = key === "azimuth" || key === "elevation" ? 0.02 : 0.0004;
      this.cur[key] = Math.abs(d) < eps ? this.target[key] : this.cur[key] + d * k;
      moving = true;
    }
    if (moving) {
      if (Math.abs(this.cur.azimuth) > 540) { // keep the numbers small after many turns
        const w = this.cur.azimuth - wrap180(this.cur.azimuth);
        this.cur.azimuth -= w; this.target.azimuth -= w;
      }
      this._lights();
      if (this._needsBake()) this.dirty = true;
    }
    // re-bake: at most every BAKE_EVERY frames while easing, and exactly once the values have settled
    this._sinceBake++;
    if (this.dirty && (!moving || this._sinceBake >= BAKE_EVERY)) this.bake();
    if (this.dirty) moving = true; // a bake is still owed: ask for another frame
    if (this.orbA !== this.orbWant) {
      this.orbA = this.orbWant > this.orbA ? Math.min(1, this.orbA + dt / 0.15) : Math.max(0, this.orbA - dt / 0.5);
      this.orb.material.opacity = 0.9 * this.orbA;
      this.orb.visible = this.orbA > 0;
      moving = true;
    }
    return moving;
  }
}
