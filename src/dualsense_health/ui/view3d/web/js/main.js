// DualSense Health · live 3D viewer (three.js r170, vendored). Runs inside QWebEngineView (QWebChannel bridge) or any
// browser (window.dsh API). Everything is local: no network, no CDN.
//
// Frame loop: render ON DEMAND, at the display rate while anything moves.
//  - ONE rAF chain, always: invalidate() during a frame only marks it dirty (a camera "change" event fired inside a
//    frame used to start a second chain; chains multiplied and rendered several times per vsync).
//  - Payloads are queued as they arrive and applied once per frame (coalesced). Every payload is a sample on its own
//    timeline (Python stamps "t"); sticks and triggers are rendered a little in the past and interpolated between
//    samples, so 60 Hz input on a 60 Hz display never beats or steps, whatever the bridge's timing.
//  - When nothing moves the page draws nothing and the GPU sleeps. Slow ambient motion (idle float, mute pulse,
//    auto-rotate) runs at AMBIENT_FPS.
import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { CameraRig, DEFAULT_PRESET, HOME_DISTANCE, PRESETS } from "./camera.js";
import { FX_LAYER, Lights, Ripples, TouchDots } from "./lights.js";
import { Rig } from "./rig.js";
import { ContactShadow } from "./stage.js";
import { StudioLight, STUDIO_PRESETS, ORB_R } from "./studio.js";
import { TriggerFX } from "./triggers.js";
import { initCredit } from "./credit.js";
import { Colourways } from "./colourway.js";
import { glassifyModel } from "./glass.js";
import { initBackground } from "./bg.js";

const Q = new URLSearchParams(location.search);
const MODEL_URL = Q.get("model") || "model/dualsense.glb";
// idle float, mute pulse, auto-rotate: slow motion. v4: 15 fps (v1's rate; session 8 had 30 = 25.5 fps measured at
// 19.6 % CPU vs v1's 14.6 fps at 7.7 %); the float is a 0.1 rad / 1.6 mm sway over seconds, 15 fps reads smooth
const AMBIENT_FPS = 15;
const IDLE_AFTER_S = 12; // no input and no user interaction for this long -> idle float (unless reduced motion)
const IDLE_FLOAT_MAX_S = 120; // then the float settles and the loop stops completely until the next input
const FLOOR_Y = -0.047;
const TILT_MAX = 55 * (Math.PI / 180);
const VSYNC_MS = 1000 / 60;

const S = {
  theme: Q.get("theme") === "light" ? "light" : "dark",
  reducedMotion: Q.get("rm") === "1",
  idleEnabled: Q.get("idle") !== "0",
  autoRotate: Q.get("autorotate") === "1",
  tiltEnabled: Q.get("tilt") !== "0",
  maxFps: Math.max(10, Math.min(120, +(Q.get("fps") || 60))), // cap for full-rate animation (60 = display rate)
  paused: false,
  calm: false, // behind another app: the page's wave lines hold still (their compositor animation can't be frame-capped)
  ready: false,
  error: null,
  whiteBalance: "n/a",
};

// the page's own background + wave lines (js/bg.js); the app passes where its own clock is (t0) so the lines line up
const bg = initBackground({ theme: () => S.theme, offsetS: +(Q.get("t0") || 0), epochS: +(Q.get("wt0") || 0), reduced: () => S.reducedMotion,
                            paused: () => S.paused || S.camMoving || S.calm });
bg.setTheme(S.theme);
if (Q.get("reveal") !== "1") bg.fadeIn(); // opening: the lines come in with the controller ("reveal")

// ------------------------------------------------------------------------------------------------ renderer
const canvas = document.createElement("canvas");
canvas.id = "gl";
document.body.appendChild(canvas);
// Antialiasing = "settle AA" (PROJECT_NOTES §32.5). Measured on a GPU shared with other busy apps: ANY 4x MSAA
// (multisampled canvas, or a multisampled render target) cost 6-12 fps of the 60 while moving, even with an EMPTY
// scene (control 48-52 fps vs 59.5 without). So frames drawn WHILE MOVING go straight to a single-sampled canvas
// (motion hides the stair-steps), and the frame where the view comes to rest (+ the slow ambient frames) is drawn
// into a 4x MSAA render target and copied: a still view is always antialiased, motion keeps the 60 fps.
// The target is flagged like an XR target, so every material tone-maps and sRGB-encodes in its own shader exactly
// as on the canvas: the copy is byte-identical to drawing on the canvas, only the edges change.
// On a Retina canvas (DPR >= 1.75) the pixels are small already: no AA (4x samples on 4x the pixels missed vsync).
// aa=settle (default at 1x) | rt (MSAA target on every frame) | 1 (multisampled canvas, the v1 path) | 0 (none).
const AA_Q = Q.get("aa");
const AA_MODE = AA_Q === "1" ? "canvas" : AA_Q === "0" ? "off" : AA_Q === "rt" ? "rt" : AA_Q === "settle" ? "settle"
  : (window.devicePixelRatio || 1) < 1.75 ? "settle" : "off";

// ------------------------------------------------------------------------------------------------ bridge
// Set up BEFORE the renderer: when WebGL is missing the module stops at the renderer below, and the app must still
// hear the "error" event (-> view.failed -> the 2D fallback). The bridge used to be declared after the renderer, so
// fail("webgl") hit it uninitialised (ReferenceError) and the app waited on a blank view (release audit, §32.10).
let bridge = null;
let renderer;
function emit(kind, data) {
  const msg = JSON.stringify({ kind, ...data });
  if (bridge) bridge.jsEvent(msg);
  window.dispatchEvent(new CustomEvent("dsh", { detail: { kind, ...data } }));
}
function fail(code, message) {
  S.error = { code, message };
  console.error("[dsh3d]", code, message);
  emit("error", { code, message });
}
if (window.qt && window.QWebChannel) {
  new QWebChannel(window.qt.webChannelTransport, (ch) => {
    bridge = ch.objects.bridge;
    // no renderer = the module stopped early (no WebGL): report it, ignore state/commands
    bridge.state.connect((s) => { if (renderer) enqueue(s); });
    bridge.command.connect((s) => { if (!renderer) return; const c = JSON.parse(s); command(c.cmd, c); });
    if (S.ready) emit("ready", info());
    else if (S.error) emit("error", S.error);
  });
}

try {
  renderer = new THREE.WebGLRenderer({ canvas, antialias: AA_MODE === "canvas", alpha: true, premultipliedAlpha: true,
                                       powerPreference: "high-performance" });
} catch (e) {
  fail("webgl", String(e && e.message ? e.message : e));
  throw e;
}
S.pixelRatio = 0; // 0 = automatic (pickPixelRatio); a number = forced (bench)
renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
renderer.setClearColor(0x000000, 0);
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.toneMapping = THREE.NeutralToneMapping; // = Blender "Khronos PBR Neutral" used for the check sheet
renderer.toneMappingExposure = 1.0;

const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(30, 1, 0.004, 5);
camera.layers.enable(FX_LAYER);
const emptyScene = new THREE.Scene();

