"""Render the History page (seeded data, no controller) in light and dark, for design review.

Usage: DSH_DATA_DIR=/tmp/dsh-hist uv run python tools/history_screens.py DB.sqlite [out_dir]
Make the data first with tools/seed_history.py.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["DSH_REDUCED_MOTION"] = "1"  # still frames: the charts are fully drawn

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QHBoxLayout, QVBoxLayout  # noqa: E402

from dualsense_health.ui import theme  # noqa: E402
from dualsense_health.ui.ambient import AmbientStage  # noqa: E402
from dualsense_health.ui.design import TextNav  # noqa: E402
from dualsense_health.ui.hub import ControllerHub  # noqa: E402
from dualsense_health.ui.main_window import CORNER, PAGES  # noqa: E402
from dualsense_health.ui.pages.history import HistoryPage  # noqa: E402

DB = Path(sys.argv[1]).expanduser()
OUT = Path(sys.argv[2] if len(sys.argv) > 2 else "<local media folder>/dsh-history").expanduser()
OUT.mkdir(parents=True, exist_ok=True)
SIZE = (1180, 800)

app = QApplication([])


def pump(seconds: float) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)


def shot(mode: str, db: Path, name: str, period: str = "30d", hover: tuple[str, float] | None = None) -> None:
    theme.apply(app, mode)
    hub = ControllerHub()
    page = HistoryPage(hub, store_path=db)
    page.switch.select(period, emit=False)
    page.period = period
    stage = AmbientStage()
    root = QVBoxLayout(stage)
    root.setContentsMargins(44, 34, 44, 28)
    items = [p for p in PAGES if p not in CORNER]
    nav = TextNav(items)
    nav.select(items.index("History"), emit=False)
    top = QHBoxLayout()
    top.addStretch(1)
    top.addWidget(nav)
    top.addStretch(1)
    root.addLayout(top)
    root.addWidget(page, 1)
    root.addSpacing(14)
    bottom = QHBoxLayout()
    page.hint.setFixedWidth(360)
    bottom.addWidget(page.hint)
    bottom.addStretch(1)
    page.actions.setFixedWidth(460)
    bottom.addWidget(page.actions)
    root.addLayout(bottom)
    stage.resize(*SIZE)
    stage.show()
    pump(1.2)
    if hover:  # move the mouse over a chart to see its read-out
        from PySide6.QtCore import QEvent, QPointF
        from PySide6.QtGui import QMouseEvent

        chart = getattr(page, hover[0])
        pos = QPointF(chart.width() * hover[1], chart.height() * 0.6)
        none = Qt.MouseButton.NoButton
        chart.mouseMoveEvent(QMouseEvent(QEvent.Type.MouseMove, pos, chart.mapToGlobal(pos), none, none,
                                         Qt.KeyboardModifier.NoModifier))
        pump(0.2)
    stage.grab().save(str(OUT / f"{name}.png"))
    page.hide()
    page._pool.waitForDone(2000)
    stage.close()


for mode in ("dark", "light"):
    shot(mode, DB, f"history_{mode}")
shot("dark", DB, "history_dark_7d", "7d")
shot("dark", DB, "history_dark_all", "all")
shot("dark", DB, "history_dark_hover", "30d", ("drift", 0.8))
shot("light", DB, "history_light_hover_usage", "30d", ("usage", 0.3))
shot("dark", OUT / "no-such-history.sqlite", "history_dark_empty")
shot("light", OUT / "no-such-history.sqlite", "history_light_empty")
print("saved to", OUT)
