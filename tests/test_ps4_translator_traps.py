"""Traps for the PS4 translator (§98): the same hard cases the Xbox translator survives (§85–87), run through the PS4
path, plus the ones only a second mode brings: switching while a game is reading, the light bar, our own virtual
pad being mistaken for a real controller, and HidHide across a switch. Everything runs on fakes: no driver, no
HidHide, no controller (the real round trip is tools/ps4_translator_check.py)."""

from __future__ import annotations

import ctypes
import itertools
import random
import subprocess
import sys
import threading
import time
import types
from pathlib import Path

import pytest

from dualsense_health.protocol.constants import Hat
from dualsense_health.protocol.input_report import TouchPoint
from dualsense_health.translator import ds4, notice, vigem, xusb
from dualsense_health.translator.engine import RUMBLE_HZ, STALE_S, Translator
from tests.test_ps4_translator import FakePad, _state

ROOT = Path(__file__).resolve().parents[1]
BUTTONS = ("square", "cross", "circle", "triangle", "l1", "r1", "l2", "r2", "create", "options", "l3", "r3", "ps",
           "touchpad")
BIT = {"square": (4, 0x10), "cross": (4, 0x20), "circle": (4, 0x40), "triangle": (4, 0x80), "l1": (5, 0x01),
       "r1": (5, 0x02), "l2": (5, 0x04), "r2": (5, 0x08), "create": (5, 0x10), "options": (5, 0x20),
       "l3": (5, 0x40), "r3": (5, 0x80), "ps": (6, 0x01), "touchpad": (6, 0x02)}


# ------------------------------------------------------------------------------------------ the report itself
class DS4_TOUCH(ctypes.Structure):  # noqa: N801 - nefarius/ViGEmClient include/ViGEm/Common.h, packed to 1
    _pack_ = 1
    _fields_ = [("bPacketCounter", ctypes.c_ubyte), ("bIsUpTrackingNum1", ctypes.c_ubyte),
                ("bTouchData1", ctypes.c_ubyte * 3), ("bIsUpTrackingNum2", ctypes.c_ubyte),
                ("bTouchData2", ctypes.c_ubyte * 3)]


class DS4_REPORT_EX(ctypes.Structure):  # noqa: N801 - the header's Report struct, field for field
    _pack_ = 1
    _fields_ = [("bThumbLX", ctypes.c_ubyte), ("bThumbLY", ctypes.c_ubyte), ("bThumbRX", ctypes.c_ubyte),
                ("bThumbRY", ctypes.c_ubyte), ("wButtons", ctypes.c_ushort), ("bSpecial", ctypes.c_ubyte),
                ("bTriggerL", ctypes.c_ubyte), ("bTriggerR", ctypes.c_ubyte), ("wTimestamp", ctypes.c_ushort),
                ("bBatteryLvl", ctypes.c_ubyte), ("wGyroX", ctypes.c_short), ("wGyroY", ctypes.c_short),
                ("wGyroZ", ctypes.c_short), ("wAccelX", ctypes.c_short), ("wAccelY", ctypes.c_short),
                ("wAccelZ", ctypes.c_short), ("_bUnknown1", ctypes.c_ubyte * 5),
                ("bBatteryLvlSpecial", ctypes.c_ubyte), ("_bUnknown2", ctypes.c_ubyte * 2),
                ("bTouchPacketsN", ctypes.c_ubyte), ("sCurrentTouch", DS4_TOUCH),
                ("sPreviousTouch", DS4_TOUCH * 2)]


