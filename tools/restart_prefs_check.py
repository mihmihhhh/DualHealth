"""Real two-launch check of the remembered Overview preferences (colourway, light, camera view), on a scratch data dir.

    uv run python tools/restart_prefs_check.py set  <dir>   # launch 1: click a colour, pick a light + a view, quit
    uv run python tools/restart_prefs_check.py read <dir>   # launch 2: print what the window came back with (+ a shot)
Never touches the real settings: DSH_DATA_DIR is forced to <dir>.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

phase, d = sys.argv[1], Path(sys.argv[2]).expanduser()
d.mkdir(parents=True, exist_ok=True)
os.environ["DSH_DATA_DIR"] = str(d)
os.environ["QT_QPA_PLATFORM"] = "cocoa"
os.environ["DSH_SILENT"] = "1"
os.environ["DSH_REDUCED_MOTION"] = "0"

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import dualsense_health.ui.view3d.widget  # noqa: E402,F401
from dualsense_health.ui import theme  # noqa: E402
from dualsense_health.ui.main_window import MainWindow  # noqa: E402

app = QApplication.instance() or QApplication([])
theme.apply(app, "dark")
win = MainWindow(simulate="offset")
win.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
win.resize(1280, 820)
win.move(60, 30)
win.show()


def pump(s: float) -> None:
    end = time.monotonic() + s
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.004)


pump(12)
h = win.hero
v = h.view
if phase == "set":
    h.set_colourway("nova_pink")
    pump(1)
    h._on_light_pick("dramatic")
    pump(1.5)
    v.set_preset("left_grip")
    pump(2.5)
else:
    out = Path(sys.argv[3]).expanduser() if len(sys.argv) > 3 else d
    win.grab().save(str(out / "restart-readback.png"))
    print("RESULT", json.dumps({"colour": h.swatches.current, "light": v.studio_light(),
                                 "light_name": h.controls.light if h.controls else None, "camera": h._camera}))
print("SETTINGS", json.dumps({k: v_ for k, v_ in json.loads((d / "settings.json").read_text()).items()
                              if k in ("controller_colour", "studio_light", "camera_view")}))
sys.stdout.flush()
os._exit(0)
