"""Round 4: the wave ribbon (one definition for the web page and Qt), the engagement rule, the light button, and
what the app remembers (colour, light, camera view)."""

from __future__ import annotations

import re
import time

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from dualsense_health.ui import theme, waves  # noqa: E402

WEB = __import__("dualsense_health.ui.view3d.widget", fromlist=["WEB_DIR"]).WEB_DIR


@pytest.fixture
def driver(monkeypatch, tmp_path):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DSH_REDUCED_MOTION", "0")
    from dualsense_health.sim.driver import AppDriver

    made = []

    def make(scenario="healthy"):
        d = AppDriver(scenario, size=(1280, 820))
        made.append(d)
        return d

    yield make
    for d in made:
        d.close()


@pytest.fixture
def qapp():
    return QApplication.instance() or QApplication([])


def _bg() -> str:
    return (WEB / "js/bg.js").read_text(encoding="utf-8")


def test_the_ribbon_is_defined_once_and_bg_js_matches_it():
    js = _bg()
    assert float(re.search(r"const SPEED = ([\d.]+)", js).group(1)) == waves.SPEED
    assert float(re.search(r"const BAND = ([\d.]+)", js).group(1)) == waves.BAND
    assert float(re.search(r"const CENTRE = ([\d.]+)", js).group(1)) == waves.CENTRE
    assert int(re.search(r"const LINES = (\d+)", js).group(1)) == waves.LINES
    layers = re.findall(r"\{ lines: \[([\d, ]+)\], per: ([\d.]+), speed: (-?[\d.]+) \}", js)
    assert len(layers) == len(waves.LAYERS)
    for (lines, per, speed), (wl, wper, wspeed) in zip(layers, waves.LAYERS, strict=True):
        assert tuple(int(x) for x in lines.split(",")) == wl
        assert float(per) == wper and float(speed) == wspeed
    # the same line geometry (the page writes the sin terms out in drawLayer) and the same per-theme opacities
    for mode, (base, spread) in waves.ALPHA.items():
        assert re.search(rf"{mode}: \{{ base: {base}, spread: {spread} \}}", js), mode
    assert "A.base + A.spread * Math.sin(k * 1.3)" in js
    assert "0.0075 * k" in js and "0.45 * Math.sin(2 * u - ph * 1.7)" in js


def _lightness(rgb) -> float:
    """CIE L* of an sRGB colour (0-255 channels)."""

    def lin(c):
        c /= 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    y = 0.2126 * lin(rgb[0]) + 0.7152 * lin(rgb[1]) + 0.0722 * lin(rgb[2])
    return 116 * y ** (1 / 3) - 16 if y > 216 / 24389 else 24389 / 27 * y


def _separation(mode: str) -> tuple[float, float]:
    """(wave, UI hairline) L* distance from the page background, in a theme."""
    p = theme.PALETTES[mode]

    def rgb(h):
        return [int(h[i:i + 2], 16) for i in (1, 3, 5)]

    bg, ink = rgb(p["BG"]), rgb(p["TEXT"])
    a = sum(waves.line_alpha(k, mode == "dark") for k in range(waves.LINES)) / waves.LINES
    wave = [i * a + b * (1 - a) for i, b in zip(ink, bg, strict=True)]
    return abs(_lightness(wave) - _lightness(bg)), abs(_lightness(rgb(p["HAIRLINE"])) - _lightness(bg))


def test_the_waves_stay_quieter_than_the_uis_own_hairlines_in_both_themes():
    """Why the lines read badly on white: the ribbon (ink at ~7.5 %) was 6.3 L* from the page, MORE than a card edge /
    chart grid (the HAIRLINE, 6.0 L*), so the two were the same line. In the dark theme the ribbon is a third of a
    hairline. Both themes now keep the ribbon at about that third to 0.45 of the hairline, and it stays visible."""
    ratios = {}
    for mode in ("dark", "light"):
        wave, hair = _separation(mode)
        ratios[mode] = wave / hair
        assert wave >= 2.5, f"{mode}: the ribbon must stay visible ({wave:.2f} L*)"
        assert hair >= 2 * wave - 0.5, f"{mode}: hairlines must be clearly stronger than the waves"
    assert ratios["dark"] <= 0.4 and ratios["light"] <= 0.45
    assert abs(ratios["light"] - ratios["dark"]) < 0.1  # one separation ratio, whichever theme


def test_a_layer_is_a_seamless_tile_that_slides_both_ways():
    per = 640
    assert waves.line_y(3, 0, per, 460, 820) == pytest.approx(waves.line_y(3, per, per, 460, 820))
    a, b = waves.offset(20.0, 1.0, per), waves.offset(20.0 + 1 / 60, 1.0, per)  # (20 s in: past the opening whip)
    assert 0 < b - a < 0.2  # sub-pixel per 60 Hz frame
    c, d = waves.offset(20.0, -0.62, per), waves.offset(20.0 + 1 / 60, -0.62, per)
    assert d < c  # the second layer runs the other way
    assert 0 <= waves.offset(1e6, 1.0, per) < per and 0 <= waves.offset(1e6, -0.62, per) <= per


def test_the_stage_slides_cached_tiles_and_holds_when_nobody_is_there(driver, monkeypatch):
    from dualsense_health.ui import ambient

    d = driver()
    stage = d.window.stage
    stage.reduced_motion = False
    first = stage._renderer.tiles(stage.width(), stage.height(), 1.0)
    assert stage._renderer.tiles(stage.width(), stage.height(), 1.0) is first, "tiles are cached, never redrawn"
    assert len(first) == len(waves.LAYERS)
    # engagement: a mouse-less stage hands the timer over when ENGAGE_S has passed, and any touch resumes it
    stage._engaged_until = time.monotonic() - 1
    stage._poll_presence()
    assert not stage.engaged and not stage._timer.isActive()
    got = []
    stage.engagedChanged.connect(got.append)
    stage.touch()
    assert stage.engaged and got == [True]
    assert ambient.ENGAGE_S > 0


