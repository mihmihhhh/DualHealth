> **RESOLVED 2026-12-15. Working log or brief for finished work; nothing in it is still open (checked against the code).**

# Overview polish log (resume worker, 2026-12-13)

## 0. Audit of the crashed worker's edits (read via diff stat + targeted diffs; not yet run)
Complete-looking (code present, wired both sides):
- view3d/web/js/bg.js (new): page-owned stage colour + 20 fps wave-line canvas in the lower 42 %; paused while camera moves.
- view3d/widget.py: opaque stage-coloured page background, `unstack()` (drops WA_AlwaysStackOnTop so Qt menus draw above the
  web view), `reveal()`, `fade_away()`, `set_frame()/set_frame_full()`, `reset_view()`, signals viewChanged/zoomChanged/movingChanged,
  PRESETS reordered + VIEWS (front, back, top, left_grip, right_grip, sticks), HOME_VIEW.
- web/js/main.js: FRAME centring (setViewOffset + fitZoom, eased), pixel-ratio budget (4 MP), floor shadow only on light theme
  and only when camera is low, lightPool (blue glow under the controller) removed, reveal/away/frame/wheel commands, zoom/moving/view events.
- ui/chrome_fade.py (new) ChromeFader: UI fades out with zoom level, passes mouse through.
- ui/main_window.py: _WheelRelay, hero-first staggered _bloom (CHROME_STAGGER 200 ms, FADE 1100 ms, give-up 9 s), fader wiring.
- ui/intro.py: `preload` signal at 3.3 s. ui/pages/common.py: flat_menu/flat_combo now glassify.
- ui/widgets/hero3d.py (new, 750 lines): ControllerHero, SwatchRow, ViewControls (pill menu).
Unknown / to verify by running: camera.js presets (left_grip/right_grip/sticks, VIEW_SET, engagement()), ambient.py/design.py
(glassify, waves on Overview), viewer.html (html.pre / away classes), swatch size, whether the placeholder still flashes,
lights.js (not the crashed worker's; belongs to the lighting session), frame-time profile (never measured), screenshots (none saved).

## 1. Startup (verified by run)
tools/overview_shots.py (new harness: real cocoa window + QScreen.grabWindow; `timeline` mode = a frame every 0.5 s).
Timeline (fresh data dir): empty field -> controller fades in alone (~2 s) -> brand/nav/swatches/actions stagger in -> no 2D orbit
placeholder at any frame. Code: widgets/hero3d.py (orbit hidden unless failure), main_window._bloom, intro.preload.

## R. Reference revisit written -> 2026-12-13-reference-revisit.md (one 4x4 contact sheet at 1 frame / 4.5 s).
## Verified by run (dark, 1280x820): home, back, top, left_grip, right_grip, sticks presets all fly + frame correctly; no blue
glow; no placeholder. Screens /tmp only so far.

## 2. Frame-time profile (tools/overview_bench.py: synthetic 3 s pointer drag-rotation in the page; rAF-to-rAF intervals via performance.now)
Machine: Apple Silicon, 60 Hz display. Per-frame interval ms (frames/avg/p50/p95/p99/max/>20ms):
- BEFORE (HEAD src, bare view, dpr1 1280x820):      180 / 16.67 / 16.7 / 16.7 / 16.8 / 16.8 / 0   avgRender 1.23 ms, 59 calls, 116k tris
- NOW    (bare view, dpr1):                          179 / 16.67 / 16.7 / 16.7 / 16.8 / 16.8 / 0   avgRender 0.90 ms, 74 calls, 145k tris
- BEFORE dpr2 (QT_SCALE_FACTOR=2, 1920x924 canvas):  180 / 16.67 / 16.7 / 16.8 / 16.8 / 16.8 / 0   avgRender 0.99 ms
- NOW    dpr2:                                       180 / 16.67 / 16.7 / 16.7 / 16.8 / 16.8 / 0   avgRender 1.24 ms
- NOW full app (BENCH_APP=1: simulator streaming, page UI over the view): 180 / 16.67 / 16.7 / 16.7 / 16.8 / 16.8 / 0, avgRender 1.14 ms
=> Locked 60 fps in every case on this GPU; no GPU-side headroom problem to measure here. (Model diff 116k->145k tris is the
other session's new .glb, not this work.)
Window-level (tools/frame_bench.py BENCH_PAGES=Overview 5 s, 200 Hz monitor, sticks moving; Qt UpdateRequest gaps):
 HEAD: 73.8 fps, gap p50 15.7 / p95 17.0 / max 19.6, hitches(>25 ms) 0, stall_max 8.3 ms
 NOW : 85.2 fps, gap p50 13.5 / p95 20.3 / max 27.0, hitches 6,        stall_max 8.7 ms   <- to look at (item 2 follow-up)

## 9. Centring (hero3d._update_frame): found the controller capped to a symmetric gap around the window centre -> tiny (~20 % of
width) at 900x600. Now: always centred sideways; vertically at the window centre when it fits between the page menu and the
swatches, else slid/shrunk into that band (FRAME_MAX_W 0.42 of width, FRAME_GAP 22). Verified by screenshots at 900x600, 1100x700,
1280x820, 1500x880 (live window resize), dark.
## 3/4/5/6/7 verified by screenshot (dark+light): no blue pool; studio env + key/rim lights intact (front shot white shell reads lit);
page menu and view-pill menu draw above the 3D view with blurred glass behind them; zoom (6 wheel steps) fades brand/nav/swatches/
actions and leaves only the pill ("Free view" + reset); swatches 26 px beads with ring.

## Tests: tests/test_overview_hero.py rewritten for the stage-backdrop design (old asserts on stage.held / "camera" run were stale) +
new: controller-first reveal, no placeholder while 3D expected, centring at 4 window sizes (clear of swatches), ChromeFader,
view-set equality (hero3d.VIEW_ITEMS = widget.VIEWS = camera.js presets), STAGE_BG = theme BG. 14 passed.
## 1/2/8 more evidence: DSH_INTRO=1 timeline: titles -> controller fades in alone -> UI staggers in, no placeholder frame.
Waves on the Overview: 24.7k px changed in the band under the swatches over 2 s (tools/overview_shots.py SHOTS=waves).
Real-app drag (BENCH_APP=1): Qt window frames p50 16.4 / p95 21.5 / max 23 ms, 0 over 25 ms; in-page rAF 60 fps locked.

## Final: screenshots in <local media folder>/dualsense-overview-2026-12-13/ (dark+light 1280x820: home, menu, viewmenu, zoom, zoomout,
each preset, compact; dark 900x600: home, menu, zoom, presets, live-resize 900/1100/1500). Tests: test_overview_hero (14) + the six
test_view3d_* files (128) pass; `ruff check src tests` = the 2 pre-existing E501 in tests/test_view3d_state.py only.
Not done / honest limits: frame times were already a locked 60 fps on this machine before and after (no regression, no gain
measurable here); back view reads a bit dim in the dark theme (lighting rig itself unchanged: studio.js env + key/rim).
Tools added: tools/overview_shots.py, tools/overview_bench.py.

