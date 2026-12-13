"""HD haptics through the DualSense's USB audio device (channels 3/4). USB only: over Bluetooth the OS shows no
audio device; that needs the reverse-engineered BT report 0x32 (PROJECT_NOTES §22, still to do)."""

from __future__ import annotations

import sys
from contextlib import contextmanager

import numpy as np

from .waveforms import SR, stereo4

try:  # optional at import time: the app still runs without an audio backend
    import sounddevice as sd
except (ImportError, OSError):  # pragma: no cover
    sd = None


COINIT_APARTMENTTHREADED = 0x2


@contextmanager
def audio_thread(platform: str = sys.platform, ole32=None):
    """Wrap the body of any thread of ours that opens or starts an audio stream. On Windows a WASAPI stream only
    starts on a thread with COM set up: PortAudio sets up its own threads but not ours, so starting one from a worker
    failed with "Unanticipated host error" (the speaker → mic check, §73). Nothing happens on other systems."""
    if platform != "win32":
        yield
        return
    hr = -1
    try:
        if ole32 is None:
            import ctypes

            ole32 = ctypes.windll.ole32
        hr = ole32.CoInitializeEx(None, COINIT_APARTMENTTHREADED)
    except (OSError, AttributeError):
        pass  # no COM: the stream fails as before and says so
    try:
        yield
    finally:
        if hr in (0, 1):  # S_OK or S_FALSE each need their CoUninitialize; a failure (mode already set) does not
            ole32.CoUninitialize()


# Windows lists the controller once per host API (§70). WASAPI first: 48 kHz like the controller, and full names (MME
# cuts them to 31 characters, so "Microphone (DualSense…" can lose the word). macOS has one host API: order unchanged.
HOSTAPI_ORDER = ("Windows WASAPI", "Windows DirectSound", "MME", "Windows WDM-KS")


def is_dualsense(name: str) -> bool:
    return "DualSense" in name or "Wireless Controller" in name


def hostapi_name(device: dict, hostapis) -> str:
    try:
        return hostapis[device["hostapi"]]["name"]
    except (KeyError, IndexError, TypeError):
        return ""


def ranked_devices(devices, hostapis, key: str, minimum: int, same_api_as: str = "") -> list[int]:
    """The controller's devices with at least `minimum` of `key` (max_output_channels / max_input_channels), best
    first. `same_api_as` puts that host API first: a play-and-record stream needs both ends on one host API."""
    def rank(i: int) -> tuple[int, int]:
        api = hostapi_name(devices[i], hostapis)
        order = HOSTAPI_ORDER.index(api) if api in HOSTAPI_ORDER else len(HOSTAPI_ORDER)
        return (0 if same_api_as and api == same_api_as else 1, order)

    found = [i for i, d in enumerate(devices) if is_dualsense(d["name"]) and d[key] >= minimum]
    return sorted(found, key=rank)  # stable: equal ranks keep the system's order


def pick_device(key: str, minimum: int, channels: int, same_api_as_device: int | None = None) -> int | None:
    """The best controller device that really opens with `channels` at SR (WASAPI shared mode refuses another rate:
    then the next host API is tried). None when there's none."""
    if sd is None:
        return None
    try:
        devices, hostapis = sd.query_devices(), sd.query_hostapis()
        same = hostapi_name(devices[same_api_as_device], hostapis) if same_api_as_device is not None else ""
        found = ranked_devices(devices, hostapis, key, minimum, same)
    except Exception:  # noqa: BLE001 - audio backends raise many kinds of errors
        return None
    if sys.platform != "win32":  # one host API (Core Audio): the first match, exactly as before
        return found[0] if found else None
    check = sd.check_output_settings if key == "max_output_channels" else sd.check_input_settings
    for i in found:
        try:
            check(device=i, channels=min(channels, devices[i][key]), samplerate=SR)
            return i
        except Exception:  # noqa: BLE001 - this one won't open at SR: try the next
            continue
    return found[0] if found else None


def find_device() -> int | None:
    return pick_device("max_output_channels", 4, 4)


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
