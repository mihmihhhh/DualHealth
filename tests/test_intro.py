"""The opening titles (ui/intro.py): thin app lines out of the dark, the wordmark, then a hand-off INTO the app.

Checks the timeline (order, length), that the lines ARE the app's own (same renderer, same clock, same place), that the
hand-off is seamless (brightness only ever falls, the cover is the app's own
background), the skip, and that every heavy thing is drawn once (the per-frame work is blits).
"""

from __future__ import annotations

import time

import pytest

pytest.importorskip("PySide6")

from PySide6.QtGui import QColor, QImage  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from dualsense_health.ui import ambient, intro, theme, waves  # noqa: E402
from dualsense_health.ui.ambient import WaveRenderer  # noqa: E402


@pytest.fixture(scope="module")
def app():
    a = QApplication.instance() or QApplication([])
    yield a
    theme.apply(a, "dark")


def _overlay(w=640, h=400):
    host = QWidget()
    host.resize(w, h)
    o = intro.IntroOverlay(host)
    o._host = host  # keep it alive
    return o


def test_timeline_order_and_length():
    assert intro.LINES_AT < intro.NAME_AT < intro.CREDIT_AT < intro.HANDOFF_AT < intro.HANDOFF_MAX
    assert intro.PRELOAD_AT < intro.HANDOFF_AT, "the 3D page is made before the hand-off needs it"
    assert intro.NAME_AT + intro.NAME_S < intro.HANDOFF_AT, "the wordmark has arrived before it dissolves"
    assert 4.0 <= intro.HANDOFF_AT + intro.DISSOLVE_S <= 7.0, "about 4-7 s in all"
    assert intro.NAME_OUT_S < intro.DISSOLVE_S, "the wordmark leaves first"
    assert intro.FPS <= 60 and intro.DISSOLVE_S >= 1.2, "calm: a reference-like dissolve (~1.4 s), not a cut"


def test_nothing_sweeps_the_lines_are_the_apps_own(app):
    """No fast sweep any more: the intro's clock IS the app's wave clock, drawn by the app's own renderer."""
    assert not hasattr(intro, "sweep_time") and not hasattr(intro, "FLARES") and not hasattr(intro, "GLINTS")
    assert WaveRenderer(gain=3.0).gain == 3.0 and WaveRenderer().gain == 1.0
    host = QWidget()
    host.resize(300, 200)
    host._t0 = time.monotonic() - 12.5  # the stage's wave clock
    o = intro.IntroOverlay(host)
    assert o.wave_time() == pytest.approx(12.5, abs=0.2), "the lines' phase = the app's clock, not the intro's"
    o.deleteLater()


def test_the_lines_sit_where_every_pages_waves_sit(app):
    """Same band, same place: the intro's band top equals the stage's (and bg.js's) for any window size."""
    theme.apply(app, "dark")
    for w, h in ((640, 400), (1280, 820), (1100, 700)):
        art = intro._Art(w, h, 1.0)
        stage = ambient.AmbientStage()
        stage.resize(w, h)
        assert art.band_top == stage._band().top() + ambient.TILT_PX
        assert art.bh == stage._band().height() - 2 * ambient.TILT_PX
        stage.deleteLater()


@pytest.mark.parametrize("mode", ["dark", "light"])
def test_the_brightness_only_falls_through_the_hand_off(app, mode):
    """The titles' lines + the page's lines that show add up to `gain` -> `page`, monotonically: no dip, no flash."""
    theme.apply(app, mode)
    pal = intro._DARK if mode == "dark" else intro._LIGHT
    gain, page = pal["gain"], pal["page"]
    assert gain > page > 0
    steps = 200
    total = []
    for i in range(steps + 1):
        u = i / steps  # fraction of the dissolve
        dis = intro._smooth(u)
        fill = 1.0 - intro._smooth(u * intro.DISSOLVE_S / intro.FILL_OUT_S)
        total.append(intro.line_boost(gain, page, dis, fill) + page * (1.0 - fill))
    assert total[0] == pytest.approx(gain) and total[-1] == pytest.approx(page)
    assert all(b <= a + 1e-9 for a, b in zip(total, total[1:], strict=False)), "never brighter, never a dip below"
    assert min(total) >= page - 1e-9


