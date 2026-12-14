"""Render the opening titles frame by frame, offscreen, on a FAKE clock (no screen capture, no real-time pacing).

    QT_QPA_PLATFORM=offscreen uv run python tools/render_intro_frames.py OUT_DIR [--mode dark|light] [--fps 30]
                                                                       [--dur 7.2] [--size 1280x720]

Writes OUT_DIR/f0000.png ...; the intro's own _tick() and paintEvent run exactly as in the app, only time.monotonic is
replaced. The 3D page's lines under the titles (which the app's bg.js draws) are emulated with the Qt renderer at the
page's strength, as they show through the lifting cover. Prints the per-frame paint cost (ms) of the overlay itself.
Works on any revision of the app (it only uses IntroOverlay and WaveRenderer): old and new can be compared.
"""

from __future__ import annotations

import argparse
import statistics
import sys
import time
from pathlib import Path

from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication, QWidget

from dualsense_health.ui import intro, theme, waves
from dualsense_health.ui.ambient import WaveRenderer


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--mode", default="dark")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--dur", type=float, default=7.2)
    ap.add_argument("--size", default="1280x720")
    a = ap.parse_args()
    w, h = (int(v) for v in a.size.split("x"))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    app = QApplication.instance() or QApplication([])
    theme.apply(app, a.mode)
    clock = [1000.0]
    time.monotonic = lambda: clock[0]  # the fake clock (the intro reads time.monotonic through the time module)

    host = QWidget()
    host.resize(w, h)
    host._t0 = clock[0]
    o = intro.IntroOverlay(host)
    o._syncing = False
    o._t0 = o._wave_t0 = host._t0 = clock[0]
    o._art_for()
    page = WaveRenderer(gain=1.0)
    img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    cost: list[float] = []
    n = int(a.dur * a.fps)
    for i in range(n):
        clock[0] = 1000.0 + i / a.fps
        o._tick()
        if o._done:
            break
        t = o.elapsed()
        if o._handed is not None and o._handoff_at is None:
            o.begin_dissolve()  # the page answered at once
        img.fill(QColor(theme.BG))
        fill = 1.0 if o._handoff_at is None else 1.0 - intro._smooth(o._since_handoff(t) / intro.FILL_OUT_S)
        if o._skip_at is not None:
            fill = o._veil(t)
        pal = o._art.pal
        # the page's own copy of the lines (always on under the cover), visible as the cover lifts
        q = QPainter(img)
        page.paint(q, w, h, 1.0, 0, o._art.band_top, o.wave_time(), pal["page"] * (1.0 - fill))
        q.end()
        t0 = time.perf_counter()
        o.render(img)
        cost.append((time.perf_counter() - t0) * 1000)
        img.save(str(out / f"f{i:04d}.png"))
    if cost:
        srt = sorted(cost)
        print(f"frames {len(cost)}  overlay paint ms: mean {statistics.mean(cost):.2f}  "
              f"median {statistics.median(cost):.2f}  p95 {srt[int(len(srt) * 0.95)]:.2f}  max {srt[-1]:.2f}")
    print(f"MORPH_END {getattr(waves, 'MORPH_END', 'n/a')}  handoff at {o._handoff_at}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