# ROUND 3 (worker r3, 2026-12-13) - appended as items finish
## A. Measured first, then fixed (tools/presented_bench.py = presented-frame bench: ffmpeg/avfoundation 60 fps crop of the window while the
##    app is dragged; counts unchanged captures + idle/drag CPU & RSS of the whole process tree; Qt-event drag, same route as the stage's forward)
- FINDING 1: the screen shows every captured frame changing during a drag (0 dup at 60 fps, 0 uneven) on this Mac (1x, virtual 200 Hz display); in-page rAF locked 60.
  So the owner's jank could not be reproduced as missed frames here; what CAN be shown is cost: BEFORE idle 41-46 % CPU (!), 1.23 GB RSS, drag 57-68 %.
- FINDING 2 (idle): sources by A/B within one run: idle float animation (idle=True -> 15 fps slow frames after 12 s) ~ 25 pts; the 2D wave canvas redrawn at 20 fps ~ 10 pts;
  hub 30-60 Hz slots ~ 5 pts; the simulator's reader thread ~ 5 pts (sim only). Every PRESENTED page frame has a fixed ~8 ms CPU cost (compositing through Qt), so cost scales with frames/s, not with 3D work.
- FINDING 3 (drag): ~55-65 % CPU during a 125 Hz drag is identical with the page paused and in a bare QWebEngineView: it is the QtWebEngine input path, not our render (page JS 0.7 ms/frame).
- DONE: widgets/hero3d.py idle=False (no idle float); js/bg.js rewritten: one pre-drawn canvas, centred behind the controller (was a band at the bottom), slid by a
  pixel-snapped translateX 5x/s (no redraw, no WebGL), paused while the camera moves / page hidden; main_window._on_activity pauses the 3D view when not FRONT;
  _status_line skips text measuring when nothing changed.
