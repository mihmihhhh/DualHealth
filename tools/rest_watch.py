"""Watchdog (§46): watch where the sticks rest for a while, passively, while the controller is used normally.

Every time a stick comes to rest (still, near the centre, for 0.5 s) the resting point is recorded; no hands-off test
is needed. Survives unplugging and switching between USB and Bluetooth (it simply reconnects). Shares the controller,
so DualHealth and games keep working meanwhile. Writes a running log and a final verdict.

Usage: uv run python tools/rest_watch.py [minutes=15] [log=/tmp/dsh_watch.txt]
"""

from __future__ import annotations

import math
import statistics
import sys
import time
from pathlib import Path

from dualsense_health.device import DeviceError, DualSense
from dualsense_health.protocol.constants import Transport

MINUTES = float(sys.argv[1]) if len(sys.argv) > 1 else 15
LOG = Path(sys.argv[2] if len(sys.argv) > 2 else "/tmp/dsh_watch.txt")
STILL_N = 125  # 0.5 s at 250 Hz (Bluetooth is similar)
STILL_PCT = 1.2
WARN_PCT = 2.0  # the old problem: right stick resting ~3 % off (126/124)


def pct(x: float, y: float) -> float:
    return math.hypot(x - 128, y - 128) / 127.5 * 100


def log(text: str) -> None:
    line = f"{time.strftime('%H:%M:%S')} {text}"
    print(line, flush=True)
    with LOG.open("a") as f:
        f.write(line + "\n")


class Rest:
    def __init__(self) -> None:
        self.win: list[tuple[int, int]] = []
        self.resting = False
        self.episodes: list[tuple[float, float]] = []

    def feed(self, x: int, y: int) -> None:
        self.win.append((x, y))
        if len(self.win) > STILL_N:
            self.win.pop(0)
        if len(self.win) < STILL_N:
            return
        mx = statistics.fmean(p[0] for p in self.win)
        my = statistics.fmean(p[1] for p in self.win)
        spread = max(math.hypot(p[0] - mx, p[1] - my) for p in self.win) / 127.5 * 100
        still = spread < STILL_PCT and pct(mx, my) < 25
        if still and not self.resting:
            self.episodes.append((mx, my))
        elif still and self.resting:
            self.episodes[-1] = (mx, my)  # follow the settled value while it keeps resting
        self.resting = still


def main() -> None:
    LOG.write_text("")
    log(f"watching the sticks' resting points for {MINUTES:g} min (use the controller normally; USB or Bluetooth)")
    sticks = {"left": Rest(), "right": Rest()}
    end = time.monotonic() + MINUTES * 60
    next_note = time.monotonic() + 60
    ds = None
    transport = ""
    while time.monotonic() < end:
        if ds is None:
            try:
                ds = DualSense.open_first()
                t = "Bluetooth" if ds.transport is Transport.BLUETOOTH else "USB"
                if t != transport:
                    log(f"connected over {t}")
                    transport = t
                for r in sticks.values():
                    r.win.clear()
                    r.resting = False
            except (DeviceError, OSError, ValueError):
                ds = None
                time.sleep(1)
                continue
        try:
            s = ds.read_state(timeout_ms=200)
        except (DeviceError, OSError, ValueError):
            log("controller disconnected; waiting for it to come back")
            try:
                ds.close()
            except Exception:  # noqa: BLE001
                pass
            ds = None
            continue
        if s is not None:
            sticks["left"].feed(s.left_x, s.left_y)
            sticks["right"].feed(s.right_x, s.right_y)
        if time.monotonic() >= next_note:
            next_note += 60
            parts = []
            for side, r in sticks.items():
                if r.episodes:
                    x, y = r.episodes[-1]
                    parts.append(f"{side} last rest {x:.1f}/{y:.1f} ({pct(x, y):.1f}%), {len(r.episodes)} rests")
            log("  " + ("; ".join(parts) or "no rests seen yet"))
    if ds is not None:
        ds.close()
    log("RESULT")
    flagged = False
    for side, r in sticks.items():
        if not r.episodes:
            log(f"  {side}: no resting moments seen")
            continue
        offs = [pct(x, y) for x, y in r.episodes]
        mx = statistics.fmean(x for x, _ in r.episodes)
        my = statistics.fmean(y for _, y in r.episodes)
        worst = sorted(offs)[-2] if len(offs) >= 6 else max(offs)  # one odd moment (thumb resting) isn't drift
        if len(offs) < 3:  # one or two rests say where it happened to stop, not where it tends to
            log(f"  {side}: only {len(offs)} rest(s), average {mx:.1f}/{my:.1f}: not enough to judge "
                "(use the stick a bit more, or run tools/centre_return.py)")
            continue
        bad = pct(mx, my) >= WARN_PCT or worst >= 2 * WARN_PCT
        flagged |= bad
        log(f"  {side}: {len(offs)} rests, average {mx:.1f}/{my:.1f} ({pct(mx, my):.1f}% off), worst {worst:.1f}% "
            f"→ {'DRIFTING AGAIN' if bad else 'holding'}")
    log("VERDICT: " + ("the old problem is back" if flagged else "the fix is holding"))


if __name__ == "__main__":
    main()
