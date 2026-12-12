import pytest

from dualsense_health.protocol import trigger_effects as te
from dualsense_health.protocol.constants import CRC_SEED_OUTPUT, Transport
from dualsense_health.protocol.crc import check_crc
from dualsense_health.protocol.input_report import parse_input_report
from dualsense_health.protocol.output_report import OutputState, build_output_report


def test_usb_layout():
    eff_r, eff_l = te.weapon(4, 7, 7), te.feedback(3, 6)
    r = build_output_report(OutputState(right_trigger=eff_r, left_trigger=eff_l, rumble_left=200,
                                        rumble_right=50, lightbar=(1, 2, 3), player_leds=0b00100), Transport.USB)
    assert len(r) == 63 and r[0] == 0x02
    c = r[1:]
    assert c[0] & 0x0C == 0x0C  # both trigger valid bits
    assert (c[2], c[3]) == (50, 200)
    assert c[10:21] == eff_r and c[21:32] == eff_l
    assert c[44:47] == bytes([1, 2, 3]) and c[1] & 0x04
    assert c[43] == 0b00100 and c[1] & 0x10


def test_bt_layout_and_crc():
    r = build_output_report(OutputState(right_trigger=te.vibration(2, 6, 25)), Transport.BLUETOOTH, seq=3)
    assert len(r) == 78 and r[0] == 0x31 and r[1] == 0x30 and r[2] == 0x10
    assert check_crc(CRC_SEED_OUTPUT, r)
    assert r[3 + 10 : 3 + 21] == te.vibration(2, 6, 25)


def test_effect_encodings():
    assert te.off() == bytes([0x05] + [0] * 10)
    assert te.feedback(3, 6).hex() == "21f80300dab62d00000000"  # zones 3..9, strength 6
    assert te.weapon(4, 7, 7).hex() == "2590000600000000000000"
    assert te.vibration(2, 6, 25).hex() == "26fc0340dbb62d00001900"
    assert te.feedback(0, 0) == te.off()
    with pytest.raises(ValueError):
        te.weapon(1, 5, 5)


def test_presets_are_valid_blocks():
    for _desc, eff in te.PRESETS.values():
        assert len(eff) == 11 and eff[0] in (0x05, 0x21, 0x22, 0x23, 0x25, 0x26, 0x27)


def test_trigger_readback_parsed(usb_idle_reports):
    r = bytearray(usb_idle_reports[0])
    r[42], r[43], r[48] = 0x04, 0x12, 0x32  # R stop 4 status 0, L stop 2 status 1, R weapon(2) L vibration(3)
    s = parse_input_report(bytes(r))
    assert (s.right_trigger_fb.stop, s.right_trigger_fb.effect) == (4, 2)
    assert (s.left_trigger_fb.stop, s.left_trigger_fb.status, s.left_trigger_fb.effect) == (2, 1, 3)


def test_unofficial_effects_match_nielk1_packing():
    assert te.bow(1, 7, 7, 6).hex() == "2282002e00000000000000"  # zones 1|7, strength-1=6, snap-1=5 → 6|(5<<3)
    assert te.galloping(0, 9, 3, 6, 4).hex() == "2301021e04000000000000"
    m = te.machine(1, 9, 3, 7, 20, 5)
    assert m[0] == 0x27 and m[3] == (3 | (7 << 3)) and m[4] == 20 and m[5] == 5


def test_calibration_payloads_and_acks():
    from dualsense_health.protocol import calibration as cal

    p = cal.payload(cal.REPORT_CALIB, cal.CENTER_BEGIN)
    assert len(p) == 10 and p[:4] == bytes([0x82, 1, 1, 1])
    assert len(cal.payload(cal.REPORT_CMD, cal.NVS_UNLOCK)) == 64
    assert cal.ack_ok(cal.CENTER_END, bytes([0x83, 1, 1, 2]) + bytes(60))
    assert not cal.ack_ok(cal.CENTER_END, bytes([0x83, 1, 1, 1]) + bytes(60))
    assert cal.parse_nvs(bytes([0x81, 3, 3, 2, 1]) + bytes(59)) is cal.NvsStatus.LOCKED
    assert cal.parse_nvs(bytes([0x81, 0x15, 1, 1, 0]) + bytes(59)) is cal.NvsStatus.PENDING_REBOOT


def test_rumble_flags_only_when_rumbling():
    """HAPTICS_SELECT silences HD haptics (verified live), so it's only sent while rumbling or stopping."""
    idle = build_output_report(OutputState(), Transport.USB)
    assert idle[1] & 0x03 == 0 and idle[1 + 38] & 0x04 == 0
    rumbling = build_output_report(OutputState(rumble_left=100), Transport.USB)
    assert rumbling[1] & 0x02 and rumbling[1 + 38] & 0x04 and rumbling[1 + 3] == 100
    stopping = build_output_report(OutputState(include_rumble=True), Transport.USB)
    assert stopping[1] & 0x02 and stopping[1 + 3] == 0


def test_haptic_waveforms():
    import numpy as np

    from dualsense_health.haptics import waveforms as w

    for make in w.PATTERNS.values():
        x = make()
        assert x.dtype == np.float32 and np.abs(x).max() <= 1.0 and len(x) > 1000
    buf = w.stereo4(w.tone(), None)
    assert buf.shape[1] == 4 and np.abs(buf[:, 2]).max() > 0.5 and np.abs(buf[:, 3]).max() == 0
