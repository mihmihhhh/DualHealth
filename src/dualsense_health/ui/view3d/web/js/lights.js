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
// Colour changes cross-fade over FADE_S; the mute pulse is a slow sine. A payload with light_anim (a light profile
// evaluated per frame in Python, lights/profiles.py, §32.18) is applied AS-IS: no cross-fade, so a blink stays a
// blink and a breathe follows the profile's own curve; the frame rate is then the sender's (static = 0 fps). Levels (v5, §32.9): LIGHT_STRENGTH / GLOW_GAIN.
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
export const LIGHT_STRENGTH = { lightbar: 1.25, led: 0.5, mute: 0.72 };
// v2 glow meshes: colour × COLOR_0 × gain: the soft tint the light leaves on the slot and the touchpad edge.
// v4: lightbar 0.9, led 0.75, mute 1.25 (+ two billboard blooms 0.085 / 0.06, now removed).
export const GLOW_GAIN = { lightbar: 0.4, led: 0.24, mute: 0.05 };
// player LEDs: a soft shoulder on the baked falloff, i*(1+s)/(1+s*i): the peak stays at the gain, the tails are (1+s) x
// stronger (a lower, softer core and a wider spread, like light diffusing along the touchpad's translucent lip)
const LED_GLOW_SOFT = 4.0;
// the LED part's own emission peaks at this share of its strength: the glow carries the light, the part never shows as a spot
const LED_CORE_PEAK = 0.12;
// v6 (§32.11): ONE analytic fade along the lightbar, shared by the strip's emission and its halo, evaluated per
// fragment. Perceptual: p = 1 on the side leg, smoothstep down to 0 at the strip's end (zero slope at both ends: no
// visible start or stop), and the emission scales with p^2.2 (linear light), so the tone-mapped strip reads as one
// long ambient gradient instead of ending on a 15 % floor (v5: sRGB ~42 % at the very end = the owner's "cut").
// The top-edge onset keeps the v4 box-a shape (dark until top_dark_mm before the corner, full top_full_mm before).
// v7 (§32.12, owner: "a longer line of light"): on the real photos (16/18-12/11) the strip is at >= 85 % of its
// plateau over 0.82-0.97 of the visible strip (corner -> bottom end) and dies out at the very end. So the side leg
// stays at full brightness to tailFrom = 0.85 of its length and the smoothstep tail spans the last 15 % (~3.8 mm):
// 85 % at 0.88, half at 0.91, 0 exactly at the strip's end (v6: the tail spanned the whole leg, half at ~0.4).
// v8 (§32.13, owner: "a harsh cut"): the emission reaches 0 BEFORE the end (tailEnd 0.98 of the strip's u, ~1.1 mm
// short of it) so the last millimetre is the bare slot and the halo carries the light past the end; full to ~0.86 of
// the leg (u 0.938), >= 80 % at 0.88, half-way at ~0.91 (v7's ~92 % line of light kept).
export const LIGHTBAR_FADE = { gamma: 1.6, tailFrom: 0.9, tailEnd: 0.98, topDarkMm: 9.0, topFullMm: 1.5 };
export function lightbarFadeParams(node) {
  const uv = node?.userData?.uv || {}, fd = node?.userData?.fade || {};
  const uc = Number.isFinite(uv.u_corner) ? uv.u_corner : Number.isFinite(fd.u_corner) ? fd.u_corner : 0.562;
  const L = Number.isFinite(uv.length_mm) ? uv.length_mm : 57.5;
  const F = LIGHTBAR_FADE;
  return [uc - (fd.top_dark_mm ?? F.topDarkMm) / L, uc - (fd.top_full_mm ?? F.topFullMm) / L,
          uc + F.tailFrom * (F.tailEnd - uc), F.tailEnd];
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
// the strip: its emissiveMap (the v2-v5 baked fade) only provides the UV varying; the fade is dsFade(u). Where it
// is lit, the diffuser's pale plastic gives way to its light (x (1 - 0.85 x fade x level)): the strip reads as
// saturated light all along the fade instead of turning grey once the light drops under the plastic's own shade.
const _stripMats = new WeakMap(); // material -> hook (a clone copies userData, never onBeforeCompile)
export const STRIP_DIM = 0.85;
function fadeStripMaterial(mat, params) {
  if (!mat || _stripMats.get(mat) === mat.onBeforeCompile) return false;
  const u = { value: new THREE.Vector4(...params) };
  const hook = (sh) => {
    sh.uniforms.uDsFade = u;
    sh.uniforms.uDsSlot = SLOT_U.uDsSlot;
    sh.uniforms.uDsSlotRM = SLOT_U.uDsSlotRM;
    sh.uniforms.uDsSlotEnd = SLOT_U.uDsSlotEnd;
    sh.fragmentShader = sh.fragmentShader.replace("#include <common>", `#include <common>\n${DS_FADE_GLSL}${DS_SLOT_GLSL}`)
      .replace("#include <color_fragment>", `#include <color_fragment>
  float dsEndK = 0.0;
#ifdef USE_EMISSIVEMAP
  dsEndK = dsSlotEnd(vEmissiveMapUv.x);
#endif
  diffuseColor.rgb = mix(diffuseColor.rgb, mix(uDsSlot.rgb, uDsSlotEnd.rgb * vDsEnd.rgb, dsEndK), uDsSlot.w); // v8: unlit, the strip IS the slot (SlotLink)
#ifdef USE_EMISSIVEMAP
  diffuseColor.rgb *= 1.0 - ${STRIP_DIM.toFixed(2)} * dsFade(vEmissiveMapUv.x) * clamp(max(emissive.r, max(emissive.g, emissive.b)), 0.0, 1.0);
#endif`)
      .replace("#include <emissivemap_fragment>",
               "#ifdef USE_EMISSIVEMAP\n  totalEmissiveRadiance *= dsFade(vEmissiveMapUv.x);\n#endif")
      .replace("#include <roughnessmap_fragment>",
               "#include <roughnessmap_fragment>\n  roughnessFactor = mix(roughnessFactor, mix(uDsSlotRM.x, uDsSlotEnd.w * vDsEnd.w, dsEndK), uDsSlot.w);")
      .replace("#include <metalnessmap_fragment>",
               "#include <metalnessmap_fragment>\n  metalnessFactor = mix(metalnessFactor, uDsSlotRM.y, uDsSlot.w);")
      .replace("#include <aomap_fragment>", `#include <aomap_fragment>
  reflectedLight.indirectDiffuse *= mix(1.0, uDsSlotRM.z, uDsSlot.w);
  reflectedLight.indirectSpecular *= mix(1.0, uDsSlotRM.z, uDsSlot.w);`);
    sh.vertexShader = sh.vertexShader
      .replace("#include <common>", "#include <common>\nattribute vec4 dsEnd;\nvarying vec4 vDsEnd;")
      .replace("#include <begin_vertex>", "#include <begin_vertex>\n  vDsEnd = dsEnd;");
  };
  mat.onBeforeCompile = hook;
  mat.customProgramCacheKey = () => "dsFade8g";
  mat.userData.dsFade = u;
  _stripMats.set(mat, hook);
  mat.needsUpdate = true;
  return true;
}
// v8 (§32.13): the slot's response at the strip's lower end (base_core_1011 texels within 1.5 mm of its last 10 %:
// sRGB #32333E, roughness 0.47, metal 0, normal map flat to 0.3 deg). white.json's lightbar_diffuser = the same.
export const SLOT_TONE = { color: "#32333E", roughness: 0.47, metalness: 0 };
// the strip's normals follow the slot BAND it was cut from (§32.13, s16e). Probe (work/s16c/p_nb.js): along the leg
// (u < 0.7) no slot vertex lies within 20 deg of the strip's normal (its sides are the slot floor, a wall and the
// shell: other faces); the band exists only past the strip's end, where the seam's slot normals differ from the
// strip's own by 2-8 deg. So: (1) SEAM = strip verts within SLOT_NRM.seam of a slot vertex whose normal is within
// SLOT_NRM.cos (15 deg) of the strip's own; their mean rotation own -> slot is applied along the WHOLE leg, ramped
// smoothly over u legFrom..legTo (a ~3 deg turn over ~50 mm: no visible bend); (2) the band itself turns 10-17 deg
// away from the strip's end plane in its first 3 mm and its boundary verts are smoothed with the floor (p_band.js): a
// lighter patch 0.7-3 mm past the end (35 vs 23/255, studio macro; not texture, not FX: p_tex2.js, NOFX pass).
// Ramping the strip's end normals toward that zone made it darker (e4), so the end keeps the exact residual and the
// MATERIAL ramps instead (SlotLink end texels = the band's boundary row, SLOT_NRM.zone; uDsSlotEnd over SLOT_END_U).
// (v8a used every slot vertex, s16c cos 0.8 = 37 deg: both let the floor/walls tilt the end by up to 34 deg and the
// end read darker than the band past it, owner: "a harsh cut".)
export const SLOT_NRM = { k: 6, full: 1.0e-3, reach: 3.5e-3, soft: 5e-5, zone: 1.0e-3, seam: 0.3e-3, legFrom: 0.0, legTo: 0.9, cosSeam: 0.866, cos: 0.966 };
export const SLOT_TEX_MM = [0.4, 3.0];
export function matchSlot(model, node) {
  const core = model.getObjectByName("body_core_black");
  if (!core) return null;
  const strips = meshes(node).filter((m) => !/glow/i.test(m.name) && !m.userData.glowMesh && m.geometry.attributes.normal);
  const src = [];
  core.traverse((o) => { if (o.isMesh && o.material && o.material.name === "base_core_1011") src.push(o); });
  if (!strips.length || !src.length) return null;
  model.updateMatrixWorld(true);
  const box = new THREE.Box3();
  for (const m of strips) box.expandByObject(m);
  box.expandByScalar(SLOT_NRM.reach + 1e-3);
  const P = [], N = [], UV = [];
  const v = new THREE.Vector3(), n = new THREE.Vector3(), nw = new THREE.Vector3();
  for (const o of src) {
    const g = o.geometry, pos = g.attributes.position, nor = g.attributes.normal, uv = g.attributes.uv;
    if (!nor) continue;
    const nm = new THREE.Matrix3().getNormalMatrix(o.matrixWorld);
    for (let i = 0; i < pos.count; i++) {
      v.fromBufferAttribute(pos, i).applyMatrix4(o.matrixWorld);
      if (!box.containsPoint(v)) continue;
      P.push(v.x, v.y, v.z);
      n.fromBufferAttribute(nor, i).applyMatrix3(nm).normalize();
      N.push(n.x, n.y, n.z);
      UV.push(uv ? uv.getX(i) : NaN, uv ? uv.getY(i) : NaN);
    }
  }
  const nc = P.length / 3;
  let matched = 0, total = 0, seamN = 0, legDeg = 0; const ends = [];
  const texUv = [], zoneUv = []; // band texels for the strip's unlit tone: leg (SLOT_TEX_MM) and end (zone)
  const best = new Float64Array(SLOT_NRM.k), bi = new Int32Array(SLOT_NRM.k);
  const knn = (p, nrm) => { // k nearest same-surface slot verts (world)
    best.fill(Infinity); bi.fill(-1);
    for (let j = 0; j < nc; j++) {
      const dx = P[3 * j] - p.x, dy = P[3 * j + 1] - p.y, dz = P[3 * j + 2] - p.z, d = dx * dx + dy * dy + dz * dz;
      // a slot vertex ON the strip's vertex (<= 0.05 mm) is the band's own boundary split normal: up to 16 deg off the
      // strip's (Blender smoothed it with the floor), and the band shades with it, so the end must take it (30 deg cap)
      const cmin = d <= 2.5e-9 ? SLOT_NRM.cosSeam : SLOT_NRM.cos;
      if (N[3 * j] * nrm.x + N[3 * j + 1] * nrm.y + N[3 * j + 2] * nrm.z < cmin) continue;
      if (d >= best[SLOT_NRM.k - 1]) continue;
      let k = SLOT_NRM.k - 1;
      while (k > 0 && best[k - 1] > d) { best[k] = best[k - 1]; bi[k] = bi[k - 1]; k--; }
      best[k] = d; bi[k] = j;
    }
    if (bi[0] < 0) return null;
    const t = new THREE.Vector3();
    for (let k = 0; k < SLOT_NRM.k && bi[k] >= 0; k++) {
      const w = 1 / (best[k] + SLOT_NRM.soft * SLOT_NRM.soft);
      t.x += w * N[3 * bi[k]]; t.y += w * N[3 * bi[k] + 1]; t.z += w * N[3 * bi[k] + 2];
    }
    return { t: t.normalize(), d0: Math.sqrt(best[0]) };
  };
  for (const m of strips) {
    const g = m.geometry, pos = g.attributes.position, nor = g.attributes.normal, uv = g.attributes.uv;
    const nmS = new THREE.Matrix3().getNormalMatrix(m.matrixWorld);
    const toLocal = new THREE.Matrix3().getNormalMatrix(new THREE.Matrix4().copy(m.matrixWorld).invert());
    const W = [], NW = [], hits = [], seamP = [], seamNr = new THREE.Vector3();
    // (1) the seam's mean rotation (world), from the strip's own normals to the band's
    const dq = new THREE.Vector4(); const q = new THREE.Quaternion();
    for (let i = 0; i < pos.count; i++) {
      W.push(new THREE.Vector3().fromBufferAttribute(pos, i).applyMatrix4(m.matrixWorld));
      NW.push(new THREE.Vector3().fromBufferAttribute(nor, i).applyMatrix3(nmS).normalize());
      const h = knn(W[i], NW[i]); hits.push(h);
      if (h && h.d0 < SLOT_NRM.seam) {
        q.setFromUnitVectors(NW[i], h.t); // (w >= 0: every turn < 180 deg, so the sum is a fair mean)
        dq.x += q.x; dq.y += q.y; dq.z += q.z; dq.w += q.w; seamN++; seamP.push(W[i]); seamNr.add(h.t);
      }
    }
    // the band's texels for SlotLink: same-surface slot verts SLOT_NRM.texMm (0.4-3 mm) past the seam. The seam's own
    // row is a lighter, rougher edge line (sRGB 62 / rough G 153 vs the band's ~48 / ~117, p_tex.js): averaging it in
    // made the strip rougher (0.536 vs ~0.46) and it lost the band's sheen (macro: L 10.8 vs 13.9).
    seamNr.normalize();
    const zone = zoneUv; // texels of the band's boundary row (<= SLOT_NRM.zone past the seam): the strip's END tone
    for (let j = 0; j < nc && seamP.length; j++) {
      if (N[3 * j] * seamNr.x + N[3 * j + 1] * seamNr.y + N[3 * j + 2] * seamNr.z < SLOT_NRM.cosSeam) continue;
      v.set(P[3 * j], P[3 * j + 1], P[3 * j + 2]);
      let d = Infinity; for (const e of seamP) d = Math.min(d, e.distanceTo(v));
      if (d <= SLOT_NRM.zone) zone.push(UV[2 * j], UV[2 * j + 1]);
      if (d >= SLOT_TEX_MM[0] * 1e-3 && d <= SLOT_TEX_MM[1] * 1e-3) texUv.push(UV[2 * j], UV[2 * j + 1]);
    }
    const Q = new THREE.Quaternion(dq.x, dq.y, dq.z, dq.w || 1).normalize();
    legDeg = THREE.MathUtils.radToDeg(2 * Math.acos(Math.min(1, Math.abs(Q.w))));
    const out = new Float32Array(nor.array.length), I = new THREE.Quaternion();
    for (let i = 0; i < pos.count; i++) {
      total++;
      const u = uv ? uv.getX(i) : 1;
      nw.copy(NW[i]).applyQuaternion(I.clone().slerp(Q, _ss(SLOT_NRM.legFrom, SLOT_NRM.legTo, u)));
      // (2) the exact residual at the end (same-surface slot verts; a coincident one is the band's boundary normal)
      const h = hits[i];
      const a = h ? 1 - _ss(SLOT_NRM.full, SLOT_NRM.reach, h.d0) : 0;
      if (a > 0) { nw.lerp(h.t, a).normalize(); matched++; }
      n.copy(nw).applyMatrix3(toLocal).normalize();
      out[3 * i] = n.x; out[3 * i + 1] = n.y; out[3 * i + 2] = n.z;
    }
    g.setAttribute("normal", new THREE.BufferAttribute(out, 3));
    if (g.attributes.tangent) g.deleteAttribute("tangent");
    if (uv) { const e = endTexels(W, NW, uv, src); if (e) { g.userData.dsEnd = e; ends.push(g); } }
    if (!g.attributes.dsEnd) g.setAttribute("dsEnd", new THREE.BufferAttribute(new Float32Array(4 * pos.count).fill(1), 4));
  }
  return { matched, verts: total, slotVerts: nc, texUv, texUvEnd: zoneUv, core: src[0], seam: seamN, legDeg: +legDeg.toFixed(2), ends };
}
// v8 (§32.13): the strip's UNLIT response follows the slot's LIVE material (any colourway, any texture): base colour
// = the core's colour x the mean of its own texels under the strip's seam (sRGB -> linear), roughness / metalness =
// factor x the ORM texels (G / B), AO = the core's aoMap there. Uniforms, read in the strip's shader (fadeStripMaterial),
// so the colourway's own ease of the strip's colour (lightbar_diffuser) can never fight it. The texel means are cached
// per texture; SLOT_TONE (session 16's read of the same texels) is the fallback when a texture can't be read.
// v8 (s16g): the band past the end is NOT one tone. The core's texture has a lighter, rougher region there (albedo
// sRGB 62 / rough G 153 vs the band proper 47 / 115, p_texpath.js), 0.5-4 mm long on the centre line and absent
// 0.6 mm to one side: the "lighter patch" (diag.py: without textures the band is uniform, 181 vs 185; no light,
// env, AO or clearcoat toggle moves it). So the strip's END samples the core's texels just past it, PER LATERAL
// position (END_TEX: rays at END_TEX.mm past the end, END_TEX.n lanes across the strip), into a per-vertex
// attribute dsEnd (linear albedo, roughness texel; x the core's live colour / roughness in uDsSlotEnd), ramped in over
// SLOT_END_U: a gradient along the last stretch, continuous with whatever the band shows at the end.
export const SLOT_END_U = [0.95, 1.0]; // u over which the strip's tone ramps from the band (leg) to the texels past its end
export const END_TEX = { mm: [0.6, 1.2, 1.8], n: 9, uMin: 0.85 };
function endTexels(W, NW, uv, src) {
  const nb = 80, acc = Array.from({ length: nb }, () => [new THREE.Vector3(), new THREE.Vector3(), 0]);
  for (let i = 0; i < W.length; i++) { const a = acc[Math.min(nb - 1, Math.floor(uv.getX(i) * nb))]; a[0].add(W[i]); a[1].add(NW[i]); a[2]++; }
  const pts = acc.filter((a) => a[2]).map((a) => ({ p: a[0].divideScalar(a[2]), n: a[1].normalize() }));
  if (pts.length < 8) return null;
  const E = pts[pts.length - 1], d = E.p.clone().sub(pts[pts.length - 6].p).normalize();
  const side = d.clone().cross(E.n).normalize();
  let lo = Infinity, hi = -Infinity; const lat = new Float32Array(W.length).fill(NaN);
  for (let i = 0; i < W.length; i++) if (uv.getX(i) >= END_TEX.uMin) { lat[i] = W[i].clone().sub(E.p).dot(side); lo = Math.min(lo, lat[i]); hi = Math.max(hi, lat[i]); }
  if (!(hi > lo)) return null;
  const ray = new THREE.Raycaster(), lanes = [];
  for (let k = 0; k < END_TEX.n; k++) { const l = lo + ((k + 0.5) / END_TEX.n) * (hi - lo), uvs = [];
    for (const mm of END_TEX.mm) { const q = E.p.clone().addScaledVector(d, mm * 1e-3).addScaledVector(side, l);
      ray.set(q.addScaledVector(E.n, 2e-3), E.n.clone().negate()); ray.near = 0; ray.far = 5e-3;
      const h = ray.intersectObjects(src, false)[0]; if (h && h.uv) uvs.push(h.uv.x, h.uv.y); }
    lanes.push(uvs); }
  const idx = new Int16Array(W.length).fill(-1);
  for (let i = 0; i < W.length; i++) if (Number.isFinite(lat[i])) idx[i] = Math.min(END_TEX.n - 1, Math.max(0, Math.floor(((lat[i] - lo) / (hi - lo)) * END_TEX.n)));
  return { idx, lanes, hits: lanes.reduce((s, x) => s + x.length / 2, 0) };
}
const _texData = new Map(); // texture uuid -> { w, h, px } | null
function texelsAt(tex, uvs) { // mean raw texel (0..1) over a uv list, or null
  if (!_texData.has(tex.uuid)) { let r = null; try { const img = tex.image, w = img && (img.width || img.naturalWidth), h = img && (img.height || img.naturalHeight);
    if (w && h) { const cv = document.createElement("canvas"); cv.width = w; cv.height = h; const cx = cv.getContext("2d", { willReadFrequently: true }); cx.drawImage(img, 0, 0); r = { w, h, px: cx.getImageData(0, 0, w, h).data }; } } catch (e) { r = null; }
    _texData.set(tex.uuid, r); }
  const D = _texData.get(tex.uuid); if (!D || !uvs.length) return null;
  const acc = [0, 0, 0]; let nn = 0; const q = new THREE.Vector2();
  for (let i = 0; i < uvs.length; i += 2) { q.set(uvs[i], uvs[i + 1]); tex.transformUv(q);
    const x = Math.min(D.w - 1, Math.max(0, Math.floor(q.x * D.w))), y = Math.min(D.h - 1, Math.max(0, Math.floor(q.y * D.h))); // (transformUv applies flipY)
    const o = 4 * (y * D.w + x); acc[0] += D.px[o]; acc[1] += D.px[o + 1]; acc[2] += D.px[o + 2]; nn++; }
  return nn ? acc.map((c) => c / nn / 255) : null;
}
const DS_SLOT_GLSL = `
uniform vec4 uDsSlot;   // rgb: the slot's linear albedo, w: 1 = follow the slot
uniform vec3 uDsSlotRM; // roughness, metalness, AO
uniform vec4 uDsSlotEnd;   // the strip's end: the core's live colour (rgb) / roughness (w) factors, x vDsEnd texels
varying vec4 vDsEnd;       // per vertex: linear albedo + roughness texel of the band just past the end (endTexels)
float dsSlotEnd(float u) { return smoothstep(${SLOT_END_U[0].toFixed(3)}, ${SLOT_END_U[1].toFixed(3)}, u); }
`;
const SLOT_U = { uDsSlot: { value: new THREE.Vector4(0, 0, 0, 0) }, uDsSlotRM: { value: new THREE.Vector3(1, 0, 1) },
                 uDsSlotEnd: { value: new THREE.Vector4(0, 0, 0, 1) } };
const _texMeans = new Map(); // texture uuid + uv set -> [r, g, b] in 0..1 (raw texel values) | null
function texelMean(tex, uvs, key) {
  const id = `${tex.uuid}|${key}`;
  if (_texMeans.has(id)) return _texMeans.get(id);
  let res = null;
  try {
    const img = tex.image, w = img && (img.width || img.naturalWidth), h = img && (img.height || img.naturalHeight);
    if (w && h && uvs.length) {
      const cv = document.createElement("canvas"); cv.width = w; cv.height = h;
      const cx = cv.getContext("2d", { willReadFrequently: true });
      cx.drawImage(img, 0, 0);
      const px = cx.getImageData(0, 0, w, h).data, acc = [0, 0, 0];
      let nn = 0;
      for (let i = 0; i < uvs.length; i += 2) {
        if (!Number.isFinite(uvs[i])) continue;
        const uv = new THREE.Vector2(uvs[i], uvs[i + 1]);
        tex.transformUv(uv); // wrap/repeat + flipY exactly as the GPU samples it
        const x = Math.min(w - 1, Math.max(0, Math.floor(uv.x * w)));
        const y = Math.min(h - 1, Math.max(0, Math.floor((tex.flipY ? 1 - uv.y : uv.y) * h)));
        const o = 4 * (y * w + x);
        acc[0] += px[o]; acc[1] += px[o + 1]; acc[2] += px[o + 2]; nn++;
      }
      if (nn) res = acc.map((c) => c / nn / 255);
    }
  } catch (e) { res = null; }
  _texMeans.set(id, res);
  return res;
}
const _toLin = (c) => (c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4));
const _toSrgb = (c) => (c <= 0.0031308 ? 12.92 * c : 1.055 * Math.pow(c, 1 / 2.4) - 0.055);
export class SlotLink {
  constructor(core, texUv) { this.core = core; this.uvs = texUv; this.uvsEnd = []; this.ends = []; this.key = `${texUv.length}`; this.info = {}; }
  update() {
    const m = this.core && this.core.material;
    if (!m || !m.isMeshStandardMaterial) return; // (a debug/ID pass may swap in a basic material: keep the last values)
    const U = SLOT_U.uDsSlot.value, RM = SLOT_U.uDsSlotRM.value;
    let alb = m.map ? texelMean(m.map, this.uvs, this.key) : [1, 1, 1];
    if (m.map && !alb) { const c = new THREE.Color().setStyle(SLOT_TONE.color, THREE.SRGBColorSpace); alb = null; U.set(c.r * m.color.r, c.g * m.color.g, c.b * m.color.b, 1); }
    else {
      const lin = m.map && m.map.colorSpace === THREE.SRGBColorSpace ? alb.map(_toLin) : alb;
      U.set(m.color.r * lin[0], m.color.g * lin[1], m.color.b * lin[2], 1);
    }
    const rmap = m.roughnessMap ? texelMean(m.roughnessMap, this.uvs, this.key) : null;
    const mmap = m.metalnessMap ? texelMean(m.metalnessMap, this.uvs, this.key) : null;
    const ao = m.aoMap ? texelMean(m.aoMap, this.uvs, this.key) : null;
    RM.set(m.roughness * (m.roughnessMap ? (rmap ? rmap[1] : SLOT_TONE.roughness) : 1),
           m.metalness * (m.metalnessMap ? (mmap ? mmap[2] : SLOT_TONE.metalness) : 1),
           ao ? 1 + (m.aoMapIntensity ?? 1) * (ao[0] - 1) : 1);
    // the strip's END: the band's boundary row (lighter, rougher than the band: sRGB ~55 / rough G ~136, p_tex2.js)
    const E = SLOT_U.uDsSlotEnd.value, ke = `${this.uvsEnd.length}e`;
    const ae = m.map && this.uvsEnd.length ? texelMean(m.map, this.uvsEnd, ke) : null;
    const re = m.roughnessMap && this.uvsEnd.length ? texelMean(m.roughnessMap, this.uvsEnd, ke) : null;
    // uDsSlotEnd = the core's live colour / roughness FACTORS; the texels are per vertex (dsEnd, endTexels)
    const srgb = m.map && m.map.colorSpace === THREE.SRGBColorSpace;
    const fb = [...(ae ? (srgb ? ae.map(_toLin) : ae) : (m.map ? [U.x / (m.color.r || 1), U.y / (m.color.g || 1), U.z / (m.color.b || 1)] : [1, 1, 1])),
                m.roughnessMap ? (re ? re[1] : RM.x / (m.roughness || 1)) : 1];
    E.set(m.color.r, m.color.g, m.color.b, m.roughness);
    const lanesOut = [];
    for (const g of this.ends) {
      const e = g.userData.dsEnd, at = g.attributes.dsEnd; if (!e || !at) continue;
      const L = e.lanes.map((uvs) => { const a = m.map ? texelsAt(m.map, uvs) : [1, 1, 1], r = m.roughnessMap ? texelsAt(m.roughnessMap, uvs) : [1, 1, 1];
        return a && r ? [...(m.map && srgb ? a.map(_toLin) : a), r[1]] : fb; });
      lanesOut.push(L.map((x) => Math.round(255 * (m.map && srgb ? _toSrgb(x[0]) : x[0]))).join("/"));
      for (let i = 0; i < at.count; i++) { const v = e.idx[i] >= 0 ? L[e.idx[i]] : fb; at.setXYZW(i, v[0], v[1], v[2], v[3]); }
      at.needsUpdate = true;
    }
    const ec = [fb[0] * E.x, fb[1] * E.y, fb[2] * E.z, fb[3] * E.w];
    this.info = { albedo: U.toArray().slice(0, 3).map((x) => +x.toFixed(4)), rough: +RM.x.toFixed(3),
                  endAlbedo: ec.slice(0, 3).map((x) => +x.toFixed(4)), endRough: +ec[3].toFixed(3), endLanes: lanesOut,
                  metal: +RM.y.toFixed(3), ao: +RM.z.toFixed(3), texels: this.uvs.length / 2,
                  read: !!(alb || !m.map), clearcoat: m.clearcoat ?? 0 };
  }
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
// player-LED brightness levels (payload player_brightness 0 low / 1 medium / 2 high): linear emission scale.
// Our estimate of the controller's three settings; NOT measured on a real controller yet (§32.18).
export const LED_LEVELS = [0.18, 0.45, 1.0];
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

function shapeMaterial(mat, kind, k = 1, pill = PILL.led, addOnly = kind === "led") {
  mat.defines = { ...(mat.defines || {}), DS_SHAPE: kind === "strip" ? 1 : kind === "led" ? 3 : 2 };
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
#elif DS_SHAPE == 3
  // soft LED: a smooth bump that reaches 0 (with a flat slope) at the rim, so the part has no edge to see
  float d = min(1.0, length(vDsShape));
  float s = 1.0 - smoothstep(0.0, 1.0, d);
  return ${LED_CORE_PEAK.toFixed(2)} * s * s * (3.0 - 2.0 * s);
#else
  // capsule distance: 0 on the centre line, 1 at the rim -> a soft-edged pill
  float d = length(vec2(max(abs(vDsShape.x) - (1.0 - dsK), 0.0) / dsK, vDsShape.y));
  return mix(1.0, dsEdge.x, smoothstep(dsEdge.y, 1.05, d));
#endif
}`)
      .replace("#include <emissivemap_fragment>", "#include <emissivemap_fragment>\ntotalEmissiveRadiance *= dsLum();");
    if (addOnly) { // an additive light only: the plastic itself never draws (see softLed)
      sh.fragmentShader = sh.fragmentShader
        .replace("#include <opaque_fragment>", "gl_FragColor = vec4(totalEmissiveRadiance, 1.0);")
        .replace("#include <dithering_fragment>", "#include <dithering_fragment>\ngl_FragColor.a = max(gl_FragColor.r, max(gl_FragColor.g, gl_FragColor.b));");
    }
  };
  mat.customProgramCacheKey = () => `ds-shape-${kind}${addOnly ? "-add" : ""}`;
  mat.needsUpdate = true;
}

// A player LED / the mute LED is not an object you can see: the real one is a light behind the touchpad's translucent lip. So its mesh
// draws ONLY light (additive, no plastic, no specular, no shadow) and not at all while it is off: an off LED can never
// show as a grey dash or rectangle, whatever the surface or the studio light, and a lit one has no edge (DS_SHAPE 3).
function softLed(mat) {
  mat.transparent = true;
  mat.depthWrite = false;
  mat.toneMapped = false;
  mat.blending = THREE.CustomBlending;
  mat.blendEquation = THREE.AddEquation;
  mat.blendSrc = THREE.OneFactor; mat.blendDst = THREE.OneFactor;
  mat.blendSrcAlpha = THREE.OneFactor; mat.blendDstAlpha = THREE.OneFactor;
  mat.polygonOffset = true; mat.polygonOffsetFactor = -2; mat.polygonOffsetUnits = -2;
  mat.userData.softLed = true;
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
  constructor(node, { strength, glows = [], tint = null, glowMesh = null, fadeS = FADE_S, perceptual = false, dimBase = 0, themeFloor = 0 }) {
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
    this.themeFloor = themeFloor; // the share of a glow mesh a light theme keeps at least (the LEDs sit in a dark slot)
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
  set(color /* linear THREE.Color, 0..1 */, instant = false) {
    if (instant) { // animation stream: this frame IS the light (any fade still running is dropped)
      if (color.equals(this.target) && this.fade >= 1) return;
      this.cur.copy(color); this.from.copy(color); this.target.copy(color);
      this.fade = 1; this.dirty = true;
      return;
    }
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
    if (moving || this.dirty || this.pulse || k !== this.k || this._themeK !== themeK) this.apply(k, themeK);
    this.dirty = false;
    return moving;
  }
  apply(k = this.k, themeK = this._themeK ?? 1) {
    this.k = k;
    this._themeK = themeK;
    const c = this._c.copy(this.cur).multiplyScalar(k);
    const level = Math.min(1, Math.max(c.r, c.g, c.b));
    this.mats.forEach((m, i) => {
      if (m.userData.softLed) m.visible = level > 0.002; // an off LED draws nothing at all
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
    if (this.glowMesh) this.glowMesh.set(c, Math.min(1, Math.max(themeK, this.themeFloor)));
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
uniform vec3 uColor; uniform float uGain; uniform float uSoft;
varying vec3 vI; varying float vFacing;
void main() {
  // a little less where the shell is seen edge-on: the halo stays a soft spill, never a bright outline
  vec3 soft = (1.0 + uSoft) / (1.0 + uSoft * vI); // 1 where uSoft = 0 (every light but the player LEDs)
  vec3 c = uColor * vI * soft * uGain * mix(0.45, 1.0, smoothstep(0.05, 0.55, vFacing));
  gl_FragColor = vec4(c, 1.0);
  #include <colorspace_fragment>
  gl_FragColor.a = max(gl_FragColor.r, max(gl_FragColor.g, gl_FragColor.b));
}`;

// v6 lightbar halo (§32.11): the light the strips leave on the REAL surfaces around them. v2-v5 drew it on
// `lightbar_*_glow`, a floating shell (32 x 15 quads, 1.2 mm steps, 0.25 mm off the surface) with the falloff in
// COLOR_0: Gouraud blocks, and every quad that dipped under a convex surface or hung over a gap was depth-clipped
// along its triangle edges: the owner's "small squares", and a hard end.
// Now: the triangles of the slot's own surfaces (core, touchpad, shells; never a button) that lie within reach of a
// lit stretch of strip are drawn a second time, on top of themselves (same vertices, depth-tested, a hair of
// polygon offset), by one small additive shader. Per fragment, each strip is a LINE LIGHT along its centreline (a
// polyline from the strip's own UVs: v5 and v6 models alike): per segment a gaussian across (a plateau over the
// strip's half width) times the exact integral of a gaussian along it (erf) - a sum of smooth terms, so no seam at
// the corner, no blocks, no cut where the patch ends (the light is < 0.1/255 there). Each segment carries the SAME
// fade as the strip's emission (dsFade), so strip and halo fade out together. Computed in linear light, written
// like the v5 glows (One/One, alpha = brightest channel; GLOW_GAIN.lightbar keeps its v5 meaning). The base
// materials are never touched (colourways, ink and the highlight keep theirs), and only the fragments near the
// strips pay for it.
// shape: plateau half width, gaussian sigma across, sigma along (mm); awayFloor: share kept by surfaces turned away
export const LB_HALO = { points: 33, halfWidthMm: 0.9, sigmaMm: 1.0, alongSigmaMm: 1.6, reachMm: 4.0, awayFloor: 0.2,
                         gainK: 1.0 };
const LB_HALO_RECEIVERS = /^(body_core_black|body_shell_white|back_shell|touchpad)$/;
const LB_HALO_VS = `
varying vec3 vW; varying vec3 vN;
void main() {
  vec4 wp = modelMatrix * vec4(position, 1.0);
  vW = wp.xyz;
  vN = normalize(mat3(modelMatrix) * normal);
  gl_Position = projectionMatrix * viewMatrix * wp;
}`;
const LB_HALO_FS = `
#define DS_LB_N ${LB_HALO.points}
uniform vec4 dsLbPts[${2 * LB_HALO.points}];   // world xyz + the strip's fade at that point (dsFade, linear)
uniform vec3 dsLbCol[2];                         // live colour x gain per strip (0 = off: skipped)
uniform vec4 dsLbShape;                          // halfWidth, 1/sigma across, 1/sigma along, away floor (metres)
varying vec3 vW; varying vec3 vN;
float dsErf(float x) { // Abramowitz-Stegun 7.1.27 (|err| < 5e-4), odd
  float a = abs(x);
  float t = 1.0 + a * (0.278393 + a * (0.230389 + a * (0.000972 + a * 0.078108)));
  float r = 1.0 - 1.0 / (t * t * t * t);
  return x < 0.0 ? -r : r;
}
void main() {
  vec3 n = normalize(vN) * (gl_FrontFacing ? 1.0 : -1.0);
  vec3 sum = vec3(0.0);
  for (int s = 0; s < 2; s++) {
    if (dsLbCol[s].r + dsLbCol[s].g + dsLbCol[s].b <= 0.0) continue;
    float acc = 0.0;
    for (int i = 0; i < DS_LB_N - 1; i++) {
      vec4 a = dsLbPts[s * DS_LB_N + i], b = dsLbPts[s * DS_LB_N + i + 1];
      float f = 0.5 * (a.w + b.w);
      if (f <= 1e-4) continue;
      vec3 ab = b.xyz - a.xyz;
      float L = max(length(ab), 1e-6);
      if (length(vW - 0.5 * (a.xyz + b.xyz)) > 0.5 * L + ${(LB_HALO.reachMm / 1000).toFixed(5)}) continue; // out of reach
      vec3 dir = ab / L;
      float t = dot(vW - a.xyz, dir);
      vec3 p = a.xyz + dir * clamp(t, 0.0, L);
      float dp = length(vW - (a.xyz + dir * t));
      float x = max(0.0, dp - dsLbShape.x) * dsLbShape.y;
      float across = exp(-x * x);
      // along: the share of a unit gaussian (sigma along) that falls on this segment, seen from here
      float along = 0.5 * (dsErf((L - t) * dsLbShape.z) - dsErf(-t * dsLbShape.z));
      // surfaces turned away from the strip (the far side of a wall, the underside of the lip) keep the floor;
      // within the strip's half width every surface gets it all (no direction there)
      vec3 toS = p - vW;
      float dl = length(toS);
      float face = dot(n, toS / max(dl, 1e-7));
      float k = mix(1.0, mix(dsLbShape.w, 1.0, smoothstep(-0.6, 0.5, face)), smoothstep(0.0, dsLbShape.x * 1.5, dl));
      acc += f * across * along * k;
    }
    sum += dsLbCol[s] * acc;
  }
  gl_FragColor = vec4(sum, 1.0);
  #include <colorspace_fragment>
  gl_FragColor.a = max(gl_FragColor.r, max(gl_FragColor.g, gl_FragColor.b));
}`;
// centreline of a strip in its node's local space: vertices across the middle of the strip (v 0.25-0.75) binned by u,
// resampled to n points evenly in u and lightly smoothed (the halo's sigma smooths the rest)
export function stripCentreline(node, n = LB_HALO.points, nb = 48) {
  const acc = Array.from({ length: nb }, () => ({ p: new THREE.Vector3(), u: 0, c: 0 }));
  node.updateWorldMatrix(true, true);
  const inv = new THREE.Matrix4().copy(node.matrixWorld).invert(), m = new THREE.Matrix4(), v = new THREE.Vector3();
  node.traverse((o) => {
    if (!o.isMesh || !o.geometry.attributes.uv) return;
    m.multiplyMatrices(inv, o.matrixWorld);
    const P = o.geometry.attributes.position, U = o.geometry.attributes.uv;
    for (let i = 0; i < P.count; i++) {
      const u = U.getX(i), vv = U.getY(i);
      if (vv < 0.25 || vv > 0.75 || u < 0 || u > 1) continue;
      const k = Math.min(nb - 1, Math.floor(u * nb));
      acc[k].p.add(v.fromBufferAttribute(P, i).applyMatrix4(m)); acc[k].u += u; acc[k].c++;
    }
  });
  const bins = acc.filter((a) => a.c).map((a) => ({ p: a.p.divideScalar(a.c), u: a.u / a.c }));
  if (bins.length < 3) return null;
  const out = [];
  for (let i = 0; i < n; i++) {
    const u = bins[0].u + (bins[bins.length - 1].u - bins[0].u) * (i / (n - 1));
    let j = 0;
    while (j < bins.length - 2 && bins[j + 1].u < u) j++;
    const a = bins[j], b = bins[j + 1], t = Math.min(1, Math.max(0, (u - a.u) / Math.max(1e-6, b.u - a.u)));
    out.push({ p: a.p.clone().lerp(b.p, t), u });
  }
  for (let pass = 0; pass < 2; pass++) {
    const q = out.map((x) => x.p.clone());
    for (let i = 1; i < n - 1; i++) out[i].p.copy(q[i - 1]).add(q[i + 1]).addScaledVector(q[i], 2).multiplyScalar(0.25);
  }
  return out;
}
const _segDist = (() => { // distance point -> segment (world)
  const ab = new THREE.Vector3(), ap = new THREE.Vector3();
  return (p, a, b) => {
    ab.subVectors(b, a); ap.subVectors(p, a);
    const t = Math.min(1, Math.max(0, ap.dot(ab) / Math.max(1e-12, ab.lengthSq())));
    return ap.addScaledVector(ab, -t).length();
  };
})();
export class LightbarHalo {
  constructor(model, gain) {
    this.model = model;
    this.gain = gain;
    this.sides = [];
    this.patches = [];
    this.info = { receivers: 0, tris: 0, points: LB_HALO.points };
    const S = LB_HALO;
    this.uniforms = {
      dsLbPts: { value: Array.from({ length: 2 * S.points }, () => new THREE.Vector4()) },
      dsLbCol: { value: [new THREE.Color(0, 0, 0), new THREE.Color(0, 0, 0)] },
      dsLbShape: { value: new THREE.Vector4(S.halfWidthMm / 1000, 1000 / S.sigmaMm, 1000 / S.alongSigmaMm, S.awayFloor) },
    };
    const mk = (side) => new THREE.ShaderMaterial({
      name: "lightbar_halo", uniforms: this.uniforms, vertexShader: LB_HALO_VS, fragmentShader: LB_HALO_FS, side,
      transparent: true, depthTest: true, depthWrite: false, depthFunc: THREE.LessEqualDepth, toneMapped: false,
      polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -4,
      blending: THREE.CustomBlending, blendEquation: THREE.AddEquation, blendSrc: THREE.OneFactor,
      blendDst: THREE.OneFactor, blendSrcAlpha: THREE.OneFactor, blendDstAlpha: THREE.OneFactor,
    });
    this.material = { [THREE.FrontSide]: mk(THREE.FrontSide), [THREE.DoubleSide]: mk(THREE.DoubleSide), [THREE.BackSide]: mk(THREE.BackSide) };
  }
  // one strip (slot 0 = left, 1 = right); returns the per-light handle Light drives like a glow mesh
  add(node, fadeP) {
    const slot = /right/.test(node.name) ? 1 : 0;
    const line = stripCentreline(node);
    if (!line) return null;
    const side = { node, slot, line, fadeP, fades: line.map((x) => lightbarFade(x.u, fadeP)), world: line.map(() => new THREE.Vector3()) };
    side.meshes = [];
    node.traverse((o) => { if (o.isMesh) side.meshes.push(o); });
    this.sides.push(side);
    this._place(side);
    const halo = this;
    return {
      node, gain: this.gain, slot, line,
      set(c, k) {
        halo.uniforms.dsLbCol.value[slot].copy(c).multiplyScalar(k * halo.gain * LB_HALO.gainK);
        halo._visible();
      },
    };
  }
  _place(side) {
    const base = side.slot * LB_HALO.points;
    side.node.updateWorldMatrix(true, false);
    side.line.forEach((x, i) => {
      const w = side.world[i].copy(x.p).applyMatrix4(side.node.matrixWorld);
      this.uniforms.dsLbPts.value[base + i].set(w.x, w.y, w.z, side.fades[i]);
    });
    side.matrix = side.node.matrixWorld.clone();
  }
  // after the strips: the receiver triangles within reach of a lit segment become the halo's patches
  build() {
    const t0 = performance.now(), segs = [];
    for (const s of this.sides) {
      for (let i = 0; i < s.world.length - 1; i++) if (0.5 * (s.fades[i] + s.fades[i + 1]) > 1e-4) segs.push([s.world[i], s.world[i + 1]]);
    }
    if (!segs.length) return;
    const reach = LB_HALO.reachMm / 1000;
    const box = new THREE.Box3();
    for (const [a, b] of segs) box.expandByPoint(a).expandByPoint(b);
    box.expandByScalar(reach + 0.01);
    const recv = [];
    this.model.traverse((o) => {
      if (!o.isMesh || o.userData.glowMesh || o.userData.lbHalo) return;
      const m = o.material;
      if (!m || Array.isArray(m) || m.transparent || m.blending !== THREE.NormalBlending) return;
      for (let p = o; p && p !== this.model.parent; p = p.parent) if (LB_HALO_RECEIVERS.test(p.name || "")) { recv.push(o); break; }
    });
    const pw = [new THREE.Vector3(), new THREE.Vector3(), new THREE.Vector3()], q = new THREE.Vector3();
    const near = (p, lim) => {
      if (!box.containsPoint(p)) return false;
      for (const [a, b] of segs) if (_segDist(p, a, b) <= lim) return true;
      return false;
    };
    for (const o of recv) {
      o.updateWorldMatrix(true, false);
      const g = o.geometry, P = g.attributes.position, N = g.attributes.normal, I = g.index;
      if (!N) continue;
      const nt = (I ? I.count : P.count) / 3, keep = [];
      for (let t = 0; t < nt; t++) {
        const ids = [0, 1, 2].map((k) => (I ? I.getX(3 * t + k) : 3 * t + k));
        ids.forEach((id, k) => pw[k].fromBufferAttribute(P, id).applyMatrix4(o.matrixWorld));
        const e = Math.max(pw[0].distanceTo(pw[1]), pw[1].distanceTo(pw[2]), pw[2].distanceTo(pw[0]));
        const lim = reach + 0.5 * e; // a big triangle can pass within reach between its vertices
        if (near(pw[0], lim) || near(pw[1], lim) || near(pw[2], lim) || near(q.copy(pw[0]).add(pw[1]).add(pw[2]).divideScalar(3), lim)) keep.push(...ids);
      }
      if (!keep.length) continue;
      const pos = new Float32Array(keep.length * 3), nor = new Float32Array(keep.length * 3);
      keep.forEach((id, k) => {
        pos[3 * k] = P.getX(id); pos[3 * k + 1] = P.getY(id); pos[3 * k + 2] = P.getZ(id);
        nor[3 * k] = N.getX(id); nor[3 * k + 1] = N.getY(id); nor[3 * k + 2] = N.getZ(id);
      });
      const geo = new THREE.BufferGeometry();
      geo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
      geo.setAttribute("normal", new THREE.BufferAttribute(nor, 3));
      const mesh = new THREE.Mesh(geo, this.material[o.material.side] || this.material[THREE.FrontSide]);
      mesh.name = `${o.name}_lightbar_halo`;
      mesh.userData.glowMesh = true; // not a part: highlight/colourways leave it alone
      mesh.userData.lbHalo = true;
      mesh.renderOrder = 9;
      mesh.layers.set(FX_LAYER);
      mesh.frustumCulled = o.frustumCulled;
      mesh.visible = false;
      o.add(mesh); // follows its surface (the touchpad's click too)
      this.patches.push(mesh);
      this.info.tris += keep.length / 3;
    }
    this.info.receivers = this.patches.length;
    this.info.buildMs = +(performance.now() - t0).toFixed(1);
  }
  _visible() {
    const on = this.uniforms.dsLbCol.value.some((c) => Math.max(c.r, c.g, c.b) > 0.002);
    for (const m of this.patches) m.visible = on;
  }
  // per frame: follow the model if it moved; a colourway swapping a strip material keeps the fade
  update() {
    for (const s of this.sides) {
      if (!s.node.matrixWorld.equals(s.matrix)) this._place(s);
      for (const m of s.meshes) fadeStripMaterial(m.material, s.fadeP); // no-op unless a material was swapped
    }
  }
}

function glowMeshFor(model, name, gain = 1, uCorner = 0, soft = 0) {
  const node = model.getObjectByName(`${name}_glow`);
  if (!node) return null;
  let hasColor = false;
  node.traverse((o) => { if (o.isMesh && o.geometry.attributes.color) hasColor = true; });
  if (!hasColor) return null; // not a v2 glow helper (no baked falloff): keep the billboards
  const uniforms = { uColor: { value: new THREE.Color(0, 0, 0) }, uGain: { value: gain }, uCorner: { value: uCorner }, uSoft: { value: soft } };
  const mat = new THREE.ShaderMaterial({
    uniforms,
    vertexShader: GLOW_MESH_VS, fragmentShader: GLOW_MESH_FS,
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
      // v8 (§32.13): UNLIT, the strip is the slot it sits in: the slot's tone + the slot's own normals (matchSlot);
      // lit, the emission (and the STRIP_DIM dimming) still carries the colour. v2-v7: a pale neutral / #30323D with
      // the strip's own normals read as a darker insert with a shading edge at its end (owner, v7).
      const slot = matchSlot(model, node);
      if (slot && slot.texUv.length) {
        if (!this.slotLink) this.slotLink = new SlotLink(slot.core, []);
        this.slotLink.uvs.push(...slot.texUv);
        this.slotLink.uvsEnd.push(...slot.texUvEnd);
        this.slotLink.ends.push(...slot.ends);
        this.slotLink.key = `${this.slotLink.uvs.length}`;
      }
      this.info.stripSlot = this.info.stripSlot || [];
      this.info.stripSlot.push(slot ? `${name}:${slot.matched}/${slot.verts} seam ${slot.seam} leg ${slot.legDeg} deg` : `${name}:none`);
      if (mat) {
        mat.color.setStyle(SLOT_TONE.color, THREE.SRGBColorSpace);
        mat.roughness = SLOT_TONE.roughness;
        mat.metalness = SLOT_TONE.metalness;
      }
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
      // v6: the halo is light on the slot's own surfaces (LightbarHalo); the v2-v5 `<name>_glow` shell stays hidden
      let gm = null;
      if (baked) {
        this.halo = this.halo || new LightbarHalo(model, GLOW_GAIN.lightbar);
        gm = this.halo.add(node, fadeP);
        const shell = gm && model.getObjectByName(`${name}_glow`);
        if (shell) shell.traverse((o) => { o.userData.glowMesh = true; o.visible = false; });
      }
      if (!gm) gm = glowMeshFor(model, name, GLOW_GAIN.lightbar, uCorner);
      const glows = [];
      if (!gm) {
        for (const s of spreadSamples(sp.all, 20, (i) => sp.tAll[i])) {
          // the leg under the touchpad's trigger-edge lip (facing the TV) is mostly hidden behind the lip: its glow
          // spots would float over the touchpad from the trigger edge, so it gets none (its emission + tint stay)
          if (s.q.z < -0.6) continue;
          const lum = stripLum(s.t);
          glows.push({ field: this.field, i: this.field.add(s.p.clone().addScaledVector(s.q, 0.0012), s.q, 0.0088, PULL.lightbar), k: 0.13 * lum });
        }
      } else this.info.glowMeshes.push(gm.line ? `${name}:surface-halo` : gm.node.name);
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

    if (this.halo) { this.halo.build(); this.info.halo = this.halo.info; }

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
      for (const x of parts) { shapeMaterial(x.mesh.material, "led", pp[0].k); softLed(x.mesh.material); x.mesh.castShadow = false; x.mesh.receiveShadow = false; }
      const all = parts.flatMap((x) => x.verts);
      rowVerts.push(...all);
      const c = centroid(all);
      const gm = glowMeshFor(model, `player_led_${i}`, GLOW_GAIN.led, 0, LED_GLOW_SOFT);
      const glows = gm ? [] : [
        { field: this.field, i: this.field.add(c.p.clone().addScaledVector(c.q, 0.0006), c.q, 0.0034, PULL.led), k: 0.15 },
        { field: this.field, i: this.field.add(c.p.clone().addScaledVector(c.q, 0.0010), c.q, 0.0085, PULL.led), k: 0.032 },
      ];
      if (gm) this.info.glowMeshes.push(gm.node.name);
      const l = new Light(node, { strength: gm ? LIGHT_STRENGTH.led : e.emissive_strength ?? 3, glows, glowMesh: gm,
                                  fadeS: LED_FADE_S, perceptual: true, themeFloor: 0.75 });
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
      for (const x of parts) { shapeMaterial(x.mesh.material, "pill", pp[0].k, PILL.mute, true); softLed(x.mesh.material); x.mesh.castShadow = false; x.mesh.receiveShadow = false; }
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
    const anim = live && !!p.light_anim;
    for (const l of this.lightbar) l.set(c, anim);
    const mask = live ? (p.player_leds | 0) : 0;
    const lvl = LED_LEVELS[Number.isInteger(p.player_brightness) ? Math.min(2, Math.max(0, p.player_brightness)) : 2];
    this.ledLevel = lvl;
    this.players.forEach((l, i) => l.set(this._c.copy(l.onColor).multiplyScalar(((mask >> i) & 1) * lvl), anim));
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
    if (this.halo) this.halo.update();
    if (this.slotLink) { this.slotLink.update(); this.info.slotLink = this.slotLink.info; }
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
