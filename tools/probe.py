"""Quick DualSense probe: identity, firmware, and a short live input sample.

Usage:  uv run python tools/probe.py [seconds]
Works on Windows and macOS over USB (Bluetooth report layout differs: TODO Phase 1).
"""

from __future__ import annotations

import struct
import sys
import time

import hid

SONY_VID = 0x054C
PIDS = {0x0CE6: "DualSense", 0x0DF2: "DualSense Edge"}


def open_first() -> tuple[hid.device, dict]:
    for info in hid.enumerate(SONY_VID):
        if info["product_id"] in PIDS:
            dev = hid.device()
            dev.open_path(info["path"])
            return dev, info
    raise SystemExit("No DualSense found. Plug it in over USB-C (or pair over Bluetooth).")


def main() -> None:
    seconds = float(sys.argv[1]) if len(sys.argv) > 1 else 2.0
    dev, info = open_first()
    print(f"{PIDS[info['product_id']]}  {info['vendor_id']:04X}:{info['product_id']:04X}")

    pairing = bytes(dev.get_feature_report(0x09, 20))
    print("MAC        ", ":".join(f"{x:02X}" for x in pairing[6:0:-1]))

    fw = bytes(dev.get_feature_report(0x20, 64))
    fw_type, sw_series = struct.unpack_from("<HH", fw, 20)
    hw_info, fw_version = struct.unpack_from("<II", fw, 24)
    (update_version,) = struct.unpack_from("<H", fw, 44)
    print("FW build   ", fw[1:12].decode(errors="replace"), fw[12:20].decode(errors="replace"))
    print(f"fw_type {fw_type}  sw_series {sw_series}  hw_info 0x{hw_info:08X}  "
          f"fw_version 0x{fw_version:08X}  update_version 0x{update_version:04X}")

    count, last, start = 0, None, time.time()
    while time.time() - start < seconds:
        report = dev.read(64, 500)
        if report:
            count += 1
            last = bytes(report)
    dev.close()

    print(f"Reports    {count} in {seconds:.1f}s (~{count / seconds:.0f} Hz)")
    if last and last[0] == 0x01:  # USB input report
        status = last[53]
        level = min((status & 0x0F) * 10 + 5, 100)
        charging = {0: "discharging", 1: "charging", 2: "full"}.get(status >> 4, f"status {status >> 4}")
        print(f"Sticks     LX {last[1]} LY {last[2]} RX {last[3]} RY {last[4]}   L2 {last[5]} R2 {last[6]}")
        print(f"Battery    ~{level}% ({charging})")


if __name__ == "__main__":
    main()
