# DualHealth Lite

**What it is.** The same app, without the 3D controller: every feature stays (the tests, calibration, History, Known
issues, light cues, Compatibility on Windows, the 12 languages, background tracking) and the Overview page goes, since it
was only the stage for the 3D model. It is one codebase and one branch with two build flavours, not a fork: nothing is
copied. For people who want the features and not the aesthetics, and for a much smaller, lighter app.

## How the edition is decided (one place)

`src/dualsense_health/edition.py`. `lite()` is the one question the app asks.

- A packaged build carries `dualsense_health/edition.txt` (`lite` or `full`), written by the PyInstaller spec
  (`packaging/bundle_data.py: edition_marker`). A frozen app ignores the environment: a build is what it was built as.
- From source (development, tests) `DSH_EDITION=lite` selects Lite, e.g. `DSH_EDITION=lite uv run python -m dualsense_health --simulate offset`.

What the Lite edition changes in the app (everything else is shared):

| | Full | Lite |
|---|---|---|
| First page | Overview (3D controller, chips, Checkup / Internals only) | **Sticks** (the most used test, calm and useful at once) |
| Page list | Overview, Sticks, Buttons, Triggers, Haptics, Sound & light, Touch & motion, History, [Compatibility], Help, Settings | Sticks, Buttons, Triggers, Haptics, Sound & light, Touch & motion, **Checkup**, History, [Compatibility], Help, Settings |
| Ctrl+1 … Ctrl+9 | Overview … Help | Sticks … Help (Ctrl+, Settings, as before) |
| L1 / R1 | cycles the sections from Overview | cycles the sections from Sticks (Checkup is one of them) |
| Status chips, Checkup, Internals only | on the Overview | the **Checkup** page (same code, no 3D hero above) |
| Light bar colour | Overview's menu and Sound & light | Sound & light (the row) |
| Player lights, mute light | Overview's light-bar menu | Sound & light ▸ **Lights** ▸ Player lights / Mute light (both editions have it there now) |
| Tilt, camera presets, lighting presets, light handle, credit "i", colour swatches | the 3D view | gone (purely 3D) |
| Settings ▸ High-detail textures | yes | no row |
| Intro | titles, then the controller arrives, then the UI blooms | same titles and waves; the UI blooms in straight after them (no 3D page to wait for) |
| Name | DualHealth | **DualHealth Lite**: window title, a small "LITE" after the wordmark, About ("About DualHealth Lite", an Edition row), welcome, Help answers |
| Imports | | never `ui/widgets/hero3d.py`, `ui/view3d/widget.py` or QtWebEngine (`ui/lite_hero.py` stands in for the hero) |

## What each build ships

The lists are in `packaging/bundle_data.py` and tested in `tests/test_lite_edition.py`.

- Left out of Lite: QtWebEngine*, QtWebChannel, QtQuick*, QtQml, QtOpenGL*, QtPdf*, QtPositioning (PySide6 modules the app
  never imports), `ui/view3d/web/`, `ui/assets/model/` (the 3D model), and the two Python modules that need them.
- Lite keeps: fonts, catalogs, icons, `native/` (libopus, ViGEm client on Windows), the licence texts.

## Building

- **Mac:** `tools/macos/build.sh --lite` → `dist/DualHealth Lite.app`, `dist/DualHealth-Lite-<version>-mac-arm64.dmg`,
  `dist/DualHealth-Lite-mac.dmg` (the name the README links to), `dist/SHA256-mac-lite.txt`. Bundle id
  `app.dualhealth.DualHealthLite`. The build runs the app's own `--smoke-test` on the built bundle. Signing and notarising
  are the same as the full app (`docs/RELEASE_MAC.md`): set `DSH_SIGN_IDENTITY` and notarise the Lite `.dmg` too.
