"""HealthRecorder + battery runs: phantom inputs, chatter, spikes, stuck buttons, clocks, and stress (no hardware)."""

from __future__ import annotations

import math
import random
import time

import pytest

from dualsense_health.health import battery
from dualsense_health.health.recorder import HealthRecorder
from dualsense_health.protocol.encode import RawInput, encode_usb
from dualsense_health.storage.history import FULL_LEVEL, HistoryStore

CID = "AA:BB:CC:DD:EE:FF"
TICK = 12_000  # 4 ms in 3 MHz sensor-clock units (250 Hz)
STILL = (3, -2, 1)


@pytest.fixture
def store(tmp_path):
    s = HistoryStore(tmp_path / "h.sqlite")
    yield s
    s.close()


class Feeder:
    """Feeds encoded USB reports at 250 Hz with a running sequence number and sensor clock."""

    def __init__(self, rec: HealthRecorder, ts: int = 0) -> None:
        self.rec, self.seq, self.ts, self.now = rec, 0, ts, 1_000_000.0

    def run(self, v: RawInput, n: int = 1, moving: bool = False) -> None:
        for i in range(n):
            if moving:  # a hand on the controller: the gyro wobbles by hundreds of counts
                v.gyro = (200 if i % 2 else -200, 150, -120)
            self.rec.feed(encode_usb(v, self.seq, self.ts), 1, now=self.now)
            self.seq = (self.seq + 1) & 0xFF
            self.ts = (self.ts + TICK) & 0xFFFFFFFF
            self.now += 0.004

    def seconds(self, s: float, v: RawInput | None = None, moving: bool = False) -> None:
        self.run(v or RawInput(gyro=STILL), round(s * 250), moving)


def _rec(store) -> tuple[HealthRecorder, Feeder]:
    rec = HealthRecorder(store, CID, 0x0CE6, "usb", "test", now=1_000_000.0)
    return rec, Feeder(rec)


def kinds(rec, kind):
    return [d for k, d in rec.events if k == kind]


# ---------------------------------------------------------------------------------------------- phantom inputs
def test_button_on_a_still_controller_is_a_phantom(store):
    rec, f = _rec(store)
    f.seconds(3)
    f.run(RawInput(gyro=STILL, buttons={"circle"}), 10)
    f.seconds(1)
    assert kinds(rec, "phantom") == [{"input": "button", "button": "circle"}]
    assert store.events(CID, kinds=("phantom",))[0]["button"] == "circle"


def test_real_press_shakes_the_controller_so_it_is_not_a_phantom(store):
    rec, f = _rec(store)
    f.seconds(3)
    f.run(RawInput(buttons={"cross"}), 10, moving=True)
    f.seconds(0.5, moving=True)
    f.seconds(1)
    assert kinds(rec, "phantom") == []


def test_press_while_already_holding_the_controller_is_not_a_phantom(store):
    rec, f = _rec(store)
    f.seconds(3, moving=True)
    f.run(RawInput(gyro=STILL, buttons={"square"}), 10)
    f.seconds(1)
    assert kinds(rec, "phantom") == []


def test_ps_button_wake_is_never_a_phantom(store):
    rec, f = _rec(store)
    f.seconds(3)
    f.run(RawInput(gyro=STILL, buttons={"ps"}), 10)
    f.seconds(1)
    assert kinds(rec, "phantom") == []


def test_stick_pushed_on_a_still_controller_is_a_phantom(store):
    rec, f = _rec(store)
    f.seconds(3)
    f.run(RawInput(gyro=STILL, right=(250, 128)), 50)
    f.seconds(1)
    assert {"input": "stick", "stick": "right"} in kinds(rec, "phantom")


def test_phantom_needs_stillness_after_too(store):
    """Picked up right after the press (within the 0.4 s window): a real hand, not a ghost."""
    rec, f = _rec(store)
    f.seconds(3)
    f.run(RawInput(gyro=STILL, buttons={"triangle"}), 5)
    f.seconds(0.1)
    f.seconds(1, moving=True)
    assert kinds(rec, "phantom") == []


