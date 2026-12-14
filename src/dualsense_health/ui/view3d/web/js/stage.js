// The stage: a soft drop shadow under the floating model, so it has depth. It answers to the studio light (studio.js,
// the user can move it): the shadow is the controller projected onto the floor ALONG the light's direction, so it falls
// opposite the light, longer the lower the light, and it is a real projection of the controller, so it turns with every
// camera move and follows the controller's tilt. (Default light: the upper left, so the shadow falls down and right.) On the black stage a black shadow cannot show, so there it falls on a
// faintly lit floor: one wide NEUTRAL pool of light (grey, a few percent; no colour, no glow: the controller stands alone,
// owner 2026-12-13). Both are baked once per pose change, never per frame: two flat quads, no shadow maps.
// The studio environment map (generated in code, no HDR files) and the key light live in studio.js.
import * as THREE from "three";
import { FX_LAYER } from "./lights.js";

// ---------------------------------------------------------------------------------------- contact shadow
// three.js "contact shadows" technique: render the model's depth from below into a small target (darker = nearer
// the floor), blur it twice, show it on a floor plane. Re-rendered only when the model's pose changes (tilt), never
// per frame while idle.
const BLUR_VS = `varying vec2 vUv; void main(){ vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }`;
const BLUR_FS = `
uniform sampler2D tDiffuse; uniform vec2 dir; varying vec2 vUv;
void main(){
  vec4 s = vec4(0.0);
  s += texture2D(tDiffuse, vUv - 4.0*dir) * 0.051; s += texture2D(tDiffuse, vUv - 3.0*dir) * 0.0918;
  s += texture2D(tDiffuse, vUv - 2.0*dir) * 0.12245; s += texture2D(tDiffuse, vUv - 1.0*dir) * 0.1531;
  s += texture2D(tDiffuse, vUv) * 0.1633;
  s += texture2D(tDiffuse, vUv + 1.0*dir) * 0.1531; s += texture2D(tDiffuse, vUv + 2.0*dir) * 0.12245;
  s += texture2D(tDiffuse, vUv + 3.0*dir) * 0.0918; s += texture2D(tDiffuse, vUv + 4.0*dir) * 0.051;
  gl_FragColor = s;
}`;

// How far a point's shadow lands from the point straight below it, as a share of the physical shadow (height x cot(elevation)):
// the controller floats ~5 cm above the floor, so the true shadow would be far from it; this keeps it close and soft.
export const REACH = 0.5;
export const REACH_MAX = 1.3; // cot(elevation) is capped: a very low light lengthens the shadow only so far
export const DROP = { x: 0, z: 0 }; // the shadow plane's own offset (the shear of the projection does the moving)
const BLUR = [3.4, 1.7]; // px of the 256 px shadow target: wide and soft

