"""HD haptic waveforms (mono, float32, −1..1). The actuators are voice coils: they reproduce audio-band signals,
so texture = waveform. Usable band roughly 20–1000 Hz (PROJECT_NOTES §16.5)."""

from __future__ import annotations

import numpy as np

from ..i18n import mark

SR = 48000


def _t(seconds: float) -> np.ndarray:
    return np.arange(int(SR * seconds)) / SR


def _envelope(n: int, attack: float = 0.01, release: float = 0.05) -> np.ndarray:
    env = np.ones(n, dtype=np.float32)
    a, r = int(SR * attack), int(SR * release)
    if a:
        env[:a] = np.linspace(0, 1, a)
    if r:
        env[-r:] = np.linspace(1, 0, r)
    return env


def tone(freq: float = 150, seconds: float = 0.6, amp: float = 0.9) -> np.ndarray:
    t = _t(seconds)
    return (amp * np.sin(2 * np.pi * freq * t) * _envelope(len(t))).astype(np.float32)


def sweep(f0: float = 20, f1: float = 800, seconds: float = 3.0, amp: float = 0.9) -> np.ndarray:
    """Logarithmic sweep: the felt strength changes with frequency (the actuators' resonance shows up)."""
    t = _t(seconds)
    k = np.log(f1 / f0) / seconds
    phase = 2 * np.pi * f0 * (np.exp(k * t) - 1) / k
    return (amp * np.sin(phase) * _envelope(len(t), 0.05, 0.1)).astype(np.float32)


def clicks(count: int = 6, gap: float = 0.18, amp: float = 1.0) -> np.ndarray:
    """Sharp, short ticks (like a mechanical click)."""
    out = np.zeros(int(SR * gap * count), dtype=np.float32)
    click = (amp * np.sin(2 * np.pi * 220 * _t(0.012)) * np.hanning(int(SR * 0.012))).astype(np.float32)
    for i in range(count):
        s = int(SR * gap * i)
        out[s:s + len(click)] += click
    return out


def heartbeat(beats: int = 3, bpm: float = 70, amp: float = 1.0) -> np.ndarray:
    period = 60 / bpm
    out = np.zeros(int(SR * period * beats), dtype=np.float32)
    thump = (np.sin(2 * np.pi * 55 * _t(0.09)) * np.hanning(int(SR * 0.09))).astype(np.float32)
    for b in range(beats):
        for offset, gain in ((0.0, amp), (0.22, amp * 0.6)):
            s = int(SR * (b * period + offset))
            out[s:s + len(thump)] += gain * thump
    return out


def rain(seconds: float = 3.0, density: float = 25, amp: float = 0.8, seed: int = 3) -> np.ndarray:
    """Random tiny droplets: a texture, not a buzz."""
    rng = np.random.default_rng(seed)
    out = np.zeros(int(SR * seconds), dtype=np.float32)
    drop = (np.sin(2 * np.pi * 320 * _t(0.006)) * np.hanning(int(SR * 0.006))).astype(np.float32)
    for when in rng.uniform(0, seconds - 0.01, int(seconds * density)):
        s = int(SR * when)
        out[s:s + len(drop)] += amp * rng.uniform(0.3, 1.0) * drop
    return np.clip(out, -1, 1)


def stereo4(left: np.ndarray | None, right: np.ndarray | None) -> np.ndarray:
    """Place waveforms on the DualSense's 4-channel USB audio device: ch1/2 speaker, ch3 = left, ch4 = right."""
    n = max(len(x) for x in (left, right) if x is not None)
    buf = np.zeros((n, 4), dtype=np.float32)
    if left is not None:
        buf[: len(left), 2] = left
    if right is not None:
        buf[: len(right), 3] = right
    return buf


PATTERNS = {  # the English name is the id; the UI shows tr(name)
    mark("Pulse"): lambda: tone(150, 0.6),
    mark("Sweep"): lambda: sweep(),
    mark("Clicks"): lambda: clicks(),
    mark("Heartbeat"): lambda: heartbeat(),
    mark("Rain"): lambda: rain(),
}
