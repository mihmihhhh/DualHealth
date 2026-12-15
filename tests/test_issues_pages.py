"""The app's tests feed the known-issues record of the connected controller (health/issues.py), and the light-bar
cues are only offered on a controller whose light bar was confirmed (diagnostics/light_cues.py). Real pages in the
simulated app; History in a scratch folder."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")


@pytest.fixture
def driver(monkeypatch, tmp_path):
    from PySide6.QtWidgets import QMessageBox

    from dualsense_health.sim import device as simdev
    from dualsense_health.sim.driver import AppDriver

    simdev.SIM_NVM.clear()
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    made = []

    def make(scenario="healthy"):
        d = AppDriver(scenario)
        made.append(d)
        return d

    yield make
    for d in made:
        d.close()


def known(d):
    from dualsense_health.health import issues
    from dualsense_health.storage.history import HistoryStore

    store = HistoryStore()
    try:
        return {i.key: i for i in issues.known(store, d.hub.info.mac)}
    finally:
        store.close()


def test_a_bouncing_button_in_the_bounce_test_goes_on_record(driver):
    d = driver("chatter")
    page = d.page("Buttons")
    page.toggle_bounce()
    for _ in range(20):
        d.sim.press("cross", 60)
        d.pump(0.12)
    page.toggle_bounce()
    d.pump(0.3)
    i = known(d)["button:cross:bounce"]
    assert i.active and i.level == "bad" and i.first_source() == "buttons_test" and "Cross" in i.title


def test_a_clean_bounce_test_resolves_what_play_noticed(driver):
    from dualsense_health.health import issues
    from dualsense_health.storage.history import HistoryStore

    d = driver("healthy")
    store = HistoryStore()
    try:
        issues.note(store, d.hub.info.mac, "button:cross:bounce", "watch", "Cross is bouncing", source="tracking")
    finally:
        store.close()
    page = d.page("Buttons")
    page.toggle_bounce()
    for _ in range(20):
        d.sim.press("cross", 60)
        d.pump(0.12)
    page.toggle_bounce()
    d.pump(0.3)
    i = known(d)["button:cross:bounce"]
    assert not i.active and [e["what"] for e in i.log] == ["noticed", "resolved"]


def test_a_retest_is_not_a_finding(driver):
    """Two buttons tapped = "retest": nothing recorded."""
    d = driver("healthy")
    page = d.page("Buttons")
    page.toggle_bounce()
    for _ in range(6):
        d.sim.press("cross", 60)
        d.pump(0.1)
        d.sim.press("circle", 60)
        d.pump(0.1)
    page.toggle_bounce()
    d.pump(0.3)
    assert known(d) == {}


def test_a_dead_motor_in_the_haptics_check_goes_on_record(driver):
    d = driver("dead-rumble")
    page = d.page("Haptics")
    page.start_check()
    d.pump(4.5)
    rec = known(d)
    assert rec["haptics:left"].active and rec["haptics:left"].level == "bad"
    assert "haptics:right" not in rec  # a good side with nothing open: nothing to record


def test_the_light_answer_locks_and_unlocks_the_cues(driver, monkeypatch):
    from dualsense_health.diagnostics import light_cues, lights
    from dualsense_health.monitor import settings

    fast = lights.lightbar_steps
    monkeypatch.setattr(lights, "lightbar_steps", lambda: [lights.LightStep(s.label, 0.03, s.lightbar, s.player_leds,
                                                                            s.mute_led) for s in fast()])
    d = driver("healthy")
    settings.save(light_cues.SETTING, True)
    assert light_cues.available(d.hub, "buttons_bounce")[0] is False  # never confirmed: locked
    page = d.page("Sound & light")
    page.test_lightbar()
    d.pump(0.6)
    page.yes_btn.click()
    assert light_cues.available(d.hub, "buttons_bounce") == (True, "")
    assert light_cues.available(d.hub, "internal_check")[0] is False  # never during the internal check
    page.test_lightbar()
    d.pump(0.6)
    page.no_btn.click()  # the lights failed later: locked again, and it's on record
    assert light_cues.available(d.hub, "buttons_bounce")[0] is False
    assert known(d)["lights:lightbar"].level == "bad"


def test_cues_show_phases_and_put_the_light_back(driver):
    from dualsense_health.diagnostics import light_cues
    from dualsense_health.monitor import settings

    d = driver("healthy")
    settings.save(light_cues.SETTING, True)
    light_cues.confirm(d.hub, True)
    before = d.hub.output.lightbar
    cue = light_cues.LightCue(d.hub, "buttons_bounce")
    assert cue.on and cue.show("ready") and d.sim.output.lightbar == light_cues.READY.colour
    assert cue.show(light_cues.GO) and d.sim.output.lightbar == light_cues.GO.colour
    cue.end()
    cue.end()  # twice is fine
    assert d.hub.output.lightbar == before


def test_cues_do_nothing_when_the_setting_is_off(driver):
    from dualsense_health.diagnostics import light_cues

    d = driver("healthy")
    light_cues.confirm(d.hub, True)
    cue = light_cues.LightCue(d.hub, "buttons_bounce")  # setting off by default
    assert not cue.on and cue.show("go") is False
    assert d.sim.output.lightbar != light_cues.GO.colour


def test_cues_survive_a_disconnect(driver):
    from dualsense_health.diagnostics import light_cues
    from dualsense_health.monitor import settings

    d = driver("healthy")
    settings.save(light_cues.SETTING, True)
    light_cues.confirm(d.hub, True)
    cue = light_cues.LightCue(d.hub, "sticks_drift")
    cue.show("go")
    d.sim.unplug()
    d.pump(0.3)
    cue.end()  # never raises
