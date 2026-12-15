"""Traps for the Bluetooth polish pass (2026-12-12), each one a bug found in review:

* Opus settings were silently ignored on Apple Silicon (variadic ctl via ctypes) and short packets zero-padded;
* report builders resized the report (and moved the CRC) when handed a wrong-length frame;
* the haptics player could revive a previous stuck run, and kept hammering a jammed or vanished link;
* the link rate froze at its last value when reports stopped (a jammed Bluetooth link looked healthy);
* minimised over Bluetooth, the 4-bit report counter made the hub drop real updates;
* the Haptics page trusted the previous connection's link rate after a reconnect;
* the experiment tools left the light bar white and the speaker routed when they stopped halfway.
"""

from __future__ import annotations

import ctypes
import sys
import threading
import time
import types
from pathlib import Path

import numpy as np
import pytest

from dualsense_health.haptics import bt
from dualsense_health.haptics import bt_audio as ba


def _encoder(*args):
    try:
        return ba.OpusEncoder(*args)
    except RuntimeError as exc:
        pytest.skip(f"libopus not available: {exc}")


# ------------------------------------------------------------------------------------------------- Opus
@pytest.mark.parametrize("frame,fbytes", [(480, 200), (960, 60), (1920, 120), (960, 95)])
def test_opus_settings_really_apply(frame, fbytes):
    enc = _encoder(frame, fbytes)
    try:
        assert enc.settings[ba.OPUS_SET_VBR] == 0, "constant bitrate (VBR off)"
        assert enc.settings[ba.OPUS_SET_COMPLEXITY] == 0
        assert enc.settings[ba.OPUS_SET_BITRATE] == fbytes * 8 * ba.RATE // frame
    finally:
        enc.close()


def test_every_frame_is_full_size_and_decodes_including_silence():
    enc = _encoder()
    try:
        t = np.arange(ba.FRAME * 20) / ba.RATE
        sound = np.stack([0.4 * np.sin(2 * np.pi * 523 * t)] * 2, axis=1)
        sound[: ba.FRAME * 6] = 0  # silence is where a VBR encoder made tiny packets
        frames = ba.to_frames(sound, enc)
        assert {len(f) for f in frames} == {ba.OPUS_BYTES}
        lib = enc._lib
        lib.opus_decoder_create.restype = ctypes.c_void_p
        lib.opus_decoder_create.argtypes = [ctypes.c_int32, ctypes.c_int, ctypes.POINTER(ctypes.c_int)]
        lib.opus_decode.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int32, ctypes.POINTER(ctypes.c_int16),
                                    ctypes.c_int, ctypes.c_int]
        lib.opus_decoder_destroy.argtypes = [ctypes.c_void_p]
        dec = lib.opus_decoder_create(ba.RATE, 2, ctypes.byref(ctypes.c_int()))
        buf = (ctypes.c_int16 * (ba.FRAME * 2))()
        try:
            assert {lib.opus_decode(dec, f, len(f), buf, ba.FRAME, 0) for f in frames} == {ba.FRAME}
        finally:
            lib.opus_decoder_destroy(dec)
    finally:
        enc.close()


def test_encoder_refuses_a_short_frame_instead_of_reading_past_it():
    enc = _encoder()
    try:
        with pytest.raises(ValueError):
            enc.encode(np.zeros((100, 2)))
    finally:
        enc.close()
    with pytest.raises(RuntimeError):
        enc.encode(np.zeros((ba.FRAME, 2)))  # closed
    enc.close()  # twice is fine


def test_report_builders_never_resize_the_report():
    good = bytes(ba.OPUS_BYTES)
    assert len(ba.build_report(0, 0, (good, good))) == ba.REPORT_SIZE
    for frames, haptics in (((good[:-1], good), bytes(128)), ((good, good + b"x"), bytes(128)),
                            ((good, good), bytes(127))):
        with pytest.raises(ValueError):
            ba.build_report(0, 0, frames, haptics=haptics)
    assert len(ba.build_compact(0x32, 142, 0, 0, [bytes(60)] * 2)) == 142
    for frames in ([bytes(60), bytes(59)], [], [bytes(10)] * 3, [bytes(0)]):
        with pytest.raises(ValueError):
            ba.build_compact(0x32, 142, 0, 0, frames)


