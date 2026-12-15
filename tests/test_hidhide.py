"""Hiding the DualSense from games while the Xbox translator runs (translator/hidhide.py, §87), against a fake HidHide.
The real driver is never touched by tests (conftest sets DSH_NO_HIDHIDE)."""

from __future__ import annotations

import json
import sys

import pytest

from dualsense_health.translator import hidhide, notice
from dualsense_health.translator.hidhide import Cloak, HidHideError

ME = r"\Device\HarddiskVolume3\Users\x\python.exe"
USB = r"HID\VID_054C&PID_0CE6&MI_03\7&8031EF1&0&0000"
BT = r"HID\{00001124-0000-1000-8000-00805F9B34FB}_VID&0002054C_PID&0CE6\9&2A1B&0&0000"


class FakeHidHide:
    """HidHide's state, shared by every Driver opened on it (like the real one: in the registry)."""

    def __init__(self, white=(), black=(), active=False, session=False):
        self.white, self.black, self.active_ = list(white), list(black), active
        self.has_session = session
        self.session_ids: list[str] = []
        self.reject_white = False
        self.fail_on: str | None = None
        self.opened = 0

    def __call__(self):
        return _Drv(self)


class _Drv:
    def __init__(self, s: FakeHidHide):
        self.s = s

    def __enter__(self):
        self.s.opened += 1
        return self

    def __exit__(self, *_):
        pass

    def _maybe_fail(self, what):
        if self.s.fail_on == what:
            raise HidHideError(f"boom in {what}")

    def whitelist(self):
        return list(self.s.white)

    def set_whitelist(self, items):
        self._maybe_fail("white")
        if not self.s.reject_white:
            self.s.white = list(items)

    def blacklist(self):
        return list(self.s.black)

    def set_blacklist(self, items):
        self._maybe_fail("black")
        self.s.black = list(items)

    def active(self):
        return self.s.active_

    def set_active(self, on):
        self._maybe_fail("active")
        self.s.active_ = on

    def add_session(self, ids):
        if not self.s.has_session:
            return False
        self.s.session_ids += ids
        return True

    def clear_session(self):
        self.s.session_ids = []


@pytest.fixture
def hh(tmp_path):
    state = FakeHidHide()
    return state, Cloak(driver=state, data=tmp_path, image=ME)


# ------------------------------------------------------------------------------------------ pure parts
def test_hidapi_paths_become_the_instance_ids_hidhide_lists():
    usb = r"\\?\HID#VID_054C&PID_0CE6&MI_03#7&8031ef1&0&0000#{4d1e55b2-f16f-11cf-88cb-001111000030}"
    bt = (r"\\?\HID#{00001124-0000-1000-8000-00805f9b34fb}_VID&0002054c_PID&0ce6#9&2a1b&0&0000"
          r"#{4d1e55b2-f16f-11cf-88cb-001111000030}")
    assert hidhide.instance_id(usb) == USB
    assert hidhide.instance_id(bt.encode()) == BT


def test_lists_round_trip_as_multi_sz():
    assert hidhide.multi_sz([]) == b"\0\0\0\0"[:4]
    raw = hidhide.multi_sz([USB, ME])
    assert raw.endswith(b"\0\0\0\0") and hidhide.parse_multi_sz(raw) == [USB, ME]


def test_control_codes_match_hidhides_header():
    assert hidhide.GET_WHITELIST == 0x80016000 and hidhide.SET_ACTIVE == 0x80016014
    assert hidhide.ADD_SESSION_BLACKLIST == 0x80016020


# ------------------------------------------------------------------------------------------ hide / show
def test_hiding_allows_dualhealth_first_then_hides_and_switches_on(hh):
    s, c = hh
    c.hide([USB])
    assert s.white == [ME] and s.black == [USB] and s.active_
    j = json.loads(c.journal_path.read_text(encoding="utf-8"))
    assert j["white"] == [ME] and j["black"] == [USB] and j["activated"] is True


def test_showing_takes_back_only_what_dualhealth_added(tmp_path):
    """The person's own HidHide setup (their wheel hidden, their tools allowed, hiding on) is never touched."""
    s = FakeHidHide(white=[r"\Device\HarddiskVolume3\Tools\feeder.exe"], black=[r"HID\VID_046D&PID_C24F\1"],
                    active=True)
    c = Cloak(driver=s, data=tmp_path, image=ME)
    c.hide([USB, BT])
    assert set(s.black) == {r"HID\VID_046D&PID_C24F\1", USB, BT}
    c.show()
    assert s.white == [r"\Device\HarddiskVolume3\Tools\feeder.exe"] and s.black == [r"HID\VID_046D&PID_C24F\1"]
    assert s.active_ is True and not c.journal_path.exists()


