"""Speaker / headphone jack / microphone and lights (F23, F24): tone detection, verdicts, output bytes, restore-on-stop,
unplug mid-test, microphone permission, and an offscreen Qt smoke test. No audio hardware is needed."""

from __future__ import annotations

import threading
import time
from types import SimpleNamespace

import numpy as np
import pytest

from dualsense_health.device import DeviceInfo, DualSense
from dualsense_health.diagnostics import audio, lights
from dualsense_health.diagnostics.sticks import Verdict
from dualsense_health.protocol import output_report as orp
from dualsense_health.protocol.constants import PID_DUALSENSE, Transport
from dualsense_health.protocol.output_report import OutputState, build_common, build_output_report

SR = 48000


def tone(freq=1000.0, seconds=1.0, amp=0.3):
    t = np.arange(int(SR * seconds)) / SR
    return amp * np.sin(2 * np.pi * freq * t)


# ---------------------------------------------------------------------------------------------- tone detection
def test_pure_sine_is_detected():
    r = audio.analyse_tone(tone(), SR, 1000)
    assert r.detected and r.snr_db > 40 and abs(r.peak_hz - 1000) < 1.5


def test_sine_in_noise_is_detected_down_to_a_poor_signal():
    rng = np.random.default_rng(1)
    r = audio.analyse_tone(tone(amp=0.05) + rng.normal(0, 0.02, SR), SR, 1000)
    assert r.detected and 12 < r.snr_db < 60


def test_white_noise_is_not_a_tone():
    rng = np.random.default_rng(2)
    for _ in range(5):
        assert not audio.analyse_tone(rng.normal(0, 0.1, SR), SR, 1000).detected


def test_silence_is_silent_not_detected():
    r = audio.analyse_tone(np.zeros(SR), SR, 1000)
    assert r.silent and not r.detected
    assert r.summary() == audio.MIC_BLOCKED  # names this system's privacy switch (was "macOS" only; §70)


def test_wrong_frequency_is_not_accepted():
    r = audio.analyse_tone(tone(1500), SR, 1000)
    assert not r.detected and abs(r.peak_hz - 1500) < 2
    assert "something else" in r.summary()


def test_two_channels_use_the_best_one():
    x = np.stack([np.zeros(SR), tone()], axis=1)
    assert audio.analyse_tone(x, SR, 1000).detected


def test_hum_does_not_hide_the_tone():
    hum = 0.1 * np.sin(2 * np.pi * 50 * np.arange(SR) / SR) + 0.05 * np.sin(2 * np.pi * 120 * np.arange(SR) / SR)
    assert audio.analyse_tone(tone() + hum, SR, 1000).detected


def test_degenerate_input_never_raises():
    for x in (np.array([]), np.ones(10), np.full(SR, np.nan), np.zeros((0, 2))):
        assert not audio.analyse_tone(x, SR, 1000).detected


def test_loudest_window_finds_a_late_tone():
    x = np.concatenate([np.zeros(SR), tone(seconds=0.8), np.zeros(SR)])
    w = audio.loudest_window(x, SR, 0.5)
    assert len(w) == SR // 2 and audio.analyse_tone(w, SR, 1000).detected


# ---------------------------------------------------------------------------------------------- microphone verdicts
def levels(quiet, loud, quiet_s=0.8, total_s=3.5):
    n_q, n = int(quiet_s / (audio.BLOCK / SR)), int(total_s / (audio.BLOCK / SR))
    rng = np.random.default_rng(3)
    return list(quiet * (1 + 0.1 * rng.standard_normal(n_q))) + list(loud * (1 + 0.3 * rng.standard_normal(n - n_q)))


def test_mic_hears_a_voice():
    r = audio.analyse_mic(levels(0.001, 0.05))
    assert r.verdict is Verdict.GOOD and r.rise_db > 20 and not r.silent


def test_mic_faint_voice_is_a_watch():
    assert audio.analyse_mic(levels(0.001, 0.0025)).verdict is Verdict.WATCH


def test_mic_hearing_nothing_is_bad():
    r = audio.analyse_mic(levels(0.001, 0.001))
    assert r.verdict is Verdict.BAD and not r.silent and "didn't pick up" in r.message


