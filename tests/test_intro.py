"""The opening titles (ui/intro.py): a calm sequence of our own: gradient, ribbons of light, glints, the wordmark.

Checks the timeline (order, length), that the ribbon IS the app's wave ribbon and slows to its pace, that every heavy
thing is drawn once (the per-frame work is blits), and that it paints in both themes.
"""

from __future__ import annotations

import time

import pytest

pytest.importorskip("PySide6")

from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from dualsense_health.ui import intro, theme, waves  # noqa: E402
from dualsense_health.ui.ambient import WaveRenderer  # noqa: E402


@pytest.fixture(scope="module")
def app():
    a = QApplication.instance() or QApplication([])
    yield a
    theme.apply(a, "dark")


def test_timeline_order_and_length():
    assert 4.0 <= intro.TOTAL_S <= 6.0, "about 4-6 s"
    assert intro.NAME_AT < intro.CREDIT_AT < intro.PRELOAD_AT < intro.TITLES_OUT_AT < intro.FADE_OUT_AT < intro.TOTAL_S
    assert all(intro.NAME_AT < g[0] < intro.TITLES_OUT_AT for g in intro.GLINTS), "glints play while the name is up"
    assert intro.NAME_AT + intro.NAME_S < intro.TITLES_OUT_AT


def test_ribbon_slows_to_the_apps_pace():
    """The ribbon sweeps fast at first and ends at close to the app's speed, so it flows into the background waves."""
    dt = 1e-3
    rates = [(intro.sweep_time(t + dt) - intro.sweep_time(t)) / dt for t in (0.0, 1.0, 2.0, 4.0, 5.6)]
    assert rates[0] == pytest.approx(intro.SWEEP, rel=0.01)
    assert all(a > b for a, b in zip(rates, rates[1:], strict=False)), "only ever slows down"
    assert 1.0 < rates[-1] < 2.0
    assert intro.sweep_time(0.0) == 0.0


def test_the_lines_are_the_apps_own():
    """The titles draw the same ribbon: same layers, brighter, through the app's own renderer."""
    assert WaveRenderer(gain=3.0).gain == 3.0 and WaveRenderer().gain == 1.0
    assert len(intro.FLARES) >= 3 and all(f[1] < len(waves.LAYERS) for f in intro.FLARES)


@pytest.mark.parametrize("mode", ["dark", "light"])
def test_paints_every_phase_and_caches_its_art(app, mode):
    theme.apply(app, mode)
    host = QWidget()
    host.resize(640, 400)
    o = intro.IntroOverlay(host)
    img = QImage(640, 400, QImage.Format.Format_ARGB32_Premultiplied)
    alpha = {}
    for t in (0.0, 0.4, 1.5, 2.0, 2.6, 3.0, 4.0, 4.5, 5.0, 5.5):
        o.elapsed = lambda t=t: t
        img.fill(0)
        o.render(img)
        alpha[t] = img.pixelColor(20, 20).alphaF()
    art = o._art
    assert art is not None and art.key[3] == mode
    o.elapsed = lambda: 3.0
    o.render(img)
    assert o._art is art, "no art is rebuilt per frame"
    assert alpha[3.0] > 0.99 and alpha[5.5] < alpha[3.0], "the gradient covers the app, then lifts"
    o.deleteLater()


def test_ribbon_tiles_slide_seamlessly(app):
    """Each ribbon tile covers the window plus one period, so sliding by any offset never shows an edge."""
    theme.apply(app, "dark")
    art = intro._Art(800, 500, 1.0)
    for pm, period, _speed, _top in art.ribbons:
        assert pm.width() == 800 + period
        y0, y1 = waves.line_y(4, 0, period, art.bh, 500), waves.line_y(4, period, period, art.bh, 500)
        assert y0 == pytest.approx(y1, abs=1e-6)
    assert art.ribbons[0][2] * art.ribbons[1][2] < 0, "the two ribbons sweep in opposite directions"


def test_the_wordmark_leaves_before_the_gradient_lifts(app):
    host = QWidget()
    host.resize(400, 300)
    o = intro.IntroOverlay(host)
    assert o._titles(intro.FADE_OUT_AT) < 0.01
    assert o._veil(intro.FADE_OUT_AT - 0.01) == pytest.approx(1.0, abs=1e-3)
    assert o._veil(intro.TOTAL_S) == pytest.approx(0.0, abs=1e-6)
    o.deleteLater()


def test_a_frame_is_a_handful_of_blits(app):
    """No path or gradient per frame: a 1280x820 frame paints in a few ms (the art is cached)."""
    theme.apply(app, "dark")
    host = QWidget()
    host.resize(1280, 820)
    o = intro.IntroOverlay(host)
    img = QImage(1280, 820, QImage.Format.Format_ARGB32_Premultiplied)
    o.elapsed = lambda: 2.7
    o.render(img)  # builds the art
    t0 = time.perf_counter()
    for _ in range(10):
        o.render(img)
    per = (time.perf_counter() - t0) / 10
    assert per < 0.02, f"{per * 1000:.1f} ms per frame"
    o.deleteLater()
