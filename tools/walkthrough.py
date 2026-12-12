"""Visual walkthrough: play the real app on a simulated controller and film each animation as a contact sheet
(frames at known times), so motion can be reviewed without watching it live.

Usage: uv run python tools/walkthrough.py [out_dir] [scene ...]
Scenes: intro open pages nav register notice offline checkup theme (default: all)
Never touches the real data folder (a temp DSH_DATA_DIR) and never makes a sound.
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

os.environ["DSH_DATA_DIR"] = tempfile.mkdtemp(prefix="dsh-walk-")
os.environ["DSH_REDUCED_MOTION"] = "0"  # we want to see the motion
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("DSH_SILENT", "1")

from PySide6.QtCore import QRect  # noqa: E402
from PySide6.QtGui import QColor, QFont, QImage, QPainter  # noqa: E402

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "<local media folder>/dsh-walk").expanduser()
SCENES = sys.argv[2:] or ["intro", "open", "pages", "nav", "register", "notice", "offline", "checkup", "theme"]
SIZE = (1280, 820)
THUMB_W = 480


def sheet(frames: list[tuple[str, QImage]], path: Path, cols: int = 4) -> None:
    """Frames side by side, each labelled with its time."""
    tw = THUMB_W
    th = round(tw * frames[0][1].height() / frames[0][1].width())
    rows = (len(frames) + cols - 1) // cols
    img = QImage(cols * (tw + 8) + 8, rows * (th + 30) + 8, QImage.Format.Format_RGB32)
    img.fill(QColor("#202024"))
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.setFont(QFont("Helvetica", 13))
    for k, (label, frame) in enumerate(frames):
        x, y = 8 + (k % cols) * (tw + 8), 8 + (k // cols) * (th + 30)
        p.drawImage(QRect(x, y + 22, tw, th), frame)
        p.setPen(QColor("#E8E8EC"))
        p.drawText(x, y + 16, label)
    p.end()
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(path))
    print("  sheet:", path)


def film(d, times: list[float], start=None, crop: QRect | None = None) -> list[tuple[str, QImage]]:
    """Grab the window at each time (seconds after start()); returns labelled frames."""
    frames = []
    t0 = time.monotonic()
    if start is not None:
        start()
    for t in times:
        while time.monotonic() - t0 < t:
            d.app.processEvents()
            time.sleep(0.002)
        img = d.window.grab().toImage()
        if crop is not None:
            img = img.copy(crop)
        frames.append((f"{(time.monotonic() - t0) * 1000:5.0f} ms", img))
    return frames


def driver(**kw):
    from dualsense_health.sim.driver import AppDriver

    return AppDriver(kw.pop("scenario", "healthy"), mode=kw.pop("mode", "dark"), size=kw.pop("size", SIZE))


def scene_intro() -> None:
    """The opening titles, from the first frame to the app arriving."""
    os.environ["DSH_INTRO"] = "1"
    from dualsense_health.sim.driver import AppDriver
    from dualsense_health.ui import theme
    from dualsense_health.ui.main_window import MainWindow

    for mode in ("dark", "light"):
        d = AppDriver.__new__(AppDriver)
        from PySide6.QtWidgets import QApplication

        d.app = QApplication.instance() or QApplication([])
        theme.apply(d.app, mode)
        d.window = MainWindow(simulate="healthy")
        d.window.resize(*SIZE)
        times = [0.05, 0.3, 0.6, 0.9, 1.2, 1.6, 2.0, 2.5, 3.0, 3.5, 4.0, 4.6, 5.0, 5.3, 5.6, 6.0, 6.4, 7.0, 7.6, 8.2]
        frames = film(d, times, start=d.window.show)
        sheet(frames, OUT / f"intro_{mode}.png")
        d.close()
    os.environ.pop("DSH_INTRO")


def scene_open() -> None:
    """Without the intro: the app's own bloom."""
    from PySide6.QtWidgets import QApplication

    from dualsense_health.ui import theme
    from dualsense_health.ui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    theme.apply(app, "dark")
    w = MainWindow(simulate="healthy")
    w.resize(*SIZE)

    class D:
        pass

    d = D()
    d.app, d.window = app, w
    frames = film(d, [0.02, 0.2, 0.4, 0.6, 0.8, 1.0, 1.3, 1.6, 2.0, 2.6, 3.2, 4.0], start=w.show)
    sheet(frames, OUT / "open_dark.png")
    w.close()


