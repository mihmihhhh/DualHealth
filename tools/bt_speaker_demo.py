"""Try the controller's speaker over Bluetooth (§50): three soft notes, quiet. Restores the audio settings after.

Usage: uv run python tools/bt_speaker_demo.py [volume=0x50]
"""

from __future__ import annotations

import sys
import time

import hid
import numpy as np

from dualsense_health.device import share_with_games
from dualsense_health.haptics import bt_audio as ba
from dualsense_health.protocol.constants import Transport
from dualsense_health.protocol.output_report import (
    PATH_HEADPHONES,
    PATH_SPEAKER,
    SPEAKER_PREAMP_SONY,
    OutputState,
    build_output_report,
)

VOLUME = int(sys.argv[1], 0) if len(sys.argv) > 1 else 0x50


def notes() -> np.ndarray:
    out = []
    for f in (523.25, 659.25, 783.99):  # C5 E5 G5, soft
        t = np.arange(int(0.45 * ba.RATE)) / ba.RATE
        env = np.minimum(1, t / 0.01) * np.exp(-t * 4)
        out.append(0.35 * np.sin(2 * np.pi * f * t) * env)
        out.append(np.zeros(int(0.1 * ba.RATE)))
    mono = np.concatenate(out)
    return np.stack([mono, mono], axis=1)


def say(t: str) -> None:
    print(time.strftime("%H:%M:%S"), t, flush=True)


def main() -> None:
    share_with_games()
    d = [x for x in hid.enumerate(0x054C) if x.get("usage") == 5][0]
    if d.get("bus_type") != 2:
        say("Not on Bluetooth.")
        return
    dev = hid.device()
    dev.open_path(d["path"])
    dev.get_feature_report(0x05, 41)
    seq = 0

    def state(s: OutputState) -> None:
        nonlocal seq
        dev.write(build_output_report(s, Transport.BLUETOOTH, seq))
        seq += 1
        time.sleep(0.05)

    enc = ba.OpusEncoder()
    frames = ba.to_frames(notes(), enc)
    silence = ba.to_frames(np.zeros((ba.FRAME * 6, 2)), enc)
    say(f"routing the speaker (volume 0x{VOLUME:02X}), then {len(frames) * 10} ms of sound")
    state(OutputState(audio_path=PATH_SPEAKER, speaker_volume=VOLUME, speaker_preamp=SPEAKER_PREAMP_SONY,
                      lightbar=(0, 255, 0)))  # green while sound is being sent
    queue = silence + frames + silence
    start = time.perf_counter()
    sent = late = 0
    worst = 0.0
    for k in range(0, len(queue) - 1, 2):
        due = start + (k // 2) * ba.PERIOD
        while time.perf_counter() < due:
            time.sleep(0.002)
        if time.perf_counter() - due > ba.PERIOD:
            late += 1
        t = time.perf_counter()
        dev.write(ba.build_report(seq + k // 2, k, (queue[k], queue[k + 1]), volume=0x64))
        worst = max(worst, (time.perf_counter() - t) * 1000)
        sent += 1
    time.sleep(0.2)
    state(OutputState(speaker_volume=0, speaker_preamp=0, audio_path=PATH_HEADPHONES, lightbar=(0, 0, 64)))
    enc.close()
    dev.close()
    say(f"sent {sent} audio reports, late {late}, slowest write {worst:.1f} ms; speaker unrouted again")


if __name__ == "__main__":
    main()
