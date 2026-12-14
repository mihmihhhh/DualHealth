"""Adaptive trigger effect blocks (11 bytes each).

Encoding follows Nielk1's "TriggerEffectGenerator" (MIT) and the ranges in Microsoft's GameInput DualSense
sample (PROJECT_NOTES §16.6). The travel is split into 10 zones (0 = top, 9 = fully pressed); strength 1..8.
"""

from __future__ import annotations

from ..i18n import mark

EFFECT_SIZE = 11

MODE_OFF = 0x05
MODE_FEEDBACK = 0x21
MODE_WEAPON = 0x25
MODE_VIBRATION = 0x26
# Unofficial firmware effects (Nielk1: "may be removed in a future firmware"); offered as extras only.
MODE_BOW = 0x22
MODE_GALLOPING = 0x23
MODE_MACHINE = 0x27


def _check(name: str, value: int, lo: int, hi: int) -> None:
    if not lo <= value <= hi:
        raise ValueError(f"{name} must be {lo}..{hi}, got {value}")


def off() -> bytes:
    return bytes([MODE_OFF]) + bytes(EFFECT_SIZE - 1)


def _zones_block(mode: int, active: int, packed: int, tail: bytes = b"") -> bytes:
    body = bytes([mode, active & 0xFF, (active >> 8) & 0xFF]) + packed.to_bytes(4, "little") + tail
    return body + bytes(EFFECT_SIZE - len(body))


def multiple_position_feedback(strengths: list[int]) -> bytes:
    """Resistance per zone: 10 values 0..8 (0 = no resistance in that zone)."""
    if len(strengths) != 10:
        raise ValueError("need 10 strengths")
    active = packed = 0
    for i, s in enumerate(strengths):
        _check("strength", s, 0, 8)
        if s > 0:
            active |= 1 << i
            packed |= ((s - 1) & 7) << (3 * i)
    return _zones_block(MODE_FEEDBACK, active, packed) if active else off()


def feedback(position: int, strength: int) -> bytes:
    """Constant resistance from `position` (0..9) to the end, `strength` 0..8."""
    _check("position", position, 0, 9)
    _check("strength", strength, 0, 8)
    if strength == 0:
        return off()
    return multiple_position_feedback([strength if i >= position else 0 for i in range(10)])


def slope_feedback(start: int, end: int, start_strength: int, end_strength: int) -> bytes:
    """Resistance ramping from start_strength at `start` to end_strength at `end` (e.g. a brake pedal)."""
    _check("start", start, 0, 8)
    _check("end", end, start + 1, 9)
    _check("start_strength", start_strength, 1, 8)
    _check("end_strength", end_strength, 1, 8)
    slope = (end_strength - start_strength) / (end - start)
    strengths = [0] * 10
    for i in range(start, 10):
        strengths[i] = round(start_strength + slope * (i - start)) if i <= end else end_strength
    return multiple_position_feedback(strengths)


def weapon(start: int, end: int, strength: int) -> bytes:
    """Resistance between start and end that 'breaks' like a gun trigger. start 2..7, end start+1..8."""
    _check("start", start, 2, 7)
    _check("end", end, start + 1, 8)
    _check("strength", strength, 0, 8)
    if strength == 0:
        return off()
    zones = (1 << start) | (1 << end)
    body = bytes([MODE_WEAPON, zones & 0xFF, (zones >> 8) & 0xFF, (strength - 1) & 0xFF])
    return body + bytes(EFFECT_SIZE - len(body))


def multiple_position_vibration(frequency: int, amplitudes: list[int]) -> bytes:
    """Trigger buzzes; amplitude per zone 0..8, frequency 1..255 (Hz-ish)."""
    _check("frequency", frequency, 0, 255)
    if len(amplitudes) != 10:
        raise ValueError("need 10 amplitudes")
    if frequency == 0:
        return off()
    active = packed = 0
    for i, a in enumerate(amplitudes):
        _check("amplitude", a, 0, 8)
        if a > 0:
            active |= 1 << i
            packed |= ((a - 1) & 7) << (3 * i)
    if not active:
        return off()
    return _zones_block(MODE_VIBRATION, active, packed, tail=bytes([0, 0, frequency]))