def test_an_entry_the_person_already_had_is_not_ours_to_remove(tmp_path):
    s = FakeHidHide(white=[ME.upper()], black=[USB.lower()], active=True)  # HidHide compares without case
    c = Cloak(driver=s, data=tmp_path, image=ME)
    c.hide([USB])
    c.show()
    assert s.white == [ME.upper()] and s.black == [USB.lower()] and s.active_


def test_hiding_is_switched_off_only_if_dualhealth_switched_it_on(hh):
    s, c = hh
    c.hide([USB])
    c.show()
    assert s.active_ is False and s.white == [] and s.black == []


def test_a_reconnect_adds_the_new_device_and_show_removes_both(hh):
    s, c = hh
    c.hide([USB])
    c.hide([USB, BT])  # same controller, now on Bluetooth too
    assert s.black == [USB, BT] and s.white == [ME]
    c.show()
    assert s.black == [] and s.white == []


def test_if_hidhide_refuses_dualhealth_nothing_is_hidden(hh):
    """Hiding the controller from DualHealth itself would lose it: stop before hiding anything."""
    s, c = hh
    s.reject_white = True
    with pytest.raises(HidHideError, match="allowed list"):
        c.hide([USB])
    assert s.black == [] and s.active_ is False


def test_nothing_to_hide_changes_nothing(hh):
    s, c = hh
    assert c.hide([]) == [] and s.opened == 0 and not c.journal_path.exists()


# ------------------------------------------------------------------------------------------ crashes
def test_a_crash_half_way_is_still_undone(hh, tmp_path, monkeypatch):
    """The journal is written before the change, so even a failure between the two writes is taken back."""
    s, c = hh
    s.fail_on = "active"
    with pytest.raises(HidHideError):
        c.hide([USB])
    assert s.black == [USB]  # hidden, but the process "died" before finishing
    s.fail_on = None
    monkeypatch.setattr(hidhide, "_alive", lambda pid, created: False)
    other = Cloak(driver=s, data=tmp_path, image=ME)  # the next app start, or the tracker
    assert other.recover() is True
    assert s.black == [] and s.white == [] and not other.journal_path.exists()


def test_recover_leaves_a_running_app_alone(hh, tmp_path):
    s, c = hh
    c.hide([USB])  # this process is alive
    assert Cloak(driver=s, data=tmp_path, image=ME).recover() is False
    assert s.black == [USB]


def test_recover_after_the_app_is_gone(hh, tmp_path):
    s, c = hh
    c.hide([USB])
    j = json.loads(c.journal_path.read_text(encoding="utf-8"))
    j["pid"], j["created"] = 999_999, 1.0  # a process that no longer exists
    c.journal_path.write_text(json.dumps(j), encoding="utf-8")
    assert Cloak(driver=s, data=tmp_path, image=ME).recover() is True
    assert s.black == [] and s.active_ is False


def test_recover_without_hidhide_reachable_tries_again_later(hh, tmp_path, monkeypatch):
    s, c = hh
    c.hide([USB])
    monkeypatch.setattr(hidhide, "_alive", lambda pid, created: False)

    def broken():
        raise HidHideError("not running")

    assert Cloak(driver=broken, data=tmp_path, image=ME).recover() is False
    assert c.journal_path.exists()  # kept for the next try


def test_newer_hidhide_uses_its_crash_safe_session_list(tmp_path):
    """HidHide with the session list drops the entries itself when the process ends: nothing persistent is
    hidden; DualHealth is still allowed first."""
    s = FakeHidHide(active=True, session=True)
    c = Cloak(driver=s, data=tmp_path, image=ME)
    c.hide([USB])
    assert s.session_ids == [USB] and s.black == [] and s.white == [ME] and c.session
    c.hide([USB, BT])
    assert s.black == []
    c.show()
    assert s.session_ids == [] and s.white == []


# ------------------------------------------------------------------------------------------ tests never touch it
def test_tests_never_reach_the_real_hidhide():
    assert hidhide.installed() is False
    with pytest.raises(HidHideError):
        hidhide.Driver()


