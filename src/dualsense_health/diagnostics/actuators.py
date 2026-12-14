"""Automatic actuator health check (F21): vibrate one side at a time and let the controller's own accelerometer
measure it. Verified 2026-12-12 on the owner's controller: rest ≈ 4 mg; rumble 180–200 → 118–159 mg per side;
HD haptic 150 Hz → left 14 mg, right 58 mg (the accelerometer sits nearer the right actuator)."""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass

from ..i18n import tr
from .sticks import Verdict

STRONG_RATIO = 8.0  # vibration must be at least this many times the resting noise
WEAK_RATIO = 3.0


def vibration_mg(accel_g: list[tuple[float, float, float]]) -> float:
    """Spread of the acceleration magnitude, in milli-g."""
    if len(accel_g) < 5:
        return 0.0
    return statistics.pstdev([math.sqrt(x * x + y * y + z * z) for x, y, z in accel_g]) * 1000


@dataclass(frozen=True, slots=True)
class ActuatorResult:
    side: str
    rest_mg: float
    rumble_mg: float
    verdict: Verdict

    @property
    def ratio(self) -> float:
        return self.rumble_mg / max(self.rest_mg, 0.5)

    def summary(self) -> str:
        if self.verdict is Verdict.GOOD:
            return tr("{side} actuator works ({mg:.0f} mg, {ratio:.0f}× resting).",
                      side=self.side, mg=self.rumble_mg, ratio=self.ratio)
        if self.verdict is Verdict.WATCH:
            return (tr("{side} actuator is weak ({mg:.0f} mg, {ratio:.0f}× resting).",
                       side=self.side, mg=self.rumble_mg, ratio=self.ratio)
                    + " " + tr("Put the controller on a table and test again."))
        return (tr("{side} actuator didn't move ({mg:.0f} mg).", side=self.side, mg=self.rumble_mg)
                + " " + tr("It may be faulty or disconnected."))


def analyse_actuator(side: str, rest: list, during: list) -> ActuatorResult:
    rest_mg, mg = vibration_mg(rest), vibration_mg(during)
    ratio = mg / max(rest_mg, 0.5)
    verdict = Verdict.GOOD if ratio >= STRONG_RATIO else Verdict.WATCH if ratio >= WEAK_RATIO else Verdict.BAD
    return ActuatorResult(side, rest_mg, mg, verdict)