// ------------------------------------------------------------------------------------------------ draw (+ MSAA)
let msaa = null;
const _dbs = new THREE.Vector2();
const copyCam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
const copyMat = new THREE.ShaderMaterial({
  uniforms: { t: { value: null } },
  vertexShader: "varying vec2 vUv; void main() { vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }",
  fragmentShader: "uniform sampler2D t; varying vec2 vUv; void main() { gl_FragColor = texture2D(t, vUv); }",
  depthTest: false, depthWrite: false, blending: THREE.NoBlending, toneMapped: false,
});
const copyScene = new THREE.Scene();
{
  const q = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), copyMat);
  q.frustumCulled = false;
  copyScene.add(q);
}
let lastDrawAA = false;
const sceneInfo = { calls: 0, triangles: 0 }; // of the scene pass (renderer.info is reset by the copy pass)
function noteInfo() { sceneInfo.calls = renderer.info.render.calls; sceneInfo.triangles = renderer.info.render.triangles; }
function draw(sc = scene, quality = true) {
  lastDrawAA = AA_MODE === "rt" || (AA_MODE === "settle" && quality);
  if (!lastDrawAA) { renderer.render(sc, camera); noteInfo(); return; }
  const s = renderer.getDrawingBufferSize(_dbs);
  if (!msaa) {
    msaa = new THREE.WebGLRenderTarget(s.x, s.y, { samples: 4, type: THREE.UnsignedByteType,
                                                    colorSpace: THREE.SRGBColorSpace, depthBuffer: true });
    msaa.texture.internalFormat = "RGBA8"; // sRGB-encoded bytes in plain storage (as the canvas holds them)
    msaa.texture.generateMipmaps = false;
    msaa.isXRRenderTarget = true; // materials tone-map + encode in-shader, like rendering to the canvas
  } else if (msaa.width !== s.x || msaa.height !== s.y) msaa.setSize(s.x, s.y);
  renderer.setRenderTarget(msaa);
  renderer.render(sc, camera);
  noteInfo();
  renderer.setRenderTarget(null);
  copyMat.uniforms.t.value = msaa.texture;
  renderer.render(copyScene, copyCam);
}
const fxGroup = new THREE.Group();
scene.add(fxGroup);
// the studio light: environment (baked on change only) + key/rim directional lights + the drag orb (studio.js)
const studio = new StudioLight(renderer, scene, fxGroup);
// The soft accent: a cone from the light's own side (the studio key's direction, so it follows the light handle), aimed a
// little off the controller's centre so the light falls off gently across it (brighter on the light's side, softer on the
// far one) and the controller has form. No distance decay, no shadow map: a few percent on top of the studio key.
// The drop shadow (stage.js) projects along the same direction.
const ACCENT = { dark: 0.42, light: 0.3 };
const ACCENT_R = 0.37; // m from the controller
const accent = new THREE.SpotLight(0xffffff, ACCENT.dark, 0, 0.5, 1, 0);
scene.add(accent, accent.target);
function syncLight() { // from the studio light's eased position: runs on frames where it moved (and once at load)
  const d = studio.keyDir, h = Math.max(1e-4, Math.hypot(d.x, d.z));
  accent.position.copy(d).multiplyScalar(ACCENT_R);
  accent.target.position.set((d.x / h) * 0.036, 0, (d.z / h) * 0.036);
  accent.intensity = ACCENT[S.theme] * Math.min(1.2, studio.cur.intensity);
  if (shadow) shadow.setLight(d);
}

let model = null, rig = null, lights = null, touch = null, ripples = null, shadow = null, trig = null;
let colours = null;
const tiltQ = new THREE.Quaternion(), tiltTarget = new THREE.Quaternion(), tiltRef = new THREE.Quaternion();
const idleQ = new THREE.Quaternion(), rollQ = new THREE.Quaternion(), poseQ = new THREE.Quaternion();
const euler = new THREE.Euler(), Z_AXIS = new THREE.Vector3(0, 0, 1), _v = new THREE.Vector3(), _v2 = new THREE.Vector3();
let lastPayload = null, lastInputKey = "", lastActivity = performance.now() / 1000, idleW = 0;
let userEnd = 0;

const camRig = new CameraRig(camera, canvas, () => activity());
camRig.controls.addEventListener("change", () => invalidate());
camRig.controls.addEventListener("end", () => { userEnd = performance.now() / 1000; activity(); });

// ------------------------------------------------------------------------------------------------ context loss
// three.js keeps a lost context restorable (it calls preventDefault). Restored: the GPU-side content is gone, so the
// studio environment and the contact shadow are re-rendered. Not restored within CONTEXT_LOST_FAIL_S: "error"
// (-> view.failed -> the app shows the 2D fallback) instead of a frozen or blank view.
const CONTEXT_LOST_FAIL_S = 3;
let lostTimer = 0;
canvas.addEventListener("webglcontextlost", () => {
  S.contextLost = true;
  clearTimeout(lostTimer);
  lostTimer = setTimeout(() => { if (S.contextLost) fail("context", "WebGL context lost and not restored"); },
                         CONTEXT_LOST_FAIL_S * 1000);
});
canvas.addEventListener("webglcontextrestored", () => {
  S.contextLost = false;
  clearTimeout(lostTimer);
  studio.bake();
  if (shadow && model) shadow.maybeUpdate(model, tiltQ, 0, true);
  invalidate();
});

// ------------------------------------------------------------------------------------------------ input clock
// Payload "t" (ms, Python's monotonic clock) -> page time. offset = the smallest (arrival - t) seen, i.e. the
// fastest delivery; it relaxes upward by 1 ms/s so a clock drift can't pin it. Render lag = about one payload
// interval + the delivery jitter, so the sample after the render time has normally arrived already.
const clock = { off: null, lastArr: 0, lastT: null, iv: VSYNC_MS, jit: 1.5 };
function sampleTime(p, arrival) {
  if (typeof p.t !== "number") return arrival;
  const o = arrival - p.t;
  if (clock.off === null) clock.off = o;
  else clock.off = Math.min(o, clock.off + Math.max(0, arrival - clock.lastArr) * 0.001);
  clock.jit += (Math.min(25, o - clock.off) - clock.jit) * 0.05;
  if (clock.lastT !== null) {
    const d = p.t - clock.lastT;
    if (d > 2 && d < 50) clock.iv += (d - clock.iv) * 0.08;
  }
  clock.lastT = p.t;
  clock.lastArr = arrival;
  return p.t + clock.off;
}
const renderLag = () => Math.min(45, Math.max(10, clock.iv + 2 * clock.jit + 1.5));

// Arriving payloads are queued (JSON strings or objects) and applied at the start of the next frame.
const queue = [];
function enqueue(p) {
  queue.push([p, performance.now()]);
  if (queue.length > 12) queue.splice(0, queue.length - 12);
  invalidate();
}

// ------------------------------------------------------------------------------------------------ load
function setTheme(mode) {
  S.theme = mode === "light" ? "light" : "dark";
  studio.setTheme(S.theme); // re-bakes the studio environment for this stage
  bg.setTheme(S.theme);
  renderer.toneMappingExposure = S.theme === "light" ? 1.0 : 1.05;
  document.documentElement.dataset.theme = S.theme;
  if (lights) lights.setTheme(S.theme);
  if (touch) touch.setTheme(S.theme);
  if (shadow) shadow.setStyle(S.theme);
  syncLight();
  if (trig) trig.theme = S.theme;
  invalidate();
}

const t0 = performance.now();
new GLTFLoader().load(MODEL_URL, (gltf) => {
  model = gltf.scene.getObjectByName("dualsense") || gltf.scene;
  scene.add(gltf.scene);
  whiteBalance(model);
  anisotropy(model);
  S.glassCaps = glassifyModel(model); // face-button + D-pad caps: full-strength glass highlights (glass.js)
  S.capLinerTrim = trimCapLiners(model); // no dark liner inside a face-button cap (circle ghosting, §32.14)
  gltf.scene.updateMatrixWorld(true);
  lights = new Lights(model); // first: marks the light meshes so the rig's highlight skips them
  rig = new Rig(model);
  trig = new TriggerFX(rig, model);
  touch = new TouchDots(model, model.getObjectByName("touchpad"));
  ripples = new Ripples(model, fxGroup);
  shadow = new ContactShadow(renderer, scene, { floorY: FLOOR_Y });
  syncLight(); // the shadow and the accent start at the studio light's position
  colours = new Colourways(model, renderer, scene, camera, { onChange: (name) => emit("colourway", { name }) });
  model.userData.restPos = model.position.clone();
  setTheme(S.theme);
  applyMotionPrefs();
  prewarm();
  shadow.maybeUpdate(model, tiltQ, 0, true);
  S.ready = true;
  S.loadMs = Math.round(performance.now() - t0);
  if (lastPayload) enqueue(lastPayload);
  resize();
  emit("ready", info());
}, undefined, (err) => fail("load", String(err && err.message ? err.message : err)));