# ------------------------------------------------------------------------------------------- haptics player
def test_a_stuck_previous_run_is_not_revived_by_the_next_play():
    release = threading.Event()
    writes = []

    def write(data):
        writes.append((threading.current_thread().ident, data))
        if len(writes) == 1:
            release.wait(3)  # the first run hangs in a write longer than stop() waits

    p = bt.BtHapticsPlayer(write)
    p.play([bytes([1] * 128)] * 50)
    deadline = time.perf_counter() + 3
    while not writes and time.perf_counter() < deadline:
        time.sleep(0.01)
    first = writes[0][0]
    t0 = time.perf_counter()
    p.play([bytes([2] * 128)] * 5)  # stop() gives up after 1 s; the old run is still inside write()
    assert time.perf_counter() - t0 < 1.6
    release.set()
    time.sleep(0.4)
    p.stop()
    old_after = [d for tid, d in writes[1:] if tid == first]
    assert all(d[10:138] == bytes(128) for d in old_after), "the old run only ends (silence), never resumes"


def test_a_jammed_link_stops_the_stream():
    sent = []

    def jam(data):
        sent.append(data)
        if len(sent) == 4:
            time.sleep(bt.STALL_S + 0.1)

    p = bt.BtHapticsPlayer(jam)
    p.play([bytes(128)] * 100, blocking=True)
    assert p.stats["aborted"] == "link stalled" and len(sent) == 4, "nothing more piled onto a jammed link"


def test_a_vanished_controller_stops_the_stream():
    calls = []

    def gone(data):
        calls.append(1)
        raise ValueError("not open")  # hidapi after the handle closed

    p = bt.BtHapticsPlayer(gone)
    p.play([bytes(128)] * 200, blocking=True)
    assert p.stats["aborted"] == "write errors" and len(calls) == bt.MAX_ERRORS


def test_one_failed_write_is_forgiven():
    n = [0]

    def flaky(data):
        n[0] += 1
        if n[0] == 3:
            raise OSError("blip")

    p = bt.BtHapticsPlayer(flaky)
    p.play([bytes(128)] * 10, blocking=True)
    assert p.stats["aborted"] == "" and p.stats["errors"] == 1 and p.stats["sent"] == 12


# ------------------------------------------------------------------------------------------- reader / hub
def test_link_rate_drops_to_zero_when_reports_stop():
    from dualsense_health.reader import Reader

    r = Reader.__new__(Reader)
    r._lock = threading.Lock()
    r._reports = r._dropped = 0
    from collections import deque

    now = time.monotonic()
    r._window = deque(now - 0.5 + i / 66 for i in range(33))  # a healthy half-second…
    assert r.stats().rate_hz > 50
    r._window = deque(now - 5 + i / 66 for i in range(66))  # …then nothing for 4 s
    assert r.stats().rate_hz == 0.0, "a link that stopped must not keep showing its old rate"


