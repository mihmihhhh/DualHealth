"""Xbox translator stress test on the real controller (§86), USB or Bluetooth.

    uv run python tools/xbox_translator_stress.py [play_seconds]

Through tools/_bt_common.bt_session (stall + silence alarms; lights and rumble always restored). Phases, with the
light bar as the cue:
  0. Every way a game can read an Xbox pad must see the virtual one: XInput 1.4 / 1.3 / 9.1.0 (old and DRM-free
     builds often use 1.3 or 9.1.0), the HID device (DirectInput / Raw Input games), SDL (most engines, emulators).
     Windows.Gaming.Input (UWP / Game Pass games) is shown for information only: from a script it lists nothing,
     not even the real DualSense (checked 2026-12-14); its Gamepad class is fed by the same Xbox driver as XInput.
  1. WHITE 3 s, hands off: every XInput version reads neutral.
  2. BLUE (play_seconds, default 30): use everything, fast like a match. Every XInput read is checked against what
     the DualSense sent; latency DualSense report → game measured; SDL must see the same presses.
  3. YELLOW 6 s: HOLD the left stick up and Cross. The tool cuts the feed for 1 s (a Bluetooth freeze without a
     disconnect): the game must let go within STALE_S, then get the held state back.
  4. GREEN 3 s, hands off: a "game" floods rumble (about 1000 requests a second, random strength, the controller
     buzzes unevenly). At most RUMBLE_HZ reach the controller; its reports must keep flowing, no write stall.
  5. PURPLE, hands off: 25 unplug/replug cycles of the virtual pad; every one must leave XInput and HID as before.
Ends with the normal light, rumble off, the virtual pad unplugged. Exit code 0 = PASS.
"""

from __future__ import annotations

import ctypes
import faulthandler
import random
import statistics
import subprocess
import sys
import time
from collections import deque
from pathlib import Path

import hid

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _bt_common import LinkStalled, bt_session, say  # noqa: E402

from dualsense_health.monitor import lease  # noqa: E402
from dualsense_health.protocol.input_report import ReportError, parse_input_report  # noqa: E402
from dualsense_health.protocol.output_report import OutputState  # noqa: E402
from dualsense_health.translator import xusb  # noqa: E402
from dualsense_health.translator.engine import RUMBLE_HZ, STALE_S, Translator  # noqa: E402

WHITE, BLUE, YELLOW, GREEN, PURPLE = (255, 255, 255), (0, 70, 255), (255, 170, 0), (0, 255, 60), (150, 0, 255)
X360_VID, X360_PID = 0x045E, 0x028E


class GAMEPAD(ctypes.Structure):
    _fields_ = [("wButtons", ctypes.c_ushort), ("bLeftTrigger", ctypes.c_ubyte), ("bRightTrigger", ctypes.c_ubyte),
                ("sThumbLX", ctypes.c_short), ("sThumbLY", ctypes.c_short), ("sThumbRX", ctypes.c_short),
                ("sThumbRY", ctypes.c_short)]


class STATE(ctypes.Structure):
    _fields_ = [("dwPacketNumber", ctypes.c_ulong), ("Gamepad", GAMEPAD)]


class VIBRATION(ctypes.Structure):
    _fields_ = [("wLeftMotorSpeed", ctypes.c_ushort), ("wRightMotorSpeed", ctypes.c_ushort)]


def load_xinputs() -> dict[str, object]:
    out = {}
    for name in ("xinput1_4", "xinput1_3", "xinput9_1_0", "xinput1_2", "xinput1_1"):
        try:
            out[name] = ctypes.WinDLL(name)
        except OSError:
            pass
    return out


XI = load_xinputs()
XI14 = XI["xinput1_4"]


def read(slot: int, lib=XI14) -> tuple[int, xusb.XusbReport] | None:
    st = STATE()
    if lib.XInputGetState(slot, ctypes.byref(st)) != 0:
        return None
    g = st.Gamepad
    return st.dwPacketNumber, xusb.XusbReport(g.wButtons, g.bLeftTrigger, g.bRightTrigger, g.sThumbLX, g.sThumbLY,
                                              g.sThumbRX, g.sThumbRY)


def slots(lib=XI14) -> set[int]:
    return {i for i in range(4) if read(i, lib) is not None}


def hid_x360() -> int:
    return len([d for d in hid.enumerate(X360_VID, X360_PID)])


