"""Build raw USB input reports from values: the inverse of input_report.parse_input_report.

Used by the simulator and by tests. Layout = PROJECT_NOTES §16.3 + §25.6 (USB byte = common offset + 1).
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

from .constants import INPUT_USB, INPUT_USB_SIZE, Hat

BUTTON_BITS = {
    "square": (7, 0x10), "cross": (7, 0x20), "circle": (7, 0x40), "triangle": (7, 0x80),
    "l1": (8, 0x01), "r1": (8, 0x02), "l2": (8, 0x04), "r2": (8, 0x08),
    "create": (8, 0x10), "options": (8, 0x20), "l3": (8, 0x40), "r3": (8, 0x80),
    "ps": (9, 0x01), "touchpad": (9, 0x02), "mute": (9, 0x04),
}
DPAD_TO_HAT = {
    frozenset(): Hat.RELEASED, frozenset({"up"}): Hat.N, frozenset({"up", "right"}): Hat.NE,
    frozenset({"right"}): Hat.E, frozenset({"down", "right"}): Hat.SE, frozenset({"down"}): Hat.S,
    frozenset({"down", "left"}): Hat.SW, frozenset({"left"}): Hat.W, frozenset({"up", "left"}): Hat.NW,
}


@dataclass(slots=True)
class RawInput:
    left: tuple[int, int] = (128, 128)
    right: tuple[int, int] = (128, 128)
    l2: int = 0
    r2: int = 0
    buttons: set[str] = field(default_factory=set)  # names from BUTTON_BITS and dpad_up/down/left/right
    gyro: tuple[int, int, int] = (0, 0, 0)
    accel: tuple[int, int, int] = (0, 8192, 0)  # raw counts; ~1 g on Y
    touches: list[tuple[int, int]] = field(default_factory=list)
    battery_level: int = 8
    charging: int = 1  # nibble
    headphones: bool = False
    mic_plugged: bool = False
    mic_muted: bool = False
    right_fb: tuple[int, int] = (9, 0)  # (stop, status)
    left_fb: tuple[int, int] = (9, 0)
    effects: tuple[int, int] = (0, 0)  # (right, left)


def encode_usb(v: RawInput, seq: int, timestamp: int = 0) -> bytes:
    r = bytearray(INPUT_USB_SIZE)
    r[0] = INPUT_USB
    c = 1  # common offset → USB index
    clamp = lambda x: max(0, min(255, int(x)))  # noqa: E731
    r[c + 0], r[c + 1] = clamp(v.left[0]), clamp(v.left[1])
    r[c + 2], r[c + 3] = clamp(v.right[0]), clamp(v.right[1])
    r[c + 4], r[c + 5] = clamp(v.l2), clamp(v.r2)
    r[c + 6] = seq & 0xFF
    dpad = frozenset(b.removeprefix("dpad_") for b in v.buttons if b.startswith("dpad_"))
    r[c + 7] = int(DPAD_TO_HAT.get(dpad, Hat.RELEASED))
    for name in v.buttons:
        if name in BUTTON_BITS:
            off, bit = BUTTON_BITS[name]
            r[c + off] |= bit
    struct.pack_into("<hhh", r, c + 15, *v.gyro)
    struct.pack_into("<hhh", r, c + 21, *v.accel)
    struct.pack_into("<I", r, c + 27, timestamp & 0xFFFFFFFF)
    for i in range(2):
        o = c + 32 + 4 * i
        if i < len(v.touches):
            x, y = v.touches[i]
            r[o] = i & 0x7F
            r[o + 1] = x & 0xFF
            r[o + 2] = ((x >> 8) & 0x0F) | ((y & 0x0F) << 4)
            r[o + 3] = (y >> 4) & 0xFF
        else:
            r[o] = 0x80
    r[c + 41] = (v.right_fb[0] & 0x0F) | ((v.right_fb[1] & 0x0F) << 4)
    r[c + 42] = (v.left_fb[0] & 0x0F) | ((v.left_fb[1] & 0x0F) << 4)
    r[c + 47] = (v.effects[0] & 0x0F) | ((v.effects[1] & 0x0F) << 4)
    r[c + 52] = (v.battery_level & 0x0F) | ((v.charging & 0x0F) << 4)
    r[c + 53] = (0x01 if v.headphones else 0) | (0x02 if v.mic_plugged else 0) | (0x04 if v.mic_muted else 0)
    return bytes(r)