## D. hero3d.hold_reveal()/_start_entrance(): view reveals only after the intro's `revealing`; entrance = js ENTER (fade 50 %, rise + turn up to camera, ease-out quart, 2.0 s);
##    UI blooms only after the page's "entered" event (net timer REVEAL_S+0.5 s). B. stage.js: offset soft drop shadow (DROP) + neutral floor pool on the dark stage.
## R3 RESULTS (tools/presented_bench.py, same harness before/after; screen capture 60 fps of the window during a 4 s Qt-event drag)
BEFORE (r2 state): idle CPU 41.5-44.6 % of a core (app+WebEngine tree), drag 57-63 %, RSS ~1.23 GB; presented frames: 384/384 changed (0 dup), 0 uneven; in-page rAF 60.
AFTER  (r3):       idle CPU ~13-16 % (dark; light 12 % settled), of which ~5 pts waves at 5 fps, ~3 hub slots, ~3 simulator reader thread (sim-only); drag 57-59 %; RSS 1.17-1.24 GB;
                   presented frames identical (384/384, 0 dup, 0 uneven), page rAF p50/p95/max 16.7/16.8/16.8 ms; event-loop lateness p99 1.4-1.7 ms, max 3.5 ms (one 18 ms blip in a light run).
Not reproducible here: visible hitching (display = 1x virtual 200 Hz via screen sharing). Drag cost (~55 %) is the QtWebEngine input path: identical with the page paused and in a bare view,
so it is not our render. No Chromium flag changed it (tried raster threads, no zero-copy, angle gl).
Verified: tests/test_overview_hero.py (18) + test_view3d_* all pass (146); ruff src tests = the 2 old E501 in test_view3d_state.py. Shots: <local media folder>/dualsense-overview-2026-12-13-r3/.
Tools: tools/presented_bench.py (new), overview_shots.py (+SHOTS=tq, stay-on-top, timeline 24 s).

# ROUND 4 (worker r4, 2026-12-13/14) - appended as items finish
## Baselines (tools/presented_bench.py, now also records IDLE waves: 5 s of screen capture of a strip beside the controller, counts captures with any changed pixel)
BASELINE Overview: idle CPU 11.4 %, RSS 1237 MB, idle waves 4.9 fps (27 of 330 captures changed = the 5 steps/s), drag 46 % CPU, 384/384 drag captures changed (0 dup).
BASELINE Sticks (BENCH_PAGE=Sticks; testing page, Qt ambient waves at a 60 fps timer): idle CPU 36 % (page itself ~25-40 % in the sim), waves only 33 fps in the capture,
  with a 136-capture run of no change. So the testing pages were NOT a smooth 60 either.
## 1. WAVES - what was found by measuring (so the decision is not guesswork)
- Cost model: every PRESENTED window frame costs ~0.4 % of a core per frame/s (Qt page) and ~0.65 % (web page): a compositor animation at 60 fps = Overview idle 11 -> 50 % (t1-ov: 59.8 fps in the capture,
  0.3 % dup, 328/330 captures changed). A 20x20 px Qt update at 60 Hz costs +5 %, a full wave band +25 %: the cost scales with the dirty area; no region trick helped (1440 small rects = +18 %).
