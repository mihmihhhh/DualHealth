# Third-party notices

DualHealth is MIT-licensed (see `LICENSE`). It is built on the open-source parts below, each under its own licence.
Who they are and what each is used for: `CREDITS.md`. The packaged app carries all of these texts in its `licenses`
folder (collected by `tools/collect_licenses.py` at build time).

## Qt for Python (PySide6, shiboken6) and Qt 6: LGPL-3.0

DualHealth uses Qt under the GNU Lesser General Public License v3 (`licenses/LGPL-3.0.txt`, which builds on
`licenses/GPL-3.0.txt`). Qt is not modified. It is linked dynamically: the Qt libraries are separate files in the
app's folder, and you may replace them with your own compatible build of the same Qt version. The Qt source is at
https://code.qt.io and https://download.qt.io. Qt WebEngine includes Chromium, whose third-party licences come with
Qt WebEngine itself.

## Libraries and runtimes shipped with the packaged app

| Component | Licence | Text in the packaged app |
|---|---|---|
| hidapi (cython-hidapi + libhidapi) | BSD-3-Clause (chosen of BSD / GPL-3 / original) | `licenses/hidapi/` |
| NumPy (with its bundled parts) | BSD-3-Clause and others listed in its texts | `licenses/numpy/` |
| sounddevice + PortAudio | MIT | `licenses/sounddevice/` |
| psutil | BSD-3-Clause | `licenses/psutil/` |
| pefile | MIT | `licenses/pefile/` |
| PySDL2 | Public domain / zlib | `licenses/PySDL2/` |
| SDL2 (pysdl2-dll) | zlib (package: MPL-2.0) | `licenses/pysdl2-dll/` |
| PyObjC (macOS only) | MIT | `licenses/pyobjc-framework-Cocoa/` (one text for all PyObjC parts) |
| libopus 1.6.1 (Windows DLL and the Mac library, unmodified) | BSD-3-Clause | `dualsense_health/native/LICENSE-opus.txt` |
| ViGEmClient (Windows DLL, unmodified; Xbox and PS4 translator) | MIT | `dualsense_health/native/LICENSE-ViGEmClient.txt` |
| Hind, IBM Plex Sans / Mono | SIL OFL 1.1 | `dualsense_health/ui/assets/fonts/` |
| three.js r170 | MIT | `dualsense_health/ui/view3d/web/vendor/three/LICENSE` |
| DualSense 3D model (Sketchfab) | CC BY 4.0 | `dualsense_health/ui/assets/model/CREDITS.md` |
| Python | PSF License | `licenses/Python/` |
| PyInstaller bootloader | GPL-2.0 with a bootloader exception (allows any licence for the app) | `licenses/pyinstaller/` |

## Trademarks

DualSense and PlayStation are trademarks of Sony Interactive Entertainment. DualHealth is an independent project and
is not affiliated with, endorsed by or sponsored by Sony.

## Still to confirm before a public release

- The outline icon (also the app icon) comes from SVG Repo; record its exact licence and author (`CREDITS.md`).
- The app's name: "DualSense" in the project name is a Sony trademark (`docs/PROJECT_NOTES.md` §21); the app itself
  is called DualHealth.
