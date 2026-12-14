"""DualSense light profiles: one deterministic engine for the controller's lights (docs/3d/LIGHT_PROFILES.md).

Pure Python: no Qt, no device I/O. A profile describes the lightbar, the player-LED row and the mute LED;
``evaluate(profile, t)`` turns it into the values for ONE instant (``t`` = seconds since the profile was applied):

    frame = evaluate(PRESETS["charging"], t)
    frame.lightbar_rgb             # (r, g, b) 0..255   -> OutputState.lightbar
    frame.player_leds_mask         # 0..31, bit 0 = LED 0 -> OutputState.player_leds
    frame.player_brightness_level  # 0 low / 1 medium / 2 high -> OutputState.player_brightness (see below)
    frame.mute_led                 # 0 off / 1 on / 2 pulse (the firmware pulses) -> OutputState.mute_led

The same t gives the same frame everywhere (device, 3D viewer, demos): the viewer is fed the evaluated values, never
its own copy of the maths. The playable web demo has a JS port (work/play_v10/js/lightprofiles.js) held to this file
by tests/test_light_profiles.py::test_js_parity.

Maths is kept to plain float operations that JS reproduces bit for bit (no colorsys, no round(): bytes are
floor(x + 0.5), so a JS Math.round gives the same value).
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

RGB = tuple[int, int, int]

LIGHTBAR_MODES: tuple[str, ...] = ("steady", "breathe", "pulse", "blink", "cycle", "fade_out", "off")
PLAYER_MODES: tuple[str, ...] = ("static", "player", "all_on", "off", "sweep", "blink")
MUTE_MODES: tuple[str, ...] = ("off", "on", "pulse")
BRIGHTNESS_LEVELS: tuple[str, ...] = ("low", "medium", "high")  # index = LightFrame.player_brightness_level

SPEED_RANGE = (0.02, 8.0)  # Hz (cycles per second). 8 Hz blink = 62 ms on: above that a 60 Hz link can't show it.
MUTE_CODES = {"off": 0, "on": 1, "pulse": 2}

# The PS5's player indicator: the player number is CENTRED on the 5 LEDs. Linux drivers/hid/hid-playstation.c,
# dualsense_set_player_leds(): player_ids[] = { BIT(2), BIT(3)|BIT(1), BIT(4)|BIT(2)|BIT(0),
# BIT(4)|BIT(3)|BIT(1)|BIT(0), all five } ("player 1 would be '--x--'"). Every pattern is mirror-symmetric, so it
# doesn't depend on which end bit 0 is (PROJECT_NOTES §33.4: assumed leftmost, unverified).
PLAYER_MASKS: dict[int, int] = {1: 0b00100, 2: 0b01010, 3: 0b10101, 4: 0b11011, 5: 0b11111}

# Player-LED brightness byte (common byte 42, OutputState.player_brightness). Community drivers (e.g. Ohjurot's
# DualSense-Windows LedBrightness: HIGH 0x00, MEDIUM 0x01, LOW 0x02) report 0 = brightest. NOT verified on a real
# controller yet (PROJECT_NOTES §32.18): this table is the only place that knows it.
PLAYER_BRIGHTNESS_BYTES: dict[int, int] = {2: 0x00, 1: 0x01, 0: 0x02}  # level -> byte


def player_brightness_byte(level: int) -> int:
    return PLAYER_BRIGHTNESS_BYTES[level]


def player_brightness_level(byte: int | None) -> int:
    """OutputState.player_brightness byte -> level 0..2 (None / unknown = high, the firmware default)."""
    for lvl, b in PLAYER_BRIGHTNESS_BYTES.items():
        if byte == b:
            return lvl
    return 2


# ------------------------------------------------------------------------------------------------ helpers
def _byte(x: float) -> int:
    v = math.floor(x + 0.5)
    return 0 if v < 0 else 255 if v > 255 else int(v)


def _frac(x: float) -> float:
    return x - math.floor(x)


def _smooth(x: float) -> float:
    return x * x * (3.0 - 2.0 * x)


def _scale(c: Sequence[float], k: float) -> RGB:
    return (_byte(c[0] * k), _byte(c[1] * k), _byte(c[2] * k))


def _mix(a: Sequence[float], b: Sequence[float], k: float) -> list[float]:
    return [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k, a[2] + (b[2] - a[2]) * k]


def _rgb_to_hsv(c: Sequence[int]) -> tuple[float, float, float]:
    r, g, b = c[0] / 255.0, c[1] / 255.0, c[2] / 255.0
    mx, mn = max(r, g, b), min(r, g, b)
    d = mx - mn
    if d == 0:
        h = 0.0
    elif mx == r:
        h = _frac(((g - b) / d) / 6.0)
    elif mx == g:
        h = ((b - r) / d + 2.0) / 6.0
    else:
        h = ((r - g) / d + 4.0) / 6.0
    return h, (0.0 if mx == 0 else d / mx), mx


def _hsv_to_rgb(h: float, s: float, v: float) -> list[float]:
    """0..255 floats. Continuous form (no sector switch): f(n) = v - v*s*clamp(min(k, 4-k), 0, 1)."""
    out = []
    for n in (5.0, 3.0, 1.0):
        k = (n + h * 6.0) % 6.0
        out.append(255.0 * (v - v * s * max(0.0, min(k, 4.0 - k, 1.0))))
    return out


def parse_colour(c: Any) -> RGB:
    """[r, g, b] (0..255 ints) or "#rrggbb" -> (r, g, b). Raises ValueError."""
    if isinstance(c, str):
        s = c.strip().lstrip("#")
        if len(s) != 6 or any(ch not in "0123456789abcdefABCDEF" for ch in s):
            raise ValueError(f"colour {c!r} is not #rrggbb")
        return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
    if not isinstance(c, (list, tuple)) or len(c) != 3:
        raise ValueError(f"colour {c!r} must be [r, g, b] or '#rrggbb'")
    out = []
    for v in c:
        if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 255:
            raise ValueError(f"colour channel {v!r} must be an int 0..255")
        out.append(v)
    return (out[0], out[1], out[2])


def _num(name: str, v: Any, lo: float, hi: float) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ValueError(f"{name} must be a finite number, got {v!r}")
    if not lo <= v <= hi:
        raise ValueError(f"{name} {v!r} outside {lo}..{hi}")
    return float(v)


# ------------------------------------------------------------------------------------------------ profile
@dataclass(frozen=True)
class LightbarSpec:
    """mode: steady | breathe (sine) | pulse (sharp attack, slow decay) | blink (on/off, duty) |
    cycle (1 colour: hue rotation at its saturation/value; 2+: smooth blend through the list) |
    fade_out (eased fade to dark over 1/speed s, then off) | off.
    speed = cycles per second; brightness 0..1 scales the colour; floor 0..1 = breathe/pulse minimum level;
    duty 0..1 = blink on-fraction (blink with 2 colours alternates them instead of going dark)."""

    mode: str = "steady"
    colours: tuple[RGB, ...] = ((0, 0, 255),)
    speed: float = 1.0
    brightness: float = 1.0
    duty: float = 0.5
    floor: float = 0.0


@dataclass(frozen=True)
class PlayerLedSpec:
    """mode: static (any mask 0..31) | player (1..5, Sony layout) | all_on | off |
    sweep (one LED bouncing across the row, speed = full sweeps/s) | blink (the mask on/off, duty).
    brightness: low | medium | high (the controller's own player-LED brightness setting)."""

    mode: str = "player"
    mask: int = 0b00100
    player: int = 1
    speed: float = 1.0
    duty: float = 0.5
    brightness: str = "high"


@dataclass(frozen=True)
class MuteLedSpec:
    mode: str = "off"  # off | on | pulse (the firmware's own slow pulse: mute_led 2)


@dataclass(frozen=True)
class LightProfile:
    name: str = "custom"
    lightbar: LightbarSpec = field(default_factory=LightbarSpec)
    player_leds: PlayerLedSpec = field(default_factory=PlayerLedSpec)
    mute_led: MuteLedSpec = field(default_factory=MuteLedSpec)

    # ---------------------------------------------------------------- serialisation
    def to_dict(self) -> dict[str, Any]:
        lb, pl = self.lightbar, self.player_leds
        return {
            "version": 1,
            "name": self.name,
            "lightbar": {"mode": lb.mode, "colours": [list(c) for c in lb.colours], "speed": lb.speed,
                         "brightness": lb.brightness, "duty": lb.duty, "floor": lb.floor},
            "player_leds": {"mode": pl.mode, "mask": pl.mask, "player": pl.player, "speed": pl.speed,
                            "duty": pl.duty, "brightness": pl.brightness},
            "mute_led": {"mode": self.mute_led.mode},
        }  # fmt: skip

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> LightProfile:
        """Validated profile; missing keys take the defaults. Raises ValueError on anything invalid."""
        if not isinstance(d, Mapping):
            raise ValueError("profile must be a dict")
        ver = d.get("version", 1)
        if ver != 1:
            raise ValueError(f"unsupported light profile version {ver!r}")
        name = d.get("name", "custom")
        if not isinstance(name, str) or not 0 < len(name) <= 64:
            raise ValueError("name must be a 1..64 char string")
        lbd, pld, mud = (d.get(k) or {} for k in ("lightbar", "player_leds", "mute_led"))
        if not all(isinstance(x, Mapping) for x in (lbd, pld, mud)):
            raise ValueError("lightbar / player_leds / mute_led must be dicts")
        dl, dp = LightbarSpec(), PlayerLedSpec()
        mode = lbd.get("mode", dl.mode)
        if mode not in LIGHTBAR_MODES:
            raise ValueError(f"lightbar mode {mode!r} (have {', '.join(LIGHTBAR_MODES)})")
        cols = lbd.get("colours", lbd.get("colour", dl.colours))
        if isinstance(cols, str) or (isinstance(cols, (list, tuple)) and len(cols) == 3
                                     and all(isinstance(v, int) and not isinstance(v, bool) for v in cols)):
            cols = [cols]  # a single colour
        if not isinstance(cols, (list, tuple)) or not 1 <= len(cols) <= 8:
            raise ValueError("lightbar colours must be a list of 1..8 colours")
        lb = LightbarSpec(
            mode=mode, colours=tuple(parse_colour(c) for c in cols),
            speed=_num("lightbar speed", lbd.get("speed", dl.speed), *SPEED_RANGE),
            brightness=_num("lightbar brightness", lbd.get("brightness", dl.brightness), 0.0, 1.0),
            duty=_num("lightbar duty", lbd.get("duty", dl.duty), 0.05, 0.95),
            floor=_num("lightbar floor", lbd.get("floor", dl.floor), 0.0, 0.9),
        )  # fmt: skip
        pmode = pld.get("mode", dp.mode)
        if pmode not in PLAYER_MODES:
            raise ValueError(f"player_leds mode {pmode!r} (have {', '.join(PLAYER_MODES)})")
        mask, player = pld.get("mask", dp.mask), pld.get("player", dp.player)
        if isinstance(mask, bool) or not isinstance(mask, int) or not 0 <= mask <= 31:
            raise ValueError(f"player_leds mask {mask!r} must be 0..31")
        if isinstance(player, bool) or player not in PLAYER_MASKS:
            raise ValueError(f"player {player!r} must be 1..5")
        bright = pld.get("brightness", dp.brightness)
        if bright not in BRIGHTNESS_LEVELS:
            raise ValueError(f"player_leds brightness {bright!r} (have {', '.join(BRIGHTNESS_LEVELS)})")
        pl = PlayerLedSpec(mode=pmode, mask=mask, player=player, brightness=bright,
                           speed=_num("player_leds speed", pld.get("speed", dp.speed), *SPEED_RANGE),
                           duty=_num("player_leds duty", pld.get("duty", dp.duty), 0.05, 0.95))
        mm = mud.get("mode", "off")
        if mm not in MUTE_MODES:
            raise ValueError(f"mute_led mode {mm!r} (have {', '.join(MUTE_MODES)})")
        return cls(name=name, lightbar=lb, player_leds=pl, mute_led=MuteLedSpec(mm))

    def with_(self, *, lightbar: dict | None = None, player_leds: dict | None = None,
              mute_led: str | None = None, name: str | None = None) -> LightProfile:
        """A copy with some fields changed, e.g. p.with_(lightbar={"speed": 2.0}). Validated."""
        d = self.to_dict()
        d["lightbar"].update(lightbar or {})
        d["player_leds"].update(player_leds or {})
        if mute_led is not None:
            d["mute_led"]["mode"] = mute_led
        if name is not None:
            d["name"] = name
        return LightProfile.from_dict(d)


@dataclass(frozen=True)
class LightFrame:
    lightbar_rgb: RGB
    player_leds_mask: int
    player_brightness_level: int  # 0 low, 1 medium, 2 high
    mute_led: int  # 0 off, 1 on, 2 pulse

    def output_fields(self) -> dict[str, Any]:
        """Keyword arguments for OutputState / OutputState.with_() (lightbar_setup is NOT here: once per
        connection, see docs/3d/LIGHT_PROFILES.md)."""
        return {"lightbar": self.lightbar_rgb, "player_leds": self.player_leds_mask,
                "player_brightness": player_brightness_byte(self.player_brightness_level), "mute_led": self.mute_led}


# ------------------------------------------------------------------------------------------------ evaluate
def lightbar_rgb(lb: LightbarSpec, t: float) -> RGB:
    c0 = lb.colours[0]
    k, f = lb.brightness, lb.speed
    mode = lb.mode
    if mode == "off":
        return (0, 0, 0)
    if mode == "steady":
        return _scale(c0, k)
    if mode == "breathe":
        w = 0.5 - 0.5 * math.cos(2.0 * math.pi * f * t)
        return _scale(c0, k * (lb.floor + (1.0 - lb.floor) * w))
    if mode == "pulse":
        p, a = _frac(f * t), 0.08  # 8 % of the period rising (sine quarter), then a cubic decay to the floor
        w = math.sin(0.5 * math.pi * p / a) if p < a else (1.0 - (p - a) / (1.0 - a)) ** 3
        return _scale(c0, k * (lb.floor + (1.0 - lb.floor) * w))
    if mode == "blink":
        on = _frac(f * t) < lb.duty
        if on:
            return _scale(c0, k)
        return _scale(lb.colours[1], k) if len(lb.colours) > 1 else (0, 0, 0)
    if mode == "cycle":
        if len(lb.colours) == 1:
            h, s, v = _rgb_to_hsv(c0)
            if s == 0:
                s = 1.0
            c = _hsv_to_rgb(_frac(h + f * t), s, v if v > 0 else 1.0)
            return _scale(c, k)
        n = len(lb.colours)
        x = _frac(f * t) * n
        i = int(math.floor(x))
        i = n - 1 if i >= n else i
        return _scale(_mix(lb.colours[i], lb.colours[(i + 1) % n], _smooth(x - i)), k)
    if mode == "fade_out":
        x = f * t
        return _scale(c0, k * (1.0 - _smooth(x if x < 1.0 else 1.0)))
    raise ValueError(f"lightbar mode {mode!r}")


def player_mask(pl: PlayerLedSpec, t: float) -> int:
    mode = pl.mode
    if mode == "static":
        return pl.mask & 0x1F
    if mode == "player":
        return PLAYER_MASKS[pl.player]
    if mode == "all_on":
        return 0b11111
    if mode == "off":
        return 0
    if mode == "sweep":  # 0 1 2 3 4 3 2 1 | 0 ...: 8 steps per sweep
        s = int(math.floor(_frac(pl.speed * t) * 8.0))
        s = 7 if s > 7 else s
        return 1 << (s if s <= 4 else 8 - s)
    if mode == "blink":
        return (pl.mask & 0x1F) if _frac(pl.speed * t) < pl.duty else 0
    raise ValueError(f"player_leds mode {mode!r}")


def evaluate(profile: LightProfile, t: float) -> LightFrame:
    """The lights at t seconds after the profile was applied (t < 0 is treated as 0). Deterministic."""
    t = t if t > 0 else 0.0
    pl = profile.player_leds
    return LightFrame(
        lightbar_rgb=lightbar_rgb(profile.lightbar, t),
        player_leds_mask=player_mask(pl, t),
        player_brightness_level=BRIGHTNESS_LEVELS.index(pl.brightness),
        mute_led=MUTE_CODES[profile.mute_led.mode],
    )


def is_animated(profile: LightProfile) -> bool:
    return profile.lightbar.mode not in ("steady", "off") or profile.player_leds.mode in ("sweep", "blink")


def frame_rate_hint(profile: LightProfile) -> float:
    """How often to evaluate + send (Hz). 0 = static: send once. Slow smooth modes (breathe / cycle / fade
    <= 0.5 Hz) look smooth at 30; fast ones and edges (pulse attack, blink, sweep) want 60 (an unchanged frame is
    never re-sent, so a 1 Hz blink still only costs two payloads a second)."""
    if not is_animated(profile):
        return 0.0
    lb = profile.lightbar
    if lb.mode in ("pulse", "blink") or profile.player_leds.mode in ("sweep", "blink") or lb.speed > 0.5:
        return 60.0
    return 30.0


class LightDriver:
    """Tick it from any clock (seconds); returns a LightFrame when one is due AND differs from the last one
    returned, else None. Use one per consumer (device link, 3D viewer)."""

    def __init__(self, profile: LightProfile, t0: float = 0.0) -> None:
        self.set_profile(profile, t0)

    def set_profile(self, profile: LightProfile, t0: float) -> None:
        self.profile, self.t0 = profile, t0
        self.rate = frame_rate_hint(profile)
        self._next = -math.inf
        self._last: LightFrame | None = None

    @property
    def animated(self) -> bool:
        return self.rate > 0

    def tick(self, now: float) -> LightFrame | None:
        if now < self._next:
            return None
        self._next = (now + 1.0 / self.rate - 1e-4) if self.rate else math.inf
        f = evaluate(self.profile, now - self.t0)
        if f == self._last:
            return None
        self._last = f
        return f


# ------------------------------------------------------------------------------------------------ presets
def _p(name: str, lb: LightbarSpec, pl: PlayerLedSpec, mute: str = "off") -> LightProfile:
    return LightProfile(name=name, lightbar=lb, player_leds=pl, mute_led=MuteLedSpec(mute))


BLUE: RGB = (0, 0, 255)
# Basis per preset (docs/3d/LIGHT_PROFILES.md §Presets). "Sony" = observed PS5 console behaviour; rates and exact
# colours are ours (Sony publishes none) unless noted.
PRESETS: dict[str, LightProfile] = {
    # PS5: player 1's lightbar is blue and its indicator is the centre LED (hid-playstation player_ids[0]).
    "ps5_default": _p("ps5_default", LightbarSpec("steady", (BLUE,)), PlayerLedSpec("player", player=1)),
    # Sony: while pairing (Create + PS held) the lightbar blinks blue quickly; player LEDs off. Rate is ours.
    "pairing": _p("pairing", LightbarSpec("blink", (BLUE,), speed=3.0, duty=0.4), PlayerLedSpec("off")),
    # Sony: charging in rest mode, the lightbar slowly pulses orange. Period/colour approximate.
    "charging": _p("charging", LightbarSpec("breathe", ((255, 96, 0),), speed=0.35, floor=0.06),
                   PlayerLedSpec("off")),
    # Our design (no Sony equivalent: the PS5 warns on screen, the controller doesn't flash).
    "low_battery": _p("low_battery", LightbarSpec("pulse", ((255, 0, 0),), speed=0.8, floor=0.04),
                      PlayerLedSpec("player", player=1, brightness="low")),
    # Our design: full hue rotation every ~6.7 s.
    "rainbow": _p("rainbow", LightbarSpec("cycle", ((255, 0, 0),), speed=0.15), PlayerLedSpec("sweep", speed=0.5)),
    # Our design: every light dark (the firmware may still override, e.g. while pairing).
    "stealth": _p("stealth", LightbarSpec("off"), PlayerLedSpec("off")),
    # Extras (our design): a slow warm blend, and a calm dim desk light.
    "sunset": _p("sunset", LightbarSpec("cycle", ((255, 72, 0), (255, 0, 90), (120, 0, 255)), speed=0.06),
                 PlayerLedSpec("player", player=1, brightness="medium")),
    "focus": _p("focus", LightbarSpec("steady", ((255, 190, 120),), brightness=0.35),
                PlayerLedSpec("player", player=1, brightness="low")),
    # Sony's other player numbers (masks: hid-playstation; colours: commonly reported console colours).
    "ps5_player_2": _p("ps5_player_2", LightbarSpec("steady", ((255, 0, 0),)), PlayerLedSpec("player", player=2)),
    "ps5_player_3": _p("ps5_player_3", LightbarSpec("steady", ((0, 255, 0),)), PlayerLedSpec("player", player=3)),
    "ps5_player_4": _p("ps5_player_4", LightbarSpec("steady", ((255, 0, 160),)), PlayerLedSpec("player", player=4)),
}
DEFAULT_PRESET = "ps5_default"


def preset(name: str) -> LightProfile:
    if name not in PRESETS:
        raise ValueError(f"unknown light preset {name!r} (have: {', '.join(PRESETS)})")
    return PRESETS[name]


def with_mode(profile: LightProfile, lightbar_mode: str) -> LightProfile:
    """The same profile with another lightbar mode (demo / settings UI: 'try this colour as a breathe')."""
    return LightProfile.from_dict({**profile.to_dict(), "lightbar": {**profile.to_dict()["lightbar"],
                                                                     "mode": lightbar_mode}})


__all__ = [
    "BRIGHTNESS_LEVELS", "DEFAULT_PRESET", "LIGHTBAR_MODES", "MUTE_MODES", "PLAYER_BRIGHTNESS_BYTES",
    "PLAYER_MASKS", "PLAYER_MODES", "PRESETS", "SPEED_RANGE", "LightDriver", "LightFrame", "LightProfile",
    "LightbarSpec", "MuteLedSpec", "PlayerLedSpec", "evaluate", "frame_rate_hint", "is_animated",
    "lightbar_rgb", "parse_colour", "player_brightness_byte", "player_brightness_level", "player_mask", "preset",
    "with_mode",
]  # fmt: skip
