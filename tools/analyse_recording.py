"""Run every diagnostic over a recorded session and print a plain report.

Usage: uv run python tools/analyse_recording.py recordings/<name>.dsr
"""

from __future__ import annotations

import math
import statistics as st
import sys

from dualsense_health.diagnostics.buttons import ButtonTracker
from dualsense_health.diagnostics.sticks import analyse_circularity, analyse_rest
from dualsense_health.diagnostics.triggers import analyse_trigger
from dualsense_health.protocol.input_report import parse_input_report
from dualsense_health.sim.device import load_recording

AT_REST = 6  # counts from 128: stick considered released
EDGE = 0.85


def releases(frames, side):
    """Rest points after each release, with the direction the stick came back from."""
    out = []
    pushed_dir = None
    rest_run = []
    for ts, s in frames:
        x, y = (s.left_x, s.left_y) if side == "left" else (s.right_x, s.right_y)
        r = math.hypot((x - 128) / 127.5, (y - 128) / 127.5)
        if r > EDGE:
            ang = (math.degrees(math.atan2(-(y - 128), x - 128)) + 360) % 360
            pushed_dir = ang
            if rest_run:
                rest_run = []
        elif abs(x - 128) <= AT_REST + 4 and abs(y - 128) <= AT_REST + 4:
            rest_run.append((ts, x, y))
            if pushed_dir is not None and len(rest_run) == 60:  # 240 ms settled
                xs = [p[1] for p in rest_run[20:]]
                ys = [p[2] for p in rest_run[20:]]
                out.append((pushed_dir, st.fmean(xs), st.fmean(ys)))
                pushed_dir = None
        else:
            rest_run = []
    return out


def main(path: str) -> None:
    raw = load_recording(path)
    frames = [(ts, parse_input_report(r)) for ts, r in raw]
    dur = frames[-1][0] - frames[0][0]
    seqs = [s.seq for _, s in frames]
    dropped = sum((b - a) % 256 - 1 for a, b in zip(seqs, seqs[1:], strict=False) if (b - a) % 256 != 1)
    print(f"{len(frames)} reports over {dur:.1f} s (~{len(frames) / dur:.0f} Hz), dropped {dropped}")

    tr = ButtonTracker()
    for ts, s in frames:
        tr.feed(s, ts)
    print("\nBUTTONS")
    for name, b in sorted(tr.snapshot().items()):
        flag = "  ⚠️ BOUNCE" if b.chatter else ""
        flag += "  ⚠️ TOO SHORT" if b.too_short else ""
        print(f"  {name:12s} ×{b.presses:<3d} avg {b.mean_ms:5.0f} ms  longest {b.longest_ms:5.0f} ms{flag}")

    for side in ("left", "right"):
        pts = [(s.left_x, s.left_y) if side == "left" else (s.right_x, s.right_y) for _, s in frames]
        c = analyse_circularity(pts)
        print(f"\n{side.upper()} STICK")
        print(f"  range: coverage {c.coverage_pct:.0f}%, circularity error {c.error_pct:.1f}%, min reach "
              f"{c.min_radius:.2f} near {c.weakest_angle_deg}° → {c.verdict.value}")
        rel = releases(frames, side)
        if rel:
            print(f"  {len(rel)} releases; where it settled (by the direction it came back from):")
            for ang, x, y in rel:
                r = analyse_rest([(round(x), round(y))])
                print(f"    from {ang:5.0f}° → X {x:6.1f} Y {y:6.1f}  ({r.offset_pct:.1f}% {r.direction})")
            xs, ys = [r[1] for r in rel], [r[2] for r in rel]
            print(f"  spread of rest points: X {min(xs):.0f}–{max(xs):.0f}, Y {min(ys):.0f}–{max(ys):.0f}; "
                  f"average X {st.fmean(xs):.1f} Y {st.fmean(ys):.1f}")

    print("\nTRIGGERS")
    for t in ("l2", "r2"):
        r = analyse_trigger([(getattr(s, t), getattr(s.buttons, t)) for _, s in frames], t.upper())
        print(f"  {r.summary()}")
    touches = sum(1 for _, s in frames if any(p.active for p in s.touch))
    print(f"\nTOUCHPAD: finger on the pad in {touches} reports")
    print(f"BATTERY: {frames[-1][1].battery_label} ({frames[-1][1].charging.name.lower()})")


if __name__ == "__main__":
    main(sys.argv[1])
