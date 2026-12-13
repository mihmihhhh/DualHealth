"""Battery runs and honest estimates (PROJECT_NOTES §18).

The controller only reports 11 levels (0–10), so a single reading is ±5 %. We never measure from "when we connected":
we time the moments the level *changes*. Each change-to-change segment covers exactly one 10 % step, so partial
sessions (plugged in at 50 %, stopped at 30 %) still produce exact data. Segments are pooled per level, which also
captures the non-linear curve of a Li-ion cell (the last 10 % of a charge is slower than the first).

Runs: a *discharge* run is continuous time on battery; a *charge* run is continuous time on the cable. A run ends when
the mode changes or the controller goes offline. Runs are never stitched across an offline gap (we can't see what
happened, e.g. play on the console), except a quick hand-over between the app window and the background tracker.
"""

from __future__ import annotations

import statistics
import time
from dataclasses import dataclass

from ..storage.history import FULL_LEVEL, HistoryStore

STABLE_S = 30.0  # a new level must hold this long before it counts (levels can flicker at a boundary)
# app ↔ tracker hand-over: continue the same run if it was last seen this recently. The holder refreshes last_seen
# once a minute (recorder flush), so the window must cover a whole minute plus the switch: with 20 s, a hand-over
# after the other side had held the controller under a minute split the run in two (owner's test, 2026-12-13).
RESUME_S = 60.0 + 20.0
DISCHARGING, CHARGING, FULL = 0x0, 0x1, 0x2


def mode_of(charging: int) -> str | None:
    if charging == DISCHARGING:
        return "discharge"
    if charging in (CHARGING, FULL):
        return "charge"
    return None  # error states: don't time anything


class BatteryTracker:
    """Fed ~10×/s with (wall time, level 0–10, charging nibble). Only touches the database when something changes."""

    def __init__(self, store: HistoryStore, cid: str, transport: str, now: float | None = None) -> None:
        self.store, self.cid, self.transport = store, cid, transport
        self.run_id: int | None = None
        self.mode: str | None = None
        self.level: int | None = None
        self._cand: tuple[int, float] | None = None  # (level, first seen) waiting for STABLE_S
        now = now or time.time()
        old = store.open_run(cid)
        if old is not None:
            if now - old["last_seen"] <= RESUME_S and old["transport"] == transport:
                self.run_id, self.mode, self.level = old["id"], old["kind"], old["level"]
                self.heartbeat(now)  # this process holds the run now: say so at once, not at the next flush
            else:
                store.end_run(old["id"], old["last_seen"], self._offline_reason(old["kind"], old["level"]))

    @staticmethod
    def _offline_reason(kind: str, level: int) -> str:
        return "depleted" if kind == "discharge" and level == 0 else "offline"

    def feed(self, now: float, level: int, charging: int) -> None:
        mode = mode_of(charging)
        if charging == FULL:
            level = FULL_LEVEL
        if mode != self.mode:
            self._end(now, {"charge": "charging", "discharge": "unplugged"}.get(mode or "", "error"))
            self.mode, self.level, self._cand = mode, level, None
            if mode is not None:
                self.run_id = self.store.start_run(self.cid, mode, self.transport, now, level)
            return
        if mode is None or level == self.level:
            self._cand = None
            return
        # ignore the wrong direction (a discharging battery "recovers" a little after load drops)
        if (mode == "discharge" and level > self.level) or (mode == "charge" and level < self.level):
            self._cand = None
            return
        if level == FULL_LEVEL:  # FULL is a state change from the controller itself: no flicker, accept at once
            self._accept(now, level)
            return
        if self._cand is None or self._cand[0] != level:
            self._cand = (level, now)
        elif now - self._cand[1] >= STABLE_S:
            self._accept(self._cand[1], level)  # timestamp = when it first appeared, not when we believed it

    def _accept(self, ts: float, level: int) -> None:
        assert self.run_id is not None and self.level is not None
        self.store.add_transition(self.run_id, ts, self.level, level)
        self.store.run_seen(self.run_id, ts, level)
        self.level, self._cand = level, None

    def heartbeat(self, now: float) -> None:
        if self.run_id is not None and self.level is not None:
            self.store.run_seen(self.run_id, now, self.level)

    def _end(self, now: float, reason: str) -> None:
        if self.run_id is not None:
            self.store.end_run(self.run_id, now, reason)
        self.run_id = None

    def close(self, now: float, handover: bool = False) -> None:
        """handover=True: the other process (app/tracker) takes the controller now; leave the run open to resume."""
        if self.run_id is None:
            return
        if handover:
            self.heartbeat(now)
        else:
            self._end(now, self._offline_reason(self.mode or "", self.level if self.level is not None else -1))


