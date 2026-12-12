"""Render every interface sound, the ambient loop and a short "using the app" demo to WAV files for listening.

Usage: uv run python tools/render_sounds.py [out_dir]
"""

from __future__ import annotations

import sys
import wave
from pathlib import Path

import numpy as np

from dualsense_health.sound import synth


def write_wav(path: Path, x: np.ndarray) -> None:
    pcm = (np.clip(x, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(synth.RATE)
        w.writeframes(pcm.tobytes())


def demo(loop: np.ndarray, shots: dict[str, np.ndarray]) -> np.ndarray:
    """~30 s: the app opens, the music fades in, a few section moves and clicks, a health note, a dismiss."""
    n = 30 * synth.RATE
    out = np.zeros((n, 2), dtype=np.float32)
    fade = np.clip((np.arange(n) / synth.RATE - 1.5) / 8.0, 0, 1)[:, None]  # music arrives slowly under the intro
    out += np.resize(loop, (n, 2)) * fade

    def at(name: str, s: float) -> None:
        x = shots[name]
        i = round(s * synth.RATE)
        k = min(len(x), n - i)
        out[i : i + k] += x[:k]

    at("enter", 0.2)
    for s in (7.0, 7.6, 8.1, 8.5):
        at("move", s)
    at("select", 10.0)
    for s in (13.0, 13.4):
        at("move", s)
    at("notice", 17.0)
    at("select", 20.5)
    at("back", 24.0)
    tail = np.clip((30 - np.arange(n) / synth.RATE) / 3.0, 0, 1)[:, None]
    return np.clip(out * tail, -1, 1)


def main() -> None:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "<local media folder>/dsh-sounds").expanduser()
    out.mkdir(parents=True, exist_ok=True)
    shots = {name: fn() for name, fn in synth.ONE_SHOTS.items()}
    for name, x in shots.items():
        write_wav(out / f"ui_{name}.wav", x)
    loop = synth.ambient()
    write_wav(out / "ambient_loop_64s.wav", loop)
    write_wav(out / "demo_using_the_app_30s.wav", demo(loop, shots))
    print("saved to", out)


if __name__ == "__main__":
    main()