def test_the_hand_off_waits_for_the_page_then_dissolves(app):
    theme.apply(app, "dark")
    o = _overlay()
    told, revealed = [], []
    o.handoff.connect(lambda: told.append(1))
    o.revealing.connect(lambda: revealed.append(1))
    o._art_for()
    ready = [False]
    o.set_ready_check(lambda: ready[0])
    now = [intro.HANDOFF_AT + 0.5]
    o.elapsed = lambda: now[0]
    o._tick()
    assert not told and o._handed is None, "the page is not up: the titles hold (lines moving)"
    assert o._dissolve(now[0]) == 0.0 and o._titles(now[0]) == 1.0
    ready[0] = True
    o._tick()
    assert told == [1] and o._handed == now[0] and o._handoff_at is None, "the page is told; the dissolve waits for it"
    o.begin_dissolve()
    start = o._handoff_at
    assert start == pytest.approx(now[0] + intro.WEB_LEAD_S)
    assert o._dissolve(start) == 0.0 and o._dissolve(start + intro.DISSOLVE_S) == pytest.approx(1.0)
    assert o._titles(start + intro.NAME_OUT_S) == pytest.approx(0.0) and o._veil(start + intro.DISSOLVE_S) == 0.0
    now[0] = start + intro.DISSOLVE_S * 0.5
    o._tick()
    assert not revealed, "the controller waits for the dissolve to finish"
    now[0] = start + intro.DISSOLVE_S - intro.REVEAL_LEAD_S + 0.01
    o._tick()
    assert revealed == [1], "then it enters, alone"
    o._finish()
    o.deleteLater()


def test_the_page_never_answering_does_not_hang_the_intro(app):
    o = _overlay()
    o._art_for()
    o.elapsed = lambda: intro.HANDOFF_MAX + 0.1  # the page is never ready
    o._tick()
    assert o._handed is not None, "after HANDOFF_MAX the titles go anyway"
    o.elapsed = lambda: intro.HANDOFF_MAX + 0.1 + intro.WEB_WAIT_S + 0.1  # ...and it never says its lines are on
    o._tick()
    assert o._handoff_at is not None, "the dissolve starts without its answer"
    o._finish()
    o.deleteLater()


def test_a_skip_fades_everything_quickly_and_hands_over(app):
    o = _overlay()
    told, revealed = [], []
    o.handoff.connect(lambda: told.append(1))
    o.revealing.connect(lambda: revealed.append(1))
    o._art_for()
    o.elapsed = lambda: 1.0
    o.skip()
    assert o._veil(1.0) == pytest.approx(1.0) and o._veil(1.0 + intro.SKIP_S) == pytest.approx(0.0)
    o._tick()
    assert told == [1] and revealed == [1], "the page's lines and the controller come at once"
    o._finish()
    o.deleteLater()


@pytest.mark.parametrize("mode", ["dark", "light"])
def test_paints_every_phase_and_starts_from_the_apps_background(app, mode):
    theme.apply(app, mode)
    o = _overlay()
    img = QImage(640, 400, QImage.Format.Format_ARGB32_Premultiplied)
    seen = {}
    for t in (0.0, 0.4, 1.5, 2.0, 2.6, 3.0, 4.0, 4.4, 5.0, 5.6, 6.2):
        o.elapsed = lambda t=t: t
        o._handoff_at = intro.HANDOFF_AT if t >= intro.HANDOFF_AT else None
        o._handed = o._handoff_at
        img.fill(0)
        o.render(img)
        seen[t] = img.pixelColor(20, 20)
    art = o._art
    assert art is not None and art.key[3] == mode
    o.elapsed = lambda: 3.0
    o._handoff_at = o._handed = None
    o.render(img)
    assert o._art is art, "no art is rebuilt per frame"
    bg = QColor(theme.BG)
    first = seen[0.0]
    assert abs(first.red() - bg.red()) <= 2, "the first frame IS the app's background (it starts from the real thing)"
    assert seen[3.0].alpha() == 255, "the cover is opaque while the titles hold (the stage's own waves stay unseen)"
    assert seen[6.2].alpha() == 0, "after the dissolve nothing of the intro is left"
    o.deleteLater()


def test_ribbon_tiles_are_the_apps_tiles(app):
    """The titles slide the app's own cached tiles (window + one period wide): sliding never shows an edge."""
    theme.apply(app, "dark")
    art = intro._Art(800, 500, 1.0)
    tiles = art.lines.tiles(800, 500, 1.0)
    assert len(tiles) == len(waves.LAYERS)
    for pm, period, _speed in tiles:
        assert pm.width() == 800 + period
        assert waves.line_y(4, 0, period, art.bh, 500) == pytest.approx(waves.line_y(4, period, period, art.bh, 500))
    assert tiles[0][2] * tiles[1][2] < 0, "the two layers drift in opposite directions, as in the app"


