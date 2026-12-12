// Lights and live overlays: lightbar RGB, player LEDs, mute LED (off/on/pulse), touch points, haptic ripples.
// Every light node has its own material in the GLB (contract §32.2). LEDs ship with emissive 0; their "on" colour and
// strength live in the material extras (emissive_on / emissive_strength). The lightbar ships blue with
// KHR_materials_emissive_strength.
//
// The soft look of a real diffused LED (owner's photos, PROJECT_NOTES §32.5), with no post-processing pass:
//  1. shaped emission in the light's own shader: the lightbar glows evenly and fades toward its lower end (the
//     strip's UV when the model provides one running along it, else its extent along the model's Z); LEDs and the
//     mute pill are brighter in the middle with a soft edge;
//  2. ONE instanced draw call of additive soft glows (gaussian billboards) spread along every light; a glow fades as
//     its light turns away from the camera (so it never shows through the controller from behind);
//  3. four small tint lights (lightbar ×2, player-LED row, mute) so the light bleeds onto the touchpad edges and the
//     nearby plastic. They always exist (intensity 0 when off), so switching lights never recompiles a shader;
//  4. `<light>_glow` meshes from the model, when present, replace the billboards of that light (additive, soft rim).
// Colour changes cross-fade over FADE_S; the mute pulse is a slow sine. Levels (v5, §32.9): LIGHT_STRENGTH / GLOW_GAIN.
import * as THREE from "three";

export const FX_LAYER = 1; // sprites/overlays: drawn by the main camera, skipped by the contact-shadow pass
export const FADE_S = 0.15; // colour transitions (owner: ~150 ms, never a snap)
const MUTE_PULSE_S = 1.6;
const STRIP_FADE = { from: 0.22, end: 0.1 }; // lightbar: full brightness for the top 22 % of the strip, 10 % at the end
// glows are depth-tested, pulled toward the camera (per light) so the surfaces right around the light can't clip them
const PULL = { lightbar: 0.004, led: 0.0015, mute: 0.0025 };
// v5 (owner on v4: the lightbars are "flashy", the mute LED "not even close to that strong"). Calibrated against the
// owner's photos 11-18 (PROJECT_NOTES §32.9): on the real controller every light is a lit DIFFUSER, saturated, with no
// white core and almost no spill (measured: mute pill sRGB ~236,148,25; purple lightbar ~184,58,240; 0 near-white
// pixels around either). A white core on screen came from the tone mapper: the GLB's emissive strength 3 puts a
// saturated colour's peak channel at 3, and Khronos PBR Neutral desaturates anything that far over 1 toward white
// (purple 140,0,255 rendered pastel ~176,131,253). Strength is now set so the peak channel lands at ~1 (no
// desaturation), and the halo / blooms that drew light onto the plastic are cut back or gone.
// Light emission strength (× the colour, peak channel 1). v4: 3 (GLB) for all; mute 3 × 1.6.
export const LIGHT_STRENGTH = { lightbar: 1.25, led: 1.45, mute: 0.72 };
// v2 glow meshes: colour × COLOR_0 × gain: the soft tint the light leaves on the slot and the touchpad edge.
// v4: lightbar 0.9, led 0.75, mute 1.25 (+ two billboard blooms 0.085 / 0.06, now removed).
export const GLOW_GAIN = { lightbar: 0.4, led: 0.42, mute: 0.05 };
// v6 (§32.11): ONE analytic fade along the lightbar, shared by the strip's emission and its halo, evaluated per
// fragment. Perceptual: p = 1 on the side leg, smoothstep down to 0 at the strip's end (zero slope at both ends: no
// visible start or stop), and the emission scales with p^2.2 (linear light), so the tone-mapped strip reads as one
// long ambient gradient instead of ending on a 15 % floor (v5: sRGB ~42 % at the very end = the owner's "cut").
// The top-edge onset keeps the v4 box-a shape (dark until top_dark_mm before the corner, full top_full_mm before).
export const LIGHTBAR_FADE = { gamma: 2.2, tailStartAfterCorner: 0.06, tailEnd: 1.0, topDarkMm: 9.0, topFullMm: 1.5 };
export function lightbarFadeParams(node) {
  const uv = node?.userData?.uv || {}, fd = node?.userData?.fade || {};
  const uc = Number.isFinite(uv.u_corner) ? uv.u_corner : Number.isFinite(fd.u_corner) ? fd.u_corner : 0.562;
  const L = Number.isFinite(uv.length_mm) ? uv.length_mm : 57.5;
  const F = LIGHTBAR_FADE;
  return [uc - (fd.top_dark_mm ?? F.topDarkMm) / L, uc - (fd.top_full_mm ?? F.topFullMm) / L,
          Math.min(uc + F.tailStartAfterCorner, 0.9), F.tailEnd];
}
const _ss = (a, b, x) => { const t = Math.min(1, Math.max(0, (x - a) / (b - a))); return t * t * (3 - 2 * t); };
// JS twin of DS_FADE_GLSL (tests + diagnostics): linear multiplier at u
export function lightbarFade(u, p) {
  const top = _ss(p[0], p[1], u), tail = 1 - _ss(p[2], p[3], u);
  return Math.pow(Math.max(0, top * tail), LIGHTBAR_FADE.gamma);
}
const DS_FADE_GLSL = `
uniform vec4 uDsFade;
float dsFadeP(float u) {
  float top = smoothstep(uDsFade.x, uDsFade.y, u);
  float tail = 1.0 - smoothstep(uDsFade.z, uDsFade.w, u);
  return clamp(top * tail, 0.0, 1.0);
}
float dsFade(float u) { return pow(dsFadeP(u), ${LIGHTBAR_FADE.gamma.toFixed(2)}); }
`;
// the strip: its emissiveMap (the v2-v5 baked fade) only provides the UV varying; the fade is dsFade(u)
function fadeStripMaterial(mat, params) {
  if (!mat || mat.userData.dsFade) return;
  mat.userData.dsFade = { value: new THREE.Vector4(...params) };
  mat.onBeforeCompile = (sh) => {
    sh.uniforms.uDsFade = mat.userData.dsFade;
    sh.fragmentShader = sh.fragmentShader.replace("#include <common>", `#include <common>\n${DS_FADE_GLSL}`)
      .replace("#include <emissivemap_fragment>",
               "#ifdef USE_EMISSIVEMAP\n  totalEmissiveRadiance *= dsFade(vEmissiveMapUv.x);\n#endif");
  };
  mat.customProgramCacheKey = () => "dsFade6";
  mat.needsUpdate = true;
}
// (the mute halo also kept the pill's red channel over 1 where they overlap: red clipped, green kept rising, and the
// amber read yellow. Pill ~0.8 + a faint halo keeps every channel under 1.)
// the real mute LED's amber (photos 14/15: sRGB ~236,148,25 -> linear, peak 1); the GLB's 1, 0.42, 0.08 read as a
// paler orange-white once lit
const MUTE_ON = [1.0, 0.355, 0.012];
// pill shading: brightness at the rim and where the fall-off starts (capsule distance 0 centre .. 1 rim).
// The mute pill is an evenly lit diffuser (flat, a slightly softer rim); the player LEDs keep the v4 soft dash.
const PILL = { mute: { lo: 0.62, from: 0.55 }, led: { lo: 0.28, from: 0.15 } };
// player LEDs: pattern changes fade over LED_FADE_S, interpolated in a perceptual (gamma 2) space so a turn-off
// doesn't drop to "nearly dark" in the first third of the fade and then linger (it read as a pop)
const LED_FADE_S = 0.22;
const PLAYER_TINT = 0.0022; // the row's white bleed onto the touchpad lip (0.006 lit a blob on the pad's face)

