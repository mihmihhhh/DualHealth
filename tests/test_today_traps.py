"""Traps for the 2026-12-12 evening work (§45, §46): realistic Steam/Unity/Unreal game folders, shared controller
access on macOS, the volume sliders, and the centre-return test. Each one guards a promise made to the owner."""

from __future__ import annotations

import math
import random
import sys

import pytest

from dualsense_health.diagnostics import game_support as gs
from dualsense_health.diagnostics.sticks import RETURN_OK, Verdict, analyse_returns
from tests.pe_builder import build_pe

K32 = {"kernel32.dll": ["ExitProcess"]}
XI = {"xinput1_3.dll": ["XInputGetState"]}


def lay(root, files: dict[str, bytes]):
    for rel, data in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    return root


# ------------------------------------------------------------------------------------------ Steam-like game folders
def test_steam_library_game_xinput_only_points_to_steam_input(tmp_path):
    root = lay(tmp_path / "steamapps" / "common" / "Some Game", {
        "x64/Game.exe": build_pe(XI), "x64/steam_api64.dll": build_pe(K32, dll=True)})
    rep = gs.scan(root)
    assert rep.verdict == "xinput" and "Steam Input is the easy route" in rep.tip


def test_steam_game_found_by_appid_file_alone(tmp_path):
    root = lay(tmp_path / "Game", {"Game.exe": build_pe(K32), "steam_appid.txt": b"480"})
    assert "Steam Input is the easy route" in gs.scan(root).tip


def test_steam_game_with_steam_input_api(tmp_path):
    root = lay(tmp_path / "steamapps" / "common" / "G", {"G.exe": build_pe(XI, b"SteamInput006 ISteamInput"),
                                                         "steam_api64.dll": build_pe(K32, dll=True)})
    assert gs.scan(root).verdict == "steam"


def test_steam_game_bundling_new_sdl_is_native(tmp_path):
    root = lay(tmp_path / "steamapps" / "common" / "G", {"G.exe": build_pe(XI), "SDL2.dll": build_pe(
        K32, b"SDL version 2.30.9", dll=True), "steam_api64.dll": build_pe(K32, dll=True)})
    assert gs.scan(root).verdict == "native"


def test_unity_game_with_input_system_is_native(tmp_path):
    root = lay(tmp_path / "UnityGame", {"UnityGame.exe": build_pe(K32), "UnityPlayer.dll": build_pe(
        {"xinput9_1_0.dll": ["XInputGetState"]}, dll=True), "UnityGame_Data/Managed/Unity.InputSystem.dll":
        build_pe(K32, dll=True)})
    rep = gs.scan(root)
    assert rep.verdict == "native" and "Unity's Input System" in rep.detail


def test_unity_game_with_the_old_input_manager_is_xbox_only(tmp_path):
    root = lay(tmp_path / "OldUnity", {"OldUnity.exe": build_pe(K32), "UnityPlayer.dll": build_pe(
        {"xinput9_1_0.dll": ["XInputGetState"]}, dll=True)})
    assert gs.scan(root).verdict == "xinput"


def test_rewired_game_is_native(tmp_path):
    root = lay(tmp_path / "R", {"R.exe": build_pe(XI), "R_Data/Managed/Rewired_Core.dll": build_pe(K32, dll=True)})
    assert gs.scan(root).verdict == "native"


def test_unreal_layout_three_folders_deep(tmp_path):
    root = lay(tmp_path / "UEGame", {"UEGame.exe": build_pe(K32), "UEGame/Binaries/Win64/UEGame-Win64-Shipping.exe":
                                     build_pe({**XI, **K32})})
    assert gs.scan(root).verdict == "xinput"