def scene_pages() -> None:
    """A page change (FadeStack) and each page settled."""
    from dualsense_health.ui.main_window import PAGES

    d = driver()
    d.pump(2.5)
    frames = film(d, [0.0, 0.04, 0.08, 0.12, 0.16, 0.22, 0.3, 0.4, 0.55, 0.8, 1.2, 1.6],
                  start=lambda: d.window.nav.select(PAGES.index("Sticks")))
    sheet(frames, OUT / "pages_transition.png")
    settled = []
    for name in PAGES:
        d.page(name)
        d.pump(0.9)
        settled.append((name, d.window.grab().toImage()))
    sheet(settled, OUT / "pages_all_dark.png", cols=5)
    d.close()


def scene_nav() -> None:
    """The nav pill sliding between far-apart items (crop to the top row)."""
    from dualsense_health.ui.main_window import PAGES

    d = driver()
    d.pump(2.5)
    crop = QRect(0, 0, SIZE[0], 120)
    frames = film(d, [0.0, 0.03, 0.06, 0.1, 0.14, 0.18, 0.24, 0.32, 0.45, 0.7],
                  start=lambda: d.window.nav.select(PAGES.index("History")), crop=crop)
    sheet(frames, OUT / "nav_slide.png", cols=2)
    d.close()


def scene_register() -> None:
    """The registration sheet arriving on first connection."""
    os.environ["DSH_REGISTER"] = "1"
    d = driver()
    frames = film(d, [0.0, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.1, 1.4, 2.0])
    frames += film(d, [0.0, 0.08, 0.16, 0.24, 0.32, 0.5], start=d.window.register.skip)
    sheet(frames, OUT / "register.png")
    os.environ.pop("DSH_REGISTER")
    d.close()


def scene_notice() -> None:
    """A health note sliding in under the navigation."""
    from dualsense_health.health.notices import Notice

    d = driver()
    d.pump(4.0)  # after the watcher's own first check (3 s after connecting), which would clear a hand-made note
    n = Notice(key="left", level="watch", title="Left stick drifting a little")
    cid = d.hub.info.mac
    frames = film(d, [0.0, 0.05, 0.1, 0.15, 0.2, 0.3, 0.45, 0.7], start=lambda: d.window.notice.show_notices(cid, [n]),
                  crop=QRect(0, 0, SIZE[0], 200))
    sheet(frames, OUT / "notice.png", cols=2)
    d.close()


def scene_offline() -> None:
    """Unplug: the veil fades in; plug back: it leaves."""
    d = driver()
    d.pump(2.5)
    frames = film(d, [0.0, 0.3, 0.6, 1.0, 1.5, 2.0, 2.5, 3.0], start=lambda: d.sim.unplug())
    sheet(frames, OUT / "offline_reconnect.png")  # a quick reconnect: the veil should never appear
    d.hub._try_connect = lambda: None  # now it stays unplugged
    frames = film(d, [0.0, 0.5, 0.9, 1.0, 1.1, 1.2, 1.35, 1.5, 1.8, 2.4], start=lambda: d.sim.unplug())
    sheet(frames, OUT / "offline_stays.png")
    d.close()


def scene_checkup() -> None:
    """The Checkup running hands-off, then the result."""
    d = driver()
    d.pump(2.0)
    page = d.page("Overview")
    frames = film(d, [0.0, 0.3, 0.8, 1.5, 2.5, 3.5, 5.0, 6.5, 8.0, 10.0],
                  start=lambda: page.checkup_btn.click())
    sheet(frames, OUT / "checkup.png")
    d.close()


def scene_theme() -> None:
    d = driver()
    d.pump(2.0)
    frames = film(d, [0.0, 0.05, 0.15, 0.3, 0.6], start=d.window.toggle_theme)
    sheet(frames, OUT / "theme.png")
    d.close()


if __name__ == "__main__":
    for s in SCENES:
        print("scene:", s)
        globals()[f"scene_{s}"]()
