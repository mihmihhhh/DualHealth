"""Interface sounds + ambient loop: the synthesis is clean (levels, no clicks, a seamless loop) and the mixer
behaves (fades, ducking, settings, never the controller), all without an audio device."""

from __future__ import annotations

import numpy as np
import pytest

from dualsense_health.sound import mixer as player_mod
from dualsense_health.sound import synth


@pytest.fixture(scope="module")
def loop():
    return synth.ambient()


@pytest.mark.parametrize("name", list(synth.ONE_SHOTS))
def test_one_shots_are_clean(name):
    x = synth.ONE_SHOTS[name]()
    assert x.dtype == np.float32 and x.ndim == 2 and x.shape[1] == 2 and np.isfinite(x).all()
    assert np.max(np.abs(x)) == pytest.approx(synth.PEAK[name], rel=1e-3)
    assert abs(float(x[0, 0])) < 1e-3, "starts from silence"
    assert np.max(np.abs(x[:24])) < 0.5 * synth.PEAK[name], "ramps in over the first half millisecond: no click"
    assert np.max(np.abs(x[-48:])) < 1e-3, "fades to silence"
    assert abs(float(x.mean())) < 1e-3, "no DC offset"


def test_ambient_loop_is_seamless_quiet_and_free_of_rumble(loop):
    assert loop.shape == (synth.LOOP_S * synth.RATE, 2) and np.isfinite(loop).all()
    assert np.max(np.abs(loop)) == pytest.approx(synth.AMBIENT_PEAK, rel=1e-3)
    step = np.max(np.abs(np.diff(loop, axis=0)))
    assert np.max(np.abs(loop[0] - loop[-1])) <= step, "the end flows straight into the start"
    mono = loop.mean(axis=1)
    spec = np.abs(np.fft.rfft(mono))
    f = np.fft.rfftfreq(len(mono), 1 / synth.RATE)
    assert spec[f < 60].sum() / spec.sum() < 0.02, "no sub-bass rumble on headphones"
    assert spec[f > 8000].sum() / spec.sum() < 0.01, "nothing hissy"


def _db(v: float) -> float:
    return 20 * np.log10(max(v, 1e-9))


def test_nothing_is_loud():
    """Owner: not loud, never startling. Ceilings in dBFS (0 = full scale)."""
    for name in ("move", "select", "back", "notice"):
        assert _db(float(np.max(np.abs(synth.ONE_SHOTS[name]())))) <= -25.5, name
    enter = synth.enter().mean(axis=1)
    assert _db(float(np.max(np.abs(enter)))) <= -20
    a = np.abs(enter)
    t_half = np.argmax(a >= 0.5 * a.max()) / synth.RATE
    assert t_half >= 0.8, "the opening bloom swells in; it never starts loud"


def test_music_sits_underneath(loop):
    rms = float(np.sqrt(np.mean(loop.mean(axis=1) ** 2)))
    assert _db(rms) <= -36
    assert _db(float(np.max(np.abs(synth.select())))) - _db(float(np.max(np.abs(loop)))) <= 2, \
        "interface sounds read over the music without jumping out of it"


def test_switching_sounds_off_fades_what_is_playing():
    p = make_player()
    p.play("enter")
    run(p, 1.5)
    p.set_sounds(False)
    out = run(p, 0.25)
    assert p._voices == [] and np.max(np.abs(out[-1024:])) < 1e-6
    assert np.max(np.abs(np.diff(out, axis=0))) < 0.01, "a quick fade, not a cut"


def test_synthesis_is_deterministic():
    assert np.array_equal(synth.select(), synth.select())


# ---------------------------------------------------------------------------------------------- the mixer
def make_player(loop=None) -> player_mod.Player:
    p = player_mod.Player()
    p.enabled = True
    p._sounds = {name: fn() for name, fn in synth.ONE_SHOTS.items()}
    if loop is not None:
        p._loop = loop
        p._ready.set()
        p._retarget()
    p._stream = object()  # pretend a device is open; mix() is driven by hand
    return p


