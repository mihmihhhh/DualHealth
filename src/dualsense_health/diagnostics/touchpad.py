"""Touchpad coverage / jitter test (F18). The pad is 1920 × 1080; we grid it 16 × 9."""

from __future__ import annotations

import statistics
from dataclasses import dataclass, field

from ..protocol.constants import TOUCHPAD_HEIGHT, TOUCHPAD_WIDTH

COLS, ROWS = 16, 9


def cell(x: int, y: int) -> tuple[int, int]:
    return (min(x * COLS // TOUCHPAD_WIDTH, COLS - 1), min(y * ROWS // TOUCHPAD_HEIGHT, ROWS - 1))


@dataclass(slots=True)
class TouchCoverage:
    visited: set[tuple[int, int]] = field(default_factory=set)
    two_finger_seen: bool = False
    clicks: int = 0
    _was_clicked: bool = False

    def feed(self, points: list[tuple[int, int]], clicked: bool) -> None:
        for x, y in points:
            self.visited.add(cell(x, y))
        if len(points) >= 2:
            self.two_finger_seen = True
        if clicked and not self._was_clicked:
            self.clicks += 1
        self._was_clicked = clicked

    @property
    def coverage_pct(self) -> float:
        return len(self.visited) / (COLS * ROWS) * 100

    def missing(self) -> list[tuple[int, int]]:
        return [(c, r) for r in range(ROWS) for c in range(COLS) if (c, r) not in self.visited]


def jitter_px(points: list[tuple[int, int]]) -> float:
    """Std dev (pixels) of a finger held still. A healthy pad shows only a few pixels."""
    if len(points) < 2:
        return 0.0
    return max(statistics.pstdev([p[0] for p in points]), statistics.pstdev([p[1] for p in points]))
