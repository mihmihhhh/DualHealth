# Vendored three.js (r170, MIT)

Copied verbatim from the npm package `three@0.170.0` (2026-12-12) so the 3D viewer works offline (no CDN).
Licence: `LICENSE` (MIT, © 2010-2024 three.js authors).

| File | From the package |
|---|---|
| `three.module.min.js` | `build/three.module.min.js` |
| `addons/loaders/GLTFLoader.js` | `examples/jsm/loaders/GLTFLoader.js` |
| `addons/controls/OrbitControls.js` | `examples/jsm/controls/OrbitControls.js` |
| `addons/utils/BufferGeometryUtils.js` | `examples/jsm/utils/BufferGeometryUtils.js` (imported by GLTFLoader) |

r170 is the version the shipped GLB was validated against (docs/3d/PROGRESS.md, session 5). To update: `npm pack
three@<version>`, copy the same four files + LICENSE, then run the demo and the screenshot script.
