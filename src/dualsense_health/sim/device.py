"""Simulated DualSense with the same interface as device.DualSense (PROJECT_NOTES §21.4).

Lets the app run, and lets an agent drive it, without hands on a real controller: scripted button presses,
stick moves and releases, faults (drift, offset, chatter, phantom presses, dead trigger motor, weak range,
disconnects) and a behavioural model of the on-controller centre calibration (temporary vs permanent).
It models behaviour seen on the owner's controller (§25.6–§25.8); it is NOT the real firmware.
"""

from __future__ import annotations

import math
import random
import threading
import time
from dataclasses import dataclass, field

from ..device import DeviceError, DeviceInfo
from ..protocol import calibration as cal
from ..protocol.constants import PID_DUALSENSE, Transport
from ..protocol.encode import RawInput, encode_usb
from ..protocol.feature import AxisCalibration, FirmwareInfo, MotionCalibration
from ..protocol.input_report import ControllerState, ReportError, parse_input_report
from ..protocol.output_report import OutputState

REPORT_INTERVAL = 0.004  # 250 Hz
CORNERS = {"top-left": (-1, -1), "top-right": (1, -1), "bottom-left": (-1, 1), "bottom-right": (1, 1)}


@dataclass(slots=True)
class Faults:
    rest_offset: dict[str, tuple[float, float]] = field(default_factory=lambda: {"left": (0, 0), "right": (0, 0)})
    hysteresis: float = 1.5  # counts the spring misses centre by, depending on the release direction
    drift_per_minute: dict[str, tuple[float, float]] = field(default_factory=lambda: {"left": (0, 0), "right": (0, 0)})
    jitter: float = 0.0  # counts of random noise at rest
    max_reach: dict[str, float] = field(default_factory=lambda: {"left": 1.0, "right": 1.0})
    weak_sector: dict[str, tuple[float, float, float] | None] = field(  # (from°, to°, reach)
        default_factory=lambda: {"left": None, "right": None})
    chatter: set[str] = field(default_factory=set)  # buttons that bounce on release
    phantom_every_s: float = 0.0  # random ghost presses while untouched
    dead_trigger_motor: set[str] = field(default_factory=set)  # "l2" / "r2"
    disconnect_after_s: float = 0.0
    dead_actuators: set[str] = field(default_factory=set)  # "left" / "right"
    # reach per axis half (left, right, up, down) as a fraction of full travel: a stick whose range is off
    axis_reach: dict[str, tuple[float, float, float, float]] = field(
        default_factory=lambda: {"left": (1, 1, 1, 1), "right": (1, 1, 1, 1)})


SCENARIOS: dict[str, tuple[str, Faults]] = {
    "healthy": ("A healthy controller.", Faults()),
    "offset": ("Left stick rests ~4.5% low and only reaches ~70% upward, right rests slightly down-left (like the "
               "owner's controller, recorded 2026-12-12): fixable by centre + range calibration.",
               Faults(rest_offset={"left": (-1, 5.5), "right": (-3, 3)},
                      axis_reach={"left": (1, 1, 0.69, 1), "right": (1, 1, 1, 1)})),
    "drift": ("Left stick drift that grows over time, with jitter.",
              Faults(rest_offset={"left": (2, 6), "right": (0, 0)}, drift_per_minute={"left": (0.5, 2.0),
                     "right": (0, 0)}, jitter=2.0)),
    "chatter": ("Cross button bounces (double-registers) on release.", Faults(chatter={"cross"})),
    "phantom": ("Ghost presses while nobody touches the controller.", Faults(phantom_every_s=3.0)),
    "weak-range": ("Left stick can't reach the edge between 100° and 140°.",
                   Faults(weak_sector={"left": (100, 140, 0.78), "right": None})),
    "dead-motor": ("R2 adaptive trigger motor is dead.", Faults(dead_trigger_motor={"r2"})),
    "disconnect": ("Disconnects after 20 seconds.", Faults(disconnect_after_s=20)),
    "dead-rumble": ("Left haptic actuator is dead.", Faults(dead_actuators={"left"})),
}


def load_recording(path: str) -> list[tuple[float, bytes]]:
    import struct
    from pathlib import Path

    data = Path(path).expanduser().read_bytes()
    if data[:4] != b"DSR1":
        raise DeviceError(f"{path} is not a DualSense Health recording")
    size = data[4]
    frames, i = [], 5
    while i + 8 + size <= len(data):
        (ts,) = struct.unpack_from("<d", data, i)
        frames.append((ts, data[i + 8 : i + 8 + size]))
        i += 8 + size
    if not frames:
        raise DeviceError(f"{path} contains no reports")
    return frames


