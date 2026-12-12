"""HD haptics over Bluetooth (§49). Over USB the voice coils are channels 3–4 of the controller's audio device; over
Bluetooth there is no audio device, so the samples travel inside HID output report 0x32.

Format (verified against SAxense, chiaki-ng PR #924 dualsensebt.c, DS5Dongle audio.cpp; research 2026-12-12):

    0x32, 142 bytes:  [0x32][seq<<4] [0x91 0x04 0x66 buf buf counter] [0xD2 0x40] [128 bytes] [CRC32 LE]
      0x91 = config packet 0x11 (sized), 4 bytes: mask 0x66, buffer length ×2, block counter (+2 per report)
      0xD2 = haptics packet 0x12, sized + "double": two 64-byte blocks = 2 × 32 stereo frames
    samples: signed int8, interleaved L,R, 3000 Hz → one report = 64 frames = 21.333 ms
    CRC: zlib.crc32 over 0xA2 + report[:-4], little-endian in the last 4 bytes

Pacing: one report every 21.333 ms on an absolute schedule; a missed slot is skipped, never repaid (bursts upset the
firmware). Never send this over USB. While streaming, the regular state report must NOT set HAPTICS_SELECT (classic
rumble mode silences this path): our OutputState only sets it when classic rumble is in use.
"""

from __future__ import annotations

import sys
import threading
import time
import zlib

import numpy as np

REPORT_ID = 0x32
REPORT_SIZE = 142
RATE = 3000
FRAMES = 64  # stereo frames per report (two 32-frame blocks)
PERIOD = FRAMES / RATE  # 21.333 ms
BUF_LEN = 128  # the controller's playback buffer in frames (16–128); the largest rides out slow Bluetooth writes
LEAD = 2  # reports sent ahead of the clock
MAX_CATCHUP = 5  # a wake-up this many periods late is repaid; later than that is skipped
MAX_ERRORS = 5  # consecutive failed writes = the controller is gone: stop instead of hammering a dead handle
STALL_S = 0.5  # one write blocking this long = the link has jammed: stop (piling more on is what froze it, §50)
_SEED = zlib.crc32(b"\xa2")


def build_report(seq: int, counter: int, block: bytes) -> bytes:
    """block: 128 bytes, int8 L,R interleaved (64 frames)."""
    if len(block) != 128:
        raise ValueError("a haptics report carries exactly 64 stereo frames (128 bytes)")
    r = bytearray(REPORT_SIZE)
    r[0] = REPORT_ID
    r[1] = (seq & 0x0F) << 4
    r[2:8] = bytes((0x91, 0x04, 0x66, BUF_LEN, BUF_LEN, counter & 0xFF))
    r[8:10] = bytes((0xD2, 0x40))
    r[10:138] = block
    r[138:142] = zlib.crc32(bytes(r[:138]), _SEED).to_bytes(4, "little")
    return bytes(r)


