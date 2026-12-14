"""Check the PS4 translator (§98) through Windows itself, the way a game sees it. Needs ViGEmBus. Never writes to the
real DualSense.

    uv run python tools/ps4_translator_check.py          # made-up states: every button, sticks, triggers, motion,
                                                         # two fingers; then acts as a game (rumble + light bar)
    uv run python tools/ps4_translator_check.py --live   # the real DualSense, read only, for LIVE_S seconds: the
                                                         # virtual PS4 pad must follow it (sticks, motion), and how
                                                         # long a report takes to reach a game

Prints PASS / FAIL lines and a RESULT line. The virtual pad is unplugged at the end, whatever happens.
"""

from __future__ import annotations

import statistics
import sys
import time
from types import SimpleNamespace as NS

import hid

from dualsense_health.protocol.constants import Hat
from dualsense_health.protocol.input_report import Buttons, TouchPoint
from dualsense_health.translator import ds4
from dualsense_health.translator.vigem import DS4, VirtualPad

DS4_PID = 0x05C4
LIVE_S = 4.0
KEYS = ("lx", "ly", "rx", "ry", "dpad", "low", "high", "special", "l2", "r2", "gyro", "accel", "touch")


def _virtual_handle():
    from dualsense_health.device import is_virtual

    for d in hid.enumerate(0x054C, DS4_PID):
        if is_virtual(d["path"]):
            h = hid.device()
            h.open_path(d["path"])
            return h
    raise SystemExit("FAIL the virtual PS4 controller didn't show up in Windows")


def _state(**k):
    base = dict(transport=NS(name="USB"), left_x=128, left_y=128, right_x=128, right_y=128, l2=0, r2=0,
                buttons=Buttons(**k.pop("b", {})), gyro_raw=(0, 0, 0), accel_raw=(0, 0, 0), sensor_timestamp=0,
                touch=(TouchPoint(False, 0, 0, 0), TouchPoint(False, 0, 0, 0)), battery_level=7)
    base.update(k)
    return NS(**base)


CASES = (
    ("cross + up", _state(b=dict(cross=True, hat=Hat.N))),
    ("every other button", _state(b=dict(square=True, circle=True, triangle=True, l1=True, r1=True, l2=True,
                                         r2=True, l3=True, r3=True, create=True, options=True, ps=True,
                                         touchpad=True, hat=Hat.SW))),
    ("sticks + triggers", _state(left_x=0, left_y=255, right_x=255, right_y=3, l2=200, r2=77)),
    ("motion", _state(gyro_raw=(123, -456, 789), accel_raw=(-1000, 8192, 32000))),
    ("two fingers", _state(touch=(TouchPoint(True, 5, 100, 1000), TouchPoint(True, 6, 1900, 30)))),
)


def made_up(pad, h) -> int:
    fails = 0
    for i, (name, s) in enumerate(CASES):
        want = ds4.from_state(s, counter=i + 1)
        pad.update(want)
        diff = None
        end = time.time() + 1.0
        while time.time() < end and diff != {}:
            rep = bytes(h.read(64, 200))
            if rep and rep[0] == 0x01:
                u, w = ds4.unpack(rep[1:]), ds4.unpack(want)
                diff = {k: (u[k], w[k]) for k in KEYS if u[k] != w[k]}
        fails += diff != {}
        print("PASS" if diff == {} else "FAIL", name, "" if diff == {} else diff)
    return fails


def as_a_game(h, got) -> int:
    out = bytearray(32)
    out[0], out[1], out[4], out[5], out[6], out[7], out[8] = 0x05, 0x07, 40, 220, 255, 64, 0  # DS4 USB output
    h.write(bytes(out))
    time.sleep(0.5)
    ok = ("rumble", 220, 40) in got and ("light", 255, 64, 0) in got
    print("PASS" if ok else "FAIL", "a game's rumble (220, 40) and light bar (255, 64, 0) came back")
    return not ok


def live(pad, h) -> int:
    """The real DualSense → the PS4 report → back out of Windows: they must agree, and quickly."""
    from dualsense_health.device import DualSense

    ds = DualSense.open_first()
    sent: dict[int, tuple[float, bytes]] = {}
    delays, mismatches, n = [], 0, 0
    counter = 0
    h.set_nonblocking(True)  # read(64, 0) would wait forever: 0 means "no timeout" to hidapi
    end = time.time() + LIVE_S
    try:
        while time.time() < end:
            s = ds.read_state(timeout_ms=50)
            if s is not None:
                counter = (counter + 1) & 0xFF
                r = ds4.from_state(s, counter)
                pad.update(r)
                sent[counter] = (time.perf_counter(), r)
                n += 1
            while True:
                rep = bytes(h.read(64))
                if not rep:
                    break
                if rep[0] != 0x01:
                    continue
                c = rep[34]  # the touch packet counter (report byte 33 + the report id)
                if c in sent:
                    t0, want = sent.pop(c)
                    delays.append((time.perf_counter() - t0) * 1000)
                    u, w = ds4.unpack(rep[1:]), ds4.unpack(want)
                    mismatches += any(u[k] != w[k] for k in ("lx", "ly", "rx", "ry", "gyro", "accel"))
    finally:
        ds.close()
    print(f"live: {n} DualSense reports in {LIVE_S:.0f} s ({n / LIVE_S:.0f}/s), {len(delays)} seen by a game")
    if not delays:
        print("FAIL nothing came through")
        return 1
    p95 = sorted(delays)[int(len(delays) * 0.95) - 1]
    print(f"delay to a game: median {statistics.median(delays):.2f} ms, 95% under {p95:.2f} ms")
    ok_rate = len(delays) >= 0.9 * n
    print("PASS" if ok_rate else "FAIL", f"{len(delays) / max(1, n):.0%} of reports reached a game")
    print("PASS" if mismatches == 0 else "FAIL", f"sticks and motion matched ({mismatches} mismatches)")
    return (not ok_rate) + (mismatches != 0)


def main() -> int:
    got: list = []
    pad = VirtualPad.open(kind=DS4, on_rumble=lambda a, b: got.append(("rumble", a, b)),
                          on_light=lambda r, g, b: got.append(("light", r, g, b)))
    h = None
    fails = 0
    try:
        time.sleep(1.0)
        h = _virtual_handle()
        print("PASS Windows sees the virtual PS4 controller")
        if "--live" in sys.argv:
            fails += live(pad, h)
        else:
            fails += made_up(pad, h)
            fails += as_a_game(h, got)
    finally:
        if h is not None:
            h.close()
        pad.update(ds4.neutral())
        pad.close()
    time.sleep(0.5)
    from dualsense_health.device import is_virtual

    left = [d for d in hid.enumerate(0x054C, DS4_PID) if is_virtual(d["path"])]
    print("PASS" if not left else "FAIL", "unplugged afterwards")
    fails += bool(left)
    print("RESULT", "ALL PASS" if fails == 0 else f"{fails} FAILED")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(line_buffering=True)
    sys.exit(main())