# "Controller memory" that survives a simulated restart/unplug (keyed by scenario), like the real NVS.
SIM_NVM: dict[str, dict] = {}


class SimDualSense:
    def __init__(self, scenario: str = "healthy", transport: Transport = Transport.USB, seed: int = 7) -> None:
        self._replay: list[tuple[float, bytes]] | None = None
        if scenario.startswith("replay:"):
            self._replay = load_recording(scenario.removeprefix("replay:"))
            scenario = "healthy"
            self._replay_i = 0
        if scenario not in SCENARIOS:
            raise DeviceError(f"Unknown simulation scenario '{scenario}'. Options: {', '.join(SCENARIOS)}")
        self.scenario = scenario
        self.faults = SCENARIOS[scenario][1]
        self.info = DeviceInfo(b"sim", PID_DUALSENSE, "DualSense (simulated)", transport, "Simulated DualSense")
        self.output = OutputState()
        unit = AxisCalibration(0, 1, 1)
        self.calibration = MotionCalibration((unit, unit, unit), (unit, unit, unit))
        self._rng = random.Random(seed)
        self._lock = threading.Lock()
        self._t0 = time.monotonic()
        self._next = self._t0
        self._seq = 0
        self._alive = True
        self.v = RawInput()
        # user-controlled inputs
        self._stick_target = {"left": None, "right": None}  # (x, y) in -1..1 when held, None when released
        self._release_dir = {"left": (0.0, 0.0), "right": (0.0, 0.0)}
        self._pressed: dict[str, float] = {}  # button -> release time (inf = held)
        self._bounce: dict[str, float] = {}  # button -> bounce press time
        self._phantom_until = 0.0
        self._next_phantom = self._t0 + self.faults.phantom_every_s if self.faults.phantom_every_s else math.inf
        self._held = False  # someone holding the controller (moves the gyro)
        # calibration model
        self._correction = {"left": (0.0, 0.0), "right": (0.0, 0.0)}  # active (maybe temporary)
        self._saved_correction = {"left": (0.0, 0.0), "right": (0.0, 0.0)}  # permanent
        self._calib_samples: list[dict[str, tuple[float, float]]] | None = None
        self._nvs = cal.NvsStatus.LOCKED
        # range calibration model: per axis-half gain
        self._gain = {"left": (1.0, 1.0, 1.0, 1.0), "right": (1.0, 1.0, 1.0, 1.0)}
        self._saved_gain = dict(self._gain)
        self._range_track: dict[str, list[float]] | None = None
        nvm = SIM_NVM.get(self.scenario)
        if nvm:  # boot with the permanently saved calibration
            self._saved_correction = dict(nvm["correction"])
            self._saved_gain = dict(nvm["gain"])
            self._correction = dict(self._saved_correction)
            self._gain = dict(self._saved_gain)
        # trap switches for tests: a controller that refuses calibration, fails to save, or is a clone that
        # doesn't answer the calibration-values query
        self.trap_refuse_calibration = False
        self.trap_fail_save = False
        self.trap_no_finetune = False
        self.trap_ignore_outputs = False  # another app overriding triggers/rumble
        # trigger arm model
        self._arm = {"l2": 9.0, "r2": 9.0}
        self._arm_target = {"l2": 9, "r2": 9}
        self._effect = {"l2": 0, "r2": 0}

    # ------------------------------------------------------------------ scripting API (thread-safe)
    def press(self, name: str, ms: float = 80) -> None:
        with self._lock:
            self._pressed[name] = time.monotonic() + ms / 1000
            self._nudge(ms / 1000 + 0.4)

    def hold(self, name: str) -> None:
        with self._lock:
            self._pressed[name] = math.inf
            self._nudge(0.6)

    def _nudge(self, seconds: float) -> None:
        """A thumb on a button moves the controller a little, as on the real one (otherwise every scripted press
        would look like a phantom input to the health recorder). Injected phantoms don't call this."""
        self._nudge_until = max(getattr(self, "_nudge_until", 0.0), time.monotonic() + seconds)

    def release(self, name: str) -> None:
        with self._lock:
            self._pressed[name] = time.monotonic()

    def move_stick(self, side: str, x: float, y: float) -> None:
        """Hold a stick at x, y in -1..1 (y positive = down)."""
        with self._lock:
            self._stick_target[side] = (x, y)
            self._held = True

    def release_stick(self, side: str) -> None:
        with self._lock:
            t = self._stick_target[side]
            if t is not None and (t[0] or t[1]):
                n = math.hypot(*t)
                self._release_dir[side] = (t[0] / n, t[1] / n)
            self._stick_target[side] = None
            self._held = any(v is not None for v in self._stick_target.values())

    def flick_from(self, side: str, corner: str) -> None:
        """Push a stick to a corner and let go (what the calibration wizard asks for)."""
        cx, cy = CORNERS[corner]
        self.move_stick(side, cx * 0.71, cy * 0.71)
        time.sleep(0.05)
        self.release_stick(side)

    def set_triggers(self, l2: int | None = None, r2: int | None = None) -> None:
        with self._lock:
            if l2 is not None:
                self.v.l2 = l2
            if r2 is not None:
                self.v.r2 = r2

    def touch(self, points: list[tuple[int, int]]) -> None:
        with self._lock:
            self.v.touches = list(points)[:2]

    def set_battery(self, level: int, charging: int) -> None:
        with self._lock:
            self.v.battery_level, self.v.charging = level, charging

    def plug_headphones(self, plugged: bool = True, mic: bool = False) -> None:
        """Plug or unplug the 3.5 mm jack (the input report's status bits)."""
        with self._lock:
            self.v.headphones, self.v.mic_plugged = plugged, mic and plugged

    def unplug(self) -> None:
        self._alive = False

    # ------------------------------------------------------------------ physics
    def _stick_value(self, side: str, now: float) -> tuple[int, int]:
        f = self.faults
        target = self._stick_target[side]
        if target is not None:
            x, y = target
            ang = (math.degrees(math.atan2(-y, x)) + 360) % 360
            reach = f.max_reach[side]
            ws = f.weak_sector[side]
            if ws and ws[0] <= ang <= ws[1]:
                reach = min(reach, ws[2])
            r = math.hypot(x, y)
            if r > reach:
                x, y = x / r * reach, y / r * reach
            rl, rr, ru, rd = f.axis_reach[side]
            x *= rl if x < 0 else rr
            y *= ru if y < 0 else rd
            raw = (128 + x * 127.5, 128 + y * 127.5)
        else:
            minutes = (now - self._t0) / 60
            ox, oy = f.rest_offset[side]
            dx, dy = f.drift_per_minute[side]
            hx, hy = self._release_dir[side]
            raw = (128 + ox + dx * minutes + hx * f.hysteresis, 128 + oy + dy * minutes + hy * f.hysteresis)
            if f.jitter:
                raw = (raw[0] + self._rng.uniform(-f.jitter, f.jitter), raw[1] + self._rng.uniform(-f.jitter, f.jitter))
        self._last_raw = getattr(self, "_last_raw", {})
        self._last_raw[side] = raw
        cx, cy = self._correction[side]
        px, py = raw[0] + cx - 128, raw[1] + cy - 128
        if self._range_track is not None:
            ext = self._range_track[side]
            ext[0], ext[1] = min(ext[0], px), max(ext[1], px)
            ext[2], ext[3] = min(ext[2], py), max(ext[3], py)
        gl, gr, gu, gd = self._gain[side]
        px *= gl if px < 0 else gr
        py *= gu if py < 0 else gd
        return (round(128 + px), round(128 + py))

    def _step(self, now: float) -> None:
        dt = REPORT_INTERVAL
        v = self.v
        v.left = self._stick_value("left", now)
        v.right = self._stick_value("right", now)
        buttons = set()
        for name, until in list(self._pressed.items()):
            if now < until:
                buttons.add(name)
            else:
                del self._pressed[name]
                if name in self.faults.chatter:
                    self._bounce[name] = now + 0.006  # one extra 6 ms "press" right after release
        for name, t in list(self._bounce.items()):
            if now >= t:
                buttons.add(name)
                if now >= t + 0.004:
                    del self._bounce[name]
        if now >= self._next_phantom:
            self._phantom_until = now + 0.012
            self._next_phantom = now + self.faults.phantom_every_s
        if now < self._phantom_until:
            buttons.add("circle")
        if v.l2 > 15:  # real controller sets the digital L2/R2 bit at ~12-20 (recorded 2026-12-12)
            buttons.add("l2")
        if v.r2 > 15:
            buttons.add("r2")
        v.buttons = buttons
        held = self._held or time.monotonic() < getattr(self, "_nudge_until", 0.0)
        g = 1024 * (12.0 if held else 0.003)  # resting: ±1–2 counts, like the real one (≤ 4 in 0.2 s)
        v.gyro = tuple(int(self._rng.gauss(0, g / 3)) for _ in range(3))
        dead = self.faults.dead_actuators
        out = self.output
        shake = (0 if "left" in dead else out.rumble_left) + (0 if "right" in dead else out.rumble_right)
        noise = 30 + shake * 6  # raw accel counts (8192 = 1 g): rest ≈ 4 mg, rumble 200 ≈ 150 mg
        gauss = self._rng.gauss
        v.accel = (int(gauss(0, noise)), 8192 + int(gauss(0, noise)), int(gauss(0, noise)))
        # trigger arms move ~12 ms per zone
        for trig in ("l2", "r2"):
            if trig in self.faults.dead_trigger_motor:
                continue
            a, tgt = self._arm[trig], self._arm_target[trig]
            step = dt / 0.012
            self._arm[trig] = max(tgt, a - step) if a > tgt else min(tgt, a + step)
        stop = lambda t: int(math.floor(self._arm[t]))  # noqa: E731
        v.right_fb = (stop("r2"), 0)
        v.left_fb = (stop("l2"), 0)
        v.effects = (self._effect["r2"] if "r2" not in self.faults.dead_trigger_motor else self._effect["r2"],
                     self._effect["l2"])

    # ------------------------------------------------------------------ DualSense interface
    @property
    def transport(self) -> Transport:
        return self.info.transport

    def read_raw(self, timeout_ms: int = 500) -> bytes | None:
        if not self._alive:
            raise DeviceError("Controller disconnected")
        now = time.monotonic()
        if self.faults.disconnect_after_s and now - self._t0 > self.faults.disconnect_after_s:
            self._alive = False
            raise DeviceError("Controller disconnected")
        if self._replay is not None:
            return self._read_replay()
        if self._next > now:
            time.sleep(self._next - now)
        self._next = max(self._next + REPORT_INTERVAL, time.monotonic() - 0.05)
        with self._lock:
            self._step(time.monotonic())
            self._seq = (self._seq + 1) & 0xFF
            return encode_usb(self.v, self._seq, int((time.monotonic() - self._t0) * 3e6))

    def _read_replay(self) -> bytes:
        """Stream a recorded session with its original timing, looping at the end."""
        if self._replay_i >= len(self._replay):
            self._replay_i = 0
            self._t0 = time.monotonic()
        ts, raw = self._replay[self._replay_i]
        self._replay_i += 1
        wait = self._t0 + ts - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        return raw

    def read_state(self, timeout_ms: int = 500) -> ControllerState | None:
        raw = self.read_raw(timeout_ms)
        try:
            return parse_input_report(raw) if raw else None
        except ReportError:
            return None

    def firmware(self) -> FirmwareInfo:
        return FirmwareInfo("Jul  4 2025", "10:10:32", 2, 4, 0x514, 0x0110002A, 0x0630)

    def mac_address(self) -> str:
        return "00:00:5E:00:53:01"  # documentation-range MAC

    def send(self, state: OutputState) -> None:
        if not self._alive:
            raise DeviceError("Could not write to the controller")
        if self.trap_ignore_outputs:
            self.output = state
            return
        with self._lock:
            for trig, eff in (("l2", state.left_trigger), ("r2", state.right_trigger)):
                mode = eff[0]
                if mode == 0x05:
                    self._arm_target[trig], self._effect[trig] = 9, 0
                    continue
                active = eff[1] | (eff[2] << 8)
                first = next((i for i in range(10) if active >> i & 1), 9)
                self._arm_target[trig] = max(first - 1, 0) if mode != 0x25 else first
                self._effect[trig] = {0x21: 1, 0x25: 2, 0x26: 3}.get(mode, 1)
        if state.mic_mute is not None:  # like the controller: the mute switch shows in the status byte
            with self._lock:
                self.v.mic_muted = state.mic_mute
        self.output = state

    def reset_outputs(self) -> None:
        try:
            self.send(OutputState())
        except DeviceError:
            pass

    # calibration model --------------------------------------------------
    def _need_usb(self) -> None:
        if self.transport is not Transport.USB:
            raise DeviceError("Stick calibration needs the USB cable for now (safer while saving).")

    def _need_usb_unless_range(self) -> None:
        from ..device import bt_range_ok  # the real controller's rule (range over Bluetooth where tested)

        if not bt_range_ok():
            self._need_usb()

    def calib_center_begin(self) -> None:
        self._need_usb()
        if self.trap_refuse_calibration:
            raise DeviceError("Controller refused calibration step (1, 1, 1): reply 83010000")
        with self._lock:
            self._calib_samples = []

    def calib_center_sample(self) -> None:
        self._need_usb()
        with self._lock:
            if self._calib_samples is None:
                raise DeviceError("Controller refused calibration step (3, 1, 1): reply 83010100")
            self._calib_samples.append(dict(getattr(self, "_last_raw", {})))

    def calib_center_end(self) -> None:
        self._need_usb()
        with self._lock:
            samples, self._calib_samples = self._calib_samples or [], None
            for side in ("left", "right"):
                pts = [s[side] for s in samples if side in s]
                if pts:
                    mx = sum(p[0] for p in pts) / len(pts)
                    my = sum(p[1] for p in pts) / len(pts)
                    self._correction[side] = (128 - mx, 128 - my)

    def calib_range_begin(self) -> None:
        self._need_usb_unless_range()
        if self.trap_refuse_calibration:
            raise DeviceError("Controller refused calibration step (1, 1, 2): reply 83010000")
        with self._lock:
            self._range_track = {"left": [0.0, 0.0, 0.0, 0.0], "right": [0.0, 0.0, 0.0, 0.0]}

    def calib_range_end(self) -> None:
        self._need_usb_unless_range()
        with self._lock:
            track, self._range_track = self._range_track, None
            if track is None:
                raise DeviceError("Controller refused calibration step (2, 1, 2): reply 83010200")
            for side, (lo_x, hi_x, lo_y, hi_y) in track.items():
                def g(extreme: float) -> float:
                    reach = abs(extreme) / 127.5
                    return 1.0 if reach < 0.3 else min(1 / reach, 1.7)  # ignore if never pushed there
                self._gain[side] = (g(lo_x), g(hi_x), g(lo_y), g(hi_y))

    # finetune values model: centre value C ↔ centre correction (k ADC units per output count, fixed edges)
    _K = 1494 / 127.5

    def read_calibration_values(self) -> dict[str, int] | None:
        if self.trap_no_finetune:
            return None
        with self._lock:
            if getattr(self, "_written", None) is not None:
                return dict(self._written)  # like the real controller: reads back exactly what was written
            v: dict[str, int] = {}
            for side, (cx, cy) in self._correction.items():
                p = "L" if side == "left" else "R"
                gl, gr, gu, gd = self._gain[side]
                c_x, c_y = 2048 - cx * self._K, 2048 - cy * self._K
                v[p + "X"], v[p + "Y"] = int(round(c_x)), int(round(c_y))
                # edges reflect the range calibration (gain), like the real controller's stored range
                v[p + "L"] = int(round(c_x - 1494 / gl))
                v[p + "R"] = int(round(c_x + 1494 / gr))
                v[p + "T"] = int(round(c_y - 1494 / gu))
                v[p + "B"] = int(round(c_y + 1494 / gd))
            return v

    def write_calibration_values(self, values: dict[str, int]) -> None:  # USB or Bluetooth, like the real one
        with self._lock:
            for side in ("left", "right"):
                p = "L" if side == "left" else "R"
                self._correction[side] = ((2048 - values[p + "X"]) / self._K, (2048 - values[p + "Y"]) / self._K)
            self._written = dict(values)

    def nvs_status(self) -> cal.NvsStatus:
        return self._nvs

    def save_calibration_permanently(self) -> None:
        self._need_usb()
        if self.trap_fail_save:
            raise DeviceError("Saving the calibration failed. Keep the cable plugged in and try again.")
        with self._lock:
            self._saved_correction = dict(self._correction)
            self._saved_gain = dict(self._gain)
            SIM_NVM[self.scenario] = {"correction": dict(self._correction), "gain": dict(self._gain)}

    def reboot(self) -> None:
        """Like the real controller: it drops off USB; the app reconnects to a fresh boot with only the saved
        (permanent) calibration."""
        self._written = None
        self._alive = False

    def close(self) -> None:
        self.reset_outputs()

    def __enter__(self) -> SimDualSense:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
