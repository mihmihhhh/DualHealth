"""Is calibrating over Bluetooth as good as over the cable? (§48) Hands-off measurement on the real controller.

For the connection in use: rests both sticks for N seconds, and reports the resting point per axis, the noise, the
report rate, and the calibration values the hands-off fine-tune WOULD write (nothing is written). Run once on
Bluetooth and once on USB without moving the controller in between, then compare the two lines in the log.

Usage: uv run python tools/transport_compare.py [seconds=8] [log=/tmp/dsh_transport.txt]
"""

from __future__ import annotations

import statistics
import sys
import time
from pathlib import Path

from dualsense_health.device import DualSense
from dualsense_health.diagnostics.fine_centre import corrected_values
from dualsense_health.protocol.constants import Transport

SECONDS = float(sys.argv[1]) if len(sys.argv) > 1 else 8
LOG = Path(sys.argv[2] if len(sys.argv) > 2 else "/tmp/dsh_transport.txt")


def main() -> None:
    ds = DualSense.open_first()
    name = "Bluetooth" if ds.transport is Transport.BLUETOOTH else "USB"
    values = ds.read_calibration_values()
    pts = []
    t0 = time.monotonic()
    while time.monotonic() - t0 < SECONDS:
        s = ds.read_state(timeout_ms=200)
        if s:
            pts.append((s.left_x, s.left_y, s.right_x, s.right_y))
    ds.close()
    rest = {k: statistics.fmean(p[i] for p in pts) for i, k in enumerate(("LX", "LY", "RX", "RY"))}
    noise = {k: statistics.pstdev([p[i] for p in pts]) for i, k in enumerate(("LX", "LY", "RX", "RY"))}
    would = corrected_values(values, rest) if values else None
    line = (f"{time.strftime('%H:%M:%S')} {name:9s} {len(pts) / SECONDS:5.0f}/s  rest "
            + " ".join(f"{k} {rest[k]:6.2f}±{noise[k]:.2f}" for k in rest)
            + f"  stored {({k: values[k] for k in ('LX', 'LY', 'RX', 'RY')} if values else None)}"
            + f"  fine-tune would write {({k: would[k] for k in ('LX', 'LY', 'RX', 'RY')} if would else None)}")
    print(line)
    with LOG.open("a") as f:
        f.write(line + "\n")


if __name__ == "__main__":
    main()
