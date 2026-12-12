"""Motion details found in the visual walkthrough (tools/walkthrough.py, 2026-12-12): the plain intro, the nav ink
travelling with its pill, page changes without a first-frame flash, and no "No controller" flash on a quick
reconnect."""

from __future__ import annotations

import time

import pytest

pytest.importorskip("PySide6")


@pytest.fixture
def driver(monkeypatch, tmp_path):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DSH_REDUCED_MOTION", "0")  # these tests are about the motion itself
    from dualsense_health.sim.driver import AppDriver

    made = []

    def make(scenario="healthy"):
        d = AppDriver(scenario, size=(1280, 820))
        made.append(d)
        return d

    yield make
    for d in made:
        d.close()


def test_intro_is_plain_and_one_scene_at_a_time():
    """No light point or halo; titles are gone before the field lifts (no double exposure)."""
    from dualsense_health.ui import intro

    src = open(intro.__file__).read()
    assert "glow(" not in src and "QRadialGradient" not in src
    assert intro.TITLES_OUT_AT < intro.FADE_OUT_AT < intro.TOTAL_S
    assert intro.ICON_AT < intro.NAME_AT < intro.CREDIT_AT < intro.TITLES_OUT_AT


def test_intro_clock_waits_for_its_music(driver, monkeypatch):
    from dualsense_health.sound import player
    from dualsense_health.ui.intro import IntroOverlay

    d = driver()
    p = player()
    monkeypatch.setattr(p, "will_play", lambda: True)
    p.started.pop("intro", None)
    ov = IntroOverlay(d.window.stage)
    ov.start()
    d.pump(0.25)
    assert ov.elapsed() == 0.0, "holds the first frame until the music starts"
    p.started["intro"] = time.monotonic()
    d.pump(0.1)
    assert 0.0 < ov.elapsed() < 0.2
    ov.skip()
    d.pump(0.6)


def test_intro_never_waits_forever_without_music(driver, monkeypatch):
    from dualsense_health.sound import player
    from dualsense_health.ui.intro import MAX_SYNC_WAIT_S, IntroOverlay

    d = driver()
    p = player()
    monkeypatch.setattr(p, "will_play", lambda: True)
    p.started.pop("intro", None)
    ov = IntroOverlay(d.window.stage)
    ov.start()
    d.pump(MAX_SYNC_WAIT_S + 0.2)
    assert ov.elapsed() > 0.0
    ov.skip()
    d.pump(0.6)


def test_nav_ink_travels_with_the_pill(driver):
    d = driver()
    nav = d.window.nav
    far = len(nav.items) - 1
    nav.select(far)
    d.pump(0.03)
    assert nav._lit(far) < 0.5, "the far name isn't lit before the pill gets there"
    d.pump(0.8)
    assert nav._lit(far) == pytest.approx(1.0) and nav._lit(0) == pytest.approx(0.0)


def test_page_change_has_no_first_frame_flash(driver):
    d = driver()
    stack = d.window.stack
    stack.setCurrentIndex(1)
    eff = stack.currentWidget().graphicsEffect()
    assert eff is not None and eff.opacity() < 0.05
    stack.setCurrentIndex(2)  # a second change while the first runs lands the first one cleanly
    assert stack.widget(1).graphicsEffect() is None
    d.pump(0.8)
    from PySide6.QtCore import QEvent

    d.app.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)  # processEvents alone leaves deleteLater
    assert stack.currentWidget().graphicsEffect() is None
    assert len([c for c in stack.children() if c.metaObject().className() == "QLabel"]) == 0, "snapshots cleaned up"


def test_quick_reconnect_never_flashes_the_offline_veil(driver):
    d = driver()
    d.pump(0.3)
    d.sim.unplug()  # the simulated hub reconnects within ~0.5 s
    seen = False
    end = time.monotonic() + 2.0
    while time.monotonic() < end:
        d.pump(0.03)
        seen |= d.window.offline.isVisible()
    assert not seen


def test_reduced_motion_dissolves_instead_of_sliding(driver):
    d = driver()
    d.window.set_reduced_motion(True)
    try:
        nav = d.window.nav
        nav.select(len(nav.items) - 1)
        assert nav._x == nav._left(len(nav.items) - 1), "the pill doesn't glide"
        stack = d.window.stack
        before = stack.widget(2).geometry().topLeft()
        stack.setCurrentIndex(2)
        d.pump(0.05)
        assert stack.currentWidget().pos() == before, "the page doesn't rise"
    finally:
        d.window.set_reduced_motion(False)
