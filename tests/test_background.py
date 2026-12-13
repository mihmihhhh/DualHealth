"""Background mode (§44): minimised or covered, the app does next to nothing; health recording carries on."""

from __future__ import annotations

import time

import pytest

pytest.importorskip("PySide6")


@pytest.fixture
def driver(monkeypatch, tmp_path):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DSH_REDUCED_MOTION", "0")
    from dualsense_health.sim.driver import AppDriver
    from dualsense_health.ui.activity import FRONT, activity

    made = []

    def make(scenario="healthy"):
        d = AppDriver(scenario, size=(1280, 820))
        made.append(d)
        return d

    yield make
    activity().force(FRONT)
    for d in made:
        d.close()


def test_away_stops_animation_and_slows_the_ui(driver):
    from dualsense_health.sound import player
    from dualsense_health.ui.activity import AWAY, BEHIND, FRONT, activity
    from dualsense_health.ui.hub import AWAY_HZ, BEHIND_HZ, UI_HZ

    d = driver()
    w = d.window
    orbit = w.pages[0].orbit
    d.pump(0.5)
    assert w.stage._timer.isActive() and orbit._timer.isActive()
    activity().force(AWAY)
    assert not w.stage._timer.isActive() and not orbit._timer.isActive()
    assert w.hub._timer.interval() == 1000 // AWAY_HZ
    assert player()._active is False, "the music fades away"
    activity().force(BEHIND)
    assert w.stage._timer.isActive() and w.hub._timer.interval() == 1000 // BEHIND_HZ
    activity().force(FRONT)
    from dualsense_health.ui.ambient import FPS

    assert FPS == 60 and w.stage._timer.interval() == 1000 // FPS and orbit._timer.isActive()  # §58
    assert w.hub._timer.interval() == 1000 // UI_HZ and player()._active is True


def test_health_recording_carries_on_while_away(driver):
    from dualsense_health.ui.activity import AWAY, activity

    d = driver()
    activity().force(AWAY)
    before = d.hub.reader.stats().reports
    d.pump(1.0)
    assert d.hub.reader.stats().reports - before > 150, "every report is still read (and recorded)"


def test_a_measurement_keeps_full_rate_while_away(driver):
    from dualsense_health.ui.activity import AWAY, activity
    from dualsense_health.ui.hub import UI_HZ

    d = driver()
    activity().force(AWAY)
    d.hub.begin_recording()
    assert d.hub._timer.interval() == 1000 // UI_HZ
    d.hub.end_recording()
    assert d.hub._timer.interval() > 1000 // UI_HZ


def test_reconnects_while_away(driver):
    from dualsense_health.ui.activity import AWAY, activity

    d = driver()
    activity().force(AWAY)
    d.sim.unplug()
    d.wait_reconnected(timeout=5)  # retries are timed, not counted in (now slower) ticks


def test_minimising_during_the_intro_ends_it(driver, monkeypatch):
    monkeypatch.setenv("DSH_INTRO", "1")
    from dualsense_health.ui.activity import AWAY, activity

    d = driver()
    assert d.window.intro is not None
    activity().force(AWAY)
    d.pump(0.2)
    assert d.window.intro is None


def test_page_timers_run_only_while_shown(driver):
    d = driver()
    buttons = d.page("Buttons")
    assert buttons.refresh.isActive()
    settings = d.page("Settings")
    d.pump(0.6)
    assert not buttons.refresh.isActive() and settings._timer.isActive()
    d.page("Overview")
    d.pump(0.6)
    assert not settings._timer.isActive()


class _Stream:
    def __init__(self) -> None:
        self.active = True

    def stop(self) -> None:
        self.active = False

    def start(self) -> None:
        self.active = True


def test_a_silent_app_stops_its_audio_stream():
    """No audio thread mixing zeros and no audio device kept awake once everything has faded."""
    import numpy as np

    from dualsense_health.sound import mixer

    p = mixer.Player()
    p._stream = _Stream()
    p._loop = np.zeros((4800, 2), np.float32)
    p.enabled = True
    p.set_active(False)
    p._gain = 0.0
    p._maybe_pause()
    assert not p._stream.active
    p._sounds["move"] = np.zeros((480, 2), np.float32)
    p.play("move")
    assert p._stream.active, "a sound wakes it"
    with p._lock:
        p._voices.clear()
    p._maybe_pause()
    assert not p._stream.active
    p.set_active(True)
    assert p._stream.active, "the music coming back wakes it"
    time.sleep(0)  # (timers are daemon threads; nothing to join)
