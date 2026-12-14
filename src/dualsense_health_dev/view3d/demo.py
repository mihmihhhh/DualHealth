"""Standalone 3D viewer demo: no controller needed (never opens the USB device).

    uv run python -m dualsense_health_dev.view3d.demo                 # window + simulated input loop
    uv run python -m dualsense_health_dev.view3d.demo --ambient       # with the app's ambient space layer behind
    uv run python -m dualsense_health_dev.view3d.demo --light         # white stage
    uv run python -m dualsense_health_dev.view3d.demo --shots DIR # screenshots (default view, presets, posed, macro)
    uv run python -m dualsense_health_dev.view3d.demo --polish-shots DIR  # lights, triggers, mechanism, credit
    uv run python -m dualsense_health_dev.view3d.demo --bench [JSON] # CPU/fps/frame times: static, idle, active, hidden
    uv run python -m dualsense_health_dev.view3d.demo --colourway cosmic_red      # start in a colourway
    uv run python -m dualsense_health_dev.view3d.demo --cycle-colourways [S]      # switch colourway every S s (3)
    uv run python -m dualsense_health_dev.view3d.demo --colourway-shots DIR       # renders, switch cost, sheet, mp4

The simulated loop builds real ControllerState / OutputState objects (the app's own types) on a 40 s timeline that
touches every moving part, every light, every adaptive-trigger mode and both rumble motors, and feeds them through
view3d.state.StateAdapter exactly like the app will (60 Hz, latest snapshot only). The adaptive-trigger READBACK
(arm zone stepping ~12 ms per zone, status nibble, effect type) is simulated too, following PROJECT_NOTES
§25.6/§25.7; the real controller is what proves it.

Keys: 1-0 camera presets · Space pause/resume the simulation · I idle float · A auto-rotate (idle) · R reduced
motion · H test-mode highlight · M show the trigger mechanism · F trigger effects on/off · K credit mode · T theme ·
C recenter tilt · S stats in the title bar · W next colourway (Shift+W previous) · L next studio-light preset
(Shift+L previous). Option/Alt + drag on the view moves the studio light (Option + double-click: back to the preset).
G next controller light preset (Shift+G previous; lights/profiles.py drives the lightbar, player LEDs and mute LED,
evaluated every tick) · V next lightbar mode on the current preset · B player-LED brightness (high/medium/low) ·
O light profiles off (back to the simulation's own lights). Flags: --light-preset NAME, --cycle-light-presets S,
--light-profiles-record MP4, --light-profiles-shots DIR (§32.18).
"""

from __future__ import annotations

import argparse
import colorsys
import json
import math
import os
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QEventLoop, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication, QWidget

from dualsense_health.lights.profiles import DEFAULT_PRESET as DEFAULT_LIGHT_PRESET
from dualsense_health.lights.profiles import LIGHTBAR_MODES, LightDriver, LightFrame, LightProfile
from dualsense_health.lights.profiles import PRESETS as LIGHT_PRESETS
from dualsense_health.lights.profiles import evaluate as evaluate_lights
from dualsense_health.lights.profiles import with_mode as light_with_mode
from dualsense_health.protocol import trigger_effects as te
from dualsense_health.protocol.constants import ChargingState, Hat, Transport
from dualsense_health.protocol.input_report import Buttons, ControllerState, TouchPoint, TriggerFeedback
from dualsense_health.protocol.output_report import OutputState
from dualsense_health.ui.view3d.state import STUDIO_LIGHT_PRESETS, build_payload
from dualsense_health.ui.view3d.widget import PRESETS, DualSenseView3D, colourways

LOOP_S = 40.0
TAP_S = 0.12
ARM_S_PER_ZONE = 0.012  # the trigger motor arm moves ~12 ms per zone (PROJECT_NOTES §25.6)
# Readback effect type per mode byte: only the official modes are reported (§25.7)
_READBACK_TYPE = {te.MODE_FEEDBACK: 1, te.MODE_WEAPON: 2, te.MODE_VIBRATION: 3}


# ------------------------------------------------------------------------------------------------ simulation
def _tap(t: float, at: float, dur: float = TAP_S) -> bool:
    return at <= t < at + dur


def _hat(up: bool, down: bool, left: bool, right: bool) -> Hat:
    if up:
        return Hat.NE if right else Hat.NW if left else Hat.N
    if down:
        return Hat.SE if right else Hat.SW if left else Hat.S
    if left:
        return Hat.W
    if right:
        return Hat.E
    return Hat.RELEASED


def _squeeze(t: float, t0: float, rise: float, hold: float, fall: float) -> int:
    """Analog trigger 0..255: ease up over `rise`, hold, ease down over `fall` (0 outside)."""
    k = t - t0
    if k < 0 or k >= rise + hold + fall:
        return 0
    if k < rise:
        x = k / rise
    elif k < rise + hold:
        x = 1.0
    else:
        x = 1.0 - (k - rise - hold) / fall
    return int(255 * (0.5 - 0.5 * math.cos(math.pi * x)))


