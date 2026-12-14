"""Settings > High-detail textures: the row off, downloading and on, in dark and light (a throttled local server).

    uv run python tools/hd_row_shots.py out_dir

Serves assets/model-hd/dualsense_4k.glb from 127.0.0.1 slowly (so a mid-download state exists) and points the app at
it with DSH_HD_URL (dev only; the real URL is https), flips the real switch and grabs the real window.
Scratch data folder.
"""

from __future__ import annotations

import http.server
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

os.environ["DSH_REDUCED_MOTION"] = "0"
os.environ["DSH_SILENT"] = "1"
os.environ["DSH_NO_3D"] = "1"  # the Settings page only: no web view over the grab
os.environ["DSH_DATA_DIR"] = tempfile.mkdtemp(prefix="dsh-hdrow-")
REPO = Path(__file__).resolve().parents[1]
FILE = REPO / "assets" / "model-hd" / "dualsense_4k.glb"
OUT = Path(sys.argv[1]).expanduser()
OUT.mkdir(parents=True, exist_ok=True)


class Slow(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        data = FILE.read_bytes()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        for i in range(0, len(data), 65536):
            try:
                self.wfile.write(data[i:i + 65536])
            except OSError:
                return
            time.sleep(0.05)

    def log_message(self, *a):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Slow)
threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ["DSH_HD_URL"] = f"http://127.0.0.1:{srv.server_address[1]}/dualsense_4k.glb"

from dualsense_health.sim.driver import AppDriver  # noqa: E402
from dualsense_health.ui.view3d import hdmodel  # noqa: E402

for mode in ("dark", "light"):
    hdmodel.reset_for_tests()
    d = AppDriver("offset", mode=mode, size=(1280, 820))
    page = d.page("Settings")
    d.pump(0.8)
    d.shot(OUT / f"settings-hd-row-{mode}-off.png")
    page.hd.set_on(True, emit=True)
    d.pump(2.0)
    d.shot(OUT / f"settings-hd-row-{mode}-downloading.png")
    end = time.monotonic() + 40
    while hdmodel.HdTextures.instance().state() == "downloading" and time.monotonic() < end:
        d.pump(0.2)
    d.pump(0.6)
    print(mode, hdmodel.HdTextures.instance().state(), hdmodel.HdTextures.instance().message())
    d.shot(OUT / f"settings-hd-row-{mode}-on.png")
    page.hd.set_on(False, emit=True)  # leave the scratch folder clean
    d.pump(0.3)
    d.close()
srv.shutdown()
print("saved", OUT)