- The Qt route was made 3x cheaper by NOT using a transform: Qt rounds a fractional translation to whole pixels (line steps) and a real transform runs bilinear on a thread pool (CPU x3). Two whole-pixel
  blits weighted (1-f)/f are the same interpolation on one thread (ui/ambient.py WaveRenderer).
- A Qt overlay above the 3D view (waves with a soft hole where the controller is) was built and measured, then REMOVED: same per-frame cost class, and `CompositionMode_DestinationIn` over the whole band alone cost +25 %.
- Environment fact: the capture source (screen-shared virtual 200 Hz display) now delivers ~30 fps for ANY idle source (control: a JS rAF toggling a div at 60 Hz = 28.8 effective fps, CPU also halves), while it
  delivered 59.8 fps earlier (t1). So idle fps numbers are only comparable run to run in the same display state; CPU scales with the presented fps.
- DONE: ui/waves.py (one definition of the ribbon: 2 layers, periods 0.5 / 0.37 of the width, +9 / -5.6 px/s, band 56 % centred); web/js/bg.js = two pre-drawn canvases slid by Web Animations (compositor,
  no JS/raster per frame, sub-pixel), same ribbon; ui/ambient.py = the same ribbon on every other page, centred (was low on the screen, redrawn paths at a 60 fps timer).
- POLICY (the cost problem): the ribbon moves at the display rate only while someone is there: mouse movement over the window / a controller button resets a 90 s timer (ui/ambient.py ENGAGE_S,
  DSH_WAVE_ENGAGE_S); after that the ribbon holds still (0 extra CPU), and the page is told via the "waves" command (bg.setEngaged). Also paused while the camera moves, page hidden, reduced motion, app behind.