def test_the_report_layout_matches_the_drivers_header():
    """Every field lands where ViGEm's DS4_REPORT_EX has it: read our bytes back through the header's own struct."""
    assert ctypes.sizeof(DS4_REPORT_EX) == 60 and ds4.SIZE == 63  # the union pads it to ReportBuffer[63]
    s = _state(left_x=1, left_y=2, right_x=3, right_y=4, l2=200, r2=77, gyro_raw=(-7, 8, -9),
               accel_raw=(10, -11, 12), sensor_timestamp=16 * 4321, battery=6, pressed=("cross", "l1", "ps"),
               hat=Hat.E, touch=(TouchPoint(True, 9, 300, 540), TouchPoint(False, 1, 0, 0)))
    r = DS4_REPORT_EX.from_buffer_copy(ds4.from_state(s, counter=5)[:60])
    assert (r.bThumbLX, r.bThumbLY, r.bThumbRX, r.bThumbRY) == (1, 2, 3, 4)
    assert r.wButtons == 0x20 | 0x0100 | int(Hat.E)  # DS4_BUTTON_CROSS | DS4_BUTTON_SHOULDER_LEFT | east
    assert r.bSpecial & 0x03 == 0x01 and r.bSpecial >> 2 == 5  # DS4_SPECIAL_BUTTON_PS, the counter above it
    assert (r.bTriggerL, r.bTriggerR, r.wTimestamp) == (200, 77, 4321)
    assert (r.wGyroX, r.wGyroY, r.wGyroZ, r.wAccelX, r.wAccelY, r.wAccelZ) == (-7, 8, -9, 10, -11, 12)
    assert r.bBatteryLvlSpecial == 6 | 0x10 and r.bTouchPacketsN == 1 and r.sCurrentTouch.bPacketCounter == 5
    assert r.sCurrentTouch.bIsUpTrackingNum1 == 9 and r.sCurrentTouch.bIsUpTrackingNum2 & 0x80


def test_the_header_button_values_are_ours():
    """DS4_BUTTONS from the header, as wButtons bits (low byte = report byte 4, high byte = byte 5)."""
    header = {"square": 1 << 4, "cross": 1 << 5, "circle": 1 << 6, "triangle": 1 << 7, "l1": 1 << 8,
              "r1": 1 << 9, "l2": 1 << 10, "r2": 1 << 11, "create": 1 << 12, "options": 1 << 13, "l3": 1 << 14,
              "r3": 1 << 15}
    for name, value in header.items():
        byte, bit = BIT[name]
        assert value == bit << (8 * (byte - 4)), name


def test_every_button_combination_with_every_dpad_direction():
    """All 16,384 button combinations, each with a D-pad direction: exactly the pressed bits, nothing else."""
    rest = ds4.from_state(_state())
    rng = random.Random(98)
    hats = list(Hat)
    for mask in range(1 << len(BUTTONS)):
        pressed = [b for i, b in enumerate(BUTTONS) if mask >> i & 1]
        hat = hats[rng.randrange(len(hats))]
        r = ds4.from_state(_state(pressed=pressed, hat=hat))
        want = bytearray(rest)
        for b in pressed:
            byte, bit = BIT[b]
            want[byte] |= bit
        want[4] = (want[4] & 0xF0) | int(hat)
        assert r == bytes(want), (pressed, hat)


@pytest.mark.parametrize("hat", [9, 12, 15, 255, -1])
def test_a_garbage_dpad_value_presses_nothing(hat):
    assert ds4.from_state(_state(hat=hat))[4] & 0x0F == 8


def test_every_stick_trigger_and_out_of_range_value_fits_a_byte():
    for v in itertools.chain(range(256), (-1, -500, 256, 10_000)):
        r = ds4.from_state(_state(left_x=v, left_y=v, right_x=v, right_y=v, l2=v, r2=v))
        want = max(0, min(255, v))
        assert (r[0], r[1], r[2], r[3], r[7], r[8]) == (want,) * 6


@pytest.mark.parametrize(("x", "y", "want"), [
    (0, 0, (0, 0)), (1919, 1079, (1919, 942)), (5000, 5000, (1919, 942)), (-3, -3, (0, 0)), (960, 540, (960, 471)),
])
def test_touch_extremes_stay_on_the_ds4_touchpad(x, y, want):
    r = ds4.from_state(_state(touch=(TouchPoint(True, 200, x, y), TouchPoint(False, 0, 0, 0))))
    assert ds4.unpack(r)["touch"][0] == want
    assert r[34] == 200 & 0x7F  # an id never sets the "finger up" bit


def test_motion_battery_timestamp_and_counter_extremes_never_overflow():
    s = _state(gyro_raw=(10**6, -(10**6), 0), accel_raw=(32768, -32769, 1), sensor_timestamp=2**32 - 1,
               battery=-4)
    r = ds4.from_state(s, counter=2**20 + 3)
    u = ds4.unpack(r)
    assert u["gyro"] == (32767, -32768, 0) and u["accel"] == (32767, -32768, 1)
    assert r[29] == 0x10 and r[11] == 0 and r[6] >> 2 == 3 and r[33] == 3 and len(r) == 63


