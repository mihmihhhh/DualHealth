# DualHealth

A local Windows + macOS app for the PS5 DualSense controller (USB and Bluetooth): a one-minute guided **Checkup**
with a grade, an internal health check (response time, calibration memory, sensors), stick/button/trigger/haptics/
speaker/mic/light diagnostics, stick calibration (temporary or permanent, with undo and restore), a health **History**
with knock/drop, drift and phantom-input detection and report export, and optional background tracking. A live 3D
controller view is in progress.

**Status:** working on macOS over USB (owner's CFI-ZCT1W); Bluetooth and Windows still to verify on hardware.

## Run
```sh
uv sync
uv run python -m dualsense_health      # the app
uv run pytest && uv run ruff check .   # tests + lint (includes end-to-end UI tests on the simulator)

# no controller? run on a simulated one (offset, drift, chatter, phantom, weak-range, dead-motor, disconnect)
uv run python -m dualsense_health --simulate offset
```

## Tools
```sh
uv run python tools/probe.py                       # quick console probe
uv run python tools/check_internals.py [runs]      # internal health check on the real controller
uv run python tools/checkup_live.py --hands-off    # the Checkup's hands-off part on the real controller
uv run python tools/walkthrough.py [out] [scene]   # film every animation as contact sheets (simulator)
uv run python tools/background_bench.py [--tracker]  # CPU in front / behind / minimised, and the tracker alone
uv run python tools/size_sweep.py                  # every page at every window size, checked for overlaps
uv run python tools/record_session.py my-session 30   # record a real session…
uv run python -m dualsense_health --simulate replay:recordings/my-session.dsr   # …and replay it
```
Tools and tests never touch your real data folder (they use a scratch `DSH_DATA_DIR`) and never make a sound.

All ideas, research, architecture and the roadmap are in **[docs/PROJECT_NOTES.md](docs/PROJECT_NOTES.md)**.
