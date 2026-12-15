"""Original interface sounds and an ambient loop, synthesised in numpy (no samples, nothing borrowed).

The brief (owner, 2026-12-12): smooth, abstract, "PS5-style": the airy, glassy, softly reverberant feel of a
console's system UI, without copying any of Sony's sounds. So everything here is built from sine partials, soft
envelopes, filtered noise and a synthetic room:

- move    a tiny glass tick when the selection moves (nav)
- select  two soft bell notes rising a fifth (pill buttons)
- back    the same falling (dismiss)
- enter   a slow bloom when the app opens: air swells, a wide chord opens, a few high sparkles
- notice  a gentle two-note chime (a health note appears)
- ambient a 64 s seamless loop: four warm, slowly crossfading chords, a faint shimmer and air

All output is float32 stereo at 48 kHz, peak-normalised well below full scale. Pure functions: deterministic
(seeded noise), testable without an audio device.
"""

from __future__ import annotations

import numpy as np

RATE = 48_000
LOOP_S = 64  # every ambient frequency and LFO is snapped so it completes whole cycles in this length
# The saved copy of the music is labelled with this. Raise it whenever ambient() or anything it uses changes the sound,
# so every install rebuilds its copy once. (It used to be a hash of this file's source, but the installed app ships no
# .py files: reading it failed, and with it all sound, in v0.1.0.)
MUSIC_VERSION = 1

# Peak levels (linear; 1.0 = full scale). Owner, 2026-12-12: "not loud … we don't want to scare people when they
# enter the app or touch through it". Interface sounds sit -26…-30 dBFS, a few dB above the music so they read
# without startling; the opening bloom peaks at -20 dBFS and takes over a second to swell.
PEAK = {"move": 0.032, "select": 0.05, "back": 0.04, "notice": 0.05, "enter": 0.10, "intro": 0.10}
AMBIENT_PEAK = 0.063  # about -37 dBFS RMS: background, never foreground

def _midi(n: float) -> float:
    return 440.0 * 2 ** ((n - 69) / 12)


def _t(seconds: float) -> np.ndarray:
    return np.arange(round(seconds * RATE)) / RATE


def _env(n: int, attack: float, decay: float) -> np.ndarray:
    """Linear attack, exponential decay (seconds to fall to about -60 dB)."""
    t = np.arange(n) / RATE
    a = np.clip(t / max(attack, 1e-4), 0, 1)
    return a * np.exp(-6.9 * np.maximum(t - attack, 0) / max(decay, 1e-4))


def _bell(f: float, seconds: float, decay: float, attack: float = 0.006, bright: float = 0.2) -> np.ndarray:
    """A soft glass bell: the fundamental plus a quieter, faster-fading upper partial."""
    t = _t(seconds)
    n = len(t)
    tone = np.sin(2 * np.pi * f * t) * _env(n, attack, decay)
    tone += bright * np.sin(2 * np.pi * f * 2.0 * t) * _env(n, attack, decay * 0.35)
    tone += 0.06 * np.sin(2 * np.pi * f * 3.01 * t) * _env(n, attack, decay * 0.18)
    return tone


def _lowpass(x: np.ndarray, cutoff: float, circular: bool = False) -> np.ndarray:
    """Gentle (Gaussian-shaped) low-pass in the frequency domain; works on mono or (n, 2)."""
    n = x.shape[0]
    size = n if circular else 1 << (n - 1).bit_length()
    spec = np.fft.rfft(x, size, axis=0)
    freqs = np.fft.rfftfreq(size, 1 / RATE)
    curve = np.exp(-0.5 * (freqs / cutoff) ** 2)
    spec *= curve[:, None] if x.ndim == 2 else curve
    return np.fft.irfft(spec, size, axis=0)[:n]


def _room(seconds: float, seed: int, damp: float = 5000.0) -> np.ndarray:
    """A synthetic stereo room: decorrelated noise, exponentially decaying, darker over time."""
    rng = np.random.default_rng(seed)
    n = round(seconds * RATE)
    t = np.arange(n) / RATE
    ir = rng.standard_normal((n, 2)) * np.exp(-6.9 * t / seconds)[:, None]
    ir = _lowpass(ir, damp)
    ir[: round(0.012 * RATE)] = 0  # a short pre-delay keeps the dry sound clear
    return ir / np.sqrt(np.sum(ir**2, axis=0, keepdims=True))