def test_mic_all_zero_means_blocked_or_off():
    r = audio.analyse_mic(levels(0.0, 0.0))
    assert r.verdict is Verdict.BAD and r.silent and "Privacy" in r.message


def test_mic_all_zero_while_muted_says_muted():
    r = audio.analyse_mic(levels(0.0, 0.0), muted=True)
    assert r.silent and "muted" in r.message


def test_mic_too_short_recording():
    assert audio.analyse_mic([0.01] * 5).verdict is Verdict.BAD


def test_block_levels_matches_rms():
    lv = audio.block_levels(tone(amp=0.5), 1024)
    assert abs(lv[3] - 0.5 / np.sqrt(2)) < 0.01


# ---------------------------------------------------------------------------------------------- output bytes
def common(**kw):
    return build_common(OutputState(**kw))


def test_lightbar_bytes():
    c = common(lightbar=(10, 20, 30))
    assert c[1] & orp.VF1_LIGHTBAR and tuple(c[44:47]) == (10, 20, 30)
    # the colour must NOT carry the setup: it means "fade out", and with every colour it kept the strips dark
    assert not c[38] & orp.VF2_LIGHTBAR_SETUP and c[41] == 0
    setup = common(lightbar_setup=True)
    assert setup[38] & orp.VF2_LIGHTBAR_SETUP and setup[41] == orp.LIGHTBAR_SETUP_LIGHT_OUT
    assert not setup[1] & orp.VF1_LIGHTBAR


def test_lightbar_setup_is_sent_once_per_connection_before_the_first_colour():
    from dualsense_health.device import DualSense
    from dualsense_health.protocol.constants import Transport

    class FakeHid:
        def __init__(self):
            self.sent = []

        def write(self, report):
            self.sent.append(bytes(report))
            return len(report)

    ds = DualSense.__new__(DualSense)  # no hardware: only the send path
    ds._dev, ds.output, ds._out_seq, ds._vibration_v2 = FakeHid(), OutputState(), 0, True
    ds.info = type("Info", (), {"transport": Transport.USB})()
    ds.send(OutputState(lightbar=(255, 0, 0)))
    ds.send(OutputState(lightbar=(0, 255, 0)))
    ds.send(OutputState(player_leds=0b00100))
    c = [r[1:48] for r in ds._dev.sent]  # USB report: id, then the common block
    setups = [i for i, x in enumerate(c) if x[38] & orp.VF2_LIGHTBAR_SETUP]
    assert setups == [0] and len(c) == 4
    assert tuple(c[1][44:47]) == (255, 0, 0) and tuple(c[2][44:47]) == (0, 255, 0)


def test_player_led_and_mute_led_bytes():
    c = common(player_leds=0b10101, mute_led=2)
    assert c[1] & orp.VF1_PLAYER_LEDS and c[43] == 0b10101
    assert c[1] & orp.VF1_MIC_MUTE_LED and c[8] == 2
    assert common(player_leds=0xFF)[43] == 0x1F  # only five LEDs


def test_nothing_claimed_by_default():
    c = common()
    assert c[1] == 0 and c[0] == orp.VF0_RIGHT_TRIGGER | orp.VF0_LEFT_TRIGGER and c[38] == 0
    assert not (c[0] & (orp.VF0_SPEAKER_VOLUME | orp.VF0_MIC_VOLUME | orp.VF0_AUDIO_CONTROL))


def test_speaker_route_bytes_match_sonys_driver():
    c = common(audio_path=orp.PATH_SPEAKER, speaker_volume=0x64, speaker_preamp=2)
    assert c[0] & orp.VF0_AUDIO_CONTROL and c[7] == 0x30  # path 3 in bits 4-5
    assert c[0] & orp.VF0_SPEAKER_VOLUME and c[5] == 0x64
    assert c[1] & orp.VF1_AUDIO_CONTROL2 and c[37] == 2


def test_headphone_path_and_volumes_are_clamped():
    c = common(audio_path=orp.PATH_HEADPHONES, headphone_volume=500, mic_volume=500, speaker_volume=999)
    assert c[7] == 0 and c[0] & orp.VF0_AUDIO_CONTROL
    assert c[4] == 0x7F and c[6] == 0x40 and c[5] == 0xFF