// the neutral floor pool (dark stage only): a radial falloff, drawn once into a small canvas
function poolTexture() {
  const c = document.createElement("canvas");
  c.width = c.height = 128;
  const g = c.getContext("2d"), grd = g.createRadialGradient(64, 64, 0, 64, 64, 64);
  grd.addColorStop(0, "rgba(255,255,255,1)");
  grd.addColorStop(0.45, "rgba(255,255,255,0.55)");
  grd.addColorStop(1, "rgba(255,255,255,0)");
  g.fillStyle = grd;
  g.fillRect(0, 0, 128, 128);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

export class ContactShadow {
  constructor(renderer, scene, { width = 0.38, depth = 0.3, floorY = -0.047, height = 0.085, res = 256 } = {}) {
    this.renderer = renderer;
    this.scene = scene;
    this.floorY = floorY;
    const opts = { type: THREE.HalfFloatType };
    this.rt = new THREE.WebGLRenderTarget(res, res, opts);
    this.rt2 = new THREE.WebGLRenderTarget(res, res, opts);
    this.res = res;
    this.cam = new THREE.OrthographicCamera(-width / 2, width / 2, depth / 2, -depth / 2, 0, height);
    this.cam.rotation.x = Math.PI / 2; // look up from the floor
    this.cam.position.y = floorY;
    this.cam.layers.set(0);
    this.depthMat = new THREE.MeshDepthMaterial();
    this.depthMat.userData.darkness = { value: 1.0 };
    this.depthMat.onBeforeCompile = (sh) => {
      sh.uniforms.darkness = this.depthMat.userData.darkness;
      sh.fragmentShader = "uniform float darkness;\n" + sh.fragmentShader.replace(
        "gl_FragColor = vec4( vec3( 1.0 - fragCoordZ ), opacity );",
        "gl_FragColor = vec4( vec3( 0.0 ), ( 1.0 - fragCoordZ ) * darkness );");
    };
    this.depthMat.depthTest = false;
    this.depthMat.depthWrite = false;
    this.blurMat = new THREE.ShaderMaterial({ uniforms: { tDiffuse: { value: null }, dir: { value: new THREE.Vector2() } },
                                              vertexShader: BLUR_VS, fragmentShader: BLUR_FS, depthTest: false });
    this.quad = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), this.blurMat);
    this.quadScene = new THREE.Scene();
    this.quadScene.add(this.quad);
    this.quadCam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);

    this.planeMat = new THREE.MeshBasicMaterial({ map: this.rt.texture, transparent: true, depthWrite: false,
                                                  opacity: 0.6, toneMapped: false });
    this.plane = new THREE.Mesh(new THREE.PlaneGeometry(width, depth), this.planeMat);
    // face up (three flips the winding for the negative scale, so only the rotation decides the facing); the
    // scale makes texture v follow +Z, which is how the shadow camera (looking up) lays the image out
    this.plane.rotation.x = -Math.PI / 2;
    this.plane.scale.y = -1;
    this.plane.position.set(DROP.x, floorY, DROP.z);
    this.shade = 1;
    this.plane.renderOrder = -2;
    this.plane.layers.set(FX_LAYER);
    scene.add(this.plane);
    // the neutral pool of light on the floor (dark stage): under the shadow, centred on the controller
    this.poolMat = new THREE.MeshBasicMaterial({ map: poolTexture(), transparent: true, depthWrite: false, opacity: 0,
                                                 toneMapped: false });
    this.pool = new THREE.Mesh(new THREE.PlaneGeometry(0.62, 0.5), this.poolMat);
    this.pool.rotation.x = -Math.PI / 2;
    this.pool.position.set(0, floorY - 0.0004, 0);
    this.pool.renderOrder = -3;
    this.pool.layers.set(FX_LAYER);
    scene.add(this.pool);
    this.mode = "dark";
    this.k = 1; // 0..1: how much of the floor is seen (camera above it) x the entrance fade
    this._lastQ = new THREE.Quaternion(2, 0, 0, 0);
    this._lastT = -1;
    this.width = width;
    this.depth = depth;
    this.light = { x: 0, z: 0, el: 52 }; // horizontal shear per metre of height (toward the light), elevation (deg)
    this._lightDirty = true;
  }

  // The light the shadow answers to (unit vector toward it, scene space). Sets the shear of the projection: a point h m
  // above the floor lands at -(Lx, Lz) / Ly * h * REACH from the point below it. Cheap: the next bake uses it.
  setLight(dir) {
    const ly = Math.max(0.05, dir.y), cot = Math.min(REACH_MAX, Math.hypot(dir.x, dir.z) / ly);
    const k = (cot * REACH) / Math.max(1e-6, Math.hypot(dir.x, dir.z));
    const lx = dir.x * k, lz = dir.z * k;
    const el = (Math.asin(Math.min(1, Math.max(0, dir.y))) * 180) / Math.PI;
    if (Math.abs(lx - this.light.x) + Math.abs(lz - this.light.z) + Math.abs(el - this.light.el) * 0.01 > 2e-4) {
      this.light.x = lx; this.light.z = lz; this.light.el = el;
      this._lightDirty = true;
      this._shade();
    }
  }
  // a low light casts a longer, fainter shadow; the white stage shows it more than the black one
  _shade() {
    const s = Math.sin((this.light.el * Math.PI) / 180);
    this.shade = 0.45 + 0.55 * s * s;
    this.setVisible(this.k);
  }

  // strength of the shadow per stage, and of the pool (dark only); k = visibility 0..1 (set every frame)
  setStyle(mode) {
    this.mode = mode;
    this.setVisible(this.k);
  }
  setVisible(k) {
    this.k = k;
    const light = this.mode === "light";
    this.plane.visible = this.pool.visible = k > 0.004;
    this.planeMat.opacity = (light ? 0.4 : 0.85) * k * this.shade;
    this.poolMat.opacity = light ? 0 : 0.085 * k;
    this.pool.visible = !light && k > 0.004;
  }

  _blur(amount) {
    const r = this.renderer;
    this.quad.material = this.blurMat;
    this.blurMat.uniforms.tDiffuse.value = this.rt.texture;
    this.blurMat.uniforms.dir.value.set(amount / this.res, 0);
    r.setRenderTarget(this.rt2);
    r.render(this.quadScene, this.quadCam);
    this.blurMat.uniforms.tDiffuse.value = this.rt2.texture;
    this.blurMat.uniforms.dir.value.set(0, amount / this.res);
    r.setRenderTarget(this.rt);
    r.render(this.quadScene, this.quadCam);
  }

  // Render the shadow if the model's tilt (pose without the idle sway) moved more than ~0.4° (max 20 Hz). The model
  // is posed with exactly that quaternion for the pass and restored afterwards.
  maybeUpdate(model, poseQ, now, force = false) {
    if (!force) {
      if (Math.abs(this._lastQ.dot(poseQ)) > 0.999994 && !this._lightDirty) return false;
      if (now - this._lastT < 0.05) return true; // ask for one more frame later
    }
    this._lightDirty = false;
    // shear the projection toward the light: x_clip += e8 * z_view (z_view = -height above the floor), y_clip likewise
    const cam = this.cam;
    cam.updateProjectionMatrix();
    cam.projectionMatrix.elements[8] = (2 / (cam.right - cam.left)) * this.light.x;
    cam.projectionMatrix.elements[9] = (2 / (cam.top - cam.bottom)) * this.light.z;
    cam.projectionMatrixInverse.copy(cam.projectionMatrix).invert();
    this._lastQ.copy(poseQ);
    this._lastT = now;
    const keepQ = model.quaternion.clone();
    model.quaternion.copy(poseQ);
    model.updateMatrixWorld(true);
    const r = this.renderer, sc = this.scene;
    const bg = sc.background, ov = sc.overrideMaterial, clear = r.getClearAlpha(), rt = r.getRenderTarget();
    const tm = r.toneMapping;
    sc.background = null;
    sc.overrideMaterial = this.depthMat;
    r.setClearAlpha(0);
    r.toneMapping = THREE.NoToneMapping;
    r.setRenderTarget(this.rt);
    r.clear();
    r.render(sc, this.cam);
    sc.overrideMaterial = ov;
    this._blur(BLUR[0]);
    this._blur(BLUR[1]);
    r.setRenderTarget(rt);
    r.setClearAlpha(clear);
    r.toneMapping = tm;
    sc.background = bg;
    model.quaternion.copy(keepQ);
    model.updateMatrixWorld(true);
    return false;
  }
}