def vibration(position: int, amplitude: int, frequency: int) -> bytes:
    """Buzz from `position` (0..9) to the end, amplitude 0..8, frequency 0..255."""
    _check("position", position, 0, 9)
    _check("amplitude", amplitude, 0, 8)
    return multiple_position_vibration(frequency, [amplitude if i >= position else 0 for i in range(10)])


def bow(start: int, end: int, strength: int, snap: int) -> bytes:
    """Like Weapon, plus a snap-back force that pushes the trigger back. start 0..8, end start+1..8."""
    _check("start", start, 0, 8)
    _check("end", end, start + 1, 8)
    _check("strength", strength, 0, 8)
    _check("snap", snap, 0, 8)
    if strength == 0 or snap == 0:
        return off()
    pair = ((strength - 1) & 7) | (((snap - 1) & 7) << 3)
    zones = (1 << start) | (1 << end)
    body = bytes([MODE_BOW, zones & 0xFF, (zones >> 8) & 0xFF, pair & 0xFF, (pair >> 8) & 0xFF])
    return body + bytes(EFFECT_SIZE - len(body))


def galloping(start: int, end: int, first_foot: int, second_foot: int, frequency: int) -> bytes:
    """Rhythmic two-beat pulse (only noticeable at low frequency). feet 0..6 / first+1..7."""
    _check("start", start, 0, 8)
    _check("end", end, start + 1, 9)
    _check("first_foot", first_foot, 0, 6)
    _check("second_foot", second_foot, first_foot + 1, 7)
    _check("frequency", frequency, 0, 255)
    if frequency == 0:
        return off()
    ratio = (second_foot & 7) | ((first_foot & 7) << 3)
    zones = (1 << start) | (1 << end)
    body = bytes([MODE_GALLOPING, zones & 0xFF, (zones >> 8) & 0xFF, ratio & 0xFF, frequency])
    return body + bytes(EFFECT_SIZE - len(body))


def machine(start: int, end: int, amplitude_a: int, amplitude_b: int, frequency: int, period: int) -> bytes:
    """Alternates between two vibration amplitudes (0..7) every `period` (tenths of a second)."""
    _check("start", start, 0, 8)
    _check("end", end, start + 1, 9)
    _check("amplitude_a", amplitude_a, 0, 7)
    _check("amplitude_b", amplitude_b, 0, 7)
    _check("frequency", frequency, 0, 255)
    _check("period", period, 0, 255)
    if frequency == 0:
        return off()
    pair = (amplitude_a & 7) | ((amplitude_b & 7) << 3)
    zones = (1 << start) | (1 << end)
    body = bytes([MODE_MACHINE, zones & 0xFF, (zones >> 8) & 0xFF, pair & 0xFF, frequency, period])
    return body + bytes(EFFECT_SIZE - len(body))


# Presets shown in the UI (names from PROJECT_NOTES §8): name → (description, effect). The English name is the id
# the code looks up; the UI shows tr(name) and tr(description).
PRESETS: dict[str, tuple[str, bytes]] = {
    mark("Off"): (mark("Normal trigger, no resistance."), off()),
    mark("Light"): (mark("Soft, even resistance over the whole pull."), feedback(0, 2)),
    mark("Medium"): (mark("Moderate resistance over the whole pull."), feedback(0, 5)),
    mark("Heavy"): (mark("Strong resistance over the whole pull."), feedback(0, 8)),
    mark("Gun (single shot)"): (mark("A wall, then it breaks like a trigger firing."), weapon(4, 7, 7)),
    mark("Machine gun"): (mark("Fast buzz once pressed past the top."), vibration(2, 6, 25)),
    mark("Bow"): (mark("Tension builds, then snaps back when you let go."), bow(1, 7, 7, 6)),
    mark("Brake pedal"): (mark("Soft at first, harder the further you press."), slope_feedback(0, 9, 1, 8)),
    mark("Galloping"): (mark("Rhythmic two-beat pulse, like hooves."), galloping(0, 9, 3, 6, 4)),
    mark("Two-stage"): (mark("Light first half, then a stiff second stage."),
                        multiple_position_feedback([0, 0, 2, 2, 2, 8, 8, 8, 8, 8])),
}
