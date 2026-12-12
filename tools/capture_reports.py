"""Dump raw DualSense reports into test fixtures.

Usage: uv run python tools/capture_reports.py <label> [seconds]
Writes tests/fixtures/<transport>_<label>.bin (concatenated raw reports, fixed size per transport)
plus feature reports 0x05/0x09/0x20 once per transport. Do not commit fixtures that identify a
specific controller unless the MAC has been zeroed (this tool zeroes it).
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

from dualsense_health.device import DualSense
from dualsense_health.protocol.constants import (
    FEATURE_CALIBRATION,
    FEATURE_FIRMWARE,
    FEATURE_PAIRING,
    INPUT_BT_SIZE,
    INPUT_USB_SIZE,
    Transport,
)

FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures"


def main() -> None:
    label = sys.argv[1] if len(sys.argv) > 1 else "idle"
    seconds = float(sys.argv[2]) if len(sys.argv) > 2 else 1.0
    FIXTURES.mkdir(parents=True, exist_ok=True)
    with DualSense.open_first() as ds:
        tname = "usb" if ds.transport is Transport.USB else "bt"
        size = INPUT_USB_SIZE if ds.transport is Transport.USB else INPUT_BT_SIZE
        for rid, n in ((FEATURE_CALIBRATION, 41), (FEATURE_FIRMWARE, 64)):
            (FIXTURES / f"{tname}_feature_{rid:02x}.bin").write_bytes(ds._feature(rid, n))
        pairing = bytearray(ds._feature(FEATURE_PAIRING, 20))
        pairing[1:7] = bytes([0x66, 0x55, 0x44, 0x33, 0x22, 0x11])  # anonymised MAC 11:22:33:44:55:66
        (FIXTURES / f"{tname}_feature_09.bin").write_bytes(bytes(pairing))
        out, start = bytearray(), time.time()
        while time.time() - start < seconds:
            raw = ds.read_raw(500)
            if raw and len(raw) >= size:
                out += raw[:size]
        path = FIXTURES / f"{tname}_{label}.bin"
        path.write_bytes(bytes(out))
        print(f"wrote {len(out) // size} reports to {path}")


if __name__ == "__main__":
    main()
