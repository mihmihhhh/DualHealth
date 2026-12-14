// Runs the REAL web/js/studio.js (+ lights.js) under node with a stub renderer (no WebGL): presets, easing, the
// shortest way round, clamping, "0 work at rest" (no env bake, update() false), the light directions and the orb.
// Prints one JSON report; tests/test_view3d_studio.py asserts on it.
globalThis.document = {
  createElement: () => ({
    width: 0, height: 0,
    getContext: () => ({ createRadialGradient: () => ({ addColorStop() {} }), fillRect() {}, fillStyle: "", strokeStyle: "",
                         lineWidth: 1, beginPath() {}, arc() {}, stroke() {}, fill() {} }),
  }),
};
const THREE = await import("three");
const { StudioLight, STUDIO_PRESETS, normalise, lightDir } = await import("./js/studio.js");

const renderer = { compile() {}, getRenderTarget: () => null };
const scene = new THREE.Scene(), fx = new THREE.Group();
const st = new StudioLight(renderer, scene, fx);
// the env bake needs WebGL: count bakes, keep everything else real
st.pmrem = { fromScene: () => ({ texture: { isStub: true }, dispose() {} }), dispose() {} };
const out = { presets: STUDIO_PRESETS, steps: {} };

st.setTheme("dark");
const settle = (dt = 1 / 60, max = 600) => {
  let n = 0;
  while (st.update(dt) && n < max) n++;
  return n;
};
out.steps.initial = settle();
const b0 = st.bakes;
out.restUpdate = st.update(1 / 60);
out.restBakes = st.bakes - b0;

for (const name of Object.keys(STUDIO_PRESETS)) {
  st.set({ azimuth: -120, elevation: 10, intensity: 0.3, warmth: 0.9, instant: true }); // ease in from elsewhere
  st.set({ preset: name });
  out.steps[name] = settle();
  const d = lightDir(st.cur.azimuth, st.cur.elevation);
  out[name] = {
    value: st.value(),
    keyDir: st.key.position.clone().normalize().toArray().map((x) => +x.toFixed(4)),
    expectDir: d.toArray().map((x) => +x.toFixed(4)),
    keyIntensity: +st.key.intensity.toFixed(4), rimIntensity: +st.rim.intensity.toFixed(4),
    keyPanelVisible: st.keyPanel.visible,
  };
}
// explicit values on top of a preset, clamping + wrap
out.clamped = st.set({ preset: "studio", azimuth: 270, elevation: 140, intensity: 9, warmth: -4 });
settle();
// shortest way round: from 170 to -170 goes through 180 (cur only moves 20 degrees; it may hold 170 as -190)
st.set({ azimuth: 170, instant: true });
st.set({ azimuth: -170 });
let maxAz = -1e9, minAz = 1e9;
for (let i = 0; i < 400 && st.update(1 / 60); i++) { maxAz = Math.max(maxAz, st.cur.azimuth); minAz = Math.min(minAz, st.cur.azimuth); }
out.wrap = { minAz, maxAz, final: st.value().azimuth };
// a drag (short ease) follows faster than a preset change
st.set({ azimuth: 0, instant: true });
st.set({ azimuth: 40, drag: true });
st.update(0.05);
const dragged = st.cur.azimuth;
st.set({ azimuth: 0, instant: true });
st.set({ azimuth: 40 });
st.update(0.05);
out.dragVsPreset = { drag: dragged, preset: st.cur.azimuth };
settle();
// intensity 0: no key at all (panel hidden, directional 0), the light never leaves the scene (no recompiles)
st.set({ intensity: 0, instant: true });
out.off = { key: st.key.intensity, panel: st.keyPanel.visible, inScene: st.key.parent === scene && st.rim.parent === scene };
// unknown preset throws
try { st.set({ preset: "disco" }); out.unknownPreset = "accepted"; } catch (e) { out.unknownPreset = "threw"; }
// orb: fades in/out, then rest
st.showOrb(true);
out.orbIn = settle();
out.orbVisible = st.orb.visible;
st.showOrb(false);
out.orbOut = settle();
out.orbHidden = !st.orb.visible;
out.normalise = normalise({ azimuth: -190, elevation: 0, intensity: -1, warmth: 0.5 });
out.lightsInScene = scene.children.filter((o) => o.isLight).length;
console.log(JSON.stringify(out));
