"""Xbox translator on the real controller (§85): DualSense → virtual Xbox 360 pad (ViGEmBus) → read back through
XInput, exactly what an Xbox-only game sees.

    uv run python tools/xbox_translator_check.py [seconds] [--rumble]

1. Hands off (3 s): the virtual pad appears in XInput, nothing pressed, sticks near centre.
2. Your turn (default 40 s): press every button except PS (PS = Xbox Guide, it may open the Game Bar), move both
   sticks round the edge, pull both triggers. Every XInput read is compared with what the DualSense sent.
3. --rumble: the "game" asks for rumble (big motor, then small) for about 1.5 s each; it must reach the DualSense.

Needs ViGEmBus already installed (it never installs anything). The background tracker lets go meanwhile (lease).
Always: virtual pad unplugged, rumble off, controller closed.
"""

from __future__ import annotations

import ctypes
import sys
import threading
import time

from dualsense_health.device import DualSense
from dualsense_health.monitor import lease
from dualsense_health.protocol.input_report import ReportError, parse_input_report
from dualsense_health.translator import xusb
from dualsense_health.translator.engine import Translator


class GAMEPAD(ctypes.Structure):
    _fields_ = [("wButtons", ctypes.c_ushort), ("bLeftTrigger", ctypes.c_ubyte), ("bRightTrigger", ctypes.c_ubyte),
                ("sThumbLX", ctypes.c_short), ("sThumbLY", ctypes.c_short), ("sThumbRX", ctypes.c_short),
                ("sThumbRY", ctypes.c_short)]


class STATE(ctypes.Structure):
    _fields_ = [("dwPacketNumber", ctypes.c_ulong), ("Gamepad", GAMEPAD)]


class VIBRATION(ctypes.Structure):
    _fields_ = [("wLeftMotorSpeed", ctypes.c_ushort), ("wRightMotorSpeed", ctypes.c_ushort)]


xinput = ctypes.WinDLL("xinput1_4")
NAMES = {xusb.A: "A(Cross)", xusb.B: "B(Circle)", xusb.X: "X(Square)", xusb.Y: "Y(Triangle)", xusb.LEFT_SHOULDER: "LB",
         xusb.RIGHT_SHOULDER: "RB", xusb.LEFT_THUMB: "LS", xusb.RIGHT_THUMB: "RS", xusb.START: "Start",
         xusb.BACK: "Back", xusb.GUIDE: "Guide", xusb.DPAD_UP: "Up", xusb.DPAD_DOWN: "Down", xusb.DPAD_LEFT: "Left",
         xusb.DPAD_RIGHT: "Right"}


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def read_xinput(index: int) -> xusb.XusbReport | None:
    st = STATE()
    if xinput.XInputGetState(index, ctypes.byref(st)) != 0:
        return None
    g = st.Gamepad
    return xusb.XusbReport(g.wButtons, g.bLeftTrigger, g.bRightTrigger, g.sThumbLX, g.sThumbLY, g.sThumbRX, g.sThumbRY)


WHITE, BLUE, GREEN = (255, 255, 255), (0, 70, 255), (0, 255, 60)  # light-bar cues: hands off / your turn / rumble


def cue(ds, send_lock, colour) -> None:
    with send_lock:
        ds.send(ds.output.with_(lightbar=colour))


def connected_slots() -> set[int]:
    return {i for i in range(4) if read_xinput(i) is not None}