# ---------------------------------------------------------------------------------------------- button quality
def test_chatter_and_impossible_presses_are_counted(store):
    rec, f = _rec(store)
    held, up = RawInput(buttons={"r1"}), RawInput()
    f.run(held, 25)
    f.run(up, 2)  # 8 ms up, then down again: bounce
    f.run(held, 25)
    f.run(up, 50)
    f.run(RawInput(buttons={"l1"}), 1)  # one report = 4 ms: faster than a finger
    f.run(up, 50)
    m = rec.m
    assert m.presses == {"r1": 2, "l1": 1}
    assert m.chatter == {"r1": 1}
    assert m.short == {"l1": 1}


def test_dpad_changes_are_not_chatter(store):
    rec, f = _rec(store)
    for _ in range(20):
        f.run(RawInput(buttons={"dpad_up"}), 1)
        f.run(RawInput(buttons={"dpad_up", "dpad_right"}), 1)
    assert rec.m.chatter == {} and rec.m.short == {}


def test_one_report_stick_spike_is_detected_once(store):
    rec, f = _rec(store)
    f.run(RawInput(), 20)
    f.run(RawInput(left=(255, 128)), 1)
    f.run(RawInput(), 20)
    f.run(RawInput(left=(255, 128)), 30)  # a real, held push is not a spike
    f.run(RawInput(), 20)
    assert rec.m.spikes == 1 and kinds(rec, "spike") == [{"axis": "lx", "value": 255}]


def test_stuck_button_reported_once(store):
    rec, f = _rec(store)
    f.seconds(130, RawInput(gyro=STILL, buttons={"l2"}))
    assert [d["button"] for d in kinds(rec, "stuck")] == ["l2"]
    f.seconds(20, RawInput(gyro=STILL, buttons={"l2"}))
    assert len(kinds(rec, "stuck")) == 1


def test_held_button_while_playing_is_not_stuck(store):
    rec, f = _rec(store)
    f.seconds(150, RawInput(buttons={"r2"}), moving=True)
    assert kinds(rec, "stuck") == []


# ---------------------------------------------------------------------------------------------- clocks and drops
def test_sequence_wrap_and_drops(store):
    rec, f = _rec(store)
    f.seq = 250
    f.run(RawInput(), 10)
    f.seq = (f.seq + 3) & 0xFF  # lose three reports across the wrap
    f.run(RawInput(), 10)
    assert rec.m.dropped == 3 and rec.m.reports == 20


def test_sensor_clock_wrap_keeps_time_moving(store):
    rec, f = _rec(store)
    f.ts = 0xFFFFFFFF - 5 * TICK
    f.run(RawInput(), 250)
    assert rec.t == pytest.approx(249 * 0.004, abs=1e-6)


def test_reconnect_clock_jump_does_not_invent_time(store):
    rec, f = _rec(store)
    f.run(RawInput(), 10)
    f.ts = (f.ts + 3_000_000 * 600) & 0xFFFFFFFF  # 10 minutes of sensor clock in one step
    f.run(RawInput(), 10)
    assert rec.t < 1.0


def test_minute_flush_and_close(store):
    rec, f = _rec(store)
    f.seconds(61)
    assert len(store.minutes(CID)) == 1
    rec.close(now=f.now)
    assert len(store.minutes(CID)) == 2
    assert store._db().execute("SELECT ended FROM sessions").fetchone()[0] is not None


# ---------------------------------------------------------------------------------------------- battery runs
def _bt(store, now=0.0):
    return battery.BatteryTracker(store, CID, "usb", now)


def test_discharge_run_times_each_level_and_ignores_flicker(store):
    bt = _bt(store)
    t = 0.0
    for level in (8, 7, 6, 5):
        for _ in range(int(1800 / 0.5)):  # 30 min per level, fed twice a second
            bt.feed(t, level, battery.DISCHARGING)
            if level == 7 and 300 < t % 1800 < 305:
                bt.feed(t, 6, battery.DISCHARGING)  # boundary flicker shorter than STABLE_S
            t += 0.5
    bt.close(t)
    run = store.runs(CID, "discharge")[0]
    assert [(a, b) for _ts, a, b in run["transitions"]] == [(8, 7), (7, 6), (6, 5)]
    est = battery.estimate(store.runs(CID, "discharge"), "discharge")
    assert est.steps == 2 and est.rate_pct_h == pytest.approx(20.0, rel=0.02)
    assert est.confidence == "low"
    left = battery.time_left_s(est, 5, since_change_s=0)
    assert left == pytest.approx(6 * 1800, rel=0.05)


