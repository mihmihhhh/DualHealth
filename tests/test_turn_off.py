"""Turn off controller (owner's brother, 2026-12-15: "sometimes he needs to reconnect to the PC, his
MacBook or his PS5").

Over Bluetooth the host drops the link and the DualSense switches itself off (bluetooth_off.py); over USB it can't be.
The app and the background tracker then leave it alone until PS is pressed (monitor/turnoff.py). Nothing here touches
a real radio: the operating systems are mocks, the pad is a stub."""

from __future__ import annotations

import time
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from dualsense_health import bluetooth_off as bo
from dualsense_health.monitor import turnoff

MAC = "a0:ab:51:12:34:56"


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    return tmp_path


# ---------------------------------------------------------------------------------------------- macOS (mocked)
class FakeMac:
    def __init__(self, dev):
        self.dev, self.asked = dev, []

    def device(self, address):
        self.asked.append(address)
        return self.dev


def fake_dev(connected=True, code=0):
    dev = MagicMock()
    dev.isConnected.return_value = connected
    dev.closeConnection.return_value = code
    return dev


def test_mac_finds_the_device_by_its_address_and_closes_the_link():
    dev = fake_dev()
    api = FakeMac(dev)
    r = bo.disconnect(MAC, platform="darwin", mac_api=api)
    assert r.outcome is bo.Outcome.DONE and r.ok
    assert api.asked == ["A0:AB:51:12:34:56"]  # normalised; the real api turns it into IOBluetooth's dashes
    dev.closeConnection.assert_called_once_with()


def test_mac_dry_run_finds_it_and_stops_short_of_the_close_call():
    dev = fake_dev()
    r = bo.disconnect(MAC, dry_run=True, platform="darwin", mac_api=FakeMac(dev))
    assert r.outcome is bo.Outcome.DRY_RUN and r.ok
    dev.isConnected.assert_called_once_with()
    dev.closeConnection.assert_not_called()


def test_mac_not_known_or_not_connected_is_not_found():
    assert bo.disconnect(MAC, platform="darwin", mac_api=FakeMac(None)).outcome is bo.Outcome.NOT_FOUND
    dev = fake_dev(connected=False)
    assert bo.disconnect(MAC, platform="darwin", mac_api=FakeMac(dev)).outcome is bo.Outcome.NOT_FOUND
    dev.closeConnection.assert_not_called()


def test_mac_a_refusal_is_failed_and_an_exception_never_escapes():
    r = bo.disconnect(MAC, platform="darwin", mac_api=FakeMac(fake_dev(code=0xE00002C5)))
    assert r.outcome is bo.Outcome.FAILED and "0xe00002c5" in r.detail

    class Boom:
        def device(self, _a):
            raise RuntimeError("bluetoothd went away")

    r = bo.disconnect(MAC, platform="darwin", mac_api=Boom())
    assert r.outcome is bo.Outcome.FAILED and "bluetoothd" in r.detail


def test_mac_a_call_that_never_returns_times_out_instead_of_hanging_the_app():
    """IOBluetooth waits for ever when Bluetooth was not allowed for the app: the app stops waiting."""
    import threading

    stuck = threading.Event()

    class Hangs:
        def device(self, _a):
            stuck.wait(5)

    t0 = time.monotonic()
    r = bo.disconnect(MAC, platform="darwin", mac_api=Hangs(), timeout=0.2)
    stuck.set()
    assert r.outcome is bo.Outcome.TIMEOUT and time.monotonic() - t0 < 2


def test_a_bad_address_and_an_unsupported_system():
    assert bo.disconnect("not a mac", platform="darwin", mac_api=FakeMac(fake_dev())).outcome is bo.Outcome.NOT_FOUND
    assert bo.disconnect(MAC, platform="linux").outcome is bo.Outcome.UNSUPPORTED
    assert bo.normalise("A0-AB-51-12-34-56") == bo.normalise("a0ab51123456") == "A0:AB:51:12:34:56"


