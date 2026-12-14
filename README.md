# DualHealth

A local Windows + macOS app for the PS5 DualSense controller (USB and Bluetooth): a one-minute guided **Checkup**
with a grade, an internal health check (response time, calibration memory, sensors), stick/button/trigger/haptics/
speaker/mic/light diagnostics, stick calibration (temporary or permanent, with undo and restore), a health **History**
with knock/drop, drift and phantom-input detection and report export, and optional background tracking. A live 3D
controller view is in progress. On Windows it is also a **controller translator**: games that don't know the
DualSense can see it as an Xbox controller or a PS4 controller (optional, off until switched on, needs the ViGEmBus
driver you install yourself).

**Status:** working on macOS over USB and Bluetooth (owner's CFI-ZCT1W): inputs, checks, Checkup, lights,
temporary calibration and HD haptics over Bluetooth too (saving a calibration permanently stays on the cable). Every
check ends with *Hardware or not?*. **Windows (10 and 11) is the next phase: start with [docs/WINDOWS_HANDOVER.md](docs/WINDOWS_HANDOVER.md)** (setup, what works on the Mac, what to test and build on Windows).

## Install (Windows)
Download `DualHealth-<version>-setup.exe` (Actions ▸ CI ▸ build, or a release) and run it. No administrator rights
needed; it installs for you only. The app isn't code-signed yet, so Windows SmartScreen may say "Windows protected
your PC": choose **More info ▸ Run anyway**. Windows 10 and 11 (11 not tested yet: [docs/LIMITATIONS.md](docs/LIMITATIONS.md)).

**Uninstall:** Settings ▸ Apps ▸ DualHealth ▸ Uninstall. It stops background tracking and asks whether to keep your
history (kept by default, so a reinstall carries on).

## Privacy
Nothing leaves your computer: no account, no analytics, no network code. Details: [PRIVACY.md](PRIVACY.md).

## Licence
MIT ([LICENSE](LICENSE)). Built on Qt (LGPL-3.0) and other open-source parts: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md),
[CREDITS.md](CREDITS.md). DualSense and PlayStation are trademarks of Sony Interactive Entertainment; DualHealth is
not affiliated with Sony.

## Run from source
```sh
uv sync
uv run python -m dualsense_health      # the app
uv run pytest && uv run ruff check src tests   # tests + lint (includes end-to-end UI tests on the simulator)

# no controller? run on a simulated one (offset, drift, chatter, phantom, weak-range, dead-motor, disconnect)
uv run python -m dualsense_health --simulate offset
```

## Tools
```sh
uv run python tools/platform_check.py              # first run on a new computer: what works here
uv run python tools/probe.py                       # quick console probe
uv run python tools/check_internals.py [runs]      # internal health check on the real controller
uv run python tools/checkup_live.py --hands-off    # the Checkup's hands-off part on the real controller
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
Tools and tests never touch your real data folder (they use a scratch `DSH_DATA_DIR`) and never make a sound.

All ideas, research, architecture and the roadmap are in **[docs/PROJECT_NOTES.md](docs/PROJECT_NOTES.md)**.