def test_mic_mute_uses_power_save_bit():
    on, off = common(mic_mute=True), common(mic_mute=False)
    assert on[1] & orp.VF1_POWER_SAVE and on[9] == orp.POWER_SAVE_MIC_MUTE
    assert off[1] & orp.VF1_POWER_SAVE and off[9] == 0


def test_audio_never_sets_the_haptics_select_bit():
    """HAPTICS_SELECT silences HD haptics (PROJECT_NOTES §28.3): audio and light reports must never claim it."""
    for st in (OutputState(audio_path=3, speaker_volume=0x50, speaker_preamp=2, mic_mute=True, mic_volume=0x40),
               OutputState(lightbar=(1, 2, 3), player_leds=5, mute_led=1, player_brightness=1)):
        assert not (build_common(st)[0] & (orp.VF0_HAPTICS_SELECT | orp.VF0_COMPATIBLE_VIBRATION))


def test_reports_stay_valid_on_both_transports():
    st = OutputState(audio_path=3, speaker_volume=0x50, lightbar=(1, 2, 3))
    usb = build_output_report(st, Transport.USB)
    assert len(usb) == 63 and usb[0] == 2 and usb[1 + 5] == 0x50 and usb[1 + 44:1 + 47] == bytes([1, 2, 3])
    from dualsense_health.protocol.constants import CRC_SEED_OUTPUT
    from dualsense_health.protocol.crc import check_crc

    bt = build_output_report(st, Transport.BLUETOOTH, 3)
    assert len(bt) == 78 and check_crc(CRC_SEED_OUTPUT, bt)


# ---------------------------------------------------------------------------------------------- fakes
class FakeHub:
    simulate = None

    def __init__(self, transport=Transport.USB, headphones=False, mic_muted=False):
        self.ds = SimpleNamespace(transport=transport)
        self.sent: list[OutputState] = []
        self._out = OutputState()
        self.alive = True
        self.state = SimpleNamespace(headphones=headphones, mic_plugged=False, mic_muted=mic_muted,
                                     buttons=SimpleNamespace(mute=False), battery_level=8, battery_label="80–90%")

    def send(self, state):
        if not self.alive:
            return False
        self.sent.append(state)
        self._out = state
        return True

    @property
    def output(self):
        return self._out

    def latest(self):
        return self.state


class FakeBackend:
    def __init__(self, recording=None, out=1, inp=2, meter_blocks=None, open_error=None):
        self.out, self.inp = out, inp
        self.recording = recording
        self.meter_blocks = meter_blocks or []
        self.open_error = open_error
        self.played: list = []
        self.stops = 0
        self.record_started = threading.Event()
        self.hold: threading.Event | None = None

    def available(self):
        return True

    def output_device(self):
        return self.out

    def input_device(self):
        return self.inp

    def play(self, buf, device):
        self.played.append((buf.shape, device))

    def stop(self):
        self.stops += 1

    def open_meter(self, device, on_block):
        if self.open_error:
            raise self.open_error
        for b in self.meter_blocks:
            on_block(b)
        return SimpleNamespace(stop=lambda: None, close=lambda: None)

    def play_and_record(self, buf, out_dev, in_dev, seconds):
        self.played.append((buf.shape, out_dev))
        self.record_started.set()
        if self.hold is not None:
            self.hold.wait(3)
        return self.recording if self.recording is not None else np.zeros((SR, 2), dtype=np.float32)


def audio_fields_clear(state: OutputState) -> bool:
    return all(getattr(state, f) is None for f in audio.AUDIO_FIELDS)


# ---------------------------------------------------------------------------------------------- speaker + restore
def test_speaker_routes_plays_and_restores():
    hub, be = FakeHub(), FakeBackend()
    t = audio.AudioTester(hub, be)
    secs = t.play_speaker()
    assert 0.5 < secs <= audio.MAX_TONE_S
    routed = hub.sent[0]
    assert routed.audio_path == orp.PATH_SPEAKER and routed.speaker_volume == audio.SPEAKER_VOLUME
    assert be.played and be.played[0][0][1] == 4  # a 4-channel buffer for the controller's device
    t.finish()
    quiet, cleared = hub.sent[-2], hub.sent[-1]
    assert quiet.speaker_volume == 0 and quiet.audio_path == orp.PATH_HEADPHONES
    assert audio_fields_clear(cleared) and be.stops >= 1
    n = len(hub.sent)
    t.finish()  # idempotent: nothing more is sent
    assert len(hub.sent) == n


