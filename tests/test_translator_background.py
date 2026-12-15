"""The translator keeps working after the window closes (owner, 2026-12-14, item 18; PROJECT_NOTES §99): the background
tracker owns the virtual pad. Windows only in real life; here the tracker runs with a fake HID device, fake ViGEm pads
and a fake HidHide, on any system. Never touches the owner's real tracker: every test has its own data folder."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time

import pytest

from dualsense_health.monitor import lease, settings, translate
from dualsense_health.monitor import tracker as tr
from dualsense_health.monitor.translate import DeviceOutput, TrackerTranslator
from dualsense_health.protocol.constants import Transport
from dualsense_health.protocol.encode import RawInput, encode_usb
from dualsense_health.protocol.output_report import (
    COMMON_SIZE,
    VF0_LEFT_TRIGGER,
    VF0_RIGHT_TRIGGER,
    VF1_LIGHTBAR,
)
from dualsense_health.storage.history import HistoryStore
from dualsense_health.translator import hidhide, notice, shared, xusb
from dualsense_health.translator.engine import RUMBLE_HZ, STALE_S
from tests.test_hidhide import ME, USB, FakeHidHide


@pytest.fixture(autouse=True)
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(notice, "background_supported", lambda: True)  # pretend Windows
    monkeypatch.setattr(tr, "share_with_games", lambda: False)
    return tmp_path


# ------------------------------------------------------------------------------------------------- fakes
class Pad:
    def __init__(self, on_rumble=None, kind="x360", on_light=None):
        self.on_rumble, self.on_light, self.kind = on_rumble, on_light, kind
        self.sent, self.is_open = [], True

    def update(self, report):
        if self.is_open and (not self.sent or self.sent[-1] != report):
            self.sent.append(report)
        return self.is_open

    def player(self):
        return 1

    def close(self):
        self.is_open = False


class Pads:
    """The virtual pads that exist, whichever process plugged them in; `most` is the most that ever existed at once."""

    def __init__(self):
        self.made: list[Pad] = []
        self.most = 0

    def __call__(self, on_rumble=None, kind="x360", on_light=None):
        pad = Pad(on_rumble, kind, on_light)
        self.made.append(pad)
        self.most = max(self.most, self.open)
        return pad

    @property
    def open(self) -> int:
        return sum(p.is_open for p in self.made)


class Hid:
    """A DualSense handle: queued reports come back one per read, then silence; writes are kept."""

    def __init__(self, reports=(), fw=0x0215):
        self.reports, self.writes, self.closed, self.timeouts = list(reports), [], False, []
        self.unplugged, self.fw = False, fw
        self.write_delay = 0.0

    def read(self, size, timeout_ms):
        self.timeouts.append(timeout_ms)
        if self.unplugged:
            raise OSError("gone")
        if self.reports:
            return list(self.reports.pop(0))
        time.sleep(min(timeout_ms, 5) / 1000)
        return []

    def write(self, data):
        if self.unplugged:
            raise OSError("gone")
        if self.write_delay:
            time.sleep(self.write_delay)
        self.writes.append(bytes(data))
        return len(data)

    def get_feature_report(self, rid, size):
        out = bytearray(size)
        out[0] = rid
        if rid == 0x20:
            out[44:46] = self.fw.to_bytes(2, "little")
        return bytes(out)

    def close(self):
        self.closed = True


def report(**kw) -> list[int]:
    return list(encode_usb(RawInput(**kw), 1, 0))


def common(data: bytes) -> bytes:
    return data[1:1 + COMMON_SIZE]  # a USB output report: id, then the common block


def want_translator(kind=notice.XBOX, hide=False, accepted=True, background=False):
    settings.save(notice.SETTING, True)
    settings.save(notice.KIND_SETTING, kind)
    settings.save(notice.HIDE_SETTING, hide)
    settings.save("background_tracking", background)
    if accepted:
        notice.accept()


def make(data, cloak=None, **kw):
    pads, logs = Pads(), []
    t = tr.Tracker(HistoryStore(data / "history.sqlite"),
                   TrackerTranslator(pad_factory=pads, log=logs.append, cloak=cloak, device_ids=lambda: [USB],
                                     not_attached=lambda ids: [], can_still_see=lambda: True, **kw))
    t.cid, t.product_id = "AA:BB:CC:DD:EE:FF", 0x0CE6
    return t, pads, logs


def plug_in(t, hid=None, transport=Transport.USB):
    hid = hid or Hid()
    t.dev, t._last_report = hid, time.monotonic()
    t.translation.attach(hid, transport)
    return hid


# ------------------------------------------------------------------------------------------------- when it runs
def test_runs_only_when_accepted_and_on_and_windows(data, monkeypatch):
    t, pads, _ = make(data)
    cfg = settings.load()
    assert t.translation.sync(cfg) is False and not pads.made  # off by default
    settings.save(notice.SETTING, True)
    assert t.translation.sync(settings.load()) is False and not pads.made  # on, but the notice isn't accepted
    notice.accept()
    assert t.translation.sync(settings.load()) is True and pads.open == 1
    settings.save(notice.SETTING, False)
    assert t.translation.sync(settings.load()) is False and pads.open == 0
    settings.save(notice.SETTING, True)
    monkeypatch.setattr(notice, "background_supported", lambda: False)  # a Mac: never, whatever the setting says
    assert t.translation.sync(settings.load()) is False and pads.open == 0


def test_an_old_notice_does_not_count(data):
    t, pads, _ = make(data)
    settings.save(notice.SETTING, True)
    settings.save(notice.ACCEPTED, notice.NOTICE_VERSION - 1)  # accepted before the wording changed
    assert t.translation.sync(settings.load()) is False and not pads.made


@pytest.mark.parametrize("kind,pad_kind", [(notice.XBOX, "x360"), (notice.PLAYSTATION, "ds4")])
def test_the_pad_is_the_kind_the_person_chose(data, kind, pad_kind):
    want_translator(kind)
    t, pads, _ = make(data)
    t.translation.sync(settings.load())
    assert [p.kind for p in pads.made] == [pad_kind] and pads.open == 1


def test_switching_kind_swaps_the_pad_and_never_two_at_once(data):
    want_translator(notice.XBOX)
    t, pads, _ = make(data)
    t.translation.sync(settings.load())
    settings.save(notice.KIND_SETTING, notice.PLAYSTATION)
    t.translation.sync(settings.load())
    assert [p.kind for p in pads.made] == ["x360", "ds4"] and pads.open == 1 and pads.most == 1
    t.translation.sync(settings.load())  # nothing changed: no churn
    assert len(pads.made) == 2


def test_no_driver_is_said_once_and_retried_later(data):
    from dualsense_health.translator.vigem import VigemError

    want_translator()
    calls, logs = [], []

    def broken(**_kw):
        calls.append(1)
        raise VigemError("Needs the ViGEmBus driver")

    clock = [100.0]
    tt = TrackerTranslator(pad_factory=broken, log=logs.append, clock=lambda: clock[0])
    for _ in range(5):
        assert tt.sync(settings.load()) is False
    assert len(calls) == 1 and len(logs) == 1 and "ViGEmBus" in tt.error  # one try, one log line, not one a second
    clock[0] += translate.RETRY_PAD_S + 1
    tt.sync(settings.load())
    assert len(calls) == 2
    assert shared.tracker_state()["error"] == tt.error and not shared.tracker_state()["running"]


# ------------------------------------------------------------------------------------------------- reports and output
def test_every_report_reaches_the_pad_and_the_tracker_keeps_records_off(data):
    want_translator()
    t, pads, _ = make(data)
    t.record = False  # the window holds the record
    t.translation.sync(settings.load())
    plug_in(t, Hid([report(buttons={"cross"}, left=(255, 128)) for _ in range(5)]))
    t._drain(time.monotonic() + 0.2)
    last = pads.made[0].sent[-1]
    assert last.buttons & xusb.A and last.lx > 30000  # Cross is A, the stick went right
    assert t.recorder is None and t.store.controllers() == []  # translating is not recording


def test_a_reading_while_translating_never_waits_longer_than_a_pump(data):
    want_translator()
    t, _, _ = make(data)
    t.translation.sync(settings.load())
    hid = plug_in(t)
    t._drain(time.monotonic() + 0.1)
    assert hid.timeouts and max(hid.timeouts) <= tr.PUMP_MS  # a quiet controller is let go of in time
    t2, _, _ = make(data)
    hid2 = plug_in(t2)
    t2._drain(time.monotonic() + 0.1)
    assert max(hid2.timeouts) > tr.PUMP_MS  # not translating: the old long blocking read, nothing changes


def test_rumble_and_light_come_back_to_the_dualsense_at_the_limit(data):
    want_translator(notice.PLAYSTATION)
    t, pads, _ = make(data)
    t.translation.sync(settings.load())
    hid = plug_in(t)
    pad = pads.made[0]
    end = time.monotonic() + 1.0
    n = 0
    while time.monotonic() < end:  # a game asking for rumble as fast as it can, for one second
        pad.on_rumble(n % 255 + 1, 100)
        pad.on_light(10, 20, 30)
        t.translation.report_seen()
        t.translation.pump()
        n += 1
        time.sleep(0.0005)
    rumble = [common(w) for w in hid.writes if common(w)[2] or common(w)[3]]
    assert 0 < len(rumble) <= RUMBLE_HZ + 3, f"{len(rumble)} rumble writes in a second"
    assert all(not (c[0] & (VF0_RIGHT_TRIGGER | VF0_LEFT_TRIGGER)) for c in map(common, hid.writes)), \
        "a rumble or colour report must never touch the trigger effects the window may be playing"
    colour = [common(w) for w in hid.writes if common(w)[1] & VF1_LIGHTBAR]
    assert colour and bytes(colour[-1][44:47]) == bytes((10, 20, 30))
    pad.on_rumble(0, 0)  # the game stops
    time.sleep(0.05)
    t.translation.report_seen()
    t.translation.pump()
    assert common(hid.writes[-1])[2] == 0 and common(hid.writes[-1])[3] == 0 or any(
        common(w)[2:4] == b"\x00\x00" and common(w)[0] & 0x02 for w in hid.writes[-2:])


def test_stopping_turns_the_motors_off_and_gives_the_light_bar_back(data):
    want_translator(notice.PLAYSTATION)
    t, pads, _ = make(data)
    t.translation.sync(settings.load())
    hid = plug_in(t)
    pads.made[0].on_rumble(255, 255)
    pads.made[0].on_light(200, 0, 0)
    t.translation.report_seen()
    t.translation.pump(time.monotonic() + 1)
    settings.save(notice.SETTING, False)
    t.translation.sync(settings.load())
    assert not pads.made[0].is_open
    last = [common(w) for w in hid.writes]
    assert any(c[2] == 0 and c[3] == 0 and c[0] & 0x02 for c in last), "a stop report for the motors"
    assert bytes(next(c for c in reversed(last) if c[1] & VF1_LIGHTBAR)[44:47]) == bytes(translate.LIGHT_BACK)


def test_a_stop_that_could_not_go_out_waits_and_goes_when_the_link_is_back(data):
    """Bluetooth: no write while the controller has gone quiet. Motors left on would be worse than a late stop."""
    now = [0.0]
    dev = Hid()
    out = DeviceOutput(dev, Transport.BLUETOOTH, clock=lambda: now[0])
    out.rumble(255, 255)
    assert len(dev.writes) == 1 and len(dev.writes[0]) == 78 and dev.writes[0][0] == 0x31  # the Bluetooth report
    now[0] += translate.SILENT_S + 0.1  # the controller stopped sending its own reports
    out.rumble(0, 0)
    out.flush()
    assert len(dev.writes) == 1 and not out.settled()  # nothing piled onto the struggling link
    out.report_seen()  # it talks again
    out.flush()
    assert len(dev.writes) >= 2 and out.settled()
    assert common_bt(dev.writes[-1])[2:4] == b"\x00\x00" or common_bt(dev.writes[-2])[2:4] == b"\x00\x00"


def common_bt(data: bytes) -> bytes:
    return data[3:3 + COMMON_SIZE]


def test_a_slow_write_pauses_all_writes_until_the_link_drains(data):
    now, perf = [0.0], [0.0]
    dev = Hid()

    def slow_write(d):
        perf[0] += translate.STALL_S + 0.1  # this write took longer than STALL_S: the link jammed
        Hid.write(dev, d)

    dev.write = slow_write
    out = DeviceOutput(dev, Transport.BLUETOOTH, clock=lambda: now[0], timer=lambda: perf[0])
    out.rumble(10, 10)
    n = len(dev.writes)
    now[0] += 0.1
    out.report_seen()
    out.rumble(20, 20)
    assert len(dev.writes) == n and out.blocked_until > now[0]  # blocked while it drains
    now[0] += translate.DRAIN_S + 0.1
    out.report_seen()
    out.flush()
    assert len(dev.writes) > n and out.settled()


def test_shutdown_forces_the_stop_even_while_blocked(data):
    want_translator()
    t, pads, _ = make(data)
    t.translation.sync(settings.load())
    hid = plug_in(t)
    t.translation.out.report_seen()
    pads.made[0].on_rumble(255, 255)
    t.translation.pump(time.monotonic() + 1)
    t.translation.out.blocked_until = time.monotonic() + 100
    t.translation.out.last_report -= 100  # quiet and jammed
    n = len(hid.writes)
    t.translation.shutdown()
    assert len(hid.writes) > n and not pads.made[0].is_open


def test_a_broken_write_ends_writing_but_not_the_pad(data):
    dev = Hid()
    out = DeviceOutput(dev, Transport.USB)
    dev.unplugged = True
    out.rumble(5, 5)
    assert out.broken and out.writes == 0
    out.rumble(0, 0)  # nothing raised, nothing sent


# ------------------------------------------------------------------------------------------------- the DualSense drops
def test_a_dropped_dualsense_leaves_a_neutral_pad_and_reconnecting_carries_on(data):
    want_translator()
    t, pads, _ = make(data)
    t.translation.sync(settings.load())
    hid = plug_in(t, Hid([report(buttons={"cross", "l1"}, left=(255, 255)) for _ in range(4)]))
    t._drain(time.monotonic() + 0.1)
    held = pads.made[0].sent[-1]
    assert held.buttons and held.lx > 30000  # something is held down in the game
    hid.unplugged = True  # the cable is pulled, or the link drops
    t._drain(time.monotonic() + 0.2)
    assert t.dev is None  # closed by the read error
    neutral = pads.made[0].sent[-1]
    assert neutral == xusb.XusbReport() and pads.open == 1  # nothing held down; the game still has its controller
    settings.save("background_tracking", False)
    assert t.translation.sync(settings.load()) is True  # the pad outlives the controller
    plug_in(t, Hid([report(buttons={"circle"}) for _ in range(3)]))  # it is back
    t._drain(time.monotonic() + 0.1)
    assert pads.made[0].sent[-1].buttons & xusb.B and len(pads.made) == 1  # same pad, carries on


def test_a_controller_gone_quiet_is_let_go_of(data):
    want_translator()
    t, pads, _ = make(data)
    t.translation.sync(settings.load())
    plug_in(t, Hid([report(buttons={"cross"})]))
    t._drain(time.monotonic() + 0.05)
    assert pads.made[0].sent[-1].buttons
    t.translation.pump(time.monotonic() + STALE_S + 0.1)  # open, but no report for STALE_S
    assert pads.made[0].sent[-1] == xusb.XusbReport()


def test_reconnect_sends_the_games_colour_again_but_never_its_old_rumble(data):
    want_translator(notice.PLAYSTATION)
    t, pads, _ = make(data)
    t.translation.sync(settings.load())
    hid = plug_in(t)
    pads.made[0].on_light(1, 2, 3)
    pads.made[0].on_rumble(255, 255)
    t.translation.report_seen()
    t.translation.pump(time.monotonic() + 1)
    t.translation.detach()
    hid2 = plug_in(t)
    t.translation.report_seen()
    t.translation.pump(time.monotonic() + 2)
    sent = [common(w) for w in hid2.writes]
    assert any(c[1] & VF1_LIGHTBAR and bytes(c[44:47]) == bytes((1, 2, 3)) for c in sent)
    assert not any(c[2] or c[3] for c in sent), "a rumble from before the drop must not buzz on"
    assert hid.writes  # (and the first connection did get both)


# ------------------------------------------------------------------------------------------------- the run loop
def run_loop(t, ticks, monkeypatch, plug=True):
    """Run the real loop; `ticks(n)` is called once a second-tick (CHECK_S shortened) and may change the world."""
    monkeypatch.setattr(tr, "CHECK_S", 0.03)
    monkeypatch.setattr(tr, "TRANSLATE_IDLE_S", 0.03)
    monkeypatch.setattr(tr, "IDLE_POLL_S", 0.03)
    n = [0]
    open_ = [False]
    hid_holder = {}

    def fake_open():
        if not plug:
            return False
        hid_holder["hid"] = plug_in(t, Hid([report()] * 3))
        return True

    def app_is_open(**_k):
        n[0] += 1
        ticks(n[0], open_)
        return open_[0]

    monkeypatch.setattr(lease, "app_is_open", app_is_open)
    monkeypatch.setattr(t, "_open", fake_open)
    t.run()
    return hid_holder


def test_it_keeps_translating_while_the_window_opens_and_closes_and_never_makes_a_second_pad(data, monkeypatch):
    """Item 18 step 3: reopening the window while a game reads. The same pad the whole time: no gap, never two."""
    want_translator()
    t, pads, _ = make(data)
    seen = []

    def ticks(n, open_):
        seen.append((n, open_[0], pads.open, len(pads.made)))
        if n in (3, 7):
            open_[0] = True  # the window opens
        if n in (5, 9):
            open_[0] = False  # and closes
        if n == 12:
            settings.save(notice.SETTING, False)  # turned off

    holder = run_loop(t, ticks, monkeypatch)
    assert pads.most == 1 and len(pads.made) == 1  # never two pads, never a replacement
    assert all(s[2] == 1 for s in seen if 1 < s[0] <= 12), seen  # a pad exists on every tick while it's on
    assert not pads.made[0].is_open  # off: gone
    assert t.recorder is None and t.store.controllers() == []  # bg tracking was off: no history either way
    assert holder["hid"].closed


def test_the_tracker_exits_when_neither_recording_nor_translating_is_wanted(data, monkeypatch):
    want_translator()
    t, pads, _ = make(data)
    run_loop(t, lambda n, _o: settings.save(notice.SETTING, False) if n == 4 else None, monkeypatch)
    assert pads.open == 0 and shared.tracker_state() is None  # the pad and its state file are gone


def test_recording_carries_on_beside_the_translator_and_hands_over_to_the_window(data, monkeypatch):
    want_translator(background=True)
    t, pads, _ = make(data)
    log = []

    def ticks(n, open_):
        log.append((n, open_[0], t.record))
        if n == 5:
            open_[0] = True
        if n == 9:
            open_[0] = False
        if n == 13:
            settings.save(notice.SETTING, False)
            settings.save("background_tracking", False)

    run_loop(t, ticks, monkeypatch)
    assert any(r for _n, o, r in log if not o)  # records while the window is closed
    assert all(not r for _n, o, r in log[6:9] if o)  # and not while the window holds the record
    assert pads.most == 1


def test_a_mac_tracker_is_unchanged(data, monkeypatch):
    """No translator off Windows: the loop, the files and the exit behave as before, whatever the settings say."""
    monkeypatch.setattr(notice, "background_supported", lambda: False)
    want_translator(background=False)
    t, pads, _ = make(data)
    run_loop(t, lambda n, o: None, monkeypatch)  # bg tracking off, translator "on": exits on the first tick
    assert not pads.made and shared.tracker_state() is None
    assert not (data / shared.STATE).exists() and not (data / shared.LOCAL).exists()
    assert t.translation.engine is None  # not even built
    settings.save("background_tracking", True)
    t2, pads2, _ = make(data)
    run_loop(t2, lambda n, o: settings.save("background_tracking", False) if n == 4 else None, monkeypatch)
    assert not pads2.made


def test_main_starts_for_a_translator_left_on_and_not_otherwise(data, monkeypatch):
    """Step 8, sign out and back in: the login start brings it back only if accepted and on."""
    started = []

    class Stub:
        def __init__(self):
            started.append(1)

        def end_session(self, *_a):
            return True

        def run(self):
            pass

    monkeypatch.setattr(tr, "Tracker", Stub)
    monkeypatch.setattr(tr.session_end, "watch", lambda *_a: None)
    from dualsense_health import applog

    monkeypatch.setattr(applog, "setup", lambda *_a, **_k: None)
    for on, accepted, bg, expect in [(True, True, False, 1), (True, False, False, 0), (False, True, False, 0),
                                     (False, False, True, 1), (False, False, False, 0)]:
        started.clear()
        for f in ("tracker.pid",):
            (data / f).unlink(missing_ok=True)
        settings.save(notice.SETTING, on)
        settings.save(notice.ACCEPTED, notice.NOTICE_VERSION if accepted else 0)
        settings.save("background_tracking", bg)
        tr.main([])
        assert len(started) == expect, (on, accepted, bg)


# ------------------------------------------------------------------------------------------------- the files
def test_the_state_file_is_fresh_alive_and_gone_with_the_tracker(data):
    want_translator(notice.PLAYSTATION)
    t, _, _ = make(data)
    t.translation.sync(settings.load())
    st = shared.tracker_state()
    assert st["running"] and st["kind"] == notice.PLAYSTATION and st["player"] == 1 and st["pid"] == os.getpid()
    assert shared.tracker_state(now=time.time() + shared.STATE_FRESH_S + 1) is None  # nobody has said anything lately
    raw = json.loads((data / shared.STATE).read_text())
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    child.wait()
    raw["pid"] = child.pid  # a tracker that crashed: its file is still there, its process is not
    (data / shared.STATE).write_text(json.dumps(raw))
    assert shared.tracker_state() is None
    raw.update(pid=os.getpid(), started=raw["started"] + 100)  # a reused pid
    (data / shared.STATE).write_text(json.dumps(raw))
    assert shared.tracker_state() is None
    (data / shared.STATE).write_text("{not json")
    assert shared.tracker_state() is None
    t.translation.shutdown()
    assert not (data / shared.STATE).exists()


def test_a_tracker_that_never_translated_writes_no_file(data):
    t, _, _ = make(data)
    t.translation.sync(settings.load())
    t.translation.shutdown()
    assert not (data / shared.STATE).exists()


def test_the_window_holding_its_own_pad_makes_the_tracker_keep_off(data):
    """Never two pads: the window's own (the fallback when there was no tracker) wins until it hands over."""
    want_translator()
    t, pads, _ = make(data)
    shared.local_claim()
    assert t.translation.sync(settings.load()) is False and not pads.made
    shared.local_release()
    assert t.translation.sync(settings.load()) is True and pads.open == 1
    shared.local_claim()  # the window started one anyway (a race): the tracker lets go at its next look
    t.translation.sync(settings.load())
    assert pads.open == 0


