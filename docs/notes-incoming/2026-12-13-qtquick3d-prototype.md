> **RESOLVED 2026-12-15. Working log or brief for finished work; nothing in it is still open (checked against the code).**

# Qt Quick 3D prototype: is a native 3D Overview worth it? (2026-12-13)

Prototype: `prototypes/qtquick3d/` (`viewer.py` + `viewer.qml`; run `uv run python prototypes/qtquick3d/viewer.py`). PySide6 6.12.1 already ships QtQuick3D + AssetUtils (RuntimeLoader) + balsam + qsb, so nothing was installed. It loads the same `dualsense.glb` at runtime, with an IBL room, a key light (upper left) with a soft shadow map, damped orbit/zoom, 6 eased camera presets, colourways from `web/colourways/*.json`, and Option-drag to move the light. Time spent: about 1 h 15 min.

## Measurements (macOS, M4, 1280x820 window, the same bench harness for both: `bench.py`, adapted from `tools/presented_bench.py`)
| | current app (WebEngine + three.js) | prototype (Qt Quick 3D in QQuickWidget, MSAA 4x, shadow map) |
|---|---|---|
| idle CPU, whole process tree | **14.5 – 36 %** (3 runs; 36 % at 35 s warm-up) | **0.6 %** (0.4 – 1.0 % in every variant) |
| drag CPU (4 s scripted drag) | 43 – 55 % | 27.8 % (light-drag 34 %; no shadow 18 %; no MSAA + no shadow 23 %) |
| RSS (idle) / processes | 0.81 – 1.23 GB / 2 | **0.50 GB** (0.66 without MSAA/shadow, 0.57 – 0.72 as a QQuickView) / 1 |
| process start to first 3D frame | 1.8 s (whole app) | 1.2 s (the glTF loads synchronously inside this) |
| frame timing during the drag (in-process) | 60 fps, p95 16.8 ms, 0 dropped (page-side stats) | 61.8 fps, p50 15.8 / p95 22.8 / p99 24.3 ms, 1 frame over 25 ms |
Caveats:
- The screen-recording smoothness numbers were NOT usable. Another worker's `presented_bench` window sat in the same screen region and was recorded instead of mine. The final CPU/RSS/frame-timing runs used a no-recording mode, auto-retried until no other worker's process was alive, and are flagged `contaminated_by: []` (JSON in `/tmp/dsq3d/cpu_*.json`). The first two runs (app 60 fps / 0 repeated frames; early proto 6 % drag) pre-date the guard, and that proto run had a broken shadow pass.
- The app run includes live simulated data, waves and the intro. The prototype has no live data, so idle is the 3D path only. Live lights/sticks would add frames, but Qt Quick 3D renders on demand.
- The drag CPU gap is smaller than the idle gap. The sample() profile showed no single hotspot; shadow and MSAA are not the main cost (no shadow still gives 18 %). The QQuickWidget path is capped at 60 fps; as a QQuickView window the prototype ran 117 fps for 37 % (cheaper per frame).
- The prototype's 0.5 GB is mostly decoded textures, not WebEngine: the GLB has 219 MB of RGBA (two 4096² maps = 134 MB). Downscaling those to 2048² would help the web viewer as well.

## Visual fidelity (`compare-*.png`: left = app, right = prototype)
- Good: the glTF loads with every texture, the normal maps and clearcoat, and the colourways map well (white, midnight black, cosmic red, cobalt blue, nova pink checked). PBR plus the IBL room gives convincing gloss, and the 3/4 views look excellent. The key light is movable and costs about 6 % CPU while dragging. The shadow is soft and works (shadow map: PCF, default settings).
- Gaps: (1) the lightbar is pale and thin. Qt's importer drops `KHR_materials_emissive_strength`, I restored x1.25, and it still lacks the saturated fade, glow and bleed of lights.js. (2) The shadow is softer and further from the shell than the web's baked contact shadow, and the floor "pool" is a plain blended plane. (3) There is no Khronos PBR Neutral tonemap in Qt (only linear / aces / filmic / hejl), so the whites are slightly warmer. I used linear and brightened the exposure by hand. (4) The PS logo and symbol overlays are weaker in the front view, and colourway overlay PNGs and `symbol_tint` are not mapped. (5) Custom shader parts (lightbar fade, ink, glass) need CustomMaterial plus qsb.
- Custom shader work is feasible, but nothing in the prototype proves the lightbar can reach the web look.

## Effort for a full port (1 developer): about 4 – 6 weeks
Rig and live state (sticks, triggers, buttons, touch points): 3 – 4 d. Lights, emissive, glows and haptic ripples (CustomMaterial or ShaderEffect, qsb): 4 – 6 d. Camera (presets, ease, zoom-to-cursor, limits, auto-rotate, sway) plus the studio-light/env presets (the web re-bakes PMREM per frame; Qt needs pre-baked HDRs or a baked probe): 4 d. Colourways (overlays, ink, symbol tint, cross-fades): 3 d. Overview integration: 5 – 7 d. That means a transparent QQuickWidget over the page, re-doing the web page's waves/pill/credit/light-orb in Qt, intro/reveal/fade, set_frame and compact mode, and reduced-motion. Then 3 d for tests, tools and snapshot-script migration, and 3 – 4 d for Windows QA and packaging.

## Risks
- Windows/GPU: Qt Quick 3D uses RHI (D3D11 by default). Shadow maps and 4x MSAA cost more on iGPUs, so the shadow would need a baked-blob fallback.
- Quick3D has no software fallback, so the existing 2D fallback must stay.
- Python plus RuntimeLoader loads synchronously (about 1 s, on the UI thread). Pre-converting with balsam would fix that.
- Packaging: QtWebEngineCore is 650 MB on disk. The Quick3D stack is about 40 MB, so roughly 600 MB less to ship if WebEngine goes away entirely, but other pages may still use it.
- Fidelity: the lightbar and the Neutral tonemap are the visible gaps.

## Recommendation: worth pursuing, with a 1-week gate
The measured wins are idle CPU (0.6 % against 14 – 36 %, which is the owner's actual complaint), RAM (about half), the process tree (1 against 2), startup and packaging. The drag path is cheaper but not near zero (18 – 37 %, with a Python input driver in the loop). Do a one-week spike before committing: (a) a transparent QQuickWidget over the waves, (b) the lightbar / emissive look, (c) a texture downscale to 2048² to confirm about 300 MB, (d) live state driving the rig. If (a) and (b) work, port it; if not, keep the web viewer and fix the idle loop there instead.

Screenshots (`<local media folder>/dualsense-qtquick3d-proto/`): `compare-front.png`, `compare-right_grip.png` (3/4 view; the app's own set has no studio preset), `compare-back.png`, `compare-cosmic_red.png`, `compare-midnight_black.png`, `compare-cobalt_blue.png`, `compare-nova_pink.png`, plus the single `app-*.png` / `proto-*.png` and `proto-lightmoved-right.png` / `proto-lightmoved-left.png` (Option-drag light move).
Files: `prototypes/qtquick3d/{viewer.py,viewer.qml,bench.py,shots.py,compose.py,gen_env.py,run_all.sh,run_cpu.sh,studio_env.hdr,pool.png}`. The app was only run read-only through `bench.py`, and I did not touch `src/`, `tests/`, `tools/`, `docs/` (apart from this note), pyproject or uv.lock.
