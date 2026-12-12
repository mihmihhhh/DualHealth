"""Live 3D DualSense (phase 2): three.js in a QWebEngineView, driven by the model's extras.motion contract.

Modules
  state.py   ControllerState/OutputState -> compact payload (pure Python, no Qt; tested in tests/test_view3d_state.py)
  widget.py  DualSenseView3D (QWebEngineView + QWebChannel + the dsh3d:// scheme that serves web/ and the GLB)
  demo.py    standalone demo with a simulated input loop; --shots / --bench for screenshots and CPU/GPU numbers
             (demo_lights.py: --lights-shots / --lights-record, the lights + studio-light evidence)
  web/       viewer.html, js/{main,rig,lights,stage,studio,camera,triggers,credit,colourway,ink,glass}.js,
             colourways/*.json (presets), vendor/three (r170, MIT)

This package import stays light (no QtWebEngine), so `view3d.state` is cheap to use anywhere. Import
`view3d.widget` at module level of the page that shows the 3D view: that registers the dsh3d:// scheme before the
QApplication exists, which is what Qt asks for (Qt 6.12 also accepts it later, before the first web view).

Integration points for phase 3 (NOT wired yet; pages/ belong to the app session):
  1. ui/pages/dashboard.py: replace `self.orbit = OrbitView()` with a DualSenseView3D when `widget.available()` is
     true; keep the OrbitView as the fallback and swap back on `view.failed` (WebGL missing, model load error,
     renderer crash). DSH_NO_3D=1 forces the fallback.
  2. Feed it from the existing hub signal: in DashboardPage.on_state:
         view.update_from(s, hub.output, hub.info.calibration if hub.info else None)
     (`update_from` dedups: unchanged frames send nothing.) On hub.disconnected: view.set_live(False).
  3. Theme: MainWindow.toggle_theme -> view.set_theme(mode). Settings' reduced motion -> view.set_reduced_motion(on).
  4. The view is transparent; put it inside the page as today (the AmbientStage behind shows through).
     Pause/resume is automatic (hideEvent/showEvent + minimised window).
  5. Camera presets: view.set_preset(name) for a "Free view ⌃" pill menu (names in widget.PRESETS).
  6. Buttons page test mode: view.set_highlight(0.6) for the subtle "what registered" tint; default 0.
  7. Adaptive triggers: nothing to wire. The payload carries the readback (l2_zone/status/effect) and the effect
     blocks the app sent (OutputState.left_trigger/right_trigger, decoded as l2_fx/r2_fx); the view draws a quiet
     resistance band only while an effect is active. view.set_mechanism(True) reveals the motor arms (x-ray).
  8. Credit: the viewer shows the CC-BY credit itself (a small "i" in the bottom-right corner, links open in the
     system browser). An About page can reuse MODEL_CREDIT / MODEL_CREDIT_SHORT / MODEL_CREDIT_LINKS below; once it
     does, view.set_credit("hidden") is allowed, but keep it visible wherever the model is shown without an About.
  9. Colourways (PROJECT_NOTES §32.5, §32.8): view.set_colourway(name) for "white" (the default, = the shipped model)
     and the official ones (midnight_black, cosmic_red, starlight_blue, galactic_purple, nova_pink, sterling_silver,
     volcanic_red, cobalt_blue, anniversary_30th), or a preset dict; widget.colourways() lists them in release order.
     A Settings "Controller colour" picker: list colourways(), label = each JSON's "label", switch live (eased
     0.25 s, no hitch). New presets: add a target in tools/build_colourways.py and rerun it.
  10. Performance: nothing to wire. Render on demand (0 fps at rest), 60 fps while anything moves, "settle AA"
     (motion frames single-sampled, the still frame 4x MSAA). Keep the GUI thread free: QtWebEngine presents its
     frames there, so a page that blocks it for >16 ms drops viewer frames (§32.5). Measured: the AmbientStage
     animating behind the view costs 10-14 fps (45-50 instead of 59.6); keep it still while the 3D view is shown
     (ambient.set_reduced_motion(True) gave 59 fps).
  11. Studio light (PROJECT_NOTES §32.9): a movable key light for reflections / presentation. Presets "studio" (the
     default), "dramatic", "soft", "top": view.set_studio_light(preset=...) or explicit values
     view.set_studio_light(azimuth=deg, elevation=deg, intensity=0..2, warmth=-1..1) (eases ~0.3 s). The user can
     move it on the view itself with Option/Alt + drag (Option + double-click = back to the preset). To keep the
     user's choice: connect view.studioLightChanged (dict: preset/azimuth/elevation/intensity/warmth + "source"
     "api"/"drag"), save the dict, and restore with view.set_studio_light(**saved) (drop "source"); or read
     view.studio_light(). state.studio_light_settings() validates a saved dict. Costs nothing at rest.
"""

# The CC BY 4.0 attribution of the base model, verbatim from ui/assets/model/CREDITS.md (tests check they match).
MODEL_CREDIT = (
    'This work is based on "Playstation 5 Dualsense" '
    "(https://sketchfab.com/3d-models/playstation-5-dualsense-878c1f882808477ab81c2fe86d5a3936) by AHarmlessPotato "
    "(https://sketchfab.com/AHarmlessPotato) licensed under CC-BY-4.0 (http://creativecommons.org/licenses/by/4.0/)"
)
MODEL_CREDIT_MODIFIED = "Modified: split into moving parts, rigged pivots, new materials, emissive lights, back label."
# The short in-app line (the viewer's corner label)
MODEL_CREDIT_SHORT = '3D model: "Playstation 5 Dualsense" by AHarmlessPotato, CC BY 4.0'
MODEL_CREDIT_LINKS = {
    "model": "https://sketchfab.com/3d-models/playstation-5-dualsense-878c1f882808477ab81c2fe86d5a3936",
    "author": "https://sketchfab.com/AHarmlessPotato",
    "license": "http://creativecommons.org/licenses/by/4.0/",
}

__all__ = ["MODEL_CREDIT", "MODEL_CREDIT_LINKS", "MODEL_CREDIT_MODIFIED", "MODEL_CREDIT_SHORT"]