def run(p, seconds: float) -> np.ndarray:
    frames = round(seconds * synth.RATE)
    return np.concatenate([p.mix(1024) for _ in range(max(1, frames // 1024))])


def test_music_fades_in_and_out_never_cuts(loop):
    p = make_player(loop)
    first = run(p, 0.1)
    assert np.max(np.abs(first)) < 0.02, "starts from silence"
    run(p, 2.0)
    assert p.music_gain < 0.4 * player_mod.MUSIC_GAIN, "the first arrival is slow: nobody gets startled"
    run(p, player_mod.FIRST_FADE_S)
    assert p.music_gain == pytest.approx(player_mod.MUSIC_GAIN)
    p.set_active(False)  # the window went to the background
    out = run(p, player_mod.FADE_S + 0.1)
    assert p.music_gain == 0.0
    assert np.max(np.abs(np.diff(out, axis=0))) < 0.01, "a fade, not a cut"


def test_duck_and_music_switch(loop):
    p = make_player(loop)
    run(p, player_mod.FIRST_FADE_S + 0.1)
    p.duck(True)
    run(p, player_mod.FADE_S + 0.1)
    assert p.music_gain == 0.0
    p.duck(False)
    p.set_music(False)
    run(p, player_mod.FADE_S + 0.1)
    assert p.music_gain == 0.0
    p.set_music(True)
    run(p, player_mod.FADE_S + 0.1)
    assert p.music_gain == pytest.approx(player_mod.MUSIC_GAIN)


def test_one_shots_mix_and_finish():
    p = make_player()
    p.play("select")
    out = run(p, 0.2)
    assert np.max(np.abs(out)) > 0.02
    run(p, 4.0)
    assert p._voices == []
    p.set_sounds(False)
    p.play("select")
    assert p._voices == []


def test_rapid_moves_do_not_pile_up():
    p = make_player()
    for _ in range(20):
        p.play("move")
    assert len(p._voices) == 1
    for name in ("select", "back", "notice", "enter", "select", "back", "notice", "enter", "select"):
        p.play(name)
    assert len(p._voices) <= 8
    assert np.max(np.abs(run(p, 0.5))) <= 1.0


def test_silent_env_disables_everything(monkeypatch):
    monkeypatch.setenv("DSH_SILENT", "1")
    p = player_mod.Player()
    assert not p.enabled
    p.start()
    p.play("select")
    assert p._stream is None and p._voices == []


def test_never_plays_on_the_controller(monkeypatch):
    import sounddevice as sd

    devices = [{"name": "DualSense Wireless Controller", "max_output_channels": 4},
               {"name": "Mac mini Speakers", "max_output_channels": 2},
               {"name": "Remote Desktop Audio", "max_output_channels": 8}]
    monkeypatch.setattr(sd, "query_devices", lambda: devices)
    monkeypatch.setattr(sd.default, "device", [0, 0])  # the controller is the system default output
    assert player_mod.pick_output() == 1
    monkeypatch.setattr(sd.default, "device", [0, 2])
    assert player_mod.pick_output() == 2
    monkeypatch.setattr(sd, "query_devices", lambda: devices[:1])
    assert player_mod.pick_output() is None


def test_ctrl_m_silences_everything_and_settings_follow(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    from dualsense_health.monitor import settings
    from dualsense_health.sim.driver import AppDriver

    d = AppDriver("healthy")
    try:
        d.pump(0.5)
        d.window.toggle_all_sound()
        page = d.page("Settings")
        assert not page.sounds.on and not page.music.on
        assert settings.load()["sounds"] is False and settings.load()["music"] is False
        assert not d.window.sound.sounds_on and not d.window.sound.music_on
        d.window.toggle_all_sound()
        assert page.sounds.on and page.music.on and settings.load()["sounds"] is True
    finally:
        d.close()


def test_never_falls_back_to_a_windows_alias_that_follows_the_default(monkeypatch):
    """Windows made the controller its default speaker: the fallback took "Microsoft Sound Mapper" (first in the
    list), which plays wherever the default is, i.e. on the controller (§81). Same for DirectSound's alias."""
    import sounddevice as sd

    devices = [{"name": "Microsoft Sound Mapper - Output", "max_output_channels": 2},
               {"name": "Altifalantes (Realtek(R) Audio)", "max_output_channels": 2},
               {"name": "Altifalantes (DualSense Wireles", "max_output_channels": 4},
               {"name": "Primary Sound Driver", "max_output_channels": 2}]
    monkeypatch.setattr(sd, "query_devices", lambda: devices)
    monkeypatch.setattr(sd.default, "device", [0, 2])  # Windows' default output is the controller
    assert player_mod.pick_output() == 1
    monkeypatch.setattr(sd.default, "device", [0, 3])
    assert player_mod.pick_output() == 1


# ------------------------------------------------------------------ the installed app (no .py files) - v0.1.0 bug
def test_the_music_cache_never_reads_source_files(tmp_path, monkeypatch):
    """The installed app ships no .py files. v0.1.0 keyed the saved music by reading synth.py, which failed there and
    switched all sound off. The key must come from MUSIC_VERSION alone, with the source file gone."""
    from pathlib import Path

    monkeypatch.setattr(synth, "__file__", str(tmp_path / "gone" / "synth.py"))  # like a frozen build
    fake = np.zeros((synth.LOOP_S * synth.RATE, 2), np.float32)
    monkeypatch.setattr(synth, "ambient", lambda: fake)
    real_read = Path.read_bytes

    def no_source(self):
        assert self.suffix != ".py", f"the music cache read a source file: {self}"
        return real_read(self)

    monkeypatch.setattr(Path, "read_bytes", no_source)
    out = synth.ambient_cached(tmp_path / "cache")
    assert out is fake and len(list((tmp_path / "cache").glob("ambient-*.npy"))) == 1
    again = synth.ambient_cached(tmp_path / "cache")  # the second launch reads the saved copy
    assert again.shape == fake.shape and again is not fake


def test_a_music_problem_never_silences_the_clicks(monkeypatch):
    """If the music can't be built or loaded, the interface sounds still play and nothing is switched off."""
    monkeypatch.delenv("DSH_SILENT", raising=False)
    p = player_mod.Player()
    monkeypatch.setattr(p, "_open", lambda: None)  # no audio device in tests
    monkeypatch.setattr(synth, "ambient_cached", lambda _d: (_ for _ in ()).throw(OSError("no synth.py")))
    p.enabled = True
    p._render("enter")
    assert p.enabled and p._ready.is_set() and p._loop is None
    assert set(p._sounds) == set(synth.ONE_SHOTS)
