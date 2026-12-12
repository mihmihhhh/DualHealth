"""Internal health check (§39): the analysis on synthetic data, the knock → before/after story in History, the notes,
and the real runner on the simulated controller (incl. a broken memory, an unplug mid-check, Bluetooth)."""

from __future__ import annotations

import time

import pytest

from dualsense_health.diagnostics import internals as ic
from dualsense_health.health import analysis, notices
from dualsense_health.protocol.feature import AxisCalibration, FirmwareInfo, MotionCalibration
from dualsense_health.storage.history import HistoryStore
from tests.test_history import CID, DAY, NOW, fill

TICK = 12_000


def rest(n=750, g=(0.0, 1.0, 0.0), gyro=(0.02, -0.01, 0.03), noise=0.0, gap_every=0, sticks=(128, 128, 128, 128),
         trig=(0, 0), down=0, jitter_us=0):
    out, seq, ts = [], 0, 0
    for i in range(n):
        wob = noise * (1 if i % 2 else -1)
        n3 = (i * 7) % 3 - 1  # a real sensor's last-bit noise: every axis flickers a little
        out.append(ic.RestSample(seq & 0xFF, ts & 0xFFFFFFFF, g, tuple(v + wob for v in gyro),
                                 (int(g[0] * 8192) + n3, int(g[1] * 8192) - n3, int(g[2] * 8192) + n3),
                                 (n3, 1 - n3, 2 + n3), sticks, trig, down))
        seq += 2 if gap_every and i % gap_every == 0 else 1
        ts += TICK + (jitter_us * 3 if i % 2 else -jitter_us * 3)
    return out


CAL = {"LL": 554, "LT": 663, "RL": 558, "RT": 674, "LR": 3489, "LB": 3475, "RR": 3473, "RB": 3439,
       "LX": 2000, "LY": 2049, "RX": 2024, "RY": 2068}
FW = FirmwareInfo("Jul  4 2025", "10:10:32", 2, 4, 1300, 17825834, 1584)
MCAL = MotionCalibration(*(tuple(AxisCalibration(0, 1, 1) for _ in range(3)) for _ in range(2)))


def healthy_memory(**kw):
    base = dict(read_a=CAL, read_b=CAL, writeback_ok=True, nudge_seen=True, restored=True, nvs="locked",
                last_seen=CAL, last_seen_when=NOW - DAY)
    return ic.MemoryProbe(**{**base, **kw})


# ---------------------------------------------------------------------------------------------- analysis
def test_the_owners_controller_reads_all_healthy():
    """Numbers measured on the owner's DualSense (USB, 2026-12-12)."""
    r = ic.build_report(rest(), [11.5 + 0.1 * (i % 5) for i in range(24)], healthy_memory(), FW, FW, MCAL)
    assert r.verdict == "good" and r.headline == "Internals: all healthy"
    assert [c.key for c in r.checks] == ["link", "response", "memory", "storage", "motion", "inputs", "identity"]


def test_lost_reports_and_uneven_timing():
    assert ic.link_check(rest(gap_every=20)).verdict == "bad"  # ~5 % lost
    assert ic.link_check(rest(gap_every=150)).verdict == "watch"
    c = ic.link_check(rest(jitter_us=2000))
    assert c.verdict == "watch" and "unevenly" in c.detail
    assert ic.link_check(rest(jitter_us=2000), usb=False).verdict == "good"  # Bluetooth timing follows the radio
    assert ic.link_check(rest(n=10)).verdict == "bad"


def test_slow_or_silent_processor():
    assert ic.response_check([30.0] * 24).verdict == "watch"
    assert ic.response_check([12.0] * 20 + [None] * 4).verdict == "bad"
    assert ic.response_check([None] * 24).verdict == "bad"
    assert ic.response_check([12.0] * 23 + [None]).verdict == "watch"  # one lost reply: keep an eye on it


def test_memory_faults():
    assert ic.memory_check(healthy_memory(read_b={**CAL, "LX": 1999})).verdict == "bad"
    assert ic.memory_check(healthy_memory(nudge_seen=False)).verdict == "bad"
    assert ic.memory_check(healthy_memory(restored=False)).verdict == "bad"
    assert ic.memory_check(healthy_memory(read_a=None)).verdict == "watch"
    skipped = ic.memory_check(healthy_memory(writeback_ok=None, nudge_seen=None, restored=None))
    assert skipped.verdict == "good" and "write test skipped" in skipped.result  # only tried while locked (§51)


def test_permanent_memory():
    assert ic.storage_check(healthy_memory()).verdict == "good"
    assert ic.storage_check(healthy_memory(nvs="unlocked")).verdict == "watch"
    lost = ic.storage_check(healthy_memory(last_seen={**CAL, "RX": 2048}))
    assert lost.verdict == "watch" and "lost its saved calibration" in lost.detail
    assert ic.storage_check(healthy_memory(last_seen={**CAL, "RX": 2048}, changed_by_us=True)).verdict == "good"


def test_motion_sensor_after_a_fall():
    assert ic.motion_check(rest(g=(0.0, 1.22, 0.0))).verdict == "bad"  # gravity reads 1.22 g
    assert ic.motion_check(rest(gyro=(2.0, 0.0, 0.0))).verdict == "watch"  # drifting gyro
    assert ic.motion_check(rest(noise=0.8)).verdict == "watch"
    frozen = [ic.RestSample(s.seq, s.ts, s.accel_g, s.gyro_dps, (0, 8192, 0), s.gyro_raw, s.sticks, s.triggers, 0)
              for s in rest()]
    assert ic.motion_check(frozen).verdict == "bad"  # an axis that never changes is dead
    assert ic.motion_check(rest(noise=10)).verdict == "info"  # being moved: retest, don't judge


