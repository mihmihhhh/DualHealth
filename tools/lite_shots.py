"""Screenshots of DualHealth Lite (the real window, simulated controller) for review.

    DSH_EDITION=lite uv run python tools/lite_shots.py [out_dir] [language]

Writes, in dark and light at 1280 x 820: the first page, the page menu open, the Checkup page (chips, Checkup and Internals
only), Sound & light with the Lights menu open (light bar, player lights, mute light), Settings and About. With a language
code as the second argument (e.g. ar) only that language is rendered, dark.
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("DSH_EDITION", "lite")
os.environ["DSH_REDUCED_MOTION"] = "0"
os.environ.setdefault("DSH_DATA_DIR", tempfile.mkdtemp(prefix="dsh-lite-shots-"))

from dualsense_health import edition, i18n  # noqa: E402
from dualsense_health.sim.driver import AppDriver  # noqa: E402

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "<local media folder>/dualsense-lite").expanduser()
LANG = sys.argv[2] if len(sys.argv) > 2 else ""
OUT.mkdir(parents=True, exist_ok=True)
assert edition.lite(), "run with DSH_EDITION=lite"


def shot_with_popups(d, path: Path, popups) -> None:
    """The window grab leaves menus out (they are their own windows): paint the open ones on top, where they are."""
    from PySide6.QtGui import QPainter

    pm = d.window.grab()
    p = QPainter(pm)
    for m in popups:
        if m is not None and m.isVisible():
            p.drawPixmap(d.window.mapFromGlobal(m.pos()), m.grab())
    p.end()
    pm.save(str(path))


def run(mode: str, tag: str) -> None:
    d = AppDriver("offset", mode=mode, size=(1280, 820))
    w = d.window
    d.pump(2.5)
    d.shot(OUT / f"{tag}-1-first-page.png")
    w.nav.toggle()
    d.pump(0.8)
    d.shot(OUT / f"{tag}-2-page-menu.png")
    w.menu_panel.close_menu()
    d.pump(0.4)
    d.page("Checkup")
    d.pump(2.5)  # the chips need a few seconds of stick readings
    d.shot(OUT / f"{tag}-3-checkup.png")
    page = d.page("Sound & light")
    d.pump(0.6)
    d.shot(OUT / f"{tag}-4-sound-and-light.png")
    page.lights_btn.click()  # the Lights menu: player lights, mute light, then the tests
    d.pump(0.6)
    menu = page.lights_btn.menu_
    sub = menu.actions()[0].menu()
    if sub is not None:
        sub.popup(menu.pos() + menu.actionGeometry(menu.actions()[0]).topRight())
    d.pump(0.5)
    shot_with_popups(d, OUT / f"{tag}-5-lights-menu.png", [menu, sub])
    menu.close()
    d.pump(0.2)
    d.page("Settings")
    d.pump(0.8)
    d.shot(OUT / f"{tag}-6-settings.png")
    w.show_about()
    d.pump(1.0)
    d.shot(OUT / f"{tag}-7-about.png")
    d.close()


if LANG:
    i18n.set_language(LANG)
    run("dark", f"lang-{LANG}-dark")
else:
    for mode in ("dark", "light"):
        run(mode, mode)
print("saved to", OUT)