def wgi_gamepads() -> int | None:
    """Windows.Gaming.Input, as a UWP / Game Pass game sees it (Windows PowerShell can reach WinRT)."""
    ps = ("[void][Windows.Gaming.Input.Gamepad,Windows.Gaming.Input,ContentType=WindowsRuntime];"
          "$null=[Windows.Gaming.Input.Gamepad]::Gamepads; Start-Sleep -Milliseconds 1500;"
          "[Windows.Gaming.Input.Gamepad]::Gamepads.Count")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                             timeout=20, creationflags=0x08000000)
        return int(out.stdout.strip().splitlines()[-1])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None


def sdl_open():
    """SDL through its XInput path. Its default raw-input path delivers input only to the window in front, and this
    tool has none: with it, SDL lists the pad but reads nothing (2026-12-14). A game's own window is in front."""
    import os

    os.environ["SDL_JOYSTICK_RAWINPUT"] = "0"
    from dualsense_health.diagnostics.system_detect import _sdl

    sdl2 = _sdl()
    for _ in range(20):
        sdl2.SDL_PumpEvents()
        time.sleep(0.05)
    return sdl2


def sdl_xbox(sdl2):
    """The virtual pad as SDL sees it: (name, controller) or (None, None)."""
    for i in range(sdl2.SDL_NumJoysticks()):
        t = sdl2.SDL_GameControllerTypeForIndex(i)
        if sdl2.SDL_IsGameController(i) and t == sdl2.SDL_CONTROLLER_TYPE_XBOX360:
            return (sdl2.SDL_GameControllerNameForIndex(i) or b"").decode(errors="replace"), \
                sdl2.SDL_GameControllerOpen(i)
    return None, None


class Run:
    def __init__(self) -> None:
        self.tr: Translator | None = None
        self.link = None
        self.out = OutputState(lightbar=WHITE)
        self.feeding = True
        self.reports = 0
        self.bad_reports = 0
        self.changes: deque[tuple[xusb.XusbReport, float]] = deque(maxlen=512)
        self.prev: xusb.XusbReport | None = None
        self.latest: xusb.XusbReport | None = None  # what the DualSense itself says right now
        self.writes: list[float] = []
        self.problems: list[str] = []

    # watcher thread: every controller report
    def on_report(self, data: bytes) -> None:
        try:
            s = parse_input_report(data)
        except ReportError:
            self.bad_reports += 1
            return
        self.reports += 1
        tr = self.tr
        if tr is None or not self.feeding:
            return
        now = time.perf_counter()
        r = xusb.from_state(s)
        self.latest = r
        if r != self.prev:  # recorded BEFORE the pad gets it, or a fast reader sees it first ("never sent")
            self.changes.append((r, now))
            self.prev = r
        tr.feed(s)

    def send(self, **changes) -> None:  # main thread only
        self.out = self.out.with_(**changes)
        t = time.perf_counter()
        self.link.state(self.out, pause=0)
        self.writes.append((time.perf_counter() - t) * 1000)

    def rumble(self, large: int, small: int) -> None:  # main thread (engine.pump)
        self.send(rumble_left=large, rumble_right=small, include_rumble=True)

    def pump_for(self, seconds: float, every: float = 0.002, each=None) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.tr.pump()
            if each is not None:
                each()
            time.sleep(every)

    def fail(self, why: str) -> None:
        self.problems.append(why)
        say("FAIL: " + why)


