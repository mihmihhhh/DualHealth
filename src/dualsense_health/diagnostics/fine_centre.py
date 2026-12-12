"""Fine centre: set each stick's stored centre value so its resting output is exactly 128.

Works on the controller's own calibration numbers (read/write via the finetune reports, protocol/calibration.py),
so it needs no hands: the sticks just rest. Model verified on the owner's controller (2026-12-12): output ≈
128 + (raw − centre) / (edge − centre) × 127.5 per half-axis; raising a centre value by N lowers the resting output
accordingly (RX +40 moved the right stick from 132 to 128).
"""

from __future__ import annotations

AXES = {  # axis: (centre field, negative-side edge, positive-side edge)
    "LX": ("LX", "LL", "LR"),
    "LY": ("LY", "LT", "LB"),
    "RX": ("RX", "RL", "RR"),
    "RY": ("RY", "RT", "RB"),
}
TARGET = 128.0
GOOD_ENOUGH = 0.5  # counts of output


def corrected_values(values: dict[str, int], rest: dict[str, float]) -> dict[str, int]:
    """rest = mean resting output per axis (LX, LY, RX, RY). Returns new calibration values."""
    out = dict(values)
    for axis, (c, neg, pos) in AXES.items():
        delta = rest[axis] - TARGET
        if abs(delta) < GOOD_ENOUGH:
            continue
        centre = values[c]
        span = (values[pos] - centre) if delta > 0 else (centre - values[neg])
        out[c] = int(round(centre + delta / 127.5 * span))
    return out


def worst_offset(rest: dict[str, float]) -> float:
    return max(abs(v - TARGET) for v in rest.values())
