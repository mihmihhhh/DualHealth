"""CRC32 used by DualSense Bluetooth reports: zlib CRC32 over (seed byte + report bytes)."""

import struct
import zlib


def report_crc(seed: int, data: bytes) -> int:
    return zlib.crc32(bytes([seed]) + data) & 0xFFFFFFFF


def check_crc(seed: int, report: bytes) -> bool:
    """True if the last 4 bytes (LE) are the CRC of seed + report[:-4]."""
    if len(report) < 5:
        return False
    (stored,) = struct.unpack_from("<I", report, len(report) - 4)
    return report_crc(seed, report[:-4]) == stored


def append_crc(seed: int, report_without_crc: bytes) -> bytes:
    return report_without_crc + struct.pack("<I", report_crc(seed, report_without_crc))
