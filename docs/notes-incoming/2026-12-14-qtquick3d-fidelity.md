> **RESOLVED 2026-12-15. Working log or brief for finished work; nothing in it is still open (checked against the code).**

# Qt Quick 3D fidelity spike (2026-12-14), working notes

Progress log (append-only while working; final verdicts at the bottom once done).

- 01:45 read first report + viewer.py/viewer.qml + master colourway.js/glass.js/ink.js/studio.js/lights.js header.
  Findings: prototype lacks groups face_symbols, dpad_symbols, lightbar_diffuser, back_label; ignores `opacity`
  (face_caps/dpad_caps are opacity 0.1 glass: rendered opaque = white caps over the buttons = the "wrong buttons" the owner saw),
  ignores `metal_map: none`, `ink`/`ink_by_node`/`logo`; no overlay PNGs exist in colourways/ (none used by the 10 JSONs).
  Master tonemap = THREE.NeutralToneMapping, exposure 1.05 (dark theme). Master lightbar = emissive x1.25 (peak ~1) + analytic fade
  + surface halo + no post-processing bloom.
- 01:58 harness: `fidshots.py` (same pose, both targets, in-process grabs), `sheet.py`, `metrics.py`; bench.py got `run`/`snap w h`.
  Runtime-compiled `.frag` works for CustomMaterial AND Effect (no qsb build step) → custom Neutral tonemap Effect, ink and glass
  materials are possible. Master baseline shots (22) in /tmp/dsfid/shots.
  Discovery: Qt's importer MERGES identical materials: the D-pad's core/glass arrive as `face_button_core`/`face_button_glass`,
  all `*_glow` shells share `mute_led_glow`, lightbar_right shares `lightbar_left` → groups must match by node, not material name.
  v2 render: face buttons + symbol ink (cosmic red) already right; D-pad needed the merged-name fix; Neutral must not touch the
  transparent backdrop (it subtracts the 0.04 offset from dark pixels → blue/black bg), so backdrop = a Rectangle under a transparent View3D.
- 02:20 calibration: keyBright 0.7 + exposure 1.05 + Neutral Effect → white front mean (202,203,209) vs master (201,201,207).
  `scope:` on a DirectionalLight segfaults Qt 6.12 (exit 139): do not use. Master 3/4 pose = `right_grip` preset (UPRIGHT), the
  old `studio` preset has world-up = face normal and a different framing.
  Halo: Qt drops COLOR_0 for CustomMaterial (`qt_varColor` undeclared); the shells' falloff is baked to halo_left/right.png (gen_halo.py).
- 02:55 BUG FOUND in the first prototype's env HDR: measured on a mirror sphere, an equirect direction (x,y,z) lands in the Qt scene
  as world (-z, y, x) (a 90 deg yaw error). The first worker tuned the key by eye so the front looked fine; 3/4 views were 25-40 %
  too dark vs the master (ratio 0.6-0.8). gen_env.py now ports studio.js `_layout()` (real rect panels, dark theme, Studio preset) with the
  measured convention. Numeric check harness: mean RGB of controller pixels per colourway, master vs proto (non-metal front ratio 1.04-1.11 before the fix).
  Glow: Qt bloom (ExtendedSceneEnvironment glow) washes the whole frame when specular highlights are over threshold; the master uses
  additive halo shells (no post pass), so the proto does the same with a baked falloff LUT. Bloom kept only as a measured option (tonemap=bloom).

---
# FINAL REPORT (2026-12-14)

Prototype: `prototypes/qtquick3d/` (same files as the first report + new ones below). Nothing outside `prototypes/qtquick3d/` and this note was touched; no commit, no branch change.
New/changed: `viewer.qml` (full rewrite of the colourway engine, lights, tonemap, halo), `viewer.py` (`cam`/`look` commands, bool props),
`gen_env.py` (studio.js room, corrected axis), `gen_halo.py` + `halo_left.png`/`halo_right.png` (baked glow falloff), `shaders/*.frag|vert`
(`ink`, `glass`, `halo`, `logo`, `neutral`), `InkMaterial/GlassMaterial/HaloMaterial/LogoMaterial.qml`, harness `fidshots.py`, `sheet.py`,
`metrics.py`, `run_fid.sh`, `bench.py` (`run`, `snap w h`). Comparison images: `<local media folder>/dualsense-qtquick3d-fidelity/`
(`compare-<colourway>-front.png`, `compare-<colourway>-34.png` x 10 colourways, `compare-lightbar.png`, `compare-pads.png`, `all-colourways-sheet.jpg`).
Pose: both targets use the master's own presets: `front` and `right_grip` (the master's 3/4 view), lightbar/pads close-ups via the master's `camera` command
(pos/target/up) mapped into the viewer frame. The page frames the model 1.45x further than the camera pose says (front: 0.33 m = 48 cm), the proto does the same.

