"""Feel HD haptics over Bluetooth (§49): plays a short sequence on the real controller and prints pacing stats.

Sequence (pauses between): left 150 Hz buzz → right 150 Hz buzz → heartbeat on both → rain → sweep 20–800 Hz.
Usage: uv run python tools/bt_haptics_demo.py [gain=0.8]     (the controller must be on Bluetooth, cable unplugged)
"""

from __future__ import annotations

import sys
import time

import hid

from dualsense_health.device import share_with_games
from dualsense_health.haptics import bt
from dualsense_health.haptics import waveforms as w

GAIN = float(sys.argv[1]) if len(sys.argv) > 1 else 0.8


def main() -> None:
    share_with_games()
    devs = [d for d in hid.enumerate(0x054C) if d.get("usage") == 5]
    if not devs:
        print("No controller found.")
        return
    if devs[0].get("bus_type") != 2:
        print("The controller is on USB: unplug the cable (it must be on Bluetooth for this test).")
        return
    dev = hid.device()
    dev.open_path(devs[0]["path"])
    dev.get_feature_report(0x05, 41)  # makes sure the pad is in full (0x31) Bluetooth mode
    # the Bluetooth link can come up half-working (answers questions, carries no input or output): check first
    dev.set_nonblocking(False)
    seen = sum(1 for _ in range(60) if dev.read(100, 50))
    if seen < 10:
        print(f"The controller isn't streaming over Bluetooth ({seen} reports in ~3 s). Restart it (hold PS 10 s, "
              "then press PS) and run this again.")
        dev.close()
        return
    print(f"link OK ({seen} input reports in the check)")
    player = bt.BtHapticsPlayer(dev.write)
    steps = [
        ("LEFT side: a steady buzz", w.tone(150, 1.2), None),
        ("RIGHT side: a steady buzz", None, w.tone(150, 1.2)),
        ("BOTH: a heartbeat", w.heartbeat(3), w.heartbeat(3)),
        ("BOTH: rain (random little taps)", w.rain(2.5), w.rain(2.5, seed=9)),
        ("BOTH: a sweep from a low rumble to a high buzz", w.sweep(20, 800, 3.0), w.sweep(20, 800, 3.0)),
    ]
    for i, (what, left, right) in enumerate(steps, 1):
        print(f"{i}. {what}", flush=True)
        player.play(bt.to_blocks(left, right, gain=GAIN), blocking=True)
        time.sleep(1.2)
    dev.close()
    s = player.stats
    print(f"sent {s['sent']} reports, late {s['late']}, skipped {s['skipped']}, write errors {s['errors']}, "
          f"slowest write {s['worst_ms']:.1f} ms")


if __name__ == "__main__":
    main()
