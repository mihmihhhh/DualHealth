// Drives the REAL colourway.js / ink.js / glass.js (copied next to this file by tests/test_view3d_colourways.py, with
// node_modules/three -> the vendored three.module.min.js) on a stand-in model that has every group's node and
// material, then switches through every shipped preset and back to white. Prints one JSON report on stdout.
//   node colourway_switch.mjs <colourways dir>
import fs from "node:fs";
import path from "node:path";
import * as THREE from "three";
import { Colourways, GROUPS, EASE_S } from "./js/colourway.js";
import { glassifyModel } from "./js/glass.js";

const dir = process.argv[2];
const names = fs.readdirSync(dir).filter((f) => f.endsWith(".json")).map((f) => f.replace(/\.json$/, "")).sort();
const presets = Object.fromEntries(names.map((n) => [n, JSON.parse(fs.readFileSync(path.join(dir, `${n}.json`), "utf8"))]));

// ---- a stand-in model: one mesh per (node, material) pair of GROUPS, textures where the GLB has them
const tex = (n) => { const t = new THREE.Texture(); t.name = n; return t; };
const T = { a1011: tex("1011_baseColor"), a1001: tex("1001_baseColor"), a1002: tex("1002_baseColor"),
            mr1011: tex("1011_mr"), mr1001: tex("1001_mr"), mr1002: tex("1002_mr"), ink: tex("back_label_ink") };
const MAT = {
  base_core_1011: () => new THREE.MeshStandardMaterial({ map: T.a1011, metalnessMap: T.mr1011, roughnessMap: T.mr1011, metalness: 1, roughness: 1 }),
  base_back_1002: () => new THREE.MeshStandardMaterial({ map: T.a1002, metalnessMap: T.mr1002, roughnessMap: T.mr1002, metalness: 1, roughness: 1 }),
  base_parts_1001: () => new THREE.MeshStandardMaterial({ map: T.a1001, metalnessMap: T.mr1001, roughnessMap: T.mr1001, metalness: 1, roughness: 1 }),
  well_dark: () => new THREE.MeshStandardMaterial({ color: new THREE.Color().setStyle("#292A30", THREE.SRGBColorSpace), roughness: 0.6, metalness: 0 }),
  face_button_1011: () => new THREE.MeshPhysicalMaterial({ map: T.a1011, roughness: 0.06, metalness: 0, clearcoat: 1 }),
  face_button_core: () => new THREE.MeshPhysicalMaterial({ map: T.a1001, roughness: 0.42, metalness: 0 }),
  face_button_glass: () => new THREE.MeshPhysicalMaterial({ color: new THREE.Color().setStyle("#F7F8FA", THREE.SRGBColorSpace), roughness: 0.04, metalness: 0, transparent: true, opacity: 0.1, clearcoat: 1, clearcoatRoughness: 0.02 }),
  dpad_1011: () => new THREE.MeshPhysicalMaterial({ map: T.a1011, roughness: 0.07, metalness: 0, clearcoat: 1 }),
  dpad_core: () => new THREE.MeshPhysicalMaterial({ map: T.a1001, roughness: 0.42, metalness: 0 }),
  dpad_glass: () => new THREE.MeshPhysicalMaterial({ color: new THREE.Color().setStyle("#F7F8FA", THREE.SRGBColorSpace), roughness: 0.04, metalness: 0, transparent: true, opacity: 0.1, clearcoat: 1, clearcoatRoughness: 0.02 }),
  small_button_gloss_1011: () => new THREE.MeshPhysicalMaterial({ map: T.a1011, roughness: 0.1, metalness: 0, clearcoat: 0.8, clearcoatRoughness: 0.05 }),
  small_button_gloss_core: () => new THREE.MeshPhysicalMaterial({ map: T.a1001, metalnessMap: T.mr1001, roughnessMap: T.mr1001, metalness: 1, roughness: 1, clearcoat: 0.8, clearcoatRoughness: 0.05 }),
  lightbar_left: () => new THREE.MeshStandardMaterial({ color: new THREE.Color().setStyle("#9EA3AD", THREE.SRGBColorSpace), roughness: 0.35, metalness: 0 }),
  lightbar_right: () => new THREE.MeshStandardMaterial({ color: new THREE.Color().setStyle("#9EA3AD", THREE.SRGBColorSpace), roughness: 0.35, metalness: 0 }),
  back_label_ink: () => new THREE.MeshStandardMaterial({ map: T.ink, roughness: 0.5, metalness: 0 }),
};
const shared = {}; // one material object per name (the GLB shares them across nodes)
const mat = (n) => (shared[n] ||= Object.assign(MAT[n](), { name: n }));
const box = (x, z, w, d, h = 0.001) => new THREE.BoxGeometry(w, h, d).translate(x, 0, z);
function logoGeometry() { // base disc (widest), P (tallest in z), S left, S right: 4 separate components
  const parts = [box(0, 0, 0.011, 0.009), box(0.0008, 0.0005, 0.004, 0.0078), box(-0.0032, 0.0023, 0.0034, 0.0026),
                 box(0.0028, 0.0028, 0.0043, 0.0031)];
  const pos = [], idx = [];
  for (const g of parts) {
    const off = pos.length / 3, p = g.getAttribute("position"), ix = g.getIndex();
    for (let i = 0; i < p.count; i++) pos.push(p.getX(i), p.getY(i), p.getZ(i));
    for (let i = 0; i < ix.count; i++) idx.push(ix.getX(i) + off);
  }
  const out = new THREE.BufferGeometry();
  out.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  out.setIndex(idx);
  return out;
}
const model = new THREE.Group();
model.name = "dualsense";
const nodes = new Map();
for (const [, [nodeNames, matNames]] of Object.entries(GROUPS)) {
  for (const nn of nodeNames) {
    if (!nodes.has(nn)) { const g = new THREE.Group(); g.name = nn; nodes.set(nn, g); model.add(g); }
    for (const mn of matNames) {
      const node = nodes.get(nn);
      if (node.children.some((c) => c.material && c.material.name === mn)) continue;
      const geo = nn === "btn_ps" && mn === "small_button_gloss_core" ? logoGeometry() : box(0, 0, 0.01, 0.01);
      node.add(new THREE.Mesh(geo, mat(mn)));
    }
  }
}
glassifyModel(model);