## Verdict per gap
| # | gap | verdict | how / what remains |
|---|-----|---------|--------------------|
| 1 | colourways incomplete | **SOLVED** (10/10) | all 19 groups of colourway.js mapped (face/dpad symbols, caps, lightbar diffuser, back label, metal_map none, opacity, texture none/model). Symbol ink = `ink.frag` (luminance mask from the atlas, per-button `ink_by_node` on 30th). PS logo 4-piece colours (30th) = `logo.frag`, classified from UV island + object-space x (the master tags vertices at load; Qt cannot). Not exercised: overlay PNGs (none of the 10 JSONs has one; code path written) and `symbol_tint` (all null). Missing: the 0.25 s colour ease (instant swap here), ~0.5 d. |
| 2 | light bar ambience | **SOLVED, approximated** | emissive restored (x1.25 = LIGHT_STRENGTH) + additive halo on the model's own `lightbar_*_glow` shells, falloff = the shells' COLOR_0 baked to a LUT (CustomMaterial cannot read vertex colours). No bloom: the master does not bloom either (lights.js: "no post-processing pass"); the Qt glow option was tried and washes the whole frame. The master has no PS-button glow (only lightbar, player LEDs, mute LED shells). Remaining: the master's v6 analytic fade/tail and the surface halo on the real slot surfaces (LightbarHalo) are approximated by the glow shell; halo a little thinner than the master. |
| 3 | overall lighting | **SOLVED** | studio.js room ported 1:1 into an equirect HDR (real rect panels: key 2.6, scrim, fill, 2 rim strips 4.0/3.2, horizon, floor, ring band, dark room gradient, 2 deg blur), key + rim directionals with studio.js azimuth/elevation (-134/52), exposure 1.05, **Khronos PBR Neutral as a 25-line custom Effect** (runtime-compiled GLSL, no qsb build step; the backdrop is a Rectangle under a transparent View3D so Neutral does not darken it). Found + fixed a 90 deg yaw bug in the first prototype's HDR (3/4 views were 25-40 % too dark). Mean-RGB ratio proto/master over the controller pixels: front 0.95-1.14 (all 10), 3/4 0.92-1.08 for 8 of 10. |
| 4 | glossy pads | **SOLVED** | glass.js ported: caps = CustomMaterial, premultiplied (body x cap alpha + full-strength specular/clearcoat, alpha rises under a highlight), env boost 2.0; button/D-pad bodies keep clearcoat 1.0 / roughness 0.06; symbols inked. Close-up compare-pads.png: same structure; highlight sheen on the proto is a little less bright. |
| 5 | metallic coats | **PARTLY** | metalness/roughness/clearcoat/metal_map from the JSON reproduce the look (volcanic/cobalt/sterling gradients and long highlights are there). The master has no flake/sheen (JSON only has the four factors). Proto is 7-25 % darker on the three metallic colourways in 3/4 (volcanic 0.75, cobalt 0.75, sterling 0.93): Qt's specular has no multiple scattering; compensated with a small emissive (`metalFill` 0.3), which fixes silver but not the dark coloured metals. Next step would be a custom specular term, ~1 d, or accept. |