def test_tone_is_on_both_audio_channels_and_not_on_the_haptic_ones():
    buf = audio.to_channels(audio.chime())
    assert np.abs(buf[:, 0]).max() > 0.1 and np.array_equal(buf[:, 0], buf[:, 1])
    assert not buf[:, 2:].any()
    assert np.abs(buf).max() <= 0.35  # quiet: it is night


def test_headphone_signal_goes_left_then_right_and_is_soft():
    buf = audio.headphone_signal()
    half = len(buf) // 2
    assert np.abs(buf[:half, 0]).max() > 0.05 and np.abs(buf[half:, 0]).max() < 1e-6
    assert np.abs(buf[half:, 1]).max() > 0.05 and np.abs(buf[:half, 1]).max() < 1e-6
    assert np.abs(buf).max() <= 0.15


def test_all_tones_respect_the_max_duration():
    assert len(audio.sine(500, 10.0)) / SR <= audio.MAX_TONE_S
    assert len(audio.chime()) / SR <= audio.MAX_TONE_S
    assert len(audio.headphone_signal()) / SR <= audio.MAX_TONE_S


def test_headphones_need_something_plugged_in():
    hub = FakeHub(headphones=False)
    t = audio.AudioTester(hub, FakeBackend())
    with pytest.raises(audio.AudioError, match="Plug headphones"):
        t.play_headphones()
    assert not hub.sent  # nothing routed
    hub.state.headphones = True
    t.play_headphones()
    assert hub.sent[0].audio_path == orp.PATH_HEADPHONES and hub.sent[0].speaker_volume is None
    t.finish()
    assert audio_fields_clear(hub.output)


def test_availability_messages_are_honest():
    hub = FakeHub()
    assert audio.AudioTester(hub, FakeBackend()).unavailable_reason() is None
    hub.ds = None
    assert "Connect" in audio.AudioTester(hub, FakeBackend()).unavailable_reason()
    bt = FakeHub(Transport.BLUETOOTH)
    why = audio.AudioTester(bt, FakeBackend()).unavailable_reason()
    assert "USB" in why and "0x32" in why
    sim = FakeHub()
    sim.simulate = "healthy"
    assert audio.AudioTester(sim, FakeBackend()).unavailable_reason() == audio.SIM_MESSAGE
    assert "audio device wasn't found" in audio.AudioTester(FakeHub(), FakeBackend(out=None)).unavailable_reason()
    with pytest.raises(audio.AudioError):
        audio.AudioTester(bt, FakeBackend()).play_speaker()
    assert not bt.sent


def test_unplug_before_routing_is_an_honest_error():
    hub = FakeHub()
    hub.alive = False
    t = audio.AudioTester(hub, FakeBackend())
    with pytest.raises(audio.AudioError, match="Disconnected"):
        t.play_speaker()
    t.finish()  # still safe


def test_unplug_during_playback_restore_never_raises():
    hub = FakeHub()
    t = audio.AudioTester(hub, FakeBackend())
    t.play_speaker()
    hub.alive = False
    t.abort()  # sends fail quietly, sound is stopped


# ---------------------------------------------------------------------------------------------- loopback
def echo(freq=1000.0, noise=0.003, lag=0.12):
    """What the microphone records while the speaker plays a tone: silence, then the tone, plus room noise."""
    rng = np.random.default_rng(5)
    n = int(SR * 1.6)
    x = rng.normal(0, noise, (n, 2)).astype(np.float32)
    s = int(SR * lag)
    x[s : s + SR, :] += tone(freq, 1.0, 0.05)[:, None]
    return x


def test_loopback_hears_the_speaker():
    hub, be = FakeHub(), FakeBackend(recording=echo())
    r = audio.AudioTester(hub, be).run_loopback()
    assert r.detected and r.snr_db > 20 and abs(r.peak_hz - 1000) < 2
    assert hub.sent[0].audio_path == orp.PATH_SPEAKER
    assert audio_fields_clear(hub.output)  # always put back