# -------------------------------------------------------------------------------------------- Windows (mocked)
class FakeWin:
    def __init__(self, radios=(11,), errors=None):
        self._radios, self.errors = list(radios), errors or {}
        self.sent: list[tuple[int, int]] = []
        self.closed: list[int] = []

    def radios(self):
        return list(self._radios)

    def disconnect(self, radio, address):
        self.sent.append((radio, address))
        return self.errors.get(radio, 0)

    def close(self, radio):
        self.closed.append(radio)


def test_windows_sends_the_address_to_the_radio_and_closes_every_handle():
    api = FakeWin(radios=(11, 12))
    r = bo.disconnect(MAC, platform="win32", win_api=api)
    assert r.outcome is bo.Outcome.DONE
    assert api.sent == [(11, 0xA0AB51123456)]  # the first radio that knows it is enough
    assert sorted(api.closed) == [11, 12]


def test_windows_tries_the_next_radio_and_reports_the_error_codes():
    api = FakeWin(radios=(11, 12), errors={11: 1167})  # ERROR_DEVICE_NOT_CONNECTED on the first
    assert bo.disconnect(MAC, platform="win32", win_api=api).outcome is bo.Outcome.DONE
    assert [s[0] for s in api.sent] == [11, 12]
    api = FakeWin(radios=(11,), errors={11: 5})
    r = bo.disconnect(MAC, platform="win32", win_api=api)
    assert r.outcome is bo.Outcome.FAILED and "5" in r.detail and api.closed == [11]


def test_windows_no_radio_and_dry_run():
    assert bo.disconnect(MAC, platform="win32", win_api=FakeWin(radios=())).outcome is bo.Outcome.NOT_FOUND
    api = FakeWin()
    r = bo.disconnect(MAC, dry_run=True, platform="win32", win_api=api)
    assert r.outcome is bo.Outcome.DRY_RUN and api.sent == [] and api.closed == [11]


def test_windows_constants_are_the_documented_ones():
    # CTL_CODE(FILE_DEVICE_BLUETOOTH 0x41, 3, METHOD_BUFFERED, FILE_ANY_ACCESS)
    assert bo.IOCTL_BTH_DISCONNECT_DEVICE == (0x41 << 16) | (3 << 2) == 0x41000C
    assert bo.bth_addr("A0:AB:51:12:34:56") == 0xA0AB51123456


def test_the_windows_api_is_never_built_off_windows(monkeypatch):
    """Nothing in the module touches ctypes.WinDLL unless the platform says win32."""
    built = []
    monkeypatch.setattr(bo, "_WinApi", lambda: built.append(1))
    assert bo.disconnect(MAC, platform="linux").outcome is bo.Outcome.UNSUPPORTED
    assert bo.disconnect(MAC, platform="darwin", mac_api=FakeMac(None)).outcome is bo.Outcome.NOT_FOUND
    assert built == []


# ------------------------------------------------------------------------------------------------- the hold-off
def test_no_stamp_never_blocks(data):
    h = turnoff.Holdoff()
    assert not h.blocks(True) and not h.blocks(False)


def test_still_listed_just_after_a_turn_off_is_not_reopened(data):
    turnoff.mark(MAC)
    h = turnoff.Holdoff()
    assert h.blocks(True)  # the link is still going down: hands off
    assert h.blocks(True, now=time.time() + turnoff.HOLD_S - 1)
    assert not h.blocks(True, now=time.time() + turnoff.HOLD_S + 1)  # never for good


def test_gone_once_means_the_next_connection_is_PS_and_goes_straight_through(data):
    turnoff.mark(MAC)
    h = turnoff.Holdoff()
    assert not h.blocks(False)  # seen gone
    assert not h.blocks(True)  # the person pressed PS two seconds later: connect at once


def test_a_second_turn_off_blocks_again_and_a_stale_stamp_expires(data):
    h = turnoff.Holdoff()
    turnoff.mark(MAC, now=time.time() - 30)
    assert not h.blocks(False)
    turnoff.mark(MAC)  # turned off again later
    assert h.blocks(True)
    turnoff.mark(MAC, now=time.time() - turnoff.MAX_AGE_S - 1)
    assert turnoff.last() is None and not h.blocks(True)
    turnoff.clear()
    turnoff.clear()  # harmless twice


