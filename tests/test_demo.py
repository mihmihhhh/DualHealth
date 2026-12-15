""""No DualSense? Try a demo" (owner, 2026-12-15): someone without the controller sees the app, the 3D model included,
on the simulated healthy controller. A window of its own, with throwaway data: the person's history is never touched."""

from __future__ import annotations

import os
import sys

import pytest

from dualsense_health import launch


def test_from_source_the_demo_is_the_app_on_the_simulated_healthy_controller(monkeypatch):
    monkeypatch.setattr(launch, "frozen", lambda: False)
    assert launch.demo_command("py") == ["py", "-m", "dualsense_health", "--simulate", "healthy"]


def test_a_packaged_app_starts_itself_again_with_the_switch(monkeypatch):
    monkeypatch.setattr(launch, "frozen", lambda: True)
    assert launch.demo_command("DualHealth.exe") == ["DualHealth.exe", "--simulate", "healthy"]


def test_the_demo_gets_its_own_throwaway_data_and_no_console(monkeypatch, tmp_path):
    import tempfile

    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "temp"))  # the demo's folder lands in the test's own
    (tmp_path / "temp").mkdir()
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DSH_SIMULATE", "drift")
    calls = []
    assert launch.open_demo(popen=lambda cmd, **kw: calls.append((cmd, kw))) is True
    (cmd, kw), = calls
    assert cmd[-2:] == ["--simulate", "healthy"]
    data = kw["env"]["DSH_DATA_DIR"]
    assert data != str(tmp_path) and os.path.isdir(data) and "dualhealth-demo-" in data  # never the real folder
    assert "DSH_SIMULATE" not in kw["env"]  # the switch decides the scenario, not something left in the environment
    assert kw["creationflags"] == (0x08000000 if sys.platform == "win32" else 0)


def test_a_demo_that_cannot_start_says_so(monkeypatch, tmp_path):
    import tempfile

    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))

    def refuse(*_a, **_k):
        raise OSError("no")

    assert launch.open_demo(popen=refuse) is False


# ------------------------------------------------------------------------------------------ the button
@pytest.fixture
def qapp():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_the_no_controller_screen_offers_the_demo_and_it_opens_it(qapp):
    from PySide6.QtWidgets import QWidget

    from dualsense_health.ui.offline import OfflineVeil

    opened = []
    host = QWidget()
    veil = OfflineVeil(host, on_help=lambda: None, on_demo=lambda: opened.append(1))
    assert veil.demo is not None and "demo" in veil.demo.text()
    veil.demo.click()
    assert opened == [1]
    host.deleteLater()


def test_the_demo_window_itself_does_not_offer_another_demo(qapp, monkeypatch, tmp_path):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    from dualsense_health.monitor import settings

    settings.save("intro", False)
    from dualsense_health.sim.driver import AppDriver

    d = AppDriver("healthy", mode="dark", size=(1100, 900))
    assert d.window.offline.demo is None  # a simulated window: the demo is already what you see
    d.window.close()
