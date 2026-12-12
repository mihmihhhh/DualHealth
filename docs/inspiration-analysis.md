# Inspiration Video: Frame Analysis

> Source: tweet by @JaydenDavisNC, https://x.com/JaydenDavisNC/status/2131377384796618921
> Local copy: `reference/inspiration/inspo_jaydendavis.mp4` (gitignored, personal reference only, never redistribute).
> First-pass analysis by the baseline agent, 2026-12-11. **The next agent should deepen it** (see §8).

## 1. File facts
| | |
|---|---|
| Resolution | 3420 × 1974 (a HiDPI/Retina screen recording of a browser) |
| Frame rate | ~57.5 fps (screen capture, slightly variable) |
| Duration | 72.1 s, 4146 frames |
| Content | Someone using a **web-based interactive 3D DualSense viewer** with the mouse. It's not a pre-rendered animation. |

Analysis artefacts (gitignored folder `reference/inspiration/`):
- `overview/sec_XX.XXs.jpg`: one frame per second
- `analysis/sheet_0.jpg`, `sheet_24.jpg`, `sheet_48.jpg`: contact sheets (0–24 s, 24–48 s, 48–72 s)
- `analysis/strip_face.jpg`: frame-by-frame strip of a ○ button press (frames 1004–1038)
- Scripts used: `tools/video_analysis/*.py` (OpenCV). Run them with a venv that has `opencv-python-headless` + `numpy`:
  - `frames.py <video> <outdir>`: metadata, a motion timeline and per-second frames
  - `sheet.py`: contact sheets
  - `grab.py`: full-res crops at given times
  - `region.py`: detect presses in screen regions
  - `strip.py`: frame strips
  - `diffmap.py`: bounding boxes of localized changes

## 2. Timeline (what happens)
| Time | Action |
|---|---|
| 0–1 s | Idle, front view, **Glacier White** |
| 1–4 s | Mouse drag rotates the model: back view (Sony label, CE marks, "SONY" embossed), then ¾ view, then back to front |
| 4–5 s | Cursor moves over the controller (hover feedback) |
| 5.5–13 s | **Colour swatches clicked**: Midnight Black → Cosmic Red → (blue) → Galactic Purple → Nova Pink → Red. The colour swaps **instantly** (within 1 frame, no fade). The lightbar stays blue |
| 14–16 s | Camera preset dropdown opened ("Front view" selected) |
| 16–18 s | **Face buttons clicked** (○, then △), with a press-down animation |
| 19.9–21.2 s | **Left stick dragged**: the stick tilts following the mouse, then springs back |
| 20–27 s | Black colour, front view, more hovering/clicking |
| 27–28 s | Dropdown → Side view (animated camera move) |
| 28–41 s | Back, top and bottom views. **Extreme close-up zooms** on the R1/R2 triggers, the back label and grip texture. The model holds up at macro distance |
| 41–48 s | Side views, bottom view (3.5 mm jack, extension port). Switch to white |
| 48–58 s | Right/left trigger presets (camera flies to a close-up of L1/L2 and R1/R2 with printed labels), side view |
| 58–72 s | Orbit back around to the front, white, idle |

## 3. Layout and UI (very minimal)
```
┌──────────────────────────────────────────────────────────────────────┐
│ [PS logo] │ DualSense™                       (⟳auto) (↺reset) (⛶full) │
│           │ Wireless Controller                                       │
│                                                                      │
│                     [ 3D controller, centred,                        │
│                       floating, soft contact shadow ]                │
│                                                                      │
│ ✋ Drag to rotate        ◯ ● ● ● ● ●            [⬡ Free view  ⌃]      │
│ 🖱 Scroll to zoom        Glacier White                                │
└──────────────────────────────────────────────────────────────────────┘
```
- **Top-left:** brand mark + a thin vertical divider + the title "DualSense™" (bold) with the subtitle "Wireless Controller" (grey, smaller).
- **Top-right:** 3 circular icon buttons (white, soft shadow): auto-rotate toggle, reset view, fullscreen.
- **Bottom-left:** two interaction hints with icons ("Drag to rotate", "Scroll to zoom"), small grey text.
- **Bottom-centre:** 6 colour swatch circles. The selected one gets a blue ring. The **colour name** appears under them (e.g. "Glacier White"), with a tooltip on hover.
- **Bottom-right:** pill button "⬡ Free view ⌃" that opens a rounded white dropdown: **Studio view, Front view (✓ blue when active), Back view, Top view, Bottom view, Side view, Right trigger, Left trigger**.
- **Typography:** clean geometric sans-serif (looks like **DM Sans / Inter**-style), dark text, medium weight on labels.
- **Generous empty space.** There are no panels, no data and no borders. The model is the only hero.

