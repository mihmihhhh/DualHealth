"""Render every page at a range of window sizes and check the layout mechanically (§40):

- every visible text label shows its whole text (no clipping: single-line labels fit their width),
- no visible control sits outside the window or under another control (pills, round buttons, nav, notice),
- the top row (brand · nav · round buttons) and the bottom row (hint · actions) don't overlap.

Usage: uv run python tools/size_sweep.py [out_dir]     (screenshots of every size/page/theme in out_dir)
Exit code 1 when anything fails, so it doubles as a check.
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("DSH_DATA_DIR", tempfile.mkdtemp(prefix="dsh-sizes-"))

from PySide6.QtCore import QRect  # noqa: E402
from PySide6.QtWidgets import QAbstractButton, QLabel, QWidget  # noqa: E402

from dualsense_health.sim.driver import AppDriver  # noqa: E402
from dualsense_health.ui.main_window import PAGES  # noqa: E402

SIZES = [
    (1000, 600),  # the minimum
    (1093, 614),  # 1366×768 laptop at 125 % scaling, minus the taskbar
    (1280, 720),
    (1280, 820),
    (1440, 900),  # MacBook Air default
    (1920, 1080),
    (2560, 1440),
    (3840, 2160),  # 4K with no OS scaling
]


def rect_in(w: QWidget, root: QWidget) -> QRect:
    return QRect(w.mapTo(root, w.rect().topLeft()), w.size())


def visible(w: QWidget) -> bool:
    return w.isVisible() and w.width() > 0 and w.height() > 0


def check(d: AppDriver, size: tuple[int, int], name: str) -> list[str]:
    win = d.window
    root = win.centralWidget()
    page = win.pages[PAGES.index(name)]
    area = win.stack.currentWidget()
    problems: list[str] = []
    bounds = root.rect()
    # 1. chrome: top row and bottom row
    tops = [win.brand_w, win.nav, win.right_w]
    for a, b in zip(tops, tops[1:], strict=False):
        if rect_in(a, root).intersects(rect_in(b, root)):
            problems.append(f"top row overlap: {type(a).__name__} / {type(b).__name__}")
    for w in (*tops, win.hints, win.actions):
        if visible(w) and not bounds.contains(rect_in(w, root)):
            problems.append(f"{type(w).__name__} outside the window")
    if rect_in(win.hints, root).intersects(rect_in(win.actions, root)):
        problems.append("hint overlaps the actions")
    act = win.actions.currentWidget()
    for btn in act.findChildren(QAbstractButton) if act else []:
        if visible(btn) and btn.width() < btn.sizeHint().width() - 2:
            problems.append(f"action '{btn.text()}' squeezed ({btn.width()} < {btn.sizeHint().width()})")
    # 2. the page: labels whole, buttons inside the visible page area (or reachable by scrolling)
    page_rect = rect_in(area, root)
    scrolls = area.verticalScrollBar().maximum() > 0
    for lab in page.findChildren(QLabel):
        if not visible(lab) or not lab.text() or lab.wordWrap() or lab.pixmap() is not None and not lab.text():
            continue
        need = lab.fontMetrics().horizontalAdvance(lab.text().split("\n")[0])
        if need > lab.width() + 2 and "<" not in lab.text():
            problems.append(f"label clipped: {lab.text()[:40]!r} ({lab.width()} < {need})")
    for btn in page.findChildren(QAbstractButton):
        if not visible(btn):
            continue
        r = rect_in(btn, root)
        if not scrolls and not page_rect.contains(r):
            problems.append(f"button '{btn.text()[:20]}' outside the page area")
        if btn.width() < btn.sizeHint().width() - 2 and btn.text():
            problems.append(f"button '{btn.text()[:20]}' squeezed")
    return problems


def main() -> int:
    out = Path(sys.argv[1]).expanduser() if len(sys.argv) > 1 else None
    failures = 0
    for mode in ("dark", "light") if out else ("dark",):
        for size in SIZES:
            d = AppDriver("healthy", mode=mode, size=size)
            d.pump(0.8)
            for name in PAGES:
                d.page(name)
                d.pump(0.6)
                problems = check(d, size, name)
                if problems:
                    failures += 1
                    print(f"{size[0]}×{size[1]} {name}: " + "; ".join(sorted(set(problems))))
                if out:
                    d.shot(out / f"{mode}_{size[0]}x{size[1]}_{PAGES.index(name)}_{name.split()[0].lower()}.png")
            d.close()
    print(f"{failures} page/size combinations with problems")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
