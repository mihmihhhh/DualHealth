"""3D-view demo, benchmark and evidence tools (moved out of dualsense_health.ui.view3d, §32.19).

  demo.py                 standalone demo + --bench / --stress / --soak and the screenshot/recording helpers
  demo_lights.py          --lights-shots / --lights-record (studio light + lightbar evidence)
  demo_light_profiles.py  --light-profiles-shots / --light-profiles-record (lights/profiles.py evidence)

Run:  uv run python -m dualsense_health_dev.view3d.demo [--bench | --stress | --soak ...]
The app never imports this package.
"""