# ------------------------------------------------------------------------------------------ shared access (macOS)
@pytest.mark.skipif(sys.platform != "darwin", reason="the exclusive-open default is macOS hidapi's")
def test_controller_is_opened_shared_so_games_still_see_it():
    import ctypes

    import hid

    from dualsense_health.device import share_with_games

    lib = ctypes.CDLL(hid.__file__)
    lib.hid_darwin_set_open_exclusive.argtypes = [ctypes.c_int]
    lib.hid_darwin_set_open_exclusive(1)  # the library default
    assert share_with_games() is True
    lib.hid_darwin_get_open_exclusive.restype = ctypes.c_int
    assert lib.hid_darwin_get_open_exclusive() == 0


def test_every_open_goes_through_share_with_games(monkeypatch):
    """Both openers (the app's DualSense and the background tracker) ask for shared access first."""
    import dualsense_health.device as dev
    from dualsense_health.monitor import tracker
    from dualsense_health.protocol.constants import Transport

    calls = []
    monkeypatch.setattr(dev, "share_with_games", lambda: calls.append("app") or True)
    monkeypatch.setattr(tracker, "share_with_games", lambda: calls.append("tracker") or True)

    class FakeHid:
        def open_path(self, _p): pass
        def set_nonblocking(self, _v): pass
        def get_feature_report(self, *_a): return [0] * 64
        def close(self): pass

    monkeypatch.setattr(dev.hid, "device", FakeHid)
    dev.DualSense(dev.DeviceInfo(b"x", 0x0CE6, "DualSense", Transport.USB, "DualSense"))
    monkeypatch.setattr(tracker.hid, "enumerate", lambda *_a: [{"product_id": 0x0CE6, "usage": 5, "path": b"x",
                                                               "interface_number": 3}])
    monkeypatch.setattr(tracker.hid, "device", FakeHid)
    monkeypatch.setattr(tracker.Tracker, "_identify", staticmethod(lambda d, info: "cid"))
    t = tracker.Tracker.__new__(tracker.Tracker)
    t.dev = None
    t._open()
    assert calls == ["app", "tracker"]


