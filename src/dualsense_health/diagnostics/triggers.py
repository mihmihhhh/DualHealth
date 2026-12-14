"""Trigger range test: does the analog value reach 0 and 255, and does the digital bit agree?

Works at any pressing speed: a "dead spot" is only counted when the trigger was moving slowly on both sides
of a sudden jump (a real dead band in the sensor), not when the user simply presses fast.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..i18n import tr, trn
from .sticks import Verdict

FULL = 250  # analog value that counts as a full press
RELEASED = 2  # analog value that counts as fully released
JUMP = 24  # sudden change between two reports
SLOW = 6  # "moving slowly" step size around that jump


@dataclass(frozen=True, slots=True)
class TriggerResult:
    name: str
    min_value: int
    max_value: int
    presses: int  # full press + release cycles detected
    full_press_reached: bool
    release_clean: bool
    digital_threshold: int | None  # analog value when the digital bit first turned on
    gaps: int  # sudden jumps surrounded by slow movement (possible dead band)
    verdict: Verdict

    def summary(self) -> str:
        """One plain-language sentence for the UI."""
        if self.presses == 0 and self.max_value < 30:
            return tr("{name} wasn't pressed during the test. Start the test and squeeze the trigger.",
                      name=self.name)
        if not self.full_press_reached:
            return tr("{name} only reached {value} of 255. Press it all the way down and retest; "
                      "if it still stops short, the trigger may be sticking or worn.",
                      name=self.name, value=self.max_value)
        if not self.release_clean:
            return tr("{name} doesn't return to 0 when released (lowest {value}). "
                      "It may be sticking; retest without touching it at the end.",
                      name=self.name, value=self.min_value)
        if self.gaps > 3:
            return trn("{name} reached the full range, but skipped values {n} times while moving slowly. "
                       "Retest slowly; if it repeats, the sensor may have a dead spot.",
                       "{name} reached the full range, but skipped values {n} times while moving slowly. "
                       "Retest slowly; if it repeats, the sensor may have a dead spot.",
                       self.gaps, name=self.name)
        text = trn("{name} works: full range 0 → 255 over {n} press(es), no dead spots.",
                   "{name} works: full range 0 → 255 over {n} press(es), no dead spots.",
                   self.presses, name=self.name)
        if self.digital_threshold:
            text += " " + tr("The click registers at {value}.", value=self.digital_threshold)
        return text


def _count_presses(values: list[int]) -> int:
    presses, armed = 0, True
    for v in values:
        if armed and v >= FULL:
            presses += 1
            armed = False
        elif not armed and v <= RELEASED + 8:
            armed = True
    return presses


def _slow_jumps(values: list[int]) -> int:
    gaps = 0
    for i in range(1, len(values) - 2):
        jump = abs(values[i + 1] - values[i])
        if jump <= JUMP or min(values[i], values[i + 1]) <= 10:
            continue
        before = abs(values[i] - values[i - 1])
        after = abs(values[i + 2] - values[i + 1])
        if before <= SLOW and after <= SLOW:
            gaps += 1
    return gaps


def analyse_trigger(samples: list[tuple[int, bool]], name: str = tr("Trigger")) -> TriggerResult:
    """samples = (analog 0..255, digital bit) while the user fully presses and releases a few times."""
    if not samples:
        raise ValueError("no samples")
    values = [v for v, _ in samples]
    lo, hi = min(values), max(values)
    threshold = next((v for v, d in samples if d), None)
    presses = _count_presses(values)
    gaps = _slow_jumps(values)
    full = hi >= FULL
    clean = lo <= RELEASED
    if not full or not clean:
        verdict = Verdict.BAD if hi < 230 or lo > 10 else Verdict.WATCH
    elif gaps > 3:
        verdict = Verdict.WATCH
    else:
        verdict = Verdict.GOOD
    return TriggerResult(name, lo, hi, presses, full, clean, threshold, gaps, verdict)
