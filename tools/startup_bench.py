"""Time to the first 3D frame (and memory right after it) of the standalone viewer, N fresh processes.

    uv run python tools/startup_bench.py [runs] [2k|4k]

4k = the app's High-detail path (setting on + assets/model-hd/dualsense_4k.glb in a scratch data folder). Each run is a
new process: window + QtWebEngine start, page load, model decode, first frame. Prints per run and the median:
  ready_s = QApplication created -> the page's `ready` signal, load_ms = the page's own model-load time,
  rss_mb = the whole process tree (app + QtWebEngine helpers) 3 s after ready.
"""

from __future__ import annotations

import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def child(mode: str) -> None:
    os.environ["QT_QPA_PLATFORM"] = "cocoa"
    os.environ["DSH_SILENT"] = "1"
    data = Path(tempfile.mkdtemp(prefix="dsh-sbench-"))
    os.environ["DSH_DATA_DIR"] = str(data)
    if mode == "4k":
        (data / "models").mkdir()
        shutil.copy(REPO / "assets" / "model-hd" / "dualsense_4k.glb", data / "models" / "dualsense_4k.glb")
        from dualsense_health.monitor import settings

        settings.save("hd_textures", True)
    t0 = time.monotonic()
    import psutil
    from PySide6.QtWidgets import QApplication

    import dualsense_health.ui.view3d.widget as w

    app = QApplication([])
    view = w.DualSenseView3D(theme="dark", idle=False, tilt=False)
    view.resize(1280, 820)
    view.show()
    box: dict = {}
    view.ready.connect(lambda info: box.setdefault("t", time.monotonic()))
    end = time.monotonic() + 90
    while "t" not in box and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.002)
    ready_s = box.get("t", time.monotonic()) - t0
    settle = time.monotonic() + 3
    while time.monotonic() < settle:
        app.processEvents()
        time.sleep(0.01)
    me = psutil.Process()
    rss = me.memory_info().rss + sum(c.memory_info().rss for c in me.children(recursive=True))
    print(json.dumps({"ready_s": round(ready_s, 2), "load_ms": view.info.get("loadMs"), "rss_mb": round(rss / 1e6),
                      "model": w.model_file().name}))


def main() -> None:
    runs = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    mode = sys.argv[2] if len(sys.argv) > 2 else "2k"
    res = []
    for _ in range(runs):
        r = subprocess.run([sys.executable, __file__, "--child", mode], capture_output=True, text=True, timeout=180)
        line = [ln for ln in r.stdout.splitlines() if ln.startswith("{")]
        if not line:
            print("run failed:", r.stderr[-300:])
            continue
        res.append(json.loads(line[-1]))
        print(res[-1])
    if res:
        print("median", {k: statistics.median(x[k] for x in res) for k in ("ready_s", "load_ms", "rss_mb")}, mode)


if __name__ == "__main__":
    child(sys.argv[sys.argv.index("--child") + 1]) if "--child" in sys.argv else main()
