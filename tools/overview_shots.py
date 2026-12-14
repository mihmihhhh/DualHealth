"""Real-window screenshots of the Overview (WebEngine is a native surface: only a screen grab shows it).

    uv run python tools/overview_shots.py timeline out_dir          # startup, one frame every 0.5 s (intro on)
    uv run python tools/overview_shots.py set out_dir [light|dark] [WxH]   # states: home, menu, zoom, each preset
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "cocoa"
os.environ["DSH_REDUCED_MOTION"] = "0"
os.environ["DSH_SILENT"] = "1"
os.environ.setdefault("DSH_DATA_DIR", tempfile.mkdtemp(prefix="dsh-shots-"))

mode_ = sys.argv[1] if len(sys.argv) > 1 else "set"
out = Path(sys.argv[2] if len(sys.argv) > 2 else "/tmp/dsh-shots").expanduser()
out.mkdir(parents=True, exist_ok=True)
theme_mode = sys.argv[3] if len(sys.argv) > 3 else "dark"
size = tuple(int(x) for x in (sys.argv[4] if len(sys.argv) > 4 else "1280x820").split("x"))

from PySide6.QtWidgets import QApplication  # noqa: E402

from dualsense_health.ui import theme  # noqa: E402
from dualsense_health.ui.main_window import MainWindow  # noqa: E402

import dualsense_health.ui.view3d.widget  # noqa: E402,F401  (registers the scheme before QApplication use)

app = QApplication.instance() or QApplication([])
theme.apply(app, theme_mode)
if mode_ == "timeline":
    import json
    cfgp = Path(os.environ["DSH_DATA_DIR"]) / "settings.json"
win = MainWindow(simulate="offset")
win.setWindowFlag(__import__('PySide6.QtCore', fromlist=['Qt']).Qt.WindowType.WindowStaysOnTopHint)  # above whatever else is on the desktop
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


def grab(name: str, scale: int = 0) -> None:
    # a menu popup is its own window: grab the screen region of the main window (shows popups above it too)
    g = win.geometry()
    img = win.screen().grabWindow(0, g.x(), g.y(), g.width(), g.height())
    img.save(str(out / f"{name}.png"))


if mode_ == "timeline":
    import time
    t0 = time.monotonic()
    k = 0
    while time.monotonic() - t0 < 24:
        pump(0.5)
        grab(f"t{k:02d}")
        k += 1
else:
    pump(12)
    hero = win.hero
    v = hero.view
    print("is_3d", hero.is_3d, "view", v is not None, "failure", hero.failure)
    tag = f"{theme_mode}-{size[0]}x{size[1]}"
    only = set(os.environ.get("SHOTS", "home,menu,viewmenu,zoom,presets").split(","))
    grab(f"{tag}-home")
    if "compact" in only:
        page = win.pages[0]
        page._compact(True)
        pump(1.8)
        grab(f"{tag}-compact")
        page._compact(False)
        pump(1.8)
        grab(f"{tag}-compact-back")
    if "waves" in only:
        g = win.geometry()
        from PySide6.QtGui import QImage
        a = win.screen().grabWindow(0, g.x(), g.y(), g.width(), g.height())
        pump(2.0)
        b = win.screen().grabWindow(0, g.x(), g.y(), g.width(), g.height())
        a.save(str(out / f"{tag}-waves-a.png"))
        b.save(str(out / f"{tag}-waves-b.png"))
        ia = a.toImage().convertToFormat(QImage.Format.Format_Grayscale8)
        ib = b.toImage().convertToFormat(QImage.Format.Format_Grayscale8)
        y0, y1 = int(ia.height() * 0.62), ia.height() - 140
        n = 0
        for y in range(y0, y1):
            ra, rb = bytes(ia.constScanLine(y))[:ia.width()], bytes(ib.constScanLine(y))[:ib.width()]
            n += sum(1 for x, z in zip(ra, rb) if abs(x - z) > 3)
        print("waves: pixels changed in the band under the swatches:", n)
    if "resize" in only:
        for w_, h_ in ((900, 600), (1500, 880), (1100, 700)):
            win.resize(w_, h_)
            pump(1.6)
            g = win.geometry()
            win.screen().grabWindow(0, g.x(), g.y(), g.width(), g.height()).save(str(out / f"{tag}-resize-{w_}x{h_}.png"))
        win.resize(*size)
        pump(1.0)
    if "menu" in only:
        win.nav.toggle()
        pump(0.9)
        grab(f"{tag}-menu")
        win.nav.toggle()
        pump(0.6)
    if "viewmenu" in only and hero.controls is not None and hero.controls.isVisible():
        hero.controls.open_menu()
        pump(0.9)
        grab(f"{tag}-viewmenu")
        pw = app.activePopupWidget()
        if pw is not None:
            pw.close()
        pump(0.5)
    if v is not None and "zoom" in only:
        for _ in range(6):
            v.run("wheel", dy=-240, x=size[0] / 2, y=size[1] / 2)
            pump(0.12)
        pump(1.6)
        grab(f"{tag}-zoom")
        v.reset_view()
        pump(1.2)
        v.run("camera", pos=[0, 0.33, 0.0], target=[0, 0, 0])
        pump(0.6)
        grab(f"{tag}-zoomout")
    if v is not None and "tq" in only:  # a rotated 3/4 view from above: shows the drop shadow and the depth
        v.run("camera", pos=[0.15, 0.2, 0.19], target=[0, -0.004, 0.0])  # exact pose: above, right and the player's side
        pump(2.0)
        grab(f"{tag}-3q")
        v.set_preset("left_grip")
        pump(1.4)
        grab(f"{tag}-3q-grip")
        v.set_preset("front")
        pump(1.2)
    if v is not None and "presets" in only:
        for name in ("back", "top", "left_grip", "right_grip", "sticks", "front"):
            v.set_preset(name)
            pump(1.3)
            grab(f"{tag}-preset-{name}")
pump(0.2)
win.close()
sys.stdout.flush()
os._exit(0)
