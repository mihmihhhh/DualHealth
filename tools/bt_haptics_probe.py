"""Bluetooth haptics probe (§49): is report 0x32 reaching the controller at all, and does it play haptics?

  A. report 0x32 carrying a state packet (0x90) that turns the light bar GREEN for 3 s  → proves 0x32 is delivered
  B. 2 s strong 120 Hz buzz, LEFT   (haptics packet 0xD2)
  C. 2 s strong 120 Hz buzz, RIGHT
  D. 0x32 state packet: light bar BLUE again
Nothing else is sent (no rumble: a rumble report switches the pad to classic-rumble mode, which mutes 0x32 haptics).
Usage: uv run python tools/bt_haptics_probe.py
"""

from __future__ import annotations

import time
import zlib

import hid

from dualsense_health.device import share_with_games
from dualsense_health.haptics import bt
from dualsense_health.haptics import waveforms as w
from dualsense_health.protocol.output_report import OutputState, build_common

SEED = zlib.crc32(b"\xa2")


def state_report(seq: int, colour: tuple[int, int, int]) -> bytes:
    common = build_common(OutputState(lightbar=colour))
    r = bytearray(bt.REPORT_SIZE)
    r[0] = bt.REPORT_ID
    r[1] = (seq & 0x0F) << 4
    r[2], r[3] = 0x90, 0x3F  # state packet, 63 bytes
    r[4:4 + 47] = common
    r[-4:] = zlib.crc32(bytes(r[:-4]), SEED).to_bytes(4, "little")
    return bytes(r)


def say(t: str) -> None:
    print(time.strftime("%H:%M:%S"), t, flush=True)


def main() -> None:
    share_with_games()
    devs = [d for d in hid.enumerate(0x054C) if d.get("usage") == 5]
    if not devs or devs[0].get("bus_type") != 2:
        say("Not on Bluetooth (or not found).")
        return
    dev = hid.device()
    dev.open_path(devs[0]["path"])
    dev.get_feature_report(0x05, 41)
    dev.set_nonblocking(False)
    seen = sum(1 for _ in range(60) if dev.read(100, 50))
    say(f"link check: {seen} input reports")
    if seen < 10:
        say("not streaming: restart the controller")
        return
    seq = 0
    say("A. light bar → GREEN (via report 0x32)")
    for _ in range(3):
        dev.write(state_report(seq, (0, 255, 0)))
        seq += 1
        time.sleep(0.05)
    time.sleep(3)
    player = bt.BtHapticsPlayer(dev.write)
    say("B. LEFT buzz, 2 s")
    player.play(bt.to_blocks(w.tone(120, 2.0, 1.0), None, gain=1.0), blocking=True)
    time.sleep(1)
    say("C. RIGHT buzz, 2 s")
    player.play(bt.to_blocks(None, w.tone(120, 2.0, 1.0), gain=1.0), blocking=True)
    time.sleep(1)
    say("D. light bar → BLUE")
    for _ in range(3):
        dev.write(state_report(seq, (0, 0, 255)))
        seq += 1
        time.sleep(0.05)
    s = player.stats
    say(f"haptics: sent {s['sent']}, skipped {s['skipped']}, errors {s['errors']}")
    dev.close()


if __name__ == "__main__":
    main()