// Compile every shader up front, including the FX that start hidden (glows, ripples, bands, arms, x-ray): the first
// time each would appear it would otherwise compile mid-animation and drop frames.
function prewarm() {
  const hidden = [];
  scene.traverse((o) => { if (!o.visible) { hidden.push(o); o.visible = true; } });
  const mech = trig.mechanism;
  trig.setMechanism(true);
  renderer.compile(scene, camera);
  trig.setMechanism(false);
  renderer.compile(scene, camera);
  trig.setMechanism(mech);
  for (const o of hidden) o.visible = false;
  if (rig) for (const a of rig.arms) a.visible = rig.mechanism;
  // the settle-AA path too: allocate the MSAA target and compile the copy shader now, not on the first still frame
  draw(scene, true);
}

// The Sketchfab base's albedo whites are lilac (brightest quartile sRGB 232/226/238 in 1011/1002_baseColor, 223/219/227
// in 1001). Glacier White is a neutral, faintly cool white, so for models that are NOT corrected at build time the
// viewer multiplies the base textures back to neutral (linear factors). Models whose root extras say
// `white_balanced: true` ship corrected textures and are left alone.
const WHITE_BALANCE = [1.0, 1.058, 0.965];
// Face-button liners (session 17, PROJECT_NOTES §32.14). Each face button carries its own dark liner (material
// well_dark): the skirt OUTSIDE the cap (r 5.31-5.46 mm about the press axis) that hides the gap when pressed. The
// build leaves btn_circle's liner with extra fragments INSIDE the cap footprint (r 3.46-4.80 mm, core r <= 4.78),
// ~50 of them lying on the symbol core's side wall: 67 tris / 19.6 mm2 are visible from above at rest (triangle,
// square, cross: 0), seen as dark streaks ghosting through the clear rim at every press level. A liner never belongs
// inside its own cap, so any liner triangle whose centroid is within CAP_CLEAR x the core's radius is dropped.
const SKIRT_NODES = /^btn_(circle|triangle|square|cross)$/;
const CAP_CLEAR = 1.03;
function trimCapLiners(root) {
  root.updateMatrixWorld(true);
  const out = {};
  const c = new THREE.Vector3(), p = new THREE.Vector3(), q = new THREE.Vector3(), v = new THREE.Vector3();
  const t0 = new THREE.Vector3(), t1 = new THREE.Vector3(), t2 = new THREE.Vector3();
  root.traverse((b) => {
    const m = b.userData && b.userData.motion;
    if (!SKIRT_NODES.test(b.name || "") || !m || !m.axis) return;
    const ax = new THREE.Vector3(m.axis[0], m.axis[1], m.axis[2]).transformDirection(b.matrixWorld);
    const cores = [], liners = [];
    b.traverse((o) => {
      if (!o.isMesh || !o.material) return;
      if (o.material.name === "face_button_core") cores.push(o);
      else if (o.material.name === "well_dark") liners.push(o);
    });
    if (!cores.length || !liners.length) return;
    const box = new THREE.Box3();
    for (const o of cores) box.expandByObject(o);
    box.getCenter(c);
    const rad = (w) => { p.copy(w).sub(c); return p.sub(q.copy(ax).multiplyScalar(p.dot(ax))).length(); };
    let R = 0;
    for (const o of cores) {
      const P = o.geometry.attributes.position;
      for (let i = 0; i < P.count; i++) R = Math.max(R, rad(v.fromBufferAttribute(P, i).applyMatrix4(o.matrixWorld)));
    }
    let cut = 0;
    for (const o of liners) {
      const g = o.geometry, P = g.attributes.position;
      const idx = g.index ? Array.from(g.index.array) : Array.from({ length: P.count }, (_, i) => i);
      const keep = [];
      for (let t = 0; t < idx.length; t += 3) {
        t0.fromBufferAttribute(P, idx[t]); t1.fromBufferAttribute(P, idx[t + 1]); t2.fromBufferAttribute(P, idx[t + 2]);
        v.copy(t0).add(t1).add(t2).multiplyScalar(1 / 3).applyMatrix4(o.matrixWorld);
        if (rad(v) < R * CAP_CLEAR) cut++;
        else keep.push(idx[t], idx[t + 1], idx[t + 2]);
      }
      if (keep.length < idx.length) g.setIndex(keep);
    }
    out[b.name] = cut;
  });
  return out;
}

// v9c: the rear-edge SONY wordmark lives in base_back_1002's colour map and is seen at a grazing angle; anisotropic
// filtering keeps it sharp (one sampler state per texture, no extra draw calls).
function anisotropy(root) {
  const a = Math.min(8, renderer.capabilities.getMaxAnisotropy());
  const done = new Set();
  root.traverse((o) => {
    if (!o.isMesh) return;
    for (const m of (Array.isArray(o.material) ? o.material : [o.material])) {
      if (!m || !m.map || done.has(m.map)) continue;
      done.add(m.map); m.map.anisotropy = a; m.map.needsUpdate = true;
    }
  });
  S.anisotropy = a;
}

function whiteBalance(root) {
  if (root.userData && root.userData.white_balanced === true) { S.whiteBalance = "model (white_balanced)"; return; }
  S.whiteBalance = "viewer fallback";
  const done = new Set();
  root.traverse((o) => {
    if (!o.isMesh) return;
    const m = o.material;
    if (done.has(m) || !/^base_/.test(m.name || "") || !m.map) return;
    done.add(m);
    m.color.setRGB(m.color.r * WHITE_BALANCE[0], m.color.g * WHITE_BALANCE[1], m.color.b * WHITE_BALANCE[2]);
  });
}

function info() {
  let tris = 0, meshes = 0;
  if (model) model.traverse((o) => { if (o.isMesh) { meshes++; tris += (o.geometry.index ? o.geometry.index.count : o.geometry.attributes.position.count) / 3; } });
  const gl = renderer.getContext(), dbg = gl.getExtension("WEBGL_debug_renderer_info");
  return {
    three: THREE.REVISION, loadMs: S.loadMs, meshes, triangles: Math.round(tris),
    fields: rig ? rig.fields() : [], presets: Object.keys(PRESETS),
    gpu: dbg ? gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER),
    webgl2: renderer.capabilities.isWebGL2,
    arms: rig ? rig.arms.map((a) => a.name) : [], triggerFx: trig ? trig.ok : false,
    whiteBalance: S.whiteBalance, lights: lights ? lights.info : null, antialias: AA_MODE,
    devicePixelRatio: window.devicePixelRatio || 1, pixelRatio: renderer.getPixelRatio(),
    colourway: colours ? colours.current : null, colourwayGroups: colours ? colours.groups() : null,
    contractOverrides: rig ? rig.overrides : null, glassCaps: S.glassCaps ?? 0, capLinerTrim: S.capLinerTrim ?? null,
    studioLight: studio.value(), studioPresets: Object.keys(STUDIO_PRESETS),
    studioBakes: { count: studio.bakes, avgMs: +(studio.bakeMs / Math.max(1, studio.bakes)).toFixed(2) },
  };
}

// ------------------------------------------------------------------------------------------------ state
function inputKey(p) {
  // the parts of the payload that mean "someone is using the controller" (lights/theme changes don't wake idle)
  return JSON.stringify([p.buttons, p.left_x >> 3, p.left_y >> 3, p.right_x >> 3, p.right_y >> 3, p.l2 >> 3, p.r2 >> 3,
                         p.touch, p.live]);
}

