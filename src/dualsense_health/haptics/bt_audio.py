"""Speaker audio over Bluetooth (§50, experimental). Over Bluetooth there's no audio device: sound travels as Opus
frames inside HID output report 0x39 (547 bytes), next to a haptics block.

Layout (DS5Dongle audio.cpp; research 2026-12-12):
    [0x39][seq<<4] [0x91 0x06 0x7E vol vol vol buf counter] [0xD2 0x40 <128 B haptics>] [0xD3 0xC8 <2 × 200 B Opus>]
    [pad][CRC32 LE]   (CRC: crc32 over 0xA2 + report[:-4])
Opus: 48 kHz stereo, 10 ms frames (480 samples), constant bitrate so every frame is exactly 200 bytes (160 kbit/s),
restricted low-delay (CELT) mode. One report = two frames = 20 ms of sound. The speaker must be routed and given a
volume in the regular state report (OutputState audio_path / speaker_volume / speaker_preamp) first.

libopus is loaded with ctypes (Homebrew's on macOS; to be bundled for Windows).
"""

from __future__ import annotations

import ctypes
import ctypes.util
import zlib

import numpy as np

REPORT_ID = 0x39
REPORT_SIZE = 547
RATE = 48000
FRAME = 480  # 10 ms
OPUS_BYTES = 200
PERIOD = 2 * FRAME / RATE  # 20 ms of sound per report
_SEED = zlib.crc32(b"\xa2")

OPUS_APPLICATION_RESTRICTED_LOWDELAY = 2051
OPUS_SET_BITRATE = 4002
OPUS_SET_VBR = 4006
OPUS_SET_COMPLEXITY = 4010


def _libopus():
    for name in ("/opt/homebrew/lib/libopus.dylib", "/usr/local/lib/libopus.dylib", ctypes.util.find_library("opus"),
                 "libopus.so.0", "opus.dll"):
        if not name:
            continue
        try:
            return ctypes.CDLL(name)
        except OSError:
            continue
    return None


class OpusEncoder:
    def __init__(self, frame: int = FRAME, frame_bytes: int = OPUS_BYTES) -> None:
        self.frame, self.frame_bytes = frame, frame_bytes
        lib = _libopus()
        if lib is None:
            raise RuntimeError("libopus isn't installed (macOS: brew install opus)")
        self._lib = lib
        lib.opus_encoder_create.restype = ctypes.c_void_p
        lib.opus_encoder_create.argtypes = [ctypes.c_int32, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_int)]
        lib.opus_encode.restype = ctypes.c_int32
        lib.opus_encode.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_int16), ctypes.c_int,
                                    ctypes.c_char_p, ctypes.c_int32]
        lib.opus_encoder_destroy.argtypes = [ctypes.c_void_p]
        err = ctypes.c_int()
        self._enc = lib.opus_encoder_create(RATE, 2, OPUS_APPLICATION_RESTRICTED_LOWDELAY, ctypes.byref(err))
        if not self._enc or err.value != 0:
            raise RuntimeError(f"opus_encoder_create failed ({err.value})")
        ctl = lib.opus_encoder_ctl
        ctl(ctypes.c_void_p(self._enc), ctypes.c_int(OPUS_SET_VBR), ctypes.c_int(0))
        bitrate = frame_bytes * 8 * RATE // frame  # constant bitrate that makes every frame exactly frame_bytes
        ctl(ctypes.c_void_p(self._enc), ctypes.c_int(OPUS_SET_BITRATE), ctypes.c_int(bitrate))
        ctl(ctypes.c_void_p(self._enc), ctypes.c_int(OPUS_SET_COMPLEXITY), ctypes.c_int(0))

    def encode(self, pcm: np.ndarray) -> bytes:
        """pcm: (frame, 2) int16 → exactly frame_bytes (padded if the encoder ever returns less)."""
        pcm = np.ascontiguousarray(pcm, dtype=np.int16)
        out = ctypes.create_string_buffer(self.frame_bytes)
        n = self._lib.opus_encode(ctypes.c_void_p(self._enc), pcm.ctypes.data_as(ctypes.POINTER(ctypes.c_int16)),
                                  self.frame, out, self.frame_bytes)
        if n < 0:
            raise RuntimeError(f"opus_encode failed ({n})")
        return out.raw[:n].ljust(self.frame_bytes, b"\0")

    def close(self) -> None:
        if self._enc:
            self._lib.opus_encoder_destroy(ctypes.c_void_p(self._enc))
            self._enc = None


def build_report(seq: int, counter: int, frames: tuple[bytes, bytes], volume: int = 0x64,
                 haptics: bytes = bytes(128)) -> bytes:
    r = bytearray(REPORT_SIZE)
    r[0] = REPORT_ID
    r[1] = (seq & 0x0F) << 4
    r[2:10] = bytes((0x91, 0x06, 0x7E, volume, volume, volume, 48, counter & 0xFF))
    r[10:12] = bytes((0xD2, 0x40))
    r[12:140] = haptics
    r[140:142] = bytes((0xD3, OPUS_BYTES))
    r[142:342] = frames[0]
    r[342:542] = frames[1]
    r[-4:] = zlib.crc32(bytes(r[:-4]), _SEED).to_bytes(4, "little")
    return bytes(r)


def to_frames(stereo_float: np.ndarray, enc: OpusEncoder) -> list[bytes]:
    """(n, 2) float −1..1 at 48 kHz → 200-byte Opus frames, 10 ms each."""
    pcm = np.clip(np.round(stereo_float * 32767), -32768, 32767).astype(np.int16)
    pad = (-len(pcm)) % (2 * enc.frame)
    pcm = np.pad(pcm, ((0, pad), (0, 0)))
    return [enc.encode(pcm[i:i + enc.frame]) for i in range(0, len(pcm), enc.frame)]


def build_compact(report_id: int, size: int, seq: int, counter: int, frames: list[bytes], volume: int = 0x64) -> bytes:
    """Speaker-only report, no haptics block: [id][seq<<4][0x91 0x06 0x7E vol×3 buf counter][hdr len frames…][CRC].
    hdr 0x93 = one frame, 0xD3 = two frames ("double", len = one frame's size). Made for slow Bluetooth links
    (§50): longer Opus frames (20–40 ms) at a lower bitrate, so fewer and smaller reports carry the same time."""
    r = bytearray(size)
    r[0] = report_id
    r[1] = (seq & 0x0F) << 4
    r[2:10] = bytes((0x91, 0x06, 0x7E, volume, volume, volume, 48, counter & 0xFF))
    r[10] = 0xD3 if len(frames) == 2 else 0x93
    r[11] = len(frames[0])
    body = b"".join(frames)
    if 12 + len(body) > size - 4:
        raise ValueError("frames don't fit this report")
    r[12:12 + len(body)] = body
    r[-4:] = zlib.crc32(bytes(r[:-4]), _SEED).to_bytes(4, "little")
    return bytes(r)