def test_loopback_with_a_dead_speaker():
    rng = np.random.default_rng(6)
    hub = FakeHub()
    r = audio.AudioTester(hub, FakeBackend(recording=rng.normal(0, 0.003, (SR, 2)))).run_loopback()
    assert not r.detected and not r.silent
    assert audio_fields_clear(hub.output)


def test_loopback_with_a_blocked_microphone_is_all_zeros():
    r = audio.AudioTester(FakeHub(), FakeBackend()).run_loopback()
    assert r.silent and not r.detected and "Privacy" in r.summary()


def test_loopback_backend_error_becomes_a_readable_error_and_restores():
    class Broken(FakeBackend):
        def play_and_record(self, *a):
            raise audio.AudioError("Couldn't record from the microphone (Permission denied).")

    hub = FakeHub()
    with pytest.raises(audio.AudioError, match="Couldn't record"):
        audio.AudioTester(hub, Broken()).run_loopback()
    assert audio_fields_clear(hub.output)


def test_loopback_unplugged_mid_test_discards_the_result():
    hub, be = FakeHub(), FakeBackend(recording=echo())
    be.hold = threading.Event()
    t = audio.AudioTester(hub, be)
    job = t.start_loopback()
    assert be.record_started.wait(2) and t.busy
    with pytest.raises(audio.AudioError, match="still running"):
        t.start_loopback()
    hub.alive = False
    t.abort()
    be.hold.set()
    assert job.wait(3) and job.cancelled and job.result is None


def test_loopback_never_hangs_the_caller():
    class Stuck(FakeBackend):
        def play_and_record(self, *a):
            time.sleep(0.5)
            return np.zeros((SR, 2), dtype=np.float32)

    hub = FakeHub()
    t = audio.AudioTester(hub, Stuck())
    job = t.start_loopback()
    assert not job.done.is_set()  # returns at once; the work is in a thread
    assert job.wait(3)
    t.finish()


# ---------------------------------------------------------------------------------------------- microphone meter
def blocks(level, n):
    rng = np.random.default_rng(7)
    return [(rng.normal(0, level, (audio.BLOCK, 2))).astype(np.float32) for _ in range(n)]


def test_mic_meter_and_verdict():
    n_q, n_l = int(0.8 / (audio.BLOCK / SR)) + 1, int(2.7 / (audio.BLOCK / SR))
    be = FakeBackend(meter_blocks=blocks(0.001, n_q) + blocks(0.05, n_l))
    t = audio.AudioTester(FakeHub(), be)
    t.start_mic()
    assert t.mic_level > 0.01 and t.mic_peak > 0 and t.mic_elapsed() >= 3.0
    r = t.finish_mic()
    assert r.verdict is Verdict.GOOD and not t.busy


def test_mic_permission_denied_at_open_is_a_clear_message():
    err = audio.AudioError("Couldn't open the microphone (Permission denied). On macOS check System Settings.")
    t = audio.AudioTester(FakeHub(), FakeBackend(open_error=err))
    with pytest.raises(audio.AudioError, match="macOS"):
        t.start_mic()
    assert not t.busy


def test_mic_permission_denied_silently_is_detected_from_zeros():
    n = int(3.5 / (audio.BLOCK / SR)) + 2
    t = audio.AudioTester(FakeHub(), FakeBackend(meter_blocks=[np.zeros((audio.BLOCK, 2), np.float32)] * n))
    t.start_mic()
    assert t.mic_peak == 0.0
    r = t.finish_mic()
    assert r.silent and r.verdict is Verdict.BAD and "Privacy" in r.message


def test_mic_without_an_input_device():
    with pytest.raises(audio.AudioError, match="microphone wasn't found"):
        audio.AudioTester(FakeHub(), FakeBackend(inp=None)).start_mic()


def test_abort_closes_the_meter():
    be = FakeBackend(meter_blocks=blocks(0.01, 3))
    t = audio.AudioTester(FakeHub(), be)
    t.start_mic()
    assert t.busy
    t.abort()
    assert not t.busy


