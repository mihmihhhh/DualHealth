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
import sys
import zlib
from pathlib import Path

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
OPUS_GET_BITRATE = 4003
OPUS_SET_VBR = 4006
OPUS_GET_VBR = 4007
OPUS_SET_COMPLEXITY = 4010
OPUS_GET_COMPLEXITY = 4011


NATIVE_DIR = Path(__file__).resolve().parent.parent / "native"  # libraries shipped with the app (libopus on Windows)
WINDOWS_OPUS = ("libopus-0.dll", "opus.dll")  # the shipped MSYS2 build first (§74), then the official-build name


def _opus_candidates(platform: str = sys.platform) -> list[str]:
    """Where libopus may be, first match wins. Windows has no system copy, so the app ships libopus-0.dll in
    `native/` (or beside a frozen .exe). Full paths only: since Python 3.8 a bare DLL name never searches PATH."""
    names = {"win32": list(WINDOWS_OPUS), "darwin": ["libopus.dylib", "libopus.0.dylib"]}.get(
        platform, ["libopus.so.0", "libopus.so"])
    dirs = [NATIVE_DIR]
    if getattr(sys, "frozen", False):
        dirs.append(Path(sys.executable).resolve().parent)
    found = [str(d / n) for d in dirs for n in names if (d / n).is_file()]
    if platform == "darwin":
        found += ["/opt/homebrew/lib/libopus.dylib", "/usr/local/lib/libopus.dylib"]
    system = ctypes.util.find_library("opus")  # on Windows this searches PATH and returns a full path
    if system:
        found.append(system)
    if platform not in ("win32", "darwin"):
        found += ["libopus.so.0"]
    return found


def _libopus():
    for name in _opus_candidates():
        try:
            return ctypes.CDLL(name)
        except OSError:
            continue
    return None


def opus_missing_text(platform: str = sys.platform) -> str:
    if platform == "win32":
        return f"libopus isn't available ({WINDOWS_OPUS[0]} belongs in the app's native folder)"
    if platform == "darwin":
        return "libopus isn't installed (macOS: brew install opus)"
    return "libopus isn't installed (install your system's libopus package)"


class OpusEncoder:
    def __init__(self, frame: int = FRAME, frame_bytes: int = OPUS_BYTES) -> None:
        self.frame, self.frame_bytes = frame, frame_bytes
        lib = _libopus()
        if lib is None:
            raise RuntimeError(opus_missing_text())
        self._lib = lib
        lib.opus_encoder_create.restype = ctypes.c_void_p
        lib.opus_encoder_create.argtypes = [ctypes.c_int32, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_int)]
        lib.opus_encode.restype = ctypes.c_int32
        lib.opus_encode.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_int16), ctypes.c_int,
                                    ctypes.c_char_p, ctypes.c_int32]
        lib.opus_encoder_destroy.argtypes = [ctypes.c_void_p]
        # opus_encoder_ctl is VARIADIC. On Apple Silicon variadic arguments go on the stack, and ctypes only passes
        # them that way when the fixed arguments are declared; without this every setting was silently ignored
        # (found 2026-12-12: VBR stayed on, complexity 9, bitrate "max").
        lib.opus_encoder_ctl.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.opus_encoder_ctl.restype = ctypes.c_int
        lib.opus_packet_pad.argtypes = [ctypes.c_char_p, ctypes.c_int32, ctypes.c_int32]
        lib.opus_packet_pad.restype = ctypes.c_int
        err = ctypes.c_int()
        self._enc = lib.opus_encoder_create(RATE, 2, OPUS_APPLICATION_RESTRICTED_LOWDELAY, ctypes.byref(err))
        if not self._enc or err.value != 0:
            raise RuntimeError(f"opus_encoder_create failed ({err.value})")
        bitrate = frame_bytes * 8 * RATE // frame  # constant bitrate that makes every frame exactly frame_bytes
        self.settings = {}
        for set_req, get_req, value in ((OPUS_SET_VBR, OPUS_GET_VBR, 0), (OPUS_SET_BITRATE, OPUS_GET_BITRATE, bitrate),
                                        (OPUS_SET_COMPLEXITY, OPUS_GET_COMPLEXITY, 0)):
            self._ctl(set_req, ctypes.c_int(value))
            got = ctypes.c_int(-1)
            self._ctl(get_req, ctypes.byref(got))
            self.settings[set_req] = got.value
        if self.settings[OPUS_SET_VBR] != 0:
            self.close()
            raise RuntimeError("libopus ignored the constant-bitrate setting")

    def _ctl(self, request: int, arg) -> int:
        return self._lib.opus_encoder_ctl(ctypes.c_void_p(self._enc), request, arg)

    def encode(self, pcm: np.ndarray) -> bytes:
        """pcm: (frame, 2) int16 → exactly frame_bytes. A shorter packet is padded the Opus way (opus_packet_pad):
        zero bytes tacked on would be decoded as part of the packet and crackle."""
        if self._enc is None:
            raise RuntimeError("encoder is closed")
        pcm = np.ascontiguousarray(pcm, dtype=np.int16)
        if pcm.shape != (self.frame, 2):  # libopus reads frame×2 samples whatever we hand it
            raise ValueError(f"expected ({self.frame}, 2) samples, got {pcm.shape}")
        out = ctypes.create_string_buffer(self.frame_bytes)
        n = self._lib.opus_encode(ctypes.c_void_p(self._enc), pcm.ctypes.data_as(ctypes.POINTER(ctypes.c_int16)),
                                  self.frame, out, self.frame_bytes)
        if n < 0:
            raise RuntimeError(f"opus_encode failed ({n})")
        if n < self.frame_bytes and self._lib.opus_packet_pad(out, n, self.frame_bytes) != 0:
            raise RuntimeError("opus_packet_pad failed")
        return out.raw[:self.frame_bytes]

    def close(self) -> None:
        if getattr(self, "_enc", None):
            self._lib.opus_encoder_destroy(ctypes.c_void_p(self._enc))
            self._enc = None

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:  # noqa: BLE001 - interpreter shutdown
            pass


def build_report(seq: int, counter: int, frames: tuple[bytes, bytes], volume: int = 0x64,
                 haptics: bytes = bytes(128)) -> bytes:
    # a wrong length would silently resize the report (bytearray slice assignment) and move the CRC
    if len(haptics) != 128 or any(len(f) != OPUS_BYTES for f in frames) or len(frames) != 2:
        raise ValueError("report 0x39 carries 128 haptics bytes and two 200-byte Opus frames")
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
    if len(frames) not in (1, 2) or len({len(f) for f in frames}) != 1 or not 0 < len(frames[0]) < 256:
        raise ValueError("one or two Opus frames of the same size (1–255 bytes)")
    r[10] = 0xD3 if len(frames) == 2 else 0x93
    r[11] = len(frames[0])
    body = b"".join(frames)
    if 12 + len(body) > size - 4:
        raise ValueError("frames don't fit this report")
    r[12:12 + len(body)] = body
    r[-4:] = zlib.crc32(bytes(r[:-4]), _SEED).to_bytes(4, "little")
    return bytes(r)
