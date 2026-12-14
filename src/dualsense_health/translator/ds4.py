"""DualSense → DualShock 4 (PS4 controller) report: the pure mapping, testable on any system (§98).

For games that know the PS4 controller but not the DualSense. ViGEmBus can present a virtual DualShock 4 (and an
Xbox 360 pad, xusb.py), nothing else: no PS3 and no PS5 controller exist in it.

The report is ViGEm's DS4_REPORT_EX (63 bytes, packed: nefarius/ViGEmClient include/ViGEm/Common.h), which is a
real DS4 USB input report without its report ID:

    0  LX  1  LY  2  RX  3  RY           sticks 0–255, centre 128, same direction as the DualSense (no flip)
    4  buttons low: D-pad (0–7, 8 = none: the same codes as the DualSense's hat) | □ 0x10 ✕ 0x20 ○ 0x40 △ 0x80
    5  buttons high: L1 0x01 R1 0x02 L2 0x04 R2 0x08 Share 0x10 Options 0x20 L3 0x40 R3 0x80
    6  special: PS 0x01, touchpad click 0x02, a 6-bit report counter above them
    7  L2  8  R2                         triggers 0–255
    9  timestamp (16 bits, 5.33 µs units)
    11 battery (unused by games we know; mirrored)
    12 gyro x, y, z  18 accel x, y, z  (signed 16 bits each, raw: same sensor scale as the DualSense)
    29 battery: level 0–10, 0x10 = on a cable
    32 touch packets (1)  33 packet counter
    34 finger 1: id (bit 7 set = not touching), x/y as 12 + 12 bits   38 finger 2 the same
The DualSense's touchpad is 1920 × 1080, the DS4's 1920 × 943: y is scaled. Create → Share. Mute → nothing.
"""

from __future__ import annotations

from ..protocol.constants import Hat

SIZE = 63
SQUARE, CROSS, CIRCLE, TRIANGLE = 0x10, 0x20, 0x40, 0x80  # byte 4
L1, R1, L2, R2, SHARE, OPTIONS, L3, R3 = 0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80  # byte 5
PS, TOUCHPAD = 0x01, 0x02  # byte 6
DPAD_NONE = 8
TOUCH_W, TOUCH_H = 1920, 943
DS_TOUCH_H = 1080
CABLE = 0x10

LOW = (("square", SQUARE), ("cross", CROSS), ("circle", CIRCLE), ("triangle", TRIANGLE))
HIGH = (("l1", L1), ("r1", R1), ("l2", L2), ("r2", R2), ("create", SHARE), ("options", OPTIONS), ("l3", L3),
        ("r3", R3))


def _byte(v) -> int:
    return max(0, min(255, int(v)))


def _s16(v) -> bytes:
    return max(-32768, min(32767, int(v))).to_bytes(2, "little", signed=True)


def _finger(p) -> bytes:
    """One touch point → 4 bytes: id (bit 7 set when the finger is up), then 12-bit x and 12-bit y."""
    if p is None or not p.active:
        return bytes((0x80, 0, 0, 0))
    x = max(0, min(TOUCH_W - 1, int(p.x)))
    y = max(0, min(TOUCH_H - 1, int(p.y) * TOUCH_H // DS_TOUCH_H))
    return bytes((int(p.touch_id) & 0x7F, x & 0xFF, ((x >> 8) & 0x0F) | ((y & 0x0F) << 4), (y >> 4) & 0xFF))


def neutral() -> bytes:
    """Nothing pressed, sticks centred, no finger on the touchpad (ViGEm's DS4_REPORT_INIT, plus fingers up)."""
    r = bytearray(SIZE)
    r[0:4] = b"\x80\x80\x80\x80"
    r[4] = DPAD_NONE
    r[32] = 1
    r[34] = r[38] = 0x80
    return bytes(r)


def from_state(s, counter: int = 0) -> bytes:
    """A ControllerState as the PS4 controller a game will see. `counter` is the report count (games use the
    6-bit counter and the touch packet counter to notice new reports)."""
    b = s.buttons
    r = bytearray(neutral())
    r[0], r[1], r[2], r[3] = _byte(s.left_x), _byte(s.left_y), _byte(s.right_x), _byte(s.right_y)
    hat = int(b.hat)
    low = hat if 0 <= hat <= 7 else DPAD_NONE
    for name, bit in LOW:
        if getattr(b, name, False):
            low |= bit
    high = 0
    for name, bit in HIGH:
        if getattr(b, name, False):
            high |= bit
    r[4], r[5] = low, high
    r[6] = (PS if b.ps else 0) | (TOUCHPAD if b.touchpad else 0) | ((counter & 0x3F) << 2)
    r[7], r[8] = _byte(s.l2), _byte(s.r2)
    r[9:11] = ((int(s.sensor_timestamp) // 16) & 0xFFFF).to_bytes(2, "little")  # 0.33 µs → 5.33 µs units
    level = max(0, min(10, int(s.battery_level)))
    plugged = str(getattr(s.transport, "name", s.transport)).upper() == "USB"
    r[11] = level
    gx, gy, gz = s.gyro_raw
    ax, ay, az = s.accel_raw
    r[12:24] = _s16(gx) + _s16(gy) + _s16(gz) + _s16(ax) + _s16(ay) + _s16(az)
    r[29] = level | (CABLE if plugged else 0)
    r[33] = counter & 0xFF
    t1, t2 = (tuple(s.touch) + (None, None))[:2]
    r[34:38] = _finger(t1)
    r[38:42] = _finger(t2)
    return bytes(r)


def rumble(large: int, small: int) -> tuple[int, int]:
    """A PS4 game's rumble (large / heavy, small / light, 0–255) → the DualSense's motors (rumble_left is the
    large one)."""
    return _byte(large), _byte(small)


def light(red: int, green: int, blue: int) -> tuple[int, int, int]:
    """The light-bar colour a PS4 game asks for."""
    return _byte(red), _byte(green), _byte(blue)


def unpack(r: bytes) -> dict:
    """The fields of a report, for tests and the live check (the reverse of from_state)."""

    def finger(o: int):
        if r[o] & 0x80:
            return None
        return r[o + 1] | (r[o + 2] & 0x0F) << 8, r[o + 2] >> 4 | r[o + 3] << 4

    s16 = [int.from_bytes(r[i:i + 2], "little", signed=True) for i in range(12, 24, 2)]
    return {"lx": r[0], "ly": r[1], "rx": r[2], "ry": r[3], "dpad": r[4] & 0x0F, "low": r[4] & 0xF0,
            "high": r[5], "special": r[6] & 0x03, "l2": r[7], "r2": r[8], "gyro": tuple(s16[:3]),
            "accel": tuple(s16[3:]), "battery": r[29], "touch": (finger(34), finger(38))}


__all__ = ["SIZE", "from_state", "light", "neutral", "rumble", "unpack"]

assert Hat.N == 0 and Hat.NW == 7 and Hat.RELEASED == DPAD_NONE  # the DualSense's hat codes are the DS4's
