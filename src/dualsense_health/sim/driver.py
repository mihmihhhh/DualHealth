"""AppDriver: run the real app window on a simulated controller and drive it from code.

This is how an agent (or a test) "uses the app" without hands on a controller:
    d = AppDriver("offset"); d.page("Sticks"); d.sim.flick_from("left", "top-left"); d.shot("x.png")
Runs offscreen by default (no visible window). Screenshots are real renders of the app.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("DSH_SILENT", "1")  # automated runs never make a sound on the computer
os.environ.setdefault("DSH_REDUCED_MOTION", "1")  # still background: keeps automated runs fast and deterministic

from PySide6.QtWidgets import QApplication  # noqa: E402

from .. import i18n  # noqa: E402
from ..ui import theme  # noqa: E402
from ..ui.main_window import DASHBOARD, PAGES, MainWindow  # noqa: E402


class AppDriver:
    def __init__(self, scenario: str = "healthy", mode: str = "dark", size: tuple[int, int] = (1100, 1000)) -> None:
        self.app = QApplication.instance() or QApplication([])
        i18n.apply_direction(self.app)
        theme.apply(self.app, mode)
        self.window = MainWindow(simulate=scenario)
        self.window.resize(*size)
        self.window.show()
        self.wait_connected()

    @property
    def hub(self):
        return self.window.hub

    @property
    def sim(self):
        return self.window.hub.ds  # SimDualSense

    def pump(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.app.processEvents()
            time.sleep(0.003)

    def wait_connected(self, timeout: float = 5.0) -> None:
        end = time.monotonic() + timeout
        while self.hub.ds is None and time.monotonic() < end:
            self.pump(0.05)
        if self.hub.ds is None:
            raise RuntimeError("simulated controller did not connect")
        self.pump(0.3)

    def wait_reconnected(self, timeout: float = 8.0) -> None:
        """After a restart/unplug: wait for the old device to drop and a new one to connect."""
        old = self.hub.ds
        end = time.monotonic() + timeout
        while (self.hub.ds is None or self.hub.ds is old) and time.monotonic() < end:
            self.pump(0.05)
        if self.hub.ds is None or self.hub.ds is old:
            raise RuntimeError("controller did not reconnect")
        self.pump(0.3)

    def page(self, name: str):
        aliases = {"Dashboard": DASHBOARD, "Troubleshoot": "Help"}  # DASHBOARD: Overview, or Lite's Checkup
        idx = PAGES.index(aliases.get(name, name))
        self.window.nav.select(idx)
        self.pump(0.2)
        return self.window.pages[idx]

    def shot(self, path: str | Path) -> Path:
        p = Path(path).expanduser()
        p.parent.mkdir(parents=True, exist_ok=True)
        self.window.grab().save(str(p))
        return p

    def close(self) -> None:
        self.window.close()
        self.pump(0.2)
