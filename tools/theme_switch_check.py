"""Theme switch check (owner notes 2026-12-14, item 11): after switching light/dark several times, does every page look
exactly like a fresh start in that theme? Also times the switch on the main thread.

    uv run python tools/theme_switch_check.py [outdir]

Switched = one window switched dark -> light -> dark ... without visiting the pages in between (the hidden pages are
restyled lazily), then each page visited, in two ways: with the app-wide style sheet (what the app did before: the
reference) and with the scoped restyle. The scoped pictures must equal the reference ones (pixels that differ are
printed, with the noise floor of two identical runs). A fresh start in the theme is also compared (information: a page
visited twice is not always laid out exactly like a first visit, with either mechanism). Prints the switch times too."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

os.environ.setdefault("DSH_NO_3D", "1")
os.environ.setdefault("DSH_SILENT", "1")
os.environ.setdefault("DSH_DATA_DIR", "/tmp/dsh-theme-switch-check")

from PySide6.QtGui import QImage  # noqa: E402

from dualsense_health.sim.driver import AppDriver  # noqa: E402
from dualsense_health.ui import theme  # noqa: E402
from dualsense_health.ui.main_window import PAGES  # noqa: E402

SIZE = (1100, 820)


def diff(a: QImage, b: QImage) -> int:
    if a.size() != b.size():
        return a.width() * a.height()
    return sum(1 for y in range(a.height()) for x in range(a.width()) if a.pixel(x, y) != b.pixel(x, y))


def tour(d: AppDriver, out: Path, tag: str) -> dict[str, QImage]:
    shots = {}
    for name in PAGES:
        d.page(name)
        d.pump(0.9)
        img = d.window.grab().toImage()
        img.save(str(out / f"{tag}-{name}.png"))
        shots[name] = img
    return shots


def fresh(mode: str, out: Path, tag: str) -> dict[str, QImage]:
    d = AppDriver("healthy", mode=mode, size=SIZE)
    try:
        return tour(d, out, tag)
    finally:
        d.close()


def old_apply(window, mode: str) -> None:
    """What the window did before: the app-wide style sheet."""
    from PySide6.QtWidgets import QApplication, QWidget

    window._status_key = None
    if mode != theme.MODE:
        theme.apply(QApplication.instance(), mode)
        for w in window.findChildren(QWidget):
            w.update()


def switched(how: str, out: Path):
    d = AppDriver("healthy", mode="dark", size=SIZE)
    go = (lambda m: old_apply(d.window, m)) if how == "app" else d.window._apply_theme
    times = []
    try:
        for mode in ("light", "dark", "light", "dark", "light", "dark", "light"):  # no page visited in between
            t = time.perf_counter()
            go(mode)
            times.append((time.perf_counter() - t) * 1000)
            d.pump(0.2)
        light = tour(d, out, f"{how}-light")
        go("dark")
        d.pump(0.2)
        go("light")
        go("dark")
        d.pump(0.2)
        dark = tour(d, out, f"{how}-dark")
    finally:
        d.close()
    return {"light": light, "dark": dark}, times


def main() -> int:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/dsh-theme-switch-shots")
    out.mkdir(parents=True, exist_ok=True)
    fr = {m: fresh(m, out, f"fresh-{m}") for m in ("dark", "light")}
    ref, ref_times = switched("app", out)
    new, new_times = switched("scoped", out)
    ref2, _ = switched("app", out)  # the reference twice: the noise floor of live values
    bad = 0
    for mode in ("light", "dark"):
        row = {n: diff(ref[mode][n], new[mode][n]) for n in PAGES}
        floor = {n: diff(ref[mode][n], ref2[mode][n]) for n in PAGES}
        print(mode, "scoped vs app-wide:", row)
        print(mode, "  noise floor (app-wide twice):", floor)
        print(mode, "  scoped vs fresh start:", {n: diff(fr[mode][n], new[mode][n]) for n in PAGES})
        bad += sum(1 for n in PAGES if row[n] > max(2 * floor[n], 1500))  # live content (dots, rings) moves a little
    print("switch ms, app-wide :", [round(t, 1) for t in ref_times])
    print("switch ms, scoped   :", [round(t, 1) for t in new_times])
    print("PAGES THAT DIFFER FROM THE APP-WIDE RESULT:", bad)
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
