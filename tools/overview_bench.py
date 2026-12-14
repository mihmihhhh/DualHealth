"""In-page frame-time bench of the 3D view during a ~3 s synthetic drag-rotation (pointer events -> OrbitControls).

    uv run python tools/overview_bench.py [WxH] [dpr_force]

Prints only summary stats (rAF-to-rAF intervals measured with performance.now inside the page + dsh.stats()).
Works against any version of the view (PYTHONPATH=<other checkout>/src) to compare before/after.
"""

from __future__ import annotations

import json
import os
import sys
import time

os.environ["QT_QPA_PLATFORM"] = "cocoa"
os.environ["DSH_SILENT"] = "1"
size = tuple(int(x) for x in (sys.argv[1] if len(sys.argv) > 1 else "1280x820").split("x"))

import dualsense_health.ui.view3d.widget as W  # noqa: E402
from PySide6.QtWidgets import QApplication, QMainWindow  # noqa: E402

app = QApplication([])
APP = os.environ.get("BENCH_APP") == "1"  # the whole app (simulator streaming state, page UI over the view) instead of the bare view
os.environ.setdefault("DSH_DATA_DIR", __import__("tempfile").mkdtemp(prefix="dsh-bench-"))
if APP:
    from dualsense_health.ui.main_window import MainWindow
    win = MainWindow(simulate="offset")
    win.resize(*size)
    win.show()
    v = None
else:
    v = W.DualSenseView3D(theme="dark", reduced_motion=False, idle=False)
    win = QMainWindow()
    win.setCentralWidget(v)
    win.resize(*size)
    win.show()
ready = []
gaps = []  # Qt window frames (UpdateRequest) during the drag
if APP:
    from PySide6.QtCore import QEvent, QObject

    class _F(QObject):
        on = False
        last = 0.0

        def eventFilter(self, o, ev):  # noqa: N802
            if self.on and ev.type() == QEvent.Type.UpdateRequest:
                t = time.perf_counter()
                if self.last:
                    gaps.append((t - self.last) * 1000)
                self.last = t
            return False

    _f = _F()
    win.installEventFilter(_f)
    win.windowHandle().installEventFilter(_f)
if v is not None:
    v.ready.connect(lambda i: ready.append(i))


def pump(s):
    end = time.monotonic() + s
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.003)


t0 = time.monotonic()
if APP:
    pump(13)
    v = win.hero.view
    ready.append(v is not None)
while not ready and time.monotonic() - t0 < 30:
    pump(0.05)
pump(2.5)
print("ready", bool(ready), "src", W.__file__.split("/src/")[0][-30:])

JS = """
window.__bench = null;
(() => {
  const c = document.querySelector('canvas#gl') || document.querySelector('canvas');
  const r = c.getBoundingClientRect(), cx = r.left + r.width / 2, cy = r.top + r.height / 2;
  const ev = (type, x, y) => c.dispatchEvent(new PointerEvent(type, {pointerId: 1, pointerType: 'mouse', button: 0,
      buttons: type === 'pointerup' ? 0 : 1, clientX: x, clientY: y, bubbles: true, cancelable: true, isPrimary: true}));
  const dts = []; let last = performance.now(); const start = last; let x = cx;
  ev('pointerdown', x, cy);
  function f(now) {
    dts.push(now - last); last = now;
    x = cx + 260 * Math.sin((now - start) / 700);
    ev('pointermove', x, cy + 40 * Math.sin((now - start) / 900));
    if (now - start < 3000) requestAnimationFrame(f);
    else {
      ev('pointerup', x, cy);
      const s = dts.slice(2).sort((a, b) => a - b), q = (p) => s[Math.min(s.length - 1, Math.floor(p * s.length))];
      window.__bench = { frames: s.length, avg: +(s.reduce((a, b) => a + b, 0) / s.length).toFixed(2), p50: +q(0.5).toFixed(2),
        p95: +q(0.95).toFixed(2), p99: +q(0.99).toFixed(2), max: +s[s.length - 1].toFixed(2),
        over20: s.filter((d) => d > 20).length, over33: s.filter((d) => d > 33).length, dpr: devicePixelRatio,
        css: [innerWidth, innerHeight] };
    }
  }
  requestAnimationFrame(f);
})();
"""
v.stats(lambda s: None, reset=True)
if APP:
    _f.on = True
v.page().runJavaScript(JS)
res = {}
t0 = time.monotonic()
while time.monotonic() - t0 < 8:
    pump(0.25)
    if time.monotonic() - t0 > 3.6:
        break
out = []
v.page().runJavaScript("JSON.stringify(window.__bench)", 0, lambda s: out.append(s))
v.stats(lambda s: out.append(json.dumps({k: s.get(k) for k in ("fps", "avgRenderMs", "drawCalls", "triangles", "pixelRatio",
                                                                "fastFrames", "slowFrames") if k in s})))
v.page().runJavaScript("(()=>{const r=document.querySelector('canvas#gl')||document.querySelector('canvas');"
                       "return JSON.stringify({canvas:[r.width,r.height]})})()", 0, lambda s: out.append(s))
pump(1.0)
if APP:
    _f.on = False
    g = sorted(gaps)
    if g:
        q = lambda p: g[min(len(g) - 1, int(p * len(g)))]
        print(json.dumps({"qt_window_frames": len(g), "gap_p50": round(q(.5), 1), "gap_p95": round(q(.95), 1),
                          "gap_max": round(g[-1], 1), "over25": sum(x > 25 for x in g)}))
for o in out:
    print(o)
win.close()
sys.stdout.flush()
os._exit(0)
