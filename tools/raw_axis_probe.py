"""What is a stick axis REALLY reading inside the controller? (§52)

The controller only reports 0..255 after applying its calibration, so an axis stuck at 0 could be a broken sensor
(raw reading at the floor) or just a calibration that maps a normal reading to 0. This probe tells them apart without
hands: it TEMPORARILY rewrites the calibration of one axis to a known mapping, raw = K + (out − 128) × K / 127.5
(edge 0, centre K, other edge 2K), reads the output, and works the raw value back out. Then it restores the exact
original values and checks they read back.

Safety: refuses unless the permanent memory reports LOCKED (then every calibration write is temporary: a restart
drops it). USB only. Nothing permanent is written. Reference check: the same probe on a healthy axis must land near
that axis's stored centre.

Usage: uv run python tools/raw_axis_probe.py [axis ...]     (axes: LX LY RX RY; default all four)
"""

from __future__ import annotations

import statistics
import sys
import time

from dualsense_health.device import DualSense, discover
from dualsense_health.diagnostics.fine_centre import AXES
from dualsense_health.protocol.calibration import NvsStatus
from dualsense_health.protocol.constants import Transport

OUT = {"LX": "left_x", "LY": "left_y", "RX": "right_x", "RY": "right_y"}


def say(t: str) -> None:
    print(time.strftime("%H:%M:%S"), t, flush=True)


def sample(ds: DualSense, attr: str, n: int = 120) -> list[int]:
    t_end = time.monotonic() + 0.25  # let the new mapping take effect, drop stale reports
    while time.monotonic() < t_end:
        ds.read_state(50)
    out = []
    while len(out) < n:
        s = ds.read_state(200)
        if s is not None:
            out.append(getattr(s, attr))
    return out


def probe(ds: DualSense, original: dict[str, int], axis: str, k: int) -> tuple[float, int, int, list[float]]:
    c, neg, pos = AXES[axis]
    test = dict(original, **{neg: 0, c: k, pos: 2 * k})
    ds.write_calibration_values(test)
    vals = sample(ds, OUT[axis])
    raws = [k + (v - 128) * k / 127.5 for v in vals]
    return statistics.fmean(vals), min(vals), max(vals), raws


def main() -> None:
    axes = [a.upper() for a in sys.argv[1:]] or ["LX", "LY", "RX", "RY"]
    usb = [d for d in discover() if d.transport is Transport.USB]
    if not usb:
        raise SystemExit("needs the suspect controller on USB")
    ds = DualSense(usb[0])
    try:
        nvs = ds.nvs_status()
        if nvs is not NvsStatus.LOCKED:
            raise SystemExit(f"permanent memory is {nvs.value}, not locked: refusing (a write could become permanent)")
        original = ds.read_calibration_values()
        if not original:
            raise SystemExit("couldn't read the calibration values")
        say(f"MAC {ds.mac_address()}  original {original}")
        base = {a: statistics.fmean(sample(ds, OUT[a])) for a in OUT}
        say("resting output now: " + ", ".join(f"{a} {v:.1f}" for a, v in base.items()))
        try:
            for axis in axes:
                mean, lo, hi, raws = probe(ds, original, axis, 2048)  # whole range, ~16 raw counts per step
                est = statistics.fmean(raws)
                line = f"{axis}: wide map out {mean:.1f} [{lo}..{hi}] -> raw ≈ {est:.0f}"
                k = max(16, min(2048, int(est) + 64)) if est < 1900 else None
                if k is not None and k < 2048:  # zoom in for resolution (raw must stay inside 0..2k)
                    mean2, lo2, hi2, raws2 = probe(ds, original, axis, k)
                    est = statistics.fmean(raws2)
                    line += (f"; zoom K={k} out {mean2:.1f} [{lo2}..{hi2}] -> raw ≈ {est:.1f} "
                             f"(noise {max(raws2) - min(raws2):.1f} raw)")
                c, neg, pos = AXES[axis]
                line += f"   stored: edge {original[neg]}, centre {original[c]}, edge {original[pos]}"
                say(line)
        finally:
            ds.write_calibration_values(original)
            back = ds.read_calibration_values()
            say("restored, values read back " + ("IDENTICAL" if back == original else f"DIFFERENT: {back}"))
            after = {a: statistics.fmean(sample(ds, OUT[a])) for a in OUT}
            say("resting output after: " + ", ".join(f"{a} {v:.1f}" for a, v in after.items()))
            say(f"permanent memory still {ds.nvs_status().value}")
    finally:
        ds._dev.close()  # no output report on the way out


if __name__ == "__main__":
    main()
