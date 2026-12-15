"""Screen-grab driver for either target, same method for both (a real on-screen grab of the 1280x820 window).

    uv run python prototypes/qtquick3d/shots.py app   OUTDIR  front=front,three_q=studio
    uv run python prototypes/qtquick3d/shots.py proto OUTDIR  front=front,three_q=three_q [viewer args after --]
writes OUTDIR/<kind>-<name>.png ; "name=preset" gives the file name and the preset (the app calls its 3/4 view "studio").
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bench  # noqa: E402

kind, out = sys.argv[1], Path(sys.argv[2]).expanduser()
pairs = [p.split("=") for p in sys.argv[3].split(",")]
extra = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
out.mkdir(parents=True, exist_ok=True)
import os

# in-process captures only (the app's own snapshot(), the viewer's grabWindow): the window sits mostly OFF the 40..1320
# capture region other workers' screen-recording benches use, so neither side disturbs the other
os.environ["Q3D_POS"] = "1500,100"
if kind == "proto":
    extra = ["--host", "window", *extra]
    for i, x in enumerate(extra):
        pass
proc = bench.start_child(kind, extra)
try:
    time.sleep(24 if kind == "app" else 7)
    for name, preset in pairs:
        preset, _, cw = preset.partition("@")
        if cw:
            bench.CMD.write_text(f"cw {cw}")
            time.sleep(0.8)
        bench.CMD.write_text(f"preseti {preset}")
        time.sleep(2.0)
        bench.CMD.write_text(f"{'snap' if kind == 'app' else 'shot'} {out / f'{kind}-{name}.png'}")
        time.sleep(1.5)
finally:
    bench.CMD.write_text("quit")
    time.sleep(0.6)
    proc.kill()
print("done", out)