// ---- a renderer stub: compileAsync is what colourway.js needs (counts the materials it is asked to compile)
let compiled = 0;
const renderer = { compileAsync: async (obj) => { obj.traverse((o) => { if (o.isMesh) compiled++; }); } };
const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera();
const cw = new Colourways(model, renderer, scene, camera);
const meshOf = (node, matName) => nodes.get(node).children.find((c) => c.material.name === matName);
const snapshot = () => {
  const out = new Map();
  model.traverse((o) => { if (o.isMesh) out.set(o, { mat: o.material, color: o.material.color.getHex(),
    roughness: o.material.roughness, metalness: o.material.metalness, opacity: o.material.opacity,
    map: o.material.map, metalnessMap: o.material.metalnessMap, physical: !!o.material.isMeshPhysicalMaterial,
    clearcoat: o.material.clearcoat ?? 0, ink: o.material._dsInk ? o.material._dsInk.dsInkOn.value : null }); });
  return out;
};
const report = { presets: names, groups: cw.groups(), logo: cw.logo, switches: [], errors: [] };
const original = snapshot(); // as loaded (values)
let firstWhite = null; // after the first white apply (material objects: shared materials are cloned once per group)
const settle = () => { let n = 0; while (cw.update(1 / 60) && n < 600) n++; return n; };

try {
  await cw.apply(presets.white, { instant: true });
  firstWhite = snapshot();
  for (const n of [...names.filter((x) => x !== "white"), "white", ...names.filter((x) => x !== "white")]) {
    const c0 = compiled;
    const ok = await cw.apply(presets[n]);
    const frames = settle();
    const p = presets[n].groups;
    const tri = meshOf("btn_triangle", "face_button_core").material, ps = meshOf("btn_ps", "small_button_gloss_core").material;
    const shell = meshOf("body_shell_white", "base_core_1011").material;
    const want = (g) => new THREE.Color().setStyle(p[g].color, THREE.SRGBColorSpace).getHex();
    report.switches.push({
      to: n, ok, current: cw.current, easeFrames: frames, compiledNow: compiled - c0, stats: cw.lastStats,
      shellColorOk: shell.color.getHex() === want("shell_front"),
      shellMetalMap: !!shell.metalnessMap, shellMetalness: +shell.metalness.toFixed(3),
      shellCoat: +(shell.clearcoat ?? 0).toFixed(3),
      triangleInkOn: tri._dsInk.dsInkOn.value,
      triangleInk: "#" + tri._dsInk.dsInk.value.getHexString(THREE.SRGBColorSpace),
      psLogoOn: ps._dsInk ? ps._dsInk.dsInkOn.value : null,
      psLogoP: ps._dsInk ? "#" + ps._dsInk.dsLogo0.value.getHexString(THREE.SRGBColorSpace) : null,
    });
  }
  // after the round trip back to white every mesh shows its original material object with its original values
  await cw.apply(presets.white);
  settle();
  const after = snapshot();
  let same = 0, diff = [];
  const close = (x, y) => Math.abs(x - y) < 1e-6;
  for (const [o, a] of original) {
    const b = after.get(o), f = firstWhite.get(o);
    const eq = f.mat === b.mat && a.color === b.color && close(a.roughness, b.roughness) &&
      close(a.metalness, b.metalness) && close(a.opacity, b.opacity) && close(a.clearcoat, b.clearcoat) &&
      a.map === b.map && a.metalnessMap === b.metalnessMap && a.physical === b.physical && a.ink === b.ink;
    if (eq) same++;
    else diff.push(`${o.parent.name}/${o.material.name}: ${Object.keys(a).filter((k) => k !== "mat" && (typeof a[k] === "number" ? !close(a[k], b[k]) : a[k] !== b[k])).join(",")}${f.mat === b.mat ? "" : ",object"}`);
  }
  report.whiteRestored = { same, total: original.size, diff };
  // a second full round compiles nothing new (variants are reused)
  const c1 = compiled;
  for (const n of names) { await cw.apply(presets[n]); settle(); }
  report.secondRoundCompiled = compiled - c1;
  // an interrupted switch: start one, start another before the first lands -> only the last wins
  const pa = cw.apply(presets[names.find((x) => x !== "white")]), pb = cw.apply(presets.white);
  report.interrupted = [await pa, await pb, cw.current];
} catch (e) {
  report.errors.push(String(e && e.stack ? e.stack : e));
}
report.easeS = EASE_S;
process.stdout.write(JSON.stringify(report));
