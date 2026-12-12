"""Parse DualSense input reports (USB 0x01 / Bluetooth 0x31) into an immutable ControllerState."""

from __future__ import annotations

import struct
from dataclasses import dataclass, field, replace

from .constants import (
    COMMON_OFFSET_BT,
    COMMON_OFFSET_USB,
    CRC_SEED_INPUT,
    INPUT_BT_FULL,
    INPUT_BT_SIZE,
    INPUT_USB,
    INPUT_USB_SIZE,
    ChargingState,
    Hat,
    Transport,
)
from .crc import check_crc


class ReportError(ValueError):
    """Raised for reports we cannot parse (wrong id/size, bad CRC)."""


@dataclass(frozen=True, slots=True)
class Buttons:
    square: bool = False
    cross: bool = False
    circle: bool = False
    triangle: bool = False
    l1: bool = False
    r1: bool = False
    l2: bool = False
    r2: bool = False
    create: bool = False
    options: bool = False
    l3: bool = False
    r3: bool = False
    ps: bool = False
    touchpad: bool = False
    mute: bool = False
    # DualSense Edge only
    fn1: bool = False
    fn2: bool = False
    paddle_left: bool = False
    paddle_right: bool = False
    hat: Hat = Hat.RELEASED

    @property
    def dpad_up(self) -> bool:
        return self.hat in (Hat.N, Hat.NE, Hat.NW)

    @property
    def dpad_down(self) -> bool:
        return self.hat in (Hat.S, Hat.SE, Hat.SW)

    @property
    def dpad_left(self) -> bool:
        return self.hat in (Hat.W, Hat.NW, Hat.SW)

    @property
    def dpad_right(self) -> bool:
        return self.hat in (Hat.E, Hat.NE, Hat.SE)

    def pressed(self) -> list[str]:
        names = [n for n in self.__slots__ if n != "hat" and getattr(self, n)]
        for d in ("up", "down", "left", "right"):
            if getattr(self, f"dpad_{d}"):
                names.append(f"dpad_{d}")
        return names


@dataclass(frozen=True, slots=True)
class TouchPoint:
    active: bool
    touch_id: int
    x: int
    y: int


@dataclass(frozen=True, slots=True)
class TriggerFeedback:
    """Adaptive trigger readback (common offsets 41/42/47, verified live 2026-12-11).

    stop = zone (0..9) where the motor-driven arm currently sits; 9 = parked (no effect).
    effect = active effect type: 0 off, 1 feedback, 2 weapon, 3 vibration.
    status = 4-bit state from the controller (meaning partly unknown; 1 seen when the arm touches at rest).
    """

    stop: int
    status: int
    effect: int


@dataclass(frozen=True, slots=True)
class ControllerState:
    transport: Transport
    left_x: int
    left_y: int
    right_x: int
    right_y: int
    l2: int
    r2: int
    seq: int
    buttons: Buttons
    gyro_raw: tuple[int, int, int]
    accel_raw: tuple[int, int, int]
    sensor_timestamp: int
    touch: tuple[TouchPoint, TouchPoint]
    battery_level: int  # 0..10 raw
    charging: ChargingState
    headphones: bool
    mic_plugged: bool
    mic_muted: bool
    right_trigger_fb: TriggerFeedback
    left_trigger_fb: TriggerFeedback
    raw: bytes = field(repr=False)

    @property
    def battery_percent(self) -> int:
        """Midpoint estimate (for bars). The controller only reports 11 levels, so show battery_label to users."""
        if self.charging is ChargingState.FULL:
            return 100
        return min(self.battery_level * 10 + 5, 100)

    @property
    def battery_range(self) -> tuple[int, int]:
        """Honest range: level L means L*10 .. L*10+10 % (PROJECT_NOTES §11: don't fake precision)."""
        if self.charging is ChargingState.FULL:
            return (100, 100)
        lo = min(self.battery_level * 10, 100)
        return (lo, min(lo + 10, 100))

    @property
    def battery_label(self) -> str:
        lo, hi = self.battery_range
        return "100%" if lo == hi else f"{lo}–{hi}%"


