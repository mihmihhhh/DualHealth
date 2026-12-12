// Clear caps (face buttons, D-pad): a glass highlight that is NOT dimmed by the cap's opacity (owner, v4: "the glass /
// gloss effect still isn't as good as on the D-pad"). three.js blends a transparent material's whole output with its
// alpha, so a 10 %-opaque cap showed only 10 % of its own specular + clearcoat: the cap read as a faint film, and the
// highlight that did read came from the white core under it. Here the cap is drawn premultiplied: the diffuse part
// keeps the 10 % veil, the specular + clearcoat reflections are added at full strength (like real glass: the reflection
// sits on top, the body shows through), alpha rises a little under a highlight so it stays valid premultiplied over a
// transparent canvas. No extra pass, same program for every cap (customProgramCacheKey).
const OPAQUE = "#include <opaque_fragment>";
const PREMUL = "#include <premultiplied_alpha_fragment>";

export function isGlassCap(mat) {
  return !!mat && mat.transparent && /_glass$/.test(mat.name || "") && (mat.isMeshPhysicalMaterial || mat.isMeshStandardMaterial);
}

export function glassify(mat, { envBoost = 1.25 } = {}) {
  if (!mat || mat.userData.dsGlassDone === mat.uuid) return mat;
  mat.userData.dsGlass = true;
  mat.userData.dsGlassDone = mat.uuid;
  mat.premultipliedAlpha = true; // blendFunc(ONE, ONE_MINUS_SRC_ALPHA): rgb below is already premultiplied
  mat.envMapIntensity = Math.max(mat.envMapIntensity ?? 1, envBoost);
  mat.onBeforeCompile = (sh) => {
    sh.fragmentShader = sh.fragmentShader
      .replace(OPAQUE, `
  vec3 dsSpec = totalSpecular;
  #ifdef USE_CLEARCOAT
    dsSpec = dsSpec * ( 1.0 - material.clearcoat * Fcc ) + ( clearcoatSpecularDirect + clearcoatSpecularIndirect ) * material.clearcoat;
  #endif
  vec3 dsBody = max( outgoingLight - dsSpec, vec3( 0.0 ) );
  float dsA = clamp( diffuseColor.a + 0.6 * max( dsSpec.r, max( dsSpec.g, dsSpec.b ) ), 0.0, 1.0 );
  gl_FragColor = vec4( dsBody * diffuseColor.a + dsSpec, dsA );`)
      .replace(PREMUL, "");
  };
  mat.customProgramCacheKey = () => "ds-glass-cap";
  mat.needsUpdate = true;
  return mat;
}

export function glassifyModel(root) {
  const done = new Set();
  root.traverse((o) => {
    if (!o.isMesh || done.has(o.material) || !isGlassCap(o.material)) return;
    done.add(o.material);
    glassify(o.material);
  });
  return done.size;
}
