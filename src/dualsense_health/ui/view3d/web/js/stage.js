// The stage: a soft contact shadow under the floating model and, on the black stage, a faint cool light pool instead
// of a grey floor (HANDOFF §6, PROJECT_NOTES §28). The studio environment map (generated in code, no HDR files) and
// the key light moved to studio.js in v5 (PROJECT_NOTES §32.9): the same room, now turning with a movable key.
import * as THREE from "three";
import { additive, FX_LAYER } from "./lights.js";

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

export class ContactShadow {
  constructor(renderer, scene, { width = 0.26, depth = 0.2, floorY = -0.047, height = 0.085, res = 256 } = {}) {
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
    this.plane.position.y = floorY;
    this.plane.renderOrder = -2;
    this.plane.layers.set(FX_LAYER);
    scene.add(this.plane);
    this._lastQ = new THREE.Quaternion(2, 0, 0, 0);
    this._lastT = -1;
  }

  setStyle(mode) {
    this.planeMat.opacity = mode === "light" ? 0.5 : 0.75;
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
      if (Math.abs(this._lastQ.dot(poseQ)) > 0.999994) return false;
      if (now - this._lastT < 0.05) return true; // ask for one more frame later
    }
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
    this._blur(2.2);
    this._blur(1.1);
    r.setRenderTarget(rt);
    r.setClearAlpha(clear);
    r.toneMapping = tm;
    sc.background = bg;
    model.quaternion.copy(keepQ);
    model.updateMatrixWorld(true);
    return false;
  }
}

// ---------------------------------------------------------------------------------------- light pool (dark)
// A very faint cool ellipse of light on the "floor" under the model: the HANDOFF's "light-ring under it instead of
// a grey contact shadow". Additive, so it is invisible on the white stage (where the shadow does the work).
export function lightPool(scene, floorY) {
  const c = document.createElement("canvas");
  c.width = c.height = 256;
  const g = c.getContext("2d");
  const grd = g.createRadialGradient(128, 128, 0, 128, 128, 128);
  grd.addColorStop(0, "rgba(70,110,255,0.55)");
  grd.addColorStop(0.35, "rgba(40,70,200,0.22)");
  grd.addColorStop(0.7, "rgba(20,35,120,0.06)");
  grd.addColorStop(1, "rgba(0,0,0,0)");
  g.fillStyle = grd;
  g.fillRect(0, 0, 256, 256);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  const m = additive(new THREE.MeshBasicMaterial({ map: tex, transparent: true, depthWrite: false, opacity: 0.55,
                                                   toneMapped: false }));
  const p = new THREE.Mesh(new THREE.PlaneGeometry(0.36, 0.24), m);
  p.rotation.x = -Math.PI / 2;
  p.position.y = floorY - 0.0005;
  p.renderOrder = -3;
  p.layers.set(FX_LAYER);
  scene.add(p);
  return p;
}
