"""Speaker, headphone jack and microphone checks (F23). No Qt: the UI page and tools/check_audio_lights.py share this.

How it works (PROJECT_NOTES §33)
- Audio goes through the controller's USB audio device (macOS: 4 output channels; ch1/2 = speaker/headphones,
  ch3/4 = haptics; 2 input channels = microphone). The output report decides where ch1/2 sound: path byte
  (`OutputState.audio_path`), speaker volume and pre-amp, exactly as in Sony's Linux driver.
- The speaker is mono. Routing to it (path 3) plays the RIGHT channel of ch1/2, so every tone is written to both.
- Automatic check: play a tone through the speaker while recording the mic, then look for that tone's frequency in
  the recording (FFT). A speaker + microphone self-test with no human judgement.
- Everything that routes the speaker is undone by `finish()` / `abort()`: sound stopped, speaker volume 0, path back
  to headphones, audio fields cleared. They also run on unplug, page switch and app close (the page calls them).
- Bluetooth: no OS audio device exists there. Audio over BT uses output reports 0x32/0x34 (not implemented yet).
"""

from __future__ import annotations

import sys
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np

from ..haptics import audio as hd_audio
from ..haptics.waveforms import SR
from ..i18n import tr
from ..protocol.constants import Transport
from ..protocol.output_report import (
    PATH_HEADPHONES,
    PATH_SPEAKER,
    SPEAKER_PREAMP_SONY,
    OutputState,
)
from .sticks import Verdict

try:  # optional at import time: the app still runs without an audio backend
    import sounddevice as sd
except (ImportError, OSError):  # pragma: no cover
    sd = None

LOOPBACK_HZ = 1000.0
MAX_TONE_S = 1.5  # never play longer than this (owner is nearby; it's night)
SPEAKER_VOLUME = 0x50  # Sony's range is 0x3D..0x64 (100 %); a little under the top
SPEAKER_AMP = 0.30  # digital level of the test tones (of full scale)
HEADPHONE_AMP = 0.12  # headphones are close to the ears: quiet
LOOPBACK_AMP = 0.40
MIC_QUIET_S = 0.8  # the microphone test measures the room first, then asks for sound
MIC_TOTAL_S = 3.5
BLOCK = 1024  # frames per input block (~21 ms at 48 kHz)

AUDIO_FIELDS = ("speaker_volume", "headphone_volume", "mic_volume", "audio_path", "speaker_preamp")

DISCONNECTED = tr("Disconnected during the test, so there's no result. Reconnect and try again.")
BT_MESSAGE = tr("Audio tests need the USB cable for now. Over Bluetooth the controller's audio travels in output "
                "report 0x32/0x34, which this app doesn't send yet.")
SIM_MESSAGE = tr("Not available on a simulated controller.")


def mic_settings_path(platform: str = sys.platform, windows_build: int | None = None) -> str:
    """Where this system keeps its microphone switch for apps (Windows 11 is build 22000 and later). "" if unknown."""
    if platform == "win32":
        if windows_build is None:
            windows_build = sys.getwindowsversion().build
        return (tr("Settings › Privacy › Microphone › \"Allow desktop apps to access your microphone\"")
                if windows_build < 22000 else
                tr("Settings › Privacy & security › Microphone › \"Let desktop apps access your microphone\""))
    if platform == "darwin":
        return tr("System Settings › Privacy & Security › Microphone")
    return ""


def mic_blocked_text(platform: str = sys.platform, windows_build: int | None = None) -> str:
    where = mic_settings_path(platform, windows_build)
    system = {"win32": "Windows", "darwin": "macOS"}.get(platform)  # product names: not translated
    if not where or system is None:
        return (tr("No signal at all.") + " "
                + tr("The system may be blocking the microphone, or the controller's microphone is switched off."))
    return (tr("No signal at all.") + " "
            + tr("{system} may be blocking the microphone ({where}), or the controller's microphone is switched "
                 "off.", system=system, where=where))


def mic_settings_hint(platform: str = sys.platform) -> str:
    if platform == "darwin":  # the Mac's wording, unchanged
        return tr("On macOS check System Settings › Privacy & Security › Microphone.")
    where = mic_settings_path(platform)
    return tr("Check {where}.", where=where) if where else ""