# -------------------------------------------------------------------------------------------------- the tracker
def make_tracker(monkeypatch):
    from dualsense_health.monitor import tracker as tr_mod

    pad = {"product_id": 0x0CE6, "usage": 5, "path": b"p", "bus_type": 2, "serial_number": MAC.replace(":", "-")}
    opened = []

    class FakeHid:
        def open_path(self, path):
            opened.append(path)

        def get_feature_report(self, *_a):
            return bytes([9]) + bytes.fromhex("56341251aba0") + bytes(10)

        def close(self):
            pass

    listed = [pad]
    monkeypatch.setattr(tr_mod.hid, "enumerate", lambda _v: list(listed))
    monkeypatch.setattr(tr_mod.hid, "device", lambda: FakeHid())
    monkeypatch.setattr(tr_mod, "share_with_games", lambda: None)
    t = tr_mod.Tracker(store=MagicMock(), translation=MagicMock())
    return t, listed, opened


def test_the_tracker_does_not_reconnect_while_the_link_goes_down_then_follows_PS(data, monkeypatch):
    t, listed, opened = make_tracker(monkeypatch)
    turnoff.mark(MAC)  # the app turned the controller off
    assert t._open() is False and opened == []  # still listed, the link is going down: not opened
    pads = list(listed)
    listed.clear()
    assert t._open() is False  # gone: nothing to open (and it is noted as gone)
    listed.extend(pads)  # PS pressed: the DualSense reconnects
    assert t._open() is True and opened == [b"p"]


def test_the_tracker_is_unaffected_without_a_stamp(data, monkeypatch):
    t, _listed, opened = make_tracker(monkeypatch)
    assert t._open() is True and opened == [b"p"]


# ------------------------------------------------------------------------------------------------------ the hub
@pytest.fixture
def qapp(data, monkeypatch):
    from PySide6.QtWidgets import QApplication

    from dualsense_health.ui import theme

    a = QApplication.instance() or QApplication([])
    theme.apply(a, "dark")
    return a


def make_hub(transport_name="BLUETOOTH", connected=True):
    from dualsense_health.protocol.constants import Transport
    from dualsense_health.ui import hub as hub_mod

    h = hub_mod.ControllerHub()
    if connected:
        h.info = hub_mod.ControllerInfo("DualSense", Transport[transport_name], MAC.upper(), MagicMock(), None)
        h.ds = MagicMock()
        h.reader = MagicMock()
    return h


def wait_for(app, box, ms=10000):  # returns as soon as the answer is there; the long limit is for a loaded machine
    from PySide6.QtTest import QTest

    end = time.monotonic() + ms / 1000
    while not box and time.monotonic() < end:
        QTest.qWait(10)
    return box


def test_hub_turn_off_over_bluetooth_drops_the_link_marks_it_and_lets_go(qapp, monkeypatch):
    h = make_hub()
    gone = []
    h.disconnected.connect(gone.append)
    calls = []
    monkeypatch.setattr(bo, "disconnect", lambda mac, dry_run=False: calls.append((mac, dry_run))
                        or bo.Result(bo.Outcome.DONE))
    got = []
    h.turn_off(got.append)
    assert wait_for(qapp, got)[0].outcome is bo.Outcome.DONE
    assert calls == [(MAC.upper(), False)]
    assert h.info is None and h.ds is None and gone == ["Controller turned off"]
    assert turnoff.last() is not None  # the tracker and the app both hold off until PS


