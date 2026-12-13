"""Protocol constants. Source of truth: Sony's Linux driver hid-playstation.c (see PROJECT_NOTES §16)."""

from enum import IntEnum

SONY_VID = 0x054C
PID_DUALSENSE = 0x0CE6
PID_DUALSENSE_EDGE = 0x0DF2
SUPPORTED_PIDS = {PID_DUALSENSE: "DualSense", PID_DUALSENSE_EDGE: "DualSense Edge"}
# Older PlayStation controllers we recognise but don't support yet (PROJECT_NOTES §46): the app says so instead of
# looking for a controller forever. (family, name)
OTHER_SONY_PADS = {
    0x05C4: ("PS4", "DualShock 4"),
    0x09CC: ("PS4", "DualShock 4"),  # second generation (light bar in the touchpad)
    0x0BA0: ("PS4", "DualShock 4 wireless adapter"),
    0x0268: ("PS3", "DualShock 3"),  # also the Sixaxis
}

# Report IDs
INPUT_USB = 0x01
INPUT_BT_FULL = 0x31
OUTPUT_USB = 0x02
OUTPUT_BT = 0x31
FEATURE_CALIBRATION = 0x05
FEATURE_PAIRING = 0x09
FEATURE_FIRMWARE = 0x20

# Report sizes (including the report ID byte)
INPUT_USB_SIZE = 64
INPUT_BT_SIZE = 78
INPUT_BT_SIMPLE_SIZE = 10
FEATURE_CALIBRATION_SIZE = 41
FEATURE_PAIRING_SIZE = 20
FEATURE_FIRMWARE_SIZE = 64

# CRC32 seeds prepended to Bluetooth reports
CRC_SEED_INPUT = 0xA1
CRC_SEED_OUTPUT = 0xA2
CRC_SEED_FEATURE = 0xA3
CRC_SEED_SET_FEATURE = 0x53  # Bluetooth feature reports sent TO the controller

# Where the common input struct starts
COMMON_OFFSET_USB = 1
COMMON_OFFSET_BT = 2

# Calibrated motion resolution
GYRO_RES_PER_DEG_S = 1024
ACC_RES_PER_G = 8192

TOUCHPAD_WIDTH = 1920
TOUCHPAD_HEIGHT = 1080


class Transport(IntEnum):
    USB = 1
    BLUETOOTH = 2


class ChargingState(IntEnum):
    DISCHARGING = 0x0
    CHARGING = 0x1
    FULL = 0x2
    ABNORMAL_VOLTAGE_OR_TEMP = 0xA
    TEMPERATURE_ERROR = 0xB
    CHARGING_ERROR = 0xF
    UNKNOWN = -1

    @classmethod
    def from_nibble(cls, value: int) -> "ChargingState":
        try:
            return cls(value)
        except ValueError:
            return cls.UNKNOWN

    @property
    def is_error(self) -> bool:
        return self in (
            ChargingState.ABNORMAL_VOLTAGE_OR_TEMP,
            ChargingState.TEMPERATURE_ERROR,
            ChargingState.CHARGING_ERROR,
        )


class Hat(IntEnum):
    N = 0
    NE = 1
    E = 2
    SE = 3
    S = 4
    SW = 5
    W = 6
    NW = 7
    RELEASED = 8
