"""Motion sensor test (F19): resting gyro bias/noise and accelerometer gravity check (≈1 g at rest)."""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass

from ..i18n import tr
from .sticks import Verdict

GYRO_BIAS_OK = 1.0  # °/s
GYRO_BIAS_BAD = 3.0
GYRO_NOISE_OK = 0.5  # °/s std dev
G_TOLERANCE_OK = 0.05  # g
G_TOLERANCE_BAD = 0.15


@dataclass(frozen=True, slots=True)
class MotionResult:
    gyro_bias: tuple[float, float, float]
    gyro_noise: float
    gravity_g: float
    moved: bool
    verdict: Verdict

    def summary(self) -> str:
        if self.moved:
            return tr("The controller moved during the test. Put it flat on a table, don't touch it, and retest.")
        b = max(abs(x) for x in self.gyro_bias)
        if self.verdict is Verdict.GOOD:
            return tr("Motion sensors work: gyro drift {drift:.2f}°/s, noise {noise:.2f}°/s, gravity reads "
                      "{gravity:.2f} g (should be 1.00).", drift=b, noise=self.gyro_noise, gravity=self.gravity_g)
        return (tr("Motion sensors look off: gyro drift {drift:.2f}°/s, noise {noise:.2f}°/s, gravity reads "
                   "{gravity:.2f} g (should be 1.00).", drift=b, noise=self.gyro_noise, gravity=self.gravity_g)
                + " " + tr("Gyro aiming may slowly wander."))


def analyse_motion(gyro: list[tuple[float, float, float]], accel: list[tuple[float, float, float]]) -> MotionResult:
    """Calibrated samples (°/s and g) with the controller resting flat."""
    if not gyro or not accel:
        raise ValueError("no samples")
    bias = tuple(statistics.fmean(s[i] for s in gyro) for i in range(3))
    noise = max(statistics.pstdev([s[i] for s in gyro]) for i in range(3))
    gravity = statistics.fmean(math.sqrt(x * x + y * y + z * z) for x, y, z in accel)
    moved = noise > 3.0 or max(math.dist(a, accel[0]) for a in accel) > 0.3
    worst_bias = max(abs(x) for x in bias)
    if worst_bias > GYRO_BIAS_BAD or abs(gravity - 1) > G_TOLERANCE_BAD:
        verdict = Verdict.BAD
    elif worst_bias > GYRO_BIAS_OK or noise > GYRO_NOISE_OK or abs(gravity - 1) > G_TOLERANCE_OK:
        verdict = Verdict.WATCH
    else:
        verdict = Verdict.GOOD
    return MotionResult(bias, noise, gravity, moved, verdict)