# ------------------------------------------------------------------------------------------ the engine under load
def _engine(kind="ds4", send_light=None, send_rumble=None):
    pads = []

    def factory(**kw):
        pads.append(FakePad(**kw))
        return pads[-1]

    lights, rumbles = [], []
    eng = Translator(send_rumble=send_rumble or (lambda a, b: rumbles.append((a, b))), pad_factory=factory,
                     kind=kind, send_light=send_light or lights.append)
    eng.start()
    return eng, pads, lights, rumbles


def test_a_game_hammering_the_light_bar_is_sent_at_most_rumble_hz_and_the_last_colour_wins():
    eng, pads, lights, _r = _engine()
    t = 100.0
    for i in range(1000):  # a game cycling colours every millisecond for a second
        pads[0].on_light(i % 256, 0, 0)
        if i % 15 == 0:
            eng.pump(now=t + i / 1000)
    eng.pump(now=t + 2.0)
    assert len(lights) <= RUMBLE_HZ * 1 + 2
    assert lights[-1] == (999 % 256, 0, 0)
    eng.stop()


def test_the_light_and_rumble_never_go_out_from_the_drivers_thread():
    callers = []
    eng, pads, _l, _r = _engine(send_light=lambda c: callers.append(threading.current_thread()),
                                send_rumble=lambda a, b: callers.append(threading.current_thread()))
    th = threading.Thread(target=lambda: (pads[0].on_light(1, 2, 3), pads[0].on_rumble(9, 9)))
    th.start()
    th.join()
    assert callers == []  # recorded only
    eng.pump(now=50.0)
    assert callers and all(c is threading.main_thread() for c in callers)
    eng.stop()


def test_light_and_rumble_after_stop_are_ignored():
    eng, pads, lights, rumbles = _engine()
    eng.stop()
    pads[0].on_light(255, 0, 0)
    pads[0].on_rumble(255, 255)
    eng.pump(now=99.0)
    assert lights == [] and rumbles == []


def test_a_crashing_light_handler_never_stops_the_translator_stopping():
    def boom(_c):
        raise RuntimeError("the DualSense went away")

    eng, pads, _l, _r = _engine(send_light=boom)
    pads[0].on_light(1, 1, 1)
    with pytest.raises(RuntimeError):
        eng.pump(now=10.0)  # the window thread sees it (the app's handler never raises: it checks the hub)
    eng.stop()  # giving the light back raises too: swallowed, the pad is still unplugged
    assert not pads[0].is_open and not eng.running


def test_feed_light_rumble_pump_and_stop_racing_never_break():
    eng, pads, _l, _r = _engine()
    stop = threading.Event()
    errors = []

    def run(fn):
        try:
            while not stop.is_set():
                fn()
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    s = _state(pressed=("cross",))
    jobs = [lambda: eng.feed(s), lambda: pads[0].on_light(1, 2, 3), lambda: pads[0].on_rumble(4, 5),
            lambda: eng.pump(), lambda: eng.neutral()]
    threads = [threading.Thread(target=run, args=(j,)) for j in jobs]
    for th in threads:
        th.start()
    time.sleep(0.3)
    eng.stop()
    time.sleep(0.05)
    stop.set()
    for th in threads:
        th.join()
    assert errors == [] and not pads[0].is_open


def test_a_controller_that_freezes_mid_stick_lets_go_in_time():
    eng, pads, _l, _r = _engine()
    eng.feed(_state(left_x=0, right_y=255, pressed=("r2",), r2=255), t=10.0)
    assert not eng.stale(now=10.0 + STALE_S / 2)
    assert eng.stale(now=10.0 + STALE_S)
    assert pads[0].sent[-1] == ds4.neutral()
    eng.stop()


def test_start_stop_a_hundred_times_leaves_nothing_plugged_in():
    pads = []

    def factory(**kw):
        pads.append(FakePad(**kw))
        return pads[-1]

    eng = Translator(send_rumble=lambda a, b: None, pad_factory=factory, kind="ds4", send_light=lambda c: None)
    for _ in range(100):
        eng.start()
        eng.feed(_state(pressed=("cross",)))
        eng.stop()
    assert len(pads) == 100 and not any(p.is_open for p in pads)
    assert all(p.sent[-1] == ds4.neutral() for p in pads)