def test_hub_does_not_reconnect_by_itself_after_a_turn_off(qapp, monkeypatch):
    from dualsense_health.ui import hub as hub_mod

    h = make_hub()
    monkeypatch.setattr(bo, "disconnect", lambda mac, dry_run=False: bo.Result(bo.Outcome.DONE))
    got = []
    h.turn_off(got.append)
    wait_for(qapp, got)
    listed = [True]
    opened = []
    monkeypatch.setattr(hub_mod, "discover", lambda: list(listed))

    def open_first(cls):
        opened.append(1)
        raise hub_mod.DeviceError("stop here")

    monkeypatch.setattr(hub_mod.DualSense, "open_first", classmethod(open_first))
    h._try_connect()
    assert opened == []  # still listed a moment after the drop: left alone
    listed.clear()
    h._try_connect()  # gone
    listed.append(True)  # PS pressed
    h._try_connect()
    assert opened == [1]  # it connects at once, nothing blocks it


def test_hub_turn_off_over_usb_touches_nothing_and_says_so(qapp, monkeypatch):
    h = make_hub("USB")
    monkeypatch.setattr(bo, "disconnect", lambda *a, **k: pytest.fail("a cable cannot be turned off"))
    got = []
    h.turn_off(got.append)
    assert got[0].outcome is bo.Outcome.USB
    assert h.ds is not None and turnoff.last() is None  # still connected, nothing marked


def test_hub_turn_off_with_no_controller(qapp):
    h = make_hub(connected=False)
    got = []
    h.turn_off(got.append)
    assert got[0].outcome is bo.Outcome.NO_CONTROLLER


def test_hub_a_failed_turn_off_leaves_it_connected_and_clears_the_hold(qapp, monkeypatch):
    h = make_hub()
    monkeypatch.setattr(bo, "disconnect", lambda mac, dry_run=False: bo.Result(bo.Outcome.TIMEOUT))
    got = []
    h.turn_off(got.append)
    assert wait_for(qapp, got)[0].outcome is bo.Outcome.TIMEOUT
    assert h.ds is not None and h.info is not None
    assert turnoff.last() is None  # nobody is kept away from a controller that is still on


def test_hub_dry_run_reaches_the_close_call_without_marking_or_dropping(qapp, monkeypatch):
    h = make_hub()
    seen = []
    monkeypatch.setattr(bo, "disconnect",
                        lambda mac, dry_run=False: seen.append(dry_run) or bo.Result(bo.Outcome.DRY_RUN))
    got = []
    h.turn_off(got.append, dry_run=True)
    assert wait_for(qapp, got)[0].outcome is bo.Outcome.DRY_RUN
    assert seen == [True] and h.ds is not None and turnoff.last() is None


# ------------------------------------------------------------------------------------- Settings ▸ Your controller
class FakeHub:
    """What Settings needs of the hub: info/ds, the two signals, and turn_off (recorded)."""

    def __init__(self, transport=None):
        from PySide6.QtCore import QObject, Signal

        class Sig(QObject):
            connected = Signal(object)
            disconnected = Signal(object)

        self._s = Sig()
        self.connected, self.disconnected = self._s.connected, self._s.disconnected
        self.ds = None
        self.info = None
        self.asked = []
        self.result = bo.Result(bo.Outcome.DONE)
        if transport is not None:
            self.info = SimpleNamespace(transport=transport, mac=MAC.upper(), model="DualSense")

    def turn_off(self, done, dry_run=False):
        self.asked.append(dry_run)
        done(self.result)


def make_page(qapp, hub, theme="dark"):
    from dualsense_health.ui import theme as th
    from dualsense_health.ui.pages.settings_page import SettingsPage

    th.apply(qapp, theme)
    page = SettingsPage(hub, lambda *_: None, lambda *_: None)
    page.resize(1100, 800)
    page.show()
    return page


def test_settings_has_the_button_and_the_other_device_note(qapp):
    from dualsense_health.protocol.constants import Transport

    page = make_page(qapp, FakeHub(Transport.BLUETOOTH))
    assert page.turn_off_btn.text() == "Turn off controller" and page.turn_off_btn.isEnabled()
    note = page.switch_note.text()
    assert "last device" in note and "light flashes" in note
    assert "Create (the small button left of the touchpad) and PS" in note
    page.close()