let _glowTex = null, _ringTex = null;
export function glowTexture() {
  if (_glowTex) return _glowTex;
  const c = document.createElement("canvas");
  c.width = c.height = 128;
  const g = c.getContext("2d");
  const grd = g.createRadialGradient(64, 64, 0, 64, 64, 64);
  grd.addColorStop(0, "rgba(255,255,255,1)");
  grd.addColorStop(0.18, "rgba(255,255,255,0.55)");
  grd.addColorStop(0.45, "rgba(255,255,255,0.14)");
  grd.addColorStop(1, "rgba(255,255,255,0)");
  g.fillStyle = grd;
  g.fillRect(0, 0, 128, 128);
  _glowTex = new THREE.CanvasTexture(c);
  _glowTex.colorSpace = THREE.SRGBColorSpace;
  return _glowTex;
}
function ringTexture() {
  if (_ringTex) return _ringTex;
  const c = document.createElement("canvas");
  c.width = c.height = 128;
  const g = c.getContext("2d");
  const grd = g.createRadialGradient(64, 64, 34, 64, 64, 62);
  grd.addColorStop(0, "rgba(255,255,255,0)");
  grd.addColorStop(0.55, "rgba(255,255,255,0.9)");
  grd.addColorStop(1, "rgba(255,255,255,0)");
  g.fillStyle = grd;
  g.fillRect(0, 0, 128, 128);
  _ringTex = new THREE.CanvasTexture(c);
  return _ringTex;
}

// Additive light that keeps the transparent canvas valid: rgb += src·a, alpha += a (so rgb <= alpha always; plain
// AdditiveBlending adds only a² to alpha, and an invalid premultiplied pixel overflows to the wrong colour when the
// page composites it over a light background).
export function additive(m) {
  m.blending = THREE.CustomBlending;
  m.blendEquation = THREE.AddEquation;
  m.blendSrc = THREE.SrcAlphaFactor; m.blendDst = THREE.OneFactor;
  m.blendSrcAlpha = THREE.OneFactor; m.blendDstAlpha = THREE.OneFactor;
  m.needsUpdate = true;
  return m;
}

export function fxSprite(tex, color, size, opacity = 0) {
  const m = additive(new THREE.SpriteMaterial({ map: tex, color, transparent: true, opacity, depthWrite: false,
                                                toneMapped: false }));
  const s = new THREE.Sprite(m);
  s.scale.setScalar(size);
  s.layers.set(FX_LAYER);
  s.renderOrder = 10;
  return s;
}

function meshes(node) { const out = []; node.traverse((o) => { if (o.isMesh) out.push(o); }); return out; }
const ease = (t) => t * t * (3 - 2 * t);
const smoothstep = (a, b, x) => { const t = Math.min(1, Math.max(0, (x - a) / (b - a))); return t * t * (3 - 2 * t); };
export const stripLum = (t) => 1 - (1 - STRIP_FADE.end) * smoothstep(STRIP_FADE.from, 1, t);

// ------------------------------------------------------------------------------------------ shaped emission
// Each vertex gets dsShape: strip -> (t along 0 = top .. 1 = bottom, 0); pill/LED -> (u, v) in -1..1 over its
// long/short extent. The fragment shader turns it into a brightness factor on the emission only.
function pearson(a, b) {
  const n = a.length; let ma = 0, mb = 0;
  for (let i = 0; i < n; i++) { ma += a[i]; mb += b[i]; }
  ma /= n; mb /= n;
  let sab = 0, saa = 0, sbb = 0;
  for (let i = 0; i < n; i++) { const x = a[i] - ma, y = b[i] - mb; sab += x * y; saa += x * x; sbb += y * y; }
  return saa > 0 && sbb > 0 ? sab / Math.sqrt(saa * sbb) : 0;
}

// Vertices of a light node in MODEL space (+ normals), plus the per-mesh index ranges.
function lightVerts(node, model) {
  const out = [];
  model.updateMatrixWorld(true);
  const toModel = new THREE.Matrix4().copy(model.matrixWorld).invert();
  for (const mesh of meshes(node)) {
    const g = mesh.geometry, pos = g.attributes.position, nor = g.attributes.normal;
    const m = new THREE.Matrix4().multiplyMatrices(toModel, mesh.matrixWorld);
    const verts = [];
    for (let i = 0; i < pos.count; i++) {
      const p = new THREE.Vector3().fromBufferAttribute(pos, i).applyMatrix4(m);
      const q = nor ? new THREE.Vector3().fromBufferAttribute(nor, i).transformDirection(m) : new THREE.Vector3(0, 1, 0);
      verts.push({ p, q, local: new THREE.Vector3().fromBufferAttribute(pos, i) });
    }
    out.push({ mesh, verts });
  }
  return out;
}

