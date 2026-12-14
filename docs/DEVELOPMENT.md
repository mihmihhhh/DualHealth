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

### Releasing

1. Raise `__version__` in `src/dualsense_health/__init__.py`.
2. Tag and push: `git tag v0.2.0 && git push origin v0.2.0`.
3. CI builds and smoke-tests the installer, then publishes a GitHub Release with:
   - `DualHealth-<version>-setup.exe`;
   - `DualHealth-setup.exe`, the same file under a fixed name: the README's download button always points to it;
   - `SHA256.txt`.

### README pictures

```sh
uv run python tools/readme_shots.py       # docs/assets/screens/*.png and docs/assets/icon.png
```

It opens a real window on the simulated controller for about half a minute, because the 3D view only shows up in a
real screen capture. Re-run it after UI changes.

```sh
uv run python tools/social_preview.py     # docs/assets/social-preview.png: the card GitHub shows when the link is shared
```

Upload it in the repo's Settings ▸ General ▸ Social preview (GitHub reads it from there, not from a file).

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
| `src/dualsense_health/ui/` | The app's window and pages (PySide6); `ui/view3d/` is the 3D view |
| `packaging/windows/` | PyInstaller spec and the Inno Setup installer |
| `docs/PROJECT_NOTES.md` | Every idea, finding and measurement, numbered |
| `docs/LIMITATIONS.md` | What's limited, untested or impossible |
