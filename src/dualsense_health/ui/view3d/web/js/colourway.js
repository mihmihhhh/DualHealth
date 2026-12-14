// Colourways: the controller's look as a small preset (PROJECT_NOTES §32.5). A preset is JSON (web/colourways/*.json):
//
//   { "name": "white", "label": "...",
//     "symbol_tint": "#RRGGBB" | null,                    // optional: face-button / D-pad symbol ink
//     "groups": { "<group>": { "color": "#RRGGBB",       // sRGB; multiplies the albedo texture (or IS the colour
//                                                         //   when the part has no texture / texture is "none")
//                              "texture": "model" | "none" | "<file>.png",   // overlay = an albedo replacing the map
//                              "roughness": 0..1 | null, "metalness": 0..1 | null,   // null = as modelled
//                              "clearcoat": 0..1 | null, "clearcoat_roughness": 0..1 | null,
//                              "opacity": 0..1 | null,
//                              "metal_map": "model" | "none",   // "none" drops the metalness map: the factor is absolute
//                              "ink": "#RRGGBB",                // symbol groups: body = color, printed symbol = ink
//                              "ink_by_node": { "btn_triangle": "#RRGGBB", ... },   // per-button ink (30th Anniversary)
//                              "logo": ["#P", "#S left", "#S right inner", "#S right outer"] } } }  // small_buttons: PS logo
//
// Groups are the controller's parts as a colourway designer sees them (GROUPS below: node names ∩ material names of
// the GLB). A group missing from a preset stays as modelled. "white" (= the shipped GLB, Glacier White) is the
// default and the only preset shipped; it lists every group with the model's own values.
//
// Switching is live and hitch-free: materials shared between groups are cloned once per group (same shader program,
// same draw calls), new shader variants (a texture dropped/added, clearcoat on a part that had none) are compiled
// off-screen with compileAsync BEFORE the swap, and colours/roughness ease over EASE_S.
import * as THREE from "three";
import { glassify } from "./glass.js";
import { inkify, tagLogoParts } from "./ink.js";

export const EASE_S = 0.25;
const FACE = ["btn_cross", "btn_circle", "btn_square", "btn_triangle"];
const DPAD = ["dpad_up", "dpad_down", "dpad_left", "dpad_right"];

// group -> [node names (a mesh belongs to its nearest named ancestor in this set), material names]
export const GROUPS = {
  shell_front: [["body_shell_white"], ["base_core_1011"]], // the white front shell (grips + face plate)
  shell_back: [["back_shell"], ["base_back_1002"]], // the white back shell (underside)
  core: [["body_core_black"], ["base_core_1011", "base_parts_1001"]], // the black core: centre, stick wells, rim
  core_wells: [["body_core_black"], ["well_dark"]], // the dark insides of the button wells
  touchpad: [["touchpad"], ["base_core_1011"]],
  sticks: [["stick_left", "stick_right"], ["base_parts_1001"]],
  triggers: [["trigger_l2", "trigger_r2"], ["base_parts_1001"]],
  bumpers: [["btn_l1", "btn_r1"], ["base_parts_1001"]],
  face_buttons: [FACE, ["face_button_1011"]], // the button body under the clear cap
  face_symbols: [FACE, ["face_button_core"]], // the printed symbols (symbol_tint)
  face_caps: [FACE, ["face_button_glass"]], // the clear glossy cap
  dpad: [DPAD, ["dpad_1011"]],
  dpad_symbols: [DPAD, ["dpad_core"]],
  dpad_caps: [DPAD, ["dpad_glass"]],
  // v8 (§32.13): Create/Options follow the shell plate's colour on every official colourway (white on White, black on
  // Midnight Black, red on Cosmic Red ...: playstation.com product photos, docs/3d/COLOURWAYS.md); own group, before
  // small_buttons (a mesh joins the FIRST matching group)
  create_options: [["btn_create", "btn_options"], ["small_button_gloss_1011", "small_button_gloss_core"]],
  small_buttons: [["btn_ps"], ["small_button_gloss_1011", "small_button_gloss_core"]], // the PS button (logo)
  mute_button: [["btn_mute"], ["base_core_1011", "base_parts_1001"]],
  lightbar_diffuser: [["lightbar_left", "lightbar_right"], ["lightbar_left", "lightbar_right"]], // unlit colour only
  back_label: [["back_label"], ["back_label_ink"]],
};
const SYMBOL_GROUPS = ["face_symbols", "dpad_symbols"];
const INK_GROUPS = ["face_symbols", "dpad_symbols", "small_buttons"]; // one material per mesh (per-button ink)
const WHITE = new THREE.Color(1, 1, 1);
const LOGO_KEYS = ["dsLogo0", "dsLogo1", "dsLogo2", "dsLogo3"];

