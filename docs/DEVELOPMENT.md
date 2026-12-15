# Developing DualHealth

Everything for running DualHealth from source, testing it and building it. If you just want to use the app, the
[README](../README.md) has the download.

## Run from source (Windows and macOS)

You need [uv](https://docs.astral.sh/uv/). It installs the right Python by itself.

```sh
uv sync                                   # once: everything the app needs
uv run python -m dualsense_health         # the app
uv run python -m dualsense_health --simulate offset   # no controller? a simulated one
```

Simulated controllers: `healthy`, `offset`, `drift`, `chatter`, `phantom`, `weak-range`, `dead-motor`, `dead-rumble`,
`disconnect`, or `replay:recordings/<name>.dsr` for a recorded session.

On Windows, `tools\windows\setup.ps1` installs uv and the project in one go for a new PC.

## Tests and lint

```sh
uv run ruff check src tests               # lint (line length 120)
uv run pytest -q                          # the full suite, including end-to-end UI tests on the simulator
```

- The full suite is long: run big sets in a few parallel groups rather than one process.
- Tests and tools never touch your real data folder (they use a scratch `DSH_DATA_DIR`) and never make a sound.
- CI runs lint and the fast tests on every push (Windows 10 and 11 generations, and macOS). The full suite and the
  installer build run on demand: Actions ▸ CI ▸ Run workflow.

## Build the Windows app and installer

```powershell
powershell -ExecutionPolicy Bypass -File tools\windows\build.ps1     # dist\DualHealth\DualHealth.exe
iscc /DAppVersion=0.1.0 packaging\windows\DualHealth.iss            # dist\DualHealth-0.1.0-setup.exe (Inno Setup 6)
```

## Build the Mac app and .dmg

```bash
brew install opus                 # libopus for the speaker over Bluetooth (or DSH_LIBOPUS=/path/libopus.0.dylib)
tools/macos/build.sh              # dist/DualHealth.app + dist/DualHealth-<version>-mac-arm64.dmg (about 1.5 minutes)
```

The build is Apple silicon only, signed ad-hoc (not notarised), and checks itself before the .dmg is made
(`DualHealth --smoke-test`: window, 3D controller, pages, a language, quit, on the simulator with a throwaway data
folder). Notarising needs the owner's Apple Developer account: **[RELEASE_MAC.md](RELEASE_MAC.md)** has the exact steps,
what the person sees without it, and the start-at-login entry inside the app. DualHealth Lite (no 3D view) is the same
spec with `DSH_BUNDLE=lite`: `tools/macos/build.sh --lite`, and `tools/windows/build.ps1 -Lite` on Windows. Only one
edition is meant to be installed at a time (`docs/RELEASE_LITE.md`).

### Releasing

1. Raise `__version__` in `src/dualsense_health/__init__.py`.
2. Tag and push: `git tag v0.2.0 && git push origin v0.2.0`.
3. CI builds and smoke-tests the installer (job `build`) and the Mac .dmg (job `build-mac`), then publishes one GitHub
   Release with:
   - `DualHealth-<version>-setup.exe`;
   - `DualHealth-setup.exe`, the same file under a fixed name: the README's download button always points to it;
   - `DualHealth-<version>-mac-arm64.dmg` and `DualHealth-mac.dmg` (fixed name, the Mac button);
   - the same for Lite: `DualHealth-Lite-setup.exe` and `DualHealth-Lite-mac.dmg` (and their versioned files);
   - `SHA256.txt`, `SHA256-lite.txt`, `SHA256-mac.txt` and `SHA256-mac-lite.txt`.

### In-app guide pictures

```sh
uv run python tools/guide_shots.py        # both editions, both themes: ui/assets/guide/<edition>/<theme>/*.webp + spec.json
uv run python tools/guide_preview.py OUT  # the guide sheet itself, for review (--theme, --lang ar, --windows)
```

The pictures are the real pages (simulator, offscreen, 1280 x 820, saved ~960 px wide, 0.6 MB in all). The circles,
arrows and numbers are not in them: the guide draws them at run time from `spec.json`, which the tool writes by asking
the real widgets where they are. Only the full app's Overview is a short screen grab (the 3D view is a native surface).
Re-run the tool after a UI change a topic shows; `tests/test_guide.py` checks the files, the spec and that every mark is
on its picture. Topics and their words: `ui/guide/topics.py`. Compatibility's picture is made on Windows-like layout
on a Mac and is best re-shot on Windows.

### README pictures

```sh
uv run python tools/readme_shots.py       # docs/assets/screens/*.png and docs/assets/icon.png
```

It opens a real window on the simulated controller for about half a minute, because the 3D view only shows up in a
real screen capture. The History picture uses a calm sample history (`tools/seed_history.py --calm`). The Compatibility
page is Windows only: on a Mac the tool adds it to the page list just for its picture. Re-run it after UI changes.

```sh
uv run python tools/social_preview.py     # docs/assets/social-preview.png: the card GitHub shows when the link is shared
```

Upload it in the repo's Settings ▸ General ▸ Social preview (GitHub reads it from there, not from a file).

### Languages and other tools

The app is in English and 11 more languages (`src/dualsense_health/i18n/catalogs/<code>.json`). Every visible string goes
through `tr()`.

```sh
uv run python tools/i18n_extract.py [--todo de]      # coverage per language; the keys a language still lacks
uv run python tools/i18n_audit.py --lang de          # does every language fit every screen? (--lang pseudo: untranslated text)
uv run python tools/i18n_unwrapped.py                # strings that never go through tr()
uv run python tools/collect_licenses.py              # every licence the packaged app must carry (THIRD_PARTY_NOTICES.md)
uv run python tools/make_app_icon.py                 # the Windows .ico and the Mac .icns, from the app's own outline
uv run python tools/seed_history.py PATH --fresh     # 30 days of sample history (--calm for the README pictures)
DSH_EDITION=lite uv run python tools/lite_shots.py   # screenshots of DualHealth Lite
```

## Hardware tools

```sh
uv run python tools/platform_check.py              # first run on a new computer: what works here
uv run python tools/probe.py                       # quick console probe
uv run python tools/check_internals.py [runs]      # internal health check on the real controller
uv run python tools/checkup_live.py --hands-off    # the Checkup's hands-off part on the real controller
uv run python tools/ps4_translator_check.py [--live [--xbox] --wait]   # both translators, as a game sees them
uv run python tools/walkthrough.py [out] [scene]   # film every animation as contact sheets (simulator)
uv run python tools/background_bench.py [--tracker]  # CPU in front / behind / minimised, and the tracker alone
uv run python tools/size_sweep.py                  # every page at every window size, checked for overlaps
uv run python tools/record_session.py my-session 30   # record a real session…
uv run python -m dualsense_health --simulate replay:recordings/my-session.dsr   # …and replay it
uv run python tools/rest_watch.py                  # watch the sticks at rest over time (drift returning?)
uv run python tools/centre_return.py               # flick-and-let-go spring test
uv run python tools/transport_compare.py           # USB vs Bluetooth side by side
uv run python tools/two_controller_watch.py 15     # hands-off watch of two controllers (one USB, one BT), read-only
uv run python tools/raw_axis_probe.py              # is a stick axis's sensor dead or just mis-calibrated? (USB)
uv run python tools/bt_speaker_demo.py             # speaker over Bluetooth (experimental; restores light + speaker)
```

## Where things are

| | |
|---|---|
| `src/dualsense_health/protocol/` | The DualSense's reports: input, output, feature |
| `src/dualsense_health/diagnostics/`, `health/` | The checks, and what the history means |
| `src/dualsense_health/monitor/`, `storage/` | Background tracking, settings, the history database |
| `src/dualsense_health/translator/` | The controller translator: Xbox (`xusb.py`), PS4 (`ds4.py`), HidHide |
| `src/dualsense_health/ui/` | The app's window and pages (PySide6); `ui/view3d/` is the 3D view, `ui/guide/` the in-app guide |
| `src/dualsense_health/i18n/` | `tr()` and the 11 language catalogs (English is the source text) |
| `src/dualsense_health/edition.py` | Full app or Lite (no 3D view, no Overview page): one place decides |
| `src/dualsense_health/lights/`, `haptics/`, `sound/` | Light bar and light cues, HD haptics, speaker and microphone |
| `packaging/windows/` | PyInstaller spec and the Inno Setup installer |
| `packaging/macos/` | PyInstaller spec (DualHealth.app), `.icns`, entitlements; `packaging/bundle_data.py` is the file list both specs share |
| `docs/PROJECT_NOTES.md` | Every idea, finding and measurement, numbered |
| `docs/LIMITATIONS.md` | What's limited, untested or impossible |