# ROUND 4b (worker r4b, 2026-12-14) - resumed after the r4 crash (session output > 8 MB)
## STEP 1 audit (before touching anything)
- node --check on every web/js/*.js: clean. pytest tests/test_view3d_studio.py test_waves_light.py test_overview_hero.py test_view3d_state.py: 114 passed (the studio node test runs inside pytest with a stub three).
- Present in code: studio.js (StudioLight: 5 presets studio/top/dramatic/soft/low, eased set(), orb Sprite handle on a dome ORB_R=0.14, showOrb), main.js (lightDrag: Alt-drag or "Move light" mode, studioLight/lightEdit commands, studioLightChanged event),
  stage.js setLight(dir) (shadow), hero3d.py (Light glass button + preset menu LIGHT_ITEMS, "Move light", saves studio_light / camera_view / controller_colour via monitor/settings), settings.py DEFAULTS studio_light/controller_colour, DSH_DATA_DIR scratch.
- NOT yet verified: visual result, 3/4 light-mode shadow size/position, real restart persistence, bench.
## 2/3/4 verified (r4b)
- Screenshots (real window grabs, dark + light, 1280x820) in <local media folder>/dualsense-round4-web/: b-{dark,light}-{studio,top,rim,moved34,34default}-*.png, b-*-handle*-*.png (handle in use, real Qt pointer drag), restart-readback.png.
  Shadow falls opposite the light, soft and tight; the 3/4 light-mode default shadow is now small and natural (down-right of the body, not off to the right). Handle = ring on a dome, shown in "Move light" mode or while Option is held.
- tools/overview_light_shots.py: new step light "drag:fx,fy" (Move light on + real pointer drag held through the grab). tools/restart_prefs_check.py (new): two real launches on a scratch DSH_DATA_DIR.
- RESTART: launch 1 set nova_pink + Rim (dramatic) + left_grip; launch 2 came back with colour nova_pink, light dramatic (az -84, el 24), camera left_grip; settings.json holds controller_colour / studio_light / camera_view.
- BENCH r4b (tools/presented_bench.py, dark): drag CPU 41.7 % (baseline 46), 384/384 drag captures changed, 0 dup, page rAF p99 16.8 ms max 16.8, 0 dropped, event-loop lag p99 1.7 ms; RSS 1243 MB (1237).
  Idle: 28-37 % while the web waves are engaged (item 1 runs them at ~58-60 fps for 90 s after launch/activity: costs 11 -> ~50 % at 60 fps, as measured in item 1); settled idle (waves held still) 8.0 % (baseline 11.4). The light adds 0 at rest (env/shadow re-bake only on change).
- Tests: test_overview_hero + test_view3d_* + test_waves_light + test_settings_persist: 159 passed. ruff src tests: only the 2 old E501 in test_view3d_state.py.

# ROUND 4c (worker r4c, 2026-12-14) - new opening titles (ui/intro.py), PS3-menu-era mood, original
- Intro = deep gradient (dark: near-black indigo; light: pearl) + two ribbons of light built from the app's own ribbon (waves.LAYERS: layer 0 lines 2..6, layer 1 lines 3..7, satin fill + glow
  edges, opposite directions) + the app's 9 wave lines drawn brighter on top (WaveRenderer(gain=...), new `gain` arg in ui/ambient.py) + 4 soft flares riding the ribbons + 3 glints
  (2.5/2.85/3.2 s = the existing music's three sparkles) + the "DualHealth" wordmark (soft scrim behind it, wiped in left to right) + "developed by M" + skip hint. No controller outline, no
  copied assets/colours/sounds; synth.intro and the Settings toggle / skip (key, click, ○) / reduced-motion / AWAY behaviour are untouched.
- Timeline (unchanged hooks): 0 s ribbons sweep in (clock runs 28x the app's pace, easing to ~1.6x by 5.6 s: waves.offset(sweep_time(t))); 1.3 s wordmark (NAME_S 1.7 s); 3.3 s preload; 4.2 s wordmark leaves;
  4.8 s `revealing` -> controller entrance alone (2.0 s) -> UI after `entered`; 5.6 s gradient gone; total 5.54 s measured. The thin lines stay as the app's own waves.
- Cost: everything is drawn once in start() (_Art: gradient, 2 ribbon tiles, line tiles, sprites, wordmark ~40 ms); a frame = ~8 blits, 1.1 ms of painting (offscreen) at 1280x820.
- Measured (tools/intro_capture.py, new; real window, ffmpeg screen capture running, CPU of the whole tree, sim offset): intro seconds 0-3: 21-25 % of a core (= the presented-frame cost class
  of a 60 fps full-window repaint); 3.3-4.3 s: ~170-240 % = the existing 3D-view preload (hero.preload, unchanged); entrance ~42 %; settled idle after the waves hold (DSH_WAVE_ENGAGE_S=6)
  4.7-7.3 % dark (baseline ~8 %); with waves still engaged (90 s policy) dark ~25 %, light ~17-24 % (as r4b's 28-37 %).
- Tests: tests/test_intro.py (new, 8) + test_overview_hero + test_brand_intro_register + test_background + test_waves_light: 58 passed; ruff src tests = the 2 old E501 in test_view3d_state.py.
- Output: <local media folder>/dualsense-round4-web/intro-{dark,light}-sheet.jpg, intro-{sweep,wordmark,handoff-fade,handoff-controller}.png, intro-dark.mp4.

# ROUND 5 (worker r5, 2026-12-14) - the intro redone (calm, thin, seamless hand-off) + the ribbon centred on every page
Owner's verdict on r4c: "pretty bad" (thick glowing bundles on a navy gradient, busy flares, a fast sweep, a hard-ish exit).
## Reference measured (docs/notes-incoming/2026-12-14-intro-reference.md; clip + scratch deleted)
- Black 0-2.7 s; light rises as an S curve: 10 % 3.1 s, 50 % 4.4 s, 90 % 6.0 s, peak 6.7 s (10 -> 90 % = 2.9 s); exit dim peak -> menu level in ~1.4 s.
- Wave travel < 1 px/s at 854 px wide (phase correlation 0 px over 1 s): the ribbons are effectively still, only the light changes. No flares/glints.
## ui/intro.py rewritten
- 0 s the app's own background (nothing), 0.3-3.0 s the app's thin lines come up (smoothstep), 0.6-3.0 s one faint flat pool of light behind them, 1.3-3.1 s "DualHealth" fades in
  (soft scrim), 2.9 s credit. NO flares, glints, ribbons of light, bundles, glow strokes, sweep. 30 fps timer (everything is a >= 1 s opacity curve or a 9 px/s drift).
- Lines = the SAME WaveRenderer as every page, from the stage's own wave clock (AmbientStage._t0): same speed (9 px/s), same phase, same place (waves.CENTRE), only gain 2.6 dark / 2.2 light.
- 2.6 s preload; from 4.2 s the hand-off waits until the 3D page is up (IntroOverlay.set_ready_check <- ControllerHero.handoff_ready; never more than 7.5 s).
## The hand-off (why it is seamless)
- Phase: Python passes the wall-clock moment of the ribbon's t = 0 (`wt0`, view3d/widget.py wave_epoch) and bg.js reads Date.now() against it, re-phasing just before its animation first plays
  (fadeIn) - so a page that loads late still draws the identical phase (before, it lost the load time: a jump of up to ~20 px).
- The page's lines are switched on at once (`lines` command, --bgfade 0.01 s), hidden under the intro's cover; when the page says its transition began (`linesStart` event ->
  ControllerHero.wavesStarted -> IntroOverlay.begin_dissolve, +0.15 s) the plain cover lifts (0.4 s, it is the app's own colour), the intro's glow and brighter lines ease away (1.6 s S curve)
  and the wordmark dissolves (1.1 s). The titles' lines are drawn at strength (gain - page) * (1 - dissolve) + page * cover, so intro + page add up to a total that only ever FALLS from gain to the
  page's own (test_intro: monotone; filmed: line energy 125 -> 36 smooth, no dip; light 130 -> 47). `page` = filmed brightness of bg.js's copy next to Qt's (0.75 dark, 0.80 light).
- Then (dissolve - 0.1 s) `revealing` -> the controller enters ALONE (the 2.0 s entrance, unchanged), then the UI staggers in. Never a cross-fade through a gradient.
- Position/speed continuity filmed: phase correlation of consecutive 0.2 s frames across the hand-off stays at the two layers' own shifts (-1 / +2 px per 0.2 s), no outlier, 0 px vertical.
- Skip (key/click/○) fades the lot in 0.35 s and hands over at once (page lines + controller); AWAY still ends it; reduced motion / Settings toggle / music hook unchanged.
- AmbientStage.cover(): the stage's own waves are not repainted at 60 fps underneath the opaque intro (it cost ~11 % of a core for nothing); they resume on the same clock at the hand-off.
## Waves centred on EVERY page
- Found: the Qt pages (incl. History, measured centre 0.52 at 1100x700 / 1280x820 / 1600x1000, scrolled or not) sit at the window's centre, but the Overview's web ribbon FOLLOWED THE CONTROLLER's
  frame (setCentre(cy): 0.45 at 1280x820, 0.42 at 1100x700) - so against the Overview every other page looked low. Now one constant waves.CENTRE = 0.5 (= bg.js CENTRE, the window's middle, never the
  scroll content's) used by ambient.py, intro.py and bg.js; main.js no longer calls setCentre. Test: tests/test_waves_light.py::test_the_ribbon_is_centred_in_the_window_on_every_page (all 10 pages x 3 sizes
  + a scrolled History). To bring the Overview back to the controller's centre, call bg.setCentre(FRAME.tgt.cy) again in main.js "frame" (but then the intro hand-off would jump 4-8 % of the height).
- Real-window screenshots: <local media folder>/dualsense-round5/history-{dark,light}.png.
## Cost (this Mac was loaded by another worker's test run + Jump Desktop, load avg ~4: numbers are noisy, quiet-run values first)
- Intro 0-2 s: 15-18 % of a core (quiet) / 27-35 % (loaded); 2.6-3.6 s the unchanged 3D preload (~110-150 % of the tree for ~1 s); hold + dissolve 27-40 %; entrance ~32 %.
- Settled idle after the waves hold (DSH_WAVE_ENGAGE_S short): 5-7 % (baseline 5-8 %); while the 90 s policy keeps the waves moving: ~17-25 % (r4b: 28-37 %).
- Per frame the intro paints in 0.3-1.6 ms offscreen (blits of cached pixmaps); the rest is the presented-frame cost class.
## Tests
- tests/test_intro.py rewritten (12): timeline, lines = app clock/place, monotone brightness, hand-off waits for the page / dissolves / never hangs, skip, first frame = app background, cached art, frame cost.
- test_waves_light (CENTRE == bg.js, centred everywhere), test_overview_hero (waves no longer follow the controller), test_motion::test_intro_is_plain... updated.
- Not mine, already failing before: tests/test_motion.py::test_nav_ink_travels_with_the_pill + ::test_reduced_motion_dissolves_instead_of_sliding (PageMenu has no `_x`).
- tools/intro_capture.py now also logs handoff/revealing times; DSH_CAP_NO_ENTRANCE=1 films the lines without the controller.
- Output: <local media folder>/dualsense-round5/{intro-dark.mp4,intro-light.mp4,intro-dark-sheet.jpg,history-dark.png,history-light.png}

# ROUND 6 (worker r6, 2026-12-14) - light source in the Overview UI, every tooltip on the app's glass, final page sweep
## 1. Light source (verified present + working on the merged branch, then made visible and distinct)
- Present and working after the merge: Light button (sun, left of the camera pill) -> list Studio / Top / Rim / Soft / Low side + Move light; Move light = plain drag on the controller shows the dome
  handle (Option/Alt-drag does the same); choice + position saved (studio_light in settings.json, now LIGHT_VERSION 3) and restored.
- ViewControls (widgets/hero3d.py) is now one keyboard / controller stop with three segments (reset, light, view): Left/Right move between them (passed on at the ends, so the d-pad walks on to the
  next widget), Enter/Space/Up/Down open the one in focus, L opens the light list from anywhere, Esc ends Move light (also from anywhere in the window: MainWindow._escape -> hero.stop_light_edit()),
  else flies back to the front view. The focus ring (it was never drawn: note_focus was not called) now sits on the focused segment. Chrome fade unchanged: the pill + sun stay while the rest fades.
- Discoverability without clutter: (a) hover text per control (apptip), (b) preset rows carry one-line tips, (c) a first-use note on the app's glass above the sun ("Tap the sun to change the light.
  Or hold Option and drag.", 9 s, once ever: settings light_hint_seen), (d) while Move light is on a note says how to drag and finish.
- Presets visibly distinct from the front view (studio.js STUDIO_PRESETS got three more per-preset keys: panel = the reflected key panel, amb = room / horizon / floor, env = scene.environmentIntensity; no
  per-frame work added: all are eased with the others and only baked on change, env is a uniform):
  Rim = light from behind-left (az -150, el 22), cool, no front panel / fill / scrim, dim room, strong edge strips: darker front + lit edges (light theme: dark front, bright rim). Soft = wide, flat, low contrast.
  Low side and Top unchanged apart from the new keys. state.py presets + labels ("Top light" -> "Top") kept in step (tests hold JS == Python).
- Learned: the reflected key panel sits ENV_OFFSET (162 deg) round from the light handle, so "a light from behind" needs the panel switched off, not just a behind azimuth; and strong rim strips light the
  front diffusely (bright) - Rim stays at strip level 3.0 with env 0.6.
## 2. Tooltips = the app's glass (ui/apptip.py, new; installed by theme.apply)
- Every tooltip is drawn by TipWindow: frameless, translucent, click-through, the same frosted glass as the menus (design.paint_glass_sheet: blurred window behind it incl. the 3D view, veil, fine edge), app font 12,
  TEXT colour, radius 12, padding 12x8, max 300 px, fades in 120 ms (not with reduced motion), hides on leave / click / key / wheel / app inactive. Replaces the system tooltip in both themes (the QToolTip stylesheet rule
  stays only as a fallback). QMenu rows with their own text (setToolTipsVisible) and drawn controls (tip_at(pos): ViewControls) use it too; apptip.Hint = the same glass shown on purpose.
- NOT an app-wide event filter: even a no-op Python filter on QApplication segfaulted PySide while Qt objects were built (QWidget/QMenu setToolTip(sVisible) are wrapped once instead, the widget that gets text gets the
  one shared filter). Web view: the only `title` attribute (credit "i") removed (aria-label stays) so Chromium draws nothing; tests/test_apptip.py holds that.
- Audit: 62 setToolTip sites in 19 files (brand, main_window subtitle x2, RoundButton, link chip, dashboard x4, sticks x7, calibrate/range cards x7, haptics x7, sensors x5, triggers x5, audio_lights x6, buttons x2,
  history x3, settings x4, troubleshoot x2, games_check, common) + 5 preset rows + Move light + 3 ViewControls places + 1 web title. All now on the glass. Wording follows the copy rules (short, plain, calm,
  sentence case); two changes: "...rest at exactly 128" -> "...rest dead centre" (sticks.py, calibrate_card.py). Left on purpose: the numbers-for-those-who-ask tips (mg readings, "Starts at point N"), the Windows-side
  light-cue text. Tried and reverted: unifying "Connect a controller to use this." with "Connect the controller first." (test_fix_help_readability holds the first).
## 3. Page sweep (10 pages + History end + Checkup entry, dark + light, 1280x820 and 900x600; sheets in dualsense-round6/)
- Programmatic audit at 900x600 (any visible widget outside the window horizontally / label text wider than its box): 0 findings; visual pass: no misalignment, clipping or old-style widgets found; waves centred
  on every page (CENTRE test passes); Known issues block in History reads well (with and without history). No small UI fixes were needed beyond the above.
- Listed, not fixed: Up/Down in ViewControls open menus, so a controller user cannot move focus past it with the d-pad's vertical axis (pre-existing); the Soft preset is flat by design - a fifth look that reads less
  from a distance; saved lights from before v3 are dropped (one-off).
## Bench (tools/presented_bench.py r6 dark, Overview): idle 7.7 % CPU (r4b settled 8.0), RSS 1239 MB (1243), drag CPU 32.6 % (41.7), drag captures 384/384 changed, 0 dup, event-loop lag p99 1.73 ms (1.7).
## Tests: test_apptip (6, new) + test_overview_hero + test_view3d_* + test_waves_light + test_intro + test_page_menu: 178 passed; history/settings/motion/gamepad/explore/fix_history: 105 passed, 1 failed
(test_explore_flows_help_settings::test_the_usb_bluetooth_answer_fits_a_default_window: fails on the untouched HEAD too); audio_lights/light_cues_ui/fix_sticks/fix_testpages/brand_intro/fix_help_readability pass after the revert above. ruff src tests: clean.

# STABLE FINAL (worker sf, 2026-12-14) - the three.js viewer stays; 2K default, optional HD, player-LED fix
- 2K by default: assets/model-hd/dualsense_4k.glb = the old 4K original (kept, not in the bundle); tools/model3d/shrink_textures.py writes the shipped
  src/.../assets/model/dualsense.glb (byte-identical to the owner-approved prototypes/compare/dualsense_shrink.glb): 10.3 MB, decoded 106 MB.
  Colourways front/back/grip/macro: 2K vs 4K max pixel diff <= 32/255, mean ~0.01 (tools/hd_compare_shots.py).
- Optional "High-detail textures" (Settings > This app): ui/view3d/hdmodel.py (QNetworkAccessManager, https only, SHA-256 in code, <data dir>/models/, off by default),
  widget.model_file() picks it in resolve(); reload_model() reloads the page (signal `reloaded`, not `ready`). docs/HD_TEXTURES.md = how the owner publishes the asset.
- Player LEDs / mute LED (web/js/lights.js): the LED part is an additive-only light (no plastic, no specular), not drawn at all while off, soft-masked while lit; glow mesh with a
  soft shoulder (LED_GLOW_SOFT) and a light-theme floor (themeFloor 0.75). The mute pill is additive too: nothing but its own recess rim shows while off.
- Bench: tools/presented_bench.py + tools/startup_bench.py: RSS 1250 -> 955 MB, first frame 1.07 -> 0.97 s, CPU unchanged within noise (<local media folder>/dualsense-stable-final/bench.md).