def test_not_on_a_mac(monkeypatch):
    monkeypatch.delenv("DSH_NO_HIDHIDE", raising=False)
    monkeypatch.setattr(sys, "platform", "darwin")
    assert hidhide.installed() is False


# ------------------------------------------------------------------------------------------ in the app
@pytest.fixture
def app_tr(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    from dualsense_health.translator import vigem

    # The pad is a fake, so the ViGEmBus driver is a given here. Not asking the machine keeps the test the same on a
    # clean PC (GitHub's runners have no ViGEmBus) as on one that has it.
    monkeypatch.setattr(vigem, "driver_installed", lambda: True)
    from dualsense_health.translator.app import AppTranslator
    from tests.test_translator_traps import FakePad, _qt_hub

    hub = _qt_hub()
    s = FakeHidHide()
    cloak = Cloak(driver=s, data=tmp_path, image=ME)
    ids = [USB]
    pads = []
    tr = AppTranslator(hub, pad_factory=lambda on_rumble: pads.append(FakePad(on_rumble)) or pads[-1], cloak=cloak,
                       device_ids=lambda: list(ids))
    notice.accept()
    from dualsense_health.monitor import settings

    settings.save(notice.HIDE_SETTING, True)  # this person turned hiding on (it's opt-in since 2026-12-14)
    yield hub, tr, s, ids
    tr.shutdown()


def test_switching_on_hides_and_switching_off_shows(app_tr):
    _hub, tr, s, _ids = app_tr
    tr.set_enabled(True)
    assert s.black == [USB] and tr.hide_status()[0] == "hidden"
    tr.set_enabled(False)
    assert s.black == [] and s.active_ is False


def test_closing_the_app_shows_it_again(app_tr):
    _hub, tr, s, _ids = app_tr
    tr.set_enabled(True)
    tr.shutdown()
    assert s.black == []


def test_a_reconnect_hides_the_new_connection(app_tr):
    hub, tr, s, ids = app_tr
    tr.set_enabled(True)
    ids.append(BT)
    hub.connected.emit(object())
    assert s.black == [USB, BT]


def test_hide_setting_off_means_two_controllers_and_says_so(app_tr):
    _hub, tr, s, _ids = app_tr
    tr.set_enabled(True)
    tr.set_hide(False)
    assert s.black == [] and tr.hide_status() == ("off", notice.HIDE_OFF)
    tr.set_hide(True)
    assert s.black == [USB]


def test_never_hides_on_the_simulator_or_without_a_controller(app_tr):
    hub, tr, s, _ids = app_tr
    hub.ds = None
    tr.set_enabled(True)
    assert s.black == []
    tr.set_enabled(False)
    hub.ds, hub.simulate = object(), "offset"
    tr.set_enabled(True)
    assert s.black == []


def test_a_hidhide_error_keeps_the_translator_running_and_says_why(app_tr):
    _hub, tr, s, _ids = app_tr
    s.reject_white = True
    ok, _ = tr.set_enabled(True)
    assert ok and tr.engine.running and tr.hide_status()[0] == "error" and s.black == []


def test_without_hidhide_the_line_says_what_is_missing(monkeypatch):
    pytest.importorskip("PySide6")
    from dualsense_health.translator.app import AppTranslator
    from tests.test_translator_traps import _qt_hub

    monkeypatch.setattr(sys, "platform", "win32")
    tr = AppTranslator(_qt_hub())
    assert tr.hide_status() == ("not_installed", notice.HIDE_NOT_INSTALLED)
    assert "optional" in notice.HIDE_NOT_INSTALLED  # calm: most games never need it (§90)


# ------------------------------------------------------------------------------------------ tracker and uninstaller
def test_the_tracker_and_the_uninstaller_take_back_a_crashed_apps_hiding():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "src" / "dualsense_health" / "monitor"
    assert "recover_quietly" in (root / "tracker.py").read_text(encoding="utf-8")
    assert "recover_quietly" in (root / "uninstall.py").read_text(encoding="utf-8")


def test_recover_quietly_never_raises(tmp_path, monkeypatch):
    (tmp_path / hidhide.JOURNAL).write_text("{not json", encoding="utf-8")
    monkeypatch.setattr(hidhide, "installed", lambda: True)
    monkeypatch.setattr(hidhide, "Driver", lambda: (_ for _ in ()).throw(HidHideError("x")))
    assert hidhide.recover_quietly(tmp_path) is False


# ------------------------------------------------------------------------------------------ found on the real driver
# 2026-12-14, HidHide 1.5.230 on the owner's PC (§87): uv's Python lives behind a junction, so the name the program
# sees itself by wasn't the one HidHide checks; hiding then hid the DualSense from DualHealth too. And HidHide only
# takes over a device that (re)starts after it was installed: until a replug, hiding did nothing at all.
@pytest.mark.skipif(sys.platform != "win32", reason="Windows paths")
def test_the_allowed_name_is_the_real_file_behind_any_junction(tmp_path):
    import subprocess

    real = tmp_path / "cpython-3.12.16"
    real.mkdir()
    (real / "python.exe").write_bytes(b"MZ")
    link = tmp_path / "cpython-3.12"
    subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(real)], check=True, capture_output=True)
    got = hidhide.nt_path(str(link / "python.exe"))
    assert got.startswith("\\Device\\") and got.lower().endswith("\\cpython-3.12.16\\python.exe")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_own_image_is_a_kernel_name_of_a_file_that_exists():
    img = hidhide.own_image()
    assert img.startswith("\\Device\\") and img.lower().endswith(".exe")


