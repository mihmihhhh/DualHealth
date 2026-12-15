"""Plays the interface sounds and the ambient loop on the computer's normal output (never the controller).

One small mixer on a sounddevice output stream: the ambient loop (gain eased toward a target, so it fades in/out
instead of cutting) plus any one-shots playing. Everything is rendered once on a background thread; a sound asked
for before it is ready is simply skipped. Any audio problem disables sound quietly: the app never waits on it.

Rules:
- Settings: "sounds" (interface sounds) and "music" (the ambient loop), both on by default.
- The music fades out while the window is not in front, and while a microphone/speaker test runs (duck).
- DSH_SILENT=1 (tests, screenshots, the simulator driver) makes everything a no-op.
"""

from __future__ import annotations

import os
import threading
import time

import numpy as np

from . import synth

FADE_S = 1.6  # ambient fade in/out
FIRST_FADE_S = 8.0  # the very first fade-in after the app opens: the music arrives slowly, under the opening bloom
STOP_FADE_S = 0.15  # switching sounds off fades what's playing instead of cutting it
MUSIC_GAIN = 1.0
UI_GAIN = 1.0
BLOCK = 1024
# Output buffer. "low" (~10–20 ms) underran whenever the UI held Python for longer: switching light/dark restyles every
# widget (~50 ms without the audio thread getting a turn) and the music and the click crackled (owner, 2026-12-13).
# 80 ms rides out such a stall; a click still lands well inside the ~100 ms that reads as instant.
LATENCY_S = 0.08


def _silent() -> bool:
    return os.environ.get("DSH_SILENT") == "1"


# Windows aliases that play on whatever Windows' default is: after a plug-in Windows often makes the controller the
# default speaker, and the fallback below took "Microsoft Sound Mapper" (first in the list), i.e. the controller (§81)
FOLLOWS_DEFAULT = ("microsoft sound mapper", "primary sound driver")


def pick_output() -> int | None:
    """The system's default output, unless that is the DualSense itself (its speaker is for the speaker test)."""
    import sounddevice as sd

    devices = sd.query_devices()

    def ok(i: int) -> bool:
        d = devices[i]
        name = str(d["name"]).lower()
        return (d["max_output_channels"] >= 2 and "dualsense" not in name and "wireless controller" not in name
                and not name.startswith(FOLLOWS_DEFAULT))

    try:
        default = sd.default.device[1]
    except (TypeError, IndexError):
        default = -1
    if isinstance(default, int) and 0 <= default < len(devices) and ok(default):
        return default
    return next((i for i in range(len(devices)) if ok(i)), None)


