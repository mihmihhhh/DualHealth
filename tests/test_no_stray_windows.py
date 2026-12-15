"""No stray windows (owner, 2026-12-14): on Windows, opening History flashed many tiny windows. A widget shown
before it is placed in a page becomes its own top-level window for a moment (the Mac draws nothing). The rule:
before a widget has a parent, only ever hide it. These traps catch any widget that becomes a window while the app
is built, while pages are visited and while issue cards are made."""

from __future__ import annotations

import time

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QEvent, QObject  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from dualsense_health.health import issues  # noqa: E402
from dualsense_health.storage.history import HistoryStore  # noqa: E402

ALLOWED = ("TipWindow", "QTipLabel", "QMenu", "QComboBoxPrivateContainer", "MainWindow")


class _Spy(QObject):
    def __init__(self) -> None:
        super().__init__()
        self.windows: list[str] = []

    def eventFilter(self, o, e) -> bool:  # noqa: N802
        if e.type() == QEvent.Type.Show and isinstance(o, QWidget) and o.isWindow():
            if type(o).__name__ not in ALLOWED:
                self.windows.append(f"{type(o).__name__} {o.objectName()!r} {o.width()}x{o.height()}")
        return False


@pytest.fixture
def spy():
    app = QApplication.instance() or QApplication([])
    s = _Spy()
    app.installEventFilter(s)
    yield s
    app.removeEventFilter(s)


def test_issue_cards_never_flash_up_as_windows(spy, tmp_path):
    from dualsense_health.ui.pages import known_issues as ki

    store = HistoryStore(tmp_path / "h.sqlite")
    now = time.time()
    cid = "A4:C1:38:5B:7E:21"
    issues.note(store, cid, "button:l1:bounce", "bad", "L1 is bouncing", "13 in 627", "tracking", now - 2 * 86400)
    issues.note(store, cid, "impact", "watch", "10 hard knocks recorded", "", "tracking", now - 20 * 86400)
    issues.note(store, cid, "stick:right:range", "watch", "Right stick doesn't reach the edge", "", "sticks_test",
                now - 9 * 86400)
    issues.passed(store, cid, "stick:right:range", "sticks_test", "", now - 3 * 86400)
    w = ki.KnownIssues()
    w.show()
    QApplication.processEvents()
    spy.windows.clear()
    for _ in range(3):  # History rebuilds its cards on every visit
        w.set_issues(issues.known(store, cid), now)
        QApplication.processEvents()
    assert spy.windows == []
    w.close()
    store.close()


def test_the_status_slot_never_flashes_up_as_a_window(spy):
    from PySide6.QtWidgets import QLabel

    from dualsense_health.ui.pages.common import status_slot

    status = QLabel("")
    slot, idle = status_slot(status, "Press any button")
    QApplication.processEvents()
    assert spy.windows == []
    host = QWidget()
    from PySide6.QtWidgets import QVBoxLayout

    QVBoxLayout(host).addWidget(slot)
    host.show()
    QApplication.processEvents()
    assert idle.isVisible()  # still shown once it's in the page
    host.close()


def test_building_the_app_and_visiting_every_page_opens_no_stray_window(spy, monkeypatch, tmp_path):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    from dualsense_health.monitor import settings

    settings.save("intro", False)
    from dualsense_health.sim.driver import AppDriver
    from dualsense_health.ui.main_window import PAGES

    spy.windows.clear()
    d = AppDriver("chatter", size=(1280, 820))
    d.pump(1.0)
    for name in PAGES:
        d.page(name)
        d.pump(0.2)
    assert spy.windows == []
