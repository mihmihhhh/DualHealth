"""Controller state → the compact per-frame payload the 3D viewer consumes (docs/HANDOFF_3D.md §5).

No Qt here: pure data, so it is cheap to test and safe to call from any thread.

Payload (JSON-serialisable dict, ~600 bytes; the viewer only needs the LATEST one, it interpolates itself):

    {
      "live": true,                               # False = no controller: the viewer settles to rest, lights off
      "buttons": {"cross": false, ... 19 keys},   # BUTTON_KEYS, incl. dpad_* (from the hat) and l2/r2 digital
      "left_x": 128, "left_y": 128,               # 0..255, 128 = centre, Y grows toward the player (pull down)
      "right_x": 128, "right_y": 128,
      "l2": 0, "r2": 0,                           # analog 0..255
      "l2_zone": 9, "r2_zone": 9,                 # adaptive-trigger arm zone 0..9 (9 = parked)   (readback)
      "l2_status": 0, "r2_status": 0,             # status nibble: Feedback/Vibration 0 before / 1 inside the
                                                  #   zone; Weapon 0 before / 1 inside / 2 fired   (readback)
      "l2_effect": 0, "r2_effect": 0,             # active effect type: 0 off 1 feedback 2 weapon 3 vibration
      "l2_fx": {"mode": "off", "start": 0, "end": 0, "strength": 0, "frequency": 0, "zones": [0]*10},
      "r2_fx": {...},                             # the effect block the app SENT (OutputState), decoded
      "touch": [{"active": false, "x": 0, "y": 0}, {...}],   # x 0..1919, y 0..1079
      "lightbar": [0, 0, 255],                    # RGB 0..255 (what the app last sent, else the firmware blue)
      "player_leds": 0,                           # 5-bit mask, bit 0 = leftmost LED (assumption, PROJECT_NOTES §33.4)
      "player_brightness": 2,                     # player-LED brightness level 0 low / 1 medium / 2 high (from
                                                  #   OutputState.player_brightness via lights.profiles; default high)
      "mute_led": 0,                              # 0 off / 1 on / 2 pulse
      "light_anim": false,                        # True = the lights are an animation stream (a light profile
                                                  #   evaluated per frame): the viewer applies them as-is, no fade
      "tilt": {"ax": 0.0, "ay": 1.0, "az": 0.0} | null,   # gravity in g, in MODEL axes (+Y face, -Z toward the TV)
      "rumble": {"left": 0, "right": 0},          # 0..255
      "theme": "dark"
    }

Every moving part in the GLB names the payload field that drives it in its `extras.motion.field(s)`
(`buttons.cross`, `l2`, `left_x`, ...); tests/test_view3d_state.py checks that contract against the shipped model.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ...lights.profiles import player_brightness_level
from ...protocol import trigger_effects as te
from ...protocol.constants import ACC_RES_PER_G
from ...protocol.input_report import ControllerState
from ...protocol.output_report import OutputState

BUTTON_KEYS: tuple[str, ...] = (
    "cross", "circle", "square", "triangle",
    "dpad_up", "dpad_down", "dpad_left", "dpad_right",
    "l1", "r1", "l2", "r2", "l3", "r3",
    "create", "options", "ps", "touchpad", "mute",
)  # fmt: skip

# The firmware's own lightbar colour before the app sends one (the shipped model is blue too).
DEFAULT_LIGHTBAR: tuple[int, int, int] = (0, 0, 255)

# Raw accelerometer axes → model axes. Measured on the owner's recording (recordings/corners-and-circles.dsr, held
# in both hands, face tilted toward the player): median accel = (+0.00, +1.01, +0.16) g. With the face tilted toward
# the player, "up" leans toward the TV side in the controller's frame, so the sensor's +Z points toward the TV =
# model -Z. X: sensor +X = the player's right = model +X (not yet checked by tilting the real controller).
ACCEL_TO_MODEL: tuple[int, int, int] = (1, 1, -1)

# Tilt changes smaller than this (g, any axis) are not sent: a controller lying on a desk reads ~4 mg of noise and
# must not keep the renderer awake. 0.02 g ≈ 1.1° of tilt.
TILT_DEADBAND_G = 0.02

# Stick/trigger changes smaller than this (counts, vs the last payload SENT) alone don't trigger a new payload: a
# jittering stick at rest (±1 count = 0.16° of tilt, invisible) must not keep the renderer awake. A slow creep
# still goes through once it adds up. Values are never altered: every payload carries the exact counts.
ANALOG_DEADBAND = 2
_ANALOG = ("left_x", "left_y", "right_x", "right_y", "l2", "r2")

# ------------------------------------------------------------------------------------------------ trigger effects
# Mode byte -> name (protocol/trigger_effects.py; PROJECT_NOTES §16.6 / §25.7). Feedback also carries Slope and
# Multiple-position feedback (same mode byte, per-zone strengths); Vibration carries Multiple-position vibration.
FX_MODES: dict[int, str] = {
    te.MODE_OFF: "off",
    te.MODE_FEEDBACK: "feedback",
    te.MODE_WEAPON: "weapon",
    te.MODE_VIBRATION: "vibration",
    te.MODE_BOW: "bow",
    te.MODE_GALLOPING: "galloping",
    te.MODE_MACHINE: "machine",
}
# Readback effect type (common offset 47) -> name. Only the three official modes are reported (§25.6).
EFFECT_TYPES: tuple[str, ...] = ("off", "feedback", "weapon", "vibration")


def _fx_off() -> dict[str, Any]:
    return {"mode": "off", "start": 0, "end": 0, "strength": 0, "frequency": 0, "zones": [0] * 10}


def _span(mask: int) -> tuple[int, int]:
    """Lowest and highest set bit of a 10-bit zone mask."""
    bits = [i for i in range(10) if mask >> i & 1]
    return (bits[0], bits[-1]) if bits else (0, 0)


def decode_trigger_effect(block: bytes | bytearray | None) -> dict[str, Any]:
    """An 11-byte adaptive-trigger effect block (OutputState.left_trigger / right_trigger) -> what the viewer draws.

    {"mode", "start", "end", "strength", "frequency", "zones"}: zones 0..9 (0 = top of the travel, 9 = fully
    pressed), strength 0..8 (resistance, or vibration amplitude), frequency 0..255 (vibrating modes), zones = the
    per-zone strength/amplitude 0..8 (so Slope / Multiple-position effects keep their shape). Weapon: resistance from
    `start` up to `end`, where it breaks. Anything unknown or malformed decodes as "off" (mode "unknown" for a mode
    byte we don't know, so the viewer can stay quiet).
    """
    if not isinstance(block, (bytes, bytearray)) or len(block) != te.EFFECT_SIZE:
        return _fx_off()
    b = bytes(block)
    mode = FX_MODES.get(b[0])
    if mode is None:
        return {**_fx_off(), "mode": "unknown" if any(b) else "off"}
    if mode == "off":
        return _fx_off()
    mask = b[1] | (b[2] << 8)
    start, end = _span(mask)
    zones = [0] * 10
    strength = frequency = 0
    if mode in ("feedback", "vibration"):  # 3-bit value per active zone, packed little-endian from byte 3
        packed = int.from_bytes(b[3:7], "little")
        zones = [((packed >> 3 * i) & 7) + 1 if mask >> i & 1 else 0 for i in range(10)]
        strength = max(zones)
        frequency = b[9] if mode == "vibration" else 0
        if not mask:
            return _fx_off()
    else:  # two-zone modes: start and end bits
        if mode == "weapon":
            strength = (b[3] & 7) + 1
        elif mode == "bow":
            strength = (b[3] & 7) + 1  # snap force (bits 3-5) is not drawn
        elif mode == "galloping":
            strength = max(b[3] & 7, (b[3] >> 3) & 7) + 1  # the two "feet" timings, as a nominal strength
            frequency = b[4]
        elif mode == "machine":
            strength = max(b[3] & 7, (b[3] >> 3) & 7) + 1
            frequency = b[4]
        strength = min(8, strength)
        if mask:
            zones = [strength if start <= i < max(end, start + 1) else 0 for i in range(10)]
    return {"mode": mode, "start": start, "end": end, "strength": strength, "frequency": frequency, "zones": zones}


def _rest_payload(theme: str) -> dict[str, Any]:
    return {
        "live": False,
        "buttons": dict.fromkeys(BUTTON_KEYS, False),
        "left_x": 128, "left_y": 128, "right_x": 128, "right_y": 128,
        "l2": 0, "r2": 0, "l2_zone": 9, "r2_zone": 9,
        "l2_status": 0, "r2_status": 0, "l2_effect": 0, "r2_effect": 0,
        "l2_fx": _fx_off(), "r2_fx": _fx_off(),
        "touch": [{"active": False, "x": 0, "y": 0}, {"active": False, "x": 0, "y": 0}],
        "lightbar": [0, 0, 0],
        "player_leds": 0,
        "player_brightness": 2,
        "mute_led": 0,
        "light_anim": False,
        "tilt": None,
        "rumble": {"left": 0, "right": 0},
        "theme": theme,
    }  # fmt: skip


def rest_payload(theme: str = "dark") -> dict[str, Any]:
    """No controller: everything at rest, lights off."""
    return _rest_payload(theme)


def accel_to_model(accel_g: tuple[float, float, float]) -> dict[str, float]:
    sx, sy, sz = ACCEL_TO_MODEL
    ax, ay, az = accel_g
    return {"ax": round(sx * ax, 3), "ay": round(sy * ay, 3), "az": round(sz * az, 3)}


def raw_accel_g(state: ControllerState, calibration: Any = None) -> tuple[float, float, float]:
    """Calibrated accel (MotionCalibration.accel_g) when available, else the raw counts / 8192 (≈ ±3 % off)."""
    if calibration is not None:
        try:
            ax, ay, az = calibration.accel_g(state.accel_raw)
            return float(ax), float(ay), float(az)
        except Exception:  # noqa: BLE001 - a bad calibration must never stop the view
            pass
    ax, ay, az = state.accel_raw
    return ax / ACC_RES_PER_G, ay / ACC_RES_PER_G, az / ACC_RES_PER_G


def _clamp_byte(v: int) -> int:
    return 0 if v < 0 else 255 if v > 255 else int(v)


def build_payload(
    state: ControllerState | None,
    output: OutputState | None = None,
    *,
    accel_g: tuple[float, float, float] | None = None,
    calibration: Any = None,
    theme: str = "dark",
    tilt: bool = True,
    light_anim: bool = False,
) -> dict[str, Any]:
    """One payload from the latest ControllerState (+ the OutputState the app last sent, for lights/rumble).

    accel_g wins over calibration; with neither, raw counts / 8192 are used. tilt=False sends "tilt": null.
    light_anim=True marks the lights as a per-frame animation (a light profile, lights.profiles): no cross-fade.
    """
    if state is None:
        return _rest_payload(theme)
    b = state.buttons
    out = output if output is not None else OutputState()
    lt, rt = state.left_trigger_fb, state.right_trigger_fb
    if out.mute_led is not None:
        mute = int(out.mute_led)
    else:  # the app hasn't claimed the LED: mirror the controller's own mic-mute status bit
        mute = 1 if state.mic_muted else 0
    payload: dict[str, Any] = {
        "live": True,
        "buttons": {k: bool(getattr(b, k)) for k in BUTTON_KEYS},
        "left_x": state.left_x, "left_y": state.left_y, "right_x": state.right_x, "right_y": state.right_y,
        "l2": state.l2, "r2": state.r2,
        "l2_zone": int(lt.stop), "r2_zone": int(rt.stop),
        "l2_status": int(lt.status), "r2_status": int(rt.status),
        "l2_effect": int(lt.effect), "r2_effect": int(rt.effect),
        "l2_fx": decode_trigger_effect(out.left_trigger), "r2_fx": decode_trigger_effect(out.right_trigger),
        "touch": [{"active": bool(t.active), "x": int(t.x), "y": int(t.y)} for t in state.touch[:2]],
        "lightbar": [_clamp_byte(v) for v in (out.lightbar if out.lightbar is not None else DEFAULT_LIGHTBAR)],
        "player_leds": int(out.player_leds or 0) & 0x1F,
        "player_brightness": player_brightness_level(out.player_brightness),
        "mute_led": mute if mute in (0, 1, 2) else 0,
        "light_anim": bool(light_anim),
        "tilt": None,
        "rumble": {"left": _clamp_byte(out.rumble_left), "right": _clamp_byte(out.rumble_right)},
        "theme": theme,
    }  # fmt: skip
    if tilt:
        g = accel_g if accel_g is not None else raw_accel_g(state, calibration)
        payload["tilt"] = accel_to_model(g)
    return payload


def encode(payload: Mapping[str, Any]) -> str:
    """Compact JSON for the bridge."""
    return json.dumps(payload, separators=(",", ":"))


@dataclass
class StateAdapter:
    """Stateful wrapper for the 60 Hz UI tick: returns a payload only when something visible changed.

    Unchanged frames return None, so a controller lying still costs the renderer nothing. Tilt goes through a
    deadband (TILT_DEADBAND_G) so accelerometer noise doesn't count as a change.
    """

    theme: str = "dark"
    tilt_enabled: bool = True
    light_anim: bool = False  # set while a light profile animates (lights.profiles.LightDriver.animated)
    _last_json: str | None = None
    _last: dict[str, Any] | None = None
    _tilt: dict[str, float] | None = None

    def reset(self) -> None:
        self._last_json = None
        self._last = None
        self._tilt = None

    def feed(
        self,
        state: ControllerState | None,
        output: OutputState | None = None,
        *,
        calibration: Any = None,
        accel_g: tuple[float, float, float] | None = None,
    ) -> dict[str, Any] | None:
        p = build_payload(state, output, accel_g=accel_g, calibration=calibration, theme=self.theme,
                          tilt=self.tilt_enabled, light_anim=self.light_anim)
        new = p["tilt"]
        if new is None:
            self._tilt = None
        elif self._tilt is None or any(abs(new[k] - self._tilt[k]) >= TILT_DEADBAND_G for k in new):
            self._tilt = new
        p["tilt"] = self._tilt
        last = self._last
        if last is not None and all(abs(p[k] - last[k]) < ANALOG_DEADBAND for k in _ANALOG):
            # only sub-visual analog noise (if anything) changed: compare the rest with the analog values pinned
            probe = {**p, **{k: last[k] for k in _ANALOG}}
            if encode(probe) == self._last_json:
                return None
        s = encode(p)
        if s == self._last_json:
            return None
        self._last_json = s
        self._last = p
        return p


# ------------------------------------------------------------------------------------------------ studio light
# The viewer's movable key light (web/js/studio.js, PROJECT_NOTES §32.9). Same presets as STUDIO_PRESETS in studio.js
# (a test keeps them equal). The app stores the dict studio_light_settings() returns (or the one the view reports
# after an Option-drag) and hands it back to DualSenseView3D.set_studio_light(**saved).
# Angles in degrees: azimuth 0 = from the player's side (screen DOWN in the home view), +90 = from the right, -134 = the
# upper left of the home view; elevation 0 = level, 90 = above (the light's position: key, soft accent and drop shadow).
# intensity 1 = the preset's level (0..2, 0 = no key light); warmth -1 cool .. 0 neutral .. +1 warm.
STUDIO_LIGHT_PRESETS: dict[str, dict[str, float]] = {
    "studio": {"azimuth": -134.0, "elevation": 52.0, "intensity": 1.0, "warmth": 0.08},
    "top": {"azimuth": -162.0, "elevation": 88.0, "intensity": 1.0, "warmth": -0.12},
    "dramatic": {"azimuth": -150.0, "elevation": 22.0, "intensity": 1.3, "warmth": -0.2},
    "soft": {"azimuth": -162.0, "elevation": 62.0, "intensity": 0.8, "warmth": 0.04},
    "low": {"azimuth": -104.0, "elevation": 14.0, "intensity": 1.05, "warmth": 0.16},
}
DEFAULT_STUDIO_LIGHT = "studio"
STUDIO_ELEVATION_RANGE = (5.0, 90.0)
STUDIO_INTENSITY_RANGE = (0.0, 2.0)


def _num(name: str, v: Any) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or v in (float("inf"), float("-inf")):
        raise ValueError(f"studio light {name} must be a finite number, got {v!r}")
    return float(v)


def studio_light_settings(
    azimuth: float | None = None,
    elevation: float | None = None,
    intensity: float | None = None,
    warmth: float | None = None,
    preset: str | None = None,
) -> dict[str, Any]:
    """Validated, normalised studio-light settings: the preset's values (default "studio") with any explicit value on
    top. Azimuth wraps to [-180, 180); elevation, intensity and warmth are clamped to their ranges."""
    name = DEFAULT_STUDIO_LIGHT if preset is None else preset
    if name not in STUDIO_LIGHT_PRESETS:
        raise ValueError(f"unknown studio light preset {name!r} (have: {', '.join(STUDIO_LIGHT_PRESETS)})")
    out: dict[str, Any] = {"preset": name, **STUDIO_LIGHT_PRESETS[name]}
    for key, v in (("azimuth", azimuth), ("elevation", elevation), ("intensity", intensity), ("warmth", warmth)):
        if v is not None:
            out[key] = _num(key, v)
    out["azimuth"] = round(((out["azimuth"] + 180.0) % 360.0) - 180.0, 1)
    out["elevation"] = round(min(STUDIO_ELEVATION_RANGE[1], max(STUDIO_ELEVATION_RANGE[0], out["elevation"])), 1)
    out["intensity"] = round(min(STUDIO_INTENSITY_RANGE[1], max(STUDIO_INTENSITY_RANGE[0], out["intensity"])), 3)
    out["warmth"] = round(min(1.0, max(-1.0, out["warmth"])), 3)
    return out


__all__ = [
    "ACCEL_TO_MODEL",
    "ANALOG_DEADBAND",
    "BUTTON_KEYS",
    "DEFAULT_LIGHTBAR",
    "DEFAULT_STUDIO_LIGHT",
    "EFFECT_TYPES",
    "FX_MODES",
    "STUDIO_ELEVATION_RANGE",
    "STUDIO_INTENSITY_RANGE",
    "STUDIO_LIGHT_PRESETS",
    "TILT_DEADBAND_G",
    "StateAdapter",
    "accel_to_model",
    "build_payload",
    "decode_trigger_effect",
    "encode",
    "raw_accel_g",
    "rest_payload",
    "studio_light_settings",
]
