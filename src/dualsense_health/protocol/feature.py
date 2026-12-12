"""Parse DualSense feature reports: pairing (0x09), firmware (0x20), calibration (0x05)."""

from __future__ import annotations

import struct
from dataclasses import dataclass

from .constants import ACC_RES_PER_G, GYRO_RES_PER_DEG_S


def parse_mac(pairing: bytes) -> str:
    """Feature 0x09: MAC address at bytes 1..6, little-endian."""
    if len(pairing) < 7:
        raise ValueError("pairing report too short")
    return ":".join(f"{b:02X}" for b in pairing[6:0:-1])


@dataclass(frozen=True, slots=True)
class FirmwareInfo:
    build_date: str
    build_time: str
    fw_type: int
    sw_series: int
    hw_info: int
    fw_version: int
    update_version: int

    @property
    def fw_version_str(self) -> str:
        v = self.fw_version
        return f"{(v >> 24) & 0xFF}.{(v >> 16) & 0xFF}.{v & 0xFFFF:04X}"


def parse_firmware(report: bytes) -> FirmwareInfo:
    if len(report) < 46:
        raise ValueError("firmware report too short")
    fw_type, sw_series, hw_info, fw_version = struct.unpack_from("<HHII", report, 20)
    (update_version,) = struct.unpack_from("<H", report, 44)
    return FirmwareInfo(
        build_date=report[1:12].decode("ascii", errors="replace"),
        build_time=report[12:20].decode("ascii", errors="replace"),
        fw_type=fw_type,
        sw_series=sw_series,
        hw_info=hw_info,
        fw_version=fw_version,
        update_version=update_version,
    )


@dataclass(frozen=True, slots=True)
class AxisCalibration:
    bias: int
    numer: int
    denom: int

    def apply(self, raw: int) -> float:
        if self.denom == 0:
            return float(raw)
        return (raw - self.bias) * self.numer / self.denom


@dataclass(frozen=True, slots=True)
class MotionCalibration:
    gyro: tuple[AxisCalibration, AxisCalibration, AxisCalibration]
    accel: tuple[AxisCalibration, AxisCalibration, AxisCalibration]

    def gyro_dps(self, raw: tuple[int, int, int]) -> tuple[float, ...]:
        """Calibrated angular rate in degrees/second."""
        return tuple(c.apply(r) / GYRO_RES_PER_DEG_S for c, r in zip(self.gyro, raw, strict=True))

    def accel_g(self, raw: tuple[int, int, int]) -> tuple[float, ...]:
        """Calibrated acceleration in g."""
        return tuple(c.apply(r) / ACC_RES_PER_G for c, r in zip(self.accel, raw, strict=True))


def parse_calibration(report: bytes) -> MotionCalibration:
    """Feature 0x05, same maths as hid-playstation.c dualsense_get_calibration_data()."""
    if len(report) < 35:
        raise ValueError("calibration report too short")
    v = struct.unpack_from("<17h", report, 1)
    (pitch_bias, yaw_bias, roll_bias, pitch_p, pitch_m, yaw_p, yaw_m, roll_p, roll_m,
     speed_p, speed_m, ax_p, ax_m, ay_p, ay_m, az_p, az_m) = v
    speed_2x = speed_p + speed_m

    def gyro_axis(bias: int, plus: int, minus: int) -> AxisCalibration:
        return AxisCalibration(bias, speed_2x * GYRO_RES_PER_DEG_S, abs(plus - bias) + abs(minus - bias))

    def acc_axis(plus: int, minus: int) -> AxisCalibration:
        rng = plus - minus
        return AxisCalibration(plus - rng // 2, 2 * ACC_RES_PER_G, rng)

    return MotionCalibration(
        gyro=(gyro_axis(pitch_bias, pitch_p, pitch_m), gyro_axis(yaw_bias, yaw_p, yaw_m),
              gyro_axis(roll_bias, roll_p, roll_m)),
        accel=(acc_axis(ax_p, ax_m), acc_axis(ay_p, ay_m), acc_axis(az_p, az_m)),
    )