class Player:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._sounds: dict[str, np.ndarray] = {}
        self._loop: np.ndarray | None = None
        self._loop_pos = 0
        self._voices: list[list] = []  # [array, position]
        self._gain = 0.0  # current ambient gain
        self._target = 0.0
        self._fade_s = FIRST_FADE_S
        self._stream = None
        self._ready = threading.Event()
        self.enabled = not _silent()
        self.sounds_on = True
        self.music_on = True
        self._active = True
        self._ducked = False
        self.sound_volume = 0.5  # 0..1; 0.5 is the designed level, 1.0 is twice as loud (+6 dB), 0 is silent
        self.music_volume = 0.5
        self.started: dict[str, float] = {}  # name → monotonic time it last started (the intro syncs to it)
        self._paused_for_refresh = False
        try:
            from ..haptics import audio as hd_audio

            hd_audio.on_refresh(self._before_refresh, self._after_refresh)  # §80: re-reading devices closes streams
        except Exception:  # noqa: BLE001 - no audio backend: nothing to refresh
            pass

    # ---------------------------------------------------------------------------------------- lifecycle
    def start(self, sounds_on: bool = True, music_on: bool = True, intro: bool | str = True) -> None:
        """intro: True plays the opening bloom ("enter"); a name ("intro") plays that instead; False nothing."""
        self.sounds_on, self.music_on = sounds_on, music_on
        if not self.enabled or self._stream is not None:
            return
        threading.Thread(target=self._render, args=(intro,), daemon=True, name="sound-render").start()

    def _render(self, intro: bool) -> None:
        try:
            first = intro if isinstance(intro, str) else "enter"
            for name in (first, *(k for k in synth.ONE_SHOTS if k != first)):
                self._sounds[name] = synth.ONE_SHOTS[name]()
                if name == first:
                    if self.sounds_on or self.music_on:
                        self._open()  # as soon as the first sound exists; the loop joins when it's ready
                    if intro:
                        self.play(first)
        except Exception:  # noqa: BLE001 - no audio is better than a broken app
            self.enabled = False
            return
        try:  # the music on its own: a problem here leaves the music off, never the clicks (v0.1.0 lost both)
            from ..storage.paths import data_dir

            self._loop = synth.ambient_cached(data_dir() / "cache")
        except Exception:  # noqa: BLE001
            self._loop = None
        self._ready.set()
        self._retarget()

    def _open(self) -> None:
        if self._stream is not None:
            return
        try:
            import sounddevice as sd

            device = pick_output()
            if device is None:
                self.enabled = False
                return
            self._stream = sd.OutputStream(samplerate=synth.RATE, channels=2, dtype="float32", device=device,
                                           blocksize=BLOCK, callback=self._callback, latency=LATENCY_S)
            self._stream.start()
        except Exception:  # noqa: BLE001
            self._stream = None
            self.enabled = False

    def _before_refresh(self) -> None:
        """The sound device list is about to be re-read (a sound test after the controller reconnected): close our
        stream now; it reopens right after (a short pause in the music, §80)."""
        self._paused_for_refresh = self._stream is not None
        self.shutdown()

    def _after_refresh(self) -> None:
        if self._paused_for_refresh:
            self._paused_for_refresh = False
            self._open()

    def shutdown(self) -> None:
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:  # noqa: BLE001
                pass

    # ---------------------------------------------------------------------------------------- controls
    def will_play(self) -> bool:
        """Whether a sound asked for now will actually be heard (enabled, sounds on, not failed)."""
        return self.enabled and self.sounds_on

    def play(self, name: str) -> None:
        if not (self.enabled and self.sounds_on):
            return
        snd = self._sounds.get(name)
        if snd is None:
            return
        if self._stream is None:
            self._open()
        with self._lock:
            if name == "move":  # rapid moves: restart the tick instead of piling them up
                self._voices = [v for v in self._voices if v[0] is not snd]
            self._voices.append([snd, 0, 1.0, 0.0])  # samples, position, gain, gain change per frame
            del self._voices[:-8]
        self.started[name] = time.monotonic()
        self._resume()
        if self._target == 0:
            self._pause_later(len(snd) / synth.RATE + 0.3)

    def fade_out(self, name: str, seconds: float = 0.5) -> None:
        """Ease one playing sound away (the intro, when it's skipped)."""
        snd = self._sounds.get(name)
        with self._lock:
            for v in self._voices:
                if v[0] is snd:
                    v[3] = -1.0 / (seconds * synth.RATE)

    def set_volume(self, sounds: float | None = None, music: float | None = None) -> None:
        """Settings ▸ Volume. The music glides to its new level (no jump while dragging)."""
        if sounds is not None:
            self.sound_volume = max(0.0, min(1.0, float(sounds)))
        if music is not None:
            self.music_volume = max(0.0, min(1.0, float(music)))
            if self._fade_s == FIRST_FADE_S and self._gain > 0:
                self._fade_s = FADE_S
            self._retarget()

    def set_sounds(self, on: bool) -> None:
        self.sounds_on = on
        if not on:
            with self._lock:
                for v in self._voices:
                    v[3] = -1.0 / (STOP_FADE_S * synth.RATE)

    def set_music(self, on: bool) -> None:
        self.music_on = on
        if on and self.enabled and self._stream is None and self._ready.is_set():
            self._open()
        self._retarget()

    def set_active(self, active: bool) -> None:
        """Window in front or not: the music fades away while you're elsewhere."""
        self._active = active
        self._retarget()

    def duck(self, on: bool) -> None:
        """Silence the music while a test listens or plays (mic, speaker, headphones)."""
        self._ducked = on
        self._retarget()

    def _retarget(self) -> None:
        on = self.music_on and self._active and not self._ducked and self._loop is not None
        self._target = MUSIC_GAIN * 2 * self.music_volume if on else 0.0
        if on:
            self._resume()
        else:
            self._pause_later(FADE_S + 0.5)

    # §44: a silent app shouldn't keep the audio device awake and an audio thread mixing zeros. Once the music has
    # faded out and no sound is playing, the stream stops; the next sound or the music coming back restarts it.
    @property
    def stream_running(self) -> bool:
        return self._stream is not None and bool(getattr(self._stream, "active", False))

    def _pause_later(self, seconds: float) -> None:
        if self._stream is None:
            return
        t = threading.Timer(seconds, self._maybe_pause)
        t.daemon = True
        t.start()

    def _maybe_pause(self) -> None:
        stream = self._stream
        if stream is None or self._target > 0 or not getattr(stream, "active", False):
            return
        with self._lock:
            busy = bool(self._voices)
        if busy or self._gain > 0:
            self._pause_later(0.5)  # still fading or a sound still playing: look again shortly
            return
        try:
            stream.stop()
        except Exception:  # noqa: BLE001
            pass

    def _resume(self) -> None:
        stream = self._stream
        if stream is not None and hasattr(stream, "active") and not stream.active:
            try:
                stream.start()
            except Exception:  # noqa: BLE001
                pass

    @property
    def music_gain(self) -> float:
        return self._gain

    # ---------------------------------------------------------------------------------------- audio thread
    def _callback(self, out, frames, _time, _status) -> None:
        out[:] = self.mix(frames)

    def mix(self, frames: int) -> np.ndarray:
        """The next `frames` of output (also used by tests, without a device)."""
        buf = np.zeros((frames, 2), dtype=np.float32)
        loop = self._loop
        if loop is not None and (self._gain > 0 or self._target > 0):
            step = frames / (self._fade_s * synth.RATE)
            g0 = self._gain
            g1 = min(self._target, g0 + step) if self._target > g0 else max(self._target, g0 - step)
            self._gain = g1
            if g1 >= self._target > 0:
                self._fade_s = FADE_S  # the slow first arrival is done; later fades are the normal length
            idx = (self._loop_pos + np.arange(frames)) % len(loop)
            ramp = np.linspace(g0, g1, frames, dtype=np.float32)[:, None]
            buf += loop[idx] * ramp
            self._loop_pos = (self._loop_pos + frames) % len(loop)
        with self._lock:
            keep = []
            for v in self._voices:
                snd, pos, gain, dg = v
                k = min(frames, len(snd) - pos)
                if dg:
                    ramp = np.clip(gain + dg * np.arange(k, dtype=np.float32), 0, 1)[:, None]
                    buf[:k] += snd[pos : pos + k] * ramp * (UI_GAIN * 2 * self.sound_volume)
                    v[2] = max(0.0, gain + dg * k)
                else:
                    buf[:k] += snd[pos : pos + k] * (gain * UI_GAIN * 2 * self.sound_volume)
                v[1] = pos + k
                if v[1] < len(snd) and v[2] > 0:
                    keep.append(v)
            self._voices = keep
        np.clip(buf, -1.0, 1.0, out=buf)
        return buf


_player: Player | None = None


def player() -> Player:
    global _player
    if _player is None:
        _player = Player()
    return _player


def play(name: str) -> None:
    player().play(name)
