"""Settings must not twitch: the 2 s status refresh used to apply the full margins and take them back, and re-laid the
page out even when the status text had not changed (owner, 2026-12-14)."""
from __future__ import annotations

import sys

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication


class _Hub(QObject):
    info = None
    ds = None
    connected = Signal(object)
    disconnected = Signal(object)


def _page(monkeypatch, tmp_path):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(sys, "platform", "darwin")
    from dualsense_health.ui.pages import settings_page as sp

    QApplication.instance() or QApplication([])
    page = sp.SettingsPage(_Hub(), lambda *_: None, lambda *_: None)
    return sp, page


def test_refresh_never_moves_the_margins_or_relays_out_the_same_text(monkeypatch, tmp_path):
    sp, page = _page(monkeypatch, tmp_path)
    page.resize(1100, 700)  # roomy: the full margins fit
    page.show()
    QApplication.processEvents()

    class _Proc:
        def cpu_percent(self, interval=None):
            return 1.5

        def memory_info(self):
            class M:
                rss = 90e6
            return M()

    monkeypatch.setattr(sp.control, "running_pid", lambda: 4242)
    monkeypatch.setattr(sp.psutil, "Process", lambda pid: _Proc())
    page.track.on = True  # the background tracker is on: the status line shows "Running"

    calls: list[str] = []
    real = page.track_status.set_html
    monkeypatch.setattr(page.track_status, "set_html", lambda html: (calls.append(html), real(html))[1])

    lay = page.wrap.layout()
    page._refresh()
    QApplication.processEvents()
    first = lay.contentsMargins()
    first_calls = len(calls)
    assert first_calls == 1  # the text was set once

    for _ in range(6):
        page._refresh()
        page._squeeze()
        QApplication.processEvents()
        m = lay.contentsMargins()
        assert (m.left(), m.top(), m.right(), m.bottom()) == (first.left(), first.top(), first.right(), first.bottom())
    assert len(calls) == first_calls  # same text: no re-layout of the page


def test_squeeze_is_stable_when_the_page_is_too_short(monkeypatch, tmp_path):
    """Short window: the margins give up room once, then stay put on every later call (no full-then-trim flicker)."""
    _sp, page = _page(monkeypatch, tmp_path)
    page.resize(1100, 380)
    page.show()
    QApplication.processEvents()
    lay = page.wrap.layout()
    page._squeeze()
    QApplication.processEvents()
    settled = (lay.contentsMargins().top(), lay.contentsMargins().bottom())
    seen = []
    for _ in range(5):
        page._squeeze()
        seen.append((lay.contentsMargins().top(), lay.contentsMargins().bottom()))
    assert all(s == settled for s in seen)
