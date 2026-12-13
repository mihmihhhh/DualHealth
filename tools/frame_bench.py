"""How smooth is every page? Real window (not offscreen) on a simulated controller that keeps moving.

    uv run python tools/frame_bench.py [seconds_per_page] [out.json]

Per page it records every window frame (each UpdateRequest = repaint + flush, the thing that reaches the screen):
    fps         frames per second actually drawn
    gap_p95/max time between frames (16.7 ms = 60 fps; > 25 ms is a visible hitch)
    paint_p95/max how long one frame took to draw (must stay well under 16.7 ms)
    stall_max   the longest the event loop was blocked (anything > 25 ms is felt)
plus the page switch itself (the first half second after selecting a page).

Opens a visible window for about a minute; uses the simulator's own data folder, never makes a sound.
"""

from __future__ import annotations

import json
import math
import os
import sys
import time

os.environ["QT_QPA_PLATFORM"] = os.environ.get("BENCH_QPA", "cocoa" if sys.platform == "darwin" else "windows")
os.environ["DSH_REDUCED_MOTION"] = "0"
os.environ.setdefault("DSH_SILENT", "1")
os.environ.setdefault("DSH_NO_AUTOSCALE", "1")

from PySide6.QtCore import QEvent, QObject, Qt, QTimer  # noqa: E402

from dualsense_health.sim.driver import AppDriver  # noqa: E402
from dualsense_health.ui.main_window import PAGES  # noqa: E402


class Frames(QObject):
    """Wraps every UpdateRequest of the main window: its time and how long drawing it took."""

    def __init__(self, window) -> None:
        super().__init__()
        self.window = window
        self.frames: list[tuple[float, float]] = []
        self.stalls: list[float] = []
        self._inside = False
        self._tick = QTimer(timerType=Qt.TimerType.PreciseTimer, interval=2)
        self._last = time.perf_counter()
        self._tick.timeout.connect(self._on_tick)
        self._tick.start()

    def _on_tick(self) -> None:
        now = time.perf_counter()
        self.stalls.append(now - self._last)
        self._last = now

    def eventFilter(self, obj, ev) -> bool:  # noqa: N802
        ours = obj is self.window or obj is self.window.windowHandle()
        if ev.type() == QEvent.Type.UpdateRequest and not self._inside and ours:
            self._inside = True
            t0 = time.perf_counter()
            obj.event(ev)
            self.frames.append((t0, time.perf_counter() - t0))
            self._inside = False
            return True
        return False

    def take(self) -> tuple[list, list]:
        f, s = self.frames, self.stalls
        self.frames, self.stalls = [], []
        return f, s


def pct(xs: list[float], p: float) -> float:
    if not xs:
        return 0.0
    xs = sorted(xs)
    return xs[min(len(xs) - 1, math.ceil(p / 100 * len(xs)) - 1)]


def summary(frames, stalls, seconds: float) -> dict:
    times = [t for t, _ in frames]
    gaps = [(b - a) * 1000 for a, b in zip(times, times[1:], strict=False)]
    paints = [d * 1000 for _, d in frames]
    return {
        "fps": round(len(frames) / seconds, 1),
        "gap_p50": round(pct(gaps, 50), 1), "gap_p95": round(pct(gaps, 95), 1), "gap_max": round(max(gaps or [0]), 1),
        "hitches": sum(g > 25 for g in gaps),
        "paint_p50": round(pct(paints, 50), 2), "paint_p95": round(pct(paints, 95), 2),
        "paint_max": round(max(paints or [0]), 1),
        "stall_max": round(max(stalls or [0]) * 1000, 1),
    }


def keep_moving(d: AppDriver, t: float) -> None:
    """Sticks circling, triggers breathing, a button now and then: every live view has something to draw."""
    sim = d.sim
    a = t * 2.4
    sim.move_stick("left", math.cos(a), math.sin(a))
    sim.move_stick("right", math.cos(-a * 0.7), math.sin(-a * 0.7))
    sim.set_triggers(int(127 + 127 * math.sin(t * 3)), int(127 + 127 * math.cos(t * 3)))
    if int(t * 4) % 6 == 0:
        sim.hold("square")
    else:
        sim.release("square")


def run(seconds: float) -> dict:
    """Driven by the real event loop (app.exec), so the frames are paced exactly as in normal use."""
    d = AppDriver("healthy", size=(1280, 800))
    win = d.window
    win.raise_()
    win.activateWindow()
    from dualsense_health.ui.activity import FRONT, activity

    activity().compute = lambda: FRONT  # measured as if you were looking at it, even when another app has focus
    activity().force(FRONT)
    frames = Frames(win)
    win.windowHandle().installEventFilter(frames)
    win.installEventFilter(frames)
    t0 = time.monotonic()
    mover = QTimer(timerType=Qt.TimerType.PreciseTimer, interval=8)
    mover.timeout.connect(lambda: keep_moving(d, time.monotonic() - t0))
    mover.start()
    screen = win.screen()
    out = {"refresh_hz": round(screen.refreshRate(), 1), "screen": screen.name(), "pages": {}}
    only = os.environ.get("BENCH_PAGES")  # e.g. "History,Help": a subset, in that order
    order = [n.strip() for n in only.split(",")] if only else list(PAGES)

    def select(i: int) -> None:
        if i == len(order):
            d.app.quit()
            return
        frames.take()
        win.nav.select(PAGES.index(order[i]))
        QTimer.singleShot(500, lambda: settled(i))

    def settled(i: int) -> None:
        sw = summary(*frames.take(), 0.5)
        QTimer.singleShot(int(seconds * 1000), lambda: done(i, sw))

    def done(i: int, sw: dict) -> None:
        out["pages"][order[i]] = {"switch": sw, "steady": summary(*frames.take(), seconds)}
        print(f"{order[i]:15}", out["pages"][order[i]]["steady"], "| switch", sw, flush=True)
        select(i + 1)

    QTimer.singleShot(2000, lambda: select(0))  # the opening bloom settles first
    d.app.exec()
    mover.stop()
    win.removeEventFilter(frames)
    win.windowHandle().removeEventFilter(frames)
    d.close()
    return out


if __name__ == "__main__":
    secs = float(sys.argv[1]) if len(sys.argv) > 1 else 4.0
    res = run(secs)
    if len(sys.argv) > 2:
        with open(sys.argv[2], "w") as f:
            json.dump(res, f, indent=1)
    print(json.dumps({"refresh_hz": res["refresh_hz"], "screen": res["screen"]}))
