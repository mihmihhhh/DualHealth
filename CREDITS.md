# Credits and licences

| Component | Licence | Use |
|---|---|---|
| [PySide6 / Qt 6](https://www.qt.io/qt-for-python) | LGPL-3.0 | UI (dynamically linked) |
| [hidapi (Python bindings)](https://github.com/trezor/cython-hidapi) | BSD / GPL-3 / original hidapi licence (choose) | HID transport |
| [dualshock-tools](https://github.com/dualshock-tools/dualshock-tools.github.io) (c) 2024 the_al | MIT | Stick calibration protocol (`protocol/calibration.py`) |
| [Nielk1 TriggerEffectGenerator](https://gist.github.com/Nielk1/6d54cc2c00d2201ccb8c2720ad7538db) (c) 2021-2022 John "Nielk1" Klein | MIT | Trigger effect encodings (`protocol/trigger_effects.py`) |
| Linux `hid-playstation.c` (Sony) | GPL-2.0 | Protocol reference only (no code copied) |
| [NumPy](https://numpy.org) | BSD-3-Clause | Signal processing, waveforms |
| [sounddevice](https://python-sounddevice.readthedocs.io) / PortAudio | MIT | Controller audio over USB (speaker, mic, HD haptics) |
| [psutil](https://github.com/giampaolo/psutil) | BSD-3-Clause | Tracker lease (process identity) |
| [pefile](https://github.com/erocarrera/pefile) | MIT | Game check: reading Windows game files |
| [PySDL2](https://github.com/py-sdl/py-sdl2) + SDL2 (pysdl2-dll) | Public domain (CC0) / zlib | "Will games see it?" check (what SDL-based games see) |
| [PyObjC](https://github.com/ronaldoussoren/pyobjc) | MIT | macOS: GameController check, latency-critical activity |
| [libopus](https://opus-codec.org) 1.6.1 (c) Xiph.Org, Skype Limited, Octasic and others | BSD-3-Clause | Speaker over Bluetooth (experimental). macOS/Linux: the system library. **Windows: `native/libopus-0.dll` shipped with the app**, unmodified, from MSYS2 `mingw-w64-x86_64-opus` 1.6.1-2 (package SHA256 `fae981c518ed1ff2c5264eb5a0d590ec1d2ebb222defb2253ca85b2154fd8c04`, DLL SHA256 `e602e0f79080e988df0ab1c9ce2ec9c11325c3d808fbae3230ad1cfd4942acc4`); licence text in `native/LICENSE-opus.txt` |
| [ViGEmClient](https://github.com/nefarius/ViGEmClient) (c) Nefarius Software Solutions, via [vgamepad](https://github.com/yannbouteiller/vgamepad) (c) Yann Bouteiller | MIT | Xbox translator: `native/ViGEmClient.dll`, unmodified (SHA256 `2bf0cb1d809039573c922737d298a1653d4dbc61408060ff45a9bcfde82e97d2`). The ViGEmBus driver itself is not shipped or installed. |
| Hind, IBM Plex Sans / Mono (bundled fonts) | SIL OFL 1.1 | UI typefaces (licence files alongside the fonts) |
| [three.js](https://threejs.org) r170 (c) 2010-2024 three.js authors | MIT | 3D viewer, vendored verbatim in `ui/view3d/web/vendor/three/` (licence file alongside) |

Reference media in `reference/` (inspiration video, online photos) is third-party, used only as private
design reference, gitignored and never redistributed. Sources are listed in `reference/photos/online/SOURCES.csv`.

## DualSense outline icon
`src/dualsense_health/ui/assets/brand/dualsense.svg`: "dualsense" icon from **SVG Repo** (www.svgrepo.com), supplied
by the owner (2026-12-12). SVG Repo lists a licence per icon (most are CC0, MIT or CC BY): **confirm and record the
exact licence and author before any public release.** Only the colour is changed at runtime (tinted to the theme).
DualSense and PlayStation are trademarks of Sony Interactive Entertainment; this app is not affiliated with Sony.
