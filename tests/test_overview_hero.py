"""The Overview's hero (ui/widgets/hero3d.py): the 3D DualSense with its colour swatches, the 2D orbit as stand-in
and fallback, the ambient waves holding still under the 3D view. Tests run with DSH_NO_3D=1 (conftest), so the web
engine is never created here; the 3D path is exercised with a stand-in view that emits ready/failed."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QObject, Qt, Signal  # noqa: E402
from PySide6.QtWidgets import QWidget  # noqa: E402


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


class FakeView(QWidget):
    """Stands in for DualSenseView3D: records what the hero tells it."""

    ready = Signal(dict)
    failed = Signal(str)
    studioLightChanged = Signal(dict)  # noqa: N815
    zoomChanged = Signal(float)  # noqa: N815
    viewChanged = Signal(str)  # noqa: N815
    jsEvent = Signal(dict)  # noqa: N815

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.calls: list[tuple] = []

    def __getattr__(self, name):
        if name.startswith(("set_", "update_from", "run", "reveal", "fade_away", "reset_view", "unstack")):
            return lambda *a, **k: self.calls.append((name, a, k))
        raise AttributeError(name)


def attach_fake(hero) -> FakeView:
    v = FakeView(hero.cell)
    hero.view = v
    hero.grid.addWidget(v, 0, 0)
    v.ready.connect(hero._on_ready)
    v.failed.connect(hero._on_failed)
    v.jsEvent.connect(hero._on_view_event)
    return v


def test_swatches_follow_the_shipped_colourways_in_release_order():
    from dualsense_health.ui.view3d.widget import COLOURWAY_ORDER, colourways
    from dualsense_health.ui.widgets import hero3d

    assert hero3d.COLOURWAY_ORDER == COLOURWAY_ORDER
    sw = hero3d.colourway_swatches()
    assert [s[0] for s in sw] == colourways()
    assert len(sw) == 10 and sw[0][0] == "white"
    labels = {s[0]: s[1] for s in sw}
    assert labels["white"] == "Glacier White" and labels["anniversary_30th"] == "30th Anniversary"
    assert all("(" not in s[1] for s in sw), "captions stay short: no edition notes"
    assert all(s[2].startswith("#") and len(s[2]) == 7 for s in sw)


def test_without_3d_the_orbit_stays_and_no_swatches_show(driver):
    d = driver()
    page = d.page("Overview")
    d.pump(1.0)
    hero = page.hero
    assert hero.view is None and not hero.is_3d and "DSH_NO_3D" in hero.failure
    assert page.orbit is hero.orbit and hero.orbit.isVisible()
    assert not hero.picker.isVisible()


def test_ready_hands_the_hero_to_3d_and_the_controller_comes_in_first(driver):
    d = driver()
    page = d.page("Overview")
    d.pump(0.5)
    hero = page.hero
    entered = []
    hero.has_entered = False  # (a hero without 3D announces itself at once; this one is about to get a controller)
    hero.entered.connect(lambda: entered.append(1))
    v = attach_fake(hero)
    v.ready.emit({"triangles": 1})
    d.pump(0.2)
    assert hero.is_3d and not hero.orbit.isVisible() and hero.picker.isVisible()
    assert any(c[0].startswith("set_frame") for c in v.calls), "the hero frames the pad itself"
    assert any(c[0] == "reveal" for c in v.calls), "the controller eases in (the page is invisible until then)"
    assert not entered, "not yet: the controller is still on its way in"
    d.pump(1.6)
    assert not entered, "the UI does not start while the controller is still settling (REVEAL_S = 2 s)"
    d.pump(1.5)
    assert hero.has_entered and entered, "the rest of the UI is told once the controller has SETTLED"


def test_the_entrance_waits_for_the_titles(driver):
    """Intro order: titles, then the controller alone, then the UI. A controller ready under the titles waits."""
    d = driver()
    page = d.page("Overview")
    d.pump(0.5)
    hero = page.hero
    hero.has_entered = False
    entered = []
    hero.entered.connect(lambda: entered.append(1))
    hero.hold_reveal(True)  # the opening titles are on
    v = attach_fake(hero)
    v.ready.emit({"triangles": 1})
    d.pump(0.4)
    assert hero.is_3d and not any(c[0] == "reveal" for c in v.calls), "no entrance under the titles"
    hero.hold_reveal(False)  # the titles leave
    d.pump(0.1)
    assert any(c[0] == "reveal" for c in v.calls) and not entered, "the controller comes in alone"
    v.jsEvent.emit({"kind": "entered"})  # the page says it has settled
    assert hero.has_entered and entered, "only now does the rest of the UI follow"


def test_no_placeholder_while_3d_is_expected(monkeypatch):
    """A normal start: nothing stands in for the controller while it loads. The orbit shows only if 3D fails."""
    from dualsense_health.ui.widgets import hero3d

    class Sig:
        def connect(self, *_a, **_k) -> None:
            pass

    class Hub:
        state = disconnected = connected = Sig()

    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.delenv("DSH_NO_3D", raising=False)
    h = hero3d.ControllerHero(Hub())
    assert h.expects_3d() and h.orbit.isHidden() and not h.failure
    h._on_failed("boom")
    assert h.failure == "boom" and not h.expects_3d()
    monkeypatch.setenv("DSH_NO_3D", "1")
    assert not hero3d.ControllerHero(Hub()).expects_3d()


def test_the_controller_stays_centred_at_every_window_size(driver):
    d = driver()
    page = d.page("Overview")
    d.pump(0.5)
    hero = page.hero
    v = attach_fake(hero)
    v.ready.emit({"triangles": 1})
    d.pump(0.2)
    stage = d.window.stage
    for w, h in ((1280, 820), (900, 600), (1500, 880), (1000, 760)):
        d.window.resize(w, h)
        d.pump(0.3)
        hero._update_frame(instant=True)
        calls = [c for c in v.calls if c[0] == "set_frame"]
        x, y, fw, fh = calls[-1][1][:4]
        assert abs(x + fw / 2 - stage.width() / 2) <= 1.0, f"{w}x{h}: centred sideways"
        assert fw / stage.width() <= 0.43 and fh > 60 and y >= 0 and y + fh <= stage.height()
        picker_top = hero.picker.mapTo(stage, hero.picker.rect().topLeft()).y()
        assert y + fh <= picker_top, f"{w}x{h}: clear of the swatches"


def test_the_chrome_steps_back_for_a_close_up_and_lets_the_mouse_through(driver):
    from PySide6.QtWidgets import QLabel

    from dualsense_health.ui.chrome_fade import PASS_THROUGH_AT, ChromeFader

    d = driver()
    w = QLabel("x", d.window)
    f = ChromeFader([w])
    f.set_level(0.8)
    assert w.graphicsEffect() is None, "disabled until the opening has finished"
    f.enabled = True
    f.set_level(0.3)
    assert abs(w.graphicsEffect().opacity() - 0.7) < 1e-6 and not w.testAttribute(
        Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    f.set_level(PASS_THROUGH_AT + 0.1)
    assert w.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    f.set_level(0.0)
    assert w.graphicsEffect() is None and not w.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)


def test_the_view_set_is_small_and_the_same_everywhere():
    import re
    from pathlib import Path

    from dualsense_health.ui.view3d import widget
    from dualsense_health.ui.widgets import hero3d

    assert [n for n, _ in hero3d.VIEW_ITEMS] == list(widget.VIEWS) and widget.HOME_VIEW == "front"
    assert dict(hero3d.VIEW_ITEMS) == {n: widget.VIEW_LABELS[n] for n in widget.VIEWS}
    assert set(widget.VIEWS) <= set(widget.PRESETS) and len(widget.VIEWS) == 6
    js = (Path(widget.__file__).parent / "web" / "js" / "camera.js").read_text(encoding="utf-8")
    for name in widget.VIEWS:
        assert re.search(rf"^\s*{name}:\s*\{{ pos:", js, re.M), f"camera.js has no preset {name}"
    assert 'DEFAULT_PRESET = "front"' in js, "the controller starts straight on"


def test_the_stage_colour_behind_the_3d_view_is_the_themes():
    from dualsense_health.ui import theme
    from dualsense_health.ui.view3d.widget import STAGE_BG

    for mode in ("dark", "light"):
        assert STAGE_BG[mode].lower() == theme.PALETTES[mode]["BG"].lower()


def test_a_renderer_failure_brings_the_orbit_back(driver):
    d = driver()
    page = d.page("Overview")
    d.pump(0.5)
    hero = page.hero
    v = attach_fake(hero)
    v.ready.emit({})
    d.pump(0.1)
    v.failed.emit("renderer process ended (crashed, 1)")
    d.pump(0.2)
    assert hero.view is None and not hero.is_3d and hero.orbit.isVisible() and not hero.picker.isVisible()
    assert "renderer" in hero.failure


def test_choosing_a_colour_switches_the_view_and_is_remembered(driver):
    from dualsense_health.monitor import settings

    d = driver()
    page = d.page("Overview")
    d.pump(0.5)
    hero = page.hero
    v = attach_fake(hero)
    v.ready.emit({})
    d.pump(0.1)
    hero.set_colourway("cosmic_red")
    assert ("set_colourway", ("cosmic_red",), {}) in v.calls
    assert settings.load()["controller_colour"] == "cosmic_red"
    assert hero.swatches.current == "cosmic_red"
    # a click on a dot does the same
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QTest

    i = hero.swatches.names().index("nova_pink")
    cx, cy = hero.swatches._centre(i)
    QTest.mouseClick(hero.swatches, Qt.MouseButton.LeftButton, pos=QPoint(int(cx), int(cy)))
    assert settings.load()["controller_colour"] == "nova_pink"
    # the next window starts in the remembered colour
    d2 = driver()
    assert d2.page("Overview").hero.swatches.current == "nova_pink"


def test_keyboard_and_dpad_choose_and_the_caption_names_the_dot(driver):
    d = driver()
    page = d.page("Overview")
    d.pump(0.5)
    hero = page.hero
    attach_fake(hero).ready.emit({})
    d.pump(0.1)
    from PySide6.QtTest import QTest

    sw = hero.swatches
    sw.setFocus()
    d.pump(0.05)
    assert hero.caption.text() == "Glacier White"
    QTest.keyClick(sw, Qt.Key.Key_Right)
    assert hero.caption.text() == "Midnight Black" and sw.current == "white", "moving only points"
    QTest.keyClick(sw, Qt.Key.Key_Return)
    assert sw.current == "midnight_black"
    sw.clearFocus()
    d.pump(0.05)
    assert hero.caption.text() == "", "no standing text: the name shows only while pointing"


def test_check_results_step_the_hero_back_with_its_picker(driver):
    d = driver()
    page = d.page("Overview")
    d.pump(0.5)
    hero = page.hero
    attach_fake(hero).ready.emit({})
    d.pump(0.1)
    page._compact(True)
    d.pump(0.1)
    assert not hero.picker.isVisible() and hero.cell.height() <= 170
    page.close_results()
    d.pump(0.1)
    assert hero.picker.isVisible()


def test_unknown_saved_colour_falls_back_to_white(driver):
    from dualsense_health.monitor import settings

    settings.save("controller_colour", "gold_edition")
    d = driver()
    assert d.page("Overview").hero.swatches.current == "white"


def test_fake_view_is_a_qobject():  # keeps the stand-in honest about what it is
    assert issubclass(FakeView, QObject)


# ---------------------------------------------------------------------------------------- round 3: light, depth, order
def _web(name: str) -> str:
    from dualsense_health.ui.view3d.widget import WEB_DIR

    return (WEB_DIR / name).read_text(encoding="utf-8")


def test_a_resting_app_draws_nothing_and_the_waves_are_cheap():
    """The app has to be light: no idle float; the wave lines are two finished layers slid by the compositor (Web
    Animations: no redraw, no rAF loop, no timer, no WebGL), centred in the window, held while the camera moves,
    while nobody is there, and with reduced motion."""
    import inspect

    from dualsense_health.ui.widgets import hero3d

    assert "idle=False" in inspect.getsource(hero3d.ControllerHero._create_view)
    bg = _web("js/bg.js")
    assert ".animate(" in bg and "translate3d" in bg and "iterations: Infinity" in bg
    assert "requestAnimationFrame" not in bg and "setTimeout" not in bg.replace("clearTimeout(rt); rt = setTimeout", "")
    assert "setCentre" in bg and "pause()" in bg and "document.hidden" in bg and "setEngaged" in bg
    html = _web("viewer.html")
    assert "#bg { position: fixed; left: 0; top: 0;" in html and "bottom: 0" not in html.split("#bg {")[1].split("}")[0]
    main = _web("js/main.js")
    assert "bg.setCentre(" not in main, "the waves sit at the window's centre, not the controller's"
    assert 'case "waves": bg.setEngaged(a.on)' in main


def test_the_drop_shadow_is_there_on_both_stages():
    """Depth: an offset soft shadow (light from the upper left) on every stage, a neutral pool on the black one."""
    stage, main = _web("js/stage.js"), _web("js/main.js")
    assert "export const DROP" in stage and "poolTexture" in stage
    assert "shadow.setVisible(" in main and 'S.theme === "light" ? shadowVisibility' not in main
    assert "ACCENT" in main and "SpotLight" in main  # the one clear light source, no shadow map
    assert "castShadow" not in main and "shadowMap" not in main, "no real-time shadow maps (they cost frames)"


def test_the_hidden_view_is_paused_when_nobody_looks(driver):
    d = driver()
    page = d.page("Overview")
    d.pump(0.4)
    hero = page.hero
    v = attach_fake(hero)
    v.show()
    win = d.window
    win._on_activity("behind")
    assert ("set_activity", ("behind",), {}) in v.calls, "another app in front: the 3D view slows down (§95)"
    win._on_activity("away")
    assert ("set_activity", ("away",), {}) in v.calls, "nobody can see it: the 3D view stops and may be released"
    win._on_activity("front")
    assert ("set_activity", ("front",), {}) in v.calls


@pytest.mark.parametrize("order", ["skip", "titles"])
def test_the_ui_starts_coming_in_during_the_entrance_not_after_it(driver, monkeypatch, order):
    """Owner, 2026-12-15: "a 2 second thing instead of 4 seconds without UI". The UI starts 0.4 s into the controller's
    2 s entrance, while it settles. skip: the window asks before the entrance begins (a click on the titles); titles:
    the entrance began just before the window asks (the titles released both together)."""
    from dualsense_health.ui import main_window

    d = driver()
    w = d.window
    page = d.page("Overview")
    d.pump(0.5)
    hero = page.hero
    hero.has_entered = False
    hero.entrance_started_at = None
    monkeypatch.setattr(hero, "expects_3d", lambda: True)
    w._chrome_in = False
    came = []
    monkeypatch.setattr(w, "_bloom_chrome", lambda delay_ms: came.append(delay_ms))
    v = attach_fake(hero)
    if order == "skip":
        w._bloom(delay_ms=0)
        v.ready.emit({"triangles": 1})  # the 3D view arrives after the skip: its entrance starts now
    else:
        v.ready.emit({"triangles": 1})
        w._bloom(delay_ms=0)
    assert hero.entrance_started_at is not None and not came
    d.pump(max(0.0, main_window.CHROME_INTO_ENTRANCE_MS / 1000 - 0.25))
    assert not came, "the controller comes in alone first"
    d.pump(0.8)
    assert came and not hero.has_entered, "the UI is on its way while the controller is still settling"