def _reverb(dry: np.ndarray, wet: float, seconds: float = 2.2, seed: int = 1, circular: bool = False) -> np.ndarray:
    """Convolve with the room. dry: mono or stereo. circular=True keeps a loop seamless."""
    if dry.ndim == 1:
        dry = np.stack([dry, dry], axis=1)
    ir = _room(seconds, seed)
    n = dry.shape[0]
    if circular:
        size = n
        ir = np.concatenate([ir, np.zeros((max(0, n - len(ir)), 2))])[:n]
    else:
        size = 1 << (n + len(ir) - 2).bit_length()
    out = np.fft.irfft(np.fft.rfft(dry, size, axis=0) * np.fft.rfft(ir, size, axis=0), size, axis=0)
    out = out[:n] if circular else out[: n + len(ir) - 1]
    padded = np.zeros_like(out)
    padded[:n] = dry
    return (1 - wet) * padded + wet * out * 0.6


def _pan(mono: np.ndarray, pos: float) -> np.ndarray:
    """pos -1 (left) .. 1 (right), constant power."""
    a = (pos + 1) * np.pi / 4
    return np.stack([mono * np.cos(a), mono * np.sin(a)], axis=1)


def _finish(x: np.ndarray, peak: float, fade_s: float = 0.25) -> np.ndarray:
    x = x.astype(np.float64)
    if fade_s:
        k = min(len(x), round(fade_s * RATE))
        x[-k:] *= np.linspace(1, 0, k)[:, None]
    m = np.max(np.abs(x)) or 1.0
    return (x / m * peak).astype(np.float32)


def _place(dst: np.ndarray, src: np.ndarray, at: float) -> None:
    i = round(at * RATE)
    k = min(len(src), len(dst) - i)
    if k > 0:
        dst[i : i + k] += src[:k]