// Strip parameter per vertex: the model's UV if one component runs along the strip top -> bottom (newer models),
// else the extent along model Z (top = toward the TV). Returns {source, ts: Float32Array per mesh}.
function stripParam(parts) {
  const all = parts.flatMap((x) => x.verts);
  let zmin = Infinity, zmax = -Infinity;
  for (const v of all) { zmin = Math.min(zmin, v.p.z); zmax = Math.max(zmax, v.p.z); }
  const span = Math.max(1e-6, zmax - zmin);
  const geo = all.map((v) => (v.p.z - zmin) / span);
  let source = "geometry";
  let pick = null;
  const uvs = parts.map((x) => x.mesh.geometry.attributes.uv);
  if (uvs.every(Boolean)) {
    const us = [], vs = [];
    parts.forEach((x, k) => { for (let i = 0; i < x.verts.length; i++) { us.push(uvs[k].getX(i)); vs.push(uvs[k].getY(i)); } });
    const ru = pearson(us, geo), rv = pearson(vs, geo);
    // the newer model's strip UV runs 0 (top) .. 1 (bottom); demand a near-perfect, full-range match
    const range = (a) => Math.max(...a) - Math.min(...a);
    if (ru > 0.9 && range(us) > 0.8) pick = us;
    else if (rv > 0.9 && range(vs) > 0.8) pick = vs;
    if (pick) source = "uv";
  }
  const t = pick ? pick.map((x) => Math.min(1, Math.max(0, x))) : geo;
  const ts = [];
  let i = 0;
  for (const x of parts) { ts.push(Float32Array.from(t.slice(i, i + x.verts.length))); i += x.verts.length; }
  return { source, ts, all, tAll: t };
}

// Pill / LED coordinates: (u, v) over the two longest extents of the mesh (mesh-local), plus k = short/long.
function pillParam(parts) {
  const res = [];
  for (const { verts } of parts) {
    const box = new THREE.Box3();
    for (const v of verts) box.expandByPoint(v.local);
    const size = box.getSize(new THREE.Vector3()), c = box.getCenter(new THREE.Vector3());
    const ax = ["x", "y", "z"].sort((a, b) => size[b] - size[a]);
    const la = ax[0], sa = ax[1], ha = Math.max(1e-6, size[la] / 2), hb = Math.max(1e-6, size[sa] / 2);
    const uv = new Float32Array(verts.length * 2);
    verts.forEach((v, i) => { uv[2 * i] = (v.local[la] - c[la]) / ha; uv[2 * i + 1] = (v.local[sa] - c[sa]) / hb; });
    res.push({ uv, k: Math.min(1, hb / ha) });
  }
  return res;
}

function shapeMaterial(mat, kind, k = 1, pill = PILL.led) {
  mat.defines = { ...(mat.defines || {}), DS_SHAPE: kind === "strip" ? 1 : 2 };
  mat.userData.dsK = { value: k };
  mat.userData.dsEdge = { value: new THREE.Vector2(pill.lo, pill.from) };
  mat.onBeforeCompile = (sh) => {
    sh.uniforms.dsK = mat.userData.dsK;
    sh.uniforms.dsEdge = mat.userData.dsEdge;
    sh.vertexShader = sh.vertexShader
      .replace("#include <common>", "#include <common>\nattribute vec2 dsShape;\nvarying vec2 vDsShape;")
      .replace("#include <begin_vertex>", "#include <begin_vertex>\nvDsShape = dsShape;");
    sh.fragmentShader = sh.fragmentShader
      .replace("#include <common>", `#include <common>
varying vec2 vDsShape;
uniform float dsK;
uniform vec2 dsEdge; // (brightness at the rim, distance where the fall-off starts)
float dsLum() {
#if DS_SHAPE == 1
  return 1.0 - ${(1 - STRIP_FADE.end).toFixed(3)} * smoothstep(${STRIP_FADE.from.toFixed(3)}, 1.0, vDsShape.x);
#else
  // capsule distance: 0 on the centre line, 1 at the rim -> a soft-edged pill
  float d = length(vec2(max(abs(vDsShape.x) - (1.0 - dsK), 0.0) / dsK, vDsShape.y));
  return mix(1.0, dsEdge.x, smoothstep(dsEdge.y, 1.05, d));
#endif
}`)
      .replace("#include <emissivemap_fragment>", "#include <emissivemap_fragment>\ntotalEmissiveRadiance *= dsLum();");
  };
  mat.customProgramCacheKey = () => `ds-shape-${kind}`;
  mat.needsUpdate = true;
}

// ------------------------------------------------------------------------------------------ glow field
// Instanced gaussian billboards, one draw call for every light. Per instance: position + facing normal (model
// space), linear colour (already × intensity), size (m). Depth-tested but pulled a few mm toward the camera: the
// glow spreads over the surfaces right around its light (the bleed) and is still hidden by anything really in front
// (the touchpad over the lightbar's lip leg, over the player LEDs). Faded by facing, so it vanishes edge-on.
const GLOW_VS = `
attribute vec3 iPos; attribute vec3 iNormal; attribute vec3 iColor; attribute float iSize; attribute float iPull;
varying vec2 vUv; varying vec3 vCol;
void main() {
  vec4 c = modelViewMatrix * vec4(iPos, 1.0);
  c.xyz += normalize(-c.xyz) * iPull;
  vec3 n = normalize(normalMatrix * iNormal);
  float facing = dot(iNormal, iNormal) > 0.0 ? smoothstep(0.2, 0.8, dot(n, normalize(-c.xyz))) : 1.0;
  vCol = iColor * facing;
  vUv = position.xy * 2.0;
  c.xy += position.xy * iSize;
  gl_Position = projectionMatrix * c;
  if (dot(vCol, vCol) < 1e-8) gl_Position = vec4(2.0, 2.0, 2.0, 1.0); // off: clipped, costs no fill
}`;
const GLOW_FS = `
varying vec2 vUv; varying vec3 vCol;
void main() {
  float r2 = dot(vUv, vUv);
  float a = exp(-r2 * 3.2) * (1.0 - smoothstep(0.7, 1.0, r2));
  gl_FragColor = vec4(vCol * a, 1.0);
  #include <colorspace_fragment>
  // alpha = the brightest channel: the transparent canvas must only ever hold valid premultiplied pixels (rgb <= a).
  // With a = 0 the compositor's 8-bit add overflows over a white page (blue wrapped to 0: yellow glows).
  gl_FragColor.a = max(gl_FragColor.r, max(gl_FragColor.g, gl_FragColor.b));
}`;

