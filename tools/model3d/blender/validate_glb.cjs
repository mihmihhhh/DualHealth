// Khronos glTF validator on a GLB. One-time setup OUTSIDE the repo (no package.json in the repo):
//   mkdir -p ~/side-projects/dualsense-3d-src/work/node && cd ~/side-projects/dualsense-3d-src/work/node \
//     && npm init -y >/dev/null && npm i gltf-validator   # (2.0.0-dev.3.x; there is no plain "@2" tag)
// Run:
//   GLTF_NODE_MODULES=~/side-projects/dualsense-3d-src/work/node/node_modules \
//     node tools/model3d/blender/validate_glb.cjs PATH.glb [--json OUT.json]
// Prints errors/warnings/infos counts + the first issues; exit 1 when numErrors > 0.
const fs = require("fs");
const path = require("path");
const mods = process.env.GLTF_NODE_MODULES ||
  path.join(process.env.HOME, "side-projects", "dualsense-3d-src", "work", "node", "node_modules");
const validator = require(path.join(mods, "gltf-validator"));

const file = process.argv[2];
const jsonOut = process.argv.indexOf("--json") > 0 ? process.argv[process.argv.indexOf("--json") + 1] : null;
if (!file) { console.error("usage: validate_glb.cjs PATH.glb [--json OUT]"); process.exit(2); }
const bytes = new Uint8Array(fs.readFileSync(file));
validator.validateBytes(bytes, { uri: path.basename(file), maxIssues: 200, format: "glb" })
  .then((r) => {
    const i = r.issues;
    console.log(`validator ${r.validatorVersion}: errors ${i.numErrors}, warnings ${i.numWarnings}, ` +
      `infos ${i.numInfos}, hints ${i.numHints}`);
    for (const m of i.messages.slice(0, 15)) console.log(`  [${m.severity}] ${m.code} ${m.pointer || ""} ${m.message}`);
    console.log("extensionsUsed:", (r.info && r.info.extensionsUsed) || []);
    if (jsonOut) fs.writeFileSync(jsonOut, JSON.stringify(r, null, 1));
    process.exit(i.numErrors > 0 ? 1 : 0);
  })
  .catch((e) => { console.error("validation failed:", e); process.exit(2); });