// Apply everything queued since the last frame. Every payload feeds the rig (its analog samples keep their own
// times, a tap shorter than a frame still presses); the rest only needs the newest payload.
function drainQueue() {
  if (!queue.length) return false;
  let last = null;
  for (const [raw, arrival] of queue) {
    let p = raw;
    if (typeof raw === "string") { try { p = JSON.parse(raw); } catch { continue; } }
    if (!p) continue;
    last = p;
    if (model) rig.input(p, sampleTime(p, arrival));
  }
  queue.length = 0;
  if (!last) return false;
  lastPayload = last;
  if (!model) return false;
  applyLatest(last);
  return true;
}

function applyLatest(p) {
  if (p.theme && p.theme !== S.theme) setTheme(p.theme);
  lights.input(p);
  touch.input(p);
  ripples.input(p);
  trig.input(p);
  const key = inputKey(p);
  if (key !== lastInputKey) { lastInputKey = key; activity(); }
  // tilt: rotate the model so its measured gravity vector points down (no yaw: the accelerometer can't see it)
  const tiltLive = !!(S.tiltEnabled && p.live !== false && p.tilt);
  if (tiltLive) {
    const g = _v.set(p.tilt.ax, p.tilt.ay, p.tilt.az);
    if (g.lengthSq() > 0.04) {
      tiltTarget.setFromUnitVectors(g.normalize(), _v2.set(0, 1, 0)).premultiply(tiltRef);
      const ang = 2 * Math.acos(Math.min(1, Math.abs(tiltTarget.w)));
      if (ang > TILT_MAX) tiltTarget.slerp(new THREE.Quaternion(), 1 - TILT_MAX / ang);
    }
  } else tiltTarget.identity();
}

function activity() {
  lastActivity = performance.now() / 1000;
  invalidate();
}

function applyMotionPrefs() {
  if (lights) lights.reduced = S.reducedMotion;
  if (ripples) ripples.reduced = S.reducedMotion;
  if (trig) trig.reduced = S.reducedMotion;
  bg.redraw(); // the wave layers hold still (or move again)
}

// ------------------------------------------------------------------------------------------------ loop
// One chain: rafId is only ever set by request(); a frame in progress only marks `again`.
let rafId = 0, timerId = 0, timerDue = 0, inFrame = false, again = false, lastT = 0, contNext = false;
const stats = { frames: 0, renderMs: 0, since: performance.now(), fast: 0, slow: 0 };
const LOG_N = 4096; // frame log: rAF time, continuation flag (the previous frame asked for this one), work ms
const flog = { t: new Float64Array(LOG_N), cont: new Uint8Array(LOG_N), work: new Float32Array(LOG_N), n: 0 };

function invalidate() {
  if (S.paused) return;
  if (inFrame) { again = true; return; }
  request(capDelay());
}
// With a cap below the display rate, a frame may start no sooner than 1/maxFps after the previous one (minus a few
// ms so the timer lands before the vsync it aims for). Without this, every 60 Hz payload woke a frame at once.
let lastFrameWall = 0;
function capDelay() {
  if (S.maxFps >= 58) return 0;
  return Math.max(0, lastFrameWall + 1000 / S.maxFps - 5 - performance.now());
}
function request(delayMs) {
  if (S.paused || rafId) return;
  if (delayMs > 0) {
    const due = performance.now() + delayMs;
    if (timerId && timerDue <= due) return;
    if (timerId) clearTimeout(timerId);
    timerDue = due;
    timerId = setTimeout(() => { timerId = 0; request(0); }, delayMs);
    return;
  }
  if (timerId) { clearTimeout(timerId); timerId = 0; }
  rafId = requestAnimationFrame(frame);
}

// One bad frame must never stop the viewer: an exception inside frame() used to leave `inFrame` set, after which every
// invalidate() only marked "again" and the loop never ran again (a frozen controller). Now the error is reported once
// (console + the "error" event's frameError) and the loop goes on.
// How much of the floor (and the shadow on it) the camera can see: 1 from anywhere above it (the home view looks straight
// down on it, so the drop shadow is behind the controller, offset), fading out as the camera drops to the floor's level
// and 0 below it (the back view looks up from under the floor; the shadow quad is one-sided anyway).
const _fy = FLOOR_Y;
function shadowVisibility() {
  const y = camera.position.y;
  const k = THREE.MathUtils.clamp((y - (_fy - 0.01)) / 0.07, 0, 1);
  return k * k * (3 - 2 * k);
}

// What the page tells the app about the camera, so the rest of the UI can answer it: "zoom" (0 = home framing .. 1 =
// close up, ~25 Hz while it changes, exact value when it settles) and "moving" (a drag, a fly-to or the glide after it;
// the app pauses the ambient waves while it is true, so every frame goes to the controller).
const camNote = { eng: 0, sentEng: -1, sentAt: 0, moving: false, movingSince: 0 };
function noteCamera(t, fast) {
  const eng = camRig.engagement();
  camNote.eng = eng;
  const settled = !fast && !again;
  if (Math.abs(eng - camNote.sentEng) > 0.01 && (settled || t - camNote.sentAt > 0.04)) {
    camNote.sentEng = eng;
    camNote.sentAt = t;
    emit("zoom", { level: +eng.toFixed(3) });
  }
  const moving = !!(camRig.fly || camRig.user || (t - userEnd < 0.8 && camRig.controls.enableDamping));
  if (moving !== camNote.moving) {
    camNote.moving = moving;
    S.camMoving = moving;
    if (moving) bg.pause(); else bg.resume(); // the waves hold still while the camera moves (every frame is the controller's)
    emit("moving", { on: moving });
  }
}

// The entrance (see reveal): pose offsets that ease to zero. Ease-out quart: a quick rise, a long soft settle.
const ENTER = { on: false, t0: 0, dur: 2 };
let enterFade = 1;
const enterQ = new THREE.Quaternion(), enterE = new THREE.Euler();

