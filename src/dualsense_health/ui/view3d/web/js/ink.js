// Symbol ink: per-button symbol colours from the model's OWN symbol texture (PROJECT_NOTES §32.8). No new texture and
// no model change.
//
// The face-button / D-pad symbol cores sample the 1001 albedo atlas, where each symbol is a mid-grey line (sRGB ~120,
// linear ~0.19) printed on a light-grey cap (sRGB ~230, linear ~0.79). A colourway can't recolour that by
// multiplying (a dark button with LIGHT symbols, or four different symbol colours, is not a multiple of grey-on-white),
// so the shader derives a mask from the texel's luminance and paints: body = the material colour, symbol = dsInk.
// dsInkOn = 0 is exactly the stock `diffuseColor *= texel` path (white is unchanged), 1 = ink mode; it eases.
//
// The PS logo (btn_ps, small_button_gloss_core) is three separate pieces in the GLB: the upright P and the two halves
// of the S the P's stem splits. A per-vertex part id (dsPart: 0 base, 1 P, 2 S left, 3 S right) is computed once at
// load from the mesh's connected components; logo mode paints the pieces in dsLogo0..3 (the S right half is split at
// its centre into dsLogo2 (inner, next to the P) / dsLogo3 (outer) by object-space x) and leaves the base as modelled.
//
// Every symbol material is its own clone (a uniform per button) but they share ONE program per base variant
// (customProgramCacheKey), so a colour change is a uniform write: no compile, no extra draw call.
import * as THREE from "three";

const MAP = "#include <map_fragment>";
const BEGIN = "#include <begin_vertex>";
export const INK_LO = 0.3; // linear luminance: below = full ink, above INK_HI = full body (the texel's AA edge between)
export const INK_HI = 0.6;

export function inkify(mat, { logo = false, splitX = 0 } = {}) {
  if (!mat || mat._dsInkUuid === mat.uuid) return mat;
  const prev = mat._dsInk; // a clone of an inked material: start from the live values
  const u = {
    dsInkOn: { value: prev ? prev.dsInkOn.value : 0 },
    dsInk: { value: prev ? prev.dsInk.value.clone() : new THREE.Color(1, 1, 1) },
    dsLogo0: { value: prev ? prev.dsLogo0.value.clone() : new THREE.Color(1, 1, 1) },
    dsLogo1: { value: prev ? prev.dsLogo1.value.clone() : new THREE.Color(1, 1, 1) },
    dsLogo2: { value: prev ? prev.dsLogo2.value.clone() : new THREE.Color(1, 1, 1) },
    dsLogo3: { value: prev ? prev.dsLogo3.value.clone() : new THREE.Color(1, 1, 1) },
    dsSplitX: { value: splitX },
  };
  mat._dsInk = u; // not userData: Material.copy JSON-clones userData (uniform objects would not survive)
  mat._dsInkOpts = { logo, splitX };
  mat._dsInkUuid = mat.uuid;
  const prevHook = mat.onBeforeCompile;
  mat.onBeforeCompile = (sh, r) => {
    if (prevHook && prevHook !== THREE.Material.prototype.onBeforeCompile) prevHook(sh, r);
    Object.assign(sh.uniforms, u);
    const decl = "uniform float dsInkOn;\nuniform vec3 dsInk;\nuniform vec3 dsLogo0;\nuniform vec3 dsLogo1;\n" +
      "uniform vec3 dsLogo2;\nuniform vec3 dsLogo3;\nuniform float dsSplitX;\n" +
      (logo ? "varying float vDsPart;\nvarying vec3 vDsPos;\n" : "");
    if (logo) {
      sh.vertexShader = "attribute float dsPart;\nvarying float vDsPart;\nvarying vec3 vDsPos;\n" +
        sh.vertexShader.replace(BEGIN, `${BEGIN}\n  vDsPart = dsPart;\n  vDsPos = position;`);
    }
    const paint = logo ? `
    float dsP = floor( vDsPart + 0.5 );
    vec3 dsCol = dsP < 1.5 ? dsLogo0 : dsP < 2.5 ? dsLogo1 : ( vDsPos.x < dsSplitX ? dsLogo2 : dsLogo3 );
    float dsM = step( 0.5, vDsPart );` : `
    float dsL = dot( sampledDiffuseColor.rgb, vec3( 0.2126, 0.7152, 0.0722 ) );
    vec3 dsCol = mix( diffuseColor.rgb, dsInk, 1.0 - smoothstep( ${INK_LO.toFixed(3)}, ${INK_HI.toFixed(3)}, dsL ) );
    float dsM = 1.0;`;
    sh.fragmentShader = decl + sh.fragmentShader.replace(MAP, `
#ifdef USE_MAP
  vec4 sampledDiffuseColor = texture2D( map, vMapUv );
  vec3 dsBase = diffuseColor.rgb * sampledDiffuseColor.rgb;
  {${paint}
    diffuseColor.rgb = mix( dsBase, dsCol, dsM * dsInkOn );
  }
  diffuseColor.a *= sampledDiffuseColor.a;
#endif`);
  };
  mat.customProgramCacheKey = () => (logo ? "ds-ink-logo" : "ds-ink");
  mat.needsUpdate = true;
  return mat;
}

