"""HD haptics through the DualSense's USB audio device (channels 3/4). USB only: over Bluetooth the OS shows no
audio device; that needs the reverse-engineered BT report 0x32 (PROJECT_NOTES §22, still to do)."""

from __future__ import annotations

import numpy as np

from .waveforms import SR, stereo4

try:  # optional at import time: the app still runs without an audio backend
    import sounddevice as sd
except (ImportError, OSError):  # pragma: no cover
    sd = None


def find_device() -> int | None:
    if sd is None:
        return None
    try:
        for i, d in enumerate(sd.query_devices()):
            name = d["name"]
            if d["max_output_channels"] >= 4 and ("DualSense" in name or "Wireless Controller" in name):
                return i
    except Exception:  # noqa: BLE001 - audio backends raise many kinds of errors
        return None
    return None


def available() -> bool:
    return find_device() is not None


def play(left: np.ndarray | None, right: np.ndarray | None, blocking: bool = False, gain: float = 1.0) -> bool:
    dev = find_device()
    if dev is None:
        return False
    buf = stereo4(left, right) * float(gain)
    sd.play(buf, SR, device=dev, blocking=blocking)
    return True


def stop() -> None:
    if sd is not None:
        sd.stop()