class GlowField {
  constructor(parent, capacity = 64) {
    const g = new THREE.InstancedBufferGeometry();
    const quad = new THREE.PlaneGeometry(1, 1);
    g.index = quad.index;
    g.setAttribute("position", quad.attributes.position);
    this.pos = new THREE.InstancedBufferAttribute(new Float32Array(capacity * 3), 3);
    this.nor = new THREE.InstancedBufferAttribute(new Float32Array(capacity * 3), 3);
    this.col = new THREE.InstancedBufferAttribute(new Float32Array(capacity * 3), 3);
    this.size = new THREE.InstancedBufferAttribute(new Float32Array(capacity), 1);
    this.pull = new THREE.InstancedBufferAttribute(new Float32Array(capacity), 1);
    this.col.setUsage(THREE.DynamicDrawUsage);
    g.setAttribute("iPos", this.pos); g.setAttribute("iNormal", this.nor);
    g.setAttribute("iColor", this.col); g.setAttribute("iSize", this.size); g.setAttribute("iPull", this.pull);
    g.instanceCount = 0;
    const m = new THREE.ShaderMaterial({
      vertexShader: GLOW_VS, fragmentShader: GLOW_FS, transparent: true, depthTest: true, depthWrite: false,
      blending: THREE.CustomBlending, blendEquation: THREE.AddEquation, blendSrc: THREE.OneFactor,
      blendDst: THREE.OneFactor, blendSrcAlpha: THREE.OneFactor, blendDstAlpha: THREE.OneFactor,
    });
    this.mesh = new THREE.Mesh(g, m);
    this.mesh.frustumCulled = false;
    this.mesh.renderOrder = 10;
    this.mesh.layers.set(FX_LAYER);
    parent.add(this.mesh);
    this.mesh.visible = false; // no billboards (v2 glow meshes replace them): no draw call at all
    this.n = 0;
    this.capacity = capacity;
  }
  add(p, q, size, pull = 0.0025) {
    if (this.n >= this.capacity) return -1;
    const i = this.n++;
    this.mesh.visible = true;
    this.pos.setXYZ(i, p.x, p.y, p.z);
    this.nor.setXYZ(i, q.x, q.y, q.z);
    this.size.setX(i, size);
    this.pull.setX(i, pull);
    this.mesh.geometry.instanceCount = this.n;
    this.pos.needsUpdate = this.nor.needsUpdate = this.size.needsUpdate = this.pull.needsUpdate = true;
    return i;
  }
  set(i, c, k) { this.col.setXYZ(i, c.r * k, c.g * k, c.b * k); this.dirty = true; }
  flush() { if (this.dirty) { this.col.needsUpdate = true; this.dirty = false; } }
}

// Greedy farthest-point sampling: n points spread evenly over any strip shape (an L-shaped lightbar too).
function spreadSamples(verts, n, tOf) {
  if (!verts.length) return [];
  const picks = [0];
  const dist = verts.map((v) => v.p.distanceToSquared(verts[0].p));
  while (picks.length < Math.min(n, verts.length)) {
    let best = 0;
    for (let i = 1; i < verts.length; i++) if (dist[i] > dist[best]) best = i;
    picks.push(best);
    for (let i = 0; i < verts.length; i++) dist[i] = Math.min(dist[i], verts[i].p.distanceToSquared(verts[best].p));
  }
  // each sample = mean of the vertices closest to its pick (a Voronoi cell): position, normal, strip parameter
  const acc = picks.map(() => ({ p: new THREE.Vector3(), q: new THREE.Vector3(), t: 0, c: 0 }));
  verts.forEach((v, i) => {
    let bj = 0, bd = Infinity;
    picks.forEach((pi, j) => { const d = v.p.distanceToSquared(verts[pi].p); if (d < bd) { bd = d; bj = j; } });
    const a = acc[bj]; a.p.add(v.p); a.q.add(v.q); a.t += tOf ? tOf(i) : 0; a.c++;
  });
  return acc.filter((a) => a.c).map((a) => ({ p: a.p.divideScalar(a.c), q: a.q.normalize(), t: a.t / a.c }));
}

function centroid(verts) {
  const p = new THREE.Vector3(), q = new THREE.Vector3();
  for (const v of verts) { p.add(v.p); q.add(v.q); }
  return { p: p.divideScalar(Math.max(1, verts.length)), q: q.normalize() };
}

// ------------------------------------------------------------------------------------------ one light
class Light {
  constructor(node, { strength, glows = [], tint = null, glowMesh = null, fadeS = FADE_S, perceptual = false, dimBase = 0 }) {
    this.node = node;
    this.mats = [];
    for (const m of meshes(node)) {
      m.userData.emissiveLight = true;
      if (!this.mats.includes(m.material)) this.mats.push(m.material);
    }
    this.strength = strength;
    // v5: a lit diffuser shows its light, not its pale plastic: the base colour fades by dimBase × the light's level
    // (else the studio light on the white pill washed the amber toward yellow-white)
    this.dimBase = dimBase;
    this.base = this.mats.map((m) => m.color.clone());
    this.cur = new THREE.Color(0, 0, 0);
    this.from = new THREE.Color(0, 0, 0);
    this.target = new THREE.Color(0, 0, 0);
    this.fade = 1;
    this.glows = glows; // [{field, i, k}]
    this.tint = tint; // {light, k}
    this.glowMesh = glowMesh;
    this.pulse = false;
    this.k = 1;
    this.fadeS = fadeS;
    this.perceptual = perceptual;
    this._c = new THREE.Color();
  }
  set(color /* linear THREE.Color, 0..1 */) {
    if (color.equals(this.target)) return;
    this.from.copy(this.cur);
    this.target.copy(color);
    this.fade = 0;
  }
  update(dt, t, themeK, reduced) {
    let moving = false;
    if (this.fade < 1) {
      this.fade = reduced ? 1 : Math.min(1, this.fade + dt / this.fadeS);
      const e = ease(this.fade);
      if (this.perceptual) { // lerp sqrt(linear) (~ perceived brightness), square back
        const f = this.from, g = this.target, m = (a, b) => { const x = Math.sqrt(a) + (Math.sqrt(b) - Math.sqrt(a)) * e; return x * x; };
        this.cur.setRGB(m(f.r, g.r), m(f.g, g.g), m(f.b, g.b));
      } else this.cur.copy(this.from).lerp(this.target, e);
      moving = true;
    }
    const k = this.pulse ? 0.12 + 0.88 * (0.5 - 0.5 * Math.cos((2 * Math.PI * t) / MUTE_PULSE_S)) : 1;
    if (moving || this.pulse || k !== this.k || this._themeK !== themeK) this.apply(k, themeK);
    return moving;
  }
  apply(k = this.k, themeK = this._themeK ?? 1) {
    this.k = k;
    this._themeK = themeK;
    const c = this._c.copy(this.cur).multiplyScalar(k);
    const level = Math.min(1, Math.max(c.r, c.g, c.b));
    this.mats.forEach((m, i) => {
      m.emissive.copy(this.cur).multiplyScalar(k);
      m.emissiveIntensity = this.strength;
      if (this.dimBase) m.color.copy(this.base[i]).multiplyScalar(1 - this.dimBase * level);
    });
    for (const g of this.glows) g.field.set(g.i, c, g.k * themeK);
    if (this.tint) {
      this.tint.light.color.copy(c);
      const lum = Math.max(c.r, c.g, c.b);
      if (lum > 0) this.tint.light.color.multiplyScalar(1 / lum);
      this.tint.light.intensity = this.tint.k * lum * (themeK < 1 ? 0.6 : 1);
    }
    if (this.glowMesh) this.glowMesh.set(c, Math.min(1, themeK));
  }
}