def test_a_window_that_crashed_holding_a_pad_no_longer_blocks(data):
    want_translator()
    t, pads, _ = make(data)
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    child.wait()
    (data / shared.LOCAL).write_text(f"{child.pid} 1.00")  # a stale lock
    assert not shared.local_active()
    assert t.translation.sync(settings.load()) is True and pads.open == 1


# ------------------------------------------------------------------------------------------------- HidHide
def hidden(state: FakeHidHide) -> bool:
    return USB in state.black or USB in state.session_ids


def test_hiding_follows_the_setting_while_a_pad_exists(data):
    want_translator(hide=True)
    drv = FakeHidHide()
    t, pads, _ = make(data, cloak=hidhide.Cloak(driver=drv, data=data, image=ME))
    t.translation.sync(settings.load())
    assert not hidden(drv)  # no DualSense open yet: nothing to hide
    plug_in(t)
    t.translation.sync(settings.load())
    assert hidden(drv) and ME in drv.white and t.translation.snapshot()["hidden"]
    assert json.loads((data / hidhide.JOURNAL).read_text())["pid"] == os.getpid()
    settings.save(notice.HIDE_SETTING, False)
    t.translation.sync(settings.load())
    assert not hidden(drv) and ME not in drv.white and not (data / hidhide.JOURNAL).exists()
    settings.save(notice.HIDE_SETTING, True)
    t.translation.sync(settings.load())
    settings.save(notice.SETTING, False)
    t.translation.sync(settings.load())
    assert not hidden(drv) and not (data / hidhide.JOURNAL).exists()  # translating stopped: shown again