def test_a_switch_racing_a_game_never_sends_a_report_to_the_wrong_kind_of_pad():
    """The reader thread feeds 690 reports a second while the person flips Xbox ↔ PS4: an Xbox pad must only ever
    get Xbox reports and a PS4 pad only PS4 reports, and never two pads at once."""
    pads = []

    def factory(**kw):
        pads.append(FakePad(**kw))
        return pads[-1]

    eng = Translator(send_rumble=lambda a, b: None, pad_factory=factory, kind="x360", send_light=lambda c: None)
    eng.start()
    stop = threading.Event()
    s = _state(pressed=("cross",))

    def reader():
        while not stop.is_set():
            eng.feed(s)

    th = threading.Thread(target=reader)
    th.start()
    for i in range(60):
        eng.stop()
        eng.kind = "ds4" if i % 2 == 0 else "x360"
        eng.start()
        assert sum(p.is_open for p in pads) == 1
    stop.set()
    th.join()
    eng.stop()
    for p in pads:
        if p.kind == "ds4":
            assert all(isinstance(r, bytes) and len(r) == 63 for r in p.sent), "Xbox report on a PS4 pad"
        else:
            assert not any(isinstance(r, bytes) for r in p.sent), "PS4 report on an Xbox pad"


# ------------------------------------------------------------------------------------------ the driver binding
class FakeLib:
    """ViGEmClient's calls, scripted, for a DS4 target; counts what was allocated and freed."""

    def __init__(self, connect=vigem.ERROR_NONE, add=vigem.ERROR_NONE, register=vigem.ERROR_NONE):
        self.codes = {"vigem_connect": connect, "vigem_target_add": add,
                      "vigem_target_ds4_register_notification": register}
        self.calls, self.updates = [], []
        self.live = {"client": 0, "target": 0}

    def __getattr__(self, name):
        def call(*args):
            self.calls.append(name)
            if name == "vigem_alloc":
                self.live["client"] += 1
                return 1
            if name in ("vigem_target_ds4_alloc", "vigem_target_x360_alloc"):
                self.live["target"] += 1
                return 2
            if name == "vigem_free":
                self.live["client"] -= 1
            if name == "vigem_target_free":
                self.live["target"] -= 1
            if name == "vigem_target_ds4_update_ex_ptr":
                self.updates.append(bytes(args[2]._obj))
            return self.codes.get(name, vigem.ERROR_NONE)

        return call


@pytest.fixture
def fake_lib(monkeypatch):
    def make(**codes):
        lib = FakeLib(**codes)
        monkeypatch.setattr(vigem, "library", lambda: lib)
        monkeypatch.setattr(vigem, "driver_installed", lambda: True)
        monkeypatch.setattr(vigem, "PLUG_RETRY_S", 0)
        monkeypatch.setattr(vigem, "UNPLUG_SETTLE_S", 0)
        monkeypatch.setattr(vigem, "_KEEP_ALIVE", [])
        monkeypatch.setattr(vigem, "ds4_callback_type", lambda: ctypes.CFUNCTYPE(  # WINFUNCTYPE is Windows only
            None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ubyte, ctypes.c_ubyte, vigem.DS4_LIGHTBAR_COLOR,
            ctypes.c_void_p))
        return lib

    return make


@pytest.mark.parametrize("fail", [{"connect": 0xE0000001}, {"add": 0xE0000002}, {"add": vigem.NOT_PLUGGED_IN},
                                  {"register": 0xE000000B}])
def test_every_failure_while_plugging_in_a_ps4_pad_frees_everything(fake_lib, fail):
    lib = fake_lib(**fail)
    with pytest.raises(vigem.VigemError):
        vigem.VirtualPad.open(kind=vigem.DS4, on_rumble=lambda a, b: None, on_light=lambda r, g, b: None)
    assert lib.live == {"client": 0, "target": 0}, lib.calls
    assert "vigem_target_x360_alloc" not in lib.calls


def test_a_ps4_pad_sends_whole_reports_only_and_nothing_after_close(fake_lib):
    lib = fake_lib()
    pad = vigem.VirtualPad.open(kind=vigem.DS4)
    full = ds4.from_state(_state(pressed=("cross",)))
    assert pad.update(full)
    assert not pad.update(full[:40])  # short: would leave the last report's buttons held
    assert not pad.update(xusb.XusbReport(buttons=xusb.A))  # an Xbox report on a PS4 pad
    assert pad.player() is None  # PS4 pads have no Xbox player slot
    pad.close()
    pad.close()
    assert not pad.update(ds4.neutral())
    assert lib.updates == [full] and lib.live == {"client": 0, "target": 0}
    assert "vigem_target_x360_update" not in lib.calls and "vigem_target_x360_get_user_index" not in lib.calls