const srgb = (r, g, b) => new THREE.Color().setRGB(r / 255, g / 255, b / 255, THREE.SRGBColorSpace);

// v2 `<light>_glow` meshes (PROJECT_NOTES §32.4): conformal halo shells with the falloff baked into COLOR_0 (linear
// intensity; the lightbar's also carries its along-the-strip fade). Rendered additively, One/One, depthWrite off,
// depthTest on, no tone mapping: colour = the light's live colour × COLOR_0 × gain. Alpha = the brightest channel,
// so the transparent canvas only ever holds valid premultiplied pixels (see GLOW_FS).
const GLOW_MESH_VS = `
attribute vec3 color;
uniform float uCorner;
varying vec3 vI; varying float vFacing;
void main() {
  vec4 mv = modelViewMatrix * vec4(position, 1.0);
  vec3 n = normalize(normalMatrix * normal);
  vFacing = abs(dot(n, normalize(-mv.xyz)));
  vI = color;
  // lightbar halo: along the TOP edge (u < u_corner) the strip sits under the touchpad's lip; its touchpad-side half
  // (v < 0.5) would lie on the pad's face as blue specks. Keep the outer half (the spill onto the top edge).
  if (uCorner > 0.0) vI *= mix(1.0, 0.15, (1.0 - smoothstep(uCorner - 0.1, uCorner, uv.x)) * (1.0 - smoothstep(0.35, 0.6, uv.y)));
  gl_Position = projectionMatrix * mv;
}`;
const GLOW_MESH_FS = `
uniform vec3 uColor; uniform float uGain;
varying vec3 vI; varying float vFacing;
void main() {
  // a little less where the shell is seen edge-on: the halo stays a soft spill, never a bright outline
  vec3 c = uColor * vI * uGain * mix(0.45, 1.0, smoothstep(0.05, 0.55, vFacing));
  gl_FragColor = vec4(c, 1.0);
  #include <colorspace_fragment>
  gl_FragColor.a = max(gl_FragColor.r, max(gl_FragColor.g, gl_FragColor.b));
}`;

// v6 lightbar halo (§32.11): no baked COLOR_0. Per fragment from the halo's own UVs (u along = the strip's u,
// v across: the strip lies at v ~0.25-0.5, 0 = touchpad-side edge, 1 = outer edge): a soft plateau over the strip,
// gaussian tails (short on the outer side: the halo never reaches Create/Options), exactly 0 at the halo's border,
// times the SAME dsFade(u) as the strip. The vertices are pulled ~0.3 mm toward the camera: where the conformal
// shell dipped under the surface, the depth test cut hard, triangle-shaped holes in it (the "squares").
const LB_GLOW_VS = `
uniform float uCorner; uniform float uPull;
varying vec2 vUv2; varying float vFacing; varying float vCornerK;
void main() {
  vec4 mv = modelViewMatrix * vec4(position, 1.0);
  vec3 n = normalize(normalMatrix * normal);
  vFacing = abs(dot(n, normalize(-mv.xyz)));
  vUv2 = uv;
  vCornerK = uCorner > 0.0 ? 1.0 - smoothstep(uCorner - 0.1, uCorner, uv.x) : 0.0;
  mv.xyz += normalize(-mv.xyz) * uPull;
  gl_Position = projectionMatrix * mv;
}`;
const LB_GLOW_FS = `
uniform vec3 uColor; uniform float uGain; uniform vec4 uAcross;
varying vec2 vUv2; varying float vFacing; varying float vCornerK;
${DS_FADE_GLSL}
void main() {
  float v = vUv2.y;
  // uAcross: x = strip's touchpad-side edge (v), y = its outer edge, z = sigma inside, w = sigma outside (in v)
  float din = max(0.0, uAcross.x - v) / uAcross.z, dout = max(0.0, v - uAcross.y) / uAcross.w;
  float a = exp(-din * din) * exp(-dout * dout);
  a *= smoothstep(0.0, 0.08, v) * (1.0 - smoothstep(0.72, 0.9, v));      // 0 at the halo's border, never a cut
  // along the TOP edge the touchpad-side half would lie on the pad's face as specks (v4 box a): keep the outer spill
  a *= mix(1.0, 0.15, vCornerK * (1.0 - smoothstep(0.35, 0.6, v)));
  float k = a * dsFade(vUv2.x) * mix(0.45, 1.0, smoothstep(0.05, 0.55, vFacing));
  if (k < 1.0 / 2048.0) discard;
  vec3 c = uColor * k * uGain;
  gl_FragColor = vec4(c, 1.0);
  #include <colorspace_fragment>
  gl_FragColor.a = max(gl_FragColor.r, max(gl_FragColor.g, gl_FragColor.b));
}`;
export const LB_HALO = { across: [0.26, 0.5, 0.11, 0.075], pullMm: 0.3 };

function glowMeshFor(model, name, gain = 1, uCorner = 0, fade = null) {
  const node = model.getObjectByName(`${name}_glow`);
  if (!node) return null;
  let hasColor = false;
  node.traverse((o) => { if (o.isMesh && o.geometry.attributes.color) hasColor = true; });
  if (!hasColor) return null; // not a v2 glow helper (no baked falloff): keep the billboards
  let analytic = false;
  if (fade) node.traverse((o) => { if (o.isMesh && o.geometry.attributes.uv) analytic = true; });
  const uniforms = { uColor: { value: new THREE.Color(0, 0, 0) }, uGain: { value: gain }, uCorner: { value: uCorner } };
  if (analytic) Object.assign(uniforms, { uDsFade: { value: new THREE.Vector4(...fade) }, uPull: { value: LB_HALO.pullMm / 1000 },
                                          uAcross: { value: new THREE.Vector4(...LB_HALO.across) } });
  const mat = new THREE.ShaderMaterial({
    uniforms,
    vertexShader: analytic ? LB_GLOW_VS : GLOW_MESH_VS, fragmentShader: analytic ? LB_GLOW_FS : GLOW_MESH_FS,
    transparent: true, depthTest: true,
    depthWrite: false, side: THREE.DoubleSide, toneMapped: false,
    blending: THREE.CustomBlending, blendEquation: THREE.AddEquation, blendSrc: THREE.OneFactor,
    blendDst: THREE.OneFactor, blendSrcAlpha: THREE.OneFactor, blendDstAlpha: THREE.OneFactor,
  });
  node.traverse((o) => {
    o.userData.glowMesh = true; // not a part: highlight/colourways leave it alone
    if (o.isMesh) { o.material = mat; o.renderOrder = 9; o.layers.set(FX_LAYER); }
  });
  node.layers.set(FX_LAYER);
  node.visible = false;
  return {
    node, material: mat, gain,
    set(c, k) { // c: linear colour (already × pulse), k: theme factor
      mat.uniforms.uColor.value.copy(c).multiplyScalar(k);
      node.visible = Math.max(c.r, c.g, c.b) * k > 0.002;
    },
  };
}