// The PS logo's pieces: connected components of the welded mesh. Returns {splitX} or null when the mesh doesn't look
// like base + P + two S halves (then the button keeps the plain ink path).
export function tagLogoParts(geometry) {
  const pos = geometry.getAttribute("position"), idx = geometry.getIndex();
  if (!pos || !idx) return null;
  const n = pos.count, key = new Map(), weld = new Int32Array(n);
  for (let i = 0; i < n; i++) {
    const k = `${Math.round(pos.getX(i) * 1e5)},${Math.round(pos.getY(i) * 1e5)},${Math.round(pos.getZ(i) * 1e5)}`;
    if (!key.has(k)) key.set(k, key.size);
    weld[i] = key.get(k);
  }
  const par = new Int32Array(key.size).map((_, i) => i);
  const find = (x) => { while (par[x] !== x) { par[x] = par[par[x]]; x = par[x]; } return x; };
  for (let t = 0; t < idx.count; t += 3) {
    const a = find(weld[idx.getX(t)]), b = find(weld[idx.getX(t + 1)]), c = find(weld[idx.getX(t + 2)]);
    par[b] = a; par[find(c)] = a;
  }
  const comps = new Map();
  for (let i = 0; i < n; i++) {
    const r = find(weld[i]);
    let c = comps.get(r);
    if (!c) { c = { verts: [], min: [Infinity, Infinity, Infinity], max: [-Infinity, -Infinity, -Infinity] }; comps.set(r, c); }
    c.verts.push(i);
    const p = [pos.getX(i), pos.getY(i), pos.getZ(i)];
    for (let k = 0; k < 3; k++) { c.min[k] = Math.min(c.min[k], p[k]); c.max[k] = Math.max(c.max[k], p[k]); }
  }
  if (comps.size !== 4) return null;
  const list = [...comps.values()];
  const ext = (c, k) => c.max[k] - c.min[k];
  list.sort((a, b) => ext(b, 0) - ext(a, 0)); // widest in x = the base disc
  const [base, ...logo] = list;
  logo.sort((a, b) => ext(b, 2) - ext(a, 2)); // tallest = the upright P
  const [p, s1, s2] = logo;
  const cx = (c) => (c.min[0] + c.max[0]) / 2;
  const [sl, sr] = cx(s1) < cx(s2) ? [s1, s2] : [s2, s1];
  const part = new Float32Array(n);
  for (const [c, id] of [[base, 0], [p, 1], [sl, 2], [sr, 3]]) for (const i of c.verts) part[i] = id;
  geometry.setAttribute("dsPart", new THREE.BufferAttribute(part, 1));
  return { splitX: cx(sr) };
}