- **Windows:** `powershell -ExecutionPolicy Bypass -File tools\windows\build.ps1 -Lite` → `dist\DualHealthLite\DualHealthLite.exe`;
  then `iscc /DAppVersion=<v> /DLite=1 packaging\windows\DualHealth.iss` → `dist\DualHealth-Lite-<v>-setup.exe`.
  Own exe name, folder (`%LOCALAPPDATA%\Programs\DualHealth Lite`), Start-menu entry, AppId and taskbar group.
- **CI** (`.github/workflows/ci.yml`): on a version tag the `build` (Windows) and `build-mac` jobs build the full app, then
  Lite, and attach `DualHealth-Lite-setup.exe` / `DualHealth-Lite-<v>-setup.exe` / `SHA256-lite.txt` and
  `DualHealth-Lite-mac.dmg` / `DualHealth-Lite-<v>-mac-arm64.dmg` / `SHA256-mac-lite.txt` to the **same** release.
  The Lite Windows self-test step is `continue-on-error` until it has been seen on a runner.

## One edition at a time (owner, 2026-12-15)

**Only one of the two is ever installed.** Both are free, so a person picks one; and having both installed was never
tested on a real PC. On Windows the installer enforces it:

- Each setup looks for the other edition's uninstall entry (its Inno AppId). If it finds one, it asks: "*X* is
  installed on this computer. Only one of the two can be installed. Setup will uninstall *X* first…". OK, and it runs
  that uninstaller quietly, then installs. Cancel, and nothing changes.
- The quiet uninstall **keeps the history, settings and calibrations**: its "also delete?" question defaults to No.
  Both editions read the same data folder, so the new one carries on where the old one left off.
- It also stops the shared background tracker and removes the login entry, as any uninstall does. So the message says
  to switch background tracking on again in Settings.
- If the other edition is open, its uninstaller refuses (exit code 2). Setup waits up to 30 s, then says to close it
  and run setup again.
- Test: `tests/test_lite_edition.py::test_only_one_edition_is_ever_installed_on_windows` checks that the two AppIds
  point at each other.

**On the Mac** a `.app` is dragged in, so no installer can stop both being there; the app does it at launch instead
(`other_edition.py`, `ui/other_edition_sheet.py`; only a packaged Mac app, never from source, on Windows or on Linux):

- Once the app has arrived (after the intro, the welcome and the registration, never over another sheet) it looks for the
  OTHER edition's `.app` in `/Applications` and `~/Applications` by **bundle id** (`app.dualhealth.DualHealth` /
  `app.dualhealth.DualHealthLite`, read from `Contents/Info.plist`), not by name.
- If found, a sheet says: "*X* is also on this Mac. Only one of the two should be installed. Move *X* to the Bin? Your
  history, settings and calibrations are kept: both use them." Buttons: **Move to the Bin** and **Not now** (the safe
  default: Esc, ○ and Enter all choose it). "Not now" remembers nothing: it asks again at the next launch.
- If the other app is open (NSRunningApplication, by bundle id), the sheet says to quit it first and moves nothing; quit it
  and press the button again.
- On yes, in this order: the shared tracker is stopped **only if the other edition's program started it**; the
  `com.dualsensehealth.tracker` LaunchAgent is removed **only if it points at the other app** (one that points at this
  app stays); then the `.app` goes to the Bin with `NSWorkspace.recycleURLs` (never `rm`, so it can be put back). Last, the
  sheet says to switch background tracking on again in Settings if it was on, as the Windows setup does.
- The history, settings, calibrations and logs (the shared data folder) are never touched.
- Tests: `tests/test_other_edition.py` (mocks only: nothing real is moved, no real LaunchAgent or tracker is touched).

### If both are present anyway (a Mac, or a copied folder): what is shared

The code below was written when both were allowed, and stays as a safety net.

- **Shared:** the data folder (history, settings, calibrations, logs), the background tracker, the start-at-login entry
  (`com.dualsensehealth.tracker` LaunchAgent / the `DualSenseHealthTracker` Run value) and the one-window lock. The tracker is
  the same `--tracker` role of whichever program started it.