export class Lights {
  constructor(model) {
    this.model = model;
    this.list = [];
    this.lightbar = [];
    this.players = [];
    this.mute = null;
    this.themeK = 1;
    this.reduced = false;
    this.field = new GlowField(model, 96);
    this.tints = new THREE.Group();
    model.add(this.tints);
    this.info = { stripParam: [], glowMeshes: [] };
    const extraOf = (node) => {
      let e = {};
      for (const m of meshes(node)) e = { ...e, ...(m.material.userData || {}) };
      return e;
    };
    const tintLight = (p, q, lift, distance) => {
      const l = new THREE.PointLight(0xffffff, 0, distance, 2);
      l.position.copy(p).addScaledVector(q, lift);
      this.tints.add(l);
      return l;
    };

    // ---- lightbar: two L-shaped strips (a side leg beside the touchpad + a leg under its trigger-edge lip)
    for (const name of ["lightbar_left", "lightbar_right"]) {
      const node = model.getObjectByName(name);
      if (!node) continue;
      const mat = meshes(node)[0]?.material;
      // the diffuser itself is a pale neutral (the GLB ships it tinted blue): the colour comes from the emissive
      if (mat) { mat.color.setRGB(0.62, 0.64, 0.68, THREE.SRGBColorSpace); mat.roughness = 0.35; }
      const strength = extraOf(node).emissive_strength ?? mat?.emissiveIntensity ?? 3;
      const parts = lightVerts(node, model);
      const sp = stripParam(parts);
      // v2 models bake the fade into the lightbar's emissiveTexture (sampled along the strip's u): use it as is.
      // Older models get the same fade in the shader, from the strip parameter.
      const baked = parts.every((x) => !!x.mesh.material.emissiveMap);
      if (!baked) {
        parts.forEach((x, k) => {
          const g = x.mesh.geometry;
          g.setAttribute("dsShape", new THREE.BufferAttribute(new Float32Array(Array.from(sp.ts[k]).flatMap((t) => [t, 0])), 2));
        });
        for (const m of new Set(parts.map((x) => x.mesh.material))) shapeMaterial(m, "strip");
      }
      this.info.stripParam.push(`${name}:${baked ? "emissiveMap" : sp.source}`);
      const uv = node.userData?.uv || {};
      const uCorner = Number.isFinite(uv.u_corner) ? uv.u_corner : model.userData?.lights?.lightbar_u_corner ?? 0;
      const fadeP = lightbarFadeParams(node);
      if (baked) for (const m of new Set(parts.map((x) => x.mesh.material))) fadeStripMaterial(m, fadeP);
      const gm = glowMeshFor(model, name, GLOW_GAIN.lightbar, uCorner, baked ? fadeP : null);
      const glows = [];
      if (!gm) {
        for (const s of spreadSamples(sp.all, 20, (i) => sp.tAll[i])) {
          // the leg under the touchpad's trigger-edge lip (facing the TV) is mostly hidden behind the lip: its glow
          // spots would float over the touchpad from the trigger edge, so it gets none (its emission + tint stay)
          if (s.q.z < -0.6) continue;
          const lum = stripLum(s.t);
          glows.push({ field: this.field, i: this.field.add(s.p.clone().addScaledVector(s.q, 0.0012), s.q, 0.0088, PULL.lightbar), k: 0.13 * lum });
        }
      } else this.info.glowMeshes.push(gm.node.name);
      // the tint light sits over the upper part of the side leg (the brightest stretch), a few mm out
      const upper = sp.all.filter((_, i) => sp.tAll[i] > 0.12 && sp.tAll[i] < 0.45);
      const c = centroid(upper.length ? upper : sp.all);
      // older models: a small tint light for the bleed. With a v2 glow mesh the halo IS the bleed, and a point light
      // only added a specular speck on the glossy touchpad + a light term in every PBR fragment of the controller
      const tint = gm ? null : { light: tintLight(c.p, c.q, 0.004, 0.034), k: 0.02 };
      // v5: the peak channel at ~1 (LIGHT_STRENGTH); models without a halo mesh keep their own strength (billboards)
      const l = new Light(node, { strength: gm ? LIGHT_STRENGTH.lightbar : Math.max(1, strength), glows, tint, glowMesh: gm });
      this.lightbar.push(l);
      this.list.push(l);
    }

    // ---- player LEDs: soft white dashes under the touchpad lip that merge into a band when several are lit
    const rowVerts = [];
    for (let i = 0; i < 5; i++) {
      const node = model.getObjectByName(`player_led_${i}`);
      if (!node) continue;
      const e = extraOf(node);
      const on = e.emissive_on ? new THREE.Color(...e.emissive_on) : new THREE.Color(1, 1, 1);
      const parts = lightVerts(node, model);
      const pp = pillParam(parts);
      parts.forEach((x, k) => x.mesh.geometry.setAttribute("dsShape", new THREE.BufferAttribute(pp[k].uv, 2)));
      for (const x of parts) shapeMaterial(x.mesh.material, "pill", pp[0].k);
      const all = parts.flatMap((x) => x.verts);
      rowVerts.push(...all);
      const c = centroid(all);
      const gm = glowMeshFor(model, `player_led_${i}`, GLOW_GAIN.led);
      const glows = gm ? [] : [
        { field: this.field, i: this.field.add(c.p.clone().addScaledVector(c.q, 0.0006), c.q, 0.0034, PULL.led), k: 0.15 },
        { field: this.field, i: this.field.add(c.p.clone().addScaledVector(c.q, 0.0010), c.q, 0.0085, PULL.led), k: 0.032 },
      ];
      if (gm) this.info.glowMeshes.push(gm.node.name);
      const l = new Light(node, { strength: gm ? LIGHT_STRENGTH.led : e.emissive_strength ?? 3, glows, glowMesh: gm,
                                  fadeS: LED_FADE_S, perceptual: true });
      l.onColor = on;
      this.players.push(l);
      this.list.push(l);
    }
    if (rowVerts.length && this.players.some((l) => !l.glowMesh)) {
      const c = centroid(rowVerts);
      this.playerTint = tintLight(c.p, c.q, 0.003, 0.026);
    }

    // ---- mute LED: an evenly lit amber pill, a faint halo, no blooms (v5)
    const mnode = model.getObjectByName("mute_led");
    if (mnode) {
      const e = extraOf(mnode);
      const gmProbe = model.getObjectByName("mute_led_glow");
      const on = gmProbe ? new THREE.Color(...MUTE_ON)
        : e.emissive_on ? new THREE.Color(...e.emissive_on) : new THREE.Color(1, 0.42, 0.08);
      const parts = lightVerts(mnode, model);
      const pp = pillParam(parts);
      parts.forEach((x, k) => x.mesh.geometry.setAttribute("dsShape", new THREE.BufferAttribute(pp[k].uv, 2)));
      for (const x of parts) shapeMaterial(x.mesh.material, "pill", pp[0].k, PILL.mute);
      const all = parts.flatMap((x) => x.verts);
      const c = centroid(all);
      const gm = glowMeshFor(model, "mute_led", GLOW_GAIN.mute);
      const glows = [];
      if (!gm) {
        // v1 models (no halo mesh): billboards along the pill's centre line (samples at its corners would give the
        // halo a bumpy outline). v5: a model with a halo mesh gets no blooms (the real pill has almost no halo)
        let far = all[0].p;
        for (const v of all) if (v.p.distanceToSquared(c.p) > far.distanceToSquared(c.p)) far = v.p;
        const along = far.clone().sub(c.p), half = along.length() * 0.85;
        along.normalize();
        const kp = 0.11, kw = 0.06;
        for (const k of [-0.55, 0, 0.55]) {
          const p = c.p.clone().addScaledVector(along, k * half).addScaledVector(c.q, 0.0008);
          glows.push({ field: this.field, i: this.field.add(p, c.q, 0.0062, PULL.mute), k: kp });
        }
        glows.push({ field: this.field, i: this.field.add(c.p.clone().addScaledVector(c.q, 0.0012), c.q, 0.015, PULL.mute), k: kw });
      }
      if (gm) this.info.glowMeshes.push(gm.node.name);
      const tint = gm ? null : { light: tintLight(c.p, c.q, 0.003, 0.015), k: 0.006 };
      this.mute = new Light(mnode, { strength: gm ? LIGHT_STRENGTH.mute : e.emissive_strength ?? 3, glows, tint, glowMesh: gm,
                                     dimBase: gm ? 0.9 : 0 });
      this.mute.onColor = on;
      this.list.push(this.mute);
    }
    this._c = new THREE.Color();
    for (const l of this.list) l.apply(1, this.themeK);
    this.field.flush();
    this.info.tintLights = this.tints.children.length; // 0 with a v2 model (glow meshes do the bleed)
  }