def test_inputs_at_rest():
    assert ic.inputs_check(rest(trig=(40, 0))).verdict == "watch"
    assert ic.inputs_check(rest(down=1)).verdict == "watch"


def test_factory_data():
    assert ic.identity_check(FW, FW, MCAL).verdict == "good"
    bad = MotionCalibration(*(tuple(AxisCalibration(0, 0, 0) for _ in range(3)) for _ in range(2)))
    assert ic.identity_check(FW, FW, bad).verdict == "watch"
    assert ic.identity_check(None, None, MCAL).verdict == "watch"


# ---------------------------------------------------------------------------------------------- history
@pytest.fixture
def store(tmp_path):
    s = HistoryStore(tmp_path / "h.sqlite")
    yield s
    s.close()


def test_a_knock_followed_by_drift_tells_that_story(store, tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    fill(store, range(10, 4, -1), left_pct=2.0, right_pct=2.0)
    store.add_event(CID, NOW - 4 * DAY, "impact", {"peak_g": 4.0, "pinned": True, "fell": True})
    fill(store, range(3, -1, -1), left_pct=2.0, right_pct=4.8)
    s = analysis.analyse(store, CID, "30d", now=NOW)
    (f,) = [f for f in s.findings if f.key == "impact"]
    assert f.level == "bad" and "the right stick rests further off centre (2." in f.text and "→ 4." in f.text
    titles = [n.title for n in notices.candidates(s)]
    assert "Right stick got worse after a knock" in titles


def test_a_knock_with_nothing_after_it(store):
    fill(store, range(10, 4, -1))
    store.add_event(CID, NOW - 4 * DAY, "impact", {"peak_g": 3.7, "pinned": False, "fell": False})
    fill(store, range(3, -1, -1))
    s = analysis.analyse(store, CID, "30d", now=NOW)
    (f,) = [f for f in s.findings if f.key == "impact"]
    assert f.level == "watch" and f.text == "1 hard knock" and "Nothing changed" in f.detail
    assert "The controller took a hard knock" in [n.title for n in notices.candidates(s)]


def test_internal_checks_in_history(store):
    fill(store, range(5, -1, -1))
    for k, ms in enumerate((11.5, 11.7, 19.0)):
        r = ic.build_report(rest(), [ms] * 24, healthy_memory(), FW, FW, MCAL)
        store.add_event(CID, NOW - (3 - k) * DAY, "internal_check", r.to_dict())
    s = analysis.analyse(store, CID, "30d", now=NOW)
    (f,) = [f for f in s.findings if f.key == "internal"]
    assert f.level == "watch" and "slowed from 12 ms to 19 ms" in f.detail  # healthy each time, but slowing


# ---------------------------------------------------------------------------------------------- the runner (sim)
pytest.importorskip("PySide6")


@pytest.fixture
def driver(tmp_path, monkeypatch):
    from dualsense_health.sim import device as simdev
    from dualsense_health.sim.driver import AppDriver

    simdev.SIM_NVM.clear()
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    made = []

    def make(scenario="healthy"):
        d = AppDriver(scenario)
        made.append(d)
        return d

    yield make
    for d in made:
        d.close()


def run_check(d, page, seconds=20):
    got = {}
    page.runner.finished.connect(lambda r: got.setdefault("r", r))
    page.runner.failed.connect(lambda t: got.setdefault("f", t))
    page.start_check()
    end = time.monotonic() + seconds
    while not got and time.monotonic() < end:
        d.pump(0.1)
    return got


def test_runner_on_a_healthy_controller_restores_the_mic_and_saves_the_result(driver):
    d = driver()
    d.pump(1)
    page = d.page("Overview")
    got = run_check(d, page)
    r = got["r"]
    assert r.checks[1].verdict == "good" and r.checks[2].verdict == "good", [c.result for c in r.checks]
    assert r.checks[2].result == "reads, writes and restores cleanly"
    d.pump(0.3)
    assert d.hub.latest().mic_muted is False, "the microphone must be left as it was"
    assert d.sim.read_calibration_values() == d.hub.cal_at_connect, "the calibration must be exactly restored"
    store = HistoryStore()
    assert [e["kind"] for e in store.events(d.hub.info.mac)].count("internal_check") == 1
    assert page.results.isVisible() and page.done_btn.isVisible()  # results stay until Done


def test_runner_catches_a_memory_that_drops_writes(driver, monkeypatch):
    d = driver()
    d.pump(1)
    monkeypatch.setattr(d.sim, "write_calibration_values", lambda values: None)  # writes silently ignored
    page = d.page("Overview")
    r = run_check(d, page)["r"]
    assert r.checks[2].verdict == "bad" and r.verdict == "bad"
    assert "calibration memory" in r.headline


def test_unplug_mid_check_is_honest(driver):
    d = driver()
    d.pump(1)
    page = d.page("Overview")
    page.start_check()
    d.pump(0.5)
    d.sim.unplug()
    d.pump(2)
    assert "disconnected" in page.check_status.text().lower()
    assert page.check_btn.isEnabled() and not page.results.isVisible()
