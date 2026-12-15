"""Screenshots for the README (docs/assets/screens/), from a real on-screen window: the Overview's 3D view is a native
surface, so only a screen grab shows it.

    uv run python tools/readme_shots.py

A scratch data folder (never the real one), 30 days of calm sample history (tools/seed_history.py --calm, under the
simulator's id), the simulated controller, no sound. A DualHealth window flashes through a few pages for about
half a minute. Also writes docs/assets/icon.png from the app icon. Re-run after UI changes: the README shows
whatever this captures.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "assets" / "screens"
SIZE = (1280, 820)
SIM_ID = "00:00:5E:00:53:01"  # sim/device.py's documentation-range address
SHOTS = (  # (file, page, theme)
    ("overview-dark", "Overview", "dark"),
    ("overview-light", "Overview", "light"),
    ("sticks", "Sticks", "dark"),
    ("history", "History", "dark"),
    ("translator", "Compatibility", "dark"),
)

os.environ["DSH_DATA_DIR"] = tempfile.mkdtemp(prefix="dsh-readme-")
os.environ["DSH_SILENT"] = "1"
os.environ["DSH_REDUCED_MOTION"] = "0"
os.environ.setdefault("QT_QPA_PLATFORM", "windows" if sys.platform == "win32" else "cocoa")


def seed() -> None:
    db = Path(os.environ["DSH_DATA_DIR"]) / "history.sqlite"
    cmd = [sys.executable, str(ROOT / "tools" / "seed_history.py"), str(db), "--fresh", "--calm", "--id", SIM_ID]
    subprocess.run(cmd, check=True, env=os.environ.copy())


def main() -> None:
    seed()
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    import dualsense_health.ui.view3d.widget  # noqa: F401  (registers the 3D view's scheme before the app)
    from dualsense_health.monitor import settings
    from dualsense_health.ui import main_window, theme
    from dualsense_health.ui.main_window import XBOX, MainWindow

    if XBOX not in main_window.PAGES:  # Compatibility is Windows only: on a Mac the page is added just for the picture
        pages = list(main_window.PAGES)
        pages.insert(pages.index("History") + 1, XBOX)
        main_window.PAGES = tuple(pages)
    PAGES = main_window.PAGES

    settings.save("intro", False)
    settings.save("welcome_seen", 99)
    app = QApplication.instance() or QApplication([])
    OUT.mkdir(parents=True, exist_ok=True)

    icon = QIcon(str(ROOT / "src" / "dualsense_health" / "ui" / "assets" / "brand" / "app_icon.ico"))
    icon.pixmap(256, 256).save(str(OUT.parent / "icon.png"))

    def pump(s: float) -> None:
        end = time.monotonic() + s
        while time.monotonic() < end:
            app.processEvents()
            time.sleep(0.005)

    current = None
    win = None
    for name, page, mode in SHOTS:
        if mode != current:
            if win is not None:
                win.close()
                pump(0.5)
            theme.apply(app, mode)
            win = MainWindow(simulate="healthy")
            win.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
            win.resize(*SIZE)
            win.move(60, 30)
            win.show()
            win.raise_()
            pump(4.0)  # the 3D view loads
            current = mode
        win.nav.select(PAGES.index(page))
        pump(2.5)
        g = win.geometry()
        win.screen().grabWindow(0, g.x(), g.y(), g.width(), g.height()).save(str(OUT / f"{name}.png"))
        print("saved", name)
    win.close()
    pump(0.5)


if __name__ == "__main__":
    main()