MIC_BLOCKED = mic_blocked_text()


class AudioError(RuntimeError):
    """A problem the user can read as is (never a stack trace)."""


# ------------------------------------------------------------------------------------------------ signals
def _env(n: int, ramp: float = 0.02) -> np.ndarray:
    env = np.ones(n, dtype=np.float32)
    r = min(int(SR * ramp), n // 2)
    if r:
        env[:r] = np.linspace(0, 1, r)
        env[-r:] = np.linspace(1, 0, r)
    return env


def sine(freq: float, seconds: float, amp: float = 0.3, ramp: float = 0.02) -> np.ndarray:
    n = int(SR * min(seconds, MAX_TONE_S))
    t = np.arange(n) / SR
    return (amp * np.sin(2 * np.pi * freq * t) * _env(n, ramp)).astype(np.float32)


def chime(amp: float = SPEAKER_AMP) -> np.ndarray:
    """Two soft notes, ~0.9 s: easy to notice, not harsh."""
    gap = np.zeros(int(SR * 0.08), dtype=np.float32)
    return np.concatenate([sine(660, 0.38, amp), gap, sine(990, 0.38, amp)])


def to_channels(left: np.ndarray, right: np.ndarray | None = None) -> np.ndarray:
    """The 4-channel buffer for the controller's audio device: ch1/2 audio, ch3/4 (haptics) silent."""
    right = left if right is None else right
    n = max(len(left), len(right))
    buf = np.zeros((n, 4), dtype=np.float32)
    buf[: len(left), 0] = left
    buf[: len(right), 1] = right
    return buf


def headphone_signal(amp: float = HEADPHONE_AMP) -> np.ndarray:
    """Left ear first, then right ear (the jack is stereo, unlike the mono speaker)."""
    left = np.concatenate([sine(660, 0.4, amp), np.zeros(int(SR * 0.5), dtype=np.float32)])
    right = np.concatenate([np.zeros(int(SR * 0.5), dtype=np.float32), sine(880, 0.4, amp)])
    return to_channels(left, right)


# ------------------------------------------------------------------------------------------------ analysis
@dataclass(frozen=True, slots=True)
class ToneResult:
    expected_hz: float
    peak_hz: float
    snr_db: float
    rms: float
    detected: bool

    @property
    def silent(self) -> bool:
        return self.rms < 1e-7

    def summary(self) -> str:
        if self.silent:
            return MIC_BLOCKED
        if self.detected:
            return tr("The microphone heard the speaker: {hz:.0f} Hz tone, {db:.0f} dB above the room noise.",
                      hz=self.peak_hz, db=self.snr_db)
        if self.snr_db >= 6 and abs(self.peak_hz - self.expected_hz) > 25:
            return tr("The microphone heard something else ({hz:.0f} Hz), not the test tone.", hz=self.peak_hz)
        return (tr("The microphone didn't hear the speaker.") + " "
                + tr("The speaker or the microphone may be faulty."))


def loudest_window(x: np.ndarray, sr: int, seconds: float) -> np.ndarray:
    """The most energetic `seconds` of x (the tone starts a little after the recording does)."""
    n = int(sr * seconds)
    if len(x) <= n:
        return x
    step = max(sr // 20, 1)
    csum = np.concatenate([[0.0], np.cumsum(x.astype(np.float64) ** 2)])
    starts = np.arange(0, len(x) - n + 1, step)
    energy = csum[starts + n] - csum[starts]
    s = int(starts[int(np.argmax(energy))])
    return x[s : s + n]


def analyse_tone(x: np.ndarray, sr: int, expected_hz: float, tol_hz: float = 25.0,
                 min_snr_db: float = 12.0) -> ToneResult:
    """Is there a steady tone at expected_hz? SNR = power in the band around it ÷ the median noise power in
    the 150 Hz–8 kHz range (median: a few hum peaks don't fool it). Detected = SNR ≥ min and the loudest peak of the
    spectrum sits at the expected frequency. Handles 2-D input (frames × channels) by taking the best channel."""
    x = np.asarray(x, dtype=np.float64)
    if x.ndim == 2:
        results = [analyse_tone(x[:, c], sr, expected_hz, tol_hz, min_snr_db) for c in range(x.shape[1])]
        return max(results, key=lambda r: (r.detected, r.snr_db))
    if len(x) < 2048 or not np.all(np.isfinite(x)):
        return ToneResult(expected_hz, 0.0, -99.0, 0.0, False)
    x = x - x.mean()
    rms = float(np.sqrt(np.mean(x**2)))
    if rms < 1e-7:
        return ToneResult(expected_hz, 0.0, -99.0, rms, False)
    spec = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
    freqs = np.fft.rfftfreq(len(x), 1 / sr)
    lo, hi = 150.0, min(8000.0, sr / 2 - 1)
    search = (freqs >= lo) & (freqs <= hi)
    band = np.abs(freqs - expected_hz) <= tol_hz
    noise_bins = search & (np.abs(freqs - expected_hz) > 3 * tol_hz)
    if not band.any() or not noise_bins.any():
        return ToneResult(expected_hz, 0.0, -99.0, rms, False)
    noise = float(np.median(spec[noise_bins])) + 1e-30
    sig = float(spec[band].sum())
    snr = 10 * np.log10(max(sig / (noise * band.sum()), 1e-9))
    snr = float(min(snr, 99.0))
    k = int(np.argmax(np.where(search, spec, 0.0)))
    peak = float(freqs[k])
    if 0 < k < len(spec) - 1 and spec[k - 1] > 0 and spec[k + 1] > 0:  # parabolic interpolation on the log spectrum
        a, b, c = np.log(spec[k - 1]), np.log(spec[k]), np.log(spec[k + 1])
        d = a - 2 * b + c
        if d != 0:
            peak = float(freqs[k] + 0.5 * (a - c) / d * (freqs[1] - freqs[0]))
    detected = snr >= min_snr_db and abs(peak - expected_hz) <= tol_hz
    return ToneResult(expected_hz, peak, snr, rms, detected)


def block_levels(x: np.ndarray, block: int = BLOCK) -> list[float]:
    """RMS per block (for synthetic tests; the live meter computes the same per callback)."""
    x = np.asarray(x, dtype=np.float64)
    if x.ndim == 2:
        x = x.mean(axis=1)
    return [float(np.sqrt(np.mean(x[i : i + block] ** 2))) for i in range(0, len(x) - block + 1, block)]


def to_db(v: float) -> float:
    return 20 * float(np.log10(max(v, 1e-9)))


@dataclass(frozen=True, slots=True)
class MicResult:
    verdict: Verdict
    floor_db: float
    peak_db: float
    rise_db: float
    silent: bool
    muted: bool
    message: str


def analyse_mic(levels: Sequence[float], block_s: float = BLOCK / SR, quiet_s: float = MIC_QUIET_S,
                muted: bool = False) -> MicResult:
    """Verdict from the block levels of one recording: the first `quiet_s` is the room (noise floor); the rest is
    where the person speaks or taps. Loud = 95th percentile of the later blocks."""
    lv = np.asarray(list(levels), dtype=np.float64)
    split = int(quiet_s / block_s)
    if len(lv) < split + 5:
        return MicResult(Verdict.BAD, -99, -99, 0, True, muted, tr("The recording was too short to judge."))
    quiet, loud = lv[:split], lv[split:]
    floor, peak = float(np.median(quiet)), float(np.percentile(loud, 95))
    floor_db, peak_db = to_db(floor), to_db(peak)
    rise = peak_db - floor_db
    if float(lv.max()) < 1e-9:
        msg = tr("The microphone is muted. Press the mute button and try again.") if muted else MIC_BLOCKED
        return MicResult(Verdict.BAD, -99, -99, 0, True, muted, msg)
    if rise >= 12 and peak_db >= -55:
        return MicResult(Verdict.GOOD, floor_db, peak_db, rise, False, muted, tr("The microphone hears you."))
    if rise >= 6 and peak_db >= -65:
        return MicResult(Verdict.WATCH, floor_db, peak_db, rise, False, muted,
                         tr("The microphone is faint. Try again closer, near the mute button."))
    return MicResult(Verdict.BAD, floor_db, peak_db, rise, False, muted,
                     tr("The microphone didn't pick up your voice. Speak or tap close to the mute button."))


# ------------------------------------------------------------------------------------------------ jack + mute
@dataclass(frozen=True, slots=True)
class Jack:
    headphones: bool
    mic: bool

    @property
    def text(self) -> str:
        if self.headphones and self.mic:
            return tr("Headset plugged in")
        if self.headphones:
            return tr("Headphones plugged in")
        return tr("Headphone jack empty")


def jack_of(state) -> Jack | None:
    return None if state is None else Jack(bool(state.headphones), bool(state.mic_plugged))


class MuteButton:
    """The mute button does nothing by itself on a PC: the host toggles the orange LED and the microphone switch
    (Sony's Linux driver does the same). Feed it the button state on every report."""

    def __init__(self) -> None:
        self.muted = False
        self._was_down = False

    def feed(self, pressed: bool) -> bool:
        """True exactly when the button was just pressed (the mute state toggled)."""
        edge = pressed and not self._was_down
        self._was_down = pressed
        if edge:
            self.muted = not self.muted
        return edge

    def patch(self) -> dict:
        return {"mute_led": 1 if self.muted else 0, "mic_mute": self.muted}


# ------------------------------------------------------------------------------------------------ backend
# After a replug or a controller restart Windows brings the controller's sound back 8–12 s after the controller (§80)
SOUND_STARTING = tr("The controller's sound is still starting after it reconnected (Windows takes up to ~15 s). "
                    "Try again in a few seconds.")


class SoundDeviceBackend:
    """The real audio devices (PortAudio). Replaced by a fake in tests."""

    def available(self) -> bool:
        return sd is not None

    def output_device(self) -> int | None:
        return hd_audio.pick_device("max_output_channels", 4, 4)

    def input_device(self) -> int | None:
        """The microphone on the same host API as the output: the speaker → mic test is one duplex stream, which
        PortAudio refuses across host APIs (on Windows the output was MME and the mic DirectSound, §70)."""
        return hd_audio.pick_device("max_input_channels", 1, 2, same_api_as_device=self.output_device())

    def play(self, buf: np.ndarray, device: int) -> None:
        try:
            sd.play(buf, SR, device=device)
        except Exception as exc:  # noqa: BLE001
            raise AudioError(tr("Couldn't play on the controller's audio device ({error}).", error=exc)) from exc

    def stop(self) -> None:
        if sd is not None:
            try:
                sd.stop()
            except Exception:  # noqa: BLE001
                pass

    def open_meter(self, device: int, on_block: Callable[[np.ndarray], None]):
        """Starts recording from the microphone; returns an object with .stop(). Raises AudioError."""
        try:
            channels = min(2, int(sd.query_devices(device)["max_input_channels"]))
            stream = sd.InputStream(device=device, channels=channels, samplerate=SR, blocksize=BLOCK,
                                    dtype="float32", callback=lambda indata, *_a: on_block(indata.copy()))
            stream.start()
        except Exception as exc:  # noqa: BLE001
            raise AudioError(tr("Couldn't open the microphone ({error}).", error=exc) + " "
                             + mic_settings_hint()) from exc
        return stream

    def play_and_record(self, buf: np.ndarray, out_dev: int, in_dev: int, seconds: float) -> np.ndarray:
        """Play buf and record the microphone at the same time. Never waits longer than `seconds` + 2 s."""
        try:
            channels = min(2, int(sd.query_devices(in_dev)["max_input_channels"]))
            rec = sd.playrec(buf, SR, channels=channels, device=(in_dev, out_dev), dtype="float32")
            deadline = time.monotonic() + seconds + 2.0
            while time.monotonic() < deadline:
                try:
                    if not sd.get_stream().active:
                        break
                except RuntimeError:  # stopped from another thread (abort)
                    break
                time.sleep(0.02)
            sd.stop()
        except Exception as exc:  # noqa: BLE001
            raise AudioError(tr("Couldn't record from the microphone ({error}).", error=exc) + " "
                             + mic_settings_hint()) from exc
        return np.asarray(rec)


# ------------------------------------------------------------------------------------------------ the tester
class Job:
    """A background loopback run. `done` is set when `result` or `error` is final."""

    def __init__(self) -> None:
        self.done = threading.Event()
        self.result: ToneResult | None = None
        self.error: str | None = None
        self.cancelled = False

    def wait(self, timeout: float = 8.0) -> bool:
        return self.done.wait(timeout)


class AudioTester:
    """Everything that touches the controller's speaker and microphone.

    `hub` needs: send(OutputState) -> bool, output (OutputState), latest() -> ControllerState | None,
    ds (None or an object with .transport) and simulate (None or a scenario name): the app's ControllerHub.
    """

    def __init__(self, hub, backend: SoundDeviceBackend | None = None) -> None:
        self.hub = hub
        self.backend = backend or SoundDeviceBackend()
        self._levels: list[float] = []
        self._meter = None
        self._level = 0.0
        self._peak = 0.0
        self._job: Job | None = None
        self._routed = False
        self.mic_started = 0.0

    # --- availability
    def unavailable_reason(self) -> str | None:
        if self.hub.ds is None:
            return tr("Connect the controller first.")
        if getattr(self.hub, "simulate", None) is not None:
            return SIM_MESSAGE
        if self.hub.ds.transport is not Transport.USB:
            return BT_MESSAGE
        if not self.backend.available() or self.backend.output_device() is None:
            if hd_audio.starting():
                return SOUND_STARTING
            return tr("The controller's USB audio device wasn't found. Unplug it, plug it in again and retry.")
        return None

    def _require(self, need_input: bool = False) -> None:
        why = self.unavailable_reason()
        if why:
            raise AudioError(why)
        if need_input and self.backend.input_device() is None:
            raise AudioError(tr("The controller's microphone wasn't found in the audio devices."))

    def _send(self, state: OutputState) -> None:
        if not self.hub.send(state):
            raise AudioError(DISCONNECTED)

    # --- routing
    def _route(self, path: int, speaker: bool) -> None:
        patch: dict = {"audio_path": path}
        if speaker:
            patch.update(speaker_volume=SPEAKER_VOLUME, speaker_preamp=SPEAKER_PREAMP_SONY)
        self._send(self.hub.output.with_(**patch))
        self._routed = True

    def finish(self) -> None:
        """Stop any sound and put the controller's audio back: speaker volume 0, path = headphones, nothing
        claimed. Safe to call any time, any number of times."""
        self.backend.stop()
        if not self._routed:
            return
        self._routed = False
        out = self.hub.output
        quiet = out.with_(speaker_volume=0, speaker_preamp=0, audio_path=PATH_HEADPHONES)
        self.hub.send(quiet)  # returns False if the controller is gone: nothing left to restore
        self.hub.send(out.with_(**dict.fromkeys(AUDIO_FIELDS)).with_(mic_mute=None))

    def abort(self) -> None:
        """Unplug, page switch or app close: stop everything, discard results."""
        if self._job is not None:
            self._job.cancelled = True
        self._stop_meter()
        self.finish()

    @property
    def busy(self) -> bool:
        return self._meter is not None or (self._job is not None and not self._job.done.is_set())

    # --- speaker / headphones
    def play_speaker(self) -> float:
        """Plays a soft two-note chime on the speaker. Returns its length in seconds."""
        self._require()
        buf = to_channels(chime())
        self._route(PATH_SPEAKER, speaker=True)
        self.backend.play(buf, self.backend.output_device())
        return len(buf) / SR

    def play_headphones(self) -> float:
        self._require()
        jack = jack_of(self.hub.latest())
        if jack is None or not jack.headphones:
            raise AudioError(tr("Plug headphones into the controller's 3.5 mm jack first."))
        buf = headphone_signal()
        self._route(PATH_HEADPHONES, speaker=False)
        self.backend.play(buf, self.backend.output_device())
        return len(buf) / SR

    # --- microphone
    def start_mic(self) -> None:
        self._require(need_input=True)
        if self._meter is not None:
            return
        self._levels = []
        self._level = self._peak = 0.0

        def on_block(indata: np.ndarray) -> None:  # PortAudio thread
            v = float(np.sqrt(np.mean(indata.astype(np.float64) ** 2)))
            self._level = v
            self._peak = max(self._peak, float(np.max(np.abs(indata))))
            self._levels.append(v)

        self._meter = self.backend.open_meter(self.backend.input_device(), on_block)
        self.mic_started = time.monotonic()

    @property
    def mic_level(self) -> float:
        return self._level

    @property
    def mic_peak(self) -> float:
        """Largest sample seen so far: exactly 0 means the OS delivers silence (permission denied or mic off)."""
        return self._peak

    def mic_elapsed(self) -> float:
        return len(self._levels) * BLOCK / SR

    def _stop_meter(self) -> None:
        meter, self._meter = self._meter, None
        if meter is not None:
            try:
                meter.stop()
                meter.close()
            except Exception:  # noqa: BLE001 - a dead stream must never stop the cleanup
                pass

    def finish_mic(self, muted: bool = False) -> MicResult:
        self._stop_meter()
        self._level = 0.0
        return analyse_mic(self._levels, muted=muted)

    # --- automatic speaker -> microphone check
    def start_loopback(self, freq: float = LOOPBACK_HZ, seconds: float = 1.0) -> Job:
        self._require(need_input=True)
        if self.busy:
            raise AudioError(tr("Another audio test is still running."))
        tone = to_channels(sine(freq, seconds, LOOPBACK_AMP, ramp=0.05))
        pad = np.zeros((int(SR * 0.6), 4), dtype=np.float32)  # time for the room and the USB buffers
        buf = np.concatenate([tone, pad])
        self._route(PATH_SPEAKER, speaker=True)
        job = self._job = Job()
        out_dev, in_dev = self.backend.output_device(), self.backend.input_device()

        def work() -> None:
            try:
                with hd_audio.audio_thread():  # Windows: WASAPI streams need COM on this thread (§78)
                    rec = self.backend.play_and_record(buf, out_dev, in_dev, len(buf) / SR)
                if not job.cancelled:
                    window = loudest_window(rec, SR, 0.5) if rec.ndim == 1 else _best_window(rec)
                    job.result = analyse_tone(window, SR, freq)
            except AudioError as exc:
                job.error = str(exc)
            except Exception as exc:  # noqa: BLE001 - a worker must never die silently
                job.error = tr("The speaker check failed ({error}).", error=exc)
            finally:
                job.done.set()

        threading.Thread(target=work, daemon=True, name="loopback").start()
        return job

    def run_loopback(self, freq: float = LOOPBACK_HZ) -> ToneResult:
        """Blocking version for scripts: raises AudioError on any problem; always restores the controller."""
        try:
            job = self.start_loopback(freq)
            if not job.wait(8.0):
                job.cancelled = True
                raise AudioError(tr("The speaker check timed out."))
            if job.error:
                raise AudioError(job.error)
            if job.cancelled or job.result is None:
                raise AudioError(DISCONNECTED)
            return job.result
        finally:
            self.finish()


def _best_window(rec: np.ndarray) -> np.ndarray:
    """Per channel: its loudest 0.5 s; analyse_tone then picks the channel with the best result."""
    cols = [loudest_window(rec[:, c], SR, 0.5) for c in range(rec.shape[1])]
    n = min(len(c) for c in cols)
    return np.stack([c[:n] for c in cols], axis=1)


__all__ = [
    "AUDIO_FIELDS", "AudioError", "AudioTester", "BT_MESSAGE", "DISCONNECTED", "Jack", "Job", "LOOPBACK_HZ",
    "MIC_BLOCKED", "MuteButton", "MicResult", "SIM_MESSAGE", "SoundDeviceBackend", "ToneResult", "analyse_mic",
    "analyse_tone", "block_levels", "chime", "headphone_signal", "jack_of", "loudest_window", "sine", "to_channels",
]