# ---------------------------------------------------------------------------------------------- estimates
@dataclass(frozen=True)
class Estimate:
    kind: str  # discharge | charge
    rate_pct_h: float | None  # pooled average, % per hour
    full_h: float | None  # a full 100 % → 0 % (or 0 → 100 %) at that rate, per-level aware
    steps: int  # 10 % steps measured
    confidence: str  # none | low | medium | high | measured
    complete_runs: int
    per_level_s: dict[int, float]  # median seconds spent at each level

    @property
    def usable(self) -> bool:
        return self.rate_pct_h is not None


def confidence_for(steps: int, complete: int) -> str:
    if complete:
        return "measured"
    if steps >= 6:
        return "high"
    if steps >= 3:
        return "medium"
    return "low" if steps else "none"


def estimate(runs: list[dict], kind: str) -> Estimate:
    """Pool every level-to-level segment of the given runs (newest first, as HistoryStore.runs returns them)."""
    per_level: dict[int, list[float]] = {}
    steps, seconds, complete = 0, 0.0, 0
    for run in runs:
        tr = run["transitions"]
        for (t0, _f0, lvl), (t1, _f1, nxt) in zip(tr, tr[1:], strict=False):
            n = abs(nxt - lvl)
            if n != 1 or t1 <= t0:
                continue  # skipped levels (e.g. a pause we didn't see) are not one clean step
            per_level.setdefault(lvl, []).append(t1 - t0)
            steps += 1
            seconds += t1 - t0
        if kind == "discharge" and run.get("ended_reason") == "depleted" and run.get("start_level", 0) >= 10:
            complete += 1
        if kind == "charge" and run.get("level") == FULL_LEVEL and run.get("start_level", 99) <= 1:
            complete += 1
    rate = steps * 10 / (seconds / 3600) if steps and seconds > 0 else None
    medians = {lvl: statistics.median(v) for lvl, v in per_level.items()}
    full = None
    if rate:
        # discharge: the time spent at levels 9..0 = 100 % → empty (level 10 is the "full" plateau above it);
        # charge: levels 0..10, the last one being the slow top-off until the controller reports FULL
        levels = range(0, 10) if kind == "discharge" else range(0, 11)
        full = sum(medians.get(lvl, 36000 / rate) for lvl in levels) / 3600
    return Estimate(kind, rate, full, steps, confidence_for(steps, complete), complete, medians)


def time_left_s(est: Estimate, level: int, since_change_s: float | None) -> float | None:
    """Discharging: seconds until empty. since_change_s = how long ago the level dropped to this value (None if we
    haven't seen it change yet, which makes the answer rougher)."""
    if not est.usable or level < 0:
        return None
    step = 36000 / est.rate_pct_h  # seconds per 10 %
    here = est.per_level_s.get(level, step)
    in_level = here / 2 if since_change_s is None else max(0.0, here - since_change_s)
    return in_level + sum(est.per_level_s.get(lvl, step) for lvl in range(level - 1, -1, -1))


def time_to_full_s(est: Estimate, level: int, since_change_s: float | None) -> float | None:
    """Charging: seconds until the controller reports FULL."""
    if level >= FULL_LEVEL:
        return 0.0
    if not est.usable:
        return None
    step = 36000 / est.rate_pct_h
    here = est.per_level_s.get(level, step)
    in_level = here / 2 if since_change_s is None else max(0.0, here - since_change_s)
    return in_level + sum(est.per_level_s.get(lvl, step) for lvl in range(level + 1, FULL_LEVEL))
