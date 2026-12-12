from pathlib import Path

from dualsense_health.protocol.input_report import parse_input_report

_BASE = (Path(__file__).parent / "fixtures" / "usb_idle.bin").read_bytes()[:64]


def state_with_buttons(cross: bool = False):
    r = bytearray(_BASE)
    r[8] = 0x28 if cross else 0x08
    return parse_input_report(bytes(r))
