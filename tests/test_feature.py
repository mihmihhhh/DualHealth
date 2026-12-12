from dualsense_health.protocol.feature import parse_firmware, parse_mac


def test_mac_is_anonymised_and_little_endian(fixture_bytes):
    assert parse_mac(fixture_bytes("usb_feature_09.bin")) == "11:22:33:44:55:66"


def test_firmware(fixture_bytes):
    fw = parse_firmware(fixture_bytes("usb_feature_20.bin"))
    assert len(fw.build_date) == 11 and fw.build_date[-4:].isdigit()
    assert fw.fw_version != 0 and fw.hw_info != 0
