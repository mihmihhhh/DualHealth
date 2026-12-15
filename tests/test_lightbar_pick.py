"""The light bar's colour choices (lights/palette.py), their picker row (widgets/lightbar_row.py), the Overview's
light-bar button and tilt switch (hero3d.ViewControls / ControllerHero) and the same row on Sound & light (owner
notes 1 and 3, 2026-12-14). The engine's own profiles give every colour; the controller and the 3D model show
the same bytes."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from types import SimpleNamespace  # noqa: E402

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from dualsense_health.lights import palette  # noqa: E402
from dualsense_health.lights.profiles import lightbar_rgb  # noqa: E402
from dualsense_health.monitor import settings  # noqa: E402
from dualsense_health.protocol.output_report import OutputState  # noqa: E402


class FakeHub:
    def __init__(self, connected=True):
        self.out = OutputState()
        self.sent: list[OutputState] = []
        self.ds = object() if connected else None

    @property
    def output(self):
        return self.out

    def send(self, state):
        if self.ds is None:
            return False
        self.out = state
        self.sent.append(state)
        return True


@pytest.fixture(autouse=True)
def _scratch(monkeypatch, tmp_path):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DSH_REDUCED_MOTION", "1")
    from PySide6.QtWidgets import QApplication

    from dualsense_health.ui import theme

    theme.apply(QApplication.instance() or QApplication([]), "dark")


# ------------------------------------------------------------------------------------------------ palette (no Qt)
def test_choices_are_off_colours_and_two_whites():
    keys = [c[0] for c in palette.CHOICES]
    assert keys[0] == palette.OFF and len(set(keys)) == len(keys)
    assert set(palette.WHITES) <= set(keys) and palette.DEFAULT in keys
    assert palette.rgb_for(palette.OFF) == (0, 0, 0)
    assert all(any(palette.rgb_for(k)) for k in keys if k != palette.OFF)
    cool, warm = (palette.rgb_for(k) for k in palette.WHITES)
    assert cool != warm and cool[2] > warm[2] and warm[0] >= warm[2]  # the warm white drops blue


def test_every_choice_is_a_steady_engine_profile_and_the_bytes_match():
    for key in palette.KEYS:
        prof = palette.profile_for(key)
        assert prof.lightbar.mode == ("off" if key == palette.OFF else "steady")
        assert palette.rgb_for(key) == tuple(lightbar_rgb(prof.lightbar, 0.0))
        assert palette.rgb_for(key) == tuple(lightbar_rgb(prof.lightbar, 12.3))  # steady: the same at any time
    with pytest.raises(ValueError):
        palette.profile_for("chartreuse")


def test_key_for_round_trips_and_unknown_colours_are_none():
    for key in palette.KEYS:
        assert palette.key_for(palette.rgb_for(key)) == key
    assert palette.key_for((1, 2, 3)) is None and palette.key_for(None) is None


def test_apply_sends_the_colour_and_remembers_it():
    hub = FakeHub()
    assert palette.apply(hub, "warm_white")
    assert hub.out.lightbar == palette.rgb_for("warm_white") and palette.saved() == "warm_white"
    assert palette.apply(hub, palette.OFF)
    assert hub.out.lightbar == (0, 0, 0) and palette.saved() == palette.OFF  # off is a choice too, and kept


def test_no_controller_means_nothing_sent_and_nothing_remembered():
    hub = FakeHub(connected=False)
    assert not palette.apply(hub, "red") and palette.saved() is None and hub.sent == []


def test_reapply_puts_the_pick_back_only_when_one_was_made():
    hub = FakeHub()
    assert not palette.reapply(hub) and hub.sent == []  # never picked: the controller is left alone
    palette.remember("green")
    assert palette.reapply(hub) and hub.out.lightbar == palette.rgb_for("green")
    palette.remember(None)
    hub2 = FakeHub()
    assert not palette.reapply(hub2) and hub2.sent == []  # "Reset lights" forgot it


def test_a_corrupt_saved_value_is_ignored():
    settings.save(palette.SETTING, "nonsense")
    assert palette.saved() is None and not palette.reapply(FakeHub())


def test_current_follows_what_the_strips_show():
    hub = FakeHub()
    assert palette.current(hub) == palette.DEFAULT
    hub.out = hub.out.with_(lightbar=palette.rgb_for("pink"))
    assert palette.current(hub) == "pink"
    hub.out = hub.out.with_(lightbar=(7, 7, 7))  # a test step's colour: not a choice, fall back to the remembered one
    palette.remember("red")
    assert palette.current(hub) == "red"


# ------------------------------------------------------------------------------------------------ the row
def click(row, key):
    cx, cy = row._centre(row.keys().index(key))
    QTest.mouseClick(row, Qt.MouseButton.LeftButton, pos=QPoint(int(cx), int(cy)))


def test_row_click_and_keyboard_choose_and_two_rows_stay_level():
    from dualsense_health.ui.widgets.lightbar_row import LightBarRow

    a, b = LightBarRow(), LightBarRow()
    seen = []
    a.picked.connect(seen.append)
    click(a, "cyan")
    assert seen == ["cyan"] and a.current == "cyan" and b.current == "cyan"
    a.setFocus()
    a._cursor = a.keys().index("cyan")
    QTest.keyClick(a, Qt.Key.Key_Right)
    QTest.keyClick(a, Qt.Key.Key_Return)
    assert seen[-1] == "blue"
    click(a, palette.OFF)
    assert seen[-1] == palette.OFF and b.current == palette.OFF


def test_a_disabled_row_chooses_nothing():
    from dualsense_health.ui.widgets.lightbar_row import LightBarRow

    row = LightBarRow()
    row.setEnabled(False)
    seen = []
    row.picked.connect(seen.append)
    row._choose(2)
    assert seen == []


def test_the_row_starts_on_the_remembered_pick():
    from dualsense_health.ui.widgets.lightbar_row import LightBarRow

    palette.remember("purple")
    assert LightBarRow().current == "purple"


def test_the_row_is_physical_and_names_each_bead():
    from dualsense_health.ui.widgets.lightbar_row import LightBarRow

    row = LightBarRow()
    assert row.layoutDirection() == Qt.LayoutDirection.LeftToRight
    from PySide6.QtCore import QPointF

    cx, cy = row._centre(row.keys().index("warm_white"))
    assert row.tip_at(QPointF(cx, cy)) == "Warm white" and row.tip_at(QPointF(-5, -5)) == ""


# ------------------------------------------------------------------------------------------------ the Overview
def test_view_controls_tilt_switch_and_bar_button():
    from PySide6.QtWidgets import QWidget

    from dualsense_health.ui.widgets.hero3d import ViewControls

    host = QWidget()
    c = ViewControls(host)
    assert c.tilt_on is False  # off by default
    got = []
    c.tilt_toggled.connect(got.append)
    c.set_tilt(False)
    r = c._tilt_rect().center().toPoint()
    QTest.mouseClick(c, Qt.MouseButton.LeftButton, pos=r)
    assert got == [True]  # a click asks for the opposite
    c.set_tilt(True)
    QTest.mouseClick(c, Qt.MouseButton.LeftButton, pos=r)
    assert got == [True, False]
    assert "off" in c.tip_at(c._tilt_rect().center()) or "Tilt is on" in c.tip_at(c._tilt_rect().center())
    # the keyboard reaches the new buttons: bar, light, tilt, pill (reset only while the camera is away)
    assert c._segments() == ["bar", "light", "tilt", "pill"]
    c.set_current("top")
    c._reset_a = 1.0
    assert c._segments()[0] == "reset"
    # the light-bar button says what the strips show
    c.set_bar("warm_white")
    assert "Warm white" in c.tip_at(c._bar_rect().center())
    # none of the round buttons overlap each other or the pill
    rects = [c._reset_rect(), c._bar_rect(), c._light_rect(), c._tilt_rect(), c._pill_rect()]
    for i, a in enumerate(rects):
        for b in rects[i + 1:]:
            assert not a.intersects(b), (a, b)
    assert max(r.right() for r in rects) <= c.width()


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


def test_tilt_is_off_by_default_and_the_switch_is_remembered(driver):
    d = driver()
    hero = d.page("Overview").hero
    assert hero._tilt is False and settings.load().get("overview_tilt") is None
    calls = []
    hero.view = SimpleNamespace(set_tilt_enabled=lambda on: calls.append(on))
    hero._on_tilt(True)
    assert calls == [True] and settings.load()["overview_tilt"] is True
    d2 = driver()
    assert d2.page("Overview").hero._tilt is True  # the next window starts as it was left
    hero._on_tilt(False)
    assert calls == [True, False] and settings.load()["overview_tilt"] is False
    hero.view = None  # (a stand-in for the web view: the page must not meet it again when it closes)


def test_a_pick_on_the_overview_reaches_the_controller(driver):
    d = driver()
    hero = d.page("Overview").hero
    d.pump(0.3)
    hero._on_bar("red")
    assert d.hub.output.lightbar == (255, 0, 0) and settings.load()[palette.SETTING] == "red"
    hero._on_bar(palette.OFF)
    assert d.hub.output.lightbar == (0, 0, 0)


def test_a_remembered_pick_comes_back_when_the_controller_connects(driver):
    palette.remember("orange")
    d = driver()
    d.pump(0.6)
    assert d.hub.output.lightbar == palette.rgb_for("orange")


# ------------------------------------------------------------------------------------------------ Sound & light
@pytest.fixture
def page(driver, monkeypatch):
    from dualsense_health.diagnostics import lights
    from dualsense_health.ui.pages.audio_lights import AudioLightsPage

    orig = lights.lightbar_steps
    monkeypatch.setattr(lights, "lightbar_steps", lambda: [lights.LightStep(s.label, 0.03, s.lightbar, s.player_leds,
                                                                           s.mute_led) for s in orig()])

    d = driver("healthy")
    p = AudioLightsPage(d.hub)
    p.resize(900, 600)
    p.show()
    d.pump(0.3)
    yield p, d
    p.hide()


def test_sound_and_light_has_the_row_and_it_drives_the_lights(page):
    p, d = page
    assert p.bar_row.isVisible() and p.bar_row.isEnabled()
    click(p.bar_row, "cool_white")
    assert d.hub.output.lightbar == palette.rgb_for("cool_white")
    assert p.view.lightbar == palette.rgb_for("cool_white")  # the picture above shows it
    click(p.bar_row, palette.OFF)
    assert d.hub.output.lightbar == (0, 0, 0)


def test_the_row_waits_while_a_light_test_runs_and_the_side_light_question_still_asks(page):
    p, d = page
    p.test_lightbar()
    d.pump(0.05)
    assert not p.bar_row.isEnabled()  # a pick must not fight the test's own colours
    for _ in range(80):
        d.pump(0.2)
        if p.ask_row.isVisible():
            break
    assert p.ask_row.isVisible() and p._ask_key == "lightbar"  # the confirmation that unlocks light cues is intact
    assert p.bar_row.isEnabled()


def test_reset_lights_forgets_the_pick(page):
    p, d = page
    click(p.bar_row, "purple")
    assert settings.load()[palette.SETTING] == "purple"
    p.reset_lights()
    assert settings.load().get(palette.SETTING) is None and p.bar_row.current == palette.DEFAULT


def test_the_row_is_disabled_without_a_controller(page):
    p, d = page
    d.hub.ds = None
    p._refresh_availability()
    assert not p.bar_row.isEnabled()