let frameErrors = 0;
function frame(nowMs) {
  try {
    frameBody(nowMs);
  } catch (e) {
    inFrame = false;
    if (frameErrors++ < 3) {
      console.error("[dsh3d] frame", e && e.stack ? e.stack : e);
      emit("frameError", { message: String(e && e.message ? e.message : e), count: frameErrors });
    }
    request(50); // keep going (throttled while something keeps throwing)
  }
}
function frameBody(nowMs) {
  rafId = 0;
  if (S.paused || !model) { contNext = false; return; }
  inFrame = true;
  again = false;
  const w0 = performance.now();
  lastFrameWall = w0;
  const cont = contNext;
  if (resumeAt) { resumeLog.push(+(w0 - resumeAt).toFixed(1)); resumeAt = 0; }
  const now = nowMs / 1000;
  const dt = lastT ? Math.min(0.1, Math.max(0.0005, now - lastT)) : VSYNC_MS / 1000;
  lastT = now;
  const t = w0 / 1000;
  let fast = false, slow = false, slowMotion = false;

  drainQueue();
  const tRender = w0 - renderLag();
  if (trig.update(dt, t)) fast = true; // before the rig: it sets the triggers' extra angle (kick, buzz)
  if (rig.update(dt, tRender)) fast = true;
  const [lf, ls] = lights.update(dt, t);
  fast ||= lf; slow ||= ls;
  if (ledTraceBuf) ledTraceBuf.push([+(w0).toFixed(1), ...lights.players.map((l) => +(l.cur.r * l.k).toFixed(4))]);
  if (touch.update(dt)) fast = true;
  if (colours.update(dt)) fast = true;
  if (studio.update(dt)) { fast = true; syncLight(); } // eases toward its target; bakes the env only on a frame where it moved
  if (ripples.update(dt, t)) fast = true;

  // idle: a slow float after a quiet spell (never with reduced motion), for IDLE_FLOAT_MAX_S, then stillness
  const quiet = t - lastActivity;
  const idleWanted = S.idleEnabled && !S.reducedMotion && !camRig.user && quiet > IDLE_AFTER_S &&
                     quiet < IDLE_AFTER_S + IDLE_FLOAT_MAX_S;
  const idleTarget = idleWanted ? 1 : 0;
  if (idleW !== idleTarget) {
    idleW = idleTarget > idleW ? Math.min(1, idleW + dt / 1.6) : Math.max(0, idleW - dt / 0.45);
    fast = true;
  }
  camRig.controls.autoRotate = S.autoRotate && idleW > 0.5;
  if (idleW > 0) { slow = true; slowMotion = true; }

  // root pose = tilt (eased) · idle sway · rumble roll (about the quieter grip); position = rest + float + buzz
  const tiltMoving = 1 - Math.abs(tiltQ.dot(tiltTarget)) > 1e-9;
  if (tiltMoving) { tiltQ.slerp(tiltTarget, 1 - Math.exp(-dt / 0.09)); fast = true; }
  const w = idleW * idleW * (3 - 2 * idleW);
  euler.set(w * 0.035 * Math.sin(t * 0.55), w * 0.09 * Math.sin(t * 0.39), w * 0.02 * Math.sin(t * 0.47 + 1));
  idleQ.setFromEuler(euler);
  rollQ.setFromAxisAngle(Z_AXIS, ripples.roll);
  poseQ.copy(tiltQ).multiply(idleQ);
  model.quaternion.copy(poseQ).multiply(rollQ);
  // rotate about the pivot: offset = poseQ · (pivot - roll · pivot)
  _v.copy(ripples.pivot).sub(_v2.copy(ripples.pivot).applyQuaternion(rollQ)).applyQuaternion(poseQ);
  model.position.copy(model.userData.restPos).add(ripples.buzz).add(_v);
  model.position.y += w * 0.0016 * Math.sin(t * 0.9);
  if (ENTER.on) {
    const x = Math.min(1, (t - ENTER.t0) / ENTER.dur), e = 1 - Math.pow(1 - x, 4), r = 1 - e;
    enterFade = Math.min(1, x / 0.5);
    enterQ.setFromEuler(enterE.set(0.5 * r, -0.2 * r, 0.25 * r)); // turned away a little, settling to straight on
    model.quaternion.premultiply(enterQ);
    model.position.y -= 0.02 * r; // further from the camera, coming up to it
    model.position.z += 0.018 * r; // and rising on screen (the face looks up: screen-up is -z)
    fast = true;
    if (x >= 1) { ENTER.on = false; enterFade = 1; emit("entered", {}); }
  }
  // the shadow is re-rendered only when the TILT changes; the idle sway just turns the shadow plane (no extra pass)
  if (shadow.maybeUpdate(model, tiltQ, t)) fast = true;
  shadow.plane.rotation.z = euler.y;
  const dy = model.position.y - model.userData.restPos.y;
  // the drop shadow answers to every camera pose (it is a real projection onto the floor); it comes in with the entrance
  const sk = shadowVisibility() * enterFade;
  shadow.setVisible(sk * (1 - (0.12 * dy) / 0.0016));

  if (frameUpdate(dt)) fast = true;
  if (camRig.update(dt)) {
    // auto-rotate alone is slow ambient motion; fly-to, dragging and the damping after a drag are full rate
    if (camRig.fly || camRig.user || t - userEnd < 1.5 || !camRig.controls.autoRotate) fast = true;
    else { slow = true; slowMotion = true; }
  }
  if (queue.length) fast = true; // something arrived while this frame ran
  noteCamera(t, fast);

  const r0 = performance.now();
  // settle AA: a frame that will be followed by another full-rate frame is drawn single-sampled; the frame the loop
  // stops on (and slow ambient frames) is antialiased. benchEmpty = control: same loop and compositing, no 3D.
  // v4: slow MOTION frames (idle float, auto-rotate) skip the settle-AA pass too (the slow sway hides the steps, and
  // the MSAA resolve + copy was most of their cost); a still frame and a pulse-only frame (still geometry) keep AA
  draw(S.benchEmpty ? emptyScene : scene, !(fast || again || queue.length || slowMotion));
  const r1 = performance.now();
  stats.renderMs += r1 - r0;
  stats.frames++;
  if (fast) stats.fast++; else if (slow) stats.slow++;
  const i = flog.n++ % LOG_N;
  flog.t[i] = nowMs; flog.cont[i] = cont ? 1 : 0; flog.work[i] = r1 - w0;
  inFrame = false;

  if (fast || again) {
    contNext = fast && S.maxFps >= 58;
    request(capDelay());
  } else if (slow) {
    contNext = false;
    request(Math.max(0, 1000 / AMBIENT_FPS - 6));
  } else {
    contNext = false;
    lastT = 0;
    // wake up exactly when idle should begin
    if (S.idleEnabled && !S.reducedMotion && idleW === 0 && t - lastActivity < IDLE_AFTER_S) {
      request(Math.max(50, (IDLE_AFTER_S - (t - lastActivity) + 0.05) * 1000));
    }
  }
}

// Framing. The view is the whole window (it sits behind the page's own UI), so "centred" means centred in the window:
// the controller's front footprint fills FRAME.fill of the frame rectangle (cx, cy = its centre, w, h = its size, all as
// fractions of the canvas). camera.zoom does the fitting (uniform, so every preset keeps its own composition) and
// setViewOffset the centring; both ease, so a window resize or the check results stepping the hero back glide.
const FRONT_W = 0.168, FRONT_H = 0.112; // m: the controller seen from the front, triggers included
// maxH: the tallest the controller may be, as a fraction of the view's height (0 = no limit): centred in a tall window it
// would otherwise reach down to the swatches under it.
const FRAME = { cur: { cx: 0.5, cy: 0.5, w: 1, h: 1, fill: 0.5, k: 1, maxH: 0 },
                tgt: { cx: 0.5, cy: 0.5, w: 1, h: 1, fill: 0.5, k: 1, maxH: 0 }, snap: true };
function fitZoom(w, h, f) {
  const visH = 2 * HOME_DISTANCE * Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)), visW = visH * (w / h);
  let z = Math.min((f.fill * f.w) / (FRONT_W / visW), (f.fill * f.h) / (FRONT_H / visH));
  if (f.maxH > 0.05) z = Math.min(z, f.maxH / (FRONT_H / visH));
  return z * f.k;
}
function applyFrame(w = canvas.clientWidth || window.innerWidth, h = canvas.clientHeight || window.innerHeight) {
  const f = FRAME.cur;
  camera.zoom = fitZoom(w, h, f);
  camera.setViewOffset(w, h, -(f.cx - 0.5) * w, -(f.cy - 0.5) * h, w, h);
  camera.updateProjectionMatrix();
}
function frameUpdate(dt) {
  const c = FRAME.cur, t = FRAME.tgt;
  if (FRAME.snap) { Object.assign(c, t); FRAME.snap = false; applyFrame(); return true; }
  const k = 1 - Math.exp(-dt / 0.16);
  let moving = false;
  for (const key of ["cx", "cy", "w", "h", "fill", "k", "maxH"]) {
    const d = t[key] - c[key];
    if (Math.abs(d) < 0.0006) { if (d !== 0) { c[key] = t[key]; moving = true; } continue; }
    c[key] += d * k;
    moving = true;
  }
  if (moving) applyFrame();
  return moving;
}
// Drawing-buffer budget: a full-window canvas on a Retina display is millions of pixels. Above ~4 MP the pixel ratio
// comes down a little (1.8 on a 2880 x 1800 buffer): invisible on a lit surface, a fifth fewer fragments per frame.
const PIXEL_BUDGET = 4.0e6;
function pickPixelRatio(w, h) {
  if (S.pixelRatio > 0) return S.pixelRatio;
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  return Math.max(1, Math.min(dpr, Math.sqrt(PIXEL_BUDGET / Math.max(1, w * h))));
}
function resize() {
  const w = Math.max(1, window.innerWidth), h = Math.max(1, window.innerHeight);
  renderer.setPixelRatio(pickPixelRatio(w, h));
  renderer.setSize(w, h, false);
  camera.aspect = w / h;
  camera.fov = 30;
  FRAME.snap = false;
  applyFrame(w, h);
  invalidate();
}
window.addEventListener("resize", resize);
resize();
// hide/show: the time from "visible again" to the first drawn frame (bench: resume latency)
let resumeAt = 0;
const resumeLog = [];
document.addEventListener("visibilitychange", () => { if (!document.hidden) { resumeAt = performance.now(); invalidate(); } });

