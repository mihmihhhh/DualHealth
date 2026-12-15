"""Screenshots of the guide itself (the sheet, not the pictures in it), for review.

    uv run python tools/guide_preview.py OUT_DIR [--theme dark|light] [--lang ar] [--windows] [topic ...]

Opens the real window on the simulator, offscreen, at 1280 x 820, opens the guide and saves one PNG per name given:
"list" for the list of topics, or a topic key (overview, checkup, sticks, buttons, triggers, haptics, sound, history,
settings, compat, reset). With no names: the list and every topic. --windows adds the Windows-only Compatibility topic
on any computer. DSH_EDITION=lite shows the Lite guide.
"""

from __future__ import annotations

import argparse
import functools
import os
import tempfile
from pathlib import Path

os.environ["DSH_REDUCED_MOTION"] = "1"
os.environ.setdefault("DSH_DATA_DIR", tempfile.mkdtemp(prefix="dsh-guide-preview-"))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("out", type=Path)
    ap.add_argument("names", nargs="*")
    ap.add_argument("--theme", choices=("dark", "light"), default="dark")
    ap.add_argument("--lang", default="")
    ap.add_argument("--windows", action="store_true")
    args = ap.parse_args()

    from dualsense_health import i18n
    from dualsense_health.monitor import settings
    from dualsense_health.sim.driver import AppDriver
    from dualsense_health.ui.guide import sheet, topics

    settings.save("intro", False)
    settings.save("welcome_seen", 99)
    if args.lang:
        i18n.set_language(args.lang)
    if args.windows:
        sheet.topics = functools.partial(topics.topics, platform="win32")
    d = AppDriver("offset", mode=args.theme, size=(1280, 820))
    d.pump(2.0)
    d.window.show_guide()
    d.pump(0.8)
    g = d.window.guide_sheet
    names = args.names or ["list", *(t.key for t in g.topics)]
    args.out.mkdir(parents=True, exist_ok=True)
    for name in names:
        g.show_list() if name == "list" else g.goto(name)
        d.pump(0.6)
        d.shot(args.out / f"{name}.png")
        print("saved", args.out / f"{name}.png")
    d.close()


if __name__ == "__main__":
    main()
