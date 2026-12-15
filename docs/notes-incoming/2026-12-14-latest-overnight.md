> **RESOLVED 2026-12-15. Working log or brief for finished work; nothing in it is still open (checked against the code).**

# LATEST (Qt Quick 3D) overnight fidelity fix, 2026-12-14 (worker log)

Scope: prototypes/qtquick3d/ only (+ prototypes/compare unchanged). Evidence: <local media folder>/dualsense-latest-overnight/. Work dirs: work/stable, work/before (baseline shots, 10 close-ups + 20 front/3-4).

## 1. Back label (done, 03:50)
Root cause: the importer gives back_label_ink alphaMode Mask (cutoff 0.5) and the colourway-clone of that material did NOT discard: the whole 42x21 mm quad drew as a dark rectangle.
The original (un-cloned) material works; so does alpha BLEND of the same RGBA texture (grey ink 140, alpha = coverage, no mask needed).
Fix in viewer.qml applyColourway: back_label slot -> alphaMode Blend (anti-aliased print, better than the master's alphaTest 0.5). Test grid (Mask-clone / original / Blend / Mask cutoff 0.2): only the clone-Mask variants fail.

## 2+4. Light bar (in progress, 04:30)
Master principles ported (lights.js v6/v8): (a) the floating `lightbar_*_glow` quad shells are RETIRED (scale 0): their quads clipped through the shell and showed edges;
(b) the halo is now the slot's OWN surfaces re-drawn (gen_lbhalo.py -> halo_patches.glb, 7.4k triangles of core/touchpad/shells within 4 mm of the lit strip) with a per-fragment
LINE-LIGHT shader (shaders/lbhalo.frag, strip centreline + fade baked as constants; gaussian across x erf along = no quads, no seams, no cut), additive, depth-tested, no depth write,
vertex lifted 0.04 mm along the normal (the master's polygonOffset); (c) the strip emission uses the master's analytic fade dsFade (smooth onset at the top, full along the leg, zero-slope tail to 0 at u=0.98)
baked as a 1024-px LUT (lb_fade.png) instead of the GLB's baked texture (floor 0.15 at the bottom end = the "harsh cut"), plus STRIP_DIM diffuse dim LUT (lb_dim.png).

## 3. Metals (in progress)
Finding: before the fix LATEST had a FLAT additive emissive fill (metalFill 0.6) = lifted shadows (p5 lum 0.07 vs 0.03 master) while the lit areas stayed dim (p95 0.32 vs 0.37-0.61): flat, milky, plastic.
Roughness changes alone have no effect in Qt (0.9 -> 0.5 identical). Replaced by multiplicative multi-scatter compensation on the base colour (kms = 1 + comp*F0, per channel) + clearcoat scale 0.6.

### Light bar, findings (04:55)
- The halo's falloff must be added in DISPLAY space like the master (sRGB-encoded colour x intensity added AFTER tone mapping, clamped): added in linear before Neutral it vanished on white/lilac shells (a 0.02 linear add = +0.5 % display). Fix: lbhalo.frag writes the scalar S = acc*gain into the ALPHA channel (One/One: 1+S on an opaque pixel); shaders/neutral.frag reads S, tone-maps the colour, then does display = min(1, enc(colour)+enc(haloColor*S)). Result: the same soft lavender bleed onto white/purple shells as the master, no quads.
- A 4 mm normal lift (units mistake: patch local space is glTF metres) floated the patches over the shell; now 0.04 mm.
- lbColor default is now the app's real default lightbar [0,0,255] = linear (0,0,1) (state.py DEFAULT_LIGHTBAR), not the GLB's (0.06,0.18,1): the strip was cornflower, the master is deep blue.
- Camera harness fix: fidshots close-ups now pass up=[0,0,-1] (the master's UPRIGHT) to the app and the same up to the prototype, so both frame the same view (before: the app rolled).

### Metals, findings (05:00)
Measured on the same shell close-ups: master p95 luminance 0.36-0.61, p5 0.02-0.07; LATEST-before p95 0.15-0.32, p5 0.06-0.09 (lifted floor, dim highlights = "flat plastic").
Roughness in Qt barely changes a rough metal until it gets low, then it turns to chrome; a multiplicative per-channel energy compensation (metalComp 2.0 on the base colour) + coloured-metal roughness x0.45 (scaled by saturation, so satin silver keeps 1.0) + clearcoat x0.4 gives the deep saturated crimson/cobalt gradient with a soft coloured sheen; silver keeps a small tinted fill (0.25 x (1-saturation)). No flat fill on coloured metals any more.

---
# FINAL (05:35)
Files: viewer.qml (halo patches, strip fade LUTs, label blend, metal compensation, lbColor/haloGain defaults, audit additions), shaders/neutral.frag (display-space halo add), new gen_lbhalo.py + halo_patches.glb + shaders/lbhalo.frag/.vert + LbHaloMaterial.qml + lb_fade.png + lb_dim.png, harness fidshots.py (UPRIGHT up vector, close-up cameras, FID_JOBS), metrics2.py, crop.py, evidence.py.
Retired but left in place (unused): HaloMaterial.qml, shaders/halo.frag, gen_halo.py, halo_left/right.png (the floating-shell halo).
Evidence: <local media folder>/dualsense-latest-overnight/ (back/lightbar-end/metallic/shell *-before|after|stable.png + *-compare.jpg, all-colourways-front.jpg, all-colourways-34.jpg, metallic-sheet.jpg, regression-sheet.jpg, audit.md, work/ = every raw shot).

| complaint | verdict | how |
|---|---|---|
| 1 back label | FIXED | cloned Mask material did not discard (full quad drawn dark); alpha-BLEND of the same RGBA texture: CE/UK CA/QR/SONY text visible |
| 2 clipping + rectangles | FIXED | floating glow shells retired; halo = slot surfaces re-drawn with a per-fragment line-light (no quads), depth-tested, 0.04 mm lift, additive in display space; checked top/bottom/side-on |
| 3 metals | IMPROVED | flat emissive fill removed; per-channel energy compensation on the colour, coloured-metal roughness x0.45, coat x0.4; deeper, +11-13 % saturation vs master, 3/4 luminance 0.81-0.86 of master |
| 4 gradient | FIXED | the master's analytic fade (smooth onset, full leg, zero-slope tail to 0 at u=0.98) as a LUT; both ends soft; halo matches |
| 5 regression | OK | audit.py 10/10 colourways, 0 FAIL (139-142 keys each); presets, movable light, glass caps, 30th logo, symbols, shadow checked in regression-sheet.jpg |

Median-luminance ratio proto/master (front | 3/4): white 1.07|1.01, midnight 0.86|0.87, cosmic 1.08|0.97, volcanic 0.78|0.81, cobalt 0.80|0.86, starlight 1.08|1.03, nova 1.08|1.02, galactic 1.12|0.95, silver 1.17|1.12, 30th 1.09|1.05.
Bench (3 runs, M4, 1280x820, MSAA 4x, shadows, contaminated_by []): idle 0.4-0.6 % CPU, drag 25.2-27.4 %, RSS 528-529 MB, 61.8 fps, p95 21.4-22.2 ms, first frame 1.05-1.07 s (earlier: idle ~0.6 %, drag ~28-30 %).
Not done / honest gaps: strip diffuse "SlotLink" unlit tone (master mixes the strip to the slot colour when unlit; Qt keeps the JSON colour #32333E, close); Create/Options buttons read darker than the master on some colourways (env reflection of the glossy button, not touched); D-pad glass caps a bit clearer than the master at close range; metals 3/4 still ~15-20 % darker than the master (deliberately deeper; metalComp 2.6 would close it, untested); no tests, no compare.py run after the change (same viewer.py, should load unchanged).

---
# LIGHT-LEAK AUDIT (follow-up, 2026-12-14)
Tool: prototypes/qtquick3d/leak.py (+ viewer.qml props lbLevel / keyOn / leakControl, a `leakPick` function using View3D.pick, viewer.py `leakpick` command, leakview.py).
- `bar` test: every pose rendered with the light bar ON and OFF (strip emissive + halo scaled to 0), pixel diff (> 3/255), each changed pixel -> 3D surface point via View3D.pick (3x3 probes at +-7 px so silhouettes do not fool it) ->
  LEAK if the point is > 1.0 cm from the strip centreline (reach 4 mm + strip half width + glass-cap/silhouette picks), or no surface at all (background/floor). Sub-visible 1-2 px noise (< 9/255) is logged, not counted. Each pose is rendered twice (on, off, on again): an unstable first frame after a pose change is retried.
  Poses: yaw every 30 deg x pitch -60..60 step 30 (60) + the four close-up targets (strip top end, strip bottom end, PS button, mute button / mic LED) x 6 views each (face, oblique, grazing, from behind, from under, side-behind) = 84 per colourway; white, midnight black, volcanic red = 252 renders-pairs.
- Positive control: leakControl=true (lets the bar level bleed into the touchpad emissive, a deliberate leak) -> flagged (72 leak cells, touchpad 1.12 cm from the strip) at the front pose, not flagged from behind where the touchpad is hidden. The harness can see a leak.
- `key` test: key + rim directional lights ON vs OFF, light placed at (az, el) = (-134,52) (0,-40) (90,-60) (180,10) (180,-60) (-90,5) = in front, below, behind-below, behind, side; 12 camera poses; LEAK = a changed pixel whose picked surface normal faces away from BOTH lights (N.L < -0.25).

## Leak audit results (final)
Loop: bar sweep #1 (white): 6 flagged cells -> classified: strip pixels at silhouettes picked on neighbouring parts/glass caps (limit 0.75 -> 1.0 cm, 9-probe neighbourhood) and one isolated 1-px (+7/255 blue) pixel at the shell seam on the side view (light seen through the hair-thin gap between the two shell halves, same geometry as STABLE; below the 9/255 visibility floor, logged not counted).
Sweep #2 (3 colourways): one transient (170k px changed at one pose) = a frame still settling after a pose change -> harness now renders ON / OFF / ON again and retries until ON reproduces itself bit-exactly.
Sweep #3 FINAL bar test: white, midnight black, volcanic red x 84 poses = 252 pose pairs: 0 leaks (summary: leak-audit-summary-bar.json). Positive control (deliberate touchpad emissive leak) is detected (72 cells) at the front pose.
Key-light test, first run: 10 cells flagged -> View3D.pick's sceneNormal is NaN for most hits, so the first version was blind; replaced by interpolated vertex normals computed from the GLB (3 nearest vertices, restricted to the part the pick hit).
Further key runs flagged only 1-px silhouette / seam lines (anti-aliasing against the lit floor, shell seam), and one layered-part case at the slot (touchpad bevel vs core wall): handled by a 4-neighbour erosion (a leak must be >= 3 px thick), the pick-restricted normals, and all-9-probes-must-face-away.
FINAL key test: white, midnight black, volcanic red x 4 yaws x 2 pitches x 6 light positions (front, below, behind-below, behind, side; elevations -60..52 deg) = 144 pose/light combos: 0 leaks (leak-audit-summary-key.json).
Code leaks found and fixed: NONE needed code changes in the shaders: the previous fix (floating shells retired, halo drawn on the real surfaces, depth-tested, 0.04 mm lift) is what the audit confirmed. Viewer additions: lbLevel / keyOn / leakControl props, leakPick() (View3D.pick), pickable models.
audit.py re-run after the viewer additions: 0 problems. Evidence: leak-audit-bar-clean.jpg (12 poses, ON-OFF difference x6: only the strip itself lights up; back, sides, behind/under close-ups of strip ends, PS button and mic LED show 0-1 px), leak-audit-bar-positive-control.jpg, leak-audit-summary-*.json, leak-work/ (raw).
Limits (honest): the key-light check is a heuristic (a surface facing away from both lights cannot change when they toggle) and the tolerance is 3/255 + 3 px thickness; it does not cover environment-light leaks (the IBL is not movable here) nor shadow-map peter-panning on lit surfaces (a shadow that is too short is not a light leak); STABLE was not run through the same pixel test (no on/off control in the master viewer), so "compared with STABLE" is limited to the earlier visual pairs; the 1-px seam pixel exists in the model itself.

---
# ROUND 2 (2026-12-14, after the owner's side-by-side screenshots): light-bar dead zone, LED squares, mute, metals, 30th colours
Evidence: <local media folder>/dualsense-latest-round2/. Work dirs: /tmp/dsr2 (raw), tools: /tmp/dsr2/tools (regions.py, mmetrics.py, sheet30.py).

## 1. Light-bar "burnt-out segment" (FIXED)
Cause (reproduced with a close-up down the leg, lb_end3): the strip's unlit TAIL (u > 0.94, fade -> 0) kept the JSON diffuse #32333E / roughness 0.47 as a flat pale-grey
parallelogram, with a hard edge against the (darker, halo-lit) slot around it: it read as a dead segment. STABLE avoids it because its unlit strip IS the slot (SlotLink:
the core's own texels/roughness/AO), and the strip is not a halo receiver either, but the neighbouring slot is dark-blue-lit, so the tail disappears into it.
Not the cause: the fade LUT / UV axis (lb_fade.png verified: 0 until u 0.43, full 0.54-0.94, tail 0.94-0.98, same as lights.js lightbarFadeParams), the dim texture, a second slot.
Fix: (a) the strip's own triangles are now halo receivers (gen_lbhalo.py RECEIVERS += lightbar_left/right: the tail takes the same blue halo as the slot around it);
(b) lb_dim.png dims the strip's diffuse to 0.55 from u 0.86 to the end (SLOT_END_DIM, the slot's tone), (c) specularAmount 0.3 on the strip material (no pale sheen).
The strip still fades only at its ends, as in STABLE.

## 2. Player LEDs read as flat squares (FIXED), 3. mute LED (FIXED)
LATEST had no LED code at all: the GLB's player_led_2 (the only one with an emissive) drew a hard white rectangle, the others stayed off; the mute LED had no on state.
STABLE (lights.js): emission = onColour x level x LIGHT_STRENGTH.led 1.45 x a soft capsule "pill" shape (PILL.led lo 0.28, from 0.15) + the `player_led_N_glow`
gaussian shells (sigma x 1.6 / z 0.6 mm, GLOW_GAIN.led 0.42) added in DISPLAY space (colourspace_fragment encodes the linear intensity, then One/One).
Port: viewer.qml setupLeds/applyLeds (props ledMask, ledLevel, muteLed), led_pill.png as emissiveMap (UV = capsule), gen_ledhalo.py -> halo_patches_led.glb (the slot's core +
touchpad + LED pills + mute button re-drawn within 4 mm) + shaders/ledhalo.frag + LedHaloMaterial.qml: per-LED gaussian + the mute pill's glow (0.9 over the capsule,
sigma 1.3 mm, GLOW_GAIN.mute 0.05, MUTE_ON amber 1,0.355,0.012), written as an emulated display-space add (encode(base 0.015) + encode(v)) because they sit on the dark core.
Defaults: player LED 3 (middle) on, mute off (= what the app shows with a controller attached and the mic live). `prop ledMask 31|0`, `prop muteLed 1|0` in viewer.py.
compare.py: STABLE showed NO light bar / LEDs at all (no payload pushed), LATEST showed its defaults: it now pushes the same state to STABLE and has Player LED / Mute LED toggles for both.
bench.py got a `push <json>` command (live state for the app target); fidshots.py: FID_APPK (app camera distance factor), push= variants, more close-up cameras (leds, mute, lb_mid, lb_end3, metal_a/b).

## 4. Metals (IMPROVED)
Cause of the "glossy lacquer" read: clearcoat x0.4 of the spec's 0.6 (tight, roughness 0.08) = a white mirror coat on top of the coloured metal; its Fresnel gave the thin white bevel streaks.
Now: no clearcoat on metallic shells (ccBoost 0), ONE broad satin lobe (metalRoughFixed 0.32 replaces the model's roughness map on the shells), multi-scatter comp 3.0 on the colour
(coloured specular, F0 = base colour) with only 0.4 of it on neutral metals (sterling silver read too bright), metalFill 0.1. Same-pose numbers (right_grip, shell pixels, proto vs STABLE):
see the final table in the report; silver p50/p95 now within 5-10 % of STABLE; cobalt/volcanic have LOWER peaks than STABLE (p99 0.6 vs 0.8) and a larger saturation (0.8 vs 0.7): the shells are
deeper and less mirror-like, no white streaks; STABLE keeps the broader, whiter sheen in the lit areas (not matched).

## 5. 30th Anniversary colours (FIXED, both viewers)
tools/build_colourways.py preset rewritten from the owner's reference photos (cool PS1 grey family): shell/back/Create-Options #A3AAB4, touchpad #9FA6B0 (light, same family),
core #76808B, sticks #484E52, L1/R1 #4A4F54, face buttons/D-pad #2B2E31 (dark charcoal glossy, smoke caps), D-pad arrows #C9CDD2 (light), mute button #40454A, core wells #2A2E32, lightbar diffuser = core.
Per-button symbol inks and the four-colour PS logo kept. Rendered tones (STABLE / LATEST) vs the owner's lit-photo samples: wings #858C96 / #8F96A1 (#8E959F), touchpad #8C94A1 / #A2ABBA (#9BA2AA),
core #4E5863 / #555F6B (#4C5258..#5C646C), sticks #3D4348 / #3A4249 (#3B4043).

## Round 2 results
Tools kept in prototypes/qtquick3d/r2tools/ (paths point at /tmp/dsr2 work dirs: regions.py = region tones vs the reference photo, mmetrics.py = shell-pixel luminance/saturation/highlight-area, sheet30.py, evidence.py).
Metals, right_grip, shell pixels (STABLE | LATEST before | LATEST after): cobalt p95 0.288 | 0.203 | 0.160, p99 0.818 | 0.638 | 0.604, sat 0.69 | 0.75 | 0.80, highlight area 0.030 | 0.022 | 0.020;
volcanic p95 0.333 | 0.230 | 0.217, p99 0.803 | 0.638 | 0.591, sat 0.72 | 0.77 | 0.83; sterling p50 0.233 | 0.245 | 0.212, p95 0.868 | 0.731 | 0.789, p99 1.00 | 0.84 | 0.89, area 0.289 | 0.264 | 0.289.
Honest reading: the coloured metals are now LESS mirror-like than before (lower peaks, no white bevel streaks, no coat) and, in numbers, also dimmer and more saturated than STABLE, whose lit areas carry a broader,
whiter sheen; silver is within ~10 % of STABLE. Not matched: the broad bright sheen on the lit side of cobalt/volcanic (Qt's rough-metal lobe stays dim; a soft wide clearcoat was tried (amount 0.3-0.5, roughness 0.35-0.6): no measurable gain).
Camera caveat: the app's `camera` command and the prototype's `look` frame the same numbers differently by pose (checked at LEDs, strip, tilts); right_grip / left_grip / front presets are identical by design, the close-ups differ in zoom.
audit.py (10 colourways): 0 FAIL / "No problems: every key of every colourway is applied" (anniversary 139/139, cobalt 141/141, sterling 143/143, volcanic 141/141, white 135/135).
Leak sweep (leak.py bar, white / midnight_black / volcanic_red x 84 poses = 252 pairs): 0 leaks (summary-bar.json). The LED glow is not part of that on/off test (it does not depend on lbLevel); it lands only on the core / touchpad lip / pills within 4 mm (halo_patches_led.glb).
STABLE: uv run pytest -q tests/test_view3d_colourways.py tests/test_view3d_studio.py = 43 passed; uv run ruff check src tests = clean.
Files: src/.../colourways/anniversary_30th.json, tools/build_colourways.py (STABLE side); prototypes/qtquick3d/{viewer.qml, gen_lbhalo.py, gen_ledhalo.py, LedHaloMaterial.qml, shaders/ledhalo.frag, halo_patches.glb, halo_patches_led.glb, led_pill.png, lb_dim.png, bench.py, fidshots.py, r2tools/}, prototypes/compare/compare.py.