const credit = initCredit({ theme: () => S.theme, openUrl: (url) => {
  if (bridge) emit("openUrl", { url });
  else window.open(url, "_blank", "noopener");
} });

// Which preset the camera is at, for the app's pill ("Front", ..., "Free view" once a drag or a zoom has moved it).
let viewName = DEFAULT_PRESET;
function noteView(name) { if (name !== viewName) { viewName = name; emit("view", { name }); } }
{
  const from = new THREE.Vector3();
  camRig.controls.addEventListener("start", () => from.copy(camera.position));
  camRig.controls.addEventListener("end", () => { if (camera.position.distanceTo(from) > 0.002) noteView("free"); });
}
canvas.addEventListener("dblclick", (e) => { if (!e.altKey) command("preset", { name: DEFAULT_PRESET, seconds: 0.7 }); });

// The opening: the canvas is invisible (html.pre) until "reveal"; then it fades in (CSS) while the camera eases in
// from a touch further out. Reduced motion: no ease, it is simply there.
function reveal(seconds = 1.4) {
  const first = document.documentElement.classList.contains("pre");
  // the controller's entrance: it fades in over the first ~60 % while it rises and turns up to the camera, then settles
  // straight and front-facing (frameBody, ENTER)
  document.documentElement.style.setProperty("--reveal", S.reducedMotion ? "0s" : `${(seconds * 0.6).toFixed(2)}s`);
  if (first && !S.reducedMotion) { ENTER.on = true; ENTER.t0 = performance.now() / 1000; ENTER.dur = seconds; enterFade = 0; }
  document.documentElement.classList.remove("pre");
  bg.fadeIn();
  invalidate();
  return true;
}

// ------------------------------------------------------------------------------------------------ commands
function command(cmd, a = {}) {
  switch (cmd) {
    case "preset": {
      const ok = camRig.flyTo(a.name, a.animate === false || S.reducedMotion ? 0 : a.seconds ?? 0.6);
      if (ok) noteView(a.name);
      activity();
      return ok;
    }
    case "reveal": return reveal(+a.seconds || 1.4);
    // a wheel the app received over the empty page (it hands the view's mouse input over): dy < 0 zooms in
    case "wheel":
      canvas.dispatchEvent(new WheelEvent("wheel", { deltaY: +a.dy || 0, deltaMode: 0, clientX: +a.x || 0, clientY: +a.y || 0,
                                                     bubbles: true, cancelable: true }));
      return true;
    // leaving / entering the Overview: the controller fades (CSS), the app hides the view once it has
    case "lines": { // the opening titles hand their lines over to these (ui/intro.py); "linesStart" = the fade really began
      document.getElementById("bg").addEventListener("transitionstart", () => emit("linesStart", {}), { once: true });
      bg.fadeIn(a.seconds === undefined ? undefined : +a.seconds);
      return true;
    }
    case "waves": bg.setEngaged(a.on); return true; // someone is there / nobody for a while (ui/ambient.py)
    case "away": {
      document.documentElement.style.setProperty("--reveal", S.reducedMotion ? "0s" : `${+a.seconds || 0.35}s`);
      document.documentElement.classList.toggle("away", !!a.on);
      if (!a.on) { bg.resume(); invalidate(); }
      return true;
    }
    // where the controller sits: x, y, w, h of its frame in px of the view, fill = how much of that frame it fills
    case "frame": {
      const W = Math.max(1, canvas.clientWidth), H = Math.max(1, canvas.clientHeight);
      if (a.full) Object.assign(FRAME.tgt, { cx: 0.5, cy: 0.5, w: 1, h: 1, fill: 0.5, maxH: (a.maxH || 0) / H });
      else Object.assign(FRAME.tgt, { cx: (a.x + a.w / 2) / W, cy: (a.y + a.h / 2) / H, w: a.w / W, h: a.h / H,
                                      fill: a.fill ?? 0.8, maxH: 0 });
      if (a.instant || S.reducedMotion) { Object.assign(FRAME.cur, FRAME.tgt); applyFrame(); }
      // (the wave lines do NOT follow the controller: they sit at the window's centre on every page, ui/waves.CENTRE)
      invalidate();
      return true;
    }
    case "camera": camRig.jumpTo(a.pos, a.target); activity(); return true; // exact pose (screenshots)
    case "theme": setTheme(a.mode); return true;
    case "reducedMotion": S.reducedMotion = !!a.on; applyMotionPrefs(); invalidate(); return true;
    case "idle": S.idleEnabled = !!a.on; invalidate(); return true;
    case "autoRotate": S.autoRotate = !!a.on; invalidate(); return true;
    case "tilt": S.tiltEnabled = !!a.on; if (lastPayload) enqueue(lastPayload); return true;
    case "recenterTilt": {
      // the current hand pose becomes "level"
      if (lastPayload && lastPayload.tilt) {
        const g = new THREE.Vector3(lastPayload.tilt.ax, lastPayload.tilt.ay, lastPayload.tilt.az).normalize();
        tiltRef.setFromUnitVectors(g, new THREE.Vector3(0, 1, 0)).invert();
        enqueue(lastPayload);
      }
      return true;
    }
    case "resetTiltReference": tiltRef.identity(); if (lastPayload) enqueue(lastPayload); return true;
    case "highlight": if (rig) rig.setHighlight(+a.strength || 0); invalidate(); return true;
    case "ripples": if (ripples) ripples.enabled = !!a.on; invalidate(); return true;
    case "mechanism": if (trig) trig.setMechanism(!!a.on); invalidate(); return true;
    case "triggerFx": if (trig) trig.enabled = !!a.on; invalidate(); return true;
    case "credit": credit.setMode(a.mode); return true;
    case "studioLight": { // {preset?, azimuth?, elevation?, intensity?, warmth?, instant?}
      try { studio.set(a); } catch (e) { console.warn("[dsh3d] studioLight:", e.message); return false; }
      invalidate();
      emit("studioLight", { ...studio.value(), source: "api" });
      return true;
    }
    case "studioOrb": studio.showOrb(!!a.on); invalidate(); return true; // screenshots / recordings
    case "lightEdit": // the app's Light button: "Move light" on/off (a plain drag moves the light, the ring shows)
      lightDrag.edit = !!a.on;
      canvas.style.cursor = lightDrag.edit ? "grab" : "";
      studio.showOrb(orbWanted(false));
      invalidate();
      return true;
    case "colourway": setColourway(a.preset ?? a.name, !!a.instant); return true;
    case "colourwayPrepare": prepareColourways(a.names || []); return true;
    case "creditOpen": credit.open(a.on !== false); return true; // screenshots / tests
    case "paused":
      S.paused = !!a.on;
      bg.resume();
      if (!S.paused) { resumeAt = performance.now(); }
      if (S.paused) {
        if (rafId) cancelAnimationFrame(rafId);
        if (timerId) clearTimeout(timerId);
        rafId = timerId = 0; lastT = 0; contNext = false;
      } else invalidate();
      return true;
    case "calm": S.calm = !!a.on; bg.resume(); return true; // behind another app (ui/view3d/widget.py set_activity)
    case "idleNow": lastActivity = performance.now() / 1000 - IDLE_AFTER_S - 0.01; invalidate(); return true; // tests
    case "wake": activity(); return true;
    case "benchEmpty": S.benchEmpty = !!a.on; invalidate(); return true; // bench control phase
    case "maxFps": S.maxFps = Math.max(10, Math.min(120, +a.fps || 60)); invalidate(); return true;
    case "pixelRatio": // bench: emulate a Retina canvas on a 1x display (0 = back to the device's)
      S.pixelRatio = +a.ratio > 0 ? +a.ratio : 0;
      resize();
      return true;
    default: console.warn("unknown command", cmd); return false;
  }
}