def test_crashing_rumble_and_light_handlers_never_reach_the_driver(fake_lib):
    fake_lib()
    pad = vigem.VirtualPad.open(kind=vigem.DS4, on_rumble=lambda a, b: 1 / 0, on_light=lambda r, g, b: 1 / 0)
    assert pad._callback is not None
    pad._callback(None, None, 10, 20, vigem.DS4_LIGHTBAR_COLOR(1, 2, 3), None)  # the driver calling in
    pad.close()


def test_the_driver_callback_hands_over_rumble_then_colour(fake_lib):
    fake_lib()
    got = []
    pad = vigem.VirtualPad.open(kind=vigem.DS4, on_rumble=lambda a, b: got.append(("r", a, b)),
                                on_light=lambda r, g, b: got.append(("l", r, g, b)))
    pad._callback(None, None, 200, 30, vigem.DS4_LIGHTBAR_COLOR(255, 64, 0), None)
    assert got == [("r", 200, 30), ("l", 255, 64, 0)]
    pad.close()


def test_unplugging_a_ps4_pad_never_frees_what_the_drivers_listener_still_reads(fake_lib):
    """The §86 crash, PS4 side: unregister first, then remove; the target and callback stay alive."""
    lib = fake_lib()
    for _ in range(3):
        pad = vigem.VirtualPad.open(kind=vigem.DS4, on_rumble=lambda a, b: None)
        cb = pad._callback
        pad.close()
        assert (cb, 2) in vigem._KEEP_ALIVE
    assert "vigem_target_free" not in lib.calls and lib.live["client"] == 0
    order = [c for c in lib.calls if c in ("vigem_target_ds4_unregister_notification", "vigem_target_remove")]
    assert order[:2] == ["vigem_target_ds4_unregister_notification", "vigem_target_remove"]
    assert "vigem_target_x360_unregister_notification" not in lib.calls


def test_a_slow_first_ps4_plug_is_retried_with_a_new_ps4_target(fake_lib):
    lib = fake_lib()
    answers = [vigem.NOT_PLUGGED_IN, vigem.ERROR_NONE]
    real = lib.__getattr__

    def scripted(name):
        if name == "vigem_target_add":
            return lambda *a: (lib.calls.append(name), answers.pop(0))[1]
        return real(name)

    lib.__class__ = type("Scripted", (FakeLib,), {"__getattr__": lambda self, n: scripted(n)})
    pad = vigem.VirtualPad.open(kind=vigem.DS4)
    assert pad.is_open and lib.calls.count("vigem_target_ds4_alloc") == 2 and lib.calls.count("vigem_target_free") == 1
    pad.close()


def test_the_mac_app_still_starts_with_the_ps4_parts():
    """ds4.py and the PS4 callback type must not touch Windows-only ctypes at import (the Mac app imports them)."""
    code = (
        "import ctypes, sys\n"
        "for n in ('WinDLL', 'WINFUNCTYPE', 'windll', 'oledll', 'OleDLL'):\n"
        "    if hasattr(ctypes, n): delattr(ctypes, n)\n"
        "sys.platform = 'darwin'\n"
        "import dualsense_health.translator.ds4 as d, dualsense_health.translator.vigem as v\n"
        "import dualsense_health.device as dev\n"
        "assert len(d.neutral()) == 63 and dev.is_virtual(b'x') is False\n"
        "try:\n"
        "    v.VirtualPad.open(kind=v.DS4)\n"
        "except v.VigemError as e:\n"
        "    print('refused:', e)\n"
        "print('ok')\n"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120, cwd=ROOT)
    assert out.returncode == 0 and "ok" in out.stdout, out.stderr[-2000:]
    assert "refused: The translator is for Windows" in out.stdout


