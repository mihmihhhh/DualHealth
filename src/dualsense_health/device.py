"""HID access to a DualSense over USB or Bluetooth (hidapi; works on Windows and macOS)."""

from __future__ import annotations

import struct
import sys
from dataclasses import dataclass

import hid

from .i18n import tr
from .protocol import calibration as cal
from .protocol.constants import (
    CRC_SEED_SET_FEATURE,
    FEATURE_CALIBRATION,
    FEATURE_CALIBRATION_SIZE,
    FEATURE_FIRMWARE,
    FEATURE_FIRMWARE_SIZE,
    FEATURE_PAIRING,
    FEATURE_PAIRING_SIZE,
    INPUT_BT_SIZE,
    OTHER_SONY_PADS,
    SONY_VID,
    SUPPORTED_PIDS,
    Transport,
)
from .protocol.crc import report_crc
from .protocol.feature import FirmwareInfo, MotionCalibration, parse_calibration, parse_firmware, parse_mac
from .protocol.input_report import ControllerState, ReportError, parse_input_report
from .protocol.output_report import PATH_HEADPHONES, OutputState, build_output_report

HIDAPI_BUS_USB = 1
HIDAPI_BUS_BLUETOOTH = 2
# Bluetooth HID service IDs in a device path (Windows: classic 0x1124, Bluetooth LE 0x1812). Used when hidapi says the
# bus is unknown (0), which Windows can answer right after a Bluetooth controller connects (§83).
BT_PATH_MARKS = (b"00001124-0000-1000-8000-00805f9b34fb", b"00001812-0000-1000-8000-00805f9b34fb")


def transport_of(info: dict) -> Transport:
    """USB or Bluetooth for one hid.enumerate entry. The bus type when hidapi knows it, else the path."""
    bus = info.get("bus_type", HIDAPI_BUS_USB)
    if bus == HIDAPI_BUS_BLUETOOTH:
        return Transport.BLUETOOTH
    if bus == HIDAPI_BUS_USB:
        return Transport.USB
    path = info.get("path") or b""
    path = path.lower() if isinstance(path, bytes) else str(path).lower().encode()
    return Transport.BLUETOOTH if any(m in path for m in BT_PATH_MARKS) else Transport.USB


class DeviceError(RuntimeError):
    pass


# Range calibration over Bluetooth: the temporary range step (report 0x82 with the Bluetooth CRC) was acknowledged and
# took effect on the owner's controller on Windows (§81, 2026-12-13); a restart brought the saved one back. Untested on
# the Mac's slower link: switched on per system; the Mac session adds "darwin" after trying it there.
BT_RANGE_ON = frozenset({"win32"})
RANGE_COMMANDS = (cal.RANGE_BEGIN, cal.RANGE_END)


def bt_range_ok(platform: str | None = None) -> bool:
    return (platform or sys.platform) in BT_RANGE_ON


@dataclass(frozen=True, slots=True)
class DeviceInfo:
    path: bytes
    product_id: int
    model: str
    transport: Transport
    product_string: str


def discover() -> list[DeviceInfo]:
    """All connected DualSense controllers (gamepad interface only)."""
    found: list[DeviceInfo] = []
    for info in hid.enumerate(SONY_VID):
        pid = info["product_id"]
        if pid not in SUPPORTED_PIDS:
            continue
        # Keep only the gamepad collection (usage page 1 / usage 5) when the OS reports it.
        if info.get("usage_page") not in (0, 1) or info.get("usage") not in (0, 5):
            continue
        found.append(
            DeviceInfo(
                path=info["path"],
                product_id=pid,
                model=SUPPORTED_PIDS[pid],
                transport=transport_of(info),
                product_string=info.get("product_string") or "",
            )
        )
    return found


