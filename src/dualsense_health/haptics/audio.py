"""HD haptics through the DualSense's USB audio device (channels 3/4). USB only: over Bluetooth the OS shows no
audio device; that needs the reverse-engineered BT report 0x32 (PROJECT_NOTES §22, still to do)."""

from __future__ import annotations

import sys
import time
import weakref
from collections.abc import Callable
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
    failed with "Unanticipated host error" (the speaker → mic check, §78). Nothing happens on other systems."""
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


# ------------------------------------------------------------------------------------ the device list goes stale (§80)
# PortAudio lists the sound devices once. On Windows, every time the controller (re)connects over USB (a replug, or
# the restart behind Undo, Cancel and the save check) its sound devices disappear, come back 8–12 s later than the
# controller itself (owner's PC: HID back in 1.8 s) and are renumbered: the old list then opens nothing. So a USB
# connect marks the list stale, and the next pick re-reads it if the controller's sound no longer checks out.
# The re-read itself is platform-neutral. Switched on per system: macOS's PortAudio also enumerates once, so it may
# need it too; the Mac session flips it on after testing a replug there (§80).
REREAD_ON = frozenset({"win32"})
STARTING_S = 20.0  # after a connect, "still starting" for this long; then the missing audio is reported as missing
_stale_since: float | None = None
_hooks: list[tuple[weakref.WeakMethod, weakref.WeakMethod]] = []


def devices_changed(platform: str = sys.platform) -> None:
    """The controller (re)connected over USB: on a system in REREAD_ON, the next pick re-checks the device list."""
    global _stale_since
    if platform in REREAD_ON:
        _stale_since = time.monotonic()


def starting() -> bool:
    """True while the controller's sound may still be coming back after a (re)connect."""
    return _stale_since is not None and time.monotonic() - _stale_since < STARTING_S


def on_refresh(before: Callable[[], None], after: Callable[[], None]) -> None:
    """Re-reading the list closes every open stream: `before` lets an owner (the app's sound player) close its
    stream, `after` reopen it. Bound methods, held weakly: a closed window's player is simply skipped."""
    pair = (weakref.WeakMethod(before), weakref.WeakMethod(after))
    if pair not in _hooks:  # registering twice must not close-then-forget the stream
        _hooks.append(pair)


def _listed() -> bool:
    try:
        return any(is_dualsense(d["name"]) and d["max_output_channels"] >= 4 for d in sd.query_devices())
    except Exception:  # noqa: BLE001
        return False


def refresh_devices() -> bool:
    """Re-read PortAudio's device list now. True if the controller's sound is listed afterwards."""
    global _hooks
    if sd is None:
        return False
    _hooks = [h for h in _hooks if h[0]() is not None]
    for before, _after in _hooks:
        _call(before)
    try:
        sd.stop()
        sd._terminate()
    except Exception:  # noqa: BLE001
        pass
    try:
        sd._initialize()
    except Exception:  # noqa: BLE001 - no audio at all: every pick then says "not found"
        pass
    for _before, after in _hooks:
        _call(after)
    return _listed()


def _call(ref: weakref.WeakMethod) -> None:
    fn = ref()
    if fn is not None:
        try:
            fn()
        except Exception:  # noqa: BLE001 - one owner's trouble must not stop the refresh
            pass


def _fresh_list() -> None:
    """Before a pick: if the controller reconnected since the list was read and its sound doesn't check out, re-read."""
    global _stale_since
    if _stale_since is None or sd is None:
        return
    try:
        best = ranked_devices(sd.query_devices(), sd.query_hostapis(), "max_output_channels", 4)
        if best:
            sd.check_output_settings(device=best[0], channels=4, samplerate=SR)
            _stale_since = None  # the list is still good: nothing to do (and no pause in the app's music)
            return
    except Exception:  # noqa: BLE001 - stale (refused) or missing: re-read below
        pass
    if refresh_devices() or not starting():
        _stale_since = None  # back, or given up waiting: from now on "not found" means not found


def pick_device(key: str, minimum: int, channels: int, same_api_as_device: int | None = None) -> int | None:
    """The best controller device that really opens with `channels` at SR (WASAPI shared mode refuses another rate:
    then the next host API is tried). None when there's none."""
    if sd is None:
        return None
    _fresh_list()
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
