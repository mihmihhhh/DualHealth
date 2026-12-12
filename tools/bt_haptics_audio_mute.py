"""Does the speaker/audio restore mute HD haptics over Bluetooth? (§49)

  1. HD buzz LEFT, nothing sent before                                             → baseline (should buzz)
  2. send the audio restore the lights/speaker test ends with (speaker volume 0, preamp 0, headphone path),
     then HD buzz LEFT                                                             → silent if this is the mute
  3. send speaker preamp back to Sony's default (+6 dB) and volume 0x50, path unchanged, then HD buzz RIGHT
  4. send ONLY speaker volume 0x50 (no preamp field), then HD buzz RIGHT
Usage: uv run python tools/bt_haptics_audio_mute.py
"""

from __future__ import annotations

import time

import hid

from dualsense_health.device import share_with_games
from dualsense_health.haptics import bt
from dualsense_health.haptics import waveforms as w
from dualsense_health.protocol.constants import Transport
from dualsense_health.protocol.output_report import (
    PATH_HEADPHONES,
    SPEAKER_PREAMP_SONY,
    OutputState,
    build_output_report,
)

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
    say("1. WHITE light: HD buzz LEFT")
    send(dev, OutputState(lightbar=(255, 255, 255)))
    p.play(left, blocking=True)
    time.sleep(2.5)
    say("2. RED light: audio restore (volume 0, preamp 0, headphone path), then HD buzz LEFT")
    send(dev, OutputState(speaker_volume=0, speaker_preamp=0, audio_path=PATH_HEADPHONES, lightbar=(255, 0, 0)))
    p.play(left, blocking=True)
    time.sleep(2.5)
    say("3. GREEN light: preamp +6 dB and volume 0x50, then HD buzz RIGHT")
    send(dev, OutputState(speaker_volume=0x50, speaker_preamp=SPEAKER_PREAMP_SONY, lightbar=(0, 255, 0)))
    p.play(right, blocking=True)
    time.sleep(2.5)
    say("4. BLUE light: volume 0x50 only, then HD buzz RIGHT")
    send(dev, OutputState(speaker_volume=0x50, lightbar=(0, 0, 255)))
    p.play(right, blocking=True)
    time.sleep(1.0)
    send(dev, OutputState(lightbar=(0, 0, 64)))
    say("done")
    dev.close()


if __name__ == "__main__":
    main()
