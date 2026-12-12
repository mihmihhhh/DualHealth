"""Find what switches the controller back from classic rumble to HD haptics over Bluetooth, without a restart (§49).

  1. classic rumble, 1 s, both sides (what the Checkup's vibration test sends)  → strong buzz expected
  2. HD buzz LEFT 2 s, nothing else                                              → silent if rumble latched the mode
  3. send candidate U1 (0x31: compatible-vibration flag only, motors 0), then HD buzz LEFT 2 s
  4. send candidate U2 (0x31: HAPTICS_SELECT + vibration-v2 flag with motors 0, then a report with neither), HD RIGHT
  5. send candidate U3 (0x32 state packet with all flags clear), HD buzz RIGHT 2 s
Usage: uv run python tools/bt_haptics_unlatch.py
"""

from __future__ import annotations

import time
import zlib

import hid

from dualsense_health.device import share_with_games
from dualsense_health.haptics import bt
from dualsense_health.haptics import waveforms as w
from dualsense_health.protocol.constants import Transport
from dualsense_health.protocol.output_report import VF0_COMPATIBLE_VIBRATION, OutputState, build_output_report

SEED = zlib.crc32(b"\xa2")
seq = 0


def say(t: str) -> None:
    print(time.strftime("%H:%M:%S"), t, flush=True)


def send31(dev, state: OutputState, patch=None) -> None:
    global seq
    r = bytearray(build_output_report(state, Transport.BLUETOOTH, seq))
    seq += 1
    if patch:
        patch(r)
        r[-4:] = zlib.crc32(bytes(r[:-4]), SEED).to_bytes(4, "little")
    dev.write(bytes(r))


def main() -> None:
    share_with_games()
    d = [x for x in hid.enumerate(0x054C) if x.get("usage") == 5][0]
    dev = hid.device()
    dev.open_path(d["path"])
    dev.get_feature_report(0x05, 41)
    player = bt.BtHapticsPlayer(dev.write)
    buzz_l = bt.to_blocks(w.tone(120, 2.0, 1.0), None, gain=1.0)
    buzz_r = bt.to_blocks(None, w.tone(120, 2.0, 1.0), gain=1.0)
    common_off = 3  # BT 0x31: [id][seq][tag] then the common section

    say("1. classic rumble, both sides, 1 s")
    send31(dev, OutputState(rumble_left=200, rumble_right=200))
    time.sleep(1.0)
    send31(dev, OutputState(rumble_left=0, rumble_right=0, include_rumble=True))
    time.sleep(1.5)
    say("2. HD buzz LEFT (no reset)")
    player.play(buzz_l, blocking=True)
    time.sleep(1.5)

    say("3. U1 then HD buzz LEFT")

    def u1(r):
        r[common_off + 0] = VF0_COMPATIBLE_VIBRATION
        r[common_off + 2] = r[common_off + 3] = 0
        r[common_off + 38] = 0
    send31(dev, OutputState(), u1)
    time.sleep(0.1)
    player.play(buzz_l, blocking=True)
    time.sleep(1.5)

    say("4. U2 then HD buzz RIGHT")
    send31(dev, OutputState(rumble_left=0, rumble_right=0, include_rumble=True))

    def clear(r):
        r[common_off + 0] = 0
        r[common_off + 38] = 0
    send31(dev, OutputState(), clear)
    time.sleep(0.1)
    player.play(buzz_r, blocking=True)
    time.sleep(1.5)

    say("5. U3 (0x32 state packet, flags clear) then HD buzz RIGHT")
    r = bytearray(bt.REPORT_SIZE)
    r[0], r[1], r[2], r[3] = bt.REPORT_ID, 0, 0x90, 0x3F
    r[-4:] = zlib.crc32(bytes(r[:-4]), SEED).to_bytes(4, "little")
    dev.write(bytes(r))
    time.sleep(0.1)
    player.play(buzz_r, blocking=True)
    say("done")
    dev.close()


if __name__ == "__main__":
    main()