def trigger_zone(value: int) -> int:
    """Analog 0..255 -> the trigger's travel zone 0..9."""
    return min(9, value * 10 // 256)


def simulated_readback(block: bytes, value: int, t_on: float, t_off: float | None, t: float,
                       peak_zone: int = 0) -> TriggerFeedback:
    """What the controller would report for `block` (set at t_on, cleared at t_off) with the trigger at `value`.

    Arm: steps 9 -> start at ARM_S_PER_ZONE per zone, is pushed back by a trigger pressed past it, returns to 9 after
    the effect ends. Status (§25.7): Feedback/Vibration 0 before / 1 inside the zone; Weapon 0 before / 1 inside /
    2 after the break (`peak_zone` = the deepest zone since the squeeze began). Unofficial modes report nothing.
    """
    mode = block[0]
    active = t >= t_on and (t_off is None or t < t_off)
    tz = trigger_zone(value)
    fx = build_payload_fx(block)
    if not active or mode not in _READBACK_TYPE:
        since = t - (t_off if t_off is not None and t >= t_off else t_on)
        start = fx["start"] if mode in _READBACK_TYPE else 9
        arm = min(9, start + int(max(0.0, since) / ARM_S_PER_ZONE)) if t_off is not None and t >= t_off else 9
        return TriggerFeedback(arm, 0, 0)
    start, end = fx["start"], fx["end"]
    arm = max(start, 9 - int((t - t_on) / ARM_S_PER_ZONE))
    arm = max(arm, tz) if tz >= start else arm
    if mode == te.MODE_WEAPON:
        status = 0 if tz < start else 2 if peak_zone >= end else 1
    else:
        status = 1 if tz >= start else 0
    return TriggerFeedback(min(9, arm), status, _READBACK_TYPE[mode])


def build_payload_fx(block: bytes) -> dict:
    from dualsense_health.ui.view3d.state import decode_trigger_effect

    return decode_trigger_effect(block)


# The adaptive-trigger segment of the loop (26-40 s): (t_on, t_off, left block, right block)
TRIGGER_SEGMENTS = (
    (26.0, 29.6, te.feedback(3, 6), te.slope_feedback(0, 9, 1, 8)),  # resistance from zone 3 | brake pedal ramp
    (29.6, 33.6, te.off(), te.weapon(4, 7, 7)),  # gun: a wall, then the break (status 2 = fired)
    (33.6, 37.0, te.vibration(2, 6, 25), te.galloping(0, 9, 3, 6, 4)),  # machine-gun buzz | two-beat gallop
)


def _squeeze_peak(t: float, t0: float, rise: float, hold: float, fall: float) -> int:
    """The highest value of that squeeze so far (it rises monotonically, then holds at 255, then falls)."""
    k = t - t0
    if k < 0 or k >= rise + hold + fall:
        return 0
    return _squeeze(t, t0, rise, hold, fall) if k < rise else 255


def _trigger_sim(t: float) -> tuple[int, int, bytes, bytes, TriggerFeedback, TriggerFeedback]:
    """26-37 s: trigger values, effect blocks and the simulated readback."""
    l2 = r2 = peak = 0
    lb = rb = te.off()
    lfb = rfb = TriggerFeedback(9, 0, 0)
    for i, (on, off, lblock, rblock) in enumerate(TRIGGER_SEGMENTS):
        if not on <= t < off + 0.2:
            continue
        if i == 0:  # a slow squeeze of both, through the whole travel
            l2 = _squeeze(t, on + 0.5, 1.1, 0.4, 1.0)
            r2 = _squeeze(t, on + 0.7, 1.1, 0.4, 1.0)
        elif i == 1:  # R2: two shots (squeeze through the break, release)
            shots = ((on + 0.5, 0.55, 0.35, 0.4), (on + 2.2, 0.45, 0.3, 0.4))
            r2 = max(_squeeze(t, *s) for s in shots)
            peak = trigger_zone(max(_squeeze_peak(t, *s) for s in shots))
        else:  # hold both inside their zones so the buzz shows
            l2 = _squeeze(t, on + 0.4, 0.5, 1.8, 0.5)
            r2 = _squeeze(t, on + 0.6, 0.5, 1.6, 0.5)
        t_off = off if t >= off else None
        lb, rb = (lblock, rblock) if t < off else (te.off(), te.off())
        lfb = simulated_readback(lblock, l2, on, t_off, t)
        rfb = simulated_readback(rblock, r2, on, t_off, t, peak)
    return l2, r2, lb, rb, lfb, rfb


def simulate(t: float) -> tuple[ControllerState, OutputState]:
    """The scripted controller at time t (seconds, loops every LOOP_S)."""
    t %= LOOP_S
    # 0-4 s: face buttons, D-pad, bumpers, one after another
    seq = ["cross", "circle", "square", "triangle", "dpad_up", "dpad_right", "dpad_down", "dpad_left", "l1", "r1"]
    on = {name: _tap(t, 0.3 + 0.36 * i) for i, name in enumerate(seq)}
    on["dpad_up"] = on["dpad_up"] or _tap(t, 3.95, 0.25)  # a diagonal (up + right) at the end
    on["dpad_right"] = on["dpad_right"] or _tap(t, 3.95, 0.25)
    # 4-7 s: analog triggers, a full squeeze each, R2 half a second behind
    l2 = int(255 * max(0.0, math.sin(math.pi * (t - 4.0) / 2.2))) if 4.0 <= t < 6.2 else 0
    r2 = int(255 * max(0.0, math.sin(math.pi * (t - 4.6) / 2.2))) if 4.6 <= t < 6.8 else 0
    l2_zone = 9 - min(9, l2 // 26) if 4.0 <= t < 6.2 else 9
    # 7-11 s: left stick two circles, right stick the four corners; L3 / R3 clicks
    lx = ly = rx = ry = 128
    if 7.0 <= t < 11.0:
        a = (t - 7.0) / 2.0 * 2 * math.pi
        r = min(1.0, (t - 7.0) / 0.25, (11.0 - t) / 0.25)
        lx, ly = int(128 + 127 * r * math.cos(a)), int(128 + 127 * r * math.sin(a))
        corner = int((t - 7.0) / 0.9)
        if corner < 4 and (t - 7.0) % 0.9 < 0.6:
            cx, cy = ((-1, -1), (1, -1), (1, 1), (-1, 1))[corner]
            rx, ry = int(128 + 127 * 0.72 * cx), int(128 + 127 * 0.72 * cy)
    l3, r3 = _tap(t, 10.25, 0.2), _tap(t, 10.6, 0.2)
    # 11-14 s: two fingers on the touchpad, then a click of the pad
    f0 = TouchPoint(False, 0, 0, 0)
    f1 = TouchPoint(False, 1, 0, 0)
    if 11.0 <= t < 13.2:
        k = (t - 11.0) / 2.2
        f0 = TouchPoint(True, 5, int(150 + 1600 * k), int(300 + 300 * math.sin(k * 6.28)))
    if 11.8 <= t < 13.2:
        k = (t - 11.8) / 1.4
        f1 = TouchPoint(True, 6, int(1500 - 500 * k), int(900 - 700 * k))
    pad = _tap(t, 13.4, 0.18)
    # 14-16 s: Create, Options, PS, Mute
    small = {n: _tap(t, 14.1 + 0.4 * i, 0.15) for i, n in enumerate(("create", "options", "ps", "mute"))}
    # 21-24 s: tilt the controller (accelerometer), counts of 8192 per g
    roll = pitch = 0.0
    if 21.0 <= t < 24.0:
        k = (t - 21.0) / 3.0
        env = math.sin(math.pi * k)
        roll, pitch = 0.45 * env * math.sin(2 * math.pi * k * 1.5), 0.3 * env * math.cos(2 * math.pi * k)
    ax, ay, az = math.sin(roll), math.cos(roll) * math.cos(pitch), -math.cos(roll) * math.sin(pitch)
    accel = (int(ax * 8192), int(ay * 8192), int(az * 8192))

    buttons = Buttons(
        square=on["square"], cross=on["cross"], circle=on["circle"], triangle=on["triangle"],
        l1=on["l1"], r1=on["r1"], l2=l2 > 30, r2=r2 > 30, create=small["create"], options=small["options"],
        l3=l3, r3=r3, ps=small["ps"], touchpad=pad, mute=small["mute"],
        hat=_hat(on["dpad_up"], on["dpad_down"], on["dpad_left"], on["dpad_right"]),
    )  # fmt: skip
    state = ControllerState(
        transport=Transport.USB, left_x=lx, left_y=ly, right_x=rx, right_y=ry, l2=l2, r2=r2, seq=0,
        buttons=buttons, gyro_raw=(0, 0, 0), accel_raw=accel, sensor_timestamp=int(t * 1e6), touch=(f0, f1),
        battery_level=7, charging=ChargingState.DISCHARGING, headphones=False, mic_plugged=False,
        mic_muted=False, right_trigger_fb=TriggerFeedback(9, 0, 0), left_trigger_fb=TriggerFeedback(l2_zone, 0, 0),
        raw=b"",
    )  # fmt: skip

    # lights: lightbar steps through hues (one change every 1.3 s, not continuous, so the loop can rest),
    # player LEDs count 1-5 in 16-21 s, mute LED off / on / pulse, rumble left then right in 17-20 s
    step = int(t / 1.3)
    rgb = tuple(int(255 * c) for c in colorsys.hsv_to_rgb((step * 0.13) % 1.0, 0.85, 1.0))
    leds = 0b00100
    if 16.0 <= t < 21.0:
        n = 1 + int((t - 16.0) / 1.0)
        leds = (1 << min(n, 5)) - 1
    mute_led = 0 if t < 15.0 else 1 if t < 18.5 else 2 if t < 24.5 else 0
    rumble_l = 200 if 17.0 <= t < 18.2 else 0
    rumble_r = 160 if 18.6 <= t < 19.8 else 0
    # 26-37 s: adaptive triggers (Feedback / Slope, Weapon, Vibration / Galloping) with simulated readback;
    # 37-40 s: rumble ramps, left (big motor) then right (small motor)
    left_block = right_block = te.off()
    if 26.0 <= t < 37.2:
        l2, r2, left_block, right_block, lfb, rfb = _trigger_sim(t)
        state = replace(state, l2=l2, r2=r2, left_trigger_fb=lfb, right_trigger_fb=rfb,
                        buttons=replace(state.buttons, l2=l2 > 30, r2=r2 > 30))
    if 37.0 <= t < 38.6:
        rumble_l = int(220 * math.sin(math.pi * (t - 37.0) / 1.6))
    if 38.4 <= t < 40.0:
        rumble_r = int(180 * math.sin(math.pi * (t - 38.4) / 1.6))
    out = OutputState(lightbar=rgb, player_leds=leds, mute_led=mute_led, rumble_left=rumble_l, rumble_right=rumble_r,
                      left_trigger=left_block, right_trigger=right_block)
    return state, out


def trigger_pose(mode: str, theme: str = "dark") -> dict:
    """A frozen payload per adaptive-trigger mode, for screenshots: the effect on both triggers, L2/R2 pressed into
    it, the readback as the controller would report it."""
    blocks = {
        "feedback": (te.feedback(3, 6), te.slope_feedback(0, 9, 1, 8), 150, 170),
        "weapon": (te.weapon(3, 6, 5), te.weapon(4, 7, 7), 120, 235),
        "vibration": (te.vibration(2, 6, 25), te.galloping(0, 9, 3, 6, 4), 160, 150),
        "machine": (te.machine(1, 8, 3, 6, 30, 5), te.bow(1, 7, 7, 6), 170, 140),
    }[mode]
    lblock, rblock, l2, r2 = blocks
    lfb = simulated_readback(lblock, l2, 0.0, None, 5.0)
    rfb = simulated_readback(rblock, r2, 0.0, None, 5.0, peak_zone=9 if mode == "weapon" else 0)
    st = ControllerState(
        transport=Transport.USB, left_x=128, left_y=128, right_x=128, right_y=128, l2=l2, r2=r2, seq=0,
        buttons=Buttons(l2=True, r2=True), gyro_raw=(0, 0, 0), accel_raw=(0, 8192, 0), sensor_timestamp=0,
        touch=(TouchPoint(False, 0, 0, 0), TouchPoint(False, 1, 0, 0)), battery_level=7,
        charging=ChargingState.DISCHARGING, headphones=False, mic_plugged=False, mic_muted=False,
        right_trigger_fb=rfb, left_trigger_fb=lfb, raw=b"",
    )  # fmt: skip
    out = OutputState(lightbar=(0, 0, 255), player_leds=0b00100, left_trigger=lblock, right_trigger=rblock)
    return build_payload(st, out, theme=theme)


def continuous_motion(t: float) -> tuple[ControllerState, OutputState]:
    """Bench workload: left stick circling (1 turn / 1.6 s), right stick a figure 8, L2/R2 squeezing."""
    a = 2 * math.pi * t / 1.6
    st, _ = simulate(25.0)
    st = replace(st, left_x=int(128 + 120 * math.cos(a)), left_y=int(128 + 120 * math.sin(a)),
                 right_x=int(128 + 110 * math.sin(a)), right_y=int(128 + 80 * math.sin(2 * a)),
                 l2=int(127.5 + 127.5 * math.sin(2 * math.pi * t / 1.3)),
                 r2=int(127.5 + 127.5 * math.sin(2 * math.pi * t / 1.7 + 1)))
    return st, OutputState(lightbar=(0, 0, 255), player_leds=0b00100)


def posed_payload(theme: str = "dark") -> dict:
    """A frozen pose for screenshots: buttons held, sticks tilted, L2 half, two fingers, lights recoloured."""
    b = Buttons(cross=True, triangle=True, r1=True, l3=False, hat=Hat.E)
    st = ControllerState(
        transport=Transport.USB, left_x=40, left_y=60, right_x=200, right_y=210, l2=150, r2=255, seq=0, buttons=b,
        gyro_raw=(0, 0, 0), accel_raw=(0, 8192, 0), sensor_timestamp=0,
        touch=(TouchPoint(True, 1, 520, 380), TouchPoint(True, 2, 1420, 700)), battery_level=7,
        charging=ChargingState.DISCHARGING, headphones=False, mic_plugged=False, mic_muted=False,
        right_trigger_fb=TriggerFeedback(9, 0, 0), left_trigger_fb=TriggerFeedback(9, 0, 0), raw=b"",
    )  # fmt: skip
    out = OutputState(lightbar=(150, 40, 255), player_leds=0b11111, mute_led=1)
    return build_payload(st, out, theme=theme)


# ------------------------------------------------------------------------------------------------ window
class DemoWindow(QWidget):
    def __init__(self, theme: str = "dark", ambient: bool = False, run_sim: bool = True) -> None:
        super().__init__()
        self.setWindowTitle("DualSense 3D · demo (simulated controller)")
        self.theme = theme
        self.resize(1280, 800)
        self.bg = None
        if ambient:
            from dualsense_health.ui import theme as app_theme
            from dualsense_health.ui.ambient import AmbientStage

            app_theme._set_constants(theme)
            self.bg = AmbientStage(self)
        aa = os.environ.get("DSH_AA")  # bench A/B: "1"/"0" forces MSAA on/off (default: auto)
        self.view = DualSenseView3D(self, theme=theme, log=lambda m: print(m, flush=True),
                                    antialias=None if aa is None else aa if aa == "rt" else aa == "1")
        self.view.failed.connect(lambda why: print("3D FAILED:", why, flush=True))
        self.t0 = time.monotonic()
        self.sim_on = run_sim
        self.sim_t = 0.0
        self.replay: list | None = None  # recorded ControllerStates, played back at the UI rate (bench)
        self.continuous = False  # bench: guaranteed motion on every frame
        self.scenario = None  # stress bench: t -> (ControllerState, OutputState)
        self._replay_i = 0
        self._last = time.monotonic()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(1000 // 60)  # the hub's UI_HZ
        self.highlight = False
        self.mechanism = False
        self.trigger_fx = True
        self.credit_modes = ("button", "line", "hidden")
        self.credit_i = 0
        self.colourway_i = 0
        self.cw_timer: QTimer | None = None
        self.light_i = 0
        self.light_timer: QTimer | None = None
        # controller light profile (lights/profiles.py): None = the simulation's own lights
        self.light_driver: LightDriver | None = None
        self.light_preset_i = -1
        self._light_frame: LightFrame | None = None
        self._rest_state = None
        self.lp_timer: QTimer | None = None
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    # ------------------------------------------------------------------ controller light profiles (§32.18)
    def set_light_profile(self, profile: LightProfile | None) -> None:
        if profile is None:
            self.light_driver, self._light_frame = None, None
            self.view.adapter.light_anim = False
            return
        now = time.monotonic()
        if self.light_driver is None:
            self.light_driver = LightDriver(profile, now)
        else:
            self.light_driver.set_profile(profile, now)
        self._light_frame = None
        self.setWindowTitle(f"DualSense 3D · demo · lights {profile.name} · {profile.lightbar.mode}")

    def next_light_preset(self, step: int = 1) -> str:
        names = list(LIGHT_PRESETS)
        self.light_preset_i = (self.light_preset_i + step) % len(names)
        self.set_light_profile(LIGHT_PRESETS[names[self.light_preset_i]])
        return names[self.light_preset_i]

    def next_lightbar_mode(self) -> str:
        cur = self.light_driver.profile if self.light_driver else LIGHT_PRESETS[DEFAULT_LIGHT_PRESET]
        modes = LIGHTBAR_MODES
        mode = modes[(modes.index(cur.lightbar.mode) + 1) % len(modes)]
        self.set_light_profile(light_with_mode(cur, mode).with_(name=f"{cur.name.split('+')[0]}+{mode}"))
        return mode

    def next_led_brightness(self) -> str:
        cur = self.light_driver.profile if self.light_driver else LIGHT_PRESETS[DEFAULT_LIGHT_PRESET]
        order = ("high", "medium", "low")
        b = order[(order.index(cur.player_leds.brightness) + 1) % 3]
        self.set_light_profile(cur.with_(player_leds={"brightness": b}))
        return b

    def cycle_light_presets(self, seconds: float) -> None:
        self.lp_timer = QTimer(self)
        self.lp_timer.timeout.connect(self.next_light_preset)
        self.lp_timer.start(int(seconds * 1000))

    def _apply_lights(self, state, out: OutputState, now: float):
        """The profile's frame for `now` on top of the OutputState (exactly what the app will send the device)."""
        d = self.light_driver
        if d is None:
            return state, out
        f = d.tick(now)
        if f is not None:
            self._light_frame = f
        if self._light_frame is None:
            self._light_frame = evaluate_lights(d.profile, now - d.t0)
        if state is None:
            if self._rest_state is None:
                self._rest_state = simulate(25.0)[0]
            state = self._rest_state
        return state, out.with_(**self._light_frame.output_fields())

    def next_colourway(self, step: int = 1) -> str:
        names = colourways()
        self.colourway_i = (self.colourway_i + step) % len(names)
        name = names[self.colourway_i]
        self.view.set_colourway(name)
        self.setWindowTitle(f"DualSense 3D · demo · colourway {name}")
        return name

    def next_studio_light(self, step: int = 1) -> str:
        """Demo key L: the next studio-light preset (Shift+L previous)."""
        names = list(STUDIO_LIGHT_PRESETS)
        self.light_i = (self.light_i + step) % len(names)
        name = names[self.light_i]
        self.view.set_studio_light(preset=name)
        self.setWindowTitle(f"DualSense 3D · demo · studio light {name}")
        return name

    def set_studio_light(self, name: str) -> None:
        self.light_i = list(STUDIO_LIGHT_PRESETS).index(name)
        self.view.set_studio_light(preset=name)

    def cycle_studio_lights(self, seconds: float) -> None:
        """Switch to the next studio-light preset every `seconds` (demo flag --cycle-lights)."""
        self.light_timer = QTimer(self)
        self.light_timer.timeout.connect(self.next_studio_light)
        self.light_timer.start(int(seconds * 1000))

    def set_colourway(self, name: str) -> None:
        self.colourway_i = colourways().index(name)
        self.view.set_colourway(name)

    def cycle_colourways(self, seconds: float) -> None:
        """Switch to the next colourway every `seconds` (demo flag --cycle-colourways)."""
        self.cw_timer = QTimer(self)
        self.cw_timer.timeout.connect(self.next_colourway)
        self.cw_timer.start(int(seconds * 1000))

    def resizeEvent(self, e) -> None:  # noqa: N802
        if self.bg is not None:
            self.bg.setGeometry(self.rect())
        self.view.setGeometry(self.rect())

    def paintEvent(self, _e) -> None:  # noqa: N802
        if self.bg is None:
            QPainter(self).fillRect(self.rect(), QColor("#000000" if self.theme == "dark" else "#FFFFFF"))

    def tick(self) -> None:
        now = time.monotonic()
        pair = None
        if self.scenario is not None:
            pair = self.scenario(now - self.t0)
        elif self.continuous:
            pair = continuous_motion(now - self.t0)
        elif self.replay:
            pair = (self.replay[self._replay_i % len(self.replay)], OutputState())
            self._replay_i += 1
        elif self.sim_on:
            self.sim_t += now - self._last
            pair = simulate(self.sim_t)
        if self.light_driver is not None:
            pair = self._apply_lights(*(pair or (None, OutputState())), now)
            self.view.update_from(*pair, light_anim=self.light_driver.animated)
        elif pair is not None:
            self.view.update_from(*pair, light_anim=False)
        self._last = now

    def keyPressEvent(self, e) -> None:  # noqa: N802
        k = e.text().lower()
        if k.isdigit():
            i = (int(k) - 1) % 10
            self.view.set_preset(PRESETS[i])
        elif k == " ":
            self.sim_on = not self.sim_on
        elif k == "i":
            self.view.run("idleNow")
        elif k == "a":
            self.view.set_auto_rotate(True)
        elif k == "r":
            self.view.set_reduced_motion(True)
        elif k == "h":
            self.highlight = not self.highlight
            self.view.set_highlight(0.6 if self.highlight else 0)
        elif k == "m":
            self.mechanism = not self.mechanism
            self.view.set_mechanism(self.mechanism)
        elif k == "f":
            self.trigger_fx = not self.trigger_fx
            self.view.set_trigger_fx(self.trigger_fx)
        elif k == "k":
            self.credit_i = (self.credit_i + 1) % len(self.credit_modes)
            self.view.set_credit(self.credit_modes[self.credit_i])
        elif k == "t":
            self.theme = "light" if self.theme == "dark" else "dark"
            self.view.set_theme(self.theme)
            self.update()
        elif k == "c":
            self.view.recenter_tilt()
        elif k == "w":
            self.next_colourway(-1 if e.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1)
        elif k == "l":  # studio light presets (Option/Alt-drag on the view moves the light itself)
            self.next_studio_light(-1 if e.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1)
        elif k == "g":
            self.next_light_preset(-1 if e.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1)
        elif k == "v":
            self.next_lightbar_mode()
        elif k == "b":
            self.next_led_brightness()
        elif k == "o":
            self.set_light_profile(None)
        elif k == "s":
            self.view.stats(lambda s: self.setWindowTitle(f"DualSense 3D · {s.get('fps')} fps · "
                                                          f"{s.get('drawCalls')} calls · {s.get('avgRenderMs')} ms"),
                            reset=True)
        else:
            super().keyPressEvent(e)


# ------------------------------------------------------------------------------------------------ helpers
def wait(app: QApplication, seconds: float, until=None) -> bool:
    """Run the REAL Qt event loop for `seconds` (or until `until()`): QtWebEngine presents its frames on the GUI
    thread, so a busy-wait with sleeps here would itself drop frames (the first stress runs did)."""
    loop = QEventLoop()
    end = time.monotonic() + seconds

    def check() -> None:
        if time.monotonic() >= end or (until is not None and until()):
            loop.quit()

    tm = QTimer()
    tm.timeout.connect(check)
    tm.start(10 if until is not None else max(1, min(100, int(seconds * 1000))))
    loop.exec()
    tm.stop()
    _ = app
    return until() if until is not None else True


def js(view: DualSenseView3D, app: QApplication, code: str, timeout: float = 20.0):
    box: dict = {}
    view.page().runJavaScript(code, 0, lambda v: box.setdefault("v", v))
    wait(app, timeout, lambda: "v" in box)
    return box.get("v")


def js_async(view: DualSenseView3D, app: QApplication, promise_code: str, timeout: float = 30.0):
    js(view, app, f"window.__r = null; Promise.resolve({promise_code}).then(v => window.__r = JSON.stringify(v));")
    res: dict = {}

    def poll() -> bool:
        v = js(view, app, "window.__r", 2.0)
        if v:
            res["v"] = json.loads(v)
        return "v" in res

    end = time.monotonic() + timeout
    while time.monotonic() < end and not poll():
        wait(app, 0.1)
    return res.get("v")


def snap(view: DualSenseView3D, app: QApplication, w: int, h: int, path: Path, bg: str) -> bool:
    box: dict = {}
    view.snapshot(w, h, lambda img: box.setdefault("img", img))
    wait(app, 20, lambda: "img" in box)
    img: QImage | None = box.get("img")
    if img is None or img.isNull():
        print("snapshot failed:", path, flush=True)
        return False
    out = QImage(img.size(), QImage.Format.Format_RGB32)
    out.fill(QColor(bg))
    p = QPainter(out)
    p.drawImage(0, 0, img)
    p.end()
    path.parent.mkdir(parents=True, exist_ok=True)
    out.save(str(path))
    print("saved", path, flush=True)
    return True


def _dispose(app: QApplication, win: QWidget) -> None:
    from PySide6.QtCore import QEvent

    win.close()
    win.deleteLater()
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)  # processEvents() alone never deletes
    wait(app, 0.3)


# ------------------------------------------------------------------------------------------------ shots
def run_shots(app: QApplication, outdir: Path, theme: str) -> int:
    win = DemoWindow(theme=theme, run_sim=False)
    win.show()
    v = win.view
    if not wait(app, 60, lambda: v.is_ready):
        print("viewer never became ready", flush=True)
        return 1
    v.set_idle(False)
    bg = "#000000" if theme == "dark" else "#FFFFFF"
    W, H = 1600, 1000
    sfx = "" if theme == "dark" else "_light"
    # 1. default view at rest (firmware-blue lightbar, player 1 LED as the firmware shows it)
    st, _ = simulate(25.0)
    v.update_from(st, OutputState(lightbar=(0, 0, 255), player_leds=0b00100, mute_led=0))
    wait(app, 0.8)
    snap(v, app, W, H, outdir / f"01_default_studio{sfx}.png", bg)
    if theme != "dark":
        _dispose(app, win)
        return 0
    # 2. presets
    for i, name in enumerate(PRESETS):
        v.set_preset(name, animate=False)
        wait(app, 0.5)
        snap(v, app, W, H, outdir / f"02_preset_{i + 1:02d}_{name}.png", bg)
    # 3. posed frame, lights recoloured
    v.push(posed_payload(theme))
    v.set_preset("studio", animate=False)
    wait(app, 0.9)
    snap(v, app, W, H, outdir / "03_posed_lights_studio.png", bg)
    v.set_preset("front", animate=False)
    wait(app, 0.5)
    snap(v, app, W, H, outdir / "03_posed_lights_front.png", bg)
    v.set_preset("left_trigger", animate=False)
    wait(app, 0.5)
    snap(v, app, W, H, outdir / "03_posed_left_trigger_l2_half.png", bg)
    # 4. macros
    v.set_preset("macro_buttons", animate=False)
    wait(app, 0.5)
    snap(v, app, W, H, outdir / "04_macro_buttons_posed.png", bg)
    v.set_preset("macro_sticks", animate=False)
    wait(app, 0.5)
    snap(v, app, W, H, outdir / "04_macro_sticks_posed.png", bg)
    # 5. test-mode highlight
    v.set_preset("studio", animate=False)
    v.set_highlight(0.6)
    wait(app, 0.6)
    snap(v, app, W, H, outdir / "05_test_highlight.png", bg)
    v.set_highlight(0)
    # 6. the whole window over the ambient stage (proves the transparent canvas composes over the app's layer)
    _dispose(app, win)
    win2 = DemoWindow(theme=theme, ambient=True, run_sim=False)
    win2.resize(1280, 800)
    win2.show()
    if wait(app, 60, lambda: win2.view.is_ready):
        win2.view.set_idle(False)
        win2.view.push(posed_payload(theme))
        wait(app, 1.5)
        img = win2.grab().toImage()
        p = outdir / "06_window_over_ambient.png"
        img.save(str(p))
        print("saved", p, flush=True)
    _dispose(app, win2)
    return 0


# ------------------------------------------------------------------------------------------------ polish shots
# Exact camera poses (model metres): light close-ups, trigger views, the underside rim.
CLOSEUPS: dict[str, tuple[tuple[float, float, float], tuple[float, float, float]]] = {
    "touchpad_lights": ((0.0, 0.135, 0.075), (0.0, 0.016, -0.028)),
    "lightbar_macro": ((-0.075, 0.085, 0.01), (-0.03, 0.019, -0.036)),
    "player_leds_macro": ((0.0, 0.07, 0.035), (0.0, 0.022, -0.016)),
    "mute_macro": ((0.03, 0.07, 0.07), (0.0, 0.017, 0.008)),
    "top_edge": ((0.0, 0.06, -0.2), (0.0, 0.01, -0.03)),
    "triggers_back": ((0.0, -0.05, -0.26), (0.0, -0.008, -0.035)),
    "underside_low": ((0.17, -0.06, 0.25), (0.0, -0.012, 0.0)),
}
LIGHTS_ON = OutputState(lightbar=(0, 0, 255), player_leds=0b11111, mute_led=1)
LIGHTS_RED = OutputState(lightbar=(255, 40, 20), player_leds=0b00100, mute_led=1)


def contact_sheet(paths: list[Path], out: Path, cols: int = 4, thumb_w: int = 560, bg: str = "#0b0c0f") -> None:
    """Compose the shots into one labelled sheet (Qt only, no imaging dependency)."""
    from PySide6.QtGui import QFont

    imgs = [(p, QImage(str(p))) for p in paths if p.is_file()]
    imgs = [(p, im) for p, im in imgs if not im.isNull()]
    if not imgs:
        return
    th = max(int(thumb_w * im.height() / im.width()) for _, im in imgs)
    rows = (len(imgs) + cols - 1) // cols
    lab = 22
    sheet = QImage(cols * thumb_w, rows * (th + lab), QImage.Format.Format_RGB32)
    sheet.fill(QColor(bg))
    p = QPainter(sheet)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.setFont(QFont("Helvetica", 11))
    for i, (path, im) in enumerate(imgs):
        x, y = (i % cols) * thumb_w, (i // cols) * (th + lab)
        sc = im.scaledToWidth(thumb_w, Qt.TransformationMode.SmoothTransformation)
        p.drawImage(x, y + lab, sc)
        p.setPen(QColor("#9aa3b5"))
        p.drawText(x + 8, y + 16, path.stem)
    p.end()
    sheet.save(str(out))
    print("saved", out, flush=True)


def side_by_side(a: Path, b: Path, out: Path, labels: tuple[str, str] = ("before", "after")) -> None:
    from PySide6.QtGui import QFont

    ia, ib = QImage(str(a)), QImage(str(b))
    if ia.isNull() or ib.isNull():
        return
    h = max(ia.height(), ib.height())
    img = QImage(ia.width() + ib.width() + 8, h + 30, QImage.Format.Format_RGB32)
    img.fill(QColor("#0b0c0f"))
    p = QPainter(img)
    p.drawImage(0, 30, ia)
    p.drawImage(ia.width() + 8, 30, ib)
    p.setFont(QFont("Helvetica", 15))
    p.setPen(QColor("#c8cfdc"))
    p.drawText(12, 21, labels[0])
    p.drawText(ia.width() + 20, 21, labels[1])
    p.end()
    img.save(str(out))
    print("saved", out, flush=True)


def run_polish_shots(app: QApplication, outdir: Path) -> int:
    """Light close-ups, every adaptive-trigger mode, the mechanism view, the underside rim and the credit."""
    outdir.mkdir(parents=True, exist_ok=True)
    win = DemoWindow(theme="dark", run_sim=False)
    win.show()
    v = win.view
    if not wait(app, 60, lambda: v.is_ready):
        print("viewer never became ready", flush=True)
        return 1
    v.set_idle(False)
    W, H = 1400, 900
    bg = "#000000"
    shots: list[Path] = []

    def cam(name: str) -> None:
        pos, target = CLOSEUPS[name]
        v.run("camera", pos=list(pos), target=list(target))
        wait(app, 0.35)

    def shot(name: str) -> None:
        p = outdir / f"{name}.png"
        if snap(v, app, W, H, p, bg):
            shots.append(p)

    rest, _ = simulate(25.0)
    # 1. lights (dark stage)
    v.update_from(rest, LIGHTS_ON)
    wait(app, 0.6)
    for name in ("touchpad_lights", "lightbar_macro", "player_leds_macro", "mute_macro", "top_edge"):
        cam(name)
        shot(f"L_{name}")
    v.update_from(rest, LIGHTS_RED)
    wait(app, 0.6)
    cam("touchpad_lights")
    shot("L_touchpad_lights_red")
    # 2. rim on the underside (item 5)
    v.update_from(rest, OutputState(lightbar=(0, 0, 255), player_leds=0b00100))
    v.set_preset("back", animate=False)
    wait(app, 0.5)
    shot("R_underside_back")
    cam("underside_low")
    shot("R_underside_low")
    # 3. adaptive-trigger modes
    for mode in ("feedback", "weapon", "vibration", "machine"):
        v.push(trigger_pose(mode))
        wait(app, 0.9)
        cam("triggers_back")
        shot(f"T_{mode}_back")
        v.set_preset("left_trigger" if mode != "weapon" else "right_trigger", animate=False)
        wait(app, 0.4)
        shot(f"T_{mode}_{'right' if mode == 'weapon' else 'left'}")
    # the break flash: Weapon status 1 -> 2 ("fired")
    p = trigger_pose("weapon")
    v.push({**p, "r2_status": 1, "r2": 170})
    wait(app, 0.6)
    v.push({**p, "r2_status": 2, "r2": 235})
    wait(app, 0.07)
    shot("T_weapon_fired_flash")
    # 4. mechanism view (arms, or the arm ticks when the model has none) + zone scale
    v.push(trigger_pose("feedback"))
    v.set_mechanism(True)
    wait(app, 0.6)
    v.set_preset("right_trigger", animate=False)
    wait(app, 0.4)
    shot("M_mechanism_right")
    cam("triggers_back")
    shot("M_mechanism_back")
    v.set_mechanism(False)
    # 5. the credit (DOM overlay: grab the window, not the canvas)
    v.update_from(rest, OutputState(lightbar=(0, 0, 255), player_leds=0b00100))
    v.set_preset("studio", animate=False)
    v.run("creditOpen", on=True)
    wait(app, 0.8)
    for name, setup in (("C_credit_popover", None), ("C_credit_line", "line")):
        if setup:
            v.set_credit(setup)
            wait(app, 0.5)
        img = win.grab().toImage()
        path = outdir / f"{name}.png"
        img.save(str(path))
        shots.append(path)
        print("saved", path, flush=True)
    v.set_credit("button")
    v.set_theme("light")
    win.theme = "light"
    win.update()
    v.run("creditOpen", on=True)
    wait(app, 1.0)
    path = outdir / "C_credit_popover_light.png"
    win.grab().toImage().save(str(path))
    shots.append(path)
    print("saved", path, flush=True)
    _dispose(app, win)
    contact_sheet(shots, outdir / "contact_sheet.png")
    return 0


# ------------------------------------------------------------------------------------------------ owner feedback v4
# Fixed cameras (glTF metres) for the before/after evidence of the v4 feedback pass (PROJECT_NOTES §32.7).
FEEDBACK_CAMS: dict[str, tuple[tuple[float, float, float], tuple[float, float, float]]] = {
    "pair_45": ((0.0, 0.16, 0.105), (0.0, 0.02, -0.02)),          # face buttons + D-pad, ~45 deg
    "pair_grazing": ((0.0, 0.05, 0.125), (0.0, 0.02, -0.02)),         # both clusters, ~20 deg grazing
    "face_macro": ((0.072, 0.068, 0.045), (0.05, 0.022, -0.017)),
    "dpad_macro": ((-0.028, 0.068, 0.045), (-0.05, 0.022, -0.017)),
    "ps_macro": ((0.022, 0.05, 0.05), (0.0, 0.023, -0.002)),
    "create_corner": ((-0.075, 0.085, 0.01), (-0.03, 0.019, -0.036)),
    "options_corner": ((0.075, 0.085, 0.01), (0.03, 0.019, -0.036)),
    "top_edge_corner": ((-0.06, 0.06, -0.14), (-0.02, 0.012, -0.04)),
    "triggers_back": CLOSEUPS["triggers_back"],                       # = the owner's box (a) shot (T_weapon_back)
    "mute_macro": CLOSEUPS["mute_macro"],
    "player_leds_macro": CLOSEUPS["player_leds_macro"],
    "l2_side": ((-0.17, -0.005, -0.06), (-0.05, -0.006, -0.045)),         # L2 straight from the side
}


def run_feedback_shots(app: QApplication, outdir: Path, only: str = "") -> int:
    """Before/after set for the owner's v4 feedback (same cameras, same payloads for any model/viewer version).
    only: comma list of groups (gloss, ps, lightbar, rear, triggers, mute, leds, travel); empty = all."""
    outdir.mkdir(parents=True, exist_ok=True)
    groups = set(only.split(",")) if only else {"gloss", "ps", "lightbar", "rear", "triggers", "mute", "leds", "travel"}
    win = DemoWindow(theme="dark", run_sim=False)
    win.show()
    v = win.view
    if not wait(app, 60, lambda: v.is_ready):
        print("viewer never became ready", flush=True)
        return 1
    v.set_idle(False)
    W, H = 1400, 900
    rest, _ = simulate(25.0)
    lights = OutputState(lightbar=(0, 0, 255), player_leds=0b00100, mute_led=1)

    def payload(out: OutputState = lights, **kw) -> dict:
        p = build_payload(rest, out, theme="dark")
        p.update({k: v_ for k, v_ in kw.items() if k != "buttons"})
        if "buttons" in kw:
            p["buttons"] = {**p["buttons"], **kw["buttons"]}
        return p

    def cam(name: str) -> None:
        pos, target = FEEDBACK_CAMS[name]
        v.run("camera", pos=list(pos), target=list(target))
        wait(app, 0.35)

    def shot(name: str) -> None:
        snap(v, app, W, H, outdir / f"{name}.png", "#000000")

    v.push(payload())
    wait(app, 0.8)
    if "gloss" in groups:
        for c in ("pair_45", "pair_grazing", "face_macro", "dpad_macro"):
            cam(c)
            shot(f"gloss_{c}")
    if "ps" in groups:
        cam("ps_macro")
        shot("ps_rest")
        v.push(payload(buttons={"ps": True}))
        wait(app, 0.5)
        shot("ps_pressed")
        v.push(payload())
        wait(app, 0.4)
    if "lightbar" in groups:
        for c in ("create_corner", "options_corner", "top_edge_corner"):
            cam(c)
            shot(f"lightbar_{c}")
    if "rear" in groups:
        cam("triggers_back")
        shot("rear_edge_box_a")
    if "triggers" in groups:
        v.push(payload())
        wait(app, 0.6)
        for side in ("left", "right"):
            v.set_preset(f"{side}_trigger", animate=False)
            wait(app, 0.4)
            shot(f"trig_{side}_no_effect")
        p = trigger_pose("feedback")
        v.push(p)
        wait(app, 0.9)
        for side in ("left", "right"):
            v.set_preset(f"{side}_trigger", animate=False)
            wait(app, 0.4)
            shot(f"trig_{side}_feedback")
        v.push(trigger_pose("weapon"))
        wait(app, 0.9)
        v.set_preset("right_trigger", animate=False)
        wait(app, 0.4)
        shot("trig_right_weapon")
        v.set_mechanism(True)
        wait(app, 0.6)
        shot("trig_right_mechanism")             # = the owner's box (b) shot (M_mechanism_right)
        v.set_mechanism(False)
        v.push(payload())
        wait(app, 0.6)
    if "mute" in groups:
        cam("mute_macro")
        shot("mute_on")
    if "travel" in groups:
        cam("l2_side")
        for pct in (0, 50, 100):
            v.push(payload(l2=round(255 * pct / 100), buttons={"l2": pct > 0}))
            wait(app, 0.6)
            shot(f"l2_travel_{pct:03d}")
        v.push(payload())
        wait(app, 0.5)
    if "leds" in groups:
        # pattern change 00100 -> 11011 -> 01010: frames ~every 40 ms + the per-frame intensity trace from the viewer
        cam("player_leds_macro")
        v.push(payload(OutputState(lightbar=(0, 0, 255), player_leds=0b00100, mute_led=1)))
        wait(app, 0.6)
        js(v, app, "window.dsh.ledTrace && window.dsh.ledTrace(true)")
        seq = []
        for k, mask in enumerate((0b11011, 0b01010)):
            v.push(payload(OutputState(lightbar=(0, 0, 255), player_leds=mask, mute_led=1)))
            t0 = time.monotonic()
            for i in range(8):
                p = outdir / f"leds_seq{k}_{i}.png"
                snap(v, app, 900, 520, p, "#000000")
                seq.append({"file": p.name, "t_ms": round((time.monotonic() - t0) * 1000)})
            wait(app, 0.4)
        trace = js(v, app, "JSON.stringify(window.dsh.ledTrace ? window.dsh.ledTrace(false) : null)")
        data = {"frames": seq, "trace": json.loads(trace) if trace else None}
        (outdir / "leds_trace.json").write_text(json.dumps(data))
    _dispose(app, win)
    return 0


# ------------------------------------------------------------------------------------------------ bench
def _tree():
    import psutil

    me = psutil.Process()
    procs = [me] + [c for c in me.children(recursive=True) if "QtWebEngine" in (c.name() or "")]
    return procs


def _cpu_snapshot():
    out = {}
    for p in _tree():
        try:
            t = p.cpu_times()
            out[p.pid] = (p.name(), t.user + t.system)
        except Exception:  # noqa: BLE001
            pass
    return out


def _gpu_util() -> int | None:
    try:
        s = subprocess.run(["ioreg", "-r", "-d", "1", "-w", "0", "-c", "IOAccelerator"], capture_output=True,
                           text=True, timeout=3).stdout
        i = s.find('"Device Utilization %"=')
        return int(s[i + 23 : i + 26].split(",")[0].strip("}")) if i >= 0 else None
    except Exception:  # noqa: BLE001
        return None


def measure(app: QApplication, win: DemoWindow, seconds: float, label: str) -> dict:
    import threading

    v = win.view
    js(v, app, "JSON.stringify(dsh.stats(true))")
    js(v, app, "JSON.stringify(dsh.frameStats(true))")
    c0, w0 = _cpu_snapshot(), time.monotonic()
    gpu: list[int] = []
    stop = threading.Event()

    def sample_gpu() -> None:  # ioreg takes tens of ms: never on the GUI thread (it would drop frames itself)
        while not stop.wait(1.0):
            g = _gpu_util()
            if g is not None:
                gpu.append(g)

    th = threading.Thread(target=sample_gpu, daemon=True)
    th.start()
    wait(app, seconds)
    stop.set()
    c1, w1 = _cpu_snapshot(), time.monotonic()
    wall = w1 - w0
    per = {}
    for pid, (name, t1) in c1.items():
        t0 = c0.get(pid, (name, t1))[1]
        key = "app (python + Qt)" if pid == os.getpid() else name
        per[key] = per.get(key, 0.0) + (t1 - t0) / wall * 100
    s = json.loads(js(v, app, "JSON.stringify(dsh.stats(true))") or "{}")
    fs = json.loads(js(v, app, "JSON.stringify(dsh.frameStats(true))") or "{}")
    res = {
        "phase": label,
        "seconds": round(wall, 1),
        "cpu_total_pct_of_one_core": round(sum(per.values()), 1),
        "cpu_by_process": {k: round(x, 1) for k, x in per.items()},
        "frames": s.get("frames"),
        "fps": s.get("fps"),
        # pacing WHILE animating (consecutive frames where the first asked for the second): the real frame rate
        "fps_while_animating": fs.get("fpsWhileAnimating"),
        "frame_ms_p50_p95_p99_max": [fs.get("p50"), fs.get("p95"), fs.get("p99"), fs.get("max")],
        "dropped_frames": fs.get("dropped"),
        "dropped_pct": fs.get("droppedPct"),
        "frame_interval_hist_ms": fs.get("hist"),
        "js_work_ms_p50_p95_max": [fs.get("workP50"), fs.get("workP95"), fs.get("workMax")],
        # worst late frames: [interval ms, JS work of the frame before, JS work of the late frame]
        "worst": fs.get("worst"),
        "resume_ms": fs.get("resumeMs") or None,
        "avg_render_submit_ms": s.get("avgRenderMs"),
        "draw_calls": s.get("drawCalls"),
        "triangles": s.get("triangles"),
        "canvas": s.get("canvas"),
        "system_gpu_util_pct_median": sorted(gpu)[len(gpu) // 2] if gpu else None,
    }
    print(json.dumps(res), flush=True)
    return res


def _resting_recording() -> list:
    """The owner's real controller lying still (recordings/smoke-idle.dsr), sampled at the hub's 60 Hz."""
    from dualsense_health.protocol.input_report import parse_input_report
    from dualsense_health.sim.device import load_recording

    path = Path(__file__).resolve().parents[3] / "recordings" / "smoke-idle.dsr"
    if not path.is_file():
        return []
    out, nxt = [], 0.0
    for t, raw in load_recording(str(path)):
        if t >= nxt:
            out.append(parse_input_report(raw, verify_crc=False))
            nxt = t + 1 / 60
    return out


# ------------------------------------------------------------------------------------------------ stress
MASH_KEYS = ("cross", "circle", "square", "triangle", "l1", "r1", "options", "create", "touchpad", "l3", "r3")
FX_CYCLE = (
    ("feedback", te.feedback(3, 6), te.slope_feedback(0, 9, 1, 8)),
    ("weapon", te.weapon(3, 6, 5), te.weapon(4, 7, 7)),
    ("vibration", te.vibration(2, 6, 25), te.vibration(1, 8, 60)),
    ("galloping", te.galloping(0, 9, 3, 6, 4), te.machine(1, 8, 3, 6, 30, 5)),
    ("bow", te.bow(1, 7, 7, 6), te.multiple_position_feedback([0, 2, 4, 6, 8, 8, 6, 4, 2, 0])),
)


def _hash01(i: int) -> float:
    return ((i * 2654435761) & 0xFFFFFFFF) / 0xFFFFFFFF


def mash_buttons(t: float, period: float = 0.045) -> dict[str, bool]:
    """Several buttons at once: a new chord of 2-4 keys every `period` s (+ a D-pad direction), deterministic."""
    i = int(t / period)
    n = 2 + int(_hash01(i) * 3)
    keys = {MASH_KEYS[int(_hash01(i * 7 + k) * len(MASH_KEYS))] for k in range(n)}
    on = {k: k in keys for k in MASH_KEYS}
    d = int(_hash01(i * 13) * 9)  # 0-7 = a direction (incl. diagonals), 8 = none
    on["hat"] = d
    return on


def _stress_state(t: float, *, mash: bool = False, analog: bool = False, lights: bool = False,
                  fx: bool = False) -> tuple[ControllerState, OutputState]:
    st, _ = simulate(25.0)
    out = OutputState(lightbar=(0, 0, 255), player_leds=0b00100)
    if analog:
        st, _ = continuous_motion(t)
    if mash:
        m = mash_buttons(t)
        hat = Hat(m["hat"]) if m["hat"] < 8 else Hat.RELEASED
        st = replace(st, buttons=replace(st.buttons, **{k: m[k] for k in MASH_KEYS}, hat=hat))
    if lights:
        rgb = tuple(int(255 * c) for c in colorsys.hsv_to_rgb((t / 3.0) % 1.0, 0.9, 1.0))  # a new colour every tick
        leds = (0b00001, 0b00011, 0b00111, 0b01111, 0b11111, 0b10101, 0b01010)[int(t / 0.15) % 7]
        out = replace(out, lightbar=rgb, player_leds=leds, mute_led=int(t / 0.6) % 3)
    if fx:
        k = int(t / 1.2) % len(FX_CYCLE)
        _, lblock, rblock = FX_CYCLE[k]
        t_on = int(t / 1.2) * 1.2
        l2 = _squeeze(t, t_on + 0.05, 0.4, 0.4, 0.3) if not analog else st.l2
        r2 = _squeeze(t, t_on + 0.15, 0.35, 0.35, 0.3) if not analog else st.r2
        peak = 9 if (t - t_on) > 0.5 else 0
        lfb = simulated_readback(lblock, l2, t_on, None, t)
        rfb = simulated_readback(rblock, r2, t_on, None, t, peak_zone=peak)
        st = replace(st, l2=l2, r2=r2, left_trigger_fb=lfb, right_trigger_fb=rfb)
        out = replace(out, left_trigger=lblock, right_trigger=rblock,
                      rumble_left=int(110 + 100 * math.sin(t * 2.1)), rumble_right=int(90 + 80 * math.sin(t * 3.3 + 1)))
    return st, out


class Orbiter:
    """Continuous orbit drag through REAL Qt mouse events (the same path a user's drag takes into Chromium), at
    ~125 Hz: press in the middle, then sweep left/right and a little up/down."""

    def __init__(self, app: QApplication, view: DualSenseView3D, amp_px: float = 260, period_s: float = 3.0) -> None:
        self.app, self.view = app, view
        self.amp, self.period = amp_px, period_s
        self.timer = QTimer()
        self.timer.setInterval(8)
        self.timer.timeout.connect(self._move)
        self.t0 = 0.0
        self.down = False

    def _target(self):
        return self.view.focusProxy() or self.view

    def _send(self, kind, x: float, y: float, button, buttons) -> None:
        from PySide6.QtCore import QEvent, QPointF
        from PySide6.QtGui import QMouseEvent

        w = self._target()
        local = QPointF(x, y)
        glob = QPointF(w.mapToGlobal(local.toPoint()))
        ev = QMouseEvent({"press": QEvent.Type.MouseButtonPress, "move": QEvent.Type.MouseMove,
                          "release": QEvent.Type.MouseButtonRelease}[kind], local, glob, button, buttons,
                         Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(w, ev)

    def _pos(self, t: float) -> tuple[float, float]:
        w = self._target()
        cx, cy = w.width() / 2, w.height() / 2
        return (cx + self.amp * math.sin(2 * math.pi * t / self.period),
                cy + 0.23 * self.amp * math.sin(2 * math.pi * t / (0.73 * self.period)))

    def start(self) -> None:
        self.t0 = time.monotonic()
        x, y = self._pos(0.0)
        self._send("press", x, y, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
        self.down = True
        self.timer.start()

    def _move(self) -> None:
        x, y = self._pos(time.monotonic() - self.t0)
        self._send("move", x, y, Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton)

    def stop(self) -> None:
        self.timer.stop()
        if self.down:
            x, y = self._pos(time.monotonic() - self.t0)
            self._send("release", x, y, Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton)
            self.down = False


def _resizer(win: QWidget):
    sizes = ((1280, 800), (1000, 680), (1440, 900), (900, 900))
    k = {"i": 0}

    def step() -> None:
        k["i"] += 1
        win.resize(*sizes[k["i"] % len(sizes)])

    return step


def _hide_show(win: QWidget, shown_s: float = 1.1, hidden_s: float = 0.4):
    ph = {"vis": True, "t": time.monotonic()}

    def step() -> None:
        now = time.monotonic()
        if ph["vis"] and now - ph["t"] > shown_s:
            win.hide()
            ph.update(vis=False, t=now)
        elif not ph["vis"] and now - ph["t"] > hidden_s:
            win.show()
            ph.update(vis=True, t=now)

    return step


def run_stress(app: QApplication, win: DemoWindow, seconds: float) -> list[dict]:
    """The owner's "no lag anywhere" scenarios (OWNER_ADDENDUM_2). Each returns frame-time p50/p95/p99/max and
    dropped frames; any interval over ~20 ms is a hitch to explain."""
    v = win.view
    v.set_idle(False)
    win.sim_on = win.continuous = False
    orbit = Orbiter(app, v)
    out: list[dict] = []
    presets = [p for p in PRESETS if not p.startswith("macro")]
    timers: list[QTimer] = []

    def every(ms: int, fn) -> None:
        tm = QTimer()
        tm.timeout.connect(fn)
        tm.start(ms)
        timers.append(tm)

    def stop_all() -> None:
        for tm in timers:
            tm.stop()
        timers.clear()
        orbit.stop()

    def preset_cycler():
        k = {"i": 0}

        def nxt() -> None:
            k["i"] += 1
            v.set_preset(presets[k["i"] % len(presets)])

        return nxt

    def cam_before() -> list:
        return json.loads(js(v, app, "JSON.stringify(dsh._debug.camera.position.toArray())") or "[]")

    scenarios = [
        ("orbit drag while mashing 2-4 buttons + D-pad (chord every 45 ms)", dict(mash=True), True, None),
        ("both sticks circling + both triggers sweeping", dict(analog=True), False, None),
        ("live light recolouring (lightbar every tick, player LEDs, mute)", dict(lights=True), False, None),
        ("trigger effects cycling (all modes, readback, weapon fire) + rumble", dict(fx=True), False, None),
        ("preset fly-tos every 0.35 s (interrupted mid-flight) while sticks/triggers move",
         dict(analog=True), False, ("presets", 350)),
        ("EVERYTHING: orbit + mash + sticks/triggers + lights + fx/rumble + fly-tos",
         dict(mash=True, analog=True, lights=True, fx=True), True, ("presets", 900)),
        ("resize every 0.5 s while sticks/triggers move", dict(analog=True), False, ("resize", 500)),
        ("hide 0.4 s / show 1.1 s cycles while sticks/triggers move", dict(analog=True), False, ("hideshow", 0)),
    ]
    # control: the same input + loop + compositing, but an EMPTY scene is drawn. Frames this loses are the system's
    # (GPU shared with other apps, WindowServer), not the viewer's; compare each scenario against it.
    win.scenario = lambda t: _stress_state(t, analog=True)
    v.run("benchEmpty", on=True)
    wait(app, 0.5)
    out.append(measure(app, win, seconds, "STRESS control: sticks/triggers moving, EMPTY scene (system baseline)"))
    v.run("benchEmpty", on=False)
    only = os.environ.get("DSH_STRESS_ONLY")  # e.g. "1,4": run a subset (indices into the list above)
    if only:
        scenarios = [sc for i, sc in enumerate(scenarios) if str(i) in only.split(",")]
    for label, kw, drag, extra in scenarios:
        v.set_preset("studio", animate=False)
        win.scenario = lambda t, kw=kw: _stress_state(t, **kw)
        wait(app, 0.8)
        c0 = cam_before()
        if drag:
            orbit.start()
        if extra and extra[0] == "presets":
            every(extra[1], preset_cycler())
        elif extra and extra[0] == "resize":
            every(extra[1], _resizer(win))
        elif extra and extra[0] == "hideshow":
            every(20, _hide_show(win))
        res = measure(app, win, seconds, f"STRESS {label}")
        stop_all()
        if not win.isVisible():
            win.show()
        win.resize(1280, 800)
        if drag:
            res["camera_moved_m"] = round(math.dist(c0, cam_before()), 3) if c0 else None
        out.append(res)
    win.scenario = None
    v.set_preset("studio", animate=False)
    wait(app, 0.5)
    return out


# ------------------------------------------------------------------------------------------------ recording
_REC_START = """
(() => {
  // opaque black like the window behind it: the encoder drops alpha, which would un-premultiply the faint pool
  dsh._debug.renderer.setClearColor(0x000000, 1);
  const c = dsh._debug.renderer.domElement, chunks = [];
  const type = ["video/webm;codecs=vp8", "video/webm;codecs=vp9", "video/webm"] // vp8: the cheapest encoder
    .find((t) => MediaRecorder.isTypeSupported(t));
  const rec = new MediaRecorder(c.captureStream(60), { mimeType: type, videoBitsPerSecond: 5e6 });
  rec.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); };
  rec.onstop = () => {
    const r = new FileReader();
    r.onload = () => { window.__vid = r.result.split(",")[1]; };
    r.readAsDataURL(new Blob(chunks, { type }));
  };
  window.__vid = null; window.__rec = rec; rec.start(500);
  return type;
})()
"""


def run_record(app: QApplication, out_mp4: Path, seconds: float = 16.0, size: tuple[int, int] = (1024, 640),
               cycle_s: float | None = None, presses: bool = True) -> int:
    """A screen recording of the demo loop (canvas frames as presented: captureStream(60) + MediaRecorder), rotating
    and pressing at once, converted to H.264 mp4 at 60 fps with ffmpeg (frames are never invented: a repeated frame
    in the mp4 is a frame the viewer did not draw). The recorder reads every frame back from the GPU and encodes it in
    the page, which itself costs frames: the window is a little smaller than the bench's and the encoder is VP8.
    Canvas only (never a screen capture: that would record whatever else is on the screen).
    cycle_s: also switch to the next colourway every cycle_s seconds (the colourway film, §32.8)."""
    import base64
    import shutil

    win = DemoWindow(run_sim=False)
    win.resize(*size)
    win.show()
    v = win.view
    if not wait(app, 60, lambda: v.is_ready):
        print("viewer never became ready", flush=True)
        return 1
    v.set_idle(False)
    v.set_preset("studio", animate=False)
    win.sim_on, win.sim_t = False, 0.0
    wait(app, 1.0)
    js(v, app, "JSON.stringify(dsh.frameStats(true))")
    mime = js(v, app, _REC_START)
    orbit = Orbiter(app, v, amp_px=150, period_s=7.0)
    win.sim_on = presses  # the scripted loop: face buttons, D-pad, bumpers, triggers, sticks, touch, lights, LEDs
    if not presses:
        lights = OutputState(lightbar=(0, 60, 255), player_leds=0b00100, mute_led=0)
        v.push(build_payload(simulate(25.0)[0], lights, theme="dark"))
    orbit.start()
    if cycle_s:
        win.set_colourway(colourways()[0])
        win.cycle_colourways(cycle_s)
    wait(app, seconds)
    orbit.stop()
    if win.cw_timer:
        win.cw_timer.stop()
    win.sim_on = False
    fs = json.loads(js(v, app, "JSON.stringify(dsh.frameStats(true))") or "{}")
    js(v, app, "window.__rec.stop(); 1")
    wait(app, 20, lambda: bool(js(v, app, "window.__vid ? 1 : 0", 2.0)))
    n = int(js(v, app, "window.__vid.length") or 0)
    parts = [js(v, app, f"window.__vid.slice({i}, {i + 4_000_000})", 20.0) or "" for i in range(0, n, 4_000_000)]
    raw = base64.b64decode("".join(parts))
    _dispose(app, win)
    webm = out_mp4.with_suffix(".webm")
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    webm.write_bytes(raw)
    print(f"recorded {len(raw) / 1e6:.1f} MB {mime}; while recording: {fs.get('fpsWhileAnimating')} fps, "
          f"p50/p95/p99 {fs.get('p50')}/{fs.get('p95')}/{fs.get('p99')} ms, dropped {fs.get('dropped')}", flush=True)
    ff = shutil.which("ffmpeg")
    if not ff:
        print("ffmpeg not found: kept", webm, flush=True)
        return 0
    r = subprocess.run([ff, "-y", "-loglevel", "error", "-i", str(webm), "-vf", "fps=60", "-c:v", "libx264",
                        "-pix_fmt", "yuv420p", "-crf", "18", "-preset", "medium", "-movflags", "+faststart",
                        str(out_mp4)], capture_output=True, text=True)
    if r.returncode != 0:
        print("ffmpeg failed:", r.stderr[-400:], flush=True)
        return 1
    webm.unlink()
    print("saved", out_mp4, flush=True)
    (out_mp4.with_suffix(".json")).write_text(json.dumps({"seconds": seconds, "mime": mime, "frame_stats": fs},
                                                         indent=1))
    return 0


def _colourway_label(name: str) -> str:
    from dualsense_health.ui.view3d.widget import COLOURWAY_DIR

    try:
        return json.loads((COLOURWAY_DIR / f"{name}.json").read_text()).get("label", name).split(" (the shipped")[0]
    except (OSError, ValueError):
        return name


def colourway_sheet(rows: list[tuple[str, list[Path]]], out: Path, cols: int = 5, cell_w: int = 480,
                    bg: str = "#0b0c0f") -> None:
    """Labelled sheet: one cell per colourway (its label on top, its shots stacked below), saved as JPEG."""
    from PySide6.QtGui import QFont

    cells = [(lab, [QImage(str(p)) for p in ps if p.is_file()]) for lab, ps in rows]
    cells = [(lab, [im for im in ims if not im.isNull()]) for lab, ims in cells if ims]
    if not cells:
        return
    ih = max(int(cell_w * im.height() / im.width()) for _, ims in cells for im in ims)
    lab_h = 30
    per = max(len(ims) for _, ims in cells)
    ch = lab_h + per * ih
    nrows = (len(cells) + cols - 1) // cols
    sheet = QImage(cols * cell_w, nrows * ch, QImage.Format.Format_RGB32)
    sheet.fill(QColor(bg))
    p = QPainter(sheet)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    f = QFont("Helvetica", 15)
    f.setBold(True)
    p.setFont(f)
    for i, (lab, ims) in enumerate(cells):
        x, y = (i % cols) * cell_w, (i // cols) * ch
        p.setPen(QColor("#d7dbe3"))
        p.drawText(x + 10, y + 21, lab)
        for j, im in enumerate(ims):
            p.drawImage(x, y + lab_h + j * ih, im.scaledToWidth(cell_w, Qt.TransformationMode.SmoothTransformation))
    p.end()
    sheet.save(str(out), "JPG", 86)
    print("saved", out, f"{sheet.width()}x{sheet.height()}", flush=True)


FRAME_KEYS = ("fpsWhileAnimating", "p50", "p95", "p99", "max", "dropped", "workP95", "workMax", "worst")


def run_colourway_shots(app: QApplication, outdir: Path, record: bool = True) -> int:
    """Colourway evidence (PROJECT_NOTES §32.8): per colourway a 3/4 hero, a front view, face-button + PS macros (same
    cameras, dark stage, lights on), the switch cost measured first, while the model moves (each switch eased, twice
    round: cold = first use of each preset in the page, warm = again), a labelled contact sheet
    and a canvas-only mp4."""
    outdir.mkdir(parents=True, exist_ok=True)
    names = colourways()
    errors: list[str] = []
    win = DemoWindow(theme="dark", run_sim=False)
    page_log = win.view.page()._log

    def log(m: str) -> None:
        if m.startswith("js ") and ("Error" in m or "Warning" in m):
            errors.append(m)
        page_log(m)

    win.view.page()._log = log
    win.show()
    v = win.view
    if not wait(app, 60, lambda: v.is_ready):
        print("viewer never became ready", flush=True)
        return 1
    v.set_idle(False)
    W, H = 1400, 900
    lights = OutputState(lightbar=(0, 60, 255), player_leds=0b00100, mute_led=1)
    v.push(build_payload(simulate(25.0)[0], lights, theme="dark"))
    wait(app, 0.8)
    v.set_preset("studio", animate=False)  # the look as loaded (no preset applied yet): compared with hero_white
    wait(app, 0.6)
    snap(v, app, W, H, outdir / "_work" / "load_state_hero.png", "#000000")
    # switch cost, live: continuous stick/trigger motion, an eased switch every 1.2 s, frame stats per switch
    v.set_preset("studio", animate=False)
    win.continuous = True
    wait(app, 1.0)
    switches = []
    for rnd in ("cold", "warm"):
        for name in names[1:] + names[:1]:  # cold = the first time each preset is used in this page
            js(v, app, "JSON.stringify(dsh.frameStats(true))")
            win.set_colourway(name)
            wait(app, 1.2)
            fs = json.loads(js(v, app, "JSON.stringify(dsh.frameStats(true))") or "{}")
            cs = json.loads(js(v, app, "JSON.stringify(dsh.colourwayStats())") or "{}")
            switches.append({"round": rnd, "to": name, "colourway": cs, "frames": {
                k: fs.get(k) for k in FRAME_KEYS}})
            last = cs.get("last") or {}
            print(f"switch {rnd:4} -> {name:16} sync prep {last.get('prepMs')} ms, compile(sync) "
                  f"{last.get('compileSyncMs')} ms, swap {last.get('swapMs')} ms, new programs {last.get('fresh')}; "
                  f"frames {fs.get('fpsWhileAnimating')} fps, max {fs.get('max')} ms, workMax {fs.get('workMax')} ms, "
                  f"dropped {fs.get('dropped')}", flush=True)
    # robustness: test-mode highlight + presses while switching (the highlight clones the moving parts' materials)
    v.set_highlight(0.6)
    win.sim_on = True
    for name in ("anniversary_30th", "sterling_silver", "midnight_black", "white"):
        win.set_colourway(name)
        wait(app, 0.5)
    v.set_highlight(0)
    win.sim_on = False
    win.continuous = False
    v.push(build_payload(simulate(25.0)[0], lights, theme="dark"))
    wait(app, 0.5)
    rows = []
    for name in names:
        win.set_colourway(name)
        wait(app, 0.9)  # eased in (0.25 s) + settle-AA frame
        shots = []
        for cam, fn in (("studio", "hero"), ("front", "front")):
            v.set_preset(cam, animate=False)
            wait(app, 0.4)
            path = outdir / f"{fn}_{name}.png"
            snap(v, app, W, H, path, "#000000")
            shots.append(path)
        pos, target = FEEDBACK_CAMS["face_macro"]
        v.run("camera", pos=list(pos), target=list(target))
        wait(app, 0.4)
        snap(v, app, W, H, outdir / f"macro_{name}.png", "#000000")
        pos, target = FEEDBACK_CAMS["ps_macro"]
        v.run("camera", pos=list(pos), target=list(target))
        wait(app, 0.4)
        snap(v, app, W, H, outdir / f"ps_{name}.png", "#000000")
        rows.append((_colourway_label(name), shots))
    colourway_sheet(rows, outdir / "contact_sheet_web.jpg")
    colourway_sheet([(lab, [outdir / f"macro_{n}.png"]) for (lab, _), n in zip(rows, names, strict=True)],
                    outdir / "macro_sheet_web.jpg")
    colourway_sheet([(lab, [outdir / f"ps_{n}.png"]) for (lab, _), n in zip(rows, names, strict=True)],
                    outdir / "ps_sheet_web.jpg")
    _dispose(app, win)
    res = {"when": time.strftime("%Y-%m-%d %H:%M:%S %Z"), "colourways": names, "js_errors": errors,
           "switches": switches}
    (outdir / "switch_cost.json").write_text(json.dumps(res, indent=1))
    print(f"js errors/warnings: {len(errors)}", flush=True)
    rc = 0
    if record:
        rc = run_record(app, outdir / "colourways_cycle.mp4", seconds=len(names) * 1.6 + 0.8, cycle_s=1.6,
                        presses=False)
    return 1 if errors else rc


def run_bench(app: QApplication, out_json: Path | None, phase_s: float, stress_only: bool = False) -> int:
    results: dict = {"when": time.strftime("%Y-%m-%d %H:%M:%S %Z"), "phases": []}
    results["baseline_no_viewer"] = {"system_gpu_util_pct": _gpu_util()}
    win = DemoWindow(run_sim=False)
    win.show()
    t0 = time.monotonic()
    if not wait(app, 90, lambda: win.view.is_ready):
        print("viewer never became ready", flush=True)
        return 1
    results["ready_s"] = round(time.monotonic() - t0, 2)
    results["info"] = win.view.info
    v = win.view
    v.set_idle(False)
    st, out = simulate(25.0)
    v.update_from(st, out)
    wait(app, 3.0)
    if stress_only:
        results["stress"] = run_stress(app, win, phase_s)
        _dispose(app, win)
        if out_json:
            out_json.parent.mkdir(parents=True, exist_ok=True)
            out_json.write_text(json.dumps(results, indent=1))
            print("wrote", out_json, flush=True)
        return 0
    results["phases"].append(measure(app, win, phase_s, "static: no input changes, idle float off"))
    rest = _resting_recording()
    if rest:
        win.replay = rest
        label = "owner's resting controller (smoke-idle.dsr replay, 60 Hz)"
        results["phases"].append(measure(app, win, phase_s, label))
        win.replay = None
    v.set_idle(True)
    v.run("idleNow")
    wait(app, 2.5)
    results["phases"].append(measure(app, win, phase_s, "idle float (ambient 15 fps, AMBIENT_FPS)"))
    v.set_idle(False)
    v.run("wake")
    win.sim_on, win.sim_t = True, 0.0
    results["phases"].append(measure(app, win, max(phase_s, LOOP_S), "active: simulated input loop, 60 Hz state"))
    win.sim_on = False
    win.continuous = True  # sticks circling + both triggers squeezing: motion on every frame
    results["phases"].append(measure(app, win, phase_s, "continuous motion (sticks + triggers), 60 fps"))
    v.run("pixelRatio", ratio=2)
    wait(app, 1.0)
    results["phases"].append(measure(app, win, phase_s, "continuous motion, emulated Retina canvas (DPR 2)"))
    v.run("pixelRatio", ratio=0)
    v.set_max_fps(30)
    results["phases"].append(measure(app, win, phase_s, "continuous motion, capped at 30 fps (set_max_fps(30))"))
    v.set_max_fps(60)
    win.continuous = False
    results["stress"] = run_stress(app, win, phase_s)
    # GPU frame cost of the default view (sync render + finish)
    v.set_preset("studio", animate=False)
    wait(app, 0.6)
    results["gpu_frame"] = js_async(v, app, "dsh.gpuBench(90)")
    print("gpu_frame", results["gpu_frame"], flush=True)
    win.sim_on = True
    win.hide()
    wait(app, 1.0)
    results["phases"].append(measure(app, win, phase_s, "hidden window (paused), sim still feeding"))
    win.sim_on = False
    _dispose(app, win)
    wait(app, 2.0)
    results["after_close"] = {"system_gpu_util_pct": _gpu_util()}
    if out_json:
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(json.dumps(results, indent=1))
        print("wrote", out_json, flush=True)
    return 0


# ------------------------------------------------------------------------------------------------ final bench (§32.19)
_ERR_HOOK = """(() => { if (window.__errs) return 1; window.__errs = [];
  addEventListener('error', (e) => __errs.push('error ' + e.message));
  addEventListener('unhandledrejection', (e) => __errs.push('rejection ' + e.reason));
  const ce = console.error.bind(console); console.error = (...a) => { __errs.push(a.join(' ')); ce(...a); };
  return 1; })()"""
_GPU_MEM = "JSON.stringify(dsh._debug.renderer.info.memory)"


def _rss_mb() -> dict:
    """Resident memory of this process and its QtWebEngine helpers (MB)."""
    import subprocess

    out = subprocess.run(["ps", "-A", "-o", "pid=,ppid=,rss=,comm="], capture_output=True, text=True).stdout
    me, tot, web = os.getpid(), 0.0, 0.0
    for line in out.splitlines():
        pid, ppid, rss, comm = line.split(None, 3)
        if int(pid) == me:
            tot += int(rss) / 1024
        elif int(ppid) == me and "QtWebEngine" in comm:
            web += int(rss) / 1024
    return {"app_mb": round(tot), "webengine_mb": round(web)}


def run_final(app: QApplication, out_json: Path | None, phase_s: float, soak_s: float = 0.0) -> int:
    """The final-state performance gate: every feature that animates, alone and all at once, plus a soak."""
    from .demo_lights import _DRAG_JS

    res: dict = {"when": time.strftime("%Y-%m-%d %H:%M:%S %Z"), "phases": []}
    win = DemoWindow(run_sim=False)
    win.show()
    t0 = time.monotonic()
    if not wait(app, 90, lambda: win.view.is_ready):
        print("viewer never became ready", flush=True)
        return 1
    res["ready_s"] = round(time.monotonic() - t0, 2)
    v = win.view
    js(v, app, _ERR_HOOK)
    js(v, app, _DRAG_JS)
    v.set_idle(False)
    win.sim_on = win.continuous = False
    st, out = simulate(25.0)
    v.update_from(st, out)
    wait(app, 2.0)
    res["gpu_memory_start"] = json.loads(js(v, app, _GPU_MEM) or "{}")
    res["rss_start"] = _rss_mb()
    timers: list[QTimer] = []
    orbit = Orbiter(app, v)
    base = LIGHT_PRESETS[DEFAULT_LIGHT_PRESET]
    anim_modes = ("breathe", "pulse", "blink", "cycle")
    studio = list(STUDIO_LIGHT_PRESETS)

    def every(ms: int, fn) -> None:
        tm = QTimer()
        tm.timeout.connect(fn)
        tm.start(ms)
        timers.append(tm)

    def stop_all() -> None:
        for tm in timers:
            tm.stop()
        timers.clear()
        orbit.stop()
        win.scenario = None
        win.set_light_profile(None)

    def light_cycler():
        k = {"i": 0}

        def nxt() -> None:
            k["i"] += 1
            win.set_light_profile(light_with_mode(base, anim_modes[k["i"] % 4]))

        win.set_light_profile(light_with_mode(base, anim_modes[0]))
        return nxt

    def studio_cycler():
        k = {"i": 0}

        def nxt() -> None:
            k["i"] += 1
            v.set_studio_light(preset=studio[k["i"] % len(studio)])

        return nxt

    def everything() -> None:
        win.scenario = lambda t: _stress_state(t, mash=True, analog=True, lights=True, fx=True)
        every(int(phase_s * 250), light_cycler())
        every(1500, win.next_colourway)
        every(2000, studio_cycler())
        orbit.start()

    def phase(label: str, setup, seconds: float = phase_s) -> dict:
        v.set_preset("studio", animate=False)
        wait(app, 0.6)
        setup()
        r = measure(app, win, seconds, label)
        stop_all()
        v.set_studio_light(preset=studio[0])
        wait(app, 0.8)
        res["phases"].append(r)
        return r

    phase("REST: no input, idle float off (expect 0 fps)", lambda: None)
    phase("idle float only (AMBIENT_FPS)", lambda: (v.set_idle(True), v.run("idleNow")))
    v.set_idle(False)
    v.run("wake")
    phase("colourways: all 10, one every 0.6 s, controller at rest", lambda: every(600, win.next_colourway))
    phase("colourways: all 10, one every 0.6 s, sticks + triggers moving",
          lambda: (setattr(win, "scenario", lambda t: _stress_state(t, analog=True)),
                   every(600, win.next_colourway)))
    phase("animated light profiles: breathe/pulse/blink/cycle (LightDriver), controller at rest",
          lambda: every(int(phase_s * 250), light_cycler()))
    phase("studio light: continuous Option-drag (orb visible), controller at rest",
          lambda: js(v, app, f"window.__dragDemo({int(phase_s * 1000)}, 330, 150); 1"))
    phase("studio light: preset every 0.5 s (eased transitions), controller at rest",
          lambda: every(500, studio_cycler()))
    phase("EVERYTHING: orbit + mash + sticks/triggers + fx/rumble + light profiles + colourways + studio",
          everything)
    v.run("pixelRatio", ratio=2)
    wait(app, 1.0)
    phase("EVERYTHING at Retina DPR 2", everything)
    v.run("pixelRatio", ratio=0)

    def hidden() -> None:
        everything()
        win.hide()

    phase("hidden window, EVERYTHING still feeding (expect 0 fps)", hidden)
    win.show()
    wait(app, 1.0)
    if soak_s > 0:
        segs = ("everything", "drag", "resize", "hideshow", "flytos", "rest")
        seg_t: list[QTimer] = []
        cur = {"i": -1}

        def next_seg() -> None:
            stop_all()
            if not win.isVisible():
                win.show()
            win.resize(1280, 800)
            cur["i"] += 1
            s = segs[cur["i"] % len(segs)]
            if s == "everything":
                everything()
            elif s == "drag":
                every(int(phase_s * 250), light_cycler())
                js(v, app, "window.__dragDemo(9000, -300, 140); 1")
            elif s == "resize":
                win.scenario = lambda t: _stress_state(t, analog=True, lights=True)
                every(500, _resizer(win))
                every(1100, win.next_colourway)
            elif s == "hideshow":
                win.scenario = lambda t: _stress_state(t, analog=True, fx=True)
                every(20, _hide_show(win))
            elif s == "flytos":
                presets = [p for p in PRESETS if not p.startswith("macro")]
                win.scenario = lambda t: _stress_state(t, analog=True)
                every(350, lambda: v.set_preset(presets[int(time.monotonic() * 3) % len(presets)]))

        tm = QTimer()
        tm.timeout.connect(next_seg)
        tm.start(10_000)
        seg_t.append(tm)
        next_seg()
        r = measure(app, win, soak_s, f"SOAK {soak_s:.0f} s: segments of 10 s cycling {', '.join(segs)}")
        tm.stop()
        stop_all()
        if not win.isVisible():
            win.show()
        win.resize(1280, 800)
        res["soak"] = r
    v.set_preset("studio", animate=False)
    wait(app, 3.0)
    res["gpu_memory_end"] = json.loads(js(v, app, _GPU_MEM) or "{}")
    res["rss_end"] = _rss_mb()
    res["js_errors"] = json.loads(js(v, app, "JSON.stringify(window.__errs || ['hook missing'])") or '["?"]')
    print("js_errors", len(res["js_errors"]), res["js_errors"][:5], flush=True)
    _dispose(app, win)
    if out_json:
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(json.dumps(res, indent=1))
        print("wrote", out_json, flush=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--light", action="store_true", help="white stage")
    ap.add_argument("--ambient", action="store_true", help="the app's ambient space layer behind the model")
    ap.add_argument("--shots", type=Path, metavar="DIR", help="write screenshots to DIR and exit")
    ap.add_argument("--polish-shots", type=Path, metavar="DIR",
                    help="light close-ups, trigger modes, mechanism, rim, credit + contact sheet to DIR")
    ap.add_argument("--bench", nargs="?", const="", metavar="JSON", help="measure CPU/GPU/fps and exit")
    ap.add_argument("--stress", nargs="?", const="", metavar="JSON",
                    help="only the stress scenarios (orbit + mashing, sticks, lights, fx, fly-tos, resize, hide/show)")
    ap.add_argument("--record", type=Path, metavar="MP4", help="record the demo loop (rotating + pressing) to MP4")
    ap.add_argument("--feedback-shots", type=Path, metavar="DIR",
                    help="v4 owner-feedback before/after set (gloss, PS, lightbar, rear edge, triggers, mute, LEDs)")
    ap.add_argument("--only", default="", help="with --feedback-shots: comma list of groups")
    ap.add_argument("--phase-seconds", type=float, default=15.0)
    ap.add_argument("--final", nargs="?", const="", metavar="JSON",
                    help="final gate: rest, colourways, light profiles, studio drag, everything (DPR 1+2), hidden")
    ap.add_argument("--soak", type=float, default=0.0, metavar="S",
                    help="with --final: an S-second soak cycling everything, JS errors + memory before/after")
    ap.add_argument("--colourway", default="", help="start in this colourway (see view3d.colourways())")
    ap.add_argument("--cycle-colourways", nargs="?", type=float, const=3.0, metavar="S",
                    help="switch to the next colourway every S seconds (default 3)")
    ap.add_argument("--colourway-shots", type=Path, metavar="DIR",
                    help="per-colourway hero/front/macro renders, switch cost, contact sheet, cycling mp4 to DIR")
    ap.add_argument("--no-record", action="store_true", help="with --colourway-shots: skip the mp4")
    ap.add_argument("--studio-light", default="",
                    help=f"start with this studio-light preset ({', '.join(STUDIO_LIGHT_PRESETS)})")
    ap.add_argument("--cycle-lights", nargs="?", type=float, const=3.0, metavar="S",
                    help="cycle the studio-light presets every S seconds (default 3)")
    ap.add_argument("--lights-record", type=Path, metavar="MP4", help="canvas-only film: v5 lights + a light drag")
    ap.add_argument("--lights-shots", type=Path, metavar="DIR",
                    help="lights v5 + studio-light evidence (before/after pairs, presets sheet) to DIR and exit")
    ap.add_argument("--light-preset", default="", help=f"controller light preset ({', '.join(LIGHT_PRESETS)})")
    ap.add_argument("--cycle-light-presets", nargs="?", type=float, const=3.0, metavar="S",
                    help="cycle the controller light presets every S seconds (default 3)")
    ap.add_argument("--light-profiles-record", type=Path, metavar="MP4",
                    help="canvas-only film cycling the light presets and modes (§32.18)")
    ap.add_argument("--light-profiles-shots", type=Path, metavar="DIR",
                    help="player-LED presets x brightness stills sheet (§32.18) to DIR and exit")
    a = ap.parse_args(argv)
    app = QApplication.instance() or QApplication(sys.argv[:1])
    if a.light_profiles_record or a.light_profiles_shots:
        from .demo_light_profiles import run_profiles_record, run_profiles_shots

        if a.light_profiles_shots:
            return run_profiles_shots(app, a.light_profiles_shots.expanduser())
        return run_profiles_record(app, a.light_profiles_record.expanduser())
    theme = "light" if a.light else "dark"
    if a.shots:
        rc = run_shots(app, a.shots.expanduser(), theme)
        if theme == "dark" and rc == 0:
            rc = run_shots(app, a.shots.expanduser(), "light")
        return rc
    if a.polish_shots:
        return run_polish_shots(app, a.polish_shots.expanduser())
    if a.feedback_shots:
        return run_feedback_shots(app, a.feedback_shots.expanduser(), a.only)
    if a.final is not None:
        return run_final(app, Path(a.final).expanduser() if a.final else None, a.phase_seconds, a.soak)
    if a.bench is not None:
        return run_bench(app, Path(a.bench).expanduser() if a.bench else None, a.phase_seconds)
    if a.record:
        return run_record(app, a.record.expanduser())
    if a.stress is not None:
        return run_bench(app, Path(a.stress).expanduser() if a.stress else None, a.phase_seconds, stress_only=True)
    if a.lights_record:
        from .demo_lights import run_lights_record

        return run_lights_record(app, a.lights_record.expanduser())
    if a.lights_shots:
        from .demo_lights import run_lights_shots

        return run_lights_shots(app, a.lights_shots.expanduser())
    if a.colourway_shots:
        return run_colourway_shots(app, a.colourway_shots.expanduser(), record=not a.no_record)
    w = DemoWindow(theme=theme, ambient=a.ambient)
    if a.colourway:
        if a.colourway not in colourways():
            ap.error(f"unknown colourway {a.colourway!r} (have: {', '.join(colourways())})")
        w.view.ready.connect(lambda *_: w.set_colourway(a.colourway))
    if a.cycle_colourways:
        w.cycle_colourways(a.cycle_colourways)
    if a.studio_light:
        if a.studio_light not in STUDIO_LIGHT_PRESETS:
            ap.error(f"unknown studio light {a.studio_light!r} (have: {', '.join(STUDIO_LIGHT_PRESETS)})")
        w.set_studio_light(a.studio_light)
    if a.cycle_lights:
        w.cycle_studio_lights(a.cycle_lights)
    if a.light_preset:
        if a.light_preset not in LIGHT_PRESETS:
            ap.error(f"unknown light preset {a.light_preset!r} (have: {', '.join(LIGHT_PRESETS)})")
        w.light_preset_i = list(LIGHT_PRESETS).index(a.light_preset)
        w.set_light_profile(LIGHT_PRESETS[a.light_preset])
    if a.cycle_light_presets:
        w.cycle_light_presets(a.cycle_light_presets)
    w.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