def test_a_clean_stop_and_a_crash_both_end_with_the_dualsense_shown_again(data):
    want_translator(hide=True)
    drv = FakeHidHide()
    t, _, _ = make(data, cloak=hidhide.Cloak(driver=drv, data=data, image=ME))
    plug_in(t)
    t.translation.sync(settings.load())
    assert hidden(drv)
    t.translation.shutdown()  # SIGTERM, sign-out
    assert not hidden(drv)
    # a crash: the process is gone, nothing ran; the journal says whose it was
    t2, _, _ = make(data, cloak=hidhide.Cloak(driver=drv, data=data, image=ME))
    plug_in(t2)
    t2.translation.sync(settings.load())
    assert hidden(drv)
    j = json.loads((data / hidhide.JOURNAL).read_text())
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    j.update(pid=dead.pid)
    (data / hidhide.JOURNAL).write_text(json.dumps(j))
    assert hidhide.Cloak(driver=drv, data=data, image=ME).recover() is True  # the next start (tracker or window)
    assert not hidden(drv) and ME not in drv.white


def test_the_recovery_at_start_runs_once_even_with_the_window_open_and_never_while_translating(data, monkeypatch):
    calls = []
    monkeypatch.setattr(tr, "_show_to_games_again", lambda: calls.append(1) or False)
    want_translator(background=True)
    t, _, _ = make(data)
    run_loop(t, lambda n, o: (o.__setitem__(0, True) if n == 1 else None) or
             (settings.save("background_tracking", False) or settings.save(notice.SETTING, False) if n == 6 else None),
             monkeypatch, plug=False)
    assert calls == []  # translating from tick one: our own journal is never "a crash"
    calls.clear()
    t2, _, _ = make(data)
    settings.save(notice.SETTING, False)
    settings.save("background_tracking", True)
    run_loop(t2, lambda n, o: (o.__setitem__(0, True) if n == 1 else None) or
             (settings.save("background_tracking", False) if n == 5 else None), monkeypatch, plug=False)
    assert len(calls) == 1  # once at the start, window open or not; then not while the window holds things