- **Tracking never runs twice:** the tracker's pid file is in the shared data folder and `control.running_pid()` recognises a
  tracker by its command line (`--tracker`), whichever edition's program it is; a second one steps aside
  (`tracker.claim_single_instance`) and an app that finds one running does not start another. If both are open at once the
  second launch brings the first window forward (`single_instance`), because only one window may hold the controller.
- **The login entry is one:** whichever edition switched tracking on owns it. `autostart.repair()` (run at every launch) leaves
  an entry that points at the *other* edition's program while that program still exists; it only rewrites a stale one
  (the program moved, or was uninstalled). So the two never rewrite it back and forth.
- **Different:** app name, bundle id (`app.dualhealth.DualHealthLite`) / Inno AppId, install folder, Start-menu entry, exe
  name (Windows `DualHealthLite.exe`), taskbar group (`DualHealth.Lite.App`).
- **Uninstalling one** stops the (shared) tracker and removes the login entry, so tracking is off until it is switched on in
  the one that remains (its Settings switch then shows Off, truthfully).

## Windows: what CI and the PC must check

1. CI builds `build.ps1 -Lite` and `iscc /DLite=1` without error; the artefact list has `DualHealth-Lite-setup.exe`.
2. The Lite folder has **no** `Qt6WebEngineCore*`, no `_internal\dualsense_health\ui\assets\model`, no `ui\view3d\web`
   (CI checks these). Size of the installer and of the installed folder: write them next to the Mac numbers below.
3. `DualHealthLite.exe --smoke-test` (needs `DSH_DATA_DIR` set to a throwaway folder; the windowed exe prints one JSON line:
   redirect stdout) prints `"ok": true`, `"edition": "lite"`, `"no_overview": true`, `"no_web_engine": true`.
4. Install the full app, then Lite: setup asks, removes the full app (history kept), installs Lite. Start menu and Settings ▸ Apps
   show only Lite; Lite opens on the same history. Then the other way round.
5. Switch background tracking on in the full app, then install Lite over it. The full app's tracker is stopped and its
   `DualSenseHealthTracker` Run value removed. Lite's Settings shows tracking Off; switching it on gives one
   `DualHealthLite.exe --tracker` and a Run value pointing at Lite.
6. Compatibility (the translator) works in Lite: Xbox and PS4 mode, HidHide row, the notice; it is the same code.
7. With the other edition open, run the setup: after about 30 s it says to close it, and nothing is changed. Close it,
   run setup again: it goes through.
8. SmartScreen: the Lite installer is not signed either (same first-run text as the full one).

## Measured on the Mac (macOS 27, Apple silicon, 2026-12-15)

| | Full | Lite |
|---|---|---|
| `.app` | 384 MB | 105 MB |
| `.dmg` | 115 MB | 32 MB |
| Memory of the running app (simulator, window open, 25 s) | 943 MB in 3 processes (501 MB the Python one; from source) | **221 MB**, one process (from the mounted `.dmg`) |

The Lite figure is not the hoped-for ~110 MB: about 60 MB is Python plus Qt themselves, about 55 MB is the wave background
(`ambient.py` keeps its ribbon as cached tiles at the window size), the rest is the app's pages, fonts and the sound
engine. Trimming the tile cache would be the next saving, but it is the part the owner asked to keep.

## Measured on Windows (Windows 10 Pro 19045, x64, 2026-12-15; PROJECT_NOTES §102)

| | Full | Lite |
|---|---|---|
| Built folder (`dist\DualHealth` / `dist\DualHealthLite`) | 625 MB | 164 MB |
| Memory of the running app (simulator, window open, 25 s, private memory) | 581 MB in 2 processes | **92 MB**, one process |
| `--smoke-test` | ok, 3D, starts on Overview | ok, lite, no Overview, no web engine, starts on Sticks |

Windows checks 1–3 above pass locally (build, contents, self-test). Checks 4, 5, 7 and 8 need both installers on the
PC: after the first CI build.