  input(p) {
    const live = p.live !== false;
    const lb = live && Array.isArray(p.lightbar) ? p.lightbar : [0, 0, 0];
    const c = srgb(lb[0] | 0, lb[1] | 0, lb[2] | 0);
    for (const l of this.lightbar) l.set(c);
    const mask = live ? (p.player_leds | 0) : 0;
    this.players.forEach((l, i) => l.set(this._c.copy(l.onColor).multiplyScalar((mask >> i) & 1)));
    if (this.mute) {
      const mode = live ? (p.mute_led | 0) : 0;
      this.mute.pulse = mode === 2;
      this.mute.set(this._c.copy(this.mute.onColor).multiplyScalar(mode ? 1 : 0));
    }
  }

  setTheme(mode) { this.themeK = mode === "light" ? 0.25 : 1; for (const l of this.list) l.apply(l.k, this.themeK); this.field.flush(); }

  // returns [fast, slow]: fast = a colour is cross-fading; slow = a pulse is running (ambient rate is plenty)
  update(dt, t) {
    let fast = false, slow = false;
    for (const l of this.list) {
      if (l.update(dt, t, this.themeK, this.reduced)) fast = true;
      if (l.pulse) slow = true;
    }
    if (this.playerTint) { // one white light for the row: brightness follows how many LEDs are lit (and their fade)
      let s = 0;
      for (const l of this.players) s += l.cur.r * l.k;
      this.playerTint.intensity = PLAYER_TINT * Math.min(3, s) * (this.themeK < 1 ? 0.6 : 1);
    }
    this.field.flush();
    return [fast, slow];
  }
}

// ------------------------------------------------------------------------------------------ touch points
export class TouchDots {
  constructor(model, touchpadMesh) {
    this.dots = [];
    for (let i = 0; i < 2; i++) {
      const node = model.getObjectByName(`touch_point_${i}`);
      if (!node) continue;
      const map = node.userData.map || {};
      const halo = fxSprite(glowTexture(), 0xdfe8ff, 0.009);
      const core = fxSprite(glowTexture(), 0xffffff, 0.0032);
      node.add(halo, core);
      this.dots.push({ node, map, halo, core, a: 0, target: 0, rest: node.position.clone(), grid: null });
    }
    if (this.dots.length && touchpadMesh) this._buildGrid(touchpadMesh);
  }

  // Height of the pad surface in touchpad space, raycast once at load (the exact method from the contract).
  _buildGrid(pad) {
    const d0 = this.dots[0], map = d0.map, parent = d0.node.parent;
    const xs = map.x_mm || [-31.5, 31.5], zs = map.z_mm || [2.4, 35.8];
    const NX = 17, NZ = 9, grid = new Float32Array(NX * NZ);
    pad.updateWorldMatrix(true, true);
    parent.updateWorldMatrix(true, false);
    const ray = new THREE.Raycaster(), o = new THREE.Vector3(), dir = new THREE.Vector3(0, -1, 0);
    const targets = []; pad.traverse((m) => { if (m.isMesh) targets.push(m); });
    for (let iz = 0; iz < NZ; iz++) {
      for (let ix = 0; ix < NX; ix++) {
        const lx = (xs[0] + ((xs[1] - xs[0]) * ix) / (NX - 1)) / 1000;
        const lz = (zs[0] + ((zs[1] - zs[0]) * iz) / (NZ - 1)) / 1000;
        o.set(lx, 0.05, lz).applyMatrix4(parent.matrixWorld);
        o.y += 0.05;
        ray.set(o, dir);
        const hit = ray.intersectObjects(targets, false)[0];
        grid[iz * NX + ix] = hit ? parent.worldToLocal(hit.point.clone()).y : d0.rest.y;
      }
    }
    this.grid = { NX, NZ, grid, xs, zs };
  }