def test_hiding_waits_for_the_window_to_let_go_during_a_hand_over(data):
    """Window → tracker: the tracker's pad is up first; its hiding starts only after the window's is undone."""
    want_translator(hide=True)
    drv = FakeHidHide()
    t, pads, _ = make(data, cloak=hidhide.Cloak(driver=drv, data=data, image=ME))
    plug_in(t)
    shared.local_claim()
    shared.handover_ask()  # the window is closing and wants the tracker to take over
    t.translation.sync(settings.load())
    assert pads.open == 1 and not hidden(drv)  # the pad is plugged in, hiding is not started yet
    assert t.translation.snapshot()["handover"] and shared.tracker_state()["running"]
    shared.local_release()  # the window unplugged its pad and showed the DualSense
    shared.handover_clear()
    t.translation.sync(settings.load())
    assert hidden(drv) and pads.open == 1


# ------------------------------------------------------------------------------------------------- control
def test_turning_background_tracking_off_keeps_a_translator_that_is_on(data, monkeypatch):
    from dualsense_health.monitor import autostart, control

    calls = []
    monkeypatch.setattr(autostart, "disable", lambda: calls.append("login-off"))
    monkeypatch.setattr(control, "running_pid", lambda: None)
    want_translator(background=True)
    control.stop()
    assert settings.load()["background_tracking"] is False and calls == []  # recording off; the pad and login stay
    control.stop(everything=True)  # uninstall / delete everything
    assert settings.load()[notice.SETTING] is False and calls == ["login-off"]
    monkeypatch.setattr(notice, "background_supported", lambda: False)
    settings.save(notice.SETTING, True)
    calls.clear()
    control.stop()
    assert calls == ["login-off"]  # a Mac: exactly as before


