"""HealthRecorder: the lean per-report hot path shared by the background tracker and the app window.

Fed every raw input report (USB 0x01 or Bluetooth 0x31, with the offset of the common block). Costs a few integer
operations per report; heavier work runs at 50 Hz (motion), 10 Hz (rest, reach, battery) or once a minute (writing).
Timing uses the controller's own sensor clock (3 MHz), because the tracker reads reports in 100 ms batches and wall
time can't resolve millisecond presses.

What it learns (PROJECT_NOTES §7):
- stick rest position (median per minute), how much it varies (IQR), and the furthest reach per direction
- trigger travel (max per minute)
- presses per button, bounce/chatter (re-press < 15 ms), impossible presses (< 5 ms), stick spikes (a one-report jump)
- phantom inputs: a button or stick input while the controller lies perfectly still (gyro) before AND after it.
  Real presses always shake the controller (measured: still ≤ 4 counts of gyro change, held ≥ 95, §34.2)
- a button stuck down for minutes while nobody touches the controller
- battery level changes → battery runs (battery.py)
- knocks: the accelerometer passing 3.5 g (a drop, a throw, a punch; play and normal handling stay well under) is
  logged as an "impact" with its peak and whether the controller was falling just before (free fall ≈ 0 g). The
  accelerometer tops out at about 4 g, so a "pinned" reading means at least that much (§39)
"""

from __future__ import annotations

import sqlite3
import statistics
import threading
import time
from collections import deque

from ..protocol.encode import BUTTON_BITS
from ..storage.history import HistoryStore
from .battery import BatteryTracker

FLUSH_S = 60.0
MOTION_S = 0.02 - 1e-4  # motion checks: 50 a second (a hair early, so float rounding never skips a USB slot)
SLOW_S = 0.1 - 1e-4  # sticks/triggers/battery: 10 a second
TS_HZ = 3_000_000
# Bluetooth's counter wraps at 16. A jump in the controller's clock worth 16+ reports is read as 16+ lost, but only
# if it is long: at Windows' ~690 reports/s (vs the Mac's ~66) 16 reports are 23 ms, and the controller pausing for
# that long without losing anything is common, so short jumps can't be told apart. On the owner's PC a fresh
# Bluetooth link logged ~150,000 "lost" a minute out of ~37,000 received (§81). The Mac's 16 reports are ~240 ms:
# unchanged there.
UNWRAP_MIN_TS = TS_HZ // 10  # 100 ms of controller time
TICK_MIN_TS = TS_HZ // 2000  # 0.5 ms: no real spacing is shorter; a smaller learnt spacing would inflate every jump
# Reports can't go missing faster than time passes: over the session the controller's clock may not run ahead of the
# computer's by more than this. A running total, not per step: a reader that fell behind gets a backlog in one burst
# (the Mac's throttled tracker, §31), so ONE step's computer time says nothing; the totals still agree.
AHEAD_SLACK_S = 0.1
AHEAD_CREDIT_S = 1.0  # a long quiet spell on the computer's side can excuse at most this much controller time
AHEAD_DECAY = 0.999  # per report: two clocks' tiny rate difference never piles up over hours
CHATTER_S = 0.015
IMPOSSIBLE_S = 0.005
STILL_RANGE = 12  # gyro counts of change within 0.2 s; resting ≤ 4, holding ≥ 95 (measured)
STILL_BEFORE_S = 2.0  # still this long before an input …
STILL_AFTER_S = 0.4  # … and still right after it → phantom
STUCK_S = 120.0
STICK_OUT = 40  # displacement from 128 that counts as "the stick was pushed"
REST_BAND = 20
SPIKE_JUMP = 100
SPIKE_RETURN = 10
ISSUES_FIRST_S = 300  # the known-issues record is brought up to date 5 min after recording starts…
ISSUES_EVERY_S = 3600  # …then hourly (health/issues.sync_history), on its own thread: reading never pauses
MAX_TRIES = 5  # a write that fails this often (e.g. a bad row) is dropped so it can't block the rest
ACC_PER_G = 8192
IMPACT_HI = (0x70, 0x8F)  # accel high byte for |raw| ≥ 28672 ≈ 3.5 g: a cheap per-report test
IMPACT_WINDOW_S = 0.12  # collect the peak over this long, then log one event
IMPACT_QUIET_S = 2.0  # a bounce or a series of hits within this counts as the same knock
PINNED = 32000
FREEFALL_RAW2 = (0.35 * ACC_PER_G) ** 2  # |a| below 0.35 g …
FREEFALL_SAMPLES = 8  # … for 8 samples at 50 Hz (0.16 s) = falling
FREEFALL_RECENT_S = 0.6  # a fall that ended this recently explains the impact

