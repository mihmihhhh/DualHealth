"""Front / grip shots of every colourway with the bundled 2K model or the 4K (High-detail) model, to compare them.

    uv run python tools/hd_compare_shots.py out_dir 2k|4k [dark|light] [preset ...]

4k = the app's own High-detail path (the setting on + the file in the data folder, served by view3d.widget.resolve())
with assets/model-hd/dualsense_4k.glb. Writes out_dir/<mode>-<colourway>-<preset>.png (default presets: front,
right_grip).
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "cocoa")
os.environ["DSH_SILENT"] = "1"
data = Path(tempfile.mkdtemp(prefix="dsh-hdcmp-"))
os.environ["DSH_DATA_DIR"] = str(data)
REPO = Path(__file__).resolve().parents[1]

out = Path(sys.argv[1]).expanduser()
out.mkdir(parents=True, exist_ok=True)
mode = sys.argv[2]
theme_mode = next((a for a in sys.argv[3:] if a in ("dark", "light")), "dark")
presets = [a for a in sys.argv[3:] if a not in ("dark", "light")] or ["front", "right_grip"]

if mode == "4k":  # exactly what the Settings row leaves behind
    os.environ["DSH_HD_URL"] = "file:///unused-dev-mode"
    (data / "models").mkdir()
    shutil.copy(REPO / "assets" / "model-hd" / "dualsense_4k.glb", data / "models" / "dualsense_4k.glb")
    from dualsense_health.monitor import settings

    settings.save("hd_textures", True)

from PySide6.QtWidgets import QApplication  # noqa: E402

import dualsense_health.ui.view3d.widget as w  # noqa: E402

assert (w.model_file().name == "dualsense_4k.glb") == (mode == "4k"), w.model_file()
app = QApplication.instance() or QApplication([])
view = w.DualSenseView3D(theme=theme_mode, idle=False, tilt=False, reduced_motion=True)
view.resize(960, 600)
view.show()


def pump(s: float) -> None:
    end = time.monotonic() + s
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.004)


end = time.monotonic() + 60
while not view.is_ready and time.monotonic() < end:
    pump(0.05)
assert view.is_ready, "viewer not ready"
view.push({"live": True, "lightbar": [0, 0, 0], "player_leds": 0, "mute_led": 0})
print(mode, "triangles", view.info.get("triangles"), "loadMs", view.info.get("loadMs"))
for cw in w.colourways():
    view.set_colourway(cw, instant=True)
    for pr in presets:
        view.set_preset(pr, animate=False)
        pump(1.1)
        view.grab().save(str(out / f"{mode}-{cw}-{pr}.png"))
print("done", len(w.colourways()), "colourways")