def test_wrong_direction_is_ignored_and_full_is_immediate(store):
    bt = _bt(store)
    t = 0.0
    for level in (8, 9):
        for _ in range(200):
            bt.feed(t, level, battery.CHARGING)
            t += 0.5
    for _ in range(200):
        bt.feed(t, 8, battery.CHARGING)  # a charge never steps down: ignored
        t += 0.5
    bt.feed(t, 10, battery.FULL)
    bt.close(t)
    run = store.runs(CID, "charge")[0]
    assert [b for _ts, _a, b in run["transitions"]] == [9, FULL_LEVEL]


def test_unplug_ends_the_charge_run_and_starts_a_discharge(store):
    bt = _bt(store)
    bt.feed(0.0, 6, battery.CHARGING)
    bt.feed(10.0, 6, battery.DISCHARGING)
    bt.close(20.0)
    assert store.runs(CID, "charge")[0]["ended_reason"] == "unplugged"
    assert store.runs(CID, "discharge")[0]["ended_reason"] == "offline"


def test_charging_error_state_times_nothing(store):
    bt = _bt(store)
    bt.feed(0.0, 4, 0xA)
    bt.feed(100.0, 3, 0xA)
    assert store.runs(CID, "discharge") == [] and store.runs(CID, "charge") == []


def test_handover_resumes_only_within_the_window(store):
    bt = _bt(store, 0.0)
    bt.feed(0.0, 6, battery.DISCHARGING)
    bt.close(5.0, handover=True)
    again = _bt(store, 5.0 + battery.RESUME_S - 1)
    assert again.run_id is not None
    again.close(30.0, handover=True)
    late = _bt(store, 30.0 + battery.RESUME_S + 60)
    assert late.run_id is None
    assert store.runs(CID, "discharge")[0]["ended_reason"] == "offline"


def test_handover_back_after_under_a_minute_keeps_one_run(store):
    """Owner's test, 2026-12-13: app closed at 0 → tracker held it 54 s (no flush yet) → app reopened and read the run
    BEFORE the tracker's closing heartbeat landed. The run was split in two; it must stay one."""
    app = _bt(store, 0.0)
    app.feed(0.0, 8, battery.CHARGING)
    app.close(0.0, handover=True)
    tracker = _bt(store, 3.0)
    assert tracker.run_id == app.run_id
    reopened = _bt(store, 54.0)  # tracker's heartbeat at close comes later
    assert reopened.run_id == app.run_id
    tracker.close(54.5, handover=True)
    assert len(store.runs(CID, "charge")) == 1


def test_estimate_with_no_data_is_honest():
    est = battery.estimate([], "discharge")
    assert not est.usable and est.confidence == "none"
    assert battery.time_left_s(est, 5, None) is None and battery.time_to_full_s(est, 5, None) is None


# ---------------------------------------------------------------------------------------------- stress
def test_fuzzed_reports_never_raise(store):
    rec = HealthRecorder(store, CID, 0x0CE6, "usb", "test")
    rng = random.Random(7)
    for _ in range(20_000):
        rec.feed(bytes(rng.getrandbits(8) for _ in range(64)), 1)
    rec.close()


def test_hot_path_cost(store):
    """The background tracker budget: a full minute (15,000 reports) must cost well under a second of CPU."""
    rec, f = _rec(store)
    reports = [encode_usb(RawInput(gyro=STILL, buttons={"cross"} if i % 50 < 5 else set()), i & 0xFF, i * TICK)
               for i in range(15_000)]
    t0 = time.process_time()
    for r in reports:
        rec.feed(r, 1, now=1_000_000.0)
    per_report_us = (time.process_time() - t0) / len(reports) * 1e6
    assert per_report_us < 40, f"{per_report_us:.1f} µs per report"


def _flaky(real, fails: int):
    import sqlite3

    calls = {"n": 0}

    def fn(*a):
        calls["n"] += 1
        if calls["n"] <= fails:
            raise sqlite3.OperationalError("database is locked")
        return real(*a)

    return fn