# ---------------------------------------------------------------------------------------------- jack + mute
def test_jack_text():
    assert audio.jack_of(None) is None
    assert audio.jack_of(SimpleNamespace(headphones=False, mic_plugged=False)).text == "Headphone jack empty"
    assert audio.jack_of(SimpleNamespace(headphones=True, mic_plugged=False)).text == "Headphones plugged in"
    assert audio.jack_of(SimpleNamespace(headphones=True, mic_plugged=True)).text == "Headset plugged in"


def test_mute_button_toggles_once_per_press():
    m = audio.MuteButton()
    assert [m.feed(x) for x in (False, True, True, False, True)] == [False, True, False, False, True]
    assert not m.muted  # two presses = back to unmuted
    m.feed(False)
    m.feed(True)
    assert m.muted and m.patch() == {"mute_led": 1, "mic_mute": True}


# ---------------------------------------------------------------------------------------------- lights
def test_lightbar_steps_cover_rgbw_and_three_brightnesses():
    steps = lights.lightbar_steps()
    assert [s.lightbar for s in steps[:4]] == [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 255)]
    greys = [s.lightbar[0] for s in steps[4:]]
    assert greys == sorted(greys) and greys[-1] == 255 and greys[0] < 50


def test_player_steps_light_one_by_one_then_all():
    steps = lights.player_steps()
    assert [s.player_leds for s in steps] == [1, 2, 4, 8, 16, 31]


def test_battery_on_the_leds():
    assert [lights.led_count(lights.battery_leds(lv)) for lv in range(11)] == [1, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5]
    assert lights.battery_colour(9)[1] > 150 and lights.battery_colour(1)[0] > 150
    assert lights.scaled((200, 100, 50), 0.5) == (100, 50, 25) and lights.scaled((9, 9, 9), 5) == (9, 9, 9)


def run_all(seq):
    steps = []
    while (s := seq.advance()) is not None:
        steps.append(s)
    return steps


def test_light_sequence_restores_defaults_and_releases_unset_fields():
    hub = FakeHub()
    seq = lights.LightSequence(hub, lights.lightbar_steps() + lights.mute_led_steps())
    steps = run_all(seq)
    assert len(steps) == 7 + 3 and seq.finished and not seq.failed
    back, released = hub.sent[-2], hub.sent[-1]
    assert back.lightbar == lights.DEFAULT_LIGHTBAR and back.mute_led == lights.MUTE_OFF
    assert released.lightbar is None and released.mute_led is None and released.player_leds is None
    n = len(hub.sent)
    seq.restore()
    assert len(hub.sent) == n  # idempotent


def test_light_sequence_restores_what_the_app_had_set():
    hub = FakeHub()
    hub._out = OutputState(lightbar=(5, 6, 7), player_leds=1)
    seq = lights.LightSequence(hub, lights.player_steps() + lights.lightbar_steps())
    run_all(seq)
    assert hub.output.lightbar == (5, 6, 7) and hub.output.player_leds == 1


def test_light_sequence_on_unplug_reports_failure_and_never_raises():
    hub = FakeHub()
    seq = lights.LightSequence(hub, lights.player_steps())
    seq.advance()
    hub.alive = False
    assert seq.advance() is None and seq.failed
    seq.restore()


def test_stopping_early_restores():
    hub = FakeHub()
    seq = lights.LightSequence(hub, lights.lightbar_steps())
    seq.advance()
    seq.advance()
    seq.restore()
    assert hub.output.lightbar is None and hub.sent[-2].lightbar == lights.DEFAULT_LIGHTBAR


def test_reset_state():
    hub = FakeHub()
    assert lights.reset_state(hub)
    assert hub.sent[0].lightbar == lights.DEFAULT_LIGHTBAR and hub.sent[0].player_leds == 4
    assert hub.output.lightbar is None


# ---------------------------------------------------------------------------------------------- device + simulator
class RecordingHid:
    def __init__(self):
        self.reports = []

    def write(self, report):
        self.reports.append(bytes(report))
        return len(report)

    def close(self):
        pass