def test_minimised_over_bluetooth_every_new_report_still_reaches_the_ui(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    from dataclasses import replace

    from dualsense_health.sim.driver import AppDriver

    d = AppDriver("healthy")
    try:
        hub = d.hub
        d.pump(0.3)
        got = []
        hub.state.connect(got.append)
        s0 = hub.reader.latest
        a = replace(s0, seq=5)
        b = replace(s0, seq=5)  # 16 reports later the 4-bit counter is back on 5: still a NEW report
        hub._timer.stop()
        hub.reader._stop.set()
        hub.reader._thread.join(1)
        monkeypatch.setattr(hub.reader._thread, "is_alive", lambda: True, raising=False)
        for s in (a, a, b):
            hub.reader._latest = s
            hub._tick()
        assert [x is a or x is b for x in got] == [True, True] and got[-1] is b
    finally:
        d.close()


def test_haptics_page_forgets_the_old_link_rate_on_disconnect(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    from dualsense_health.sim.driver import AppDriver

    d = AppDriver("healthy")
    try:
        page = d.page("Haptics")
        page._link_rate = 64.0
        page._on_disconnected("Controller disconnected")
        assert page._link_rate == 0.0
    finally:
        d.close()


# ------------------------------------------------------------------------------------------- experiment tools
class _FakeDev:
    def __init__(self, stall_on=None):
        self.writes = []
        self.stall_on = stall_on
        self.closed = False
        self.quiet = False

    def write(self, data):
        self.writes.append(bytes(data))
        if self.stall_on is not None and len(self.writes) == self.stall_on:
            time.sleep(0.55)
        return len(data)

    def open_path(self, _p):
        pass

    def read(self, _n, _timeout_ms):  # the controller's own reports, ~100 a second, unless it has gone quiet
        time.sleep(0.01)
        return [] if self.quiet else [0x31] + [0] * 77

    def get_feature_report(self, *_a):
        return bytes(41)

    def close(self):
        self.closed = True


def _session(monkeypatch, dev):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
    try:
        import _bt_common as bc
    finally:
        sys.path.pop(0)
    monkeypatch.setattr(bc.hid, "enumerate", lambda vid: [{"usage": 5, "bus_type": 2, "path": b"x"}])
    monkeypatch.setattr(bc.hid, "device", lambda: dev)
    monkeypatch.setattr(bc, "DRAIN_S", 0.0)
    return bc


def _restored(bc, report: bytes) -> bool:
    from dualsense_health.protocol.constants import Transport
    from dualsense_health.protocol.output_report import build_output_report

    want = build_output_report(bc.RESTORE, Transport.BLUETOOTH, report[1] >> 4)
    return report == want


@pytest.mark.parametrize("trouble", ["exception", "ctrl-c", "stall"])
def test_tools_always_put_the_light_and_speaker_back(monkeypatch, trouble):
    dev = _FakeDev(stall_on=3 if trouble == "stall" else None)
    bc = _session(monkeypatch, dev)
    from dualsense_health.protocol.output_report import PATH_SPEAKER, OutputState

    def run():
        with bc.bt_session() as link:
            link.state(OutputState(audio_path=PATH_SPEAKER, speaker_volume=0x64, lightbar=(255, 255, 255)))
            for _ in range(5):
                link.write(bytes(142))
            if trouble == "exception":
                raise RuntimeError("boom")
            if trouble == "ctrl-c":
                raise KeyboardInterrupt

    if trouble == "stall":
        run()  # a jam is reported and swallowed, not a crash
        assert len([w for w in dev.writes if len(w) == 142 and w[0] != 0x31]) == 2, "stopped at the jam"
    else:
        with pytest.raises((RuntimeError, KeyboardInterrupt)):
            run()
    assert _restored(bc, dev.writes[-1]) and dev.closed
    assert bc.RESTORE.lightbar == (0, 0, 128) and bc.RESTORE.speaker_volume == 0


# ------------------------------------------------------------------------------------------- second review
BT_TICK = 45_000  # 15 ms in 3 MHz sensor-clock units: ~66 reports a second, as this Mac's Bluetooth delivers


def _bt_feeder(store, rate_tick=BT_TICK):
    from dualsense_health.health.recorder import HealthRecorder
    from dualsense_health.protocol.encode import RawInput, encode_usb

    rec = HealthRecorder(store, "AA:BB:CC:DD:EE:FF", 0x0CE6, "bt", "test", now=1_000_000.0)
    st = {"seq": 0, "ts": 0, "now": 1_000_000.0}

    def feed(v=None, n=1, skip=0):
        for _ in range(n):
            st["seq"] = (st["seq"] + 1 + skip) & 0x0F
            st["ts"] = (st["ts"] + rate_tick * (1 + skip)) & 0xFFFFFFFF
            was_skip, skip = skip, 0
            usb = encode_usb(v or RawInput(gyro=(3, -2, 1)), 1, st["ts"])  # the common counter stays 1 over BT
            raw = bytes([0x31, st["seq"] << 4]) + usb[1:] + bytes(78 - 1 - len(usb))
            st["now"] += rate_tick * (1 + was_skip) / 3_000_000  # the computer's time passes during a loss too
            rec.feed(raw[:78], 2, now=st["now"])

    return rec, feed, RawInput


@pytest.fixture
def store(tmp_path):
    from dualsense_health.storage.history import HistoryStore

    s = HistoryStore(tmp_path / "h.sqlite")
    yield s
    s.close()


def test_bluetooth_history_checks_run_on_time_not_per_report(store):
    rec, feed, _ = _bt_feeder(store)
    feed(n=660)  # 10 s at ~66/s
    assert 480 <= rec.m.buckets * 10 <= 520, "motion checks at ~50 a second over Bluetooth too (was ~13)"


def test_a_short_drop_is_caught_over_bluetooth(store):
    rec, feed, RawInput = _bt_feeder(store)
    feed(n=70)
    feed(RawInput(gyro=(3, -2, 1), accel=(0, 0, 0)), n=12)  # 0.18 s weightless: a drop from a desk
    feed(RawInput(accel=(32767, -32768, 12000)), n=2)
    feed(RawInput(accel=(20000, 8192, 0)), n=10)
    feed(n=200)
    knocks = [d for k, d in rec.events if k == "impact"]
    assert len(knocks) == 1 and knocks[0]["fell"], "the fall before the knock is seen at Bluetooth's report rate"


def test_losing_16_bluetooth_reports_in_a_row_is_still_counted(store):
    rec, feed, _ = _bt_feeder(store)
    feed(n=100)
    feed(skip=16)  # 16 lost: the 4-bit counter lands on the very next value, as if nothing was lost
    feed(n=10)
    feed(skip=3)
    feed(n=10)
    feed(skip=35)
    feed(n=10)
    assert rec.m.dropped == 16 + 3 + 35


def test_link_check_counts_long_bluetooth_losses():
    from dualsense_health.diagnostics import internals as ic

    def sample(seq, ts):
        return ic.RestSample(seq & 0x0F, ts, (0, 1, 0), (0, 0, 0), (0, 8192, 0), (0, 0, 0), (128,) * 4, (0, 0), 0)

    seqs = list(range(200)) + list(range(232, 400))  # 32 in a row lost
    samples = [sample(s, s * BT_TICK) for s in seqs]
    c = ic.link_check(samples, usb=False)
    assert abs(c.metrics["lost_pct"] - 32 / 400 * 100) < 0.01
    assert "Bluetooth" in c.detail and "cable or port" not in c.detail


def test_bluetooth_wording_is_not_usb_only():
    from dualsense_health.diagnostics import internals as ic

    unreadable = ic.MemoryProbe(None, None, None, None, None, "locked", None)
    c = ic.memory_check(unreadable, usb=False)
    assert c.verdict == "watch" and "USB cable" in c.detail  # a finding (reads work over BT), the cable as a hint
    skipped = ic.MemoryProbe({"LX": 1}, {"LX": 1}, None, None, None, "unlocked", None)
    assert "needs USB" not in ic.memory_check(skipped, usb=False).result


def test_landing_needs_only_a_quarter_second_of_stillness_on_bluetooth():
    from dualsense_health.diagnostics.sticks import ReturnTracker

    usb, bt_ = ReturnTracker(250), ReturnTracker(66)
    for tr, rate in ((usb, 250), (bt_, 66)):
        for _ in range(3):
            tr.feed(250, 128)  # out at the edge…
            for _ in range(int(rate * 0.3)):  # …then 0.3 s at rest
                tr.feed(129, 127)
    assert len(usb.landings) == 3 and len(bt_.landings) == 3


def test_landing_runner_never_stays_paused_after_a_disconnect(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    from dualsense_health.sim.driver import AppDriver

    d = AppDriver("healthy")
    try:
        from dualsense_health.ui.pages.fine_centre import FineCentreRunner
        from dualsense_health.ui.pages.landing_centre import LandingCentreRunner

        for cls in (LandingCentreRunner, FineCentreRunner):
            r = cls(d.hub)
            r._active, r._paused = True, True
            r._on_disconnected("gone")
            assert r._paused is False, cls.__name__
    finally:
        d.close()


def test_a_waiting_keep_is_cleared_even_when_the_page_was_hidden(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    from dualsense_health.sim.driver import AppDriver
    from dualsense_health.ui.pages.calibrate_card import CalibrateCard
    from dualsense_health.ui.pages.range_card import RangeCard

    d = AppDriver("healthy")
    try:
        d.page("Sticks")
        d.pump(0.2)
        cards = [c for t in (CalibrateCard, RangeCard) for c in d.window.findChildren(t)]
        assert cards
        for c in cards:
            c.keep.show()
            c.result.setText("old result")
        d.page("Overview")  # the user is elsewhere…
        d.pump(0.2)
        assert all(not c.keep.isVisible() for c in cards), "hidden with the page (the old check looked at this)"
        for c in cards:
            c._on_disconnected("Controller disconnected")  # …when the link drops
            assert c.keep.isHidden() and c.result.text() == "", type(c).__name__
    finally:
        d.close()


def test_gamepad_left_right_move_through_rows_inside_the_scroll_area(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    from PySide6.QtWidgets import QApplication

    from dualsense_health.sim.driver import AppDriver
    from dualsense_health.ui.activity import FRONT, activity

    d = AppDriver("healthy", size=(1280, 820))
    activity().force(FRONT)
    try:
        d.page("Help")
        d.pump(0.3)
        g = d.window.gamepad
        g._fire("dpad_down")
        seen = [QApplication.focusWidget()]
        for _ in range(3):
            g._fire("dpad_right")
            seen.append(QApplication.focusWidget())
        assert len({id(w) for w in seen}) == 4, "every Right moved to the next item"
        g._fire("dpad_left")
        assert QApplication.focusWidget() is seen[-2]
    finally:
        d.close()


def test_connection_table_forgets_the_old_rate(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    from dualsense_health.sim.driver import AppDriver
    from dualsense_health.ui.pages.connection_compare import ConnectionCompare

    d = AppDriver("healthy")
    try:
        cc = ConnectionCompare(d.hub)
        cc._rate = 250.0
        d.hub.disconnected.emit("gone")
        assert cc._rate == 0.0
        cc._rate = 250.0
        d.hub.connected.emit(d.hub.info)
        assert cc._rate == 0.0
    finally:
        d.close()


def test_a_stopped_internal_check_cannot_finish_the_next_one(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    from dualsense_health.sim.driver import AppDriver
    from dualsense_health.ui.internal_check import InternalCheckRunner

    d = AppDriver("healthy")
    try:
        r = InternalCheckRunner(d.hub)
        done = []
        r.finished.connect(done.append)
        r.failed.connect(done.append)
        r.start()
        assert r.running and r._run == 1
        r.stop()
        r.start()
        r._finish((1, RuntimeError("old run")))  # the first run's memory step reporting late
        assert r.running and not done, "ignored: it belongs to the stopped run"
        r._nudged = True
        r._on_disconnected("link dropped")
        assert "restart the controller" in done[-1] and "Nothing was changed." not in done[-1]
    finally:
        d.close()


def test_background_tracker_switches_bluetooth_to_full_reports(monkeypatch, tmp_path):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    from dualsense_health.monitor import tracker as tr

    asked = []

    class Dev:
        def open_path(self, _p):
            pass

        def get_feature_report(self, rid, size):
            asked.append(rid)
            return bytes(size)

    monkeypatch.setattr(tr.hid, "enumerate", lambda vid: [{"product_id": 0x0CE6, "usage": 5, "bus_type": 2,
                                                            "path": b"x", "serial_number": "aa-bb"}])
    monkeypatch.setattr(tr.hid, "device", Dev)
    t = tr.Tracker.__new__(tr.Tracker)
    t.dev = None
    t.holdoff = tr.turnoff.Holdoff()  # __init__ is skipped; _open asks the hold-off first (Turn off controller)
    t.translation = types.SimpleNamespace(attach=lambda _d, _transport: None)  # and hands the pad to the translator
    assert t._open() and 0x05 in asked


def test_a_stick_axis_stuck_at_the_edge_is_flagged_by_the_internal_check():
    """The owner's second (black) controller, 2026-12-12: right stick X read 0 with hands off (sensor at raw ~90 of
    4095). The internal check used to call it 'all healthy' because 0 is perfectly steady."""
    from dualsense_health.diagnostics import internals as ic

    def sample(rx):
        return ic.RestSample(1, 0, (0, 1, 0), (0, 0, 0), (0, 8192, 0), (0, 0, 0), (130, 124, rx, 125), (0, 0), 0)

    c = ic.inputs_check([sample(0)] * 300)
    assert c.verdict == "bad" and "right stick (left/right)" in c.result and "repair" in c.detail
    ok = ic.inputs_check([sample(128)] * 300)  # a 2–3 % offset elsewhere is calibration territory, not this
    assert ok.verdict == "good"


def test_sticks_page_says_hardware_not_deadzone_for_a_dead_axis():
    from dualsense_health.diagnostics.sticks import analyse_rest

    msg = analyse_rest([(0, 125)] * 750).summary("Right stick")
    assert "repair or replacement" in msg and "deadzone of" not in msg
    assert "deadzone" in analyse_rest([(133, 128)] * 750).summary("Right stick")  # ordinary drift unchanged


def test_tools_stop_when_the_controller_goes_quiet(monkeypatch):
    """The step before a freeze: the controller stops sending its own reports. Streaming stops at once (no more
    reports pile on), and the restore waits until it's reporting again."""
    dev = _FakeDev()
    bc = _session(monkeypatch, dev)

    def run():
        with bc.bt_session() as link:
            for k in range(200):
                if k == 20:
                    dev.quiet = True
                    threading.Timer(0.8, lambda: setattr(dev, "quiet", False)).start()
                link.write(bytes(142))
                time.sleep(0.02)

    t0 = time.perf_counter()
    run()
    streamed = [w for w in dev.writes if len(w) == 142]
    assert len(streamed) < 20 + int(bc.SILENT_S / 0.02) + 3, "stopped soon after the controller went quiet"
    assert _restored(bc, dev.writes[-1]) and time.perf_counter() - t0 < 6


def test_the_formats_that_crash_the_controller_are_refused():
    """§54: the lighter 0x32/0x33 speaker formats took the controller down twice. They need an explicit --unsafe."""
    import subprocess

    tool = Path(__file__).resolve().parents[1] / "tools" / "bt_speaker_light.py"
    r = subprocess.run([sys.executable, str(tool), "WHITE"], capture_output=True, text=True, timeout=60)
    assert r.returncode != 0 and "Refused" in r.stderr


def test_connected_but_no_data_is_said_once(tmp_path, monkeypatch):
    """The half-working Bluetooth link (orange light): connected, answering, nothing arriving."""
    pytest.importorskip("PySide6")
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    from dualsense_health.sim.driver import AppDriver
    from dualsense_health.ui import hub as hubmod

    d = AppDriver("healthy")
    try:
        hub = d.hub
        d.pump(0.3)
        said = []
        hub.error.connect(said.append)
        hub._timer.stop()
        hub.reader._stop.set()
        hub.reader._thread.join(1)
        monkeypatch.setattr(hub.reader._thread, "is_alive", lambda: True, raising=False)
        hub._last_emitted = hub.reader.latest  # nothing new from here on
        hub._last_new = time.monotonic() - hubmod.NO_DATA_S - 0.1
        hub._tick()
        hub._tick()
        assert said == [hubmod.NO_DATA_TEXT]
        assert d.window.subtitle.text() == hubmod.NO_DATA_TEXT
    finally:
        d.close()


def test_leaving_triggers_switches_effects_off(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    from dualsense_health.protocol import trigger_effects as te
    from dualsense_health.sim.driver import AppDriver

    d = AppDriver("healthy")
    try:
        page = d.page("Triggers")
        name = next(n for n in te.PRESETS if n != "Off")
        page._set_preset(name)
        assert d.hub.output.left_trigger != te.off()
        d.page("Overview")
        d.pump(0.2)
        assert d.hub.output.left_trigger == te.off() and d.hub.output.right_trigger == te.off()
        assert page.preset.currentText() == "Off"
    finally:
        d.close()


@pytest.mark.parametrize("transport", ["BLUETOOTH", "USB"])
def test_undo_over_bluetooth_says_what_to_do_when_the_controller_stays_away(tmp_path, monkeypatch, transport):
    """Owner's PC (§81): Undo restarted the controller over Bluetooth and it reconnected to the Mac it was also
    paired with; the card said "Restarting the controller…" forever. Over Bluetooth it now says what to do after
    NOT_BACK_MS, and still finishes normally when the controller comes back. USB keeps the plain wait."""
    pytest.importorskip("PySide6")
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    from dualsense_health.protocol.constants import Transport
    from dualsense_health.sim.driver import AppDriver
    from dualsense_health.ui.pages import calibrate_card as cc

    monkeypatch.setattr(cc, "NOT_BACK_MS", 100)
    d = AppDriver("healthy")
    try:
        d.page("Sticks")
        card = d.window.findChildren(cc.CalibrateCard)[0]
        restarts = []

        class Pad:
            def __init__(self):
                self.transport = Transport[transport]

            def reboot(self):
                restarts.append(1)

        monkeypatch.setattr(d.hub, "ds", Pad())
        card.revert()
        d.pump(0.4)
        assert restarts == [1]
        if transport == "BLUETOOTH":
            assert card.step.text() == cc.NOT_BACK_TEXT
        else:
            assert card.step.text() == "Restarting the controller…"
        card._back_after_undo(None)  # it comes back after all
        d.pump(0.3)
        assert card.step.text().startswith("Back to the saved calibration")
    finally:
        monkeypatch.undo()
        d.close()


# ------------------------------------------------------------------------------------------ range over Bluetooth (§81)
def _acking_ds(monkeypatch, transport):
    import dualsense_health.device as dev
    from dualsense_health.protocol import calibration as cal

    sent = []

    class FakeHid:
        def open_path(self, _p): pass
        def set_nonblocking(self, _v): pass
        def send_feature_report(self, data): sent.append(bytes(data))
        def close(self): pass

        def get_feature_report(self, rid, size):
            cmd = tuple(sent[-1][1:4]) if sent else ()  # the controller acknowledges the command it was sent
            return list(cal.EXPECTED_ACK.get(cmd, bytes([rid]))) + [0] * size

    monkeypatch.setattr(dev.hid, "device", FakeHid)
    monkeypatch.setattr(dev, "share_with_games", lambda: True)
    return dev.DualSense(dev.DeviceInfo(b"x", 0x0CE6, "DualSense", transport, "DualSense")), sent


def test_range_calibration_runs_over_bluetooth_on_windows_with_the_crc(monkeypatch):
    """Owner's controller, Windows, Bluetooth: 0x82 range begin/end acknowledged and took effect (§81). It needs the
    Bluetooth CRC like every feature report sent to the controller."""
    import struct

    import dualsense_health.device as dev
    from dualsense_health.protocol import calibration as cal
    from dualsense_health.protocol.constants import CRC_SEED_SET_FEATURE, Transport
    from dualsense_health.protocol.crc import report_crc

    monkeypatch.setattr(dev.sys, "platform", "win32")
    ds, sent = _acking_ds(monkeypatch, Transport.BLUETOOTH)
    ds.calib_range_begin()
    ds.calib_range_end()
    p = cal.payload(cal.REPORT_CALIB, cal.RANGE_BEGIN)
    assert sent[0][:-4] == p[:-4] and sent[0][-4:] == struct.pack("<I", report_crc(CRC_SEED_SET_FEATURE, p[:-4]))
    with pytest.raises(dev.DeviceError, match="USB cable"):
        ds.calib_center_begin()  # the centre wizard stays on the cable: not tested over Bluetooth
    with pytest.raises(dev.DeviceError, match="USB cable"):
        ds.save_calibration_permanently()  # and keeping stays on the cable everywhere


def test_range_over_bluetooth_stays_off_on_the_mac_until_tested_there(monkeypatch):
    import dualsense_health.device as dev
    from dualsense_health.protocol.constants import Transport

    monkeypatch.setattr(dev.sys, "platform", "darwin")
    ds, sent = _acking_ds(monkeypatch, Transport.BLUETOOTH)
    with pytest.raises(dev.DeviceError, match="USB cable"):
        ds.calib_range_begin()
    assert not sent


def test_range_over_usb_is_sent_unchanged(monkeypatch):
    from dualsense_health.protocol import calibration as cal
    from dualsense_health.protocol.constants import Transport

    ds, sent = _acking_ds(monkeypatch, Transport.USB)
    ds.calib_range_begin()
    assert sent[0] == cal.payload(cal.REPORT_CALIB, cal.RANGE_BEGIN)


def _pretend_windows_11(monkeypatch):
    """Patch sys.platform to win32 AND give sys.getwindowsversion a plausible Windows 11 value: the code reads the
    build number, and the attribute does not exist on macOS/Linux (raising=False makes the test portable)."""
    import types

    monkeypatch.setattr(sys, "platform", "win32")
    win11 = types.SimpleNamespace(major=10, minor=0, build=22631)
    monkeypatch.setattr(sys, "getwindowsversion", lambda: win11, raising=False)


@pytest.mark.parametrize("platform", ["win32", "darwin"])
def test_sticks_menu_offers_range_over_bluetooth_only_where_tested(monkeypatch, tmp_path, platform):
    import dualsense_health.device as dev
    from dualsense_health.protocol.constants import Transport
    from dualsense_health.sim import device as simdev
    from dualsense_health.sim.driver import AppDriver

    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    if platform == "win32":
        _pretend_windows_11(monkeypatch)
    else:
        monkeypatch.setattr(dev.sys, "platform", platform)
    simdev.SIM_NVM.clear()
    d = AppDriver("offset")
    try:
        d.sim.info = d.sim.info.__class__(b"sim", d.sim.info.product_id, d.sim.info.model, Transport.BLUETOOTH, "")
        page = d.page("Sticks")
        page._refresh_transport()
        assert page._fix_items["range"].isEnabled() is (platform == "win32")
        assert not page._fix_items["centre"].isEnabled()
    finally:
        d.close()


def test_range_flow_over_bluetooth_ends_with_keep_asking_for_the_cable(monkeypatch, tmp_path):
    """The whole flow over Bluetooth in the app (Windows): measure, store (temporary), and Keep says to plug in
    instead of opening the "Keep permanently" question."""
    from dualsense_health.protocol.constants import Transport
    from dualsense_health.sim import device as simdev
    from dualsense_health.sim.driver import AppDriver
    from dualsense_health.ui.pages import range_card

    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    _pretend_windows_11(monkeypatch)
    asked = []
    monkeypatch.setattr(range_card, "ask", lambda *a, **k: asked.append(a) or True)
    simdev.SIM_NVM.clear()
    d = AppDriver("offset")
    try:
        d.sim.info = d.sim.info.__class__(b"sim", d.sim.info.product_id, d.sim.info.model, Transport.BLUETOOTH, "")
        card = d.page("Sticks").range_fix
        card.advance()
        assert card._stage == "measure_before", card.step.text()
        card.keep.show()
        card.make_permanent()
        assert card.step.text() == range_card.KEEP_NEEDS_CABLE and not asked
    finally:
        d.close()
