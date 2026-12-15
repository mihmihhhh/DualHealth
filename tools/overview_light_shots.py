"""Real-window screenshots of the Overview in chosen light / camera / colour states (round 4).

    uv run python tools/overview_light_shots.py out_dir [dark|light] [WxH] "name|light|camera|colour" ...

Each step is "name|light|camera|colour"; light = a studio preset name ("studio", "top", "dramatic", "soft", "low"), or
"az,el" degrees, or "-" to leave it; camera = a preset name or "-"; colour = a colourway name or "-"; then "|wait" s.
Example:  "studio-home|studio|front|-"  "moved|-45,40|studio|-"
The window grab (win.grab()) shows the web view and works with the screen locked.
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "cocoa"
os.environ["DSH_REDUCED_MOTION"] = "0"
os.environ["DSH_SILENT"] = "1"
os.environ.setdefault("DSH_DATA_DIR", tempfile.mkdtemp(prefix="dsh-light-"))

out = Path(sys.argv[1]).expanduser()
out.mkdir(parents=True, exist_ok=True)
theme_mode = "dark"
size = (1280, 820)
steps = []
for a in sys.argv[2:]:
    if a in ("dark", "light"):
        theme_mode = a
    elif "|" in a:
        steps.append(a.split("|"))
    elif "x" in a:
        size = tuple(int(x) for x in a.split("x"))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import dualsense_health.ui.view3d.widget  # noqa: E402,F401  (registers the scheme before QApplication use)
from dualsense_health.ui import theme  # noqa: E402
from dualsense_health.ui.main_window import MainWindow  # noqa: E402

app = QApplication.instance() or QApplication([])
theme.apply(app, theme_mode)
win = MainWindow(simulate="offset")
win.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
win.resize(*size)
win.move(60, 30)
win.show()
win.raise_()


def pump(s: float) -> None:
    import time

    end = time.monotonic() + s
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.004)


def grab(name: str) -> None:
    # win.grab() renders the whole window including the web view (it works with the screen locked or asleep too);
    # DSH_SCREEN_GRAB=1 grabs the real screen instead (what a person sees, popups above the window included)
    g = win.geometry()
    img = (win.screen().grabWindow(0, g.x(), g.y(), g.width(), g.height()) if os.environ.get("DSH_SCREEN_GRAB") == "1"
           else win.grab())
    img.save(str(out / f"{name}-{theme_mode}.png"))


pump(float(os.environ.get("DSH_WARM", "12")))
v = win.hero.view
print("is_3d", win.hero.is_3d, "view", v is not None)
for st in steps:
    name, light, cam, colour = (st + ["-"] * 4)[:4]
    wait = float(st[4]) if len(st) > 4 else 2.2
    if v is not None:
        if light.startswith("drag:"):
            # a real pointer drag with the handle shown (Move light on), held until after the grab: "drag:fx,fy" = the
            # target as fractions of the view; the step's wait is spent with the pointer still down
            from PySide6.QtCore import QEvent, QPointF
            from PySide6.QtGui import QMouseEvent

            fx, fy = (float(x) for x in light[5:].split(","))
            v.run("lightEdit", on=True)
            pump(0.6)
            tgt = v.focusProxy() or v
            w, h = tgt.width(), tgt.height()

            def ev(kind, x, y, down, tgt=tgt):
                pos = QPointF(x, y)
                b = Qt.MouseButton.LeftButton
                QApplication.sendEvent(tgt, QMouseEvent(kind, pos, tgt.mapToGlobal(pos),
                                                        b if kind != QEvent.Type.MouseMove else Qt.MouseButton.NoButton,
                                                        b if down else Qt.MouseButton.NoButton,
                                                        Qt.KeyboardModifier.NoModifier))
            x0, y0 = w * 0.5, h * 0.45
            ev(QEvent.Type.MouseButtonPress, x0, y0, True)
            for i in range(1, 13):
                ev(QEvent.Type.MouseMove, x0 + (w * fx - x0) * i / 12, y0 + (h * fy - y0) * i / 12, True)
                pump(0.016)
            pump(wait)
            grab(name)
            print("shot", name, v.studio_light())
            ev(QEvent.Type.MouseButtonRelease, w * fx, h * fy, False)
            pump(0.6)
            v.run("lightEdit", on=False)
            continue
        if light != "-":
            if "," in light:
                az, el = (float(x) for x in light.split(","))
                v.set_studio_light(azimuth=az, elevation=el)
            else:
                v.set_studio_light(preset=light)
        if cam != "-":
            v.set_preset(cam)
        if colour != "-":
            win.hero.set_colourway(colour)
    pump(wait)
    grab(name)
    print("shot", name)