def test_start_for_translator_does_not_switch_recording_on(data, monkeypatch):
    from dualsense_health.monitor import autostart, control

    monkeypatch.setattr(autostart, "enable", lambda: True)
    monkeypatch.setattr(control, "running_pid", lambda: 4242)
    assert control.start_for_translator() == 4242
    assert settings.load()["background_tracking"] is False


# ------------------------------------------------------------------------------------------------- cost
def test_the_cost_of_a_report_is_small_enough_for_a_tracker_that_runs_during_games(data):
    """CPU budget: at 250 reports a second the tracker must stay a small fraction of one core. The translator's part
    (parse + pad update + pump) measured per report; the I/O around it is the same blocking read the tracker always
    did. Generous bound, so a slow CI machine passes; the real number is in PROJECT_NOTES §99."""
    want_translator()
    t, pads, _ = make(data)
    t.translation.sync(settings.load())
    plug_in(t)
    rep = report(buttons={"cross"}, left=(10, 200))
    n = 20000
    t0 = time.perf_counter()
    for i in range(n):
        rep[1] = (i * 7) % 256  # the sticks move: every report changes the pad
        t.translation.report_seen()
        t.translation.feed(rep)
        t.translation.pump()
    per_report_us = (time.perf_counter() - t0) / n * 1e6
    cpu_percent_at_250hz = per_report_us * 250 / 1e6 * 100
    print(f"translator cost {per_report_us:.1f} µs/report = {cpu_percent_at_250hz:.2f} % of a core at 250 Hz")
    assert cpu_percent_at_250hz < 5.0
    assert pads.made[0].sent  # and it really did the work


def test_a_pad_that_does_not_change_costs_the_driver_nothing(data):
    want_translator()
    t, pads, _ = make(data)
    t.translation.sync(settings.load())
    plug_in(t)
    rep = report()
    for _ in range(2000):
        t.translation.feed(rep)
    assert len(pads.made[0].sent) == 1  # a resting controller: one update, not 2000
