"""Centre return test on the real controller (§46): push a stick to the edge and let go, several times, in different
directions; see where it lands each time. Same spot every time = calibration can fix it; different spots = a worn
centring spring (calibration can only aim at the average).

Usage: uv run python tools/centre_return.py [seconds=25] [left|right|both]
Read-only: nothing is written to the controller.
"""

from __future__ import annotations

import sys
import time

from dualsense_health.device import DualSense
from dualsense_health.diagnostics.sticks import REST_CENTRE, analyse_returns

SECONDS = float(next((a for a in sys.argv[1:] if a[0].isdigit()), 25))
SIDES = [s for s in ("left", "right") if s in sys.argv[1:]] or ["left", "right"]


def main() -> None:
    ds = DualSense.open_first()
    print(f"For {SECONDS:g} s: push the {' and '.join(SIDES)} stick(s) to the edge and LET GO (don't guide it back),")
    print("about 8 times each, in different directions. Pause ~1 s between flicks.\n")
    pts = {s: [] for s in SIDES}
    end = time.monotonic() + SECONDS
    last_print = 0.0
    while time.monotonic() < end:
        s = ds.read_state(timeout_ms=100)
        if s is None:
            continue
        for side in SIDES:
            pts[side].append((getattr(s, f"{side}_x"), getattr(s, f"{side}_y")))
        if time.monotonic() - last_print > 1:
            last_print = time.monotonic()
            done = {side: analyse_returns(p).releases for side, p in pts.items()}
            print(f"  {end - time.monotonic():4.0f} s left · releases so far: "
                  + ", ".join(f"{k} {v}" for k, v in done.items()), flush=True)
    ds.close()
    print()
    for side, p in pts.items():
        r = analyse_returns(p)
        print(f"{side.upper()}: {r.verdict.value}")
        print("  " + r.summary(f"The {side} stick"))
        for i, (x, y) in enumerate(r.landings, 1):
            print(f"    landing {i}: {x:6.1f}, {y:6.1f}   ({x - REST_CENTRE:+.1f}, {y - REST_CENTRE:+.1f} counts)")


if __name__ == "__main__":
    main()