def test_the_ribbon_is_centred_in_the_window_on_every_page(driver):
    """Every page (History, a scroll page, included): the band's middle is the WINDOW's middle (waves.CENTRE), never
    the page content's. The same maths the 3D page's bg.js uses, so the Overview's ribbon is at the same height."""
    from dualsense_health.ui import ambient
    from dualsense_health.ui.main_window import PAGES

    d = driver()
    win, stage = d.window, d.window.stage
    for size in ((1100, 700), (1280, 820), (1600, 1000)):
        win.resize(*size)
        d.pump(0.1)
        for name in PAGES:
            win.go(name)
            d.pump(0.05)
            band = stage._band()
            mid = band.top() + ambient.TILT_PX + (band.height() - 2 * ambient.TILT_PX) / 2
            assert abs(mid - stage.height() * waves.CENTRE) <= 1.0, f"{name} at {size}: the ribbon is not centred"
    # a scrolled History page does not move it either
    win.go("History")
    hist = win.pages[PAGES.index("History")]
    bar = hist.findChild(__import__("PySide6.QtWidgets", fromlist=["QScrollArea"]).QScrollArea).verticalScrollBar()
    before = stage._band()
    bar.setValue(bar.maximum())
    d.pump(0.05)
    assert stage._band() == before


def test_reduced_motion_paints_one_still_frame(driver):
    d = driver()
    stage = d.window.stage
    stage.set_reduced_motion(True)
    assert not stage._timer.isActive()
    img = stage.grab().toImage()
    assert img.width() > 0


def test_light_presets_are_held_equal_and_the_button_signals(qapp):
    from dualsense_health.ui.view3d.state import STUDIO_LIGHT_PRESETS
    from dualsense_health.ui.widgets import hero3d

    assert [k for k, _ in hero3d.LIGHT_ITEMS] == list(STUDIO_LIGHT_PRESETS)
    from PySide6.QtWidgets import QWidget

    host = QWidget()
    c = hero3d.ViewControls(host)
    got = []
    c.light_picked.connect(got.append)
    c.light_edit.connect(lambda on: got.append(("edit", on)))
    c.set_light("top")
    assert c.light == "top"
    c.set_light("not-a-preset")
    assert c.light == "custom"
    c.set_editing(True)
    assert c._editing
    assert c._light_rect().right() < c._pill_rect().left() and c._reset_rect().right() < c._light_rect().left()
    assert hero3d.light_name({"preset": "studio", "azimuth": -134, "elevation": 52}) == "studio"
    assert hero3d.light_name({"preset": "studio", "azimuth": 10, "elevation": 52}) == "custom"
    assert hero3d.light_name(None) == "studio"


def test_the_app_remembers_colour_light_and_camera_view(tmp_path, monkeypatch, qapp):
    """Written by the hero, read back by a fresh one (a restart): the colour until another is chosen, the light, the
    camera view."""
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    from dualsense_health.monitor import settings
    from dualsense_health.ui.widgets import hero3d

    class Hub:
        state = type("S", (), {"connect": lambda *a: None})()
        disconnected = type("S", (), {"connect": lambda *a: None})()
        connected = type("S", (), {"connect": lambda *a: None})()  # the hero also follows a controller coming up
        output = None

        def latest(self):
            return None

    hero = hero3d.ControllerHero(Hub())
    hero.set_colourway("cosmic_red")
    hero._on_studio({"source": "drag", "preset": "studio", "azimuth": -40.0, "elevation": 33.0, "intensity": 1.0,
                     "warmth": 0.0})
    hero._on_view_name("back")
    hero._on_view_name("free")  # a free orbit is not a preset: not remembered
    saved = settings.load()
    assert saved["controller_colour"] == "cosmic_red"
    assert saved["studio_light"]["azimuth"] == -40.0 and saved["studio_light"]["v"] == hero3d.LIGHT_VERSION
    assert saved["camera_view"] == "back"
    again = hero3d.ControllerHero(Hub())  # "restart"
    assert again.swatches.current == "cosmic_red"
    assert again._studio["elevation"] == 33.0 and again._camera == "back"
    settings.save("studio_light", {"preset": "studio", "azimuth": 28.0, "elevation": 52.0})  # an older convention
    assert hero3d.ControllerHero(Hub())._studio is None


def test_the_light_follows_the_handle_and_the_shadow_the_light():
    """Source-level wiring (the real GL path is checked by screenshots): the shadow is projected ALONG the light, the
    accent and the shadow follow the studio key, and a plain drag moves the light only in Move-light mode or with
    Alt."""
    web = WEB / "js"
    stage, main, studio = ((web / f).read_text(encoding="utf-8") for f in ("stage.js", "main.js", "studio.js"))
    assert "setLight(dir)" in stage and "projectionMatrix.elements[8]" in stage and "_lightDirty" in stage
    assert "shadow.setLight(d)" in main and "accent.position.copy(d)" in main and "syncLight()" in main
    assert 'case "lightEdit"' in main and "lightDrag.edit" in main and "pointerToLight" in main
    assert "ENV_OFFSET" in studio and "keyDir" in studio
    assert "low:" in studio  # the fifth illumination preset
