"""Stick analysis: rest offset/jitter (drift check) and circularity (outer range check)."""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass
from enum import StrEnum

CENTRE = 127.5  # geometric middle of 0..255 (used for range/circularity)
REST_CENTRE = 128  # the value a perfectly centred DualSense stick reports at rest (verified after calibration)
HALF_RANGE = 127.5

# Thresholds in % of full deflection. Typical game deadzones are ~5-10 %, so an offset under
# ~5 % is invisible in games; above ~8 % it starts to leak through small deadzones.
REST_OK = 5.0
REST_WARN = 8.0
JITTER_WARN = 1.5  # ~2 raw counts from the mean; a healthy resting stick is 0-1 count


class Verdict(StrEnum):
    GOOD = "good"
    WATCH = "watch"
    BAD = "bad"


def to_unit(v: float) -> float:
    """0..255 raw → -1..1 (positive = right / down, as reported)."""
    return (v - CENTRE) / HALF_RANGE


TOUCH_GYRO_DPS = 2.5  # above this the controller was moved/held during a hands-off test


@dataclass(frozen=True, slots=True)
class RestResult:
    samples: int
    mean_x: float
    mean_y: float
    offset_pct: float  # distance of the mean from centre, % of full deflection
    jitter_pct: float  # largest distance of any sample from the mean, %
    direction: str  # e.g. "down", "up-left", "centred"
    verdict: Verdict
    suggested_deadzone_pct: int = 0
    touched: bool = False  # gyro says the controller moved: result not trustworthy

    def summary(self, name: str) -> str:
        if self.touched:
            return (f"The controller moved during the test, so this {name.lower()} result isn't reliable. "
                    "Put it on a flat surface, don't touch it, and run the test again.")
        rest = f"rests {self.offset_pct:.1f}% off centre ({self.direction})" if self.direction != "centred" \
            else "rests centred"
        if self.verdict is Verdict.GOOD:
            return (f"{name} {rest} and holds still. No drift. Games hide anything under 5%; "
                    f"a deadzone of {self.suggested_deadzone_pct}% covers it fully.")
        if self.verdict is Verdict.WATCH:
            return (f"{name} {rest}{', and jitters' if self.jitter_pct >= JITTER_WARN else ''}. Slight drift: "
                    f"set a deadzone of {self.suggested_deadzone_pct}% in your games and keep an eye on it.")
        return (f"{name} {rest}{', and jitters' if self.jitter_pct >= JITTER_WARN else ''}. Noticeable drift: "
                f"use a deadzone of {self.suggested_deadzone_pct}% now; recalibrating or cleaning may help.")


def _direction(dx: float, dy: float, min_pct: float = 1.0) -> str:
    parts = []
    if abs(dy) * 100 >= min_pct:
        parts.append("down" if dy > 0 else "up")
    if abs(dx) * 100 >= min_pct:
        parts.append("right" if dx > 0 else "left")
    return "-".join(parts) or "centred"


def analyse_rest(points: list[tuple[int, int]], gyro_dps: list[float] | None = None) -> RestResult:
    """Points recorded with the stick untouched. gyro_dps = |angular rate| per sample, to prove nobody held it."""
    if not points:
        raise ValueError("no samples")
    mx = statistics.fmean(p[0] for p in points)
    my = statistics.fmean(p[1] for p in points)
    dx, dy = (mx - REST_CENTRE) / HALF_RANGE, (my - REST_CENTRE) / HALF_RANGE
    offset = math.hypot(dx, dy) * 100
    jitter = max(math.hypot(p[0] - mx, p[1] - my) for p in points) / HALF_RANGE * 100
    if offset >= REST_WARN or jitter >= JITTER_WARN * 2:
        verdict = Verdict.BAD
    elif offset >= REST_OK or jitter >= JITTER_WARN:
        verdict = Verdict.WATCH
    else:
        verdict = Verdict.GOOD
    deadzone = max(3, math.ceil(offset + jitter + 1.0))
    touched = bool(gyro_dps) and max(gyro_dps) > TOUCH_GYRO_DPS
    return RestResult(len(points), mx, my, offset, jitter, _direction(dx, dy), verdict, deadzone, touched)


@dataclass(frozen=True, slots=True)
class CircularityResult:
    coverage_pct: float  # share of 36 x 10° sectors visited at the edge
    mean_radius: float  # 1.0 = a perfect circle at full deflection
    error_pct: float  # mean |r - 1| over covered sectors (what gamepad testers call "circularity error")
    min_radius: float
    weakest_angle_deg: int | None
    verdict: Verdict
    sector_radius: tuple[float, ...]


SECTORS = 36


def analyse_circularity(points: list[tuple[int, int]]) -> CircularityResult:
    """Points recorded while the user rotates the stick around its outer edge several times."""
    best = [0.0] * SECTORS
    for x, y in points:
        ux, uy = to_unit(x), to_unit(y)
        r = math.hypot(ux, uy)
        if r < 0.5:
            continue  # not at the edge
        ang = (math.degrees(math.atan2(-uy, ux)) + 360) % 360  # 0° = right, 90° = up
        s = int(ang // (360 / SECTORS)) % SECTORS
        best[s] = max(best[s], r)
    covered = [r for r in best if r > 0]
    coverage = len(covered) / SECTORS * 100
    if not covered:
        return CircularityResult(0.0, 0.0, 100.0, 0.0, None, Verdict.BAD, tuple(best))
    # A square gate reaches ~1.41 at the diagonals once clipped; DualSense output is clipped to the box,
    # so cap at sqrt(2) and compare against the ideal circle (1.0).
    err = statistics.fmean(abs(min(r, math.sqrt(2)) - 1.0) for r in covered) * 100
    rmin = min(covered)
    weakest = best.index(rmin) * (360 // SECTORS) + 5
    if coverage < 90:
        verdict = Verdict.WATCH  # incomplete test
    elif rmin < 0.85 or err > 15:
        verdict = Verdict.BAD
    elif rmin < 0.93 or err > 8:
        verdict = Verdict.WATCH
    else:
        verdict = Verdict.GOOD
    return CircularityResult(coverage, statistics.fmean(covered), err, rmin, weakest, verdict, tuple(best))