# ---------------------------------------------------------------------------------------------- one-shots
def move() -> np.ndarray:
    tick = _bell(_midi(93), 0.14, 0.06, attack=0.004, bright=0.12)  # A6, short and round: no click on top
    dry = _lowpass(tick, 5000)
    return _finish(_reverb(np.concatenate([dry, np.zeros(RATE // 2)]), 0.22, 0.9, seed=3), PEAK["move"], 0.2)


def select() -> np.ndarray:
    out = np.zeros(round(0.35 * RATE))
    _place(out, _bell(_midi(88), 0.3, 0.22), 0.0)  # E6
    _place(out, _bell(_midi(95), 0.3, 0.26) * 0.7, 0.055)  # B6, a fifth up
    dry = _lowpass(out, 4800)
    return _finish(_reverb(np.concatenate([dry, np.zeros(RATE)]), 0.32, 1.4, seed=5), PEAK["select"], 0.3)


def back() -> np.ndarray:
    out = np.zeros(round(0.35 * RATE))
    _place(out, _bell(_midi(91), 0.3, 0.2) * 0.85, 0.0)  # G6
    _place(out, _bell(_midi(86), 0.3, 0.24), 0.05)  # D6, falling a fifth
    dry = _lowpass(out, 5000)
    return _finish(_reverb(np.concatenate([dry, np.zeros(RATE)]), 0.32, 1.4, seed=7), PEAK["back"], 0.3)


def notice() -> np.ndarray:
    out = np.zeros(round(0.6 * RATE))
    _place(out, _bell(_midi(81), 0.5, 0.45, attack=0.01, bright=0.18), 0.0)  # A5
    _place(out, _bell(_midi(88), 0.5, 0.5, attack=0.01, bright=0.18) * 0.7, 0.12)  # E6
    dry = _lowpass(out, 4500)
    return _finish(_reverb(np.concatenate([dry, np.zeros(RATE)]), 0.4, 1.8, seed=9), PEAK["notice"], 0.4)


def enter() -> np.ndarray:
    """The app opening: about 4 s. Air swells in, a wide Dmaj9 blooms, three sparkles rise, all settle."""
    seconds = 4.2
    n = round(seconds * RATE)
    t = np.arange(n) / RATE
    rng = np.random.default_rng(11)
    # air: noise, brightening as it swells, then receding
    swell = np.sin(np.pi * np.clip(t / 2.6, 0, 1)) ** 2
    air = _lowpass(rng.standard_normal(n), 900) * 0.5 + _lowpass(rng.standard_normal(n), 3200) * 0.25 * swell
    air *= swell * 0.35
    # the chord: slow attack, long release, each voice slightly detuned and placed across the field
    chord = np.zeros((n, 2))
    voices = [(50, -0.5), (57, 0.4), (61, -0.2), (64, 0.25), (66, -0.35), (69, 0.5)]  # D3 A3 C#4 E4 F#4 A4
    for i, (note, pos) in enumerate(voices):
        f = _midi(note)
        start = 0.35 + 0.07 * i
        body = np.sin(2 * np.pi * f * t) + 0.5 * np.sin(2 * np.pi * f * 1.0035 * t)
        env = np.clip((t - start) / 0.9, 0, 1) ** 1.5 * np.exp(-np.maximum(t - start - 0.9, 0) / 1.6)
        chord += _pan(body * env * (0.9 - 0.08 * i), pos)
    chord = _lowpass(chord, 2400)
    # sparkles: E6, A6, C#7 rising, quiet and far away
    spark = np.zeros((n, 2))
    for k, (note, pos) in enumerate([(88, -0.6), (93, 0.1), (97, 0.6)]):
        b = _bell(_midi(note), 1.2, 0.9, attack=0.02, bright=0.08) * 0.14
        buf = np.zeros(n)
        _place(buf, b, 1.05 + 0.18 * k)
        spark += _pan(buf, pos)
    mix = chord + spark + _pan(air, 0.0)
    return _finish(_reverb(mix, 0.45, 3.0, seed=13)[: n + RATE], PEAK["enter"], 1.0)


def intro() -> np.ndarray:
    """The opening titles (~6.5 s, §41), timed to ui/intro.py: air and a low D drone swell in, a four-note motif rises
    (D5 F#5 A5 E6) as the controller outline fades in (0.3 s), a wide Dmaj9 blooms under "DualHealth" (1.3 s), three
    soft sparkles with the credit (2.5 s), and the tail carries into the app. Same key and room as the ambient loop,
    so the music that follows feels like its continuation."""
    seconds = 6.5
    n = round(seconds * RATE)
    t = np.arange(n) / RATE
    rng = np.random.default_rng(31)
    swell = np.sin(np.pi * np.clip(t / 4.0, 0, 1)) ** 2
    air = _lowpass(rng.standard_normal(n), 700) * 0.45 * swell
    drone = np.zeros((n, 2))
    for note, pos in ((38, -0.3), (45, 0.3)):  # D2 + A2, felt more than heard
        f = _midi(note + 12)
        env = np.clip(t / 1.8, 0, 1) ** 2 * np.exp(-np.maximum(t - 3.0, 0) / 1.6)
        drone += _pan(np.sin(2 * np.pi * f * t) * env * 0.55, pos)
    motif = np.zeros((n, 2))
    for k, (note, pos) in enumerate(((74, -0.45), (78, -0.15), (81, 0.15), (88, 0.45))):
        b = np.zeros(n)
        _place(b, _bell(_midi(note), 2.2, 1.6, attack=0.03, bright=0.12) * (0.55 - 0.06 * k), 0.35 + 0.3 * k)
        motif += _pan(b, pos)
    chord = np.zeros((n, 2))
    for i, (note, pos) in enumerate(((50, -0.5), (57, 0.4), (61, -0.2), (64, 0.25), (66, -0.35), (69, 0.5))):
        f = _midi(note)
        start = 1.5 + 0.06 * i
        body = np.sin(2 * np.pi * f * t) + 0.45 * np.sin(2 * np.pi * f * 1.003 * t)
        env = np.clip((t - start) / 1.2, 0, 1) ** 1.6 * np.exp(-np.maximum(t - start - 1.2, 0) / 2.0)
        chord += _pan(body * env * (0.8 - 0.07 * i), pos)
    chord = _lowpass(chord, 2200)
    spark = np.zeros((n, 2))
    for k, (note, pos) in enumerate(((93, -0.6), (97, 0.2), (100, 0.6))):
        b = np.zeros(n)
        _place(b, _bell(_midi(note), 1.4, 1.1, attack=0.02, bright=0.06) * 0.12, 2.6 + 0.3 * k)
        spark += _pan(b, pos)
    mix = air[:, None] * np.array([[1.0, 1.0]]) + drone + motif + chord + spark
    return _finish(_reverb(mix, 0.5, 3.2, seed=33)[: n + RATE // 2], PEAK["intro"], 1.5)


# ---------------------------------------------------------------------------------------------- ambient loop
CHORDS = [  # (MIDI notes), a gentle cycle: Dmaj9 → Bm11 → Gmaj9 → A6sus2. Roots stay above ~90 Hz: no rumble on
    (50, 57, 61, 64, 66, 69),  # headphones, still audible on small speakers
    (47, 54, 57, 62, 64, 66),
    (43, 50, 54, 57, 62, 66),
    (45, 52, 54, 59, 64, 66),
]


def _snap(f: float, seconds: float = LOOP_S) -> float:
    """Round a frequency so it completes a whole number of cycles in the loop (inaudible change)."""
    return round(f * seconds) / seconds


def ambient(seconds: int = LOOP_S, seed: int = 21) -> np.ndarray:
    """Seamless loop: every partial and LFO completes whole cycles, chord crossfades wrap around, and the reverb is
    circular, so the end flows straight into the start."""
    n = seconds * RATE
    t = np.arange(n) / RATE
    seg = seconds / len(CHORDS)
    out = np.zeros((n, 2))
    pos = [-0.55, -0.25, 0.3, -0.05, 0.45, 0.15]
    for ci, chord in enumerate(CHORDS):
        # raised-cosine window centred on this chord's segment, overlapping its neighbours (circular)
        centre = (ci + 0.5) * seg
        d = (t - centre + seconds / 2) % seconds - seconds / 2
        win = np.where(np.abs(d) < seg, 0.5 + 0.5 * np.cos(np.pi * d / seg), 0.0)
        for vi, note in enumerate(chord):
            f = _midi(note)
            level = 0.55 if vi == 0 else 0.42 - 0.03 * vi
            for cents, amp in ((-4, 0.5), (3, 0.5)):
                fd = _snap(f * 2 ** (cents / 1200), seconds)
                lfo = 0.75 + 0.25 * np.sin(2 * np.pi * t / (seconds / (1 + (vi + ci) % 3)) + vi)
                out += _pan(np.sin(2 * np.pi * fd * t + vi) * amp * level * lfo * win, pos[vi])
    out = _lowpass(out, 1500, circular=True)
    # shimmer: a few very quiet high partials, slowly breathing
    shimmer = np.zeros((n, 2))
    for k, (note, p) in enumerate([(76, -0.7), (81, 0.6), (83, -0.2), (88, 0.3)]):
        f = _snap(_midi(note), seconds)
        breath = np.maximum(0, np.sin(2 * np.pi * t / (seconds / (k + 1)) + k * 1.7)) ** 3
        shimmer += _pan(np.sin(2 * np.pi * f * t) * breath * 0.05, p)
    # air: soft filtered noise, circular so it loops
    rng = np.random.default_rng(seed)
    noise = rng.standard_normal((n, 2))
    air = (_lowpass(noise, 600, circular=True) - _lowpass(noise, 120, circular=True)) * 0.6  # a band: no rumble
    air *= (0.8 + 0.2 * np.sin(2 * np.pi * t / seconds))[:, None]
    mix = out + shimmer + air * 0.25
    mix = _reverb(mix, 0.5, 4.0, seed=seed, circular=True)
    m = np.max(np.abs(mix)) or 1.0
    return (mix / m * AMBIENT_PEAK).astype(np.float32)


ONE_SHOTS = {"move": move, "select": select, "back": back, "notice": notice, "enter": enter, "intro": intro}


# ---------------------------------------------------------------------------------------------- cache
def ambient_cached(cache_dir) -> np.ndarray:
    """ambient(), kept on disk after the first build (~25 MB float32): synthesising it costs ~3 s of CPU and a brief
    ~700 MB of memory, so it's done once, not at every launch. Keyed by MUSIC_VERSION (raise it when the music
    changes), never by reading source files, which an installed app doesn't have. Any cache problem simply means
    building it fresh."""
    import hashlib
    from pathlib import Path

    key = hashlib.sha1(f"music-v{MUSIC_VERSION}/{RATE}/{LOOP_S}".encode()).hexdigest()[:12]
    path = Path(cache_dir) / f"ambient-{key}.npy"
    try:
        loop = np.load(path, allow_pickle=False)
        if loop.dtype == np.float32 and loop.shape == (LOOP_S * RATE, 2) and np.isfinite(loop).all():
            return loop
    except (OSError, ValueError):
        pass
    loop = ambient()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        for old in path.parent.glob("ambient-*.npy"):  # an older version of the music
            old.unlink(missing_ok=True)
        tmp = path.with_name(path.stem + ".tmp.npy")
        np.save(tmp, loop, allow_pickle=False)
        tmp.replace(path)
    except OSError:
        pass
    return loop
