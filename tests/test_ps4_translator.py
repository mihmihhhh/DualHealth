"""The PS4 translator (§98): DualSense → a virtual DualShock 4, for games that know the PS4 controller but not the
DualSense. The mapping is checked byte by byte against ViGEm's DS4_REPORT_EX layout; the engine, the app's Xbox/PS4
switch, the light bar and the "that's our own virtual pad" filter with fakes. The real driver round trip (a game's
view through Windows' HID layer) is tools/ps4_translator_check.py, run on the owner's PC 2026-12-14: all pass."""

from __future__ import annotations

import sys
import threading
import types

import pytest

from dualsense_health.protocol.constants import ChargingState, Hat, Transport
from dualsense_health.protocol.input_report import Buttons, ControllerState, TouchPoint, TriggerFeedback
from dualsense_health.translator import ds4, notice
from dualsense_health.translator.engine import RUMBLE_HZ, Translator


def _state(transport=Transport.USB, touch=None, battery=7, pressed=(), **kw):
    axes = {k: kw.pop(k) for k in ("l2", "r2", "left_x", "left_y", "right_x", "right_y", "gyro_raw", "accel_raw",
                                   "sensor_timestamp") if k in kw}
    base = dict(
        transport=transport, left_x=128, left_y=128, right_x=128, right_y=128, l2=0, r2=0, seq=0,
        buttons=Buttons(**kw, **dict.fromkeys(pressed, True)), gyro_raw=(0, 0, 0), accel_raw=(0, 8192, 0),
        sensor_timestamp=0,
        touch=touch or (TouchPoint(False, 0, 0, 0), TouchPoint(False, 1, 0, 0)), battery_level=battery,
        charging=ChargingState.DISCHARGING, headphones=False, mic_plugged=False, mic_muted=False,
        right_trigger_fb=TriggerFeedback(9, 0, 0), left_trigger_fb=TriggerFeedback(9, 0, 0), raw=b"",
    )  # fmt: skip
    base.update(axes)
    return ControllerState(**base)


# ------------------------------------------------------------------------------------------------ the mapping
def test_a_resting_controller_is_the_drivers_own_neutral_report():
    r = ds4.from_state(_state())
    u = ds4.unpack(r)
    assert len(r) == ds4.SIZE == 63
    assert (u["lx"], u["ly"], u["rx"], u["ry"]) == (128, 128, 128, 128)
    assert u["dpad"] == 8 and u["low"] == 0 and u["high"] == 0 and u["special"] == 0
    assert u["touch"] == (None, None)
    n = ds4.neutral()
    assert n[0:4] == b"\x80\x80\x80\x80" and n[4] == 8 and n[34] & 0x80 and n[38] & 0x80


@pytest.mark.parametrize(("name", "byte", "bit"), [
    ("square", 4, 0x10), ("cross", 4, 0x20), ("circle", 4, 0x40), ("triangle", 4, 0x80),
    ("l1", 5, 0x01), ("r1", 5, 0x02), ("l2", 5, 0x04), ("r2", 5, 0x08), ("create", 5, 0x10), ("options", 5, 0x20),
    ("l3", 5, 0x40), ("r3", 5, 0x80), ("ps", 6, 0x01), ("touchpad", 6, 0x02),
])
def test_every_button_lands_on_its_own_ds4_bit_and_nothing_else(name, byte, bit):
    rest = ds4.from_state(_state())
    r = ds4.from_state(_state(pressed=(name,)))  # the button (L2 / R2: the click, not the depth)
    assert r[byte] == rest[byte] | bit
    assert [i for i in range(ds4.SIZE) if r[i] != rest[i]] == [byte]


def test_mute_and_the_edge_paddles_send_nothing():
    rest = ds4.from_state(_state())
    assert ds4.from_state(_state(mute=True, fn1=True, fn2=True, paddle_left=True, paddle_right=True)) == rest


@pytest.mark.parametrize("hat", list(Hat))
def test_the_dpad_codes_pass_straight_through(hat):
    assert ds4.from_state(_state(hat=hat))[4] & 0x0F == int(hat)


def test_sticks_keep_their_direction_and_triggers_their_depth():
    u = ds4.unpack(ds4.from_state(_state(left_x=0, left_y=255, right_x=255, right_y=3, l2=200, r2=77)))
    assert (u["lx"], u["ly"], u["rx"], u["ry"], u["l2"], u["r2"]) == (0, 255, 255, 3, 200, 77)  # no Y flip on PS4


def test_motion_passes_through_and_stays_inside_16_bits():
    u = ds4.unpack(ds4.from_state(_state(gyro_raw=(123, -456, 789), accel_raw=(-1000, 8192, 32000))))
    assert u["gyro"] == (123, -456, 789) and u["accel"] == (-1000, 8192, 32000)
    u = ds4.unpack(ds4.from_state(_state(gyro_raw=(40000, -40000, 0))))
    assert u["gyro"][:2] == (32767, -32768)