def is_virtual(hid_path) -> bool:
    """Windows: is this a virtual controller (ViGEmBus: our own PS4 translator, DS4Windows, DSX…) rather than a
    real one? A real pad hangs off a USB port or Bluetooth; a virtual one off a ROOT\\ bus node (§98, seen
    2026-12-14: HID → USB\\VID_054C&PID_05C4 → ROOT\\SYSTEM\\0002). False when unsure, and on other systems."""
    import sys

    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes

    from .translator.hidhide import instance_id

    try:
        cm = ctypes.WinDLL("cfgmgr32")
    except OSError:
        return False
    dn = wintypes.DWORD(0)
    if cm.CM_Locate_DevNodeW(ctypes.byref(dn), ctypes.c_wchar_p(instance_id(hid_path)), 0) != 0:
        return False
    buf = ctypes.create_unicode_buffer(512)
    for _ in range(4):  # HID → its bus device → that one's parent → …
        parent = wintypes.DWORD(0)
        if cm.CM_Get_Parent(ctypes.byref(parent), dn, 0) != 0:
            return False
        if cm.CM_Get_Device_IDW(parent, buf, len(buf), 0) != 0:
            return False
        if buf.value.upper().startswith("ROOT\\"):
            return True
        dn = parent
    return False


def other_pads() -> list[tuple[str, str]]:
    """PS4 / PS3 controllers that are connected: recognised, not supported yet. [(family, name)], no duplicates.
    Virtual ones (our own PS4 translator among them) don't count: they aren't a controller in someone's hands."""
    seen: list[tuple[str, str]] = []
    for info in hid.enumerate(SONY_VID):
        pad = OTHER_SONY_PADS.get(info["product_id"])
        if pad and pad not in seen and not is_virtual(info.get("path", b"")):
            seen.append(pad)
    return seen


def share_with_games() -> bool:
    """macOS: hidapi opens devices EXCLUSIVELY by default, which hides the controller from every SDL-based game for
    as long as DualHealth or its background tracker runs (found 2026-12-12: SDL saw 0 controllers while we held it,
    1 after this). Shared mode lets games and us read the same reports. Returns True when it applied. Safe to call
    repeatedly; a no-op on other systems or if this hidapi build lacks the switch."""
    import sys

    if sys.platform != "darwin":
        return False
    try:
        import ctypes

        lib = ctypes.CDLL(hid.__file__)
        lib.hid_darwin_set_open_exclusive.argtypes = [ctypes.c_int]
        lib.hid_darwin_set_open_exclusive(0)
        lib.hid_darwin_get_open_exclusive.restype = ctypes.c_int
        return lib.hid_darwin_get_open_exclusive() == 0
    except (OSError, AttributeError):
        return False


