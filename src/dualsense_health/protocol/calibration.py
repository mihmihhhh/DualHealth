"""On-controller stick calibration (feature reports 0x80-0x83).

Ported from dualshock-tools (MIT, (c) 2024 the_al), js/controllers/ds5-controller.js. Protocol:
  0x82 [1,1,1] begin centre calibration      → 0x83 reads 83 01 01 01
  0x82 [3,1,1] take a centre sample           → 0x83 reads 83 01 01 01
  0x82 [2,1,1] finish + store centre          → 0x83 reads 83 01 01 02
  0x82 [1,1,2] begin range calibration        → 0x83 reads 83 01 02 01
  0x82 [2,1,2] finish + store range           → 0x83 reads 83 01 02 02
A stored calibration is TEMPORARY (lost at power-off/unplug) until it is made permanent:
  0x80 [3,2,101,50,64,12] NVS unlock, then 0x80 [3,1] NVS lock  (= "save changes permanently").
  0x80 [3,3] then read 0x81: bytes 1-4 big-endian 03030201 = locked (normal), 03030200 = unlocked,
  15010100 = changes pending reboot.
  0x80 [1,1] reboots the controller (drops any temporary calibration).
Feature payload sizes from the DualSense report descriptor (verified 2026-12-11): 0x80/0x81/0x83 = 63, 0x82 = 9.
"""

from __future__ import annotations

from enum import Enum

REPORT_CMD = 0x80
REPORT_CMD_REPLY = 0x81
REPORT_CALIB = 0x82
REPORT_CALIB_REPLY = 0x83
SIZES = {REPORT_CMD: 63, REPORT_CMD_REPLY: 63, REPORT_CALIB: 9, REPORT_CALIB_REPLY: 63}

CENTER_BEGIN = (1, 1, 1)
CENTER_SAMPLE = (3, 1, 1)
CENTER_END = (2, 1, 1)
RANGE_BEGIN = (1, 1, 2)
RANGE_END = (2, 1, 2)

EXPECTED_ACK = {
    CENTER_BEGIN: bytes([0x83, 1, 1, 1]),
    CENTER_SAMPLE: bytes([0x83, 1, 1, 1]),
    CENTER_END: bytes([0x83, 1, 1, 2]),
    RANGE_BEGIN: bytes([0x83, 1, 2, 1]),
    RANGE_END: bytes([0x83, 1, 2, 2]),
}

NVS_QUERY = (3, 3)
NVS_UNLOCK = (3, 2, 101, 50, 64, 12)
NVS_LOCK = (3, 1)
REBOOT = (1, 1)

# Guided centre calibration: release both sticks from each corner before a sample, so the firmware averages
# the spring's return points (fixes the "rests at a different spot depending on last direction" effect).
CENTER_STEPS = ("top-left", "top-right", "bottom-left", "bottom-right")


# Direct calibration values ("finetune", dualshock-tools js/controllers/ds5-controller.js + modals/finetune-modal.js):
#   read : 0x80 [12, 2] → wait ~100 ms → 0x81 = [0x81, 12, 2|4, 2, then 12 × uint16 LE]
#   write: 0x80 [12, 1, then 12 × uint16 LE]  (in memory = temporary until the NVS save)
# Value order below; L*/R* = range end-points per direction, LX..RY = centres. Values are 16-bit.
FINETUNE_READ = (12, 2)
FINETUNE_WRITE_PREFIX = (12, 1)
FINETUNE_FIELDS = ("LL", "LT", "RL", "RT", "LR", "LB", "RR", "RB", "LX", "LY", "RX", "RY")


def parse_finetune(reply: bytes) -> dict[str, int] | None:
    r = bytes(reply)
    if len(r) < 28 or r[0] != 0x81 or r[1] != 12 or r[2] not in (2, 4) or r[3] != 2:
        return None
    return {name: int.from_bytes(r[4 + 2 * i: 6 + 2 * i], "little") for i, name in enumerate(FINETUNE_FIELDS)}


def finetune_payload(values: dict[str, int]) -> tuple[int, ...]:
    out = list(FINETUNE_WRITE_PREFIX)
    for name in FINETUNE_FIELDS:
        v = int(values[name])
        if not 0 <= v <= 0xFFFF:
            raise ValueError(f"{name} out of range: {v}")
        out += [v & 0xFF, v >> 8]
    return tuple(out)


class NvsStatus(Enum):
    LOCKED = "locked"  # normal: calibration changes are temporary
    UNLOCKED = "unlocked"
    PENDING_REBOOT = "pending_reboot"
    UNKNOWN = "unknown"


def payload(report_id: int, data: tuple[int, ...]) -> bytes:
    """Full hidapi feature buffer: report id + data zero-padded to the descriptor size."""
    size = SIZES[report_id]
    if len(data) > size:
        raise ValueError("payload too long")
    return bytes([report_id, *data]) + bytes(size - len(data))


def ack_ok(command: tuple[int, ...], reply: bytes) -> bool:
    return bytes(reply[:4]) == EXPECTED_ACK[command]


def parse_nvs(reply: bytes) -> NvsStatus:
    code = int.from_bytes(bytes(reply[1:5]), "big")
    return {0x03030201: NvsStatus.LOCKED, 0x03030200: NvsStatus.UNLOCKED,
            0x15010100: NvsStatus.PENDING_REBOOT}.get(code, NvsStatus.UNKNOWN)