def test_two_fingers_are_scaled_to_the_ds4_touchpad():
    t = (TouchPoint(True, 5, 100, 1000), TouchPoint(True, 6, 1919, 1079))
    r = ds4.from_state(_state(touch=t))
    u = ds4.unpack(r)
    assert u["touch"] == ((100, 1000 * 943 // 1080), (1919, 942))
    assert r[34] == 5 and r[38] == 6  # the finger ids, "touching" (bit 7 clear)
    assert ds4.unpack(ds4.from_state(_state(touch=(TouchPoint(False, 5, 9, 9), t[1]))))["touch"][0] is None


def test_the_counters_move_so_games_see_new_reports():
    a, b = ds4.from_state(_state(), counter=1), ds4.from_state(_state(), counter=2)
    assert a[6] >> 2 == 1 and b[6] >> 2 == 2 and a[33] == 1 and b[33] == 2
    assert ds4.from_state(_state(ps=True), counter=63)[6] == 0x01 | (63 << 2)


def test_battery_says_cable_only_on_usb():
    assert ds4.from_state(_state(battery=7))[29] == 7 | 0x10
    assert ds4.from_state(_state(transport=Transport.BLUETOOTH, battery=7))[29] == 7
    assert ds4.from_state(_state(battery=99))[29] & 0x0F == 10


def test_the_timestamp_is_converted_to_ds4_units():
    r = ds4.from_state(_state(sensor_timestamp=16 * 1000))
    assert int.from_bytes(r[9:11], "little") == 1000


def test_what_a_game_sends_back_is_clamped():
    assert ds4.rumble(300, -5) == (255, 0)
    assert ds4.light(256, 10, -1) == (255, 10, 0)


# ------------------------------------------------------------------------------------------------ the engine
class FakePad:
    def __init__(self, on_rumble=None, kind="x360", on_light=None):
        self.on_rumble, self.kind, self.on_light = on_rumble, kind, on_light
        self.sent, self.is_open = [], True
        self._lock = threading.Lock()

    def update(self, r):
        with self._lock:
            if not self.is_open:
                return False
            self.sent.append(r)
            return True

    def player(self):
        return 1 if self.kind == "x360" else None

    def close(self):
        self.is_open = False


def _engine(kind="ds4"):
    pads, rumbles, lights = [], [], []

    def factory(**kw):
        pads.append(FakePad(**kw))
        return pads[-1]

    eng = Translator(send_rumble=lambda a, b: rumbles.append((a, b)), pad_factory=factory, kind=kind,
                     send_light=lights.append)
    eng.start()
    return eng, pads, rumbles, lights


def test_the_engine_plugs_a_ps4_pad_and_sends_ps4_reports():
    eng, pads, _r, _l = _engine()
    assert pads[0].kind == "ds4" and pads[0].on_light is not None
    eng.feed(_state(cross=True), t=0.0)
    sent = pads[0].sent[-1]
    assert isinstance(sent, bytes) and sent[4] & ds4.CROSS
    eng.feed(_state(cross=True), t=0.01)
    assert pads[0].sent[-1][33] == 2  # the counter moves on every report
    eng.stop()


def test_a_dropped_controller_lets_go_with_a_ps4_neutral_report():
    eng, pads, _r, _l = _engine()
    eng.feed(_state(cross=True, left_x=0), t=0.0)
    assert eng.stale(now=1.0) is True
    assert pads[0].sent[-1] == ds4.neutral()
    eng.stop()


def test_the_games_light_bar_reaches_the_dualsense_rate_limited_and_is_given_back():
    eng, pads, _r, lights = _engine()
    pads[0].on_light(255, 0, 0)
    eng.pump(now=10.0)
    pads[0].on_light(0, 255, 0)
    eng.pump(now=10.0 + 0.2 / RUMBLE_HZ)  # too soon: waits
    assert lights == [(255, 0, 0)]
    eng.pump(now=10.0 + 2.0 / RUMBLE_HZ)
    assert lights == [(255, 0, 0), (0, 255, 0)]
    pads[0].on_light(0, 255, 0)  # the same colour again: nothing sent
    eng.pump(now=20.0)
    assert len(lights) == 2
    eng.stop()
    assert lights[-1] is None and pads[0].sent[-1] == ds4.neutral()  # our colour back, the game let go


def test_the_xbox_engine_is_unchanged_and_never_touches_the_light():
    eng, pads, _r, lights = _engine(kind="x360")
    assert pads[0].kind == "x360" and pads[0].on_light is None
    eng.feed(_state(cross=True), t=0.0)
    assert not isinstance(pads[0].sent[-1], bytes)
    eng.stop()
    assert lights == []


# ------------------------------------------------------------------------------------------------ in the app
@pytest.fixture
def app_tr(monkeypatch):
    pytest.importorskip("PySide6")
    from dualsense_health.translator import vigem

    # The pad is a fake, so the ViGEmBus driver is a given here. Not asking the machine keeps the test the same on a
    # clean PC (GitHub's runners have no ViGEmBus) as on one that has it.
    monkeypatch.setattr(vigem, "driver_installed", lambda: True)
    from dualsense_health.translator.app import LIGHT_BACK, AppTranslator
    from tests.test_translator_traps import _qt_hub

    hub = _qt_hub()
    pads = []

    def factory(**kw):
        pads.append(FakePad(**kw))
        return pads[-1]

    from dualsense_health.monitor import settings

    settings.save(notice.KIND_SETTING, notice.XBOX)  # the scratch data folder is shared by the session's tests
    tr = AppTranslator(hub, pad_factory=factory, cloak=types.SimpleNamespace(recover=lambda: None, hidden=[],
                                                                           show=lambda: None, hide=lambda ids: False),
                       device_ids=lambda: [])
    notice.accept()
    yield hub, tr, pads, LIGHT_BACK
    tr.shutdown()
    settings.save(notice.KIND_SETTING, notice.XBOX)  # the scratch folder is shared: the next test file starts on Xbox


def test_xbox_is_the_default_and_ps4_is_a_saved_choice(app_tr, monkeypatch):
    from dualsense_health.monitor import settings
    from dualsense_health.translator import vigem

    monkeypatch.setattr(sys, "platform", "win32")  # off Windows status() says unsupported
    monkeypatch.setattr(vigem, "driver_installed", lambda: True)
    _hub, tr, pads, _b = app_tr
    assert notice.kind({}) == notice.XBOX and settings.DEFAULTS[notice.KIND_SETTING] == notice.XBOX
    tr.set_kind(notice.PLAYSTATION)
    assert notice.kind() == notice.PLAYSTATION
    ok, words = tr.set_enabled(True)
    assert ok and pads[-1].kind == "ds4" and tr.status() == ("running", notice.RUNNING_PS4)
    assert "PS4" in words


def test_switching_while_on_swaps_the_virtual_pad(app_tr):
    hub, tr, pads, _b = app_tr
    tr.set_enabled(True)
    xbox = pads[-1]
    assert xbox.kind == "x360" and len(hub._listeners) == 1
    tr.set_kind(notice.PLAYSTATION)
    assert not xbox.is_open and pads[-1].kind == "ds4" and pads[-1].is_open and tr.engine.running
    assert len(hub._listeners) == 1  # listening once, not twice
    tr.set_kind(notice.XBOX)
    assert pads[-1].kind == "x360" and pads[-1].is_open and sum(p.is_open for p in pads) == 1


def test_an_unknown_choice_changes_nothing(app_tr):
    _hub, tr, _pads, _b = app_tr
    assert tr.set_kind("ps3") == (False, "Unknown controller.")
    assert notice.kind() == notice.XBOX


def test_the_light_bar_follows_the_game_and_comes_back_after(app_tr):
    hub, tr, pads, back = app_tr
    hub.send(hub.output.with_(lightbar=(10, 20, 30)))  # the person's own colour from the lights test
    tr.set_kind(notice.PLAYSTATION)
    tr.set_enabled(True)
    pads[-1].on_light(255, 0, 0)
    tr.engine.pump(now=100.0)
    assert hub.output.lightbar == (255, 0, 0)
    tr.set_enabled(False)
    assert hub.output.lightbar == (10, 20, 30)
    hub.output = hub.output.with_(lightbar=None)  # nothing of ours set this time
    tr.set_enabled(True)
    pads[-1].on_light(0, 255, 0)
    tr.engine.pump(now=200.0)
    pads[-1].on_light(0, 0, 9)  # the game changes colour: its first colour must not be taken for ours
    tr.engine.pump(now=300.0)
    assert hub.output.lightbar == (0, 0, 9)
    tr.set_enabled(False)
    assert hub.output.lightbar == back  # the usual blue, not the game's green


# ------------------------------------------------------------------------------------------------ our own virtual pad
def test_a_virtual_ps4_pad_is_not_reported_as_a_controller_in_someones_hands(monkeypatch):
    from dualsense_health import device

    pads = [{"product_id": 0x05C4, "path": b"virtual"}, {"product_id": 0x0268, "path": b"real-ps3"}]
    monkeypatch.setattr(device.hid, "enumerate", lambda *a: pads)
    monkeypatch.setattr(device, "is_virtual", lambda path: path == b"virtual")
    assert device.other_pads() == [("PS3", "DualShock 3")]
    monkeypatch.setattr(device, "is_virtual", lambda path: False)
    assert ("PS4", "DualShock 4") in device.other_pads()


def test_is_virtual_is_false_off_windows_or_for_nonsense(monkeypatch):
    import sys

    from dualsense_health import device

    assert device.is_virtual(b"\\\\?\\HID#nothing#1#{x}") is False
    monkeypatch.setattr(sys, "platform", "darwin")
    assert device.is_virtual(b"anything") is False