// ------------------------------------------------------------------------------------------------ colourways
// name -> web/colourways/<name>.json, or a preset object (PROJECT_NOTES §32.5). Unknown names are reported, the look
// stays as it is.
const presetCache = new Map();
async function setColourway(nameOrPreset, instant = false) {
  if (!colours) return false;
  try {
    let preset = nameOrPreset;
    if (typeof preset === "string") {
      const name = preset.replace(/[^a-z0-9_-]/gi, "");
      if (!presetCache.has(name)) {
        const r = await fetch(`colourways/${name}.json`);
        if (!r.ok) throw new Error(`unknown colourway ${name}`);
        presetCache.set(name, await r.json());
      }
      preset = presetCache.get(name);
    }
    const ok = await colours.apply(preset, { instant: instant || S.reducedMotion });
    invalidate();
    return ok;
  } catch (e) {
    console.warn("[dsh3d] colourway", String(e && e.message ? e.message : e));
    emit("colourwayError", { message: String(e && e.message ? e.message : e) });
    return false;
  }
}

// Compile the variants of the shipped presets in the background, one after another, while nothing else switches:
// the first switch to any of them then finds its programs ready (PROJECT_NOTES §32.8). Never blocks a frame:
// compileAsync yields while the driver compiles (KHR_parallel_shader_compile).
async function prepareColourways(names) {
  const t0 = performance.now();
  for (const raw of names) {
    const name = String(raw).replace(/[^a-z0-9_-]/gi, "");
    try {
      if (!presetCache.has(name)) {
        const r = await fetch(`colourways/${name}.json`);
        if (!r.ok) continue;
        presetCache.set(name, await r.json());
      }
      if (colours) await colours.prepare(presetCache.get(name));
    } catch (e) {
      console.warn("[dsh3d] colourway prepare", name, String(e && e.message ? e.message : e));
    }
  }
  S.colourwaysPreparedMs = Math.round(performance.now() - t0);
}

// ------------------------------------------------------------------------------------------------ public API
function snapshot(width, height, pose) {
  // render one frame at an exact size and return a PNG data URL (transparent background).
  // `pose` (optional, tools/social_preview.py only: a product shot): { pos, target, up?, fov?, shift?: [x, y] } sets the
  // camera for this one frame (model metres), bypassing the app's framing; shift moves the picture in the frame
  // (fractions of its width / height). The live camera is put back afterwards.
  const size = renderer.getSize(new THREE.Vector2()), pr = renderer.getPixelRatio(), fov = camera.fov;
  const keep = pose ? { p: camera.position.clone(), u: camera.up.clone(), q: camera.quaternion.clone(),
                        t: camRig.controls.target.clone() } : null;
  renderer.setPixelRatio(1);
  renderer.setSize(width, height, false);
  camera.aspect = width / height;
  camera.fov = 30;
  applyFrame(width, height);
  if (pose) {
    camera.fov = pose.fov || 30;
    camera.up.set(...(pose.up || [0, 1, 0]));
    camera.position.set(...pose.pos);
    camera.lookAt(...pose.target);
    camera.zoom = 1;
    const [sx, sy] = pose.shift || [0, 0];
    camera.setViewOffset(width, height, -sx * width, -sy * height, width, height);
    camera.updateProjectionMatrix();
    camera.updateMatrixWorld(true);
  }
  draw();
  const url = renderer.domElement.toDataURL("image/png");
  renderer.setPixelRatio(pr);
  renderer.setSize(size.x, size.y, false);
  camera.aspect = size.x / size.y;
  camera.fov = fov;
  if (keep) {
    camera.position.copy(keep.p); camera.up.copy(keep.u); camera.quaternion.copy(keep.q);
    camRig.controls.target.copy(keep.t);
  }
  applyFrame(size.x, size.y);
  invalidate();
  return url;
}

function statsNow(reset = false) {
  const nowMs = performance.now(), secs = (nowMs - stats.since) / 1000;
  const r = renderer.info;
  const out = {
    seconds: +secs.toFixed(2), frames: stats.frames, fps: +(stats.frames / Math.max(1e-3, secs)).toFixed(1),
    avgRenderMs: +(stats.renderMs / Math.max(1, stats.frames)).toFixed(3), fastFrames: stats.fast, slowFrames: stats.slow,
    drawCalls: sceneInfo.calls, triangles: sceneInfo.triangles, programs: r.programs ? r.programs.length : 0,
    textures: r.memory.textures, geometries: r.memory.geometries, idle: +idleW.toFixed(2), paused: S.paused,
    preset: camRig.current, pixelRatio: renderer.getPixelRatio(), canvas: [canvas.width, canvas.height],
    renderLagMs: +renderLag().toFixed(1),
  };
  if (reset) { stats.frames = 0; stats.renderMs = 0; stats.fast = 0; stats.slow = 0; stats.since = nowMs; }
  return out;
}

// Frame pacing while animating: intervals between consecutive frames where the second one was requested by the first
// (continuation), i.e. the animation's real frame rate. Dropped = intervals longer than 1.5 vsyncs, counted in
// missed vsyncs. Also: work per frame (JS: apply + update + render submit).
function frameStats(reset = false) {
  const n = Math.min(flog.n, LOG_N), start = flog.n - n, iv = [], work = [];
  for (let k = start + 1; k < flog.n; k++) {
    const i = k % LOG_N, j = (k - 1) % LOG_N;
    if (flog.cont[i]) iv.push(flog.t[i] - flog.t[j]);
  }
  for (let k = start; k < flog.n; k++) work.push(flog.work[k % LOG_N]);
  const pct = (a, p) => { if (!a.length) return null; const s = [...a].sort((x, y) => x - y); return +s[Math.min(s.length - 1, Math.floor((p / 100) * s.length))].toFixed(2); };
  let dropped = 0;
  for (const x of iv) if (x > 1.5 * VSYNC_MS) dropped += Math.round(x / VSYNC_MS) - 1;
  // the worst continuation intervals with the JS work of the frame before and of the late frame itself: a long
  // interval with small work = the compositor/GPU missed the vsync; large work = our own code (or a compile)
  const worst = [];
  for (let k = start + 1; k < flog.n; k++) {
    const i = k % LOG_N, j = (k - 1) % LOG_N;
    if (!flog.cont[i]) continue;
    const ivl = flog.t[i] - flog.t[j];
    if (ivl > 1.5 * VSYNC_MS) worst.push([+ivl.toFixed(1), +flog.work[j].toFixed(1), +flog.work[i].toFixed(1)]);
  }
  worst.sort((a, b) => b[0] - a[0]);
  const bins = [[0, 12], [12, 20], [20, 28], [28, 36], [36, 50], [50, 1e9]], names = ["<12", "12-20", "20-28", "28-36", "36-50", ">=50"];
  const hist = Object.fromEntries(names.map((nm, b) => [nm, iv.filter((x) => x >= bins[b][0] && x < bins[b][1]).length]));
  const sum = iv.reduce((a, b) => a + b, 0);
  const out = { frames: n, animIntervals: iv.length, fpsWhileAnimating: iv.length ? +((1000 * iv.length) / sum).toFixed(1) : 0,
                p50: pct(iv, 50), p95: pct(iv, 95), p99: pct(iv, 99), max: iv.length ? +Math.max(...iv).toFixed(1) : null,
                dropped, droppedPct: iv.length ? +((100 * dropped) / (iv.length + dropped)).toFixed(2) : 0, hist,
                workP50: pct(work, 50), workP95: pct(work, 95), workMax: work.length ? +Math.max(...work).toFixed(1) : null,
                renderLagMs: +renderLag().toFixed(1), worst: worst.slice(0, 6), resumeMs: resumeLog.slice(-8) };
  if (reset) { flog.n = 0; resumeLog.length = 0; }
  return out;
}