def test_closing_the_device_unroutes_a_speaker_left_on():
    ds = DualSense.__new__(DualSense)
    ds.info = DeviceInfo(b"x", PID_DUALSENSE, "DualSense", Transport.USB, "")
    ds._dev, ds._out_seq, ds._vibration_v2 = RecordingHid(), 0, True
    ds.output = OutputState(audio_path=3, speaker_volume=0x50, speaker_preamp=2)
    ds.reset_outputs()
    first, last = ds._dev.reports[0], ds._dev.reports[-1]
    assert first[1] & orp.VF0_SPEAKER_VOLUME and first[1 + 5] == 0 and first[1 + 7] == 0
    assert first[1] & orp.VF0_AUDIO_CONTROL
    assert not (last[1] & (orp.VF0_SPEAKER_VOLUME | orp.VF0_AUDIO_CONTROL))


def test_simulator_accepts_lights_and_audio_and_models_the_jack_and_mute():
    from dualsense_health.sim.device import SimDualSense

    sim = SimDualSense("healthy")
    sim.send(OutputState(lightbar=(1, 2, 3), player_leds=31, mute_led=2, audio_path=3, speaker_volume=0x50,
                         mic_mute=True))
    assert sim.output.lightbar == (1, 2, 3)
    sim.plug_headphones(True, mic=True)
    s = None
    for _ in range(3):
        s = sim.read_state()
    assert s.headphones and s.mic_plugged and s.mic_muted
    sim.send(OutputState(mic_mute=False))
    assert not sim.read_state().mic_muted


# ---------------------------------------------------------------------------------------------- Qt smoke (offscreen)
pytest.importorskip("PySide6")
from dualsense_health.sim.driver import AppDriver  # noqa: E402


@pytest.fixture
def driver(monkeypatch, tmp_path):
    from dualsense_health.sim import device as simdev

    simdev.SIM_NVM.clear()
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    d = AppDriver("healthy")
    yield d
    d.close()


@pytest.fixture
def page(driver, monkeypatch):
    from dualsense_health.ui.pages.audio_lights import AudioLightsPage

    fast = {name: getattr(lights, name) for name in ("lightbar_steps", "player_steps", "mute_led_steps")}
    for name, fn in fast.items():
        monkeypatch.setattr(lights, name, lambda fn=fn: [lights.LightStep(s.label, 0.03, s.lightbar, s.player_leds,
                                                                           s.mute_led) for s in fn()])
    p = AudioLightsPage(driver.hub)
    p.resize(900, 600)
    p.show()
    driver.pump(0.2)
    yield p
    p.hide()


def test_page_has_actions_and_no_dead_hint(page):
    assert page.actions is not None and not hasattr(page, "hint")  # the hint was never shown (Mac UX #17)


def test_reset_lights_clears_the_open_question(page, driver):
    page.test_mute_led()
    driver.pump(0.6)
    assert page.ask_row.isVisible()
    page.reset_lights()
    assert not page.ask_row.isVisible() and page._ask_key is None


def test_a_new_test_drops_the_previous_question(page, driver):
    page.test_players()
    driver.pump(0.6)
    assert page.ask_row.isVisible()
    page.test_lightbar()
    assert not page.ask_row.isVisible()


def test_check_sound_is_hidden_when_it_can_never_work_and_greyed_with_a_reason_otherwise(page):
    assert page.check_btn.isHidden()  # simulated controller: permanent
    page.tester.unavailable_reason = lambda: audio.BT_MESSAGE  # needs the cable: shown, greyed, says why
    page._refresh_availability()
    assert not page.check_btn.isHidden() and not page.check_btn.isEnabled()
    assert page.check_btn.toolTip() and page.idle.text() == "Tests need the USB cable" and page.idle.isVisible()


def test_one_line_under_the_hero_and_the_question_takes_its_place(page, driver):
    """Mac UX #17: status, idle line and question share ONE slot; never two of them at once."""
    assert page.idle.isVisible() and not page.status.text()
    page.test_mute_led()
    assert page.status.text() and not page.idle.isVisible()  # progress replaces the idle line
    driver.pump(0.6)
    assert page.ask_row.isVisible() and not page.status.isVisible()  # the question replaces the line
    page.no_btn.click()
    assert not page.ask_row.isVisible() and page.status.isVisible()
    assert "mute light" in page.status.text()  # the finding is said on the same line


