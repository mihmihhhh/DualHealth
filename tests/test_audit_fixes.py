"""Traps for the bugs the final audit found (2026-12-14, PROJECT_NOTES §92). Each fails on the code before the fix."""

from __future__ import annotations

import json
import os
import threading
import time
import types

import pytest

from dualsense_health.translator import hidhide, vigem, xusb
from dualsense_health.translator.hidhide import Cloak
from tests.test_hidhide import ME, USB, FakeHidHide
from tests.test_translator_traps import FakeLib, FakePad

OTHER = "HID\\VID_054C&PID_05C4\\SOMEONES_DS4"  # the person's own HidHide entry (DS4Windows, say)


# 1 ------------------------------------------------------------------------------- the person's own HidHide setup
def test_switching_off_restores_their_hiding_off_even_with_their_own_entries(tmp_path):
    """Their DS4 was on HidHide's list with hiding OFF. Switching on had to turn hiding on (it hid their DS4 too);
    switching off must turn it off again, or their DS4 stays hidden from every program."""
    s = FakeHidHide(black=[OTHER], active=False)
    c = Cloak(driver=s, data=tmp_path, image=ME)
    c.hide([USB])
    assert s.active_ is True
    c.show()
    assert s.black == [OTHER] and s.active_ is False


def test_their_hiding_that_was_already_on_stays_on(tmp_path):
    s = FakeHidHide(black=[OTHER], active=True)
    c = Cloak(driver=s, data=tmp_path, image=ME)
    c.hide([USB])
    c.show()
    assert s.black == [OTHER] and s.active_ is True


# 2 ------------------------------------------------------------------------------- the game's "stop rumbling"
def test_a_stop_arriving_while_pump_works_is_never_lost(monkeypatch):
    """The driver's thread writes the game's request while the window thread's pump() takes the previous one. The
    stop (0, 0) used to be wiped in that gap, so the DualSense kept rumbling."""
    from dualsense_health.translator.engine import Translator

    t = Translator(send_rumble=lambda *_: None, pad_factory=lambda on_rumble: FakePad(on_rumble))
    t.start()
    t._on_rumble(255, 255)
    stopper = threading.Thread(target=t._on_rumble, args=(0, 0))
    real_rumble = xusb.rumble
    fired = []

    def rumble_and_race(large, small):  # called inside _on_rumble; the race is driven from pump's side below
        return real_rumble(large, small)

    monkeypatch.setattr(xusb, "rumble", rumble_and_race)
    cls = type(t)
    orig = cls.__dict__.get("_pending")

    class Racing(cls):
        @property
        def _pending(self):
            v = self.__dict__["_pending"]
            if not fired and v is not None and v != xusb.rumble(0, 0):
                fired.append(1)
                stopper.start()
                stopper.join(0.2)  # with the fix this times out: the stop waits for pump to finish
            return v

        @_pending.setter
        def _pending(self, v):
            self.__dict__["_pending"] = v

    assert orig is None
    t.__class__ = Racing
    t.__dict__["_pending"] = xusb.rumble(255, 255)
    t.pump(now=time.monotonic() + 10)
    stopper.join(2)
    assert fired and t.__dict__["_pending"] == xusb.rumble(0, 0), "the game's stop was lost"
    t.__class__ = cls
    t.stop()


# 3 ------------------------------------------------------------------------------- what the driver holds
def test_the_pad_remembers_what_it_sent_under_the_same_lock():
    """feed (reader thread) and neutral (window thread) both update; 'last sent' set outside the lock could hold the
    real state while the driver holds neutral, and a held button then never came back."""
    seen = []

    class Watched(vigem.VirtualPad):
        @property
        def _last(self):
            return self.__dict__.get("_last_v")

        @_last.setter
        def _last(self, v):
            if v is not None:
                seen.append(self._lock.locked())
            self.__dict__["_last_v"] = v

    pad = Watched(FakeLib(), 1, 2, None)
    pad.update(xusb.XusbReport(buttons=xusb.A))
    pad.update(xusb.XusbReport())
    assert seen and all(seen)


# 4 ------------------------------------------------------------------------------- a damaged journal
@pytest.mark.parametrize("junk", ["[]", "{\"pid\": \"x\"}", "{\"pid\": -1, \"created\": 0}", "not json", "123"])
def test_a_damaged_journal_never_stops_the_window_opening(tmp_path, junk):
    pytest.importorskip("PySide6")
    from dualsense_health.translator.app import AppTranslator
    from tests.test_translator_traps import _qt_hub

    (tmp_path / hidhide.JOURNAL).write_text(junk, encoding="utf-8")
    tr = AppTranslator(_qt_hub(), pad_factory=lambda on_rumble: FakePad(on_rumble),
                       cloak=Cloak(driver=FakeHidHide(), data=tmp_path, image=ME), device_ids=lambda: [USB])
    tr.shutdown()


# 5 ------------------------------------------------------------------------------- the journal names the live app
def test_an_old_journal_is_taken_over_by_the_running_app(tmp_path):
    (tmp_path / hidhide.JOURNAL).write_text(json.dumps({"pid": 999999, "created": 1.0, "black": [], "white": [],
                                                       "activated": False}), encoding="utf-8")
    c = Cloak(driver=FakeHidHide(), data=tmp_path, image=ME)
    c.hide([USB])
    j = json.loads((tmp_path / hidhide.JOURNAL).read_text(encoding="utf-8"))
    assert j["pid"] == os.getpid() and USB in j["black"]


# 6 ------------------------------------------------------------------------------- listeners
def test_removing_a_listener_never_disturbs_the_reader_going_through_the_list():
    pytest.importorskip("PySide6")
    from dualsense_health.ui.hub import ControllerHub as Hub

    called = []
    hub = types.SimpleNamespace(_listeners=[])

    def a(*_):
        called.append("a")
        Hub.remove_listener(hub, a)  # a listener that removes itself mid-report (like a finished bounce check)

    def b(*_):
        called.append("b")

    Hub.add_listener(hub, a)
    Hub.add_listener(hub, b)
    for fn in hub._listeners:  # what the reader thread does
        fn()
    assert called == ["a", "b"] and hub._listeners == [b]


def test_nothing_reaches_into_the_hubs_list_directly():
    from pathlib import Path

    src = Path(__file__).resolve().parents[1] / "src" / "dualsense_health"
    offenders = [p.name for p in src.rglob("*.py") if p.name != "hub.py" and "_listeners." in p.read_text("utf-8")]
    assert not offenders, offenders


# 7 ------------------------------------------------------------------------------- folders above the game
def test_a_library_inside_a_folder_named_redist_still_scans(tmp_path, monkeypatch):
    from dualsense_health.diagnostics import game_support as gs
    from tests.pe_builder import build_pe

    monkeypatch.setattr(gs.sys, "platform", "win32")
    root = tmp_path / "Redist" / "DirectX" / "Game"
    root.mkdir(parents=True)
    (root / "game.exe").write_bytes(build_pe({"xinput1_4.dll": ["XInputGetState"], "kernel32.dll": ["ExitProcess"]}))
    assert gs.scan(root).verdict == "xinput"


def test_a_bound_method_listener_is_really_removed():
    """self.engine.feed is a new object each time it's read: removing by identity silently removed nothing."""
    pytest.importorskip("PySide6")
    from dualsense_health.ui.hub import ControllerHub as Hub

    class Engine:
        def feed(self, *_):
            pass

    e = Engine()
    hub = types.SimpleNamespace(_listeners=[])
    Hub.add_listener(hub, e.feed)
    Hub.remove_listener(hub, e.feed)
    assert hub._listeners == []
