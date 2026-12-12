# DualSense Health

A local Windows + macOS app for the PS5 DualSense controller (USB and Bluetooth): battery and charging status, button/stick/trigger diagnostics, adaptive trigger profiles, stick recentering, and background health monitoring that warns when the controller starts failing (drift, phantom inputs, chatter). A live 3D controller view comes last.

**Status:** Phase 1 (connect and read) working on macOS over USB.

## Run
```sh
uv sync
uv run python -m dualsense_health      # live window
uv run python tools/probe.py           # quick console probe
uv run pytest && uv run ruff check .   # tests + lint (includes end-to-end UI tests on the simulator)

# no controller? run on a simulated one (offset, drift, chatter, phantom, weak-range, dead-motor, disconnect)
uv run python -m dualsense_health --simulate offset
uv run python tools/record_session.py my-session 30   # record a real session…
uv run python -m dualsense_health --simulate replay:recordings/my-session.dsr   # …and replay it
```

All ideas, research, architecture and the roadmap are in **[docs/PROJECT_NOTES.md](docs/PROJECT_NOTES.md)**.
