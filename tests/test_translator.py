"""Xbox translator (translator/, §85): the mapping, the engine's safety rules, the notice, and the app hookup with a
fake virtual pad. Real ViGEmBus is exercised by tools/xbox_translator_check.py on the owner's PC, never here."""

from __future__ import annotations

import sys
import threading
from dataclasses import replace

import pytest

from dualsense_health.protocol.constants import Hat
from dualsense_health.protocol.input_report import Buttons
from dualsense_health.translator import notice, xusb
from dualsense_health.translator.engine import STALE_S, Translator


@pytest.fixture(autouse=True)
def scratch(monkeypatch, tmp_path):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))


class State:
    """Just what the mapping reads from a ControllerState."""

    def __init__(self, lx=128, ly=128, rx=128, ry=128, l2=0, r2=0, **pressed):
        self.left_x, self.left_y, self.right_x, self.right_y, self.l2, self.r2 = lx, ly, rx, ry, l2, r2
        hat = pressed.pop("hat", Hat.RELEASED)
        self.buttons = replace(Buttons(), hat=hat, **pressed)


# ------------------------------------------------------------------------------------------ mapping
@pytest.mark.parametrize("name,bit", [("cross", xusb.A), ("circle", xusb.B), ("square", xusb.X),
                                      ("triangle", xusb.Y), ("l1", xusb.LEFT_SHOULDER), ("r1", xusb.RIGHT_SHOULDER),
                                      ("l3", xusb.LEFT_THUMB), ("r3", xusb.RIGHT_THUMB), ("options", xusb.START),
                                      ("create", xusb.BACK), ("touchpad", xusb.BACK), ("ps", xusb.GUIDE)])
def test_each_button_lands_where_an_xbox_game_expects_it(name, bit):
    assert xusb.from_state(State(**{name: True})).buttons == bit


def test_mute_and_nothing_pressed_send_nothing():
    assert xusb.from_state(State(mute=True)).buttons == 0
    assert xusb.from_state(State()) == xusb.XusbReport()


def test_dpad_all_eight_directions():
    up, down, left, right = xusb.DPAD_UP, xusb.DPAD_DOWN, xusb.DPAD_LEFT, xusb.DPAD_RIGHT
    want = {Hat.N: up, Hat.NE: up | right, Hat.E: right, Hat.SE: down | right, Hat.S: down,
            Hat.SW: down | left, Hat.W: left, Hat.NW: up | left, Hat.RELEASED: 0}
    for hat, bits in want.items():
        assert xusb.from_state(State(hat=hat)).buttons == bits


def test_sticks_centre_extremes_and_up_is_up():
    assert xusb.axis(128) == 0 and xusb.axis(0) == -32768 and xusb.axis(255) == 32767
    r = xusb.from_state(State(lx=0, ly=0, rx=255, ry=255))  # left stick up-left, right stick down-right
    assert (r.lx, r.ly) == (-32768, 32767) and (r.rx, r.ry) == (32767, -32767)
    assert all(-32768 <= xusb.axis(v, flip) <= 32767 for v in range(256) for flip in (False, True))
    assert [xusb.axis(v) for v in range(256)] == sorted(xusb.axis(v) for v in range(256))  # never jumps back


def test_triggers_are_analog_and_rumble_is_clamped():
    r = xusb.from_state(State(l2=37, r2=255))
    assert (r.left_trigger, r.right_trigger) == (37, 255)
    assert xusb.rumble(300, -5) == (255, 0)


# ------------------------------------------------------------------------------------------ engine
class FakePad:
    def __init__(self, on_rumble=None):
        self.on_rumble = on_rumble
        self.sent: list[xusb.XusbReport] = []
        self.is_open = True
        self._last = None

    def update(self, r):
        if r != self._last:
            self.sent.append(r)
            self._last = r
        return True

    def player(self):
        return 1

    def close(self):
        self.is_open = False


def _engine():
    pads, rumble = [], []

    def factory(on_rumble):
        pads.append(FakePad(on_rumble))
        return pads[-1]

    t = Translator(send_rumble=lambda a, b: rumble.append((a, b)), pad_factory=factory)
    return t, pads, rumble


def test_reports_reach_the_virtual_pad_only_when_something_changes():
    t, pads, _ = _engine()
    t.start()
    t.start()  # twice: still one pad
    for _ in range(100):
        t.feed(State(cross=True), 1.0)
    t.feed(State(), 1.01)
    assert len(pads) == 1 and pads[0].sent == [xusb.XusbReport(buttons=xusb.A), xusb.XusbReport()]
    assert t.reports == 101


