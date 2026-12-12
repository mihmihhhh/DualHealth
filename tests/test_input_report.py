import math

import pytest

from dualsense_health.protocol.constants import CRC_SEED_INPUT, ChargingState, Hat, Transport
from dualsense_health.protocol.crc import append_crc
from dualsense_health.protocol.feature import parse_calibration
from dualsense_health.protocol.input_report import ReportError, parse_input_report


def usb_with(base: bytes, **bytes_at: int) -> bytes:
    """Copy a real USB report and override bytes by USB index: usb_with(r, b8=0x10)."""
    r = bytearray(base)
    for k, v in bytes_at.items():
        r[int(k[1:])] = v
    return bytes(r)


def usb_to_bt(usb: bytes, seq_tag: int = 0x10) -> bytes:
    common = usb[1:64]
    body = bytes([0x31, seq_tag]) + common + bytes(78 - 4 - 2 - len(common))
    return append_crc(CRC_SEED_INPUT, body)


def test_real_idle_reports_parse(usb_idle_reports):
    states = [parse_input_report(r) for r in usb_idle_reports]
    assert len(states) > 200
    s = states[0]
    assert s.transport is Transport.USB
    for v in (s.left_x, s.left_y, s.right_x, s.right_y):
        assert 100 < v < 156, "sticks should rest near centre"
    assert s.buttons.pressed() == []
    assert s.buttons.hat is Hat.RELEASED
    assert 0 <= s.battery_percent <= 100
    assert s.charging in (ChargingState.CHARGING, ChargingState.DISCHARGING, ChargingState.FULL)


def test_sequence_numbers_increment_without_gaps(usb_idle_reports):
    seqs = [parse_input_report(r).seq for r in usb_idle_reports]
    gaps = [(b - a) % 256 for a, b in zip(seqs, seqs[1:], strict=False)]
    assert sum(1 for g in gaps if g != 1) <= 2


def test_calibrated_accel_is_about_one_g_at_rest(usb_idle_reports, fixture_bytes):
    cal = parse_calibration(fixture_bytes("usb_feature_05.bin"))
    s = parse_input_report(usb_idle_reports[10])
    g = math.sqrt(sum(a * a for a in cal.accel_g(s.accel_raw)))
    assert 0.85 < g < 1.15
    assert all(abs(x) < 5 for x in cal.gyro_dps(s.gyro_raw)), "gyro near zero when resting"


@pytest.mark.parametrize(
    ("usb_byte", "value", "expected"),
    [
        (8, 0x18, {"square"}),  # hat released (8) + square
        (8, 0x28, {"cross"}),
        (8, 0x48, {"circle"}),
        (8, 0x88, {"triangle"}),
        (8, 0x00, {"dpad_up"}),
        (8, 0x01, {"dpad_up", "dpad_right"}),
        (8, 0x06, {"dpad_left"}),
        (9, 0x01, {"l1"}),
        (9, 0x02, {"r1"}),
        (9, 0x10, {"create"}),
        (9, 0x20, {"options"}),
        (9, 0x40, {"l3"}),
        (9, 0x80, {"r3"}),
        (10, 0x01, {"ps"}),
        (10, 0x02, {"touchpad"}),
        (10, 0x04, {"mute"}),
    ],
)
def test_button_bits(usb_idle_reports, usb_byte, value, expected):
    r = usb_with(usb_idle_reports[0], **{f"b{usb_byte}": value})
    assert set(parse_input_report(r).buttons.pressed()) == expected


def test_triggers_and_sticks(usb_idle_reports):
    r = usb_with(usb_idle_reports[0], b1=0, b2=255, b3=10, b4=240, b5=128, b6=255)
    s = parse_input_report(r)
    assert (s.left_x, s.left_y, s.right_x, s.right_y, s.l2, s.r2) == (0, 255, 10, 240, 128, 255)


def test_touch_point_decoding(usb_idle_reports):
    # touch 0 at USB bytes 33..36: active, id 5, x=1900 (0x76C), y=1000 (0x3E8)
    r = usb_with(usb_idle_reports[0], b33=0x05, b34=0x6C, b35=0x87, b36=0x3E)
    t = parse_input_report(r).touch[0]
    assert (t.active, t.touch_id, t.x, t.y) == (True, 5, 1900, 1000)


@pytest.mark.parametrize(
    ("status", "percent", "state"),
    [(0x00, 5, ChargingState.DISCHARGING), (0x0A, 100, ChargingState.DISCHARGING),
     (0x14, 45, ChargingState.CHARGING), (0x20, 100, ChargingState.FULL),
     (0xF0, 5, ChargingState.CHARGING_ERROR)],
)
def test_battery(usb_idle_reports, status, percent, state):
    s = parse_input_report(usb_with(usb_idle_reports[0], b53=status))
    assert (s.battery_percent, s.charging) == (percent, state)
    assert s.charging.is_error == (state is ChargingState.CHARGING_ERROR)


def test_bluetooth_report_matches_usb(usb_idle_reports):
    usb = usb_with(usb_idle_reports[0], b8=0x28, b5=200)
    bt = parse_input_report(usb_to_bt(usb))
    u = parse_input_report(usb)
    assert bt.transport is Transport.BLUETOOTH
    assert (bt.buttons, bt.r2, bt.left_x, bt.gyro_raw, bt.battery_level) == (
        u.buttons, u.r2, u.left_x, u.gyro_raw, u.battery_level)


def test_bluetooth_bad_crc_rejected(usb_idle_reports):
    bt = bytearray(usb_to_bt(usb_idle_reports[0]))
    bt[-1] ^= 0xFF
    with pytest.raises(ReportError):
        parse_input_report(bytes(bt))


def test_unknown_report_rejected():
    with pytest.raises(ReportError):
        parse_input_report(bytes([0x01] + [0] * 9))  # BT "simple" report


@pytest.mark.parametrize(("status", "label"), [(0x08, "80–90%"), (0x00, "0–10%"), (0x0A, "100%"), (0x20, "100%"),
                                               (0x14, "40–50%")])
def test_battery_label_is_a_range(usb_idle_reports, status, label):
    assert parse_input_report(usb_with(usb_idle_reports[0], b53=status)).battery_label == label
