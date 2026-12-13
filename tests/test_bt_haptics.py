"""HD haptics over Bluetooth (§49): the report format, sample conversion and pacing, without hardware.
Pacing rule: one report of cushion, small late wake-ups repaid (≤ MAX_CATCHUP), long stalls skipped."""

from __future__ import annotations

import time
import zlib

import numpy as np
import pytest

from dualsense_health.haptics import bt
from dualsense_health.haptics import waveforms as w


def test_report_layout_and_crc():
    r = bt.build_report(seq=3, counter=10, block=bytes(range(128)))
    assert len(r) == 142 and r[0] == 0x32 and r[1] == 0x30
    assert r[2:10] == bytes((0x91, 0x04, 0x66, bt.BUF_LEN, bt.BUF_LEN, 10, 0xD2, 0x40))
    assert r[10:138] == bytes(range(128))
    assert r[138:] == zlib.crc32(b"\xa2" + r[:138]).to_bytes(4, "little")
    assert zlib.crc32(b"\xa2") == 0xEADA2D49  # the seed constant the C implementations use


def test_samples_are_signed_interleaved_at_3khz():
    blocks = bt.to_blocks(np.ones(48000, np.float32) * 0.5, None, gain=1.0)
    assert len(blocks) == round(3000 / 64 + 0.5) or abs(len(blocks) * 64 - 3000) < 64
    pcm = np.frombuffer(blocks[len(blocks) // 2], np.int8).reshape(-1, 2)
    assert abs(int(pcm[:, 0].mean()) - 64) <= 1 and (pcm[:, 1] == 0).all(), "L carries the signal, R silent"


def test_no_aliasing_buzz_from_high_frequencies():
    """A 2.5 kHz tone is above what 3 kHz sampling can carry: it must be filtered, not folded into a 500 Hz buzz."""
    hi = bt.to_blocks(w.tone(2500, 1.0, 1.0), None)
    lo = bt.to_blocks(w.tone(150, 1.0, 1.0), None)
    energy = lambda bl: float(np.abs(np.frombuffer(b"".join(bl), np.int8)).mean())  # noqa: E731
    assert energy(hi) < energy(lo) * 0.35


def test_pacing_is_steady_and_never_bursts():
    times = []
    p = bt.BtHapticsPlayer(lambda data: times.append(time.perf_counter()))
    p.play([bytes(128)] * 20, blocking=True)
    gaps = np.diff(times)
    assert len(times) == 23  # 20 blocks + 3 of trailing silence
    assert abs(float(np.median(gaps)) - bt.PERIOD) < 0.004
    assert (gaps[bt.LEAD:] > bt.PERIOD * 0.5).all(), "only the cushion goes out early, then a steady pace"


def test_after_a_stall_it_skips_instead_of_catching_up():
    times = []

    def slow_once(data):
        times.append(time.perf_counter())
        if len(times) == 3:
            time.sleep(bt.PERIOD * 8)

    p = bt.BtHapticsPlayer(slow_once)
    p.play([bytes(128)] * 30, blocking=True)
    gaps = np.diff(times[3:])
    quick = int((gaps < bt.PERIOD * 0.5).sum())
    assert p.stats["skipped"] > 0, "a long stall is skipped, not repaid"
    assert quick <= bt.MAX_CATCHUP + bt.LEAD, "at most a small catch-up (within the controller's buffer)"


def test_stop_ends_on_silence():
    sent = []
    p = bt.BtHapticsPlayer(sent.append)
    p.play([bytes([50] * 128)] * 200)
    time.sleep(0.1)
    p.stop()
    assert sent[-1][10:138] == bytes(128)


def test_a_stall_near_the_end_never_runs_past_the_queue():
    sent = []

    def stall_late(data):
        sent.append(data)
        if len(sent) == 8:
            time.sleep(bt.PERIOD * 20)  # longer than everything that's left

    p = bt.BtHapticsPlayer(stall_late)
    p.play([bytes([9] * 128)] * 10, blocking=True)
    assert p.stats["errors"] == 0 and sent[-1][10:138] == bytes(128), "still ends on silence, no crash"


def test_haptics_page_plays_over_bluetooth_only_on_a_working_link(tmp_path, monkeypatch):
    import pytest

    pytest.importorskip("PySide6")
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    from dualsense_health.protocol.constants import Transport
    from dualsense_health.sim.driver import AppDriver

    d = AppDriver("healthy")
    try:
        page = d.page("Haptics")
        sent = []

        class FakeBt:
            transport = Transport.BLUETOOTH

            def write(self, data):
                sent.append(bytes(data))

        monkeypatch.setattr(d.hub, "simulate", None)
        monkeypatch.setattr(d.hub, "ds", FakeBt())
        page._link_rate = 0.0  # half-working link: answers, carries nothing
        page.hd("Pulse")
        assert not sent and "isn't carrying data" in page.status.text()
        page._link_rate = 63.0
        page.hd("Pulse")
        d.pump(0.4)
        assert sent and sent[0][0] == 0x32, "HD haptics go out as Bluetooth report 0x32"
        page._bt_player.stop()
    finally:
        monkeypatch.undo()
        d.close()


def test_the_actuator_check_drives_hd_over_bluetooth(tmp_path, monkeypatch):
    """The check's HD step played USB audio only: over Bluetooth nothing moved and it said "HD haptics weak" (§77).
    Now it goes out as report 0x32, left step on the left channel only; never through the USB audio device."""
    pytest.importorskip("PySide6")
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    from dualsense_health.haptics import audio
    from dualsense_health.protocol.constants import Transport
    from dualsense_health.sim.driver import AppDriver

    d = AppDriver("healthy")
    try:
        page = d.page("Haptics")
        sent, usb = [], []

        class FakeBt:
            transport = Transport.BLUETOOTH

            def write(self, data):
                sent.append(bytes(data))

        monkeypatch.setattr(audio, "play", lambda *a, **k: usb.append(a) or True)
        monkeypatch.setattr(d.hub, "ds", FakeBt())
        page._check_hd(np.ones(4800, "float32"), None)
        d.pump(0.3)
        assert sent and all(s[0] == 0x32 for s in sent) and not usb
        page._bt_player.stop()

        class FakeUsb:
            transport = Transport.USB

        sent.clear()
        monkeypatch.setattr(d.hub, "ds", FakeUsb())
        page._check_hd(None, np.ones(4800, "float32"))
        assert usb and not sent  # the cable keeps the USB audio path
    finally:
        monkeypatch.undo()
        d.close()


def test_the_check_runs_its_hd_steps_over_bluetooth(tmp_path, monkeypatch):
    """Whole check on a Bluetooth link: both HD steps run and reach the Bluetooth player."""
    pytest.importorskip("PySide6")
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    from dualsense_health.sim.driver import AppDriver

    d = AppDriver("healthy")
    try:
        page = d.page("Haptics")
        steps = []
        monkeypatch.setattr(page, "_hd_ready", lambda: True)
        monkeypatch.setattr(page, "_check_hd", lambda left, _right: steps.append("L" if left is not None else "R"))
        page.start_check()
        for _ in range(100):
            d.pump(0.1)
            if page.check_btn.isEnabled():
                break
        assert steps == ["L", "R"]
    finally:
        monkeypatch.undo()
        d.close()