// GPU cost of one frame of the current view: GPU timer queries when the driver exposes them, else the wall time of
// render + gl.finish() (an upper bound: includes CPU submit and any wait for other apps on a shared GPU).
async function gpuBench(n = 60) {
  const gl = renderer.getContext();
  const tq = gl.getExtension("EXT_disjoint_timer_query_webgl2");
  const out = { frames: n, timerQuery: !!tq };
  gl.finish();
  let wall = 0;
  for (let i = 0; i < n; i++) {
    const t0 = performance.now();
    draw();
    gl.finish();
    wall += performance.now() - t0;
  }
  out.finishMsPerFrame = +(wall / n).toFixed(3);
  if (tq) {
    const qs = [];
    for (let i = 0; i < Math.min(n, 30); i++) {
      const q = gl.createQuery();
      gl.beginQuery(tq.TIME_ELAPSED_EXT, q);
      draw();
      gl.endQuery(tq.TIME_ELAPSED_EXT);
      qs.push(q);
    }
    gl.finish();
    await new Promise((r) => setTimeout(r, 100));
    const ms = [];
    for (const q of qs) {
      if (gl.getQueryParameter(q, gl.QUERY_RESULT_AVAILABLE) && !gl.getParameter(tq.GPU_DISJOINT_EXT)) {
        ms.push(gl.getQueryParameter(q, gl.QUERY_RESULT) / 1e6);
      }
      gl.deleteQuery(q);
    }
    ms.sort((a, b) => a - b);
    out.gpuMsPerFrame = ms.length ? +(ms.reduce((a, b) => a + b, 0) / ms.length).toFixed(3) : null;
    out.gpuMsMedian = ms.length ? +ms[ms.length >> 1].toFixed(3) : null;
    out.gpuMsMin = ms.length ? +ms[0].toFixed(3) : null;
  }
  out.drawCalls = sceneInfo.calls; out.triangles = sceneInfo.triangles; out.antialias = AA_MODE; out.canvas = [canvas.width, canvas.height];
  invalidate();
  return out;
}

// evidence/tests: per-frame player-LED intensities (linear, 0..1) while on: ledTrace(true) starts, ledTrace(false)
// returns [[t_ms, led0..led4], ...] and stops
let ledTraceBuf = null;
function ledTrace(on) {
  if (on) { ledTraceBuf = []; return true; }
  const out = ledTraceBuf || [];
  ledTraceBuf = null;
  return out;
}

// ------------------------------------------------------------------------------------------------ light drag
// The light handle: a small ring on a dome of radius ORB_R round the controller. It follows the pointer (the pointer's
// ray meets the dome: where the ray hits is where the light goes, so from above the home view the ring is simply under
// the finger: upper left of the controller = a light from the upper left, the middle = straight overhead). It is shown
// and dragged while the app's Light button is in "Move light" mode (command "lightEdit": a plain drag moves the light
// instead of the camera) or while Option/Alt is held (the same, without the button). Option + double-click goes back to
// the current preset's position. The listeners sit on the window in the capture phase, so OrbitControls (on the canvas)
// never sees a light drag. The final position is sent to the app ("studioLight", source "drag"; the app saves it).
const lightDrag = { on: false, id: null, edit: false };
const _ray = new THREE.Raycaster(), _ndc = new THREE.Vector2(), _p1 = new THREE.Vector3(), _p2 = new THREE.Vector3();
function pointerToLight(e) {
  const r = canvas.getBoundingClientRect();
  _ndc.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
  _ray.setFromCamera(_ndc, camera);
  const o = _ray.ray.origin, d = _ray.ray.direction, b = o.dot(d), disc = b * b - (o.lengthSq() - ORB_R * ORB_R);
  if (disc >= 0) { // the ray meets the dome twice: the upper hit is the light's
    const q = Math.sqrt(disc);
    _p1.copy(d).multiplyScalar(-b - q).add(o);
    _p2.copy(d).multiplyScalar(-b + q).add(o);
    if (_p2.y > _p1.y) _p1.copy(_p2);
  } else {
    _p1.copy(d).multiplyScalar(-b).add(o); // pointer outside the dome: the nearest direction
  }
  const len = Math.max(1e-6, _p1.length());
  const el = (Math.asin(Math.min(1, Math.max(-1, _p1.y / len))) * 180) / Math.PI;
  return { azimuth: (Math.atan2(_p1.x, _p1.z) * 180) / Math.PI, elevation: Math.max(5, el) };
}
function moveLight(e) {
  studio.set({ ...pointerToLight(e), drag: true });
  activity();
  invalidate();
}
function orbWanted(alt) { return lightDrag.edit || lightDrag.on || !!alt; }
addEventListener("pointerdown", (e) => {
  if (!(e.altKey || lightDrag.edit) || e.button !== 0 || e.target !== canvas || !model) return;
  e.preventDefault();
  e.stopPropagation();
  Object.assign(lightDrag, { on: true, id: e.pointerId });
  try { canvas.setPointerCapture(e.pointerId); } catch (_) { /* synthetic events */ }
  canvas.style.cursor = "grabbing";
  studio.showOrb(true);
  moveLight(e);
}, { capture: true });
addEventListener("pointermove", (e) => {
  if (!lightDrag.on) return;
  e.stopPropagation();
  moveLight(e);
}, { capture: true });
function endLightDrag(e) {
  if (!lightDrag.on) return;
  e.stopPropagation();
  lightDrag.on = false;
  try { canvas.releasePointerCapture(lightDrag.id); } catch (_) { /* already released */ }
  canvas.style.cursor = lightDrag.edit ? "grab" : "";
  studio.showOrb(orbWanted(e.altKey));
  emit("studioLight", { ...studio.value(), source: "drag" });
  invalidate();
}
addEventListener("pointerup", endLightDrag, { capture: true });
addEventListener("pointercancel", endLightDrag, { capture: true });
addEventListener("dblclick", (e) => {
  if (!(e.altKey || lightDrag.edit) || e.target !== canvas) return;
  e.stopPropagation();
  studio.set({ preset: studio.preset });
  emit("studioLight", { ...studio.value(), source: "drag" });
  invalidate();
}, { capture: true });
addEventListener("keydown", (e) => { if (e.key === "Alt" && model) { studio.showOrb(true); invalidate(); } });
addEventListener("keyup", (e) => { if (e.key === "Alt" && !lightDrag.on) { studio.showOrb(orbWanted(false)); invalidate(); } });
addEventListener("blur", () => { if (!lightDrag.on) { studio.showOrb(orbWanted(false)); invalidate(); } });

window.dsh = {
  setState: (p) => enqueue(p),
  ledTrace,
  command,
  snapshot,
  gpuBench,
  stats: statsNow,
  frameStats,
  info,
  triggers: () => (trig ? trig.state() : []),
  colourway: (p) => setColourway(p),
  colourwayDescribe: () => (colours ? colours.describe() : null),
  colourwayStats: () => (colours ? { current: colours.current, last: colours.lastStats || null, logo: colours.logo,
                                     preparedMs: S.colourwaysPreparedMs ?? null } : null),
  get ready() { return S.ready; },
  get error() { return S.error; },
  presets: Object.keys(PRESETS),
  defaultPreset: DEFAULT_PRESET,
  _debug: { THREE, scene, camera, renderer, get model() { return model; }, get rig() { return rig; },
            get lights() { return lights; }, get trig() { return trig; }, studio },
  studioLight: () => studio.value(),
};