  _height(lx, lz, fallback) {
    const g = this.grid;
    if (!g) return fallback;
    const fx = Math.min(g.NX - 1.001, Math.max(0, ((lx * 1000 - g.xs[0]) / (g.xs[1] - g.xs[0])) * (g.NX - 1)));
    const fz = Math.min(g.NZ - 1.001, Math.max(0, ((lz * 1000 - g.zs[0]) / (g.zs[1] - g.zs[0])) * (g.NZ - 1)));
    const ix = Math.floor(fx), iz = Math.floor(fz), tx = fx - ix, tz = fz - iz, G = g.grid, W = g.NX;
    const a = G[iz * W + ix] * (1 - tx) + G[iz * W + ix + 1] * tx;
    const b = G[(iz + 1) * W + ix] * (1 - tx) + G[(iz + 1) * W + ix + 1] * tx;
    return a * (1 - tz) + b * tz;
  }

  input(p) {
    const touch = p.live !== false && Array.isArray(p.touch) ? p.touch : [];
    this.dots.forEach((d, i) => {
      const t = touch[i];
      d.target = t && t.active ? 1 : 0;
      if (t && t.active) {
        const xs = d.map.x_mm || [-31.5, 31.5], zs = d.map.z_mm || [2.4, 35.8];
        const lx = (xs[0] + ((xs[1] - xs[0]) * Math.min(1919, Math.max(0, t.x))) / 1919) / 1000;
        const lz = (zs[0] + ((zs[1] - zs[0]) * Math.min(1079, Math.max(0, t.y))) / 1079) / 1000;
        d.node.position.set(lx, this._height(lx, lz, d.rest.y) + 0.0004, lz);
      }
    });
  }

  setTheme(mode) {
    for (const d of this.dots) {
      const light = mode === "light";
      for (const s of [d.halo, d.core]) {
        if (light) { s.material.blending = THREE.NormalBlending; s.material.needsUpdate = true; } else additive(s.material);
      }
      d.halo.material.color.set(light ? 0x2f6bff : 0xdfe8ff);
      d.core.material.color.set(light ? 0x1f4fd8 : 0xffffff);
    }
  }

  update(dt) {
    let moving = false;
    for (const d of this.dots) {
      if (d.a === d.target) continue;
      moving = true;
      const step = dt / 0.12;
      d.a = d.target > d.a ? Math.min(1, d.a + step) : Math.max(0, d.a - step);
      d.halo.material.opacity = 0.55 * d.a;
      d.core.material.opacity = 0.95 * d.a;
      d.halo.visible = d.core.visible = d.a > 0;
    }
    return moving;
  }
}

// ------------------------------------------------------------------------------------------ haptic ripples + shake
// rumble.left/right (0-255): faint rings expanding from actuator_left/right (inside the grips, drawn through the shell
// like an x-ray) and a sub-millimetre grip shake. The two motors differ: the left one is the big low-frequency
// motor (a slower, larger wobble), the right one the small high-frequency motor (a fine, faster buzz). The shake is
// a tiny roll pivoting about the OTHER grip, so the rumbling grip moves the most.
export class Ripples {
  constructor(model, group) {
    this.src = [];
    for (const name of ["actuator_left", "actuator_right"]) {
      const node = model.getObjectByName(name);
      if (!node) continue;
      const pool = [];
      for (let i = 0; i < 4; i++) {
        const s = fxSprite(ringTexture(), 0x5b86ff, 0.02);
        s.material.depthTest = false;
        s.visible = false;
        group.add(s);
        pool.push({ s, age: 1, amp: 0 });
      }
      this.src.push({ node, pool, amp: 0, timer: 0, side: name.endsWith("left") ? -1 : 1 });
    }
    this.buzz = new THREE.Vector3();
    this.roll = 0; // radians about the model's Z axis
    this.pivot = new THREE.Vector3();
    this.enabled = true;
    this.reduced = false;
    this._w = new THREE.Vector3();
  }
  input(p) {
    const r = p.live !== false && p.rumble ? p.rumble : { left: 0, right: 0 };
    for (const s of this.src) s.amp = Math.min(1, ((s.side < 0 ? r.left : r.right) | 0) / 255);
  }
  update(dt, t) {
    let moving = false, roll = 0, buzz = 0;
    for (const s of this.src) {
      const on = this.enabled && s.amp > 0.01;
      if (on) {
        moving = true;
        // left (big motor): ~11 Hz wobble; right (small motor): an aliased fast buzz, smaller
        const w = s.side < 0 ? Math.sin(t * 2 * Math.PI * 11) * 0.8 + Math.sin(t * 97) * 0.2
                             : Math.sin(t * 331) * 0.6 + Math.sin(t * 257 + 1) * 0.4;
        const a = s.side < 0 ? 0.0028 : 0.0016; // rad at full rumble (≈ 0.16° / 0.09°)
        roll += -s.side * a * s.amp * w; // positive roll lifts the left grip (+X right, roll about +Z)
        buzz = Math.max(buzz, s.amp * (s.side < 0 ? 1 : 0.6));
        s.timer -= dt;
        if (s.timer <= 0) {
          s.timer = s.side < 0 ? 0.3 : 0.22;
          const free = s.pool.find((x) => x.age >= 1);
          if (free) { free.age = 0; free.amp = s.amp; }
        }
      }
      s.node.getWorldPosition(this._w);
      for (const x of s.pool) {
        if (x.age >= 1) { x.s.visible = false; continue; }
        moving = true;
        x.age = Math.min(1, x.age + dt / 0.75);
        x.s.visible = true;
        x.s.position.copy(this._w);
        x.s.scale.setScalar(0.012 + 0.05 * x.age);
        x.s.material.opacity = 0.3 * x.amp * (1 - x.age) * (1 - x.age);
      }
    }
    if (this.reduced) { roll = 0; buzz = 0; }
    // pivot about the quieter grip
    const l = this.src.find((s) => s.side < 0), r = this.src.find((s) => s.side > 0);
    const left = l ? l.amp : 0, right = r ? r.amp : 0;
    const piv = left >= right ? r : l;
    if (piv) this.pivot.copy(piv.node.position); else this.pivot.set(0, 0, 0);
    this.roll = roll;
    const a = 0.00006 * buzz;
    this.buzz.set(Math.sin(t * 311) * a, Math.sin(t * 263 + 1) * a, Math.sin(t * 287 + 2) * a);
    return moving;
  }
}