const hex = (c) => `#${c.getHexString(THREE.SRGBColorSpace).toUpperCase()}`;
const r3 = (x) => (x == null ? null : Math.round(x * 1000) / 1000);
const PHYSICAL_KEYS = ["clearcoat", "clearcoat_roughness"];
const CC_FLOOR = 1e-4;

export class Colourways {
  constructor(model, renderer, scene, camera, { onChange } = {}) {
    this.model = model; this.renderer = renderer; this.scene = scene; this.camera = camera;
    this.onChange = onChange || (() => {});
    this.current = "white";
    this.anims = [];
    this.loader = new THREE.TextureLoader();
    this.cache = new Map(); // overlay textures
    this.token = 0;
    // mesh -> group, by nearest named ancestor and material name
    const nodeSet = new Set(Object.values(GROUPS).flatMap(([n]) => n));
    this.members = Object.fromEntries(Object.keys(GROUPS).map((g) => [g, []]));
    this._node = new Map(); // mesh -> its part's node name (btn_triangle, ...)
    this._key = new Map(); // mesh -> "group|material uuid" (one owned material per key)
    model.traverse((o) => {
      if (!o.isMesh || !o.material) return;
      let a = o;
      while (a && !nodeSet.has(a.name)) a = a.parent;
      if (!a) return;
      for (const [g, [nodes, mats]] of Object.entries(GROUPS)) {
        if (nodes.includes(a.name) && mats.includes(o.material.name)) { this.members[g].push(o); this._node.set(o, a.name); break; }
      }
    });
    // symbol cores + small buttons: one inked material per mesh (a uniform per button, one shared program; ink.js)
    this.logo = false;
    for (const g of INK_GROUPS) {
      for (const mesh of this.members[g]) {
        const src = mesh.material;
        if (g === "small_buttons" && !src.map) continue; // the gloss bodies: no printed ink
        const logoPart = g === "small_buttons" && this._node.get(mesh) === "btn_ps" ? tagLogoParts(mesh.geometry) : null;
        if (g === "small_buttons" && !logoPart) continue; // Create/Options icons: as modelled
        mesh.material = src.clone();
        mesh.material.name = src.name;
        inkify(mesh.material, logoPart ? { logo: true, splitX: logoPart.splitX } : {});
        if (logoPart) this.logo = true;
      }
    }
    for (const [g, meshes] of Object.entries(this.members)) for (const m of meshes) this._key.set(m, `${g}|${m.material.uuid}`);
    this._owned = new Map(); // key -> {base, orig, variants}
    this._compiled = new WeakSet(); // variants whose programs are compiled
  }

  // Which groups exist in this model (mesh counts) - the list a new colourway must give values for.
  groups() { return Object.fromEntries(Object.entries(this.members).map(([g, m]) => [g, m.length])); }

  // The model's own values per group (what "white" restates): {group: {color, texture, roughness, ...}}.
  describe() {
    const out = {};
    for (const [g, meshes] of Object.entries(this.members)) {
      if (!meshes.length) continue;
      const m = meshes[0].material, o = this._owned.get(this._key.get(meshes[0]))?.orig;
      const src = o || { color: m.color, map: m.map, roughness: m.roughness, metalness: m.metalness,
                         clearcoat: m.clearcoat, clearcoatRoughness: m.clearcoatRoughness, opacity: m.opacity };
      out[g] = { color: hex(src.color), texture: src.map ? "model" : "none", roughness: r3(src.roughness),
                 metalness: r3(src.metalness), clearcoat: r3(src.clearcoat ?? 0),
                 clearcoat_roughness: r3(src.clearcoatRoughness ?? 0), opacity: r3(src.opacity) };
    }
    return out;
  }

