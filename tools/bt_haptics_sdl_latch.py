"""Does opening the controller through SDL (the "Will games see it?" check) switch off HD haptics over Bluetooth? (§49)

  WHITE  HD buzz LEFT                                     → baseline
         run the "Will games see it?" layer check (SDL + Apple GameController open the controller, like games do)
  RED    HD buzz LEFT                                     → silent if SDL/GameController switched the pad's mode
  GREEN  our release sequence (rumble 0 with the select flag, then a report without), HD buzz RIGHT
  BLUE   0x31 with ONLY compatible-vibration v1 flag + motors 0, then one without, HD buzz RIGHT
Usage: uv run python tools/bt_haptics_sdl_latch.py
"""

from __future__ import annotations

import subprocess
import sys
import time

import hid

from dualsense_health.device import share_with_games
from dualsense_health.haptics import bt
from dualsense_health.haptics import waveforms as w
from dualsense_health.protocol.constants import Transport
from dualsense_health.protocol.output_report import OutputState, build_output_report

seq = 0


def say(t: str) -> None:
    print(time.strftime("%H:%M:%S"), t, flush=True)


def send(dev, state: OutputState) -> None:
    global seq
    dev.write(build_output_report(state, Transport.BLUETOOTH, seq))
    seq += 1
    time.sleep(0.1)


def main() -> None:
    share_with_games()
    d = [x for x in hid.enumerate(0x054C) if x.get("usage") == 5][0]
    dev = hid.device()
    dev.open_path(d["path"])
    dev.get_feature_report(0x05, 41)
    p = bt.BtHapticsPlayer(dev.write)
    left = bt.to_blocks(w.tone(120, 2.0, 1.0), None, gain=1.0)
    right = bt.to_blocks(None, w.tone(120, 2.0, 1.0), gain=1.0)

    say("WHITE: HD buzz LEFT")
    send(dev, OutputState(lightbar=(255, 255, 255)))
    p.play(left, blocking=True)
    time.sleep(1.0)
    say("running the 'Will games see it?' check (SDL + GameController)…")
    out = subprocess.run([sys.executable, "-m", "dualsense_health.diagnostics.system_detect"], capture_output=True,
                         text=True, timeout=60).stdout
    say("  check done: " + ", ".join(line.split('"status": "')[1].split('"')[0] for line in out.splitlines()
                                       if '"status"' in line))
    time.sleep(1.0)
    say("RED: HD buzz LEFT")
    send(dev, OutputState(lightbar=(255, 0, 0)))
    p.play(left, blocking=True)
    time.sleep(2.0)
    say("GREEN: release sequence, then HD buzz RIGHT")
    send(dev, OutputState(rumble_left=0, rumble_right=0, include_rumble=True, lightbar=(0, 255, 0)))
    send(dev, OutputState(include_rumble=False, lightbar=(0, 255, 0)))
    p.play(right, blocking=True)
    time.sleep(2.0)
    say("BLUE: compatible-vibration v1 release, then HD buzz RIGHT")
    send(dev, OutputState(rumble_left=0, rumble_right=0, include_rumble=True, vibration_v2=False,
                          lightbar=(0, 0, 255)))
    send(dev, OutputState(include_rumble=False, lightbar=(0, 0, 255)))
    p.play(right, blocking=True)
    time.sleep(1.0)
    send(dev, OutputState(lightbar=(0, 0, 64)))
    say("done")
    dev.close()


if __name__ == "__main__":
    main()