class DualSense:
    """One open controller. Not thread-safe: a single reader thread should own it."""

    def __init__(self, info: DeviceInfo) -> None:
        self.info = info
        share_with_games()
        self._dev = hid.device()
        try:
            self._dev.open_path(info.path)
        except OSError as exc:
            raise DeviceError(
                tr("Could not open the controller. Another app (Steam, DS4Windows, a browser tab using WebHID) "
                   "may hold it exclusively.")
            ) from exc
        self._dev.set_nonblocking(False)
        self._out_seq = 0
        self.output = OutputState()
        self.calibration: MotionCalibration | None = None
        try:  # kernel: rumble uses the v2 flags from firmware update_version 2.21
            self._vibration_v2 = self.firmware().update_version >= 0x0215
        except (OSError, ValueError):
            self._vibration_v2 = True
        # Reading 0x05 also switches a Bluetooth controller from the simple to the full 0x31 report.
        try:
            self.calibration = parse_calibration(self._feature(FEATURE_CALIBRATION, FEATURE_CALIBRATION_SIZE))
        except (OSError, ValueError):
            self.calibration = None

    @classmethod
    def open_first(cls) -> DualSense:
        devices = discover()
        if not devices:
            raise DeviceError(tr("No DualSense found. Connect it with USB-C or pair it over Bluetooth."))
        return cls(devices[0])

    @property
    def transport(self) -> Transport:
        return self.info.transport

    def _feature(self, report_id: int, size: int) -> bytes:
        size = size + 4 if self.transport is Transport.BLUETOOTH else size  # BT appends a CRC32
        data = bytes(self._dev.get_feature_report(report_id, size))
        if not data:
            raise OSError(f"empty feature report 0x{report_id:02X}")
        return data

    # ---------- on-controller stick calibration (range also over Bluetooth where tested, bt_range_ok) ----------
    def _calib_command(self, command: tuple[int, ...]) -> None:
        if self.transport is not Transport.USB and not (command in RANGE_COMMANDS and bt_range_ok()):
            raise DeviceError(tr("Stick calibration needs the USB cable for now (safer while saving)."))
        try:
            self._set_feature(cal.payload(cal.REPORT_CALIB, command))  # with the CRC Bluetooth needs
            reply = bytes(self._dev.get_feature_report(cal.REPORT_CALIB_REPLY, cal.SIZES[cal.REPORT_CALIB_REPLY] + 1))
        except OSError as exc:
            raise DeviceError(tr("Calibration command failed")) from exc
        if not cal.ack_ok(command, reply):
            raise DeviceError(tr("Controller refused calibration step {step}: reply {reply}", step=command,
                                  reply=reply[:4].hex()))

    def calib_center_begin(self) -> None:
        self._calib_command(cal.CENTER_BEGIN)

    def calib_center_sample(self) -> None:
        self._calib_command(cal.CENTER_SAMPLE)

    def calib_center_end(self) -> None:
        """Stores the new centre TEMPORARILY (until unplug / power-off / reboot)."""
        self._calib_command(cal.CENTER_END)

    def calib_range_begin(self) -> None:
        """While active, rotate both sticks around their full edge (4+ full circles each)."""
        self._calib_command(cal.RANGE_BEGIN)

    def calib_range_end(self) -> None:
        """Stores the new range TEMPORARILY (until unplug / power-off / reboot)."""
        self._calib_command(cal.RANGE_END)

    def _set_feature(self, report: bytes) -> None:
        """Feature reports TO the controller. Over Bluetooth the last 4 bytes must be a CRC32 (seed 0x53, HID
        SET_REPORT|FEATURE); without it the controller ignores the command and replies with zeros. Verified on the
        owner's controller 2026-12-12: calibration read, temporary write and restore all work over Bluetooth."""
        if self.transport is Transport.BLUETOOTH:
            body = bytes(report[:-4])
            report = body + struct.pack("<I", report_crc(CRC_SEED_SET_FEATURE, body))
        self._dev.send_feature_report(report)

    def _cmd(self, data: tuple[int, ...], reply: bool = True) -> bytes:
        self._set_feature(cal.payload(cal.REPORT_CMD, data))
        if not reply:
            return b""
        return bytes(self._dev.get_feature_report(cal.REPORT_CMD_REPLY, cal.SIZES[cal.REPORT_CMD_REPLY] + 1))

    def read_calibration_values(self) -> dict[str, int] | None:
        """The controller's current stick calibration (centres + range end-points). Read-only."""
        import time

        try:
            self._set_feature(cal.payload(cal.REPORT_CMD, cal.FINETUNE_READ))
            time.sleep(0.1)
            reply = bytes(self._dev.get_feature_report(cal.REPORT_CMD_REPLY, cal.SIZES[cal.REPORT_CMD_REPLY] + 1))
        except OSError:
            return None
        return cal.parse_finetune(reply)

    def write_calibration_values(self, values: dict[str, int]) -> None:
        """Writes calibration values to the controller's working memory (TEMPORARY until saved permanently).
        Works over USB and Bluetooth."""
        try:
            self._set_feature(cal.payload(cal.REPORT_CMD, cal.finetune_payload(values)))
        except OSError as exc:
            raise DeviceError(tr("Writing calibration values failed")) from exc

    def nvs_status(self) -> cal.NvsStatus:
        try:
            return cal.parse_nvs(self._cmd(cal.NVS_QUERY))
        except OSError:
            return cal.NvsStatus.UNKNOWN

    def save_calibration_permanently(self) -> None:
        """Makes the current (temporary) calibration permanent. Must stay plugged in during this call."""
        if self.transport is not Transport.USB:
            # a choice, not a firmware limit: a radio dropout during the save is the one way to leave the
            # permanent memory half-written, so the permanent step stays on the cable
            raise DeviceError(tr("Plug in the USB cable to keep it permanently (safer than saving over Bluetooth)."))
        try:
            self._cmd(cal.NVS_UNLOCK)
            self._cmd(cal.NVS_LOCK)
        except OSError as exc:
            try:  # never leave the permanent memory open: a later temporary write would then stick
                self._cmd(cal.NVS_LOCK)
            except OSError:
                pass
            raise DeviceError(tr("Saving the calibration failed. Keep the cable plugged in and try again.")) from exc

    def reboot(self) -> None:
        """Restarts the controller: drops any unsaved (temporary) calibration. The device disconnects."""
        try:
            self._cmd(cal.REBOOT, reply=False)
        except OSError:
            pass

    def mac_address(self) -> str:
        return parse_mac(self._feature(FEATURE_PAIRING, FEATURE_PAIRING_SIZE))

    def firmware(self) -> FirmwareInfo:
        return parse_firmware(self._feature(FEATURE_FIRMWARE, FEATURE_FIRMWARE_SIZE))

    def read_raw(self, timeout_ms: int = 500) -> bytes | None:
        """One raw input report, or None on timeout. Raises DeviceError if the device went away."""
        try:
            data = self._dev.read(INPUT_BT_SIZE, timeout_ms)
        except OSError as exc:
            raise DeviceError(tr("Controller disconnected")) from exc
        return bytes(data) if data else None

    def read_state(self, timeout_ms: int = 500) -> ControllerState | None:
        """Next parseable state, skipping simple/unknown reports. None on timeout."""
        raw = self.read_raw(timeout_ms)
        if raw is None:
            return None
        try:
            return parse_input_report(raw)
        except ReportError:
            return None

    def write(self, report: bytes) -> int:
        return self._dev.write(report)

    def send(self, state: OutputState) -> None:
        """Apply a full output state (trigger effects, rumble, LEDs)."""
        was_rumbling = bool(self.output.rumble_left or self.output.rumble_right)
        if state.include_rumble is None and was_rumbling and not (state.rumble_left or state.rumble_right):
            state = state.with_(include_rumble=True)  # send motors 0 once so the rumble actually stops
        state = state.with_(vibration_v2=self._vibration_v2)
        reports = [state]
        if state.lightbar is not None and not getattr(self, "_lightbar_claimed", False):
            # first colour on this connection: take the lightbar over from the firmware once, in its own report
            # (Sony's dualsense_reset_leds), then the colour. Sent with every colour, the setup kept the strips dark.
            reports.insert(0, state.with_(lightbar=None, lightbar_setup=True, include_rumble=False))
            self._lightbar_claimed = True
        if state.include_rumble and not (state.rumble_left or state.rumble_right):
            # the stop report claims the motors (HAPTICS_SELECT); release them so HD haptics work again
            reports.append(state.with_(include_rumble=False))
        for st in reports:
            report = build_output_report(st, self.transport, self._out_seq)
            self._out_seq = (self._out_seq + 1) & 0x0F
            try:
                self._dev.write(report)
            except (OSError, ValueError) as exc:  # ValueError: handle already closed
                raise DeviceError(tr("Could not write to the controller")) from exc
        self.output = state.with_(include_rumble=None)

    def reset_outputs(self) -> None:
        """Triggers off, rumble off. Always called on close so a game isn't left with stiff triggers."""
        try:
            o = self.output
            if o.speaker_volume or o.audio_path:  # a speaker test was cut short: unroute the speaker first
                self.send(OutputState(speaker_volume=0, speaker_preamp=0, audio_path=PATH_HEADPHONES))
            self.send(OutputState())
        except DeviceError:
            pass

    def close(self) -> None:
        self.reset_outputs()
        self._dev.close()

    def __enter__(self) -> DualSense:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