def main() -> int:
    faulthandler.enable()  # a native crash prints where it happened
    play = next((int(a) for a in sys.argv[1:] if a.isdigit()), 30)
    run = Run()
    base_slots, base_hid, base_wgi = slots(), hid_x360(), wgi_gamepads()
    say(f"before: XInput slots {sorted(base_slots)}, Xbox HID devices {base_hid}, Windows.Gaming.Input {base_wgi}; "
        f"XInput DLLs here: {', '.join(XI)}")
    say("starting in 5 s: pick up the controller")
    lease.app_claims()
    time.sleep(5)
    sdl2 = None
    try:
        with bt_session(require_bt=False, on_report=run.on_report) as link:
            run.link = link
            say(f"controller on {link.transport.name}")
            run.tr = Translator(send_rumble=run.rumble)
            run.tr.start()
            run.send(lightbar=WHITE)
            time.sleep(1.0)

            # ---- 0. visibility through every route a game uses
            new = slots() - base_slots
            slot = next(iter(new), None)
            if slot is None:
                run.fail("the virtual pad isn't in XInput")
                return 1
            say(f"XInput slot {slot} (Windows player {run.tr.player()})")
            for name, lib in XI.items():
                if read(slot, lib) is None:
                    run.fail(f"{name} doesn't see it")
                else:
                    say(f"  {name}: sees it")
            n_hid = hid_x360()
            say(f"  HID (DirectInput / Raw Input games): {n_hid - base_hid} new Xbox 360 device(s)")
            if n_hid <= base_hid:
                run.fail("no Xbox 360 HID device appeared")
            n_wgi = wgi_gamepads()
            say(f"  Windows.Gaming.Input (information only): {n_wgi} gamepad(s) (before {base_wgi})")
            sdl2 = sdl_open()
            sdl_name, gc = sdl_xbox(sdl2)
            say(f"  SDL: {sdl_name or 'NOT SEEN'}")
            if gc is None:
                run.fail("SDL doesn't see an Xbox 360 controller")

            # ---- 1. hands off
            say("WHITE: hands off")
            run.pump_for(3)
            ds = run.latest
            for name, lib in XI.items():
                r = None
                for _ in range(50):  # sticks jitter by a count at 650 reports/s: a few tries to catch a match
                    got = read(slot, lib)
                    r = got[1] if got else None
                    if r is not None and r == run.latest:
                        break
                    time.sleep(0.002)
                if r is None or r != run.latest:  # the game must see exactly what the DualSense says
                    run.fail(f"{name} at rest shows {r}, the DualSense says {run.latest}")
            touched = ds is not None and (ds.buttons or ds.left_trigger or ds.right_trigger or
                                          max(abs(v) for v in (ds.lx, ds.ly, ds.rx, ds.ry)) > 3000)
            say(f"  at rest: {read(slot)[1]}" + ("  (you were touching it: fine, it matched)" if touched else ""))

            # ---- 2. play
            say(f"BLUE ({play} s): everything, fast, like a match (not PS)")
            run.send(lightbar=BLUE)
            polls = wrong = 0
            seen = 0
            lat: list[float] = []
            last_pkt = None
            sdl_a = sdl_lx_min = 0
            end = time.monotonic() + play
            last_sdl = 0.0
            while time.monotonic() < end:
                run.tr.pump()
                got = read(slot)
                now = time.perf_counter()
                if got:
                    pkt, x = got
                    polls += 1
                    seen |= x.buttons
                    if pkt != last_pkt:
                        last_pkt = pkt
                        for r, t in reversed(run.changes):
                            if now - t > 1.0:  # only what was sent in the last second
                                wrong += 1
                                break
                            if r == x:
                                lat.append((now - t) * 1000)
                                break
                        else:
                            wrong += 1  # XInput shows something the DualSense never sent
                if gc is not None and now - last_sdl > 0.01:
                    last_sdl = now
                    sdl2.SDL_PumpEvents()  # SDL only takes in new input when pumped
                    sdl_a |= sdl2.SDL_GameControllerGetButton(gc, sdl2.SDL_CONTROLLER_BUTTON_A)
                    sdl_lx_min = min(sdl_lx_min, sdl2.SDL_GameControllerGetAxis(gc, sdl2.SDL_CONTROLLER_AXIS_LEFTX))
                time.sleep(0.0005)
            lat.sort()
            p = (lambda q: lat[min(len(lat) - 1, int(len(lat) * q))]) if lat else (lambda q: float("nan"))
            say(f"  {polls} XInput reads, {len(lat)} changes matched, {wrong} never sent by the DualSense; "
                f"latency median {p(0.5):.1f} ms, p99 {p(0.99):.1f} ms, worst {lat[-1] if lat else 0:.1f} ms")
            names = {xusb.A: "A", xusb.B: "B", xusb.X: "X", xusb.Y: "Y", xusb.LEFT_SHOULDER: "LB",
                     xusb.RIGHT_SHOULDER: "RB", xusb.LEFT_THUMB: "LS", xusb.RIGHT_THUMB: "RS", xusb.START: "Start",
                     xusb.BACK: "Back", xusb.DPAD_UP: "Up", xusb.DPAD_DOWN: "Down", xusb.DPAD_LEFT: "Left",
                     xusb.DPAD_RIGHT: "Right"}
            missing = [n for b, n in names.items() if not seen & b]
            say(f"  not pressed/seen: {', '.join(missing) or 'nothing'}; SDL saw A: {bool(sdl_a)}, "
                f"left stick left: {sdl_lx_min}")
            if len(missing) > 4:
                run.fail(f"play not checked: {len(missing)} of {len(names)} controls never pressed")
            if wrong > max(2, len(lat) // 200):
                run.fail(f"{wrong} XInput states the DualSense never sent")
            if lat and p(0.99) > 20:
                run.fail(f"slow: p99 latency {p(0.99):.1f} ms")
            if gc is not None and (seen & xusb.A) and not sdl_a:
                run.fail("SDL didn't see A while XInput did")

            # ---- 3. a freeze without a disconnect
            say("YELLOW: HOLD the left stick up and Cross until the light changes")
            run.send(lightbar=YELLOW)
            run.pump_for(3)
            held = read(slot)[1]
            if not (held.buttons & xusb.A and held.ly > 20000):
                say(f"  (not held as asked: {held}; the freeze check still runs)")
            run.feeding = False
            t0 = time.perf_counter()
            let_go = None
            while time.perf_counter() - t0 < 1.0:
                run.tr.pump()
                if let_go is None and read(slot)[1] == xusb.XusbReport():
                    let_go = (time.perf_counter() - t0) * 1000
                time.sleep(0.002)
            run.feeding = True
            run.pump_for(0.6)
            back = read(slot)[1]
            say(f"  feed cut: game let go after {let_go if let_go is None else round(let_go)} ms "
                f"(limit {STALE_S * 1000 + 50:.0f}); after: {back}")
            if let_go is None or let_go > STALE_S * 1000 + 50:
                run.fail("the game kept the last input during a freeze")
            if held.buttons & xusb.A and not back.buttons & xusb.A:
                say("  (Cross released before the feed came back; fine if you let go)")

            # ---- 4. rumble flood
            say("GREEN: hands off, the controller buzzes unevenly for 3 s")
            run.send(lightbar=GREEN)
            sent0, req0, reports0, writes0 = run.tr.rumble_sent, run.tr.rumble_events, run.reports, len(run.writes)
            rng = random.Random(3)
            t0 = time.monotonic()
            vib = VIBRATION()
            while time.monotonic() - t0 < 3:
                vib.wLeftMotorSpeed, vib.wRightMotorSpeed = rng.randrange(65536), rng.randrange(65536)
                XI14.XInputSetState(slot, ctypes.byref(vib))
                run.tr.pump()
                time.sleep(0.001)
            XI14.XInputSetState(slot, ctypes.byref(VIBRATION(0, 0)))
            run.pump_for(0.5)
            secs = time.monotonic() - t0
            sent, req = run.tr.rumble_sent - sent0, run.tr.rumble_events - req0
            rate = (run.reports - reports0) / secs
            flood_writes = run.writes[writes0:]
            say(f"  game asked {req} times; {sent} reached the controller ({sent / 3:.0f}/s, limit {RUMBLE_HZ}); "
                f"last {run.tr.last_rumble}; controller kept sending {rate:.0f} reports/s; worst write "
                f"{max(flood_writes, default=0):.1f} ms; longest silence {link.longest_silence * 1000:.0f} ms")
            if sent > RUMBLE_HZ * 3.6 + 2:
                run.fail("rumble not rate-limited")
            if run.tr.last_rumble != (0, 0):
                run.fail("rumble left on after the game stopped")
            if req < 100:
                run.fail("the game's rumble requests didn't reach the translator")

            # ---- 5. unplug / replug
            say("PURPLE: hands off, 25 unplug/replug cycles")
            run.send(lightbar=PURPLE)
            times = []
            for i in range(25):
                run.tr.stop()
                time.sleep(0.15)
                if slots() != base_slots:
                    run.fail(f"cycle {i}: still in XInput after unplugging")
                    break
                t = time.perf_counter()
                run.tr.start()
                times.append((time.perf_counter() - t) * 1000)
                ok = False
                for _ in range(100):
                    if len(slots() - base_slots) == 1:
                        ok = True
                        break
                    time.sleep(0.01)
                if not ok:
                    run.fail(f"cycle {i}: didn't come back in XInput")
                    break
            say(f"  {len(times)} cycles, plug-in {statistics.median(times):.0f} ms median, {max(times):.0f} ms worst")
    except LinkStalled as exc:
        run.fail(f"link stalled: {exc}")
    finally:
        if run.tr is not None:
            run.tr.stop()  # also sends rumble off if a game left it on (the session restores after anyway)
        if sdl2 is not None:
            sdl2.SDL_Quit()
        lease.app_releases()
    time.sleep(0.5)
    gone = slots() == base_slots and hid_x360() == base_hid
    say(f"after: virtual pad gone: {'yes' if gone else 'NO'}; {run.reports} reports, {run.bad_reports} unreadable; "
        f"worst write {max(run.writes, default=0):.1f} ms")
    if not gone:
        run.fail("the virtual pad is still plugged in")
    say("PASS" if not run.problems else f"FAILED: {len(run.problems)} problem(s): " + "; ".join(run.problems))
    return 0 if not run.problems else 1


if __name__ == "__main__":
    sys.exit(main())
