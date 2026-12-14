"""Stick analysis: rest offset/jitter (drift check) and circularity (outer range check)."""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass
from enum import StrEnum

from .. import i18n
from ..i18n import mark, tr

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

    @property
    def stuck(self) -> bool:
        """An axis resting more than ~35 % out is a sensor fault, not drift (second controller, 2026-12-12)."""
        return self.offset_pct >= STUCK_PCT

    def _lead(self, name: str, tail: str = "") -> str:
        """The first sentence of the summary: where the stick rests. tail: "" | "jitters" | "still" | "nobody"."""
        off, where = self.offset_pct, direction_word(self.direction)
        if self.direction == "centred":
            if tail == "jitters":
                return tr("{name} rests centred, and jitters.", name=name)
            if tail == "still":
                return tr("{name} rests centred and holds still.", name=name)
            return tr("{name} rests centred.", name=name)
        if tail == "jitters":
            return tr("{name} rests {pct:.1f}% off centre ({where}), and jitters.", name=name, pct=off, where=where)
        if tail == "still":
            return tr("{name} rests {pct:.1f}% off centre ({where}) and holds still.", name=name, pct=off,
                      where=where)
        if tail == "nobody":
            return tr("{name} rests {pct:.1f}% off centre ({where}) with nobody touching it.", name=name, pct=off,
                      where=where)
        return tr("{name} rests {pct:.1f}% off centre ({where}).", name=name, pct=off, where=where)

    def summary(self, name: str) -> str:
        if self.touched:
            return (tr("The controller moved during the test, so this {what} result isn't reliable.",
                       what=i18n.lower(name))
                    + " " + tr("Put it on a flat surface, don't touch it, and run the test again."))
        dz = self.suggested_deadzone_pct
        if self.stuck:
            return (self._lead(name, "nobody") + " "
                    + tr("That's too far to be drift: the stick's sensor isn't reporting its position (a broken or "
                         "dirty sensor track, or its connection). Recalibrating and deadzones can't fix it. "
                         "Restart the controller and test again; if it stays, the stick module needs repair or "
                         "replacement."))
        if self.verdict is Verdict.GOOD:
            return (self._lead(name, "still") + " " + tr("No drift.") + " "
                    + tr("Games hide anything under 5%; a deadzone of {dz}% covers it fully.", dz=dz))
        lead = self._lead(name, "jitters" if self.jitter_pct >= JITTER_WARN else "")
        if self.verdict is Verdict.WATCH:
            return lead + " " + tr("Slight drift: set a deadzone of {dz}% in your games and keep an eye on it.",
                                   dz=dz)
        return lead + " " + tr("Noticeable drift: use a deadzone of {dz}% now; recalibrating or cleaning may help.",
                               dz=dz)


DIRECTION_WORDS = {  # the code (what the analysis returns, and the UI compares) → the word to show
    "down": mark("down"), "up": mark("up"), "left": mark("left"), "right": mark("right"),
    "up-left": mark("up-left"), "up-right": mark("up-right"), "down-left": mark("down-left"),
    "down-right": mark("down-right"), "centred": mark("centred"),
}


def direction_word(direction: str) -> str:
    return tr(DIRECTION_WORDS[direction]) if direction in DIRECTION_WORDS else direction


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


STUCK_PCT = 35.0  # resting this far out = the sensor isn't reading (see RestResult.stuck)


# ---------------------------------------------------------------------------------------------- centre return (§46)
RETURN_OK = 3.0  # % spread of where the stick comes back to after being let go: a healthy spring lands within ~2 counts
RETURN_WARN = 6.0
FLICK_OUT = 0.6  # a push counts once the stick is past 60 % of its travel …
SETTLED_PCT = 1.2  # … and it has "landed" when it moves less than this for SETTLE_N samples in a row
SETTLE_S = 0.25  # how long "still" must last; in samples that depends on the link (250/s USB, ~66/s Bluetooth)
SETTLE_N = 60  # = SETTLE_S at 250 Hz (USB)


def settle_samples(rate_hz: float) -> int:
    return max(12, round(rate_hz * SETTLE_S))


