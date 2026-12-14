"""Lightbar, player LEDs and mute LED checks (F24). No Qt.

A test is a list of steps; `LightSequence` walks through them one `advance()` at a time (the page calls it from a
timer, the tool script from a loop) and always puts the lights back. The controller can't report what its lights are
doing, so the verdict is the person's ("Did each light up?"); the app only checks that the controller accepted the
reports. Output bytes: PROJECT_NOTES §16.4 / §33.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..i18n import mark, tr
from ..protocol.output_report import OutputState

# What Sony's Linux driver gives a fresh controller: lightbar blue at 50 %, player 1 (the centre LED).
DEFAULT_LIGHTBAR = (0, 0, 128)
DEFAULT_PLAYER_LEDS = 0b00100

# Player LED bits, left to right as drawn in the UI (bit 0 = leftmost: from the community docs, UNVERIFIED by eye).
PLAYER_LED_BITS = (0x01, 0x02, 0x04, 0x08, 0x10)
LIGHTBAR_COLOURS = ((mark("Red"), (255, 0, 0)), (mark("Green"), (0, 255, 0)), (mark("Blue"), (0, 0, 255)),
                    (mark("White"), (255, 255, 255)))
BRIGHTNESS_STEPS = (0.12, 0.35, 1.0)

MUTE_OFF, MUTE_ON, MUTE_PULSE = 0, 1, 2
LIGHT_FIELDS = ("lightbar", "player_leds", "mute_led")


@dataclass(frozen=True, slots=True)
class LightStep:
    label: str
    seconds: float
    lightbar: tuple[int, int, int] | None = None
    player_leds: int | None = None
    mute_led: int | None = None

    def patch(self) -> dict:
        return {k: v for k, v in (("lightbar", self.lightbar), ("player_leds", self.player_leds),
                                  ("mute_led", self.mute_led)) if v is not None}


def scaled(rgb: tuple[int, int, int], f: float) -> tuple[int, int, int]:
    f = min(max(f, 0.0), 1.0)
    return tuple(int(round(v * f)) for v in rgb)  # type: ignore[return-value]


def lightbar_steps(seconds: float = 0.7) -> list[LightStep]:
    """Red, green, blue, white; then white dim → bright (brightness is the RGB level: the lightbar has no other)."""
    steps = [LightStep(tr(name), seconds, lightbar=rgb) for name, rgb in LIGHTBAR_COLOURS]
    steps += [LightStep(tr("Brightness {pct}%", pct=round(f * 100)), seconds, lightbar=scaled((255, 255, 255), f))
              for f in BRIGHTNESS_STEPS]
    return steps


def player_steps(seconds: float = 0.5) -> list[LightStep]:
    """The five LEDs one by one, then all together."""
    steps = [LightStep(tr("LED {n}", n=i + 1), seconds, player_leds=bit) for i, bit in enumerate(PLAYER_LED_BITS)]
    steps.append(LightStep(tr("All five"), seconds * 2, player_leds=0x1F))
    return steps


def mute_led_steps() -> list[LightStep]:
    return [LightStep(tr("Off"), 0.7, mute_led=MUTE_OFF), LightStep(tr("On"), 1.2, mute_led=MUTE_ON),
            LightStep(tr("Pulsing"), 1.8, mute_led=MUTE_PULSE)]


def battery_leds(level: int) -> int:
    """Battery level 0..10 → how many of the five LEDs (filled from the left), at least one."""
    n = min(5, max(1, (level + 1) // 2))
    return sum(PLAYER_LED_BITS[:n])


def battery_colour(level: int) -> tuple[int, int, int]:
    if level >= 6:
        return (0, 200, 90)
    if level >= 3:
        return (230, 150, 0)
    return (230, 30, 30)


def battery_step(level: int, seconds: float = 3.0) -> LightStep:
    return LightStep(tr("Battery {low}–{high}%", low=level * 10, high=min(level * 10 + 10, 100)), seconds,
                     lightbar=battery_colour(level), player_leds=battery_leds(level))


def led_count(mask: int) -> int:
    return bin(mask & 0x1F).count("1")


class LightSequence:
    """Plays steps on a controller through `hub.send`; `restore()` always puts the lights back.

    Restore = what the app had set before, or Sony's driver defaults if the app never set anything (the controller
    can't tell us what it was showing). Fields the app hadn't set are released afterwards (None), so later reports
    don't keep claiming the lights."""

    def __init__(self, hub, steps: list[LightStep]) -> None:
        self.hub = hub
        self.steps = list(steps)
        self.before: OutputState = hub.output
        self.index = -1
        self.finished = False
        self.failed = False
        self._touched: set[str] = set()

    @property
    def current(self) -> LightStep | None:
        return self.steps[self.index] if 0 <= self.index < len(self.steps) else None

    def advance(self) -> LightStep | None:
        """Show the next step. Returns it, or None once everything is done and restored (or the controller left)."""
        if self.finished:
            return None
        self.index += 1
        if self.index >= len(self.steps):
            self.restore()
            return None
        step = self.steps[self.index]
        patch = step.patch()
        if not self.hub.send(self.hub.output.with_(**patch)):
            self.failed = True
            self.finished = True  # the controller is gone: nothing to restore
            return None
        self._touched |= set(patch)
        return step

    def restore(self) -> None:
        if self.finished and not self._touched:
            return
        self.finished = True
        if not self._touched:
            return
        b = self.before
        back = {}
        if "lightbar" in self._touched:
            back["lightbar"] = b.lightbar or DEFAULT_LIGHTBAR
        if "player_leds" in self._touched:
            back["player_leds"] = b.player_leds if b.player_leds is not None else DEFAULT_PLAYER_LEDS
        if "mute_led" in self._touched:
            back["mute_led"] = b.mute_led if b.mute_led is not None else MUTE_OFF
        out = self.hub.output
        if self.hub.send(out.with_(**back)):
            release = {k: None for k in self._touched if getattr(b, k) is None}
            if release:
                self.hub.send(self.hub.output.with_(**release))
        self._touched = set()


def reset_state(hub) -> bool:
    """Lights back to Sony's driver defaults (the 'Reset lights' menu item)."""
    ok = hub.send(hub.output.with_(lightbar=DEFAULT_LIGHTBAR, player_leds=DEFAULT_PLAYER_LEDS, mute_led=MUTE_OFF))
    if ok:
        hub.send(hub.output.with_(lightbar=None, player_leds=None, mute_led=None))
    return ok


__all__ = [
    "BRIGHTNESS_STEPS", "DEFAULT_LIGHTBAR", "DEFAULT_PLAYER_LEDS", "LIGHTBAR_COLOURS", "LIGHT_FIELDS", "LightSequence",
    "LightStep", "MUTE_OFF", "MUTE_ON", "MUTE_PULSE", "PLAYER_LED_BITS", "battery_colour", "battery_leds",
    "battery_step", "led_count", "lightbar_steps", "mute_led_steps", "player_steps", "reset_state", "scaled",
]
