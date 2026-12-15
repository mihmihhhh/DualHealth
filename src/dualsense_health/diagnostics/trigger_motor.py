"""Automatic adaptive-trigger motor test.

The app commands Feedback resistance at zones 1..9 and reads back where the motor-driven arm actually sits
(input readback `stop`). A healthy motor reaches every commanded zone (stop == zone or zone - 1) quickly;
the arm moves ~12 ms per zone, so even a full parked-to-top move takes under 0.2 s. A dead
motor stays parked at 9; a weak/slipping one lands short or takes too long.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..i18n import tr
from .sticks import Verdict

ZONES = list(range(1, 10))
SETTLE_OK_S = 0.25
SETTLE_WARN_S = 0.5


def expected_stop(zone: int) -> int:
    return max(zone - 1, 0)


def reached(zone: int, stop: int) -> bool:
    """The reported zone depends on approach direction (measured: from above it reads `zone`, from below
    `zone - 1`), so either counts as reached. 9 means "parked" and never counts: a dead motor sits there, and a
    working one reports 8 for zone 9 (verified live: parked → zone 9 reads 8)."""
    return stop != 9 and stop in (zone, expected_stop(zone))


@dataclass(frozen=True, slots=True)
class MotorStep:
    zone: int
    stop: int  # reported after settling
    settle_s: float | None  # time until the reported stop reached the expected one (None = never)


@dataclass(frozen=True, slots=True)
class MotorResult:
    name: str
    steps: tuple[MotorStep, ...]
    reached: int
    slowest_s: float | None
    verdict: Verdict

    def summary(self) -> str:
        n = len(self.steps)
        if self.reached == 0:
            return tr("{name} motor didn't move at all (arm stayed parked). The adaptive trigger motor may be "
                      "dead or disconnected, or another app is overriding the triggers.", name=self.name)
        if self.reached < n:
            missed = [s.zone for s in self.steps if s.settle_s is None]
            return tr("{name} motor reached {reached} of {total} positions (missed zone(s) {missed}). "
                      "It may be weak or the gear may slip. Run the test again to confirm.",
                      name=self.name, reached=self.reached, total=n, missed=missed)
        ms = (self.slowest_s or 0.0) * 1000
        if self.verdict is Verdict.WATCH:
            return tr("{name} motor reached every position, but slowly (slowest move {ms:.0f} ms). "
                      "Keep an eye on it.", name=self.name, ms=ms)
        return tr("{name} motor works: reached all {total} positions, slowest move {ms:.0f} ms.",
                  name=self.name, total=n, ms=ms)


def analyse_motor(name: str, steps: list[MotorStep]) -> MotorResult:
    reached = [s for s in steps if s.settle_s is not None]
    slowest = max((s.settle_s for s in reached), default=None)
    if len(reached) < len(steps):
        verdict = Verdict.BAD
    elif slowest is not None and slowest > SETTLE_WARN_S:
        verdict = Verdict.BAD
    elif slowest is not None and slowest > SETTLE_OK_S:
        verdict = Verdict.WATCH
    else:
        verdict = Verdict.GOOD
    return MotorResult(name, tuple(steps), len(reached), slowest, verdict)
