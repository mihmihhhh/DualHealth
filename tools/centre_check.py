"""Is each page's content centred? Simulator, offscreen. For every page and window size it reports how far the
centre of the visible content sits from the centre of the page area (px; + = right / below).

    uv run python tools/centre_check.py [WxH ...]

"Content" = the union of the page's visible leaf widgets that draw something (labels with text, buttons, custom
drawn widgets), ignoring layout-only containers. The page's action pills (bottom right) are not part of the page.
"""

from __future__ import annotations

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("DSH_SILENT", "1")
os.environ.setdefault("DSH_DATA_DIR", "/tmp/dsh-centre-check")

from PySide6.QtCore import QRect  # noqa: E402
from PySide6.QtWidgets import QAbstractButton, QLabel, QScrollArea, QWidget  # noqa: E402

from dualsense_health.sim.driver import AppDriver  # noqa: E402
from dualsense_health.ui.main_window import PAGES  # noqa: E402


def drawn(w: QWidget) -> bool:
    if not w.isVisible() or w.width() < 2 or w.height() < 2:
        return False
    if isinstance(w, QLabel):
        return bool(w.text().strip()) or w.pixmap() is not None and not w.pixmap().isNull()
    if isinstance(w, QAbstractButton):
        return True
    cls = type(w)
    return cls.paintEvent is not QWidget.paintEvent and not isinstance(w, QScrollArea)


def content_rect(page: QWidget, area: QWidget) -> QRect:
    r = QRect()
    for w in page.findChildren(QWidget):
        if drawn(w):
            tl = w.mapTo(area, w.rect().topLeft())
            r = r.united(QRect(tl, w.size()))
    return r


def main() -> None:
    sizes = [tuple(map(int, a.split("x"))) for a in sys.argv[1:]] or [(1280, 820), (930, 600), (1920, 1080)]
    for size in sizes:
        d = AppDriver("healthy", size=size)
        area = d.window.stack
        print(f"\n{size[0]}×{size[1]}  (page area {area.width()}×{area.height()})")
        for name in PAGES:
            page = d.page(name)
            d.pump(0.4)
            r = content_rect(page, area)
            if r.isNull():
                print(f"  {name:15} (nothing drawn)")
                continue
            dx = r.center().x() - area.width() / 2
            dy = r.center().y() - area.height() / 2
            flag = "  ← off-centre" if abs(dx) > 12 or abs(dy) > 40 else ""
            print(f"  {name:15} content {r.width():4}×{r.height():<4} at y {r.top():4}–{r.bottom():<4}  "
                  f"dx {dx:+6.0f}  dy {dy:+6.0f}{flag}")
        d.close()


if __name__ == "__main__":
    main()
