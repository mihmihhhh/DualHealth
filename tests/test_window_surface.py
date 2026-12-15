"""The window is ready for the 3D view before it is first shown (owner, 2026-12-15): on Windows, skipping the intro
"closed the window and reopened it in the same place". Qt rebuilds a shown window when the 3D view (GPU composition)
arrives; a hidden 1x1 QQuickWidget made before the first show avoids it. The real check is a window handle that
stays the same through the intro (measured on the PC, §103); here: when the anchor is made, and that it stays out of
sight."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from dualsense_health import edition  # noqa: E402
from dualsense_health.ui import main_window  # noqa: E402


@pytest.fixture
def window():
    QApplication.instance() or QApplication([])
    w = QWidget()
    yield w
    w.deleteLater()


@pytest.mark.parametrize("platform", ["win32", "darwin"])
def test_the_full_app_gets_a_hidden_one_pixel_anchor(window, monkeypatch, platform):
    pytest.importorskip("PySide6.QtQuickWidgets")
    monkeypatch.setattr(main_window.sys, "platform", platform)
    monkeypatch.delenv("DSH_NO_3D", raising=False)
    monkeypatch.setattr(edition, "lite", lambda: False)
    anchor = main_window.prepare_3d_surface(window)
    assert anchor is not None and anchor.parent() is window
    assert anchor.isHidden() and anchor.width() == 1 and anchor.height() == 1  # never seen, never takes a click


@pytest.mark.parametrize("why", ["lite", "no-3d", "linux"])
def test_nothing_is_added_where_there_is_no_3d_view_or_no_rebuild(window, monkeypatch, why):
    monkeypatch.setattr(main_window.sys, "platform", "linux" if why == "linux" else "win32")
    monkeypatch.setattr(edition, "lite", lambda: why == "lite")  # Lite never loads Qt Quick or the web engine
    if why == "no-3d":
        monkeypatch.setenv("DSH_NO_3D", "1")
    else:
        monkeypatch.delenv("DSH_NO_3D", raising=False)
    assert main_window.prepare_3d_surface(window) is None
    assert window.findChildren(QWidget) == []


def test_main_prepares_the_window_before_it_is_first_shown():
    import inspect

    src = inspect.getsource(main_window.main)
    assert src.index("prepare_3d_surface(w)") < src.index("w.show()")