def test_the_driver_stack_tells_whether_hidhide_is_on_a_device():
    assert hidhide.has_hidhide(["\\Driver\\HidHide", "\\Driver\\HidUsb"])
    assert hidhide.has_hidhide(["\\driver\\hidhide"])
    assert not hidhide.has_hidhide(["\\Driver\\HidUsb"])
    assert hidhide.STACK_KEY == ("{540B947E-8B40-45BC-A8A2-6A0B894CBDA2}", 14)  # DEVPKEY_Device_Stack


def test_tests_never_ask_windows_about_devices():
    assert hidhide.not_attached(["HID\\VID_054C&PID_0CE6&MI_03\\X"]) == []


@pytest.fixture
def app_tr_checks(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    from dualsense_health.translator import vigem

    # The pad is a fake, so the ViGEmBus driver is a given here. Not asking the machine keeps the test the same on a
    # clean PC (GitHub's runners have no ViGEmBus) as on one that has it.
    monkeypatch.setattr(vigem, "driver_installed", lambda: True)
    from dualsense_health.translator.app import AppTranslator
    from tests.test_translator_traps import FakePad, _qt_hub

    hub = _qt_hub()
    s = FakeHidHide()
    state = {"pending": [], "sees": True}
    tr = AppTranslator(hub, pad_factory=lambda on_rumble: FakePad(on_rumble),
                       cloak=Cloak(driver=s, data=tmp_path, image=ME), device_ids=lambda: [USB],
                       not_attached=lambda ids: [i for i in ids if i in state["pending"]],
                       can_still_see=lambda: state["sees"])
    notice.accept()
    from dualsense_health.monitor import settings

    settings.save(notice.HIDE_SETTING, True)  # this person turned hiding on (it's opt-in since 2026-12-14)
    yield tr, s, state
    tr.shutdown()


def test_installed_but_not_yet_on_the_device_asks_for_a_replug(app_tr_checks):
    tr, s, state = app_tr_checks
    state["pending"] = [USB]
    tr.set_enabled(True)
    st, words = tr.hide_status()
    assert st == "replug" and "unplug and replug" in words and s.black == [USB]
    state["pending"] = []
    tr._on_connected(None)  # the replug
    assert tr.hide_status()[0] == "hidden"


def test_if_hidhide_hides_it_from_dualhealth_too_everything_is_taken_back(app_tr_checks):
    tr, s, state = app_tr_checks
    state["sees"] = False
    ok, _ = tr.set_enabled(True)
    assert ok and tr.engine.running  # the translator itself keeps working
    assert s.black == [] and s.white == [] and s.active_ is False
    st, words = tr.hide_status()
    assert st == "error" and "nothing is hidden" in words


def test_nothing_is_hidden_unless_the_person_turned_hiding_on(app_tr):
    """Owner, 2026-12-14: HidHide is an extra. With the setting never touched, the translator runs and the DualSense
    stays visible to games, even with HidHide installed."""
    from dualsense_health.monitor import settings

    _hub, tr, s, _ids = app_tr
    settings.save(notice.HIDE_SETTING, notice.HIDE_DEFAULT)
    tr.set_enabled(True)
    assert s.black == [] and s.active_ is False and tr.hide_status()[0] == "off"
    tr.set_enabled(False)
