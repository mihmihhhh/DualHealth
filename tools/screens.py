"""Render every page of the real app (simulated controller) in light and dark, for design review.

Usage: uv run python tools/screens.py [out_dir] [scenario]
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["DSH_REDUCED_MOTION"] = "0"  # screenshots should show the live background
from dualsense_health.sim.driver import AppDriver  # noqa: E402
from dualsense_health.ui.main_window import PAGES

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "<local media folder>/ds/redesign").expanduser()
SCENARIO = sys.argv[2] if len(sys.argv) > 2 else "offset"

for mode in ("light", "dark"):
    d = AppDriver(SCENARIO, mode=mode, size=(1280, 820))
    d.sim.hold("triangle")
    d.sim.press("cross", 400)
    d.sim.set_triggers(120, 30)
    d.sim.touch([(700, 400)])
    d.pump(1.2)
    for name in PAGES:
        d.page(name)
        d.pump(0.5)
        d.shot(OUT / f"{mode}_{PAGES.index(name)}_{name.split()[0].lower()}.png")
    d.close()
print("saved to", OUT)