_SHIFT = {7: 0, 8: 8, 9: 16}
BIT_NAMES: dict[int, str] = {(bit << _SHIFT[byte]).bit_length() - 1: name for name, (byte, bit) in BUTTON_BITS.items()}
BIT_NAMES.update({24: "dpad_up", 25: "dpad_right", 26: "dpad_down", 27: "dpad_left"})
DPAD_BITS = 0xF << 24
IGNORE_PHANTOM = {"ps"}  # pressing PS on a resting controller to wake it is normal
_HAT = [0b0001, 0b0011, 0b0010, 0b0110, 0b0100, 0b1100, 0b1000, 0b1001, 0, 0, 0, 0, 0, 0, 0, 0]  # up,right,down,left


def _s16(lo: int, hi: int) -> int:
    v = lo | hi << 8
    return v - 65536 if v & 0x8000 else v


class _Minute:
    __slots__ = ("reports", "dropped", "presses", "chatter", "short", "spikes", "buckets", "moving", "rest",
                 "reach", "trig_max", "battery", "charging")

    def __init__(self) -> None:
        self.reports = self.dropped = self.spikes = self.buckets = self.moving = 0
        self.presses: dict[str, int] = {}
        self.chatter: dict[str, int] = {}
        self.short: dict[str, int] = {}
        self.rest: tuple[list, list] = ([], [])
        self.reach = [[255, 0, 255, 0], [255, 0, 255, 0]]  # per stick: min x, max x, min y, max y
        self.trig_max = [0, 0]
        self.battery: int | None = None
        self.charging: int | None = None

    def as_dict(self, transport: str) -> dict:
        def rest(points):
            if len(points) < 5:
                return None
            xs, ys = [p[0] for p in points], [p[1] for p in points]
            qx, qy = statistics.quantiles(xs, n=4), statistics.quantiles(ys, n=4)
            return {"x": statistics.median_low(xs), "y": statistics.median_low(ys), "n": len(points),
                    "iqr": round(max(qx[2] - qx[0], qy[2] - qy[0]), 2)}

        moved = [r if r[1] else None for r in self.reach]
        return {"reports": self.reports, "dropped": self.dropped, "transport": transport,
                "presses": self.presses, "chatter": self.chatter, "short": self.short, "spikes": self.spikes,
                "moving": round(self.moving / self.buckets, 3) if self.buckets else None,
                "rest": [rest(self.rest[0]), rest(self.rest[1])], "reach": moved, "trig_max": self.trig_max,
                "battery": self.battery, "charging": self.charging}


