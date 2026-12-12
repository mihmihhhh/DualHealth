"""Record a real controller session so it can be replayed in the app as often as needed (no hands required).

Usage: uv run python tools/record_session.py <name> [seconds]
Writes recordings/<name>.dsr: per report an 8-byte float timestamp (seconds since start) + the raw input report.
Input reports carry no MAC or serial, so recordings don't identify the controller. recordings/ is gitignored.
Replay: uv run python -m dualsense_health --simulate replay:recordings/<name>.dsr
"""

from __future__ import annotations

import struct
import sys
import time
from pathlib import Path

from dualsense_health.device import DualSense

ROOT = Path(__file__).resolve().parents[1] / "recordings"
MAGIC = b"DSR1"


def main() -> None:
    name = sys.argv[1] if len(sys.argv) > 1 else time.strftime("session-%Y%m%d-%H%M%S")
    seconds = float(sys.argv[2]) if len(sys.argv) > 2 else 30.0
    ROOT.mkdir(exist_ok=True)
    out = ROOT / f"{name}.dsr"
    with DualSense.open_first() as ds, out.open("wb") as f:
        size = 64 if ds.transport.name == "USB" else 78
        f.write(MAGIC + bytes([size]))
        print(f"Recording {seconds:.0f} s over {ds.transport.name}… do the actions now.")
        t0 = time.monotonic()
        n = 0
        while (now := time.monotonic()) - t0 < seconds:
            raw = ds.read_raw(200)
            if raw and len(raw) >= size:
                f.write(struct.pack("<d", now - t0) + raw[:size])
                n += 1
    print(f"Saved {n} reports to {out}")


if __name__ == "__main__":
    main()