# ------------------------------------------------------------------------------------------ in the app
@pytest.fixture
def app_tr(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    from dualsense_health.translator import vigem

    # The pad is a fake, so the ViGEmBus driver is a given here. Not asking the machine keeps the test the same on a
    # clean PC (GitHub's runners have no ViGEmBus) as on one that has it.
    monkeypatch.setattr(vigem, "driver_installed", lambda: True)
    from dualsense_health.monitor import settings
    from dualsense_health.translator.app import AppTranslator
    from dualsense_health.translator.hidhide import Cloak
    from tests.test_hidhide import ME, USB, FakeHidHide
    from tests.test_translator_traps import _qt_hub

    hub = _qt_hub()
    hid_state = FakeHidHide()
    pads, fail = [], {"kind": None}

    def factory(**kw):
        if fail["kind"] == kw.get("kind", "x360"):
            raise vigem.VigemError("No free slot for another virtual controller (four are already in use).")
        pads.append(FakePad(**kw))
        return pads[-1]

    settings.save(notice.KIND_SETTING, notice.XBOX)
    settings.save(notice.SETTING, False)
    tr = AppTranslator(hub, pad_factory=factory, cloak=Cloak(driver=hid_state, data=tmp_path, image=ME),
                       device_ids=lambda: [USB])
    notice.accept()
    yield types.SimpleNamespace(hub=hub, tr=tr, pads=pads, hid=hid_state, fail=fail, usb=USB)
    tr.shutdown()
    settings.save(notice.HIDE_SETTING, False)
    settings.save(notice.KIND_SETTING, notice.XBOX)  # the scratch folder is shared with the next test file


def _open(pads):
    return [p for p in pads if p.is_open]


def test_ps4_mode_needs_the_notice_first(app_tr, monkeypatch):
    monkeypatch.setattr(notice, "accepted", lambda cfg=None: False)
    app_tr.tr.set_kind(notice.PLAYSTATION)
    ok, why = app_tr.tr.set_enabled(True)
    assert not ok and "notice" in why and app_tr.pads == []


def test_ps4_mode_never_runs_on_the_simulator(app_tr):
    app_tr.hub.simulate = "healthy"
    app_tr.tr.set_kind(notice.PLAYSTATION)
    ok, _why = app_tr.tr.set_enabled(True)
    assert not ok and app_tr.pads == []


def test_resume_at_start_comes_back_in_ps4_mode(app_tr):
    from dualsense_health.monitor import settings

    settings.save(notice.KIND_SETTING, notice.PLAYSTATION)
    settings.save(notice.SETTING, True)
    app_tr.tr.resume()
    assert app_tr.tr.engine.running and app_tr.pads[-1].kind == "ds4"


def test_a_disconnect_in_the_app_lets_go_with_a_ps4_neutral_report(app_tr):
    app_tr.tr.set_kind(notice.PLAYSTATION)
    app_tr.tr.set_enabled(True)
    app_tr.tr.engine.feed(_state(pressed=("cross",), left_x=0))
    app_tr.hub.disconnected.emit("gone")
    assert app_tr.pads[-1].sent[-1] == ds4.neutral()


def test_flipping_fifty_times_while_on_leaves_one_pad_one_listener_and_our_light(app_tr):
    tr, hub = app_tr.tr, app_tr.hub
    hub.send(hub.output.with_(lightbar=(1, 2, 3)))
    tr.set_enabled(True)
    for i in range(50):
        tr.set_kind(notice.PLAYSTATION if i % 2 == 0 else notice.XBOX)
        if tr.engine.kind == "ds4":
            app_tr.pads[-1].on_light(200, 0, i)
            tr.engine.pump(now=1000.0 + i)
        assert len(_open(app_tr.pads)) == 1 and len(hub._listeners) == 1 and tr.engine.running
    assert hub.output.lightbar == (1, 2, 3)  # every PS4 stint gave the person's colour back
    assert notice.kind() == notice.XBOX


def test_if_the_other_kind_cant_be_plugged_in_it_ends_off_with_plain_words_and_nothing_left(app_tr):
    tr = app_tr.tr
    tr.set_enabled(True)
    app_tr.fail["kind"] = "ds4"
    ok, why = tr.set_kind(notice.PLAYSTATION)
    assert not ok and "No free slot" in why
    assert _open(app_tr.pads) == [] and not tr.engine.running and tr.status()[0] == "error"
    assert app_tr.hub._listeners == []
    app_tr.fail["kind"] = None
    ok, _ = tr.set_kind(notice.XBOX)  # back to Xbox: it recovers by itself
    assert ok and tr.engine.running and len(_open(app_tr.pads)) == 1


def test_an_unknown_kind_in_the_settings_file_means_xbox():
    for bad in ("ps3", "PS5", "", None, 4, "PLAYSTATION"):
        assert notice.kind({notice.KIND_SETTING: bad}) == notice.XBOX
    assert notice.kind({notice.KIND_SETTING: notice.PLAYSTATION}) == notice.PLAYSTATION


def test_hidhide_keeps_the_dualsense_hidden_across_a_switch_and_shows_it_after(app_tr):
    from dualsense_health.monitor import settings

    settings.save(notice.HIDE_SETTING, True)
    tr, h = app_tr.tr, app_tr.hid
    tr.set_kind(notice.PLAYSTATION)
    tr.set_enabled(True)
    assert h.black == [app_tr.usb] and tr.hide_status()[0] == "hidden"
    tr.set_kind(notice.XBOX)
    assert h.black == [app_tr.usb] and tr.hide_status()[0] == "hidden"
    tr.set_kind(notice.PLAYSTATION)
    tr.set_enabled(False)
    assert h.black == [] and h.active_ is False


def test_hidhide_never_hides_our_own_virtual_ps4_pad(monkeypatch):
    """The list HidHide hides is built from DualSense ids only: the virtual PS4 pad is what games must see."""
    import hid

    from dualsense_health.translator import hidhide

    devices = [{"product_id": 0x0CE6, "path": b"\\\\?\\HID#VID_054C&PID_0CE6&MI_03#7&1&0&0000#{x}"},
               {"product_id": 0x05C4, "path": b"\\\\?\\HID#VID_054C&PID_05C4&REV_0100#2&3&0&0000#{x}"}]
    monkeypatch.setattr(hid, "enumerate", lambda *a: devices)
    ids = hidhide.dualsense_ids()
    assert ids == ["HID\\VID_054C&PID_0CE6&MI_03\\7&1&0&0000"]


def test_closing_the_app_in_ps4_mode_unplugs_stops_rumble_gives_the_light_back_and_shows(app_tr):
    from dualsense_health.monitor import settings

    settings.save(notice.HIDE_SETTING, True)
    tr, hub = app_tr.tr, app_tr.hub
    hub.send(hub.output.with_(lightbar=(5, 5, 5)))
    tr.set_kind(notice.PLAYSTATION)
    tr.set_enabled(True)
    app_tr.pads[-1].on_rumble(255, 255)
    app_tr.pads[-1].on_light(255, 0, 0)
    tr.engine.pump(now=500.0)
    assert hub.output.rumble_left == 255 and hub.output.lightbar == (255, 0, 0)
    tr.shutdown()
    assert _open(app_tr.pads) == [] and hub.output.rumble_left == 0 and hub.output.rumble_right == 0
    assert hub.output.lightbar == (5, 5, 5) and app_tr.hid.black == []


# ------------------------------------------------------------------------------------------ our own virtual pad
class FakeCfgMgr:
    """cfgmgr32 over a scripted device tree: {instance id: parent id}."""

    def __init__(self, tree, locate=0):
        self.tree, self.locate, self.nodes = tree, locate, {}

    def _node(self, name):
        return self.nodes.setdefault(name, len(self.nodes) + 1)

    def _name(self, node):
        return next(k for k, v in self.nodes.items() if v == node)

    def CM_Locate_DevNodeW(self, dn, iid, _flags):  # noqa: N802 - the Windows names
        if self.locate:
            return self.locate
        dn._obj.value = self._node(iid.value)
        return 0

    def CM_Get_Parent(self, parent, dn, _flags):  # noqa: N802
        p = self.tree.get(self._name(dn.value))
        if p is None:
            return 0x0D  # CR_NO_SUCH_DEVNODE
        parent._obj.value = self._node(p)
        return 0

    def CM_Get_Device_IDW(self, node, buf, _size, _flags):  # noqa: N802
        buf.value = self._name(node.value)
        return 0


HID_VIRTUAL = "HID\\VID_054C&PID_05C4&REV_0100\\2&306DBBD&0&0000"
HID_REAL = "HID\\VID_054C&PID_0CE6&MI_03\\7&8031EF1&0&0000"
TREES = {
    "our virtual PS4 pad (seen 2026-12-14)": ({HID_VIRTUAL: "USB\\VID_054C&PID_05C4\\1&1A59",
                                               "USB\\VID_054C&PID_05C4\\1&1A59": "ROOT\\SYSTEM\\0002",
                                               "ROOT\\SYSTEM\\0002": "HTREE\\ROOT\\0"}, HID_VIRTUAL, True),
    "a DualSense on a USB port": ({HID_REAL: "USB\\VID_054C&PID_0CE6\\5&1", "USB\\VID_054C&PID_0CE6\\5&1":
                                   "USB\\ROOT_HUB30\\4&2", "USB\\ROOT_HUB30\\4&2": "PCI\\VEN_8086\\3",
                                   "PCI\\VEN_8086\\3": "ACPI\\PNP0A08\\0", "ACPI\\PNP0A08\\0": "HTREE\\ROOT\\0"},
                                  HID_REAL, False),
    "a DualSense on Bluetooth": ({HID_REAL: "BTHENUM\\{1124}_VID&0002054C\\8&1", "BTHENUM\\{1124}_VID&0002054C\\8&1":
                                  "BTH\\MS_BTHBRB\\7&2", "BTH\\MS_BTHBRB\\7&2": "USB\\VID_8087&PID_0033\\6&3",
                                  "USB\\VID_8087&PID_0033\\6&3": "USB\\ROOT_HUB30\\4&2"}, HID_REAL, False),
    "the top of the tree is not a ROOT bus": ({HID_REAL: "HTREE\\ROOT\\0"}, HID_REAL, False),
    "a ROOT bus deeper than we look": ({HID_REAL: "A\\1", "A\\1": "B\\2", "B\\2": "C\\3", "C\\3": "D\\4",
                                        "D\\4": "ROOT\\SYSTEM\\9"}, HID_REAL, False),
}


@pytest.mark.parametrize("case", list(TREES))
def test_is_virtual_reads_the_windows_device_tree(monkeypatch, case):
    from dualsense_health import device

    tree, iid, want = TREES[case]
    cm = FakeCfgMgr(tree)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(ctypes, "WinDLL", lambda name: cm, raising=False)
    path = "\\\\?\\" + iid.replace("\\", "#") + "#{4d1e55b2-f16f-11cf-88cb-001111000030}"
    assert device.is_virtual(path.encode()) is want


def test_is_virtual_is_false_when_windows_cant_say(monkeypatch):
    from dualsense_health import device

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(ctypes, "WinDLL", lambda name: FakeCfgMgr({}, locate=0x0D), raising=False)
    assert device.is_virtual(b"\\\\?\\HID#gone#1#{x}") is False

    def no_dll(name):
        raise OSError("no cfgmgr32")

    monkeypatch.setattr(ctypes, "WinDLL", no_dll, raising=False)
    assert device.is_virtual(b"\\\\?\\HID#x#1#{x}") is False


def test_a_dropped_dualsense_with_our_ps4_pad_still_plugged_in_says_looking_not_ps4(monkeypatch):
    """The case that started is_virtual: translator on in PS4 mode, the DualSense's battery dies. The hub must keep
    looking for the DualSense, not announce a PS4 controller."""
    pytest.importorskip("PySide6")
    from dualsense_health import device
    from dualsense_health.ui import hub as hub_mod

    monkeypatch.setattr(device.hid, "enumerate", lambda *a: [{"product_id": 0x05C4, "path": b"ours"}])
    monkeypatch.setattr(device, "is_virtual", lambda path: path == b"ours")
    monkeypatch.setattr(hub_mod, "other_pads", device.other_pads)
    said = []
    fake = types.SimpleNamespace(other_pad=None, _report_error=said.append)
    hub_mod.ControllerHub._say_other_pads(fake)
    assert fake.other_pad is None and said == []


# ------------------------------------------------------------------------------------------ the words people agree to
def test_the_notice_covers_both_modes_and_asks_everyone_again():
    assert notice.NOTICE_VERSION >= 4  # it changed for PS4 mode: everyone who agreed before reads it once more
    assert "Xbox or PS4 controller" in notice.LEAD and "light-bar" in notice.LEAD and len(notice.LEAD) <= 230
    assert notice.TITLE == "Controller translator"
    assert "Xbox or PS4" in dict((k, w) for k, _n, w, _u in notice.NEEDS)["vigembus"]
    assert "Xbox one" not in " ".join(t for _h, t in notice.POINTS)  # "the translated one": true in both modes
    assert "Xbox" not in notice.READY


def test_no_words_promise_a_ps3_or_ps5_controller():
    """ViGEmBus can't make either: nothing may say it does."""
    from dualsense_health import about
    from dualsense_health.ui.pages import xbox

    words = " ".join([notice.LEAD, notice.READY, notice.RUNNING_PS4, about.WELCOME_LEAD, xbox.PS4_SUB, xbox.PS4_TITLE,
                      *xbox.KIND_SUB.values(), *(t for _h, t in notice.POINTS)])
    assert "PS3" not in words and "PS5" not in words