## 4. Visual style
| Aspect | Observation |
|---|---|
| Background | Very light cool grey with a **subtle radial gradient**: sampled `#DFE3E9` (top-left), `#E4E8EE` (top centre), `#E2E6EC` (right), `#EBECF1` (bottom, lighter) |
| Lighting | Soft, diffuse studio lighting (HDRI-like), gentle highlights on the glossy face buttons, no harsh shadows |
| Shadow | Soft blurred **contact shadow ellipse** below the floating controller (`#DFE0E5`-ish, slightly darker than the floor) |
| Materials | Matte shell with a subtle sheen. Glossy, slightly translucent-looking face buttons with engraved symbols. Matte rubber sticks with a fine texture. Emissive blue lightbar. A small white LED dot under the touchpad |
| Detail level | High: back label text and regulatory marks, embossed SONY, USB-C port, 3.5 mm jack, extension port contacts, L1/L2/R1/R2 printed on the triggers, speaker holes, mute button icon, Create/Options icons |
| Colourways | Glacier White, Midnight Black, Cosmic Red, a blue (likely Starlight Blue), Galactic Purple, Nova Pink: the official colour names |

## 5. Interaction and animation timing (measured)
| Interaction | Measurement |
|---|---|
| **Face button press (mouse click)** | The button **translates inward** (the visible side wall shrinks). Down + up takes **~4–6 frames ≈ 70–100 ms** (frames ~1006–1012 at 57.5 fps). The motion is subtle (roughly 1 mm scale), with **no colour or glow highlight**. Realism comes from the motion only |
| Hover feedback | The cursor changes to an open hand over interactive parts, and a grab hand while pressing |
| **Stick drag** | The stick **tilts** toward the drag direction in real time (19.9–21.2 s) and returns to centre on release (looks like a smooth spring, no overshoot visible) |
| Colour change | Instant material swap (1 frame), no transition |
| Camera presets | Animated camera fly-to with ease-in-out. Big full-frame motion over ~0.3–0.6 s (motion spikes in the timeline, e.g. 28.2 s, 30.2 s, 40.9 s) |
| Orbit / zoom | Mouse drag orbit with damping (motion trails off smoothly), scroll zoom down to macro distance |
| Idle | Model static when untouched (an auto-rotate toggle exists, top-right) |

## 6. What we keep
- The **minimal composition**: the model as sole hero, light gradient background, contact shadow, tiny corner UI.
- **Camera presets** (front/back/top/bottom/side/left trigger/right trigger/studio) with smooth fly-to animations, plus free orbit/zoom, auto-rotate, reset and fullscreen buttons.
- **Subtle physical press motion** (~70–100 ms, no cartoon glow) and **stick tilt with spring return**.
- Colourway swatches with official names (only for **personal use**. For a public release, avoid Sony logos/names, see §20.4 in PROJECT_NOTES).
- The typography style and rounded white pill/dropdown controls.

## 7. What we do better (owner's goal: "our model must be better")
| Area | Inspiration | Ours |
|---|---|---|
| Input source | Mouse clicks only (a viewer/configurator) | **Live input from the real controller** over USB **and** BT (§22), every input animated |
| Analog | Binary button press | **Analog triggers** (rotation follows 0–255), stick tilt from real axes, **touchpad finger dots**, live **lightbar colour**, player/mute LEDs, optional **gyro-driven orientation** |
| Materials | High quality, but the grips look smooth | **Macro-photo-based textures** from the owner's controller: the **△○✕□ micro-pattern on the back grips**, real stick rubber texture, touchpad finish, panel seams (§24.3) |
| Purpose | Showcase | **Diagnostics**: health-mode colouring, drift rings, phantom-input replay, guided tests in 3D (§20.2) |
| Press feedback | Motion only | Motion by default, plus an **optional subtle highlight** for test mode (so testers can see which input registered). A user setting |
| Theme | Light only | Light (matching this look) **plus dark mode** |
| Colourways | 6 presets | Presets plus **the owner's actual colourway** chosen in onboarding (§23) |

## 8. Still to analyse (next agent)
- Measure **press depth** more precisely (pixel displacement at known zoom), and **stick max tilt angle**.
- Measure the **camera fly-to duration and easing** curve frame by frame, e.g. around 27.7–28.3 s and 30.0–30.7 s (use `region.py` / `strip.py`).
- Check whether **triggers animate** when clicked, and whether **D-pad/shoulder/touchpad** react (watch 16–27 s and 48–58 s more closely).
- Note **zoom limits** (min/max distance) and the orbit damping feel.
- Identify the font precisely (crop the title at full resolution).
- Check whether it's built with three.js / React Three Fiber (if the creator's tweet thread or site mentions it). If a public demo URL exists, inspect it in a browser for its tech stack, model detail and polycount (reference only, don't copy assets).