class HealthRecorder:
    def __init__(self, store: HistoryStore, cid: str, product_id: int, transport: str, source: str,
                 now: float | None = None) -> None:
        now = now or time.time()
        self.store, self.cid, self.transport = store, cid, transport
        self._issues_at = (now or time.time()) + ISSUES_FIRST_S
        self._issues_thread: threading.Thread | None = None
        store.touch_controller(cid, product_id, now)
        self.session = store.begin_session(cid, source, transport, now)
        self.battery = BatteryTracker(store, cid, transport, now)
        self.m = _Minute()
        self._flush_at = now + FLUSH_S
        self._seq: int | None = None
        self._ts: int | None = None
        self.t = 0.0  # device clock, seconds
        self._buttons = 0
        self._down_at: dict[int, float] = {}
        self._up_at: dict[int, float] = {}
        self._stuck_reported: set[int] = set()
        self._gmin = [32767] * 3
        self._gmax = [-32768] * 3
        self._gn = 0
        self.last_motion = -1e9  # device time of the last 0.2 s window with movement
        self._pending: list[tuple[float, str, dict]] = []
        self._p1 = [128] * 4
        self._p2 = [128] * 4
        self._armed = [False] * 4
        self._hist = (deque(maxlen=10), deque(maxlen=10))
        self._out = [False, False]
        self.events: list[tuple[str, dict]] = []  # recent, for the UI (also stored)
        self._impact: list | None = None  # [start t, peak raw, pinned]
        self._impact_quiet_until = -1.0
        self._ff_count = 0
        self._fell_at = -1e9
        self._next_motion = self._next_slow = 0.0
        self._bt_tick = 0.0  # usual controller-clock spacing between Bluetooth reports (learnt)
        self._wall = 0.0  # the computer's time at the previous report
        self._ahead = 0.0  # how far the controller's clock has run ahead of the computer's, in seconds (decaying)
        self._motion_n = self._slow_n = 0
        self._backlog: list[tuple] = []  # writes that failed (database busy/locked, disk full): retried later
        self.write_errors = 0

    # ------------------------------------------------------------------------------------------ hot path
    def feed(self, r, off: int, now: float | None = None) -> None:
        m = self.m
        m.reports += 1
        if r[0] == 0x31:  # Bluetooth: the real counter is the header's high nibble (input_report.raw_seq)
            seq, mask = r[1] >> 4, 0x0F
        else:
            seq, mask = r[off + 6], 0xFF
        ts = r[off + 27] | r[off + 28] << 8 | r[off + 29] << 16 | r[off + 30] << 24
        dt = (ts - self._ts) & 0xFFFFFFFF if self._ts is not None else 0
        wall = now if now is not None else time.monotonic()
        if self._seq is not None:
            gap = (seq - self._seq) & mask
            if mask == 0x0F:
                gap = self._bt_step(gap, dt, wall - self._wall)
            if gap > 1:
                m.dropped += gap - 1
        self._seq = seq
        self._wall = wall
        if self._ts is not None:
            self.t += dt / TS_HZ if dt < 5 * TS_HZ else 0.004  # a huge jump = reconnect; don't invent time
        self._ts = ts
        t = self.t

        hx, hy, hz = r[off + 22], r[off + 24], r[off + 26]  # accel high bytes
        lo, hi = IMPACT_HI
        if lo <= hx <= hi or lo <= hy <= hi or lo <= hz <= hi or self._impact is not None:
            self._knock(r, off, t)

        b0 = r[off + 7]
        buttons = (b0 & 0xF0) | r[off + 8] << 8 | (r[off + 9] & 0x07) << 16 | _HAT[b0 & 0x0F] << 24
        if buttons != self._buttons:
            self._on_buttons(buttons, t)

        p1, p2, armed = self._p1, self._p2, self._armed
        for k in range(4):
            v = r[off + k]
            big = abs(v - p1[k]) > SPIKE_JUMP
            if big and armed[k] and abs(v - p2[k]) <= SPIKE_RETURN:
                m.spikes += 1
                self._event("spike", {"axis": ("lx", "ly", "rx", "ry")[k], "value": p1[k]})
                big = False
            armed[k] = big
            p2[k] = p1[k]
            p1[k] = v

        # Scheduled on the controller's own clock, not by counting reports: USB sends 250 a second but Bluetooth
        # ~66, and "every 5th report" made the 50 Hz checks run at 13 Hz there (a short drop went unseen). The
        # report count is only a fallback for a clock that doesn't move (a frozen sensor).
        n = m.reports
        if t >= self._next_motion or n - self._motion_n >= 25:
            self._next_motion = t + MOTION_S if t - self._next_motion > MOTION_S else self._next_motion + MOTION_S
            self._motion_n = n
            self._motion(r, off, t)
        if t >= self._next_slow or n - self._slow_n >= 125:
            self._next_slow = t + SLOW_S if t - self._next_slow > SLOW_S else self._next_slow + SLOW_S
            self._slow_n = n
            self._slow(r, off, t, now if now is not None else time.time())

    def _bt_step(self, gap: int, dt: int, wall_s: float) -> int:
        """One Bluetooth step: unwrap the counter only if the running clock totals agree (AHEAD_SLACK_S)."""
        if dt >= 5 * TS_HZ:  # a reconnect: start the totals afresh
            self._ahead = 0.0
            return self._bt_unwrap(gap, dt)
        base = self._ahead * AHEAD_DECAY - wall_s
        believed = base + dt / TS_HZ
        trust = believed <= AHEAD_SLACK_S
        out = self._bt_unwrap(gap, dt, trust)
        # a jump we didn't believe counts as one ordinary step, so it can't keep blocking real losses later
        step = dt / TS_HZ if trust or out != gap or self._bt_tick <= 0 or dt / self._bt_tick <= 15.5 else \
            self._bt_tick / TS_HZ
        self._ahead = max(base + step, -AHEAD_CREDIT_S)
        return out

    def _bt_unwrap(self, gap: int, dt: int, trust: bool = True) -> int:
        """The Bluetooth counter only counts to 16, so losing 16 reports in a row looked like losing none. The
        controller's clock says how much time really passed: with the usual spacing between reports learnt from
        clean steps, a jump worth 16+ reports is unwrapped (gap + 16k). Unknown spacing, or a reconnect-sized jump
        (over 5 s): trust the counter."""
        tick = self._bt_tick
        if gap == 1 and TICK_MIN_TS <= dt < TS_HZ // 10:
            self._bt_tick = dt if tick == 0.0 else tick + (dt - tick) / 32  # slow average: one late report can't skew
        elif tick > 0 and UNWRAP_MIN_TS <= dt < 5 * TS_HZ and trust:
            # …and only when the computer's clock agrees that much time passed (_bt_step): a controller clock that
            # jumps about, as on a fresh link, can't invent losses
            est = dt / tick
            if est > 15.5:
                gap += 16 * round((est - gap) / 16)
        return gap

    # ------------------------------------------------------------------------------------------ buttons
    def _on_buttons(self, buttons: int, t: float) -> None:
        m = self.m
        changed = buttons ^ self._buttons
        self._buttons = buttons
        while changed:
            low = changed & -changed
            bit = low.bit_length() - 1
            changed ^= low
            name = BIT_NAMES.get(bit, f"bit{bit}")
            if buttons & low:  # pressed
                m.presses[name] = m.presses.get(name, 0) + 1
                if not low & DPAD_BITS and t - self._up_at.get(bit, -1.0) < CHATTER_S:
                    m.chatter[name] = m.chatter.get(name, 0) + 1
                self._down_at[bit] = t
                if name not in IGNORE_PHANTOM:
                    self._candidate(t, "button", {"button": name})
            else:
                down = self._down_at.pop(bit, None)
                if down is not None and not low & DPAD_BITS and t - down < IMPOSSIBLE_S:
                    m.short[name] = m.short.get(name, 0) + 1
                self._up_at[bit] = t
                self._stuck_reported.discard(bit)

    # ------------------------------------------------------------------------------------------ knocks
    def _knock(self, r, off: int, t: float) -> None:
        o = off + 21
        a = [_s16(r[o + 2 * k], r[o + 2 * k + 1]) for k in range(3)]
        peak = max(abs(v) for v in a)
        imp = self._impact
        if imp is None:
            if t < self._impact_quiet_until or peak < 28672:
                return
            self._impact = imp = [t, 0.0, False]
        mag = (a[0] * a[0] + a[1] * a[1] + a[2] * a[2]) ** 0.5
        imp[1] = max(imp[1], mag)
        imp[2] = imp[2] or peak >= PINNED
        if t - imp[0] >= IMPACT_WINDOW_S:
            self._impact = None
            self._impact_quiet_until = t + IMPACT_QUIET_S
            fell = imp[0] - self._fell_at <= FREEFALL_RECENT_S
            self._event("impact", {"peak_g": round(imp[1] / ACC_PER_G, 1), "pinned": imp[2], "fell": fell})

    # ------------------------------------------------------------------------------------------ 50 Hz
    def _motion(self, r, off: int, t: float) -> None:
        o = off + 15
        gmin, gmax = self._gmin, self._gmax
        for k in range(3):
            v = _s16(r[o + 2 * k], r[o + 2 * k + 1])
            if v < gmin[k]:
                gmin[k] = v
            if v > gmax[k]:
                gmax[k] = v
        ax, ay, az = (_s16(r[off + 21 + 2 * k], r[off + 22 + 2 * k]) for k in range(3))
        if ax * ax + ay * ay + az * az < FREEFALL_RAW2:
            self._ff_count += 1
            if self._ff_count >= FREEFALL_SAMPLES:
                self._fell_at = t
        else:
            self._ff_count = 0
        self._gn += 1
        if self._gn < 10:
            return
        moving = max(gmax[k] - gmin[k] for k in range(3)) > STILL_RANGE
        self._gmin, self._gmax, self._gn = [32767] * 3, [-32768] * 3, 0
        self.m.buckets += 1
        if moving:
            self.m.moving += 1
            self.last_motion = t
        if self._pending:
            self._resolve(t)

    def still_for(self, t: float | None = None) -> float:
        return (self.t if t is None else t) - self.last_motion

    def _candidate(self, t: float, kind: str, detail: dict) -> None:
        if t - self.last_motion >= STILL_BEFORE_S:
            self._pending.append((t, kind, detail))

    def _resolve(self, t: float) -> None:
        keep = []
        for cand in self._pending:
            ct, kind, detail = cand
            if self.last_motion >= ct - 0.2:
                continue  # it moved right after: a real hand
            if t - ct >= STILL_AFTER_S:
                self._event("phantom", {"input": kind, **detail})
            else:
                keep.append(cand)
        self._pending = keep

    # ------------------------------------------------------------------------------------------ 10 Hz
    def _slow(self, r, off: int, t: float, now: float) -> None:
        m = self.m
        for s in (0, 1):
            x, y = r[off + 2 * s], r[off + 2 * s + 1]
            reach = m.reach[s]
            if x < reach[0]:
                reach[0] = x
            if x > reach[1]:
                reach[1] = x
            if y < reach[2]:
                reach[2] = y
            if y > reach[3]:
                reach[3] = y
            out = max(abs(x - 128), abs(y - 128)) > STICK_OUT
            if out and not self._out[s]:
                self._candidate(t, "stick", {"stick": "left" if s == 0 else "right"})
            self._out[s] = out
            h = self._hist[s]
            h.append((x, y))
            if abs(x - 128) <= REST_BAND and abs(y - 128) <= REST_BAND and len(h) == h.maxlen:
                xs = [p[0] for p in h]
                ys = [p[1] for p in h]
                if max(xs) - min(xs) <= 6 and max(ys) - min(ys) <= 6:  # untouched for a second (worn sticks jitter)
                    m.rest[s].append((x, y))
        l2, r2 = r[off + 4], r[off + 5]
        if l2 > m.trig_max[0]:
            m.trig_max[0] = l2
        if r2 > m.trig_max[1]:
            m.trig_max[1] = r2
        status = r[off + 52]
        level, charging = min(status & 0x0F, 10), status >> 4
        m.battery, m.charging = level, charging
        try:
            self.battery.feed(now, level, charging)
        except sqlite3.Error:
            self.write_errors += 1  # one missed battery write; the run carries on from memory
        if self._buttons & ~DPAD_BITS and self.still_for(t) >= 60:
            for bit, down in self._down_at.items():
                if t - down >= STUCK_S and bit not in self._stuck_reported and not (1 << bit) & DPAD_BITS:
                    self._stuck_reported.add(bit)
                    self._event("stuck", {"button": BIT_NAMES.get(bit, str(bit)), "held_s": round(t - down)})
        if now >= self._flush_at:
            self.flush(now)

    # ------------------------------------------------------------------------------------------ output
    def _event(self, kind: str, detail: dict) -> None:
        self.events.append((kind, detail))
        del self.events[:-50]
        self._write(self.store.add_event, self.cid, time.time(), kind, detail)

    def _write(self, fn, *args) -> None:
        """A history write must never stop recording (or crash the tracker). Failed writes wait in a bounded
        backlog and go out, in order, with the next write that succeeds; one that keeps failing is dropped."""
        self._backlog.append([fn, args, 0])
        del self._backlog[:-500]  # ~8 h of minutes; older ones are dropped rather than growing without limit
        while self._backlog:
            item = self._backlog[0]
            try:
                item[0](*item[1])
            except sqlite3.Error:
                self.write_errors += 1
                item[2] += 1
                if item[2] < MAX_TRIES:
                    return  # busy: try again with the next write
            self._backlog.pop(0)

    def flush(self, now: float | None = None) -> None:
        now = now or time.time()
        self._flush_at = now + FLUSH_S
        if self.m.reports:
            self._write(self.store.add_minute, self.cid, self.session, now, self.m.as_dict(self.transport))
        self.m = _Minute()
        if now >= self._issues_at:
            self._issues_at = now + ISSUES_EVERY_S
            self.sync_issues(now)
        try:
            self.battery.heartbeat(now)
        except sqlite3.Error:
            self.write_errors += 1

    def sync_issues(self, now: float | None = None) -> threading.Thread | None:
        """Bring this controller's known issues in line with History's verdicts, on a thread of its own (the
        analysis reads up to 30 days: never on the thread that reads the controller). Never raises."""
        if self._issues_thread is not None and self._issues_thread.is_alive():
            return None  # the last one is still running

        def run() -> None:
            from . import issues

            try:
                issues.sync_history(self.store, self.cid, now)
            except Exception:  # noqa: BLE001 - a health log must never stop the recording
                pass
            finally:
                try:
                    self.store.close()  # this thread's own connection
                except Exception:  # noqa: BLE001
                    pass

        self._issues_thread = threading.Thread(target=run, name="issues-sync", daemon=True)
        self._issues_thread.start()
        return self._issues_thread

    def close(self, handover: bool = False, now: float | None = None) -> None:
        now = now or time.time()
        self.flush(now)
        try:
            self.battery.close(now, handover=handover)
        except sqlite3.Error:
            self.write_errors += 1
        self._write(self.store.end_session, self.session, now)