def test_busy_database_never_stops_recording_and_catches_up(store, monkeypatch):
    """Database locked for a while: nothing raises, and the missed rows are written later, in order."""
    rec, f = _rec(store)
    monkeypatch.setattr(store, "add_minute", _flaky(store.add_minute, 2))
    monkeypatch.setattr(store, "add_event", _flaky(store.add_event, 2))
    f.seconds(3)
    f.run(RawInput(gyro=STILL, buttons={"circle"}), 10)  # a phantom whose first write attempts fail
    f.seconds(185)
    rec.close(now=f.now)
    stamps = [ts for ts, _ in store.minutes(CID)]
    assert len(stamps) == 4 and stamps == sorted(stamps)
    assert [e["button"] for e in store.events(CID)] == ["circle"]
    assert rec.write_errors == 4 and rec._backlog == []


def test_a_write_that_always_fails_is_dropped_not_blocking(store):
    import sqlite3

    from dualsense_health.health.recorder import MAX_TRIES

    rec, _f = _rec(store)

    def poison(*_a):
        raise sqlite3.IntegrityError("bad row")

    rec._write(poison)
    for k in range(MAX_TRIES):
        rec._write(store.add_minute, CID, 1, float(k), {"reports": 1})
    assert len(store.minutes(CID)) == MAX_TRIES and rec._backlog == []


def test_concurrent_writers_and_a_reader(tmp_path):
    """App window + tracker opening a brand-new database at the same moment and writing while the History screen
    reads. Before the retry in HistoryStore this failed with 'database is locked' about 1 time in 4."""
    import threading

    path = tmp_path / "h.sqlite"
    errors: list[Exception] = []

    def writer(tag: str) -> None:
        s = HistoryStore(path)
        try:
            for k in range(400):
                s.add_minute(CID, 1, float(k), {"src": tag})
                s.add_event(CID, float(k), "spike", {"src": tag})
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
        finally:
            s.close()

    def reader() -> None:
        s = HistoryStore(path)
        try:
            for _ in range(200):
                s.minutes(CID)
                s.events(CID)
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
        finally:
            s.close()

    threads = [threading.Thread(target=writer, args=(t,)) for t in ("app", "tracker")]
    threads.append(threading.Thread(target=reader))
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    assert errors == []
    s = HistoryStore(path)
    assert len(s.minutes(CID)) == 800 and len(s.events(CID)) == 800
    s.close()


# ---------------------------------------------------------------------------------------------- knocks (§39)
def test_a_drop_is_logged_once_with_the_fall(store):
    rec, f = _rec(store)
    f.seconds(1)
    f.seconds(0.3, RawInput(gyro=STILL, accel=(0, 0, 0)))  # free fall: weightless
    f.run(RawInput(accel=(32767, -32768, 12000)), 3)  # hits the floor: the sensor pins at its limit
    f.run(RawInput(accel=(20000, 8192, 0)), 10)
    f.seconds(0.4)
    f.run(RawInput(accel=(30000, 8192, 0)), 2)  # the bounce right after: the same knock
    f.seconds(3)
    knocks = kinds(rec, "impact")
    assert len(knocks) == 1
    assert knocks[0]["pinned"] and knocks[0]["fell"] and knocks[0]["peak_g"] >= 4.0
    assert store.events(CID, kinds=("impact",))[0]["fell"] is True


def test_a_punch_without_a_fall(store):
    rec, f = _rec(store)
    f.seconds(1)
    f.run(RawInput(accel=(31000, 8192, 0)), 4)  # ~3.8 g, not pinned, no free fall before
    f.seconds(1)
    (k,) = kinds(rec, "impact")
    assert not k["fell"] and not k["pinned"] and 3.5 <= k["peak_g"] <= 4.1


def test_hard_play_and_shaking_are_not_knocks(store):
    rec, f = _rec(store)
    for i in range(500):  # vigorous shaking up to ~2.9 g, and a quick set-down
        f.run(RawInput(accel=(int(23800 * math.sin(i / 3)), 8192, 0)), 1, moving=True)
    f.seconds(0.1, RawInput(gyro=STILL, accel=(0, 0, 0)))  # 0.1 s near 0 g is a set-down, not a fall
    f.seconds(1)
    assert kinds(rec, "impact") == []


def test_separate_knocks_are_separate_events(store):
    rec, f = _rec(store)
    for _ in range(3):
        f.run(RawInput(accel=(32767, 8192, 0)), 2)
        f.seconds(3)
    assert len(kinds(rec, "impact")) == 3
