"""DualSense → Xbox 360 (XUSB / XInput) report: the pure mapping, testable on any system (§85).

Layout as every Xbox game expects it (the positions, not the names: Cross is where A is):
    Cross → A      Circle → B      Square → X      Triangle → Y
    L1 → LB        R1 → RB         L2 / R2 → LT / RT (0–255, analog)
    L3 / R3 → left / right stick click
    Options → Start    Create → Back    PS → Guide
    Touchpad click → Back (as DS4Windows and Steam do: many players reach for it)
    D-pad (8 directions) → the four D-pad bits
    Mute → nothing (it stays the controller's microphone button)
Sticks are passed through unprocessed (games apply their own deadzones); Y is flipped (DualSense down = 255,
XInput up = +32767). The value is symmetric: the resting centre 128 gives 0, both extremes reach full scale.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..protocol.constants import Hat

DPAD_UP, DPAD_DOWN, DPAD_LEFT, DPAD_RIGHT = 0x0001, 0x0002, 0x0004, 0x0008
START, BACK, LEFT_THUMB, RIGHT_THUMB = 0x0010, 0x0020, 0x0040, 0x0080
LEFT_SHOULDER, RIGHT_SHOULDER, GUIDE = 0x0100, 0x0200, 0x0400
A, B, X, Y = 0x1000, 0x2000, 0x4000, 0x8000

BUTTONS = (("cross", A), ("circle", B), ("square", X), ("triangle", Y), ("l1", LEFT_SHOULDER),
           ("r1", RIGHT_SHOULDER), ("l3", LEFT_THUMB), ("r3", RIGHT_THUMB), ("options", START), ("create", BACK),
           ("touchpad", BACK), ("ps", GUIDE))
HAT = {Hat.N: DPAD_UP, Hat.NE: DPAD_UP | DPAD_RIGHT, Hat.E: DPAD_RIGHT, Hat.SE: DPAD_DOWN | DPAD_RIGHT,
       Hat.S: DPAD_DOWN, Hat.SW: DPAD_DOWN | DPAD_LEFT, Hat.W: DPAD_LEFT, Hat.NW: DPAD_UP | DPAD_LEFT}


@dataclass(frozen=True)
class XusbReport:
    buttons: int = 0
    left_trigger: int = 0
    right_trigger: int = 0
    lx: int = 0
    ly: int = 0
    rx: int = 0
    ry: int = 0


def axis(v: int, flip: bool = False) -> int:
    """0–255 (centre 128) → -32768..32767. Symmetric: 0 → -32768, 128 → 0, 255 → 32767."""
    v = max(0, min(255, int(v)))
    out = (v - 128) * 256 if v < 128 else (v - 128) * 32767 // 127
    if flip:
        out = -out - 1 if out < 0 else -out  # keep inside int16: -(-32768) would overflow
        out = max(-32768, min(32767, out))
    return out


def buttons(b) -> int:
    word = 0
    for name, bit in BUTTONS:
        if getattr(b, name, False):
            word |= bit
    return word | HAT.get(b.hat, 0)


def from_state(s) -> XusbReport:
    """A ControllerState as the Xbox 360 pad a game will see."""
    return XusbReport(buttons=buttons(s.buttons), left_trigger=max(0, min(255, s.l2)),
                      right_trigger=max(0, min(255, s.r2)), lx=axis(s.left_x), ly=axis(s.left_y, flip=True),
                      rx=axis(s.right_x), ry=axis(s.right_y, flip=True))


def rumble(large: int, small: int) -> tuple[int, int]:
    """An Xbox game's rumble (large / low-frequency, small / high-frequency, 0–255) → the DualSense's motors
    (rumble_left is the large one, rumble_right the small one: OutputState)."""
    return max(0, min(255, int(large))), max(0, min(255, int(small)))


__all__ = ["XusbReport", "axis", "buttons", "from_state", "rumble"]