## Performance (M4, 1280x820 QQuickWidget, MSAA 4x, shadow map; `run_fid.sh`, no recording, `contaminated_by: []` on every run; 3 runs per config, median)
The machine was busy with other workers (load 3-4), so drag CPU swings 12-32 % on the SAME config; idle is stable. Medians:
| config | idle CPU | drag CPU | RSS | drag frames (in-process) | first frame |
|---|---|---|---|---|---|
| first report (numbers quoted) | 0.6 % | 27.8 % | 0.50 GB | p95 22.8 ms | 1.2 s |
| first-report QML re-run today, same conditions (`base_v1`) | 0.6 % | 28.0 % (20-29) | 0.52 GB | 62 fps, p95 20 ms | 1.26 s |
| **fidelity build (Neutral Effect + halo + glass/ink/logo + metals)** | **0.7 %** (0.3-0.7) | **29.6 %** (12.6-31.8; one run 12.6 when the machine was quiet) | **0.52 GB** | 62 fps, p95 17-21 ms, 0 frames > 25 ms | 1.3-1.5 s (+~0.15 s: runtime-compiled shaders) |
| fidelity, light drag (Option) | 0.3 % | 24.3 % (1 run) | 0.52 GB | | |
| fidelity, no shadow | 0.6 % | 14.5 % (1 run) | 0.68 GB (!) | p95 18 ms | |
| Neutral Effect, halo hidden | 0.7 % (0.4-27.6, see below) | 28.9 % | 0.53 GB | | |
| linear tonemap, halo hidden | 29.7 % (!), 1.0 in one run | 34.7 % | 0.52 GB | | |
| ExtendedSceneEnvironment bloom (glow), linear | 0.7 % (0.6-1.8) | 28.8 % | 0.53 GB | | |
Reading: **the new look is free within noise on an M4**: Neutral tonemap Effect, halo shells, custom glass/ink/logo materials and the bigger env HDR add no measurable idle or drag CPU or RSS; bloom costs nothing measurable on this GPU either (not used: it washes the frame; the halo gives the master's look). Not measured: integrated GPUs (bloom = 3 downsample/upsample levels + a full-frame effect, the Neutral Effect = 1 full-frame pass, both scale with pixels), where the shadow map + MSAA + effect chain is the first thing to drop.
Anomaly to chase in the port: with the glow shells hidden (`Model.visible = false`) the idle CPU jumped to 28-34 % in 3 of 6 runs (the default build, with the shells visible, never did, 12 runs). Not diagnosed (probably a render loop around invisible models inside a RuntimeLoader subtree); hide with a zero scale / null material instead. It does not affect the shipped look.

## Updated effort for a full port (1 developer): about 3.5 - 4.5 weeks (was 4 - 6)
The five visual gaps cost about 1 working day of port each (colourways/ink/logo and halo are the bulk) and are done in this prototype, so the "fidelity risk" line of the first estimate is retired and its CustomMaterial/lights items shrink. Remaining: rig + live state (sticks, triggers, buttons, touch) 3-4 d; live light colour/animation (lbColor already drives emissive + halo in one binding; player LEDs, mute LED, haptic ripples, same glow-shell mechanism) 2-3 d; camera presets/ease/zoom-to-cursor + studio presets (the env is numpy-generated: re-bake on drag release at ~0.3 s, or pre-bake the 5 presets) 3 d; colour ease + asset tagging (bake the logo part ids and the halo falloff into the GLB so no UV/LUT tricks are needed) 1-1.5 d; Overview integration (transparent QQuickWidget over the page, waves/pill/credit/intro, set_frame, compact mode) 5-7 d; tests, packaging, Windows/iGPU pass 3 d.

## Recommendation: GO, with a 2-day gate
All five gaps are solved or within ~10-25 % of the master on the hard cases (metals in 3/4), at no measurable runtime cost, and the idle/RSS/process-count wins stand. Gate before committing the 4 weeks: (1) the transparent QQuickWidget over the waves (the first report's open risk (a)), (2) a Windows/iGPU run with shadow + MSAA + the Neutral pass, (3) the hidden-model idle anomaly, (4) decide whether to bake the logo ids / halo falloff into the GLB (recommended). Keep the web viewer until the gate passes.

## Qt quirks that cost time (so the port does not repeat them)
- Identical materials are merged on import: the D-pad core/glass arrive as `face_button_core`/`face_button_glass`, every `*_glow` shell as `mute_led_glow`, `lightbar_right` as `lightbar_left`. Match by node, not material name.
- A `DirectionalLight` with `scope:` crashes (SIGSEGV, exit 139). Lists from Python are not `Array.isArray`. `CustomMaterial` cannot read COLOR_0 (`qt_varColor` undeclared); UV0 is only declared in shaded mode.
- Equirect HDR directions are (x,y,z) -> world (-z,y,x) in Qt 6.12; measure with a mirror sphere, never by eye.
- Runtime-compiled `.frag` works for Effects and CustomMaterials (PySide6 ships the shader baker): no qsb build step in dev; ship pre-built .qsb for release.
- Khronos Neutral subtracts a 0.04 offset from dark pixels: keep the transparent backdrop out of the tonemap pass.


---
# ADDENDUM: owner clarification (2026-12-14, later): "exceed the master, never be worse; prove every colourway key is applied"

## Automated completeness audit: `prototypes/qtquick3d/audit.py` (exit 1 on any problem)
What it does: (1) lists every (group, key) of every `web/colourways/*.json` itself, with a known-key whitelist (an unknown key is a failure); (2) rebuilds the master's group
membership from the GLB + the `GROUPS` table parsed out of `colourway.js` (nearest named ancestor x material name) and compares mesh counts per group with the viewer's, so no mesh
stays at its glTF default because it was not claimed (19 groups, all equal: e.g. face_symbols 4/4, dpad_symbols 4/4, small_buttons 2/2, lightbar_diffuser 2/2); (3) launches the viewer,
applies each colourway and READS BACK every material property: colour (incl. symbol_tint), texture none/model/overlay, roughness, metalness, clearcoat, clearcoat_roughness, opacity + blend,
metal_map, ink, ink_by_node, logo pieces, lightbar emissive (runtime), and fails any slot still holding the glTF material. Keys "applied" = verified read-back; n/a = documentation key `_target`
(master ignores it too), `symbol_tint: null`, or a group with no mesh in the GLB.

| colourway | keys applied / total | n/a (doc / no mesh / null) | FAIL |
|---|---|---|---|
| anniversary_30th | 138 / 138 | 9 | 0 |
| cobalt_blue | 140 / 140 | 9 | 0 |
| cosmic_red | 136 / 136 | 9 | 0 |
| galactic_purple | 136 / 136 | 9 | 0 |
| midnight_black | 136 / 136 | 9 | 0 |
| nova_pink | 136 / 136 | 9 | 0 |
| starlight_blue | 136 / 136 | 9 | 0 |
| sterling_silver | 142 / 142 | 9 | 0 |
| volcanic_red | 140 / 140 | 9 | 0 |
| white | 134 / 134 | 1 | 0 |


Keys that could not be mapped: none. Two deliberate caveats, both visible in the audit: `texture` overlay PNGs have a code path (principled materials) but no shipped JSON uses one,
so it is untested against real data; custom materials (ink, glass, logo) are non-metal by construction, so a future JSON that makes a symbol/cap metallic would FAIL the audit (by design, loud).

The audit found a real bug the first time it ran: values were only written when non-null, so a metallic colourway's `create_options` roughness 0.9 / metalness 0.7 stayed on the
Create/Options buttons when you switched to a colourway whose value is `null` ("as modelled"): look depended on switching order (it also affected my earlier compare shots of starlight/nova/galactic).
Fixed: every key is re-written on every apply (null = the model's own value). All compare images were re-rendered after the fix (22 shots + close-ups).
Also fixed to follow the spec instead of constants: glass-cap and PS-logo clearcoat amount/roughness.

## Better / equal / worse than the master, per colourway (from the re-rendered comparisons; mean-RGB ratio and tonal range = p95-p5 luminance, proto/master, front and 3/4)
| colourway | verdict | why |
|---|---|---|
| white | equal | colour 1.04/1.04, range 0.99/1.02; every key applied; marginally crisper symbol ink |
| midnight_black | equal (3/4 slightly flatter) | front 1.05 / range 1.50 (more shell definition against the stage), 3/4 range 0.86 |
| cosmic_red | equal | 1.03/0.97; buttons, symbols and D-pad now match |
| volcanic_red | front equal, **3/4 slightly worse** | 3/4 mean 0.88, range 0.65: broad highlight streak as good or better than the master, but the shadow side is shallower (flat emissive compensation lifts the darks) |
| cobalt_blue | front equal, **3/4 slightly worse** | same cause: mean 0.81, range 0.65 |
| starlight_blue | equal | 1.06/1.03, range 1.01/1.03 |
| nova_pink | equal | 1.05/1.04, range 0.99/1.03 |
| galactic_purple | equal | 1.04/0.96, range 1.10/0.87 |
| sterling_silver | equal (3/4 a little flatter) | 1.10/1.08, range 0.91/0.79: gradient correct, less contrast |
| anniversary_30th | equal, **better on the logo** | per-piece logo colours + ink per button match; PS logo in the proto is a true 3D clearcoat |
Honest summary: 7 equal, 3 equal in front and slightly worse in 3/4 (the metals: shadow depth), none yet *measurably better* than the master in these shots. Where Qt can exceed it and the prototype
already does: a real shadow map instead of the baked contact shadow (first report), true clearcoat streaks on the metallic shells (visibly longer/brighter on volcanic and cobalt in 3/4), MSAA
silhouettes. What did NOT help: boosting the clearcoat on metals (x1.7 darkens the base layer, tested and reverted: `ccBoost` stays 1.0). Next step for metals (about 1 day): replace the flat
`metalFill` emissive by a view-dependent specular compensation term in a CustomMaterial, which should deepen the shadow side and bring all three to parity or better.

Final-build bench (1 run, after the audit fixes): idle 0.5 %, drag 32.8 %, RSS 0.33 GB (macOS compressed memory; 0.52 GB in the earlier runs), 61.8 fps, p95 21.3 ms, 0 frames > 25 ms, first frame 2.4 s on a busy machine. Same as before within noise.
Image files: `<local media folder>/dualsense-qtquick3d-fidelity/` (compare-<colourway>-front|34.png x10, compare-lightbar.png, compare-pads.png, all-colourways-sheet.jpg (front), all-colourways-sheet-34.jpg).