def test_a_disconnect_lets_go_of_everything():
    """A stick held when the DualSense drops must not keep the game's character running."""
    t, pads, _ = _engine()
    t.start()
    t.feed(State(lx=0, cross=True), 10.0)
    t.neutral()
    assert pads[0].sent[-1] == xusb.XusbReport()


def test_no_reports_for_a_moment_also_lets_go():
    t, pads, _ = _engine()
    t.start()
    t.feed(State(r2=255), 10.0)
    assert not t.stale(10.0 + STALE_S / 2)
    assert t.stale(10.0 + STALE_S) and pads[0].sent[-1] == xusb.XusbReport()
    assert not t.stale(20.0)  # once is enough


def test_game_rumble_comes_back_and_stop_switches_it_off():
    t, pads, rumble = _engine()
    t.start()
    pads[0].on_rumble(200, 40)
    assert rumble == []  # the driver's thread only records it
    t.pump(5.0)
    assert rumble == [(200, 40)]
    t.feed(State(l2=255), 1.0)
    t.stop()
    t.stop()
    assert rumble[-1] == (0, 0) and not pads[0].is_open and pads[0].sent[-1] == xusb.XusbReport()
    assert not t.running


def test_feed_before_start_or_after_stop_does_nothing():
    t, pads, _ = _engine()
    t.feed(State(cross=True))
    t.start()
    t.stop()
    t.feed(State(cross=True))
    assert pads[0].sent == [xusb.XusbReport()]


# ------------------------------------------------------------------------------------------ notice
def test_the_notice_must_be_accepted_once():
    assert not notice.accepted()
    notice.accept()
    assert notice.accepted()
    assert not notice.accepted({notice.ACCEPTED: "x"})