  // One material per (group, original material): clone only when the material is shared with another group.
  _own(g, mesh) {
    const key = this._key.get(mesh);
    let e = this._owned.get(key);
    if (!e) {
      const src = mesh.material;
      const shared = Object.entries(this.members).some(([h, ms]) => h !== g && ms.some((x) => x.material === src));
      const mat = shared ? src.clone() : src;
      if (mat !== src && src.userData.dsGlass) glassify(mat);
      if (mat !== src && src._dsInk) inkify(mat, src._dsInkOpts);
      e = { base: mat, orig: { color: src.color.clone(), map: src.map, metalnessMap: src.metalnessMap,
                         roughness: src.roughness, metalness: src.metalness,
                         clearcoat: src.clearcoat, clearcoatRoughness: src.clearcoatRoughness, opacity: src.opacity,
                         physical: !!src.isMeshPhysicalMaterial } };
      this._owned.set(key, e);
    }
    return e;
  }

  async _texture(file) {
    if (!file || file === "model" || file === "none") return null;
    if (!this.cache.has(file)) {
      const t = await this.loader.loadAsync(`colourways/${file}`);
      t.colorSpace = THREE.SRGBColorSpace; t.flipY = false; // glTF UV convention
      this.cache.set(file, t);
    }
    return this.cache.get(file);
  }

  // The material variant a spec needs: the same program family as the original unless the preset changes a define
  // (albedo map on/off, metalness map on/off, physical for a clear coat). Variants are built once per owned material
  // and reused, so a switch back and forth never creates (or compiles) anything twice.
  _variant(e, { physical, map, metalMap }) {
    const sig = `${physical ? 1 : 0}|${map ? map.uuid : "-"}|${metalMap ? metalMap.uuid : "-"}`;
    if (!e.variants) e.variants = new Map([[`${e.orig.physical ? 1 : 0}|${e.orig.map ? e.orig.map.uuid : "-"}|${
      e.orig.metalnessMap ? e.orig.metalnessMap.uuid : "-"}`, e.base]]);
    let mat = e.variants.get(sig);
    if (!mat) {
      const base = e.base;
      if (physical && !base.isMeshPhysicalMaterial) {
        mat = new THREE.MeshPhysicalMaterial();
        THREE.MeshStandardMaterial.prototype.copy.call(mat, base);
        mat.name = base.name;
        mat.clearcoat = CC_FLOOR; // the coated variant from the start: easing the coat never switches a define
      } else {
        mat = base.clone();
      }
      mat.map = map; mat.metalnessMap = metalMap;
      if (base.userData.dsGlass) glassify(mat); // clones keep the glass caps' shader ...
      if (base._dsInk) inkify(mat, base._dsInkOpts); // ... and the symbol ink
      mat.needsUpdate = true;
      e.variants.set(sig, mat);
    }
    return mat;
  }