def test_a_frame_is_a_handful_of_blits(app):
    """No gradient per frame: a 1280x820 frame paints in a few ms (the art is cached). Once the lines stop undulating
    (waves.MORPH_END) it is blits of the cached tiles; while they undulate the lines are redrawn as paths."""
    theme.apply(app, "dark")
    o = _overlay(1280, 820)
    img = QImage(1280, 820, QImage.Format.Format_ARGB32_Premultiplied)
    o.elapsed = lambda: 2.7
    o._wave_t0 = time.monotonic() - waves.MORPH_END - 1.0  # (settled lines: the tiles)
    o.render(img)  # builds the art
    t0 = time.perf_counter()
    for _ in range(10):
        o.render(img)
    per = (time.perf_counter() - t0) / 10
    assert per < 0.02, f"{per * 1000:.1f} ms per frame"
    o.deleteLater()


def test_the_lines_undulate_then_become_the_apps_tiles(app, monkeypatch):
    """Before waves.MORPH_END the titles redraw the lines as undulating paths; from then on they are the page's tiles
    (identical lines), so by the hand-off (HANDOFF_AT > MORPH_END) there is nothing left to hand over but brightness."""
    theme.apply(app, "dark")
    o = _overlay(640, 400)
    img = QImage(640, 400, QImage.Format.Format_ARGB32_Premultiplied)
    o.elapsed = lambda: 3.0
    o.render(img)
    calls = []
    art = o._art
    monkeypatch.setattr(art.lines, "paint_morph", lambda *a, **k: calls.append("morph"))
    monkeypatch.setattr(art.lines, "paint", lambda *a, **k: calls.append("tiles"))
    for wt, expect in ((0.5, "morph"), (waves.MORPH_END - 0.01, "morph"), (waves.MORPH_END, "tiles"), (6.0, "tiles")):
        o._wave_t0 = time.monotonic() - wt
        calls.clear()
        o.render(img)
        assert calls == [expect], f"wave time {wt}: {calls}"
    assert waves.MORPH_END < intro.HANDOFF_AT
    o.deleteLater()


# ------------------------------------------------------------------------------------------------ on by default
def _window(monkeypatch, tmp_path, simulate="healthy", intro_env="1", reduced="0"):
    from dualsense_health.ui.main_window import MainWindow

    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DSH_REDUCED_MOTION", reduced)
    monkeypatch.setenv("DSH_SILENT", "1")
    if intro_env is None:
        monkeypatch.delenv("DSH_INTRO", raising=False)
    else:
        monkeypatch.setenv("DSH_INTRO", intro_env)
    win = MainWindow(simulate=simulate)
    win.resize(900, 600)
    win.show()  # the titles are made when the window is first shown
    return win


def _close(app, win):
    win.close()
    end = time.monotonic() + 0.2
    while time.monotonic() < end:
        app.processEvents()


def test_the_intro_is_on_by_default_and_only_the_settings_switch_turns_it_off(app, monkeypatch, tmp_path):
    """An empty data folder (a fresh install) plays the intro: the setting defaults to on, and nothing but the
    Settings switch writes it off. (The simulator skips it unless DSH_INTRO=1: a dev convenience, tested below.)"""
    from dualsense_health.monitor import settings
    from dualsense_health.ui.pages.settings_page import SettingsPage

    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    assert settings.DEFAULTS["intro"] is True
    assert not settings._file().exists() and settings.load()["intro"] is True  # a fresh data folder
    win = _window(monkeypatch, tmp_path)
    try:
        assert win._intro_due and win.intro.isVisible()
        page = next(p for p in win.pages if isinstance(p, SettingsPage))
        assert page.intro.on  # the switch starts on
        page.intro.toggled.emit(False)  # the person turns it off in Settings
        assert settings.load()["intro"] is False
    finally:
        _close(app, win)
    off = _window(monkeypatch, tmp_path)  # the next start
    try:
        assert not off._intro_due and getattr(off, "intro", None) is None
    finally:
        _close(app, off)
    settings.save("intro", True)  # and back on in Settings
    on = _window(monkeypatch, tmp_path)
    try:
        assert on._intro_due
    finally:
        _close(app, on)


def test_nothing_in_the_app_writes_the_intro_off_except_the_settings_switch():
    """Skipping the titles (key, click, ○) is for this start only; no other code saves the setting."""
    import re
    from pathlib import Path

    root = Path(intro.__file__).parents[1]
    writers = [p.relative_to(root).as_posix() for p in root.rglob("*.py")  # as_posix: Windows writes \\
               if re.search(r"""save\(\s*["']intro["']""", p.read_text(encoding="utf-8"))]
    assert writers == ["ui/pages/settings_page.py"]


def test_the_simulator_skips_the_intro_unless_asked(app, monkeypatch, tmp_path):
    sim = _window(monkeypatch, tmp_path, intro_env=None)  # `--simulate` without DSH_INTRO=1: a dev convenience
    try:
        assert not sim._intro_due
    finally:
        _close(app, sim)
