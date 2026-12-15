"""Check the PS4 translator (§98) through Windows itself, the way a game sees it. Needs ViGEmBus. Never writes to the
real DualSense.

    uv run python tools/ps4_translator_check.py          # made-up states: every button, sticks, triggers, motion,
                                                         # two fingers; then acts as a game (rumble + light bar)
    uv run python tools/ps4_translator_check.py --live   # the real DualSense, read only, for LIVE_S seconds: the
                                                         # virtual PS4 pad must follow it (sticks, motion), and how
                                                         # long a report takes to reach a game
    uv run python tools/ps4_translator_check.py --live --xbox   # the same through a virtual Xbox pad, read back
                                                                # with XInput like an Xbox game
    --seconds N   how long the live run lasts (press buttons and move the sticks meanwhile)
    --wait        the live run starts at the first button press (up to WAIT_S), not straight away

Prints PASS / FAIL lines and a RESULT line. The virtual pad is unplugged at the end, whatever happens.
"""

from __future__ import annotations

import ctypes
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
LIVE_S = float(sys.argv[sys.argv.index("--seconds") + 1]) if "--seconds" in sys.argv else 4.0
WAIT_S = 180.0


def wait_for_press(ds) -> bool:
    """--wait: hold the live run until someone presses a button, so it never ends before they start."""
    if "--wait" not in sys.argv:
        return True
    print("waiting for the first button press...")
    end = time.time() + WAIT_S
    while time.time() < end:
        s = ds.read_state(timeout_ms=50)
        if s is not None and (int(s.buttons.hat) != 8 or any(
                getattr(s.buttons, n) for n in ("cross", "circle", "square", "triangle", "l1", "r1", "options",
                                                "create", "ps", "touchpad", "l3", "r3"))):
            print("pressed: the run starts now")
            return True
    print("FAIL nobody pressed a button")
    return False


PS4_BUTTONS = {"Square": (4, 0x10), "Cross": (4, 0x20), "Circle": (4, 0x40), "Triangle": (4, 0x80), "L1": (5, 0x01),
               "R1": (5, 0x02), "L2": (5, 0x04), "R2": (5, 0x08), "Share": (5, 0x10), "Options": (5, 0x20),
               "L3": (5, 0x40), "R3": (5, 0x80), "PS": (6, 0x01), "Touchpad click": (6, 0x02)}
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
    if not wait_for_press(ds):
        ds.close()
        return 1
    sent: dict[int, tuple[float, bytes]] = {}
    delays, mismatches, n = [], 0, 0
    pressed: set[str] = set()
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
                    mismatches += any(u[k] != w[k] for k in KEYS)
                    pressed |= {name for name, (byte, bit) in PS4_BUTTONS.items() if rep[1 + byte] & bit}
                    pressed |= {"D-pad"} if u["dpad"] != 8 else set()
                    pressed |= {"touch"} if u["touch"][0] else set()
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
    print("PASS" if mismatches == 0 else "FAIL", f"every field matched ({mismatches} mismatches)")
    print("inputs a game saw during the run:", ", ".join(sorted(pressed)) or "none")
    return (not ok_rate) + (mismatches != 0)


class XINPUT_GAMEPAD(ctypes.Structure):  # noqa: N801 - the Windows name
    _fields_ = [("wButtons", ctypes.c_ushort), ("bLeftTrigger", ctypes.c_ubyte), ("bRightTrigger", ctypes.c_ubyte),
                ("sThumbLX", ctypes.c_short), ("sThumbLY", ctypes.c_short), ("sThumbRX", ctypes.c_short),
                ("sThumbRY", ctypes.c_short)]


class XINPUT_STATE(ctypes.Structure):  # noqa: N801
    _fields_ = [("dwPacketNumber", ctypes.c_ulong), ("Gamepad", XINPUT_GAMEPAD)]


def live_xbox() -> int:
    """The real DualSense → xusb → a virtual Xbox pad → XInput (what an Xbox game calls). Every distinct state the
    DualSense produced must show up in XInput, and nothing XInput shows may be made up."""
    from dualsense_health.device import DualSense
    from dualsense_health.translator import xusb

    xi = ctypes.WinDLL("xinput1_4")
    pad = VirtualPad.open()
    time.sleep(1.0)
    slot = (pad.player() or 1) - 1
    print("PASS Windows gave the virtual Xbox pad player", slot + 1)
    ds = DualSense.open_first()
    if not wait_for_press(ds):
        ds.close()
        pad.close()
        return 1
    wanted, seen, n = set(), set(), 0
    buttons_seen = 0
    st = XINPUT_STATE()
    end = time.time() + LIVE_S
    try:
        while time.time() < end:
            s = ds.read_state(timeout_ms=50)
            if s is None:
                continue
            r = xusb.from_state(s)
            pad.update(r)
            n += 1
            wanted.add((r.buttons, r.left_trigger, r.right_trigger, r.lx, r.ly, r.rx, r.ry))
            buttons_seen |= r.buttons
            if xi.XInputGetState(slot, ctypes.byref(st)) == 0:
                g = st.Gamepad
                seen.add((g.wButtons, g.bLeftTrigger, g.bRightTrigger, g.sThumbLX, g.sThumbLY, g.sThumbRX,
                          g.sThumbRY))
    finally:
        ds.close()
        pad.update(xusb.XusbReport())
        pad.close()
    names = [n_ for n_, bit in (("A", xusb.A), ("B", xusb.B), ("X", xusb.X), ("Y", xusb.Y), ("LB", xusb.LEFT_SHOULDER),
                                ("RB", xusb.RIGHT_SHOULDER), ("Back", xusb.BACK), ("Start", xusb.START),
                                ("Guide", xusb.GUIDE), ("LS", xusb.LEFT_THUMB), ("RS", xusb.RIGHT_THUMB),
                                ("Up", xusb.DPAD_UP), ("Down", xusb.DPAD_DOWN), ("Left", xusb.DPAD_LEFT),
                                ("Right", xusb.DPAD_RIGHT)) if buttons_seen & bit]
    made_up = seen - wanted
    print(f"live xbox: {n} DualSense reports in {LIVE_S:.0f} s ({n / LIVE_S:.0f}/s); "
          f"{len(wanted)} different states sent, XInput showed {len(seen & wanted)} of them")
    print("buttons pressed during the run:", ", ".join(names) or "none")
    ok_seen = len(seen & wanted) >= 0.5 * len(wanted) and bool(seen)  # XInput is sampled: it can't see every one
    print("PASS" if ok_seen else "FAIL", "XInput follows the DualSense")
    print("PASS" if not made_up else "FAIL", f"XInput showed nothing we didn't send ({len(made_up)} made up)")
    return (not ok_seen) + bool(made_up)


def main() -> int:
    if "--live" in sys.argv and "--xbox" in sys.argv:
        fails = live_xbox()
        print("RESULT", "ALL PASS" if fails == 0 else f"{fails} FAILED")
        return 1 if fails else 0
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