  // The material + target values for every member mesh (no side effect on screen).
  async _plan(preset, stale) {
    const groups = (preset && preset.groups) || {};
    const plans = [];
    for (const [g, meshes] of Object.entries(this.members)) {
      const spec = { ...(groups[g] || {}) };
      if (preset && preset.symbol_tint && SYMBOL_GROUPS.includes(g) && !spec.color) spec.color = preset.symbol_tint;
      for (const mesh of meshes) {
        const e = this._own(g, mesh), o = e.orig;
        const map = spec.texture === "none" ? null : spec.texture && spec.texture !== "model"
          ? await this._texture(spec.texture) : o.map;
        if (stale()) return null; // a newer switch started
        const metalMap = spec.metal_map === "none" ? null : o.metalnessMap;
        const physical = o.physical || PHYSICAL_KEYS.some((k) => (spec[k] ?? 0) > 0);
        const mat = this._variant(e, { physical, map, metalMap });
        const to = {
          color: spec.color ? new THREE.Color().setStyle(spec.color, THREE.SRGBColorSpace) : o.color.clone(),
          roughness: spec.roughness ?? o.roughness, metalness: spec.metalness ?? o.metalness,
          clearcoat: spec.clearcoat ?? o.clearcoat ?? 0, clearcoatRoughness: spec.clearcoat_roughness ?? o.clearcoatRoughness ?? 0,
          opacity: spec.opacity ?? o.opacity,
        };
        // a coated variant never eases its coat to 0 (that would switch the define mid-ease)
        if (mat.isMeshPhysicalMaterial && mat.clearcoat > 0) to.clearcoat = Math.max(CC_FLOOR, to.clearcoat);
        if (mat._dsInk) {
          const node = this._node.get(mesh), logo = mat._dsInkOpts.logo;
          const ink = (spec.ink_by_node && spec.ink_by_node[node]) || spec.ink;
          const logoOn = logo && Array.isArray(spec.logo) && spec.logo.length === 4;
          to.inkOn = logo ? (logoOn ? 1 : 0) : ink ? 1 : 0;
          to.ink = ink ? new THREE.Color().setStyle(ink, THREE.SRGBColorSpace) : WHITE.clone();
          to.logo = LOGO_KEYS.map((_, i) => (logoOn ? new THREE.Color().setStyle(spec.logo[i], THREE.SRGBColorSpace) : WHITE.clone()));
        }
        plans.push({ mesh, e, mat, to });
      }
    }
    return plans;
  }

  // Build + compile a preset's variants without showing it (called for the shipped presets once the model is up, so
  // even the first switch to a metallic or 30th Anniversary look finds its programs ready).
  async prepare(preset) {
    const plans = await this._plan(preset, () => false); // nothing is swapped: a switch meanwhile is harmless
    if (!plans) return false;
    const fresh = plans.filter((p) => p.mat !== p.mesh.material && !this._compiled.has(p.mat));
    if (!fresh.length) return true;
    const tmp = new THREE.Group();
    for (const p of fresh) { const m = new THREE.Mesh(p.mesh.geometry, p.mat); m.layers.mask = p.mesh.layers.mask; tmp.add(m); }
    try { await this.renderer.compileAsync(tmp, this.camera, this.scene); for (const p of fresh) this._compiled.add(p.mat); } catch { /* on first use */ }
    return true;
  }

  // Apply a preset object (already parsed). Resolves when the new look is on screen-ready (shaders compiled).
  async apply(preset, { instant = false } = {}) {
    const token = ++this.token;
    const T0 = performance.now(); // switch cost (§32.8): synchronous main-thread time of each step
    const st = { prepMs: 0, compileSyncMs: 0, compileWaitMs: 0, swapMs: 0, fresh: 0 };
    const plans = await this._plan(preset, () => token !== this.token);
    if (!plans || token !== this.token) return false; // a newer switch started meanwhile
    // compile every program a new variant needs off-screen first (no hitch when the swap lands)
    const fresh = plans.filter((p) => p.mat !== p.mesh.material && !this._compiled.has(p.mat));
    st.prepMs = performance.now() - T0; st.fresh = fresh.length;
    if (fresh.length) {
      const tmp = new THREE.Group();
      for (const p of fresh) {
        const m = new THREE.Mesh(p.mesh.geometry, p.mat);
        m.layers.mask = p.mesh.layers.mask;
        tmp.add(m);
      }
      const c0 = performance.now();
      try {
        const pr = this.renderer.compileAsync(tmp, this.camera, this.scene);
        st.compileSyncMs = performance.now() - c0; // the part of compileAsync that runs before it yields
        await pr;
        for (const p of fresh) this._compiled.add(p.mat);
      } catch { /* compiled on first draw */ }
      st.compileWaitMs = performance.now() - c0 - st.compileSyncMs;
      if (token !== this.token) return false;
    }
    const S0 = performance.now();
    this.anims = [];
    for (const p of plans) {
      const shown = p.mesh.material;
      const cur = shown._hlSource === p.mat ? p.mat : shown; // a highlight clone of the same variant: keep it shown
      const from = this._live(cur);
      let m = cur, swapAt = 0;
      if (p.mat !== cur) {
        // Metalness: a part with the model's metalness map reads metal 0 (the map is 0 everywhere) whatever its
        // factor, a part without it reads its factor. Ease in the space that is on screen: entering a metallic variant
        // starts from 0; leaving one eases the CURRENT material to 0 first and swaps at the end of the ease.
        if (cur.metalnessMap && !p.mat.metalnessMap) from.metalness = 0;
        if (!cur.metalnessMap && p.mat.metalnessMap && !instant && cur.map === p.mat.map) {
          swapAt = 1; // leaving metal: ease on the current material, swap when it lands
          p.toCur = { ...p.to, metalness: 0, clearcoat: cur.isMeshPhysicalMaterial && cur.clearcoat > 0 ? CC_FLOOR : 0 };
        } else {
          m = p.mat;
          this._carry(m, from);
          p.mesh.material = m;
        }
      }
      this.anims.push({ m, mesh: p.mesh, target: p.mat, swapAt, from, to: swapAt ? p.toCur : p.to, final: p.to,
                        k: instant ? 1 : 0 });
    }
    this.current = (preset && preset.name) || "custom";
    this.update(instant ? 1 : 0);
    st.swapMs = performance.now() - S0;
    for (const k of ["prepMs", "compileSyncMs", "compileWaitMs", "swapMs"]) st[k] = +st[k].toFixed(2);
    this.lastStats = st;
    this.onChange(this.current);
    return true;
  }