def to_blocks(left: np.ndarray | None, right: np.ndarray | None, src_rate: int = 48000, gain: float = 1.0
              ) -> list[bytes]:
    """Float waveforms (−1..1) at src_rate → 128-byte int8 stereo blocks at 3 kHz. Low-passed before decimating
    (anything above 1.5 kHz would alias into a buzz)."""
    n = max(len(x) for x in (left, right) if x is not None) if (left is not None or right is not None) else 0
    chans = []
    for x in (left, right):
        y = np.zeros(n, np.float32) if x is None else np.pad(np.asarray(x, np.float32), (0, n - len(x)))
        if src_rate != RATE:
            k = max(1, int(src_rate // RATE))
            kernel = np.hanning(2 * k + 1)
            kernel /= kernel.sum()
            y = np.convolve(y, kernel, mode="same")[::k]
        chans.append(y)
    frames = len(chans[0])
    pad = (-frames) % FRAMES
    st = np.stack([np.pad(c, (0, pad)) for c in chans], axis=1)
    pcm = np.clip(np.round(st * gain * 127), -127, 127).astype(np.int8)
    raw = pcm.tobytes()
    return [raw[i:i + 128] for i in range(0, len(raw), 128)]


def _latency_critical(on: bool, token=None):
    """macOS: while streaming, tell the system this is latency-critical work, so it doesn't coalesce our timers or
    nap the process (a background process otherwise oversleeps by 10–100 ms and the haptics stutter). A no-op
    elsewhere or without pyobjc."""
    if sys.platform != "darwin":
        return None
    try:
        from Foundation import NSProcessInfo

        info = NSProcessInfo.processInfo()
        if on:
            # NSActivityUserInitiated (0x00FFFFFF) | NSActivityLatencyCritical (0xFF00000000)
            return info.beginActivityWithOptions_reason_(0x00FFFFFF | 0xFF00000000, "HD haptics streaming")
        if token is not None:
            info.endActivity_(token)
    except Exception:  # noqa: BLE001 - best effort
        return None
    return None


class BtHapticsPlayer:
    """Streams blocks to a controller on Bluetooth, paced on an absolute clock, on its own thread."""

    def __init__(self, write) -> None:
        self._write = write  # callable(bytes) -> int  (hid device.write)
        self._seq = 0
        self._counter = 0
        self._lock = threading.Lock()  # seq/counter/stats: a run that outlived stop() may still be finishing a write
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.stats = {"sent": 0, "late": 0, "skipped": 0, "errors": 0, "worst_ms": 0.0, "aborted": ""}

    def play(self, blocks: list[bytes], blocking: bool = False) -> None:
        self.stop()
        # every run gets its OWN stop flag: a previous run stuck in a slow write (stop() only waits 1 s) must not
        # be revived by clearing a shared flag, or two streams would interleave on the controller
        stop = self._stop = threading.Event()
        self.stats["aborted"] = ""
        self._thread = threading.Thread(target=self._run, args=(list(blocks), stop), daemon=True, name="bt-haptics")
        self._thread.start()
        if blocking:
            self._thread.join()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(1.0)
        self._thread = None

    @property
    def playing(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def _send(self, block: bytes) -> bool:
        """False when the write failed or took so long that the link has jammed."""
        with self._lock:
            report = build_report(self._seq, self._counter, block)
            self._seq = (self._seq + 1) & 0x0F
            self._counter = (self._counter + 2) & 0xFF
        t = time.perf_counter()
        ok = True
        try:
            self._write(report)
        except (OSError, ValueError):  # ValueError: hidapi handle already closed (unplugged)
            ok = False
        took = time.perf_counter() - t
        with self._lock:
            self.stats["errors" if not ok else "sent"] += 1
            self.stats["worst_ms"] = max(self.stats["worst_ms"], took * 1000)
        return ok and took < STALL_S

    def _run(self, blocks: list[bytes], stop: threading.Event) -> None:
        token = _latency_critical(True)
        try:
            self._stream(blocks, stop)
        finally:
            _latency_critical(False, token)

    def _stream(self, blocks: list[bytes], stop: threading.Event | None = None) -> None:
        """Absolute schedule with a small cushion: one report is sent ahead (the controller buffers ~48 frames), a
        late wake-up of up to MAX_CATCHUP periods is repaid at once (still within that buffer), and anything later
        is skipped rather than burst (the firmware dislikes bursts). A background process on macOS can oversleep
        by 10–100 ms (timer coalescing), which is what the cushion is for."""
        stop = stop if stop is not None else self._stop
        silence = bytes(128)
        queue = blocks + [silence] * 3  # end on silence: the coils stop cleanly
        start = time.perf_counter()
        i = 0
        failures = 0
        while i < len(queue) and not stop.is_set():
            now = time.perf_counter()
            due = int((now - start) / PERIOD) + 1 + LEAD  # reports that should be out by now (incl. the cushion)
            if i >= due:
                time.sleep(min(start + (i - LEAD) * PERIOD - now, 0.004) if i > LEAD else 0)
                continue
            behind = due - i - 1
            if behind > MAX_CATCHUP:
                skip = min(behind - MAX_CATCHUP, len(queue) - 1 - i)  # never past the trailing silence
                self.stats["skipped"] += skip
                i += skip
            elif behind > 0:
                self.stats["late"] += 1
            t = time.perf_counter()
            if self._send(queue[i]):
                failures = 0
            elif time.perf_counter() - t >= STALL_S:
                self.stats["aborted"] = "link stalled"
                return  # sending silence into a jammed link would only queue behind the jam
            else:
                failures += 1
                if failures >= MAX_ERRORS:
                    self.stats["aborted"] = "write errors"
                    return
            i += 1
        if stop.is_set():
            self._send(silence)
