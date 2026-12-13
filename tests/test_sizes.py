"""Window sizes (§40): every page at small-laptop, normal and 4K-class sizes has no overlap, clipping or squeezed
control; the density and the auto scale factor pick sensibly."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

sys.path.insert(0, str(Path(__file__).parents[1] / "tools"))
from size_sweep import check  # noqa: E402

from dualsense_health.sim.driver import AppDriver  # noqa: E402
from dualsense_health.ui.main_window import PAGES  # noqa: E402


@pytest.fixture
def driver(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    made = []

    def make(size):
        d = AppDriver("healthy", size=size)
        made.append(d)
        return d

    yield make
    for d in made:
        d.close()


@pytest.mark.parametrize("size", [(930, 600), (1093, 614), (1920, 1080), (2560, 1440)])
def test_every_page_fits(driver, size):
    d = driver(size)
    d.pump(0.5)
    bad = {}
    for name in PAGES:
        d.page(name)
        d.pump(0.3)
        if problems := check(d, size, name):
            bad[name] = problems
    assert not bad, bad


def test_density_follows_the_width(driver):
    d = driver((1600, 900))
    d.pump(0.3)
    w = d.window
    assert w.density == 0 and w.nav.items[5] == "Sound & light"
    w.resize(950, 620)
    d.pump(0.3)
    # the page dropdown (§73) needs one pill's width, so even the narrowest window keeps full page names
    assert w.nav.items[5] == "Sound & light" and w.nav.isVisible()
    assert w.minimumWidth() <= 960 and w.minimumHeight() <= 600


def test_the_dials_grow_with_the_window(driver):
    d = driver((1093, 614))
    page = d.page("Sticks")
    d.pump(0.4)
    small = page.cards["left"]["plot"].width()
    d.window.resize(2560, 1440)
    d.pump(0.6)
    assert page.cards["left"]["plot"].width() > small * 1.4


def test_auto_scale_factor():
    from dualsense_health.ui import main_window as mw

    class Geo:
        def __init__(self, w, h):
            self._w, self._h = w, h

        def width(self):
            return self._w

        def height(self):
            return self._h

    class Screen:
        def __init__(self, w, h):
            self.g = Geo(w, h)

        def availableGeometry(self):  # noqa: N802
            return self.g

    class App:
        def __init__(self, w, h):
            self.s = Screen(w, h)

        def primaryScreen(self):  # noqa: N802
            return self.s

    assert mw.auto_scale_factor(App(1366, 728)) == 1.0
    assert mw.auto_scale_factor(App(2560, 1400)) == 1.25  # 1440p at 100 %: a gentle step up (UX explore #32)
    assert mw.auto_scale_factor(App(3840, 2120)) == 1.5  # 4K with no OS scaling: would be tiny
    assert mw.auto_scale_factor(App(5120, 2840)) == 2.0
    assert mw.auto_scale_factor(App(1920, 1040)) == 1.0  # a 4K screen the OS already scales to 1920
