"""Stress the "Will games see it?" checker on the real controller (§45).

Runs the layer checker N times in a row as separate processes (like N games starting), while this process holds the
controller open and keeps reading it the way DualHealth does, and reports: every layer's result per run, run time,
and whether our own reading was ever interrupted. Then once more with the old EXCLUSIVE open, to show what games saw
before the shared-access fix.

Usage: uv run python tools/games_stress.py [runs]
"""

from __future__ import annotations

import collections
import json
import subprocess
import sys
import threading
import time

import dualsense_health  # noqa: F401  (UTF-8 output on Windows, §70)

RUNS = int(sys.argv[1]) if len(sys.argv) > 1 else 20


def checker() -> tuple[dict[str, str], float]:
    t = time.monotonic()
    out = subprocess.run([sys.executable, "-m", "dualsense_health.diagnostics.system_detect"], capture_output=True,
                         text=True, timeout=60).stdout
    layers = {}
    for line in out.splitlines():
        try:
            m = json.loads(line)
        except ValueError:
            continue
        if "layer" in m:
            layers[m["layer"]] = m["status"]
    return layers, time.monotonic() - t


def main() -> None:
    import ctypes

    import hid

    from dualsense_health.device import DualSense, share_with_games

    print("shared access:", share_with_games())
    ds = DualSense.open_first()
    reads, gaps = [0], [0.0]
    stop = threading.Event()

    def reader() -> None:
        last = time.monotonic()
        while not stop.is_set():
            if ds.read_raw(timeout_ms=100) is not None:
                reads[0] += 1
                now = time.monotonic()
                gaps[0] = max(gaps[0], now - last)
                last = now

    th = threading.Thread(target=reader, daemon=True)
    th.start()
    tally = collections.Counter()
    times = []
    t0, r0 = time.monotonic(), reads[0]
    for i in range(RUNS):
        layers, dt = checker()
        times.append(dt)
        for k, v in layers.items():
            tally[(k, v)] += 1
        print(f"  run {i + 1:2}: {dt:4.2f} s  " + "  ".join(f"{k}={v}" for k, v in layers.items()))
    rate = (reads[0] - r0) / (time.monotonic() - t0)
    stop.set()
    th.join(1)
    print(f"{RUNS} runs: {min(times):.2f}–{max(times):.2f} s each; results: "
          + ", ".join(f"{k} {v} ×{n}" for (k, v), n in sorted(tally.items())))
    print(f"our reading meanwhile: {rate:.0f} reports/s, longest gap {gaps[0] * 1000:.0f} ms")
    ds.close()

    if sys.platform != "darwin":  # the exclusive open only ever existed on macOS (Windows HID opens are shared)
        return
    # before the fix: the old exclusive open
    lib = ctypes.CDLL(hid.__file__)
    lib.hid_darwin_set_open_exclusive.argtypes = [ctypes.c_int]
    lib.hid_darwin_set_open_exclusive(1)
    import dualsense_health.device as dev

    real = dev.share_with_games
    dev.share_with_games = lambda: False
    ds = DualSense.open_first()
    layers, _ = checker()
    print("with the OLD exclusive open, games saw:", layers)
    ds.close()
    dev.share_with_games = real


if __name__ == "__main__":
    main()
