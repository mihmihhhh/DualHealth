"""Close-up shots of the player LEDs / mute LED (off and on) in the 3D viewer, at the owner's reference-photo angles.

    uv run python tools/led_shots.py out_dir [dark|light] [colourway] "name|mask|mute|view" ...

mask = player_leds bit mask (0 off, 4 = the middle LED, 31 = all five); mute = 0 off / 1 on; view = "photo" (a low,
front-on look at the touchpad's lower edge, like the reference photos), "close", "wide" (the whole front), "mute".
The window grab (view.grab()) works with the screen locked. Set DSH_DATA_DIR yourself or a scratch one is made.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "cocoa")
os.environ["DSH_SILENT"] = "1"
os.environ.setdefault("DSH_DATA_DIR", tempfile.mkdtemp(prefix="dsh-led-"))

out = Path(sys.argv[1]).expanduser()
out.mkdir(parents=True, exist_ok=True)
theme_mode, colourway, steps = "dark", "white", []
for a in sys.argv[2:]:
    if a in ("dark", "light"):
        theme_mode = a
    elif "|" in a:
        steps.append(a.split("|"))
    else:
        colourway = a

from PySide6.QtWidgets import QApplication  # noqa: E402

import dualsense_health.ui.view3d.widget as w  # noqa: E402

app = QApplication.instance() or QApplication([])
view = w.DualSenseView3D(theme=theme_mode, idle=False, tilt=False, reduced_motion=True)
view.resize(960, 600)
view.show()


def pump(s: float) -> None:
    end = time.monotonic() + s
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.004)


def js(code: str):
    box = {}
    view.page().runJavaScript(code, 0, lambda r: box.setdefault("r", r))
    end = time.monotonic() + 5
    while "r" not in box and time.monotonic() < end:
        app.processEvents()
    return box.get("r")


end = time.monotonic() + 40
while not view.is_ready and time.monotonic() < end:
    pump(0.05)
assert view.is_ready, "viewer not ready"
view.set_colourway(colourway, instant=True)
pump(1.0)

# where the LEDs are (model space of the page's scene): centre of the player_led_* nodes and the mute LED
pos = js("""(() => { const d = dsh._debug, T = d.THREE, m = d.model, o = {};
  for (const n of ['player_led_0','player_led_1','player_led_2','player_led_3','player_led_4','mute_led','touchpad']) {
    const x = m.getObjectByName(n); if (!x) continue;
    const b = new T.Box3().setFromObject(x), c = b.getCenter(new T.Vector3());
    o[n] = [c.x, c.y, c.z, b.getSize(new T.Vector3()).x, b.getSize(new T.Vector3()).z]; }
  return JSON.stringify(o); })()""")
P = json.loads(pos)
(out / "led-positions.json").write_text(json.dumps(P, indent=1))
c2 = P["player_led_2"]
mu = P.get("mute_led", c2)
VIEWS = {
    "photo": ([c2[0], c2[1] + 0.05, c2[2] + 0.085], [c2[0], c2[1], c2[2] - 0.004]),
    "close": ([c2[0], c2[1] + 0.05, c2[2] + 0.03], [c2[0], c2[1], c2[2] - 0.003]),
    "top": ([c2[0], c2[1] + 0.07, c2[2] + 0.004], [c2[0], c2[1], c2[2] - 0.002]),
    "wide": ([0.0, 0.33, 0.0], [0, 0, 0]),
    "mute": ([mu[0], mu[1] + 0.04, mu[2] + 0.05], [mu[0], mu[1], mu[2]]),
}
for step in steps:
    if step[0] == "js":  # "js|<expression>": evaluate in the page, print the result (probing)
        code = Path(step[1][1:]).read_text() if step[1].startswith("@") else step[1]  # "js|@file.js" reads a file
        print(js(code))
        continue
    name, mask, mute, vw = step
    pos_, tgt = VIEWS[vw]
    view.push({"live": True, "lightbar": [0, 0, 0], "player_leds": int(mask), "player_brightness": 2,
               "mute_led": int(mute)})
    view.run("camera", pos=pos_, target=tgt)
    pump(1.4)
    view.grab().save(str(out / f"{name}.png"))
    print("saved", name)