  _live(m) {
    const f = { color: m.color.clone(), roughness: m.roughness, metalness: m.metalness, clearcoat: m.clearcoat ?? 0,
                clearcoatRoughness: m.clearcoatRoughness ?? 0, opacity: m.opacity };
    if (m._dsInk) {
      f.inkOn = m._dsInk.dsInkOn.value; f.ink = m._dsInk.dsInk.value.clone();
      f.logo = LOGO_KEYS.map((k) => m._dsInk[k].value.clone());
    }
    return f;
  }

  _carry(m, v) { this._set(m, v, v, 1); }

  _set(m, a, b, t) {
    m.color.copy(a.color).lerp(b.color, t);
    m.roughness = a.roughness + (b.roughness - a.roughness) * t;
    m.metalness = a.metalness + (b.metalness - a.metalness) * t;
    if (m.isMeshPhysicalMaterial) {
      const cc = a.clearcoat + (b.clearcoat - a.clearcoat) * t;
      m.clearcoat = m.clearcoat > 0 ? Math.max(CC_FLOOR, cc) : 0; // never crosses 0 (a define)
      m.clearcoatRoughness = a.clearcoatRoughness + (b.clearcoatRoughness - a.clearcoatRoughness) * t;
    }
    m.opacity = a.opacity + (b.opacity - a.opacity) * t;
    if (m._dsInk && a.ink && b.ink) {
      const u = m._dsInk;
      u.dsInkOn.value = a.inkOn + (b.inkOn - a.inkOn) * t;
      u.dsInk.value.copy(a.ink).lerp(b.ink, t);
      LOGO_KEYS.forEach((k, i) => u[k].value.copy(a.logo[i]).lerp(b.logo[i], t));
    }
  }

  // eases colours/roughness/coat/ink; returns true while anything is still moving
  update(dt) {
    if (!this.anims.length) return false;
    let moving = false;
    for (const a of this.anims) {
      a.k = Math.min(1, a.k + dt / EASE_S);
      const t = a.k * a.k * (3 - 2 * a.k);
      this._set(a.m, a.from, a.to, t);
      const shown = a.mesh.material; // a test-mode highlight clone of this material (rig.js) follows the ease
      if (shown !== a.m && shown._hlSource === a.m) this._set(shown, a.from, a.to, t);
      if (a.k >= 1 && a.swapAt && a.m !== a.target) { // deferred swap (leaving a metallic variant): lands exactly
        this._carry(a.target, a.final);
        a.mesh.material = a.target;
        a.m = a.target;
      }
      if (a.k < 1) moving = true;
    }
    if (!moving) this.anims = [];
    return moving;
  }
}
