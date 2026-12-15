"""A PS4 or PS3 controller gets a short message instead of "Looking for a controller…" forever (owner, 2026-12-13)."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from dualsense_health import device  # noqa: E402
from dualsense_health.ui import hub as hubmod  # noqa: E402


@pytest.fixture
def hub(monkeypatch, tmp_path):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    QApplication.instance() or QApplication([])
    monkeypatch.setattr(hubmod, "discover", lambda: [])
    h = hubmod.ControllerHub()
    said: list[str] = []
    h.error.connect(said.append)
    return h, said


def _pads(monkeypatch, pads):
    monkeypatch.setattr(hubmod, "other_pads", lambda: pads)


def test_ps4_controller_is_named_once(hub, monkeypatch):
    h, said = hub
    _pads(monkeypatch, [("PS4", "DualShock 4")])
    for _ in range(3):
        h._try_connect()
    assert said == ["PS4 controller: not supported"] and h.other_pad == "DualShock 4 (PS4)"


def test_ps3_controller_and_back_to_looking_when_it_goes(hub, monkeypatch):
    h, said = hub
    _pads(monkeypatch, [("PS3", "DualShock 3")])
    h._try_connect()
    _pads(monkeypatch, [])
    h._try_connect()
    h._try_connect()
    assert said == ["PS3 controller: not supported", "Looking for a controller…"] and h.other_pad is None


def test_nothing_connected_says_nothing(hub, monkeypatch):
    h, said = hub
    _pads(monkeypatch, [])
    h._try_connect()
    assert said == []


def test_product_ids_are_recognised(monkeypatch):
    fake = [{"product_id": 0x09CC}, {"product_id": 0x05C4}, {"product_id": 0x0268}, {"product_id": 0x0CE6}]
    monkeypatch.setattr(device.hid, "enumerate", lambda vid: fake)
    assert device.other_pads() == [("PS4", "DualShock 4"), ("PS3", "DualShock 3")]


def test_help_connection_check_names_it(monkeypatch):
    from dualsense_health.troubleshoot import connection

    monkeypatch.setattr(connection.hid, "enumerate", lambda vid: [{"product_id": 0x09CC}])
    monkeypatch.setattr(connection, "discover", lambda: [])
    monkeypatch.setattr(connection, "running_conflicts", lambda: [])
    first = connection.diagnose()[0]
    assert first.status == "bad" and "DualShock 4 (PS4 controller)" in first.detail and "supported yet" in first.detail