def _touch(data: bytes, off: int) -> TouchPoint:
    contact, x_lo, xy, y_hi = data[off : off + 4]
    return TouchPoint(
        active=not (contact & 0x80),
        touch_id=contact & 0x7F,
        x=((xy & 0x0F) << 8) | x_lo,
        y=(y_hi << 4) | (xy >> 4),
    )


def _buttons(b0: int, b1: int, b2: int) -> Buttons:
    hat = b0 & 0x0F
    return Buttons(
        square=bool(b0 & 0x10),
        cross=bool(b0 & 0x20),
        circle=bool(b0 & 0x40),
        triangle=bool(b0 & 0x80),
        l1=bool(b1 & 0x01),
        r1=bool(b1 & 0x02),
        l2=bool(b1 & 0x04),
        r2=bool(b1 & 0x08),
        create=bool(b1 & 0x10),
        options=bool(b1 & 0x20),
        l3=bool(b1 & 0x40),
        r3=bool(b1 & 0x80),
        ps=bool(b2 & 0x01),
        touchpad=bool(b2 & 0x02),
        mute=bool(b2 & 0x04),
        fn1=bool(b2 & 0x10),
        fn2=bool(b2 & 0x20),
        paddle_left=bool(b2 & 0x40),
        paddle_right=bool(b2 & 0x80),
        hat=Hat(hat) if hat <= 8 else Hat.RELEASED,
    )


def parse_common(data: bytes, off: int, transport: Transport, raw: bytes) -> ControllerState:
    c = data[off:]
    status0, status1 = c[52], c[53]
    return ControllerState(
        transport=transport,
        left_x=c[0],
        left_y=c[1],
        right_x=c[2],
        right_y=c[3],
        l2=c[4],
        r2=c[5],
        seq=c[6],
        buttons=_buttons(c[7], c[8], c[9]),
        gyro_raw=struct.unpack_from("<hhh", c, 15),
        accel_raw=struct.unpack_from("<hhh", c, 21),
        sensor_timestamp=struct.unpack_from("<I", c, 27)[0],
        touch=(_touch(c, 32), _touch(c, 36)),
        battery_level=status0 & 0x0F,
        charging=ChargingState.from_nibble(status0 >> 4),
        headphones=bool(status1 & 0x01),
        mic_plugged=bool(status1 & 0x02),
        mic_muted=bool(status1 & 0x04),
        right_trigger_fb=TriggerFeedback(c[41] & 0x0F, c[41] >> 4, c[47] & 0x0F),
        left_trigger_fb=TriggerFeedback(c[42] & 0x0F, c[42] >> 4, c[47] >> 4),
        raw=raw,
    )


def seq_modulo(transport: Transport) -> int:
    """How far the report counter counts before wrapping: 8 bits over USB, 4 bits over Bluetooth."""
    return 16 if transport is Transport.BLUETOOTH else 256


def raw_seq(raw: bytes | bytearray | list[int], off: int) -> tuple[int, int]:
    """(counter, modulo) straight from a raw report. Over Bluetooth the common section's counter byte stays at 1;
    the real counter is the high nibble of the Bluetooth header byte (found 2026-12-12 on the owner's controller)."""
    if raw[0] == INPUT_BT_FULL:
        return raw[1] >> 4, 16
    return raw[off + 6], 256


def parse_input_report(report: bytes | bytearray | list[int], *, verify_crc: bool = True) -> ControllerState:
    """Parse one full input report. USB: id 0x01 / 64 B. Bluetooth: id 0x31 / 78 B (CRC-checked)."""
    data = bytes(report)
    if not data:
        raise ReportError("empty report")
    rid = data[0]
    if rid == INPUT_USB and len(data) >= INPUT_USB_SIZE:
        return parse_common(data, COMMON_OFFSET_USB, Transport.USB, data)
    if rid == INPUT_BT_FULL and len(data) >= INPUT_BT_SIZE:
        data = data[:INPUT_BT_SIZE]
        if verify_crc and not check_crc(CRC_SEED_INPUT, data):
            raise ReportError("bluetooth input CRC mismatch")
        state = parse_common(data, COMMON_OFFSET_BT, Transport.BLUETOOTH, data)
        return replace(state, seq=data[1] >> 4)  # see raw_seq: the common counter doesn't count over Bluetooth
    raise ReportError(f"unsupported report id 0x{rid:02X} / length {len(data)}")