def test_the_button_is_off_with_no_controller(qapp):
    page = make_page(qapp, FakeHub())
    assert not page.turn_off_btn.isEnabled()
    page.close()


def test_confirm_dialog_then_turn_off(qapp, monkeypatch):
    from dualsense_health.protocol.constants import Transport
    from dualsense_health.ui.pages import settings_page

    hub = FakeHub(Transport.BLUETOOTH)
    page = make_page(qapp, hub)
    asked = []
    monkeypatch.setattr(settings_page, "ask",
                        lambda parent, title, text, yes, no=None: asked.append((title, text)) or True)
    page.turn_off_btn.click()
    assert asked == [("Turn off the controller?", "Press PS to turn it back on.")]
    assert hub.asked == [False]
    assert "Press PS to turn it on again" in page.switch_note.text()
    page.close()


def test_declining_the_confirm_does_nothing(qapp, monkeypatch):
    from dualsense_health.protocol.constants import Transport
    from dualsense_health.ui.pages import settings_page

    hub = FakeHub(Transport.BLUETOOTH)
    page = make_page(qapp, hub)
    monkeypatch.setattr(settings_page, "ask", lambda *a, **k: False)
    page.turn_off_btn.click()
    assert hub.asked == [] and page.turn_off_btn.isEnabled() and "last device" in page.switch_note.text()
    page.close()


def test_the_note_comes_back_after_the_answer(qapp):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    from dualsense_health.protocol.constants import Transport

    page = make_page(qapp, FakeHub(Transport.BLUETOOTH))
    page._say_turn_off("Turned off.", seconds=0.05)
    assert page.switch_note.text() == "Turned off."
    QTest.qWait(250)
    assert "last device" in page.switch_note.text()
    assert page.switch_note.textFormat() != Qt.TextFormat.PlainText  # it is rich text again, not shown as tags
    page.close()


def test_over_usb_it_says_so_plainly_and_does_not_ask_or_act(qapp, monkeypatch):
    from dualsense_health.protocol.constants import Transport
    from dualsense_health.ui.pages import settings_page

    hub = FakeHub(Transport.USB)
    page = make_page(qapp, hub)
    monkeypatch.setattr(settings_page, "ask", lambda *a, **k: pytest.fail("no confirm for a cable"))
    page.turn_off_btn.click()
    line = page.switch_note.text()
    assert hub.asked == [] and "cable" in line and "hold PS for 10 seconds" in line
    assert "cable" in page.turn_off_btn.toolTip()
    page.close()


@pytest.mark.parametrize("outcome,words", [
    (bo.Outcome.NOT_FOUND, "Couldn't find it in Bluetooth"),
    (bo.Outcome.TIMEOUT, "use Bluetooth"),
    (bo.Outcome.UNSUPPORTED, "can't do it from here"),
    (bo.Outcome.FAILED, "Couldn't turn it off"),
])
def test_every_answer_has_a_calm_line_with_the_ps_fallback(qapp, monkeypatch, outcome, words):
    from dualsense_health.protocol.constants import Transport
    from dualsense_health.ui.pages import settings_page

    hub = FakeHub(Transport.BLUETOOTH)
    hub.result = bo.Result(outcome)
    page = make_page(qapp, hub)
    monkeypatch.setattr(settings_page, "ask", lambda *a, **k: True)
    page.turn_off_btn.click()
    line = page.switch_note.text()
    assert words in line and "PS" in line
    page.close()


@pytest.mark.parametrize("theme_name", ["dark", "light"])
def test_the_row_renders_in_both_themes_and_the_page_still_fits(qapp, theme_name):
    from dualsense_health.protocol.constants import Transport

    page = make_page(qapp, FakeHub(Transport.BLUETOOTH), theme_name)
    qapp.processEvents()
    img = page.grab()
    assert not img.isNull()
    btn_bottom = page.turn_off_btn.mapTo(page, page.turn_off_btn.rect().bottomLeft()).y()
    assert 0 < btn_bottom < page.height()
    page.close()