def main() -> int:
    seconds = next((int(a) for a in sys.argv[1:] if a.isdigit()), 40)
    rumble_test = "--rumble" in sys.argv
    before = connected_slots()
    lease.app_claims()
    time.sleep(2)
    ds = DualSense.open_first()
    send_lock = threading.Lock()

    def send_rumble(large, small):  # the driver's thread
        with send_lock:
            ds.send(ds.output.with_(rumble_left=large, rumble_right=small))

    tr = Translator(send_rumble=send_rumble)
    ok = True
    try:
        log("controller on", ds.transport.name)
        tr.start()
        time.sleep(0.5)
        slot = next(iter(connected_slots() - before), None)
        log(f"virtual Xbox pad: Windows player {tr.player()}, XInput slot {slot} (other pads before: {sorted(before)})")
        if slot is None:
            log("FAIL: the virtual pad didn't appear in XInput")
            return 1
        state = {"last": None, "n": 0}
        stop = threading.Event()

        def reader():
            while not stop.is_set():
                raw = ds.read_raw(100)
                if raw is None:
                    continue
                try:
                    s = parse_input_report(raw)
                except ReportError:
                    continue
                tr.feed(s, time.monotonic())
                state["last"] = s
                state["n"] += 1

        th = threading.Thread(target=reader, daemon=True)
        th.start()

        # 1. hands off
        cue(ds, send_lock, WHITE)
        time.sleep(3)
        x = read_xinput(slot)
        log(f"hands off: XInput {x}")
        off_centre = x is not None and max(abs(v) for v in (x.lx, x.ly, x.rx, x.ry)) > 2000
        if x is None or x.buttons or x.left_trigger or x.right_trigger or off_centre:
            log("WARN: not neutral at rest (a button held, or a stick resting off centre)")

        # 2. your turn: compare XInput with the mapping of what the DualSense sent
        log(f"YOUR TURN ({seconds} s): every button except PS, both sticks round the edge, both triggers")
        cue(ds, send_lock, BLUE)
        seen = 0
        lx = [0, 0]
        ly = [0, 0]
        rx = [0, 0]
        ry = [0, 0]
        lt = rt = 0
        polls = mismatches = 0
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            x = read_xinput(slot)
            s = state["last"]
            if x is not None and s is not None:
                polls += 1
                want = xusb.from_state(s)
                if x != want and x != tr._pad._last:  # mid-update: XInput may be one report behind the latest read
                    mismatches += 1
                seen |= x.buttons
                lx = [min(lx[0], x.lx), max(lx[1], x.lx)]
                ly = [min(ly[0], x.ly), max(ly[1], x.ly)]
                rx = [min(rx[0], x.rx), max(rx[1], x.rx)]
                ry = [min(ry[0], x.ry), max(ry[1], x.ry)]
                lt, rt = max(lt, x.left_trigger), max(rt, x.right_trigger)
            time.sleep(0.004)
        missing = [n for b, n in NAMES.items() if not seen & b and b != xusb.GUIDE]
        log(f"XInput saw: {', '.join(n for b, n in NAMES.items() if seen & b)}")
        log(f"not seen: {', '.join(missing) or 'nothing'}")
        log(f"sticks L x{lx} y{ly}  R x{rx} y{ry}   triggers LT {lt} RT {rt}")
        log(f"{polls} XInput reads, {mismatches} that differed from the DualSense ({state['n']} DualSense reports, "
            f"{tr.updates_failed} failed updates)")
        ok = not missing and mismatches <= polls // 100 and lt == 255 and rt == 255

        # 3. rumble from the "game"
        if rumble_test:
            cue(ds, send_lock, GREEN)
            for name, vib in (("big motor", VIBRATION(65535, 0)), ("small motor", VIBRATION(0, 65535))):
                log(f"RUMBLE: the game asks for the {name}")
                xinput.XInputSetState(slot, ctypes.byref(vib))
                time.sleep(1.5)
                xinput.XInputSetState(slot, ctypes.byref(VIBRATION(0, 0)))
                time.sleep(0.8)
            log(f"rumble requests that reached the translator: {tr.rumble_events}; last {tr.last_rumble}")
            ok = ok and tr.rumble_events >= 2 and tr.last_rumble == (0, 0)
        stop.set()
        th.join(1)
    finally:
        tr.stop()
        try:
            ds.send(ds.output.with_(rumble_left=0, rumble_right=0, lightbar=None))  # lights back to normal
        finally:
            ds.close()
            lease.app_releases()
        time.sleep(0.5)
        log(f"virtual pad unplugged: {'yes' if connected_slots() <= before else 'NO'}")
    log("PASS" if ok else "CHECK THE LINES ABOVE")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
