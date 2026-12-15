"""The opening whip (owner notes 2026-12-14, item 10): in the first second the waves come in fast, then slow down
smoothly into the slow background motion (the sliding half of it; tests/test_waves_morph.py holds the undulation).
It is a warp of the ONE shared wave clock (ui/waves.py `clock`), equal in the
Qt renderer (ambient / intro) and in bg.js, so the intro's hand-off to the 3D page's lines still matches."""

from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from dualsense_health.ui import intro, waves

BG_JS = Path(waves.__file__).parent / "view3d" / "web" / "js" / "bg.js"


def test_the_clock_starts_fast_and_eases_continuously_into_the_base_speed():
    assert waves.clock(0.0) == 0.0
    assert waves.clock_speed(0.0) > 50, "a whip: more than 50x the slow speed at the first instant"
    assert waves.clock(1.0) > 25, "the first second covers 25+ seconds' worth of slow motion"
    prev = waves.clock_speed(0.0)
    for i in range(1, 400):  # strictly falling, never a step up or down
        t = i * 0.01
        s = waves.clock_speed(t)
        assert 1.0 < s < prev
        assert prev - s < 0.06 * prev + 1e-9, f"smooth: no jump at t={t}"
        prev = s
    assert waves.clock_speed(waves.SETTLED_S) == pytest.approx(1.0, abs=0.005)
    assert waves.clock_speed(20.0) == pytest.approx(1.0, abs=1e-12)
    assert waves.clock_speed(1.0) < 0.2 * waves.clock_speed(0.0), "slowing down by the end of the first second"


def test_the_speed_is_the_derivative_of_the_clock():
    for t in (0.05, 0.3, 1.0, 2.5):
        h = 1e-6
        numeric = (waves.clock(t + h) - waves.clock(t - h)) / (2 * h)
        assert numeric == pytest.approx(waves.clock_speed(t), rel=1e-5)


def test_after_the_whip_the_clock_is_the_plain_slow_clock_plus_a_constant_phase():
    for t in (waves.SETTLED_S, 5.0, 40.0, 1000.0):
        assert waves.clock(t) - t == pytest.approx(waves.WHIP_EXTRA_S, abs=0.01)
    assert waves.clock(40.0) - 40.0 == pytest.approx(waves.WHIP_EXTRA_S, abs=1e-9), "reduced motion: t=40"


def test_the_first_layer_travels_the_whip_distance_and_the_second_the_other_way():
    per = 100000  # no wrap
    first = waves.offset(waves.SETTLED_S, 1.0, per) - waves.offset(0.0, 1.0, per)
    assert first == pytest.approx(waves.WHIP_PX + waves.SETTLED_S * waves.SPEED, rel=0.01)
    second0, second1 = waves.offset(0.0, -0.62, per), waves.offset(0.5, -0.62, per)
    assert second1 < second0, "the second layer whips the other way"


def test_bg_js_has_the_same_whip_as_the_qt_clock():
    js = BG_JS.read_text(encoding="utf-8")
    assert float(re.search(r"const WHIP_PX = ([\d.]+)", js).group(1)) == waves.WHIP_PX
    assert float(re.search(r"const WHIP_TAU = ([\d.]+)", js).group(1)) == waves.WHIP_TAU


@pytest.mark.skipif(shutil.which("node") is None, reason="node is needed to run bg.js's own warp()")
def test_bg_js_warp_equals_the_qt_clock_at_every_moment():
    """Runs the real `warp` exported by bg.js (the page's code), not a copy of its formula."""
    times = [0, 1, 17, 100, 333, 700, 1000, 1500, 2500, 4200, 6000, 12000, 40000]
    code = (f"import {{warp}} from {json.dumps(BG_JS.as_uri())};const ts={json.dumps(times)};"
            "console.log(JSON.stringify(ts.map(warp)));")
    out = subprocess.run(["node", "--input-type=module", "-e", code], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr[-600:]
    for ms, got in zip(times, json.loads(out.stdout), strict=True):
        assert got == pytest.approx(waves.clock(ms / 1000) * 1000, abs=1e-6), f"t={ms} ms"


def test_the_hand_off_has_no_jump_in_position_or_speed():
    """The page's lines are a linear compositor animation started at phase warp(clock): from the hand-off on they must
    stay on the Qt renderer's position and speed. The earliest hand-off is intro.HANDOFF_AT."""
    for handoff in (intro.HANDOFF_AT, 5.0, 7.5):
        for speed in (1.0, -0.62):
            def phase(t, s=speed):  # the Qt renderer's phase in px (unwrapped)
                return waves.clock(t) * waves.SPEED * s

            for dt in (0.0, 0.02, 0.5, 3.0, 30.0):
                page = phase(handoff) + waves.SPEED * speed * dt  # the page: linear from the hand-off on
                gap = abs(page - phase(handoff + dt))
                assert gap < 0.05, f"position jump {gap:.4f} px, {dt} s after a hand-off at {handoff}"
            # speed: Qt's px/s a frame before and after vs the page's constant
            h = 1 / 120
            qt_speed = (waves.clock(handoff + h) - waves.clock(handoff - h)) / (2 * h) * waves.SPEED * abs(speed)
            assert qt_speed == pytest.approx(waves.SPEED * abs(speed), rel=1e-2), "speed already the base speed"


def test_the_intro_restarts_the_apps_wave_clock_with_the_titles(monkeypatch):
    from PySide6.QtWidgets import QApplication, QWidget

    app = QApplication.instance() or QApplication([])
    host = QWidget()
    host.resize(640, 400)
    host._t0 = time.monotonic() - 50.0  # the stage's clock, started with the app, long before the titles
    o = intro.IntroOverlay(host)
    monkeypatch.setattr("dualsense_health.sound.player", lambda: type("P", (), {"will_play": lambda s: False,
                                                                                 "started": {}})())
    o.start()
    assert host._t0 == o._t0 and o.wave_time() < 0.5, "the whip plays at the titles' start, not 50 s earlier"
    o._timer.stop()
    o.deleteLater()
    host.deleteLater()
    app.processEvents()


def test_without_titles_the_stage_opens_on_the_slow_motion(monkeypatch):
    from PySide6.QtWidgets import QApplication

    from dualsense_health.ui.ambient import AmbientStage

    app = QApplication.instance() or QApplication([])
    stage = AmbientStage()
    stage.settle_waves()
    t = time.monotonic() - stage._t0
    assert t >= waves.SETTLED_S and waves.clock_speed(t) == pytest.approx(1.0, abs=0.005)
    stage.deleteLater()
    app.processEvents()
    assert math.isfinite(t)