def test_status_says_why_in_plain_words(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    assert notice.status()[0] == "unsupported"
    monkeypatch.setattr(sys, "platform", "win32")
    from dualsense_health.translator import vigem

    monkeypatch.setattr(vigem, "driver_installed", lambda: False)
    state, words = notice.status()
    assert state == "no_driver" and "doesn't install drivers" in words
    monkeypatch.setattr(vigem, "driver_installed", lambda: True)
    assert notice.status(running=True, player=2) == ("running", "On: games see an Xbox controller (player 2).")


def test_the_library_refuses_off_windows(monkeypatch):
    from dualsense_health.translator import vigem

    monkeypatch.setattr(vigem, "_lib", None)
    monkeypatch.setattr(sys, "platform", "darwin")
    with pytest.raises(vigem.VigemError, match="Windows"):
        vigem.library()


# ------------------------------------------------------------------------------------------ in the app
@pytest.fixture
def app_translator(monkeypatch):
    pytest.importorskip("PySide6")
    from dualsense_health.translator import vigem

    # The pad is a fake, so the ViGEmBus driver is a given here. Not asking the machine keeps the test the same on a
    # clean PC (GitHub's runners have no ViGEmBus) as on one that has it.
    monkeypatch.setattr(vigem, "driver_installed", lambda: True)
    from PySide6.QtCore import QObject, Signal
    from PySide6.QtWidgets import QApplication

    from dualsense_health.protocol.output_report import OutputState
    from dualsense_health.translator.app import AppTranslator

    app = QApplication.instance() or QApplication([])

    class Hub(QObject):
        connected = Signal(object)
        disconnected = Signal(str)

        def __init__(self):
            super().__init__()
            self._listeners, self.sent, self.output, self.ds, self.simulate = [], [], OutputState(), object(), None

        def add_listener(self, fn):
            self._listeners.append(fn)

        def remove_listener(self, fn):
            self._listeners = [f for f in self._listeners if f != fn]  # ==: a bound method is a new object each time

        def send(self, s):
            self.sent.append(s)
            self.output = s
            return True

    hub = Hub()
    pads = []
    tr = AppTranslator(hub, pad_factory=lambda on_rumble: pads.append(FakePad(on_rumble)) or pads[-1])
    yield app, hub, tr, pads
    tr.shutdown()


def test_switching_on_needs_the_notice_first(app_translator):
    _app, hub, tr, pads = app_translator
    ok, why = tr.set_enabled(True)
    assert not ok and "notice" in why and pads == []
    notice.accept()
    ok, _ = tr.set_enabled(True)
    assert ok and tr.engine.running and tr.engine.feed in hub._listeners


@pytest.mark.skipif(sys.platform != "win32", reason="the tracker hand-over (and its ViGEmBus check) is Windows-only; a Mac plugs the pad in locally")
def test_without_vigembus_switching_on_says_so_and_plugs_nothing_in(app_translator, monkeypatch):
    """A clean PC (and GitHub's runners): no ViGEmBus. The switch says so in plain words, nothing is plugged in, no
    tracker is asked, and the setting stays off."""
    from dualsense_health.monitor import settings
    from dualsense_health.translator import vigem

    _app, _hub, tr, pads = app_translator
    notice.accept()
    monkeypatch.setattr(vigem, "driver_installed", lambda: False)
    ok, why = tr.set_enabled(True)
    assert not ok and "ViGEmBus" in why and pads == [] and not tr.engine.running
    assert not settings.load().get(notice.SETTING)


def test_never_on_the_simulator(app_translator):
    _app, hub, tr, pads = app_translator
    notice.accept()
    hub.simulate = "offset"
    assert tr.set_enabled(True)[0] is False and pads == []


def test_rumble_from_the_driver_thread_reaches_the_dualsense_on_the_window_thread(app_translator):
    app, hub, tr, pads = app_translator
    notice.accept()
    tr.set_enabled(True)
    main = threading.get_ident()
    sent_from = []
    real_send = hub.send
    hub.send = lambda s: sent_from.append(threading.get_ident()) or real_send(s)
    th = threading.Thread(target=lambda: pads[0].on_rumble(180, 60))
    th.start()
    th.join()
    import time

    end = time.monotonic() + 2
    while time.monotonic() < end and not sent_from:
        app.processEvents()
        time.sleep(0.005)
    assert (hub.output.rumble_left, hub.output.rumble_right) == (180, 60)
    assert set(sent_from) == {main}  # never sent from the driver's thread


def test_switching_off_unplugs_and_is_remembered(app_translator):
    from dualsense_health.monitor import settings

    _app, hub, tr, pads = app_translator
    notice.accept()
    tr.set_enabled(True)
    assert settings.load()[notice.SETTING] is True
    tr.set_enabled(False)
    assert not pads[0].is_open and tr.engine.feed not in hub._listeners
    assert settings.load()[notice.SETTING] is False


def test_resume_at_start_only_if_left_on_and_agreed(app_translator):
    from dualsense_health.monitor import settings

    _app, _hub, tr, pads = app_translator
    settings.save(notice.SETTING, True)
    tr.resume()
    assert pads == []  # on, but never agreed to
    notice.accept()
    tr.resume()
    assert len(pads) == 1


def test_a_disconnect_in_the_app_neutralises_the_pad(app_translator):
    _app, hub, tr, pads = app_translator
    notice.accept()
    tr.set_enabled(True)
    tr.engine.feed(State(lx=0), 1.0)
    hub.disconnected.emit("unplugged")
    assert pads[0].sent[-1] == xusb.XusbReport()


# ------------------------------------------------------------------------------------------ plugging in
class FakeLib:
    """The client library's calls, scripted: target_add answers from `adds` in turn."""

    def __init__(self, adds):
        self.adds = list(adds)
        self.calls = []

    def __getattr__(self, name):
        def call(*args):
            self.calls.append(name)
            if name == "vigem_target_add":
                return self.adds.pop(0)
            if name in ("vigem_alloc", "vigem_target_x360_alloc"):
                return 1234
            if name == "vigem_connect":
                return 0x20000000
            return 0x20000000

        return call


def _open_with(monkeypatch, adds):
    from dualsense_health.translator import vigem

    lib = FakeLib(adds)
    monkeypatch.setattr(vigem, "library", lambda: lib)
    monkeypatch.setattr(vigem, "driver_installed", lambda: True)
    monkeypatch.setattr(vigem, "PLUG_RETRY_S", 0)
    return vigem, lib


def test_a_slow_first_plug_is_retried(monkeypatch):
    """Seen on the owner's PC: the very first plug answered 0xE0000007, the next ones worked."""
    vigem, lib = _open_with(monkeypatch, [vigem_not_plugged(), 0x20000000])
    pad = vigem.VirtualPad.open()
    assert pad.is_open and lib.calls.count("vigem_target_add") == 2
    assert lib.calls.count("vigem_target_free") == 1  # the failed target is freed, not leaked
    pad.close()


def test_gives_up_after_three_tries_with_plain_words(monkeypatch):
    vigem, lib = _open_with(monkeypatch, [vigem_not_plugged()] * 3)
    with pytest.raises(vigem.VigemError, match="didn't finish setting up"):
        vigem.VirtualPad.open()
    assert lib.calls.count("vigem_target_add") == 3 and lib.calls[-1] == "vigem_free"


def test_other_errors_are_not_retried(monkeypatch):
    vigem, lib = _open_with(monkeypatch, [0xE0000002])
    with pytest.raises(vigem.VigemError, match="No free slot"):
        vigem.VirtualPad.open()
    assert lib.calls.count("vigem_target_add") == 1


def vigem_not_plugged():
    from dualsense_health.translator import vigem

    return vigem.NOT_PLUGGED_IN
