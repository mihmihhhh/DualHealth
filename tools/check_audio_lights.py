"""Live check of the speaker, microphone and lights on a real controller (USB). Quiet: two soft notes, one 1 s tone.

Usage:  uv run python tools/check_audio_lights.py [--no-sound] [--lights-seconds 0.5]

Prints what it did and measured. The controller can't report its own lights, so the lights step only confirms that
the controller accepted every report and describes what you should have seen. The speaker→microphone loopback needs
microphone permission for the program that runs this (macOS asks once for Terminal; a denied permission is reported,
not hidden). Everything is put back at the end (lights, speaker routing, mic mute, mute LED).
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
import time

os.environ.setdefault("DSH_DATA_DIR", tempfile.mkdtemp(prefix="dsh-audio-"))

from dualsense_health.device import DeviceError, DualSense  # noqa: E402
from dualsense_health.diagnostics import audio, lights  # noqa: E402
from dualsense_health.monitor import lease  # noqa: E402
from dualsense_health.protocol.output_report import OutputState  # noqa: E402
from dualsense_health.reader import Reader  # noqa: E402


class LiveHub:
    """The few things AudioTester / LightSequence need from the app's ControllerHub."""

    simulate = None

    def __init__(self, ds: DualSense) -> None:
        self.ds = ds
        self.reader = Reader(ds)
        self.sent = 0
        self.errors = 0

    def start(self) -> None:
        self.reader.start()
        end = time.monotonic() + 2
        while self.reader.latest is None and time.monotonic() < end:
            time.sleep(0.01)

    def send(self, state: OutputState) -> bool:
        try:
            self.ds.send(state)
            self.sent += 1
            return True
        except DeviceError as exc:
            self.errors += 1
            print("  send failed:", exc)
            return False

    @property
    def output(self) -> OutputState:
        return self.ds.output

    def latest(self):
        return self.reader.latest


def run_sequence(hub: LiveHub, name: str, steps: list[lights.LightStep], scale: float) -> None:
    seq = lights.LightSequence(hub, [lights.LightStep(s.label, s.seconds * scale, s.lightbar, s.player_leds,
                                                      s.mute_led) for s in steps])
    shown = []
    while (step := seq.advance()) is not None:
        shown.append(step.label)
        time.sleep(step.seconds)
    print(f"  {name}: {len(shown)} steps sent ({', '.join(shown)}); restored = {seq.finished and not seq.failed}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-sound", action="store_true")
    ap.add_argument("--lights-seconds", type=float, default=1.0, help="scale factor for each light step (1 = normal)")
    args = ap.parse_args()

    lease.app_claims()  # background tracking (if on) lets go of the controller
    hub = None
    tester = None
    code = 0
    try:
        time.sleep(0.5)
        ds = DualSense.open_first()
        hub = LiveHub(ds)
        hub.start()
        s = hub.latest()
        print(f"Controller: {ds.info.model} over {ds.transport.name}; jack: {audio.jack_of(s).text}; "
              f"mic muted bit: {s.mic_muted}")
        tester = audio.AudioTester(hub)

        print("Lights (look at the controller):")
        run_sequence(hub, "lightbar", lights.lightbar_steps(), args.lights_seconds)
        run_sequence(hub, "player LEDs", lights.player_steps(), args.lights_seconds)
        run_sequence(hub, "mute LED", lights.mute_led_steps(), args.lights_seconds)
        level = s.battery_level
        run_sequence(hub, "battery preview", [lights.battery_step(level, 2.0)], args.lights_seconds)
        print(f"  battery level {level} -> LEDs {lights.led_count(lights.battery_leds(level))}/5, "
              f"lightbar {lights.battery_colour(level)}")

        print("Mute switch (does the controller reflect mic mute in its status byte?):")
        hub.send(hub.output.with_(mic_mute=True, mute_led=1))
        time.sleep(0.4)
        muted_bit = hub.latest().mic_muted
        hub.send(hub.output.with_(mic_mute=False, mute_led=0))
        time.sleep(0.4)
        print(f"  after mic_mute=True status bit = {muted_bit}; after False = {hub.latest().mic_muted}")
        hub.send(hub.output.with_(mic_mute=None, mute_led=None))

        why = tester.unavailable_reason()
        if why:
            print("Audio: not available -", why)
        elif args.no_sound:
            print("Audio: skipped (--no-sound)")
        else:
            print("Speaker:")
            secs = tester.play_speaker()
            print(f"  played a {secs:.2f} s two-note chime (path=speaker, volume 0x{audio.SPEAKER_VOLUME:02X}) "
                  "without error; did you hear it?")
            time.sleep(secs + 0.2)
            tester.finish()
            print("Microphone + automatic speaker→mic loopback:")
            try:
                tester.start_mic()
                time.sleep(1.8)
                res = tester.finish_mic()
                print(f"  idle microphone: floor {res.floor_db:.0f} dBFS, silent={res.silent}")
            except audio.AudioError as exc:
                print("  microphone could not be opened:", exc)
            try:
                r = tester.run_loopback()
                print(f"  loopback: expected {r.expected_hz:.0f} Hz, peak {r.peak_hz:.1f} Hz, SNR {r.snr_db:.1f} dB, "
                      f"rms {r.rms:.5f}, detected={r.detected}")
                print("  ->", r.summary())
            except audio.AudioError as exc:
                print("  loopback error:", exc)
    except DeviceError as exc:
        print("No controller:", exc)
        code = 1
    finally:
        if tester is not None:
            tester.abort()
        if hub is not None:
            lights.reset_state(hub)
            hub.send(hub.output.with_(mic_mute=False, mute_led=0))
            hub.send(OutputState())
            time.sleep(0.1)
            hub.reader.stop(0.5)
            print(f"Restored (lights default, speaker volume 0, mic unmuted). Reports sent: {hub.sent}, "
                  f"errors: {hub.errors}")
            hub.ds.close()
        lease.app_releases()
    return code


if __name__ == "__main__":
    sys.exit(main())
