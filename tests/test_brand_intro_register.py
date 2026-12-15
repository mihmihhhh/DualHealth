"""DualHealth brand, opening titles and controller registration (§41)."""

from __future__ import annotations

import time

import numpy as np
import pytest

from dualsense_health.sound import synth
from dualsense_health.storage import registry


@pytest.fixture(autouse=True)
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    return tmp_path


# ---------------------------------------------------------------------------------------------- registry
def test_model_numbers_are_cleaned_up_but_never_rejected():
    assert registry.normalise_model(" cfi zct1w ") == "CFI-ZCT1W"
    assert registry.normalise_model("ZCT2W") == "CFI-ZCT2W"
    assert registry.normalise_model("cfi-zcp1") == "CFI-ZCP1"
    assert registry.normalise_model("my label is torn") == "MYLABELISTORN"  # kept as typed (§23)
    assert registry.model_looks_valid("CFI-ZCT1W") and not registry.model_looks_valid("HELLO")
    assert registry.detect_model(0x514) == "CFI-ZCT1W" and registry.detect_model(None) == ""


@pytest.mark.parametrize("text,want", [("03/2025", "2025-03"), ("3/25", "2025-03"), ("2025-03", "2025-03"),
                                       ("March 2025", "2025-03"), ("mar. 2025", "2025-03"), ("", ""),
                                       ("13/2025", None), ("01/2019", None), ("soon", None), ("12/2099", None)])
def test_purchase_month(text, want):
    assert registry.parse_purchase(text) == want


def test_registration_round_trip_and_corrupt_file(data):
    mac = "AA:BB:CC:DD:EE:FF"
    assert registry.needs_asking(mac)
    registry.save(mac, registry.Registration(model_code="CFI-ZCT1W", nickname="Blue one", registered=1.0))
    assert not registry.needs_asking(mac) and registry.display_name(mac) == "Blue one"
    (data / "controllers.json").write_text("{broken")
    # §59: a damaged file falls back to the last good copy: the controller is still remembered
    assert not registry.needs_asking(mac) and registry.display_name(mac) == "Blue one"
    (data / "controllers.json").write_text("{broken")
    (data / "controllers.json.bak").write_text("{broken too")  # no good copy anywhere: asks again, never crashes
    assert registry.needs_asking(mac) and registry.get(mac) is None and registry.display_name(mac) == "DualSense"


# ---------------------------------------------------------------------------------------------- intro music
def test_intro_music_is_gentle():
    x = synth.intro()
    mono = np.abs(x.mean(axis=1))
    assert 20 * np.log10(mono.max()) <= -20, "never loud"
    assert np.argmax(mono >= 0.5 * mono.max()) / synth.RATE >= 1.0, "swells in, never starts loud"
    assert np.max(np.abs(x[-48:])) < 1e-3 and np.isfinite(x).all()


# ---------------------------------------------------------------------------------------------- in the window
pytest.importorskip("PySide6")


def drive(monkeypatch, **env):
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    from dualsense_health.sim.driver import AppDriver

    return AppDriver("healthy", size=(1280, 820))


def test_intro_plays_then_the_app_blooms_in(monkeypatch):
    monkeypatch.setenv("DSH_REDUCED_MOTION", "0")
    d = drive(monkeypatch, DSH_INTRO="1")
    try:
        w = d.window
        d.pump(0.3)
        assert w.intro.isVisible()
        end = time.monotonic() + 9
        while time.monotonic() < end and w.intro is not None:
            d.pump(0.1)
        assert w.intro is None
        # the bloom (5 staggers + one fade, ~2.1 s) starts just before the intro is gone: wait for it, don't time it
        end = time.monotonic() + 15  # generous: a loaded machine (the 4-shard run) stretches the timers a lot
        while time.monotonic() < end and not all(x.graphicsEffect() is None for x in w._bloom_targets):
            d.pump(0.1)
        assert all(x.graphicsEffect() is None for x in w._bloom_targets), "the app must end fully visible"
        assert not getattr(w.nav, "_kbd_focus", False), "no keyboard focus ring after the intro"
    finally:
        d.close()


def test_any_key_skips_the_intro(monkeypatch):
    monkeypatch.setenv("DSH_REDUCED_MOTION", "0")
    d = drive(monkeypatch, DSH_INTRO="1")
    try:
        d.pump(0.5)
        intro = d.window.intro
        intro.skip()
        d.pump(1.0)
        with pytest.raises(RuntimeError):
            intro.isVisible()  # finished and deleted within a second
    finally:
        d.close()


def test_no_intro_with_reduced_motion_or_when_switched_off(monkeypatch):
    from dualsense_health.monitor import settings

    d = drive(monkeypatch, DSH_INTRO="1", DSH_REDUCED_MOTION="1")
    try:
        assert not d.window._intro_due
    finally:
        d.close()
    settings.save("intro", False)
    d = drive(monkeypatch, DSH_INTRO="1", DSH_REDUCED_MOTION="0")
    try:
        assert not d.window._intro_due
    finally:
        d.close()


def test_register_once_then_never_asked_again(monkeypatch):
    d = drive(monkeypatch, DSH_REGISTER="1")
    try:
        d.pump(1.5)
        sheet = d.window.register
        assert sheet.isVisible() and sheet.model.text() == "CFI-ZCT1W"  # pre-filled from the firmware
        sheet.bought.setText("13/2025")
        sheet.save()
        assert sheet.isVisible() and "month and year" in sheet.bought_note.text()  # explained, not lost
        sheet.bought.setText("03/2025")
        sheet.name.setText("Main controller")
        sheet.save()
        d.pump(0.6)
        assert not sheet.isVisible()
        reg = registry.get(d.hub.info.mac)
        assert reg.purchase == "2025-03" and reg.model_source == "detected" and reg.nickname == "Main controller"
        assert "Main" in d.window.subtitle.text() and "…" not in d.window.subtitle.text()  # whole word if short
        assert "Main controller" in d.window.subtitle.toolTip()
        assert not registry.needs_asking(d.hub.info.mac)
    finally:
        d.close()


def test_skip_is_remembered(monkeypatch):
    d = drive(monkeypatch, DSH_REGISTER="1")
    try:
        d.pump(1.5)
        d.window.register.skip()
        assert not registry.needs_asking(d.hub.info.mac)
        assert registry.get(d.hub.info.mac).model_code == "CFI-ZCT1W"  # the detected model is still kept
    finally:
        d.close()
