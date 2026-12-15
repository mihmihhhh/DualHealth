"""The "other edition is also on this Mac" sheet in the real window (brief item 19). Everything that would act on the
machine is mocked (nothing is moved to the Bin, no real tracker or LaunchAgent is touched); the scratch folders stand in
for /Applications and ~/Applications, the data folder is a scratch one."""

from __future__ import annotations

import os
import plistlib
import sys

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QLabel  # noqa: E402

from dualsense_health import other_edition as oe  # noqa: E402

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="the Mac's sheet (only a Mac app asks)")


@pytest.fixture
def drive(monkeypatch, tmp_path):
    apps = tmp_path / "Applications"
    other = apps / "DualHealth Lite.app"
    (other / "Contents").mkdir(parents=True)
    info = plistlib.dumps({"CFBundleIdentifier": "app.dualhealth.DualHealthLite"})
    (other / "Contents" / "Info.plist").write_bytes(info)
    calls: list = []
    state = {"running": False}
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("DSH_REDUCED_MOTION", "1")
    monkeypatch.setenv(oe.FORCE_ENV, "1")
    monkeypatch.setenv(oe.DIRS_ENV, str(apps))
    monkeypatch.delenv("DSH_EDITION", raising=False)
    monkeypatch.setattr(oe, "is_running", lambda bundle_id=None: state["running"])
    monkeypatch.setattr(oe, "recycle", lambda p: calls.append(("recycle", p)) or True)
    monkeypatch.setattr(oe, "tracker_is_other_edition", lambda other: None)
    monkeypatch.setattr(oe, "login_entry_is_other_edition", lambda other: False)
    opened = []

    def make(**env):
        for k, v in env.items():
            monkeypatch.setenv(k, v)
        from dualsense_health.sim.driver import AppDriver

        d = AppDriver("healthy", size=(1280, 820))
        opened.append(d)
        return d

    yield types.SimpleNamespace(make=make, other=other, calls=calls, state=state)
    for d in opened:
        d.close()


import types  # noqa: E402


def wait(d, cond, seconds: float = 8.0) -> bool:
    import time

    end = time.monotonic() + seconds
    while time.monotonic() < end:
        d.pump(0.1)
        if cond():
            return True
    return cond()


def texts(widget) -> list[str]:
    return [lab.text() for lab in widget.findChildren(QLabel)]


def test_the_sheet_asks_with_the_windows_words(drive):
    d = drive.make()
    s = d.window.other_sheet
    assert wait(d, s.isVisible)
    shown = texts(s)
    assert "DualHealth Lite is also on this Mac" in shown
    assert ("Only one of the two should be installed. Move DualHealth Lite to the Bin? "
            "Your history, settings and calibrations are kept: both use them.") in shown
    assert s.yes_btn.text() == "Move to the Bin" and s.no_btn.text() == "Not now"
    assert s.no_btn.hasFocus()  # the safe answer has the focus
    assert not d.window.nav.isEnabled() and not d.window.actions.isVisible()
    assert drive.calls == []  # asking moves nothing


def test_not_now_moves_nothing_and_asks_again_at_the_next_launch(drive):
    d = drive.make()
    w = d.window
    assert wait(d, w.other_sheet.isVisible)
    QTest.keyClick(w.other_sheet, Qt.Key.Key_Escape)  # Esc = Not now
    assert wait(d, lambda: not w.other_sheet.isVisible())
    d.pump(2.5)
    assert not w.other_sheet.isVisible()  # not twice in one launch
    assert drive.calls == [] and drive.other.exists()
    d.close()
    d2 = drive.make()  # the next launch
    assert wait(d2, d2.window.other_sheet.isVisible)
    d2.window.other_sheet.no_btn.click()  # the button says the same
    assert wait(d2, lambda: not d2.window.other_sheet.isVisible())
    assert drive.calls == []


def test_enter_is_not_now_too(drive):
    d = drive.make()
    s = d.window.other_sheet
    assert wait(d, s.isVisible)
    QTest.keyClick(s, Qt.Key.Key_Return)
    assert wait(d, lambda: not s.isVisible())
    assert drive.calls == []


def test_yes_moves_it_to_the_bin_and_says_to_switch_tracking_on_again(drive):
    d = drive.make()
    s = d.window.other_sheet
    assert wait(d, s.isVisible)
    s.yes_btn.click()
    assert drive.calls == [("recycle", drive.other)]
    assert "switch it on again in Settings" in " ".join(texts(s)) and s.no_btn.text() == "OK"
    assert not s.yes_btn.isVisible()
    s.no_btn.click()
    assert wait(d, lambda: not s.isVisible())
    assert d.window.nav.isEnabled()


def test_it_is_open_says_to_quit_it_first_and_moves_nothing(drive):
    drive.state["running"] = True
    d = drive.make()
    s = d.window.other_sheet
    assert wait(d, s.isVisible)
    assert "DualHealth Lite is open. Quit it first, then try again." in texts(s)
    s.yes_btn.click()
    assert drive.calls == [] and s.isVisible() and s.yes_btn.isVisible()  # stays, so it can be tried again
    drive.state["running"] = False  # they quit it
    s.yes_btn.click()
    assert drive.calls == [("recycle", drive.other)]


def test_nothing_asked_when_the_other_edition_is_not_there(drive):
    import shutil

    shutil.rmtree(drive.other)
    d = drive.make()
    d.pump(3.5)
    assert not d.window.other_sheet.isVisible()


def test_nothing_asked_from_source(drive, monkeypatch):
    monkeypatch.delenv(oe.FORCE_ENV)  # not a packaged app
    d = drive.make()
    d.pump(3.5)
    assert not d.window.other_sheet.isVisible() and os.path.exists(drive.other)


def test_it_waits_for_the_welcome_and_never_opens_over_another_sheet(drive):
    d = drive.make(DSH_WELCOME="1")
    w = d.window
    assert wait(d, w.welcome.isVisible)
    d.pump(3.0)
    assert w.welcome.isVisible() and not w.other_sheet.isVisible()  # the welcome has the floor
    w.welcome.button.click()
    assert wait(d, lambda: not w.welcome.isVisible())
    if wait(d, w.register.isVisible, seconds=4.0):  # the controller's registration comes next, if it is due
        d.pump(3.0)
        assert not w.other_sheet.isVisible()  # still not over another sheet
        w.register.skip()
        assert wait(d, lambda: not w.register.isVisible())
    assert wait(d, w.other_sheet.isVisible, seconds=10.0)  # then it asks