def test_the_three_icons_stay_in_one_centred_block():
    from dualsense_health.ui.pages.audio_lights import ICONS_MAX_W, icon_xs

    for w in (600, 900, 1400, 2560):
        a, b, c = icon_xs(w)
        assert b == w / 2 and abs((b - a) - (c - b)) < 1e-9
        assert c - a <= ICONS_MAX_W


def test_audio_tests_say_not_available_on_a_simulated_controller(page, driver):
    page.test_speaker()
    assert page.status.text() == audio.SIM_MESSAGE
    page.test_mic()
    assert page.status.text() == audio.SIM_MESSAGE
    page.start_check()
    assert page.status.text() == audio.SIM_MESSAGE
    assert driver.sim.output.audio_path is None  # nothing was routed


def test_lightbar_test_runs_asks_and_restores(page, driver):
    seen = []
    orig = page.hub.send
    page.hub.send = lambda st: (seen.append(st), orig(st))[1]
    page.test_lightbar()
    assert page._task == "lightbar"
    page.test_players()  # one at a time
    assert "One test at a time" in page.status.text()
    driver.pump(0.6)
    assert page._task is None and page.ask_row.isVisible() and "colour" in page.ask_text.text()
    assert {s.lightbar for s in seen if s.lightbar} >= {(255, 0, 0), (0, 255, 0), (0, 0, 255)}
    assert driver.sim.output.lightbar is None  # put back (and released)
    page.yes_btn.click()
    assert not page.ask_row.isVisible() and page.chips["lightbar"].verdict == "good"


def test_answering_no_marks_a_fault(page, driver):
    page.test_players()
    driver.pump(0.6)
    page.no_btn.click()
    assert page.chips["players"].verdict == "bad"


def test_mute_button_toggles_led_and_mic_and_leaving_the_page_undoes_it(page, driver):
    driver.sim.press("mute", 120)
    driver.pump(0.4)
    assert page.mute.muted and driver.sim.output.mute_led == 1 and driver.sim.output.mic_mute is True
    assert page.view.mute_led == 1
    page.tester.unavailable_reason = lambda: None  # pretend this is a real USB controller
    page.test_mic()
    assert "muted" in page.status.text() and page._task is None
    page.start_check()
    assert "muted" in page.status.text() and page._task is None
    page.hide()  # switching to another page
    driver.pump(0.1)
    assert not page.mute.muted and driver.sim.output.mic_mute is None and driver.sim.output.mute_led is None
    assert not driver.sim.v.mic_muted


def test_switching_page_mid_test_restores_the_lights(page, driver):
    page.test_lightbar()
    driver.pump(0.05)
    page.hide()
    driver.pump(0.1)
    assert page._task is None and driver.sim.output.lightbar is None and not page.ask_row.isVisible()


def test_unplug_mid_lights_test_is_honest(page, driver):
    seen = []  # the message is a one-off: it goes again when the controller reconnects (UX audit P2-4)
    page.hub.disconnected.connect(lambda _r: seen.append(page.status.text()))
    page.test_lightbar()
    driver.pump(0.03)
    driver.sim.unplug()
    driver.pump(0.8)
    assert page._task is None and seen and "Disconnected" in seen[0] and not page.ask_row.isVisible()


def test_headphone_jack_is_shown_live(page, driver):
    driver.sim.plug_headphones(True)
    driver.pump(0.3)
    assert page.view.jack and "Headphones" in page.chips["jack"].text()
    driver.sim.plug_headphones(False)
    driver.pump(0.3)
    assert not page.view.jack and "empty" in page.chips["jack"].text()


def test_battery_preview_and_reset(page, driver):
    page.show_battery()
    assert page._task == "battery" and driver.sim.output.player_leds is not None
    page.hide()
    page.show()
    page.reset_lights()
    assert "defaults" in page.status.text()


def test_no_animation_work_while_hidden(page, driver):
    page.test_lightbar()
    page.hide()
    driver.pump(0.1)
    assert not page._timer.isActive() and not page._step_timer.isActive()


def test_renders_in_both_themes(page, driver, tmp_path):
    from dualsense_health.ui import theme

    page.view.set_lights((20, 160, 255), 0b00110, 2)
    page.view.speaker_on, page.view.mic_level = True, 0.6
    for mode in ("dark", "light"):
        theme.apply(driver.app, mode)
        assert not page.grab().isNull()
