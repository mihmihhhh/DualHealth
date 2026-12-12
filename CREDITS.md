# Credits and licences

| Component | Licence | Use |
|---|---|---|
| [PySide6 / Qt 6](https://www.qt.io/qt-for-python) | LGPL-3.0 | UI (dynamically linked) |
| [hidapi (Python bindings)](https://github.com/trezor/cython-hidapi) | BSD / GPL-3 / original hidapi licence (choose) | HID transport |
| [dualshock-tools](https://github.com/dualshock-tools/dualshock-tools.github.io) (c) 2024 the_al | MIT | Stick calibration protocol (`protocol/calibration.py`) |
| [Nielk1 TriggerEffectGenerator](https://gist.github.com/Nielk1/6d54cc2c00d2201ccb8c2720ad7538db) (c) 2021-2022 John "Nielk1" Klein | MIT | Trigger effect encodings (`protocol/trigger_effects.py`) |
| Linux `hid-playstation.c` (Sony) | GPL-2.0 | Protocol reference only (no code copied) |
| [three.js](https://threejs.org) r170 (c) 2010-2024 three.js authors | MIT | 3D viewer, vendored verbatim in `ui/view3d/web/vendor/three/` (licence file alongside) |

Reference media in `reference/` (inspiration video, online photos) is third-party, used only as private
design reference, gitignored and never redistributed. Sources are listed in `reference/photos/online/SOURCES.csv`.

## DualSense outline icon
`src/dualsense_health/ui/assets/brand/dualsense.svg`: "dualsense" icon from **SVG Repo** (www.svgrepo.com), supplied
by the owner (2026-12-12). SVG Repo lists a licence per icon (most are CC0, MIT or CC BY): **confirm and record the
exact licence and author before any public release.** Only the colour is changed at runtime (tinted to the theme).
DualSense and PlayStation are trademarks of Sony Interactive Entertainment; this app is not affiliated with Sony.