# ------------------------------------------------------------------------------------------ volume
def test_volume_defaults_to_the_designed_level(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    from dualsense_health.monitor import settings

    cfg = settings.load()
    assert cfg["sound_volume"] == 0.5 and cfg["music_volume"] == 0.5


def test_volume_scales_sounds_and_music():
    import numpy as np

    from dualsense_health.sound import mixer

    def peak(vol: float) -> float:
        p = mixer.Player()
        p.enabled = True
        p._stream = object()
        p._sounds["tick"] = np.full((480, 2), 0.1, np.float32)
        p.set_volume(sounds=vol)
        p.play("tick")
        return float(np.abs(p.mix(480)).max())

    assert peak(0.5) == pytest.approx(0.1, rel=1e-4), "50 % = the designed level"
    assert peak(1.0) == pytest.approx(0.2, rel=1e-4) and peak(0.0) == 0.0
    p = mixer.Player()
    p._loop = np.zeros((10, 2), np.float32)
    p.set_volume(music=0.25)
    assert p._target == pytest.approx(mixer.MUSIC_GAIN * 0.5)
    p.set_volume(music=7)  # clamped
    assert p.music_volume == 1.0


pytest.importorskip("PySide6")


def test_volume_sliders_save_once_and_apply_live(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    from dualsense_health.monitor import settings
    from dualsense_health.sim.driver import AppDriver
    from dualsense_health.sound import player

    d = AppDriver("healthy")
    try:
        row = d.page("Settings").volume
        writes = []
        monkeypatch.setattr(settings, "save", lambda k, v, real=settings.save: (writes.append(k), real(k, v)))
        for v in range(50, 81, 2):  # a drag
            row.sliders["music_volume"].setValue(v)
        assert player().music_volume == pytest.approx(0.8)
        d.pump(0.6)
        assert writes == ["music_volume"], "one write per drag, not one per step"
        assert settings.load()["music_volume"] == pytest.approx(0.8)
    finally:
        d.close()


# ------------------------------------------------------------------------------------------ centre return
def flicks(landings: list[tuple[float, float]], seed: int = 3) -> list[tuple[int, int]]:
    """A stream: rest → out to the edge → back, landing at each given point (with 1-count noise)."""
    rng = random.Random(seed)
    pts: list[tuple[int, int]] = [(128, 128)] * 80
    for k, (lx, ly) in enumerate(landings):
        a = k * 0.8
        pts += [(round(128 + 127 * math.cos(a)), round(128 + 127 * math.sin(a)))] * 20
        pts += [(round(lx + rng.choice((-0.4, 0, 0.4))), round(ly + rng.choice((-0.4, 0, 0.4)))) for _ in range(120)]
    return pts


def test_consistent_landing_is_calibratable():
    r = analyse_returns(flicks([(126, 124)] * 6))
    assert r.releases == 6 and r.spread_pct < RETURN_OK
    assert "recalibrating the centre fixes" in r.summary("Right stick")


def test_scattered_landing_is_a_worn_spring():
    rng = random.Random(9)
    r = analyse_returns(flicks([(128 + rng.uniform(-7, 7), 128 + rng.uniform(-7, 7)) for _ in range(8)]))
    assert r.releases == 8 and r.spread_pct >= RETURN_OK and r.verdict in (Verdict.WATCH, Verdict.BAD)
    assert "spring" in r.summary("Left stick")


def test_healthy_stick():
    r = analyse_returns(flicks([(128, 128)] * 5))
    assert r.verdict is Verdict.GOOD and r.worst_pct < 1


def test_no_flicks_or_too_few():
    assert analyse_returns([(128, 128)] * 500).releases == 0
    r = analyse_returns(flicks([(128, 128)] * 2))
    assert "at least 3 times" in r.summary("Left stick")


def test_holding_at_the_edge_is_not_a_landing():
    pts = [(128, 128)] * 50 + [(255, 128)] * 2000  # pushed and held, never let go
    assert analyse_returns(pts).releases == 0


# ------------------------------------------------------------------------------------------ centre from flicks
@pytest.fixture
def sim(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    from dualsense_health.sim import device as simdev
    from dualsense_health.sim.driver import AppDriver

    simdev.SIM_NVM.clear()
    made = []

    def make(scenario="offset"):
        d = AppDriver(scenario)
        made.append(d)
        return d

    yield make
    for d in made:
        d.close()


def _flick_both(d, n: int) -> None:
    corners = ("top-left", "top-right", "bottom-left", "bottom-right")
    for i in range(n):
        for side in ("left", "right"):
            d.sim.flick_from(side, corners[i % 4])
        d.pump(0.7)


def test_centre_from_flicks_aims_at_the_average_landing(sim):
    d = sim("offset")
    page = d.page("Sticks")
    card = page.calibrate
    page._open_flow(card, card.start_landing)
    assert card._landing.active and "doesn't have to be exact" in card.step.text()
    for _ in range(4):  # first round, then check rounds until it's done
        _flick_both(d, 7)
        if not card._landing.active:
            break
    assert not card._landing.active
    assert card.keep.isVisible() and card.undo.isVisible(), "same Keep/Undo ending as the other calibrations"
    assert d.hub.ds.read_calibration_values() != card._landing.original, "the centre values were adjusted"


def test_centre_from_flicks_restores_on_timeout(sim, monkeypatch):
    from dualsense_health.ui.pages import landing_centre

    monkeypatch.setattr(landing_centre, "ROUND_TIMEOUT_S", 0.5)
    d = sim("offset")
    page = d.page("Sticks")
    card = page.calibrate
    before = d.hub.ds.read_calibration_values()
    page._open_flow(card, card.start_landing)
    d.pump(1.2)  # nobody flicks
    assert not card._landing.active and "Nothing was changed" in card.step.text()
    assert d.hub.ds.read_calibration_values() == before and not card.keep.isVisible()


def test_centre_from_flicks_stops_cleanly_on_unplug(sim):
    d = sim("offset")
    page = d.page("Sticks")
    card = page.calibrate
    page._open_flow(card, card.start_landing)
    _flick_both(d, 2)
    d.sim.unplug()
    d.pump(1.5)
    assert not card._landing.active and not card.keep.isVisible()