@dataclass(frozen=True, slots=True)
class ReturnResult:
    releases: int
    landings: tuple[tuple[float, float], ...]  # resting (x, y) after each release
    worst_pct: float  # farthest landing from the true centre, % of full deflection
    spread_pct: float  # farthest landing from the average landing, %: how inconsistent the spring is
    direction: str  # where it tends to land (average), e.g. "up-left"
    verdict: Verdict
    suggested_deadzone_pct: int

    def summary(self, name: str) -> str:
        if self.releases < 3:
            return tr("{name}: push it to the edge and let go at least 3 times to measure how it comes back.",
                      name=name)
        dz, where = self.suggested_deadzone_pct, direction_word(self.direction)
        if self.spread_pct < RETURN_OK and self.worst_pct >= 2.0:
            if self.spread_pct < 1.5:
                lead = tr("{name} comes back to the same spot every time, up to {worst:.1f}% off centre ({where}).",
                          name=name, worst=self.worst_pct, where=where)
            else:
                lead = tr("{name} comes back to nearly the same spot each time (within {spread:.1f}%), up to "
                          "{worst:.1f}% off centre ({where}).", name=name, spread=self.spread_pct,
                          worst=self.worst_pct, where=where)
            return lead + " " + tr("That's mostly a steady offset, not wear, so recalibrating the centre fixes most "
                                   "of it; a {dz}% deadzone hides the rest.", dz=dz)
        if self.verdict is Verdict.GOOD:
            return (tr("{name} comes back to the centre every time (within {spread:.1f}%).",
                       name=name, spread=self.spread_pct) + " " + tr("Healthy spring."))
        if self.spread_pct >= RETURN_OK:
            return (tr("{name} lands up to {worst:.1f}% off centre after being let go, and in different places "
                       "each time (spread {spread:.1f}%): a slack or worn centring spring.",
                       name=name, worst=self.worst_pct, spread=self.spread_pct)
                    + " " + tr("Calibration can only aim at the average; a deadzone of {dz}% hides the rest. "
                               "Lasting fix: replace the stick module or its spring.", dz=dz))
        return (tr("{name} lands up to {worst:.1f}% off centre after being let go, and in different places "
                   "each time (spread {spread:.1f}%): a consistent offset.",
                   name=name, worst=self.worst_pct, spread=self.spread_pct)
                + " " + tr("Recalibrating the centre fixes it."))


class ReturnTracker:
    """Finds releases and landings one sample at a time (so a live flow can feed it as reports arrive)."""

    def __init__(self, rate_hz: float = 250.0) -> None:
        self.n = settle_samples(rate_hz)  # counting samples at 250 Hz made a Bluetooth landing wait ~0.9 s
        self.landings: list[tuple[float, float]] = []
        self._out = False
        self._window: list[tuple[int, int]] = []

    def feed(self, x: int, y: int) -> None:
        r = math.hypot(to_unit(x), to_unit(y))
        if r >= FLICK_OUT:
            self._out, self._window = True, []
            return
        if not self._out:
            return
        w = self._window
        w.append((x, y))
        if len(w) > self.n:
            w.pop(0)
        if len(w) == self.n:
            mx = statistics.fmean(p[0] for p in w)
            my = statistics.fmean(p[1] for p in w)
            spread = max(math.hypot(p[0] - mx, p[1] - my) for p in w) / HALF_RANGE * 100
            if spread < SETTLED_PCT and math.hypot(to_unit(mx), to_unit(my)) < 0.3:
                self.landings.append((mx, my))
                self._out, self._window = False, []


def analyse_returns(points: list[tuple[int, int]]) -> ReturnResult:
    """A stream of one stick's (x, y) while the user flicks it to the edge and lets go, several times. Each release is
    found (out past FLICK_OUT, then back), and the place it settles is measured. Drift that comes and goes with each
    release, rather than a fixed offset, is the signature of a worn spring, not of bad calibration."""
    tracker = ReturnTracker()
    for x, y in points:
        tracker.feed(x, y)
    landings = tracker.landings
    if not landings:
        return ReturnResult(0, (), 0.0, 0.0, "centred", Verdict.GOOD, 3)
    ax = statistics.fmean(p[0] for p in landings)
    ay = statistics.fmean(p[1] for p in landings)
    # With 6+ landings, ignore the single most extreme one: a flick that wasn't fully let go (a thumb brushing the
    # stick) shouldn't turn a healthy spring into "worn"
    def robust_max(values: list[float]) -> float:
        values = sorted(values)
        return values[-2] if len(values) >= 6 else values[-1]

    worst = robust_max([math.hypot(x - REST_CENTRE, y - REST_CENTRE) for x, y in landings]) / HALF_RANGE * 100
    spread = robust_max([math.hypot(x - ax, y - ay) for x, y in landings]) / HALF_RANGE * 100
    if worst >= REST_WARN or spread >= RETURN_WARN:
        verdict = Verdict.BAD
    elif worst >= REST_OK or spread >= RETURN_OK:
        verdict = Verdict.WATCH
    else:
        verdict = Verdict.GOOD
    direction = _direction((ax - REST_CENTRE) / HALF_RANGE, (ay - REST_CENTRE) / HALF_RANGE)
    return ReturnResult(len(landings), tuple(landings), worst, spread, direction, verdict,
                        max(3, math.ceil(worst + 1.0)))
