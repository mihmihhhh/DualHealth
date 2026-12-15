"""Button statistics from EVERY report: press counts, press durations, chatter and impossibly short presses.

Fed from the reader thread (full rate, ~250 Hz); the UI reads a snapshot. PROJECT_NOTES §7.1 / §7.2.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field

from ..i18n import tr, trn
from ..protocol.input_report import ControllerState

CHATTER_MS = 15.0  # release → press again faster than this = bouncing contact
IMPOSSIBLE_PRESS_MS = 5.0  # a human can't press and release this fast
ROLLOVER_MS = 25.0  # a D-pad blip this close to another D-pad direction = thumb rolling across the rocker
DPAD = ("dpad_up", "dpad_down", "dpad_left", "dpad_right")


@dataclass(slots=True)
class ButtonStats:
    presses: int = 0
    chatter: int = 0
    too_short: int = 0
    rollover: int = 0  # D-pad blips next to another direction (normal thumb roll, not a fault)
    total_ms: float = 0.0
    longest_ms: float = 0.0
    _down_at: float | None = None
    _up_at: float | None = None

    @property
    def mean_ms(self) -> float:
        return self.total_ms / self.presses if self.presses else 0.0


@dataclass(slots=True)
class ButtonTracker:
    stats: dict[str, ButtonStats] = field(default_factory=dict)
    _prev: set[str] = field(default_factory=set)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def feed(self, s: ControllerState, t: float) -> None:
        pressed = set(s.buttons.pressed())
        with self._lock:
            for name in pressed - self._prev:
                st = self.stats.setdefault(name, ButtonStats())
                st.presses += 1
                if st._up_at is not None and (t - st._up_at) * 1000 < CHATTER_MS:
                    st.chatter += 1
                st._down_at = t
            for name in self._prev - pressed:
                st = self.stats.setdefault(name, ButtonStats())
                if st._down_at is not None:
                    ms = (t - st._down_at) * 1000
                    st.total_ms += ms
                    st.longest_ms = max(st.longest_ms, ms)
                    if ms < IMPOSSIBLE_PRESS_MS:
                        if name in DPAD and self._near_other_dpad(name, t):
                            st.rollover += 1
                        else:
                            st.too_short += 1
                st._up_at = t
                st._down_at = None
            self._prev = pressed

    def _near_other_dpad(self, name: str, t: float) -> bool:
        for other in DPAD:
            if other == name or other not in self.stats:
                continue
            o = self.stats[other]
            if o._down_at is not None or (o._up_at is not None and (t - o._up_at) * 1000 < ROLLOVER_MS):
                return True
        return False

    def snapshot(self) -> dict[str, ButtonStats]:
        with self._lock:
            return {k: ButtonStats(v.presses, v.chatter, v.too_short, v.rollover, v.total_ms, v.longest_ms)
                    for k, v in self.stats.items()}

    def reset(self) -> None:
        with self._lock:
            self.stats.clear()


MIN_TAPS = 10  # fewer taps than this can't show a bounce reliably: ask for more instead of judging


def chatter_summary(name: str, expected: int, st: ButtonStats | None) -> tuple[str, str]:
    """Result of 'press this button N times quickly'. Returns (verdict, sentence).
    Judged on what the contact did (bounces, impossibly short presses), never on whether the person tapped exactly
    `expected` times: nobody counts their taps (owner, 2026-12-13). Too few taps = "retest", with the count shown."""
    got = st.presses if st else 0
    chatter = st.chatter if st else 0
    short = st.too_short if st else 0
    if got == 0:
        return "watch", tr("{name} wasn't pressed. Start the test and tap it about {expected} times.",
                           name=name, expected=expected)
    if chatter or short:
        return "bad", tr("{name}: {got} presses registered, with {chatter} bounce(s) and {short} impossibly short "
                         "press(es). The contact may be dirty or worn.",
                         name=name, got=got, chatter=chatter, short=short)
    if got < MIN_TAPS:
        return "watch", trn("Only {n} taps of {name}: not enough to judge. Tap it about {expected} times and "
                            "retest.", "Only {n} taps of {name}: not enough to judge. Tap it about {expected} "
                            "times and retest.", got, name=name, expected=expected)
    return "good", trn("{name} works: {n} taps registered cleanly, no bouncing.",
                       "{name} works: {n} taps registered cleanly, no bouncing.", got, name=name)
