"""The computer's own Reduce motion is respected (macOS Accessibility ▸ Display, Windows "Show animations" off).

When it is on the app ALWAYS holds still, whatever Settings ▸ Reduce motion was saved as: the switch shows On, is
locked, and says why. When it is off the app's own switch works as before. The system setting is read again when the
window becomes active, so a change applies without a restart."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from dualsense_health.monitor import settings
from dualsense_health.ui import theme

ROOT = Path(__file__).resolve().parents[1]

MAC_NOTE = "Your Mac asks for reduced motion (System Settings ▸ Accessibility ▸ Display)."
WIN_NOTE = "Windows asks for less animation (Settings ▸ Accessibility ▸ Visual effects)."


@pytest.fixture
def os_motion(monkeypatch, tmp_path):
    """A scratch data folder and a fake "the computer's Reduce motion": os_motion.on = True / False."""
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DSH_REDUCED_MOTION", "0")  # these tests are about the motion itself
    state = type("S", (), {"on": False})()
    monkeypatch.setattr(theme, "os_reduce_motion", lambda: state.on)
    return state


@pytest.fixture
def window(os_motion):
    from dualsense_health.sim.driver import AppDriver

    made = []

    def make():
        d = AppDriver("healthy", size=(1280, 820))
        made.append(d)
        return d

    yield make
    for d in made:
        d.close()
    theme.REDUCED_MOTION = False


# ------------------------------------------------------------------------------------------ the rule
def test_the_system_setting_forces_reduced_motion_even_when_the_app_saved_false(os_motion, monkeypatch):
    monkeypatch.delenv("DSH_REDUCED_MOTION", raising=False)
    os_motion.on = True
    assert theme.motion_reduced(False) and theme.motion_reduced(None) and theme.motion_reduced(True)


def test_with_the_system_setting_off_the_apps_own_choice_decides(os_motion, monkeypatch):
    monkeypatch.delenv("DSH_REDUCED_MOTION", raising=False)
    os_motion.on = False
    assert theme.motion_reduced(True) is True
    assert theme.motion_reduced(False) is False and theme.motion_reduced(None) is False


def test_the_stage_starts_still_when_the_system_asks_whatever_was_saved(os_motion):
    from dualsense_health.ui.ambient import AmbientStage

    settings.save("reduced_motion", False)  # the person chose "animate" in the app earlier
    os_motion.on = True
    assert AmbientStage().reduced_motion is True
    os_motion.on = False
    assert AmbientStage().reduced_motion is False  # the saved choice is untouched and works again
    settings.save("reduced_motion", True)
    assert AmbientStage().reduced_motion is True


def test_the_notes_name_the_system_and_where_to_look(os_motion, monkeypatch):
    os_motion.on = False
    assert theme.os_motion_note() == ""
    os_motion.on = True
    monkeypatch.setattr(sys, "platform", "darwin")
    assert theme.os_motion_note() == MAC_NOTE
    monkeypatch.setattr(sys, "platform", "win32")
    note = theme.os_motion_note()
    monkeypatch.undo()
    assert note == WIN_NOTE


# ------------------------------------------------------------------------------------------ Settings
def test_settings_locks_the_switch_on_with_a_note_when_the_system_asks(window, os_motion):
    settings.save("reduced_motion", False)
    os_motion.on = True
    d = window()
    page = d.page("Settings")
    d.pump(0.3)
    assert d.window.stage.reduced_motion is True  # the app holds still from the start
    assert page.motion.on is True and not page.motion.isEnabled()  # shows On, can't be changed
    assert page.motion_row.sub.accessibleDescription() == MAC_NOTE
    assert MAC_NOTE in page.motion_row.sub.text().replace("&amp;", "&")  # the note replaces the usual explanation
    QTest.mouseClick(page.motion_row, Qt.MouseButton.LeftButton)  # neither the switch nor its row can flip it
    QTest.mouseClick(page.motion, Qt.MouseButton.LeftButton)
    assert page.motion.on is True
    assert settings.load()["reduced_motion"] is False  # the person's own saved choice is untouched


def test_settings_switch_works_as_before_when_the_system_does_not_ask(window, os_motion):
    d = window()
    page = d.page("Settings")
    d.pump(0.3)
    assert page.motion.isEnabled() and page.motion.on is False
    assert page.motion_row.sub.text() != "" and "Mac asks" not in page.motion_row.sub.text()
    assert d.window.stage.reduced_motion is False
    page.motion.set_on(True, emit=True)  # the person switches it on
    assert settings.load()["reduced_motion"] is True and d.window.stage.reduced_motion is True
    page.motion.set_on(False, emit=True)
    assert settings.load()["reduced_motion"] is False and d.window.stage.reduced_motion is False


def test_a_system_that_asks_is_not_overridden_by_the_switch_handler(window, os_motion):
    """Even a call that reaches the window's handler with False cannot turn motion back on against the system."""
    os_motion.on = True
    d = window()
    d.window.set_reduced_motion(False)
    assert d.window.stage.reduced_motion is True and theme.REDUCED_MOTION is True


def test_the_saved_choice_survives_the_system_setting_going_on_and_off(window, os_motion):
    settings.save("reduced_motion", True)
    d = window()
    page = d.page("Settings")
    assert page.motion.on is True and page.motion.isEnabled()  # the app's own choice
    os_motion.on = True
    d.window.refresh_os_motion()
    assert not page.motion.isEnabled() and page.motion.on is True
    os_motion.on = False
    d.window.refresh_os_motion()
    assert page.motion.isEnabled() and page.motion.on is True  # still the person's own choice
    assert settings.load()["reduced_motion"] is True
    assert d.window.stage.reduced_motion is True


# ------------------------------------------------------------------------------------------ read again when active
def test_a_change_applies_when_the_window_becomes_active_again(window, os_motion):
    from PySide6.QtCore import QEvent

    d = window()
    page = d.page("Settings")
    d.pump(0.2)
    w = d.window
    assert w.stage.reduced_motion is False and page.motion.isEnabled()
    os_motion.on = True  # the person ticks Reduce motion in System Settings and comes back to the app
    w.activateWindow()
    w.changeEvent(QEvent(QEvent.Type.ActivationChange))
    if not w.isActiveWindow():  # offscreen may not report the window as active: ask directly, same path
        w.refresh_os_motion()
    assert w.stage.reduced_motion is True and theme.REDUCED_MOTION is True
    assert not page.motion.isEnabled() and page.motion.on is True
    assert "Your Mac asks for reduced motion" in page.motion_row.sub.text()
    os_motion.on = False  # and switches it off again
    w.refresh_os_motion()
    assert w.stage.reduced_motion is False and theme.REDUCED_MOTION is False
    assert page.motion.isEnabled() and page.motion.on is False
    assert "Mac asks" not in page.motion_row.sub.text()


def test_nothing_changes_while_the_system_setting_is_unchanged(window, os_motion):
    """An explicit change (here: a test or Settings flipping the stage) is never overridden by a re-read."""
    d = window()
    d.page("Settings")
    w = d.window
    w.set_reduced_motion(True)
    w.refresh_os_motion()  # system setting unchanged: nothing to do
    assert w.stage.reduced_motion is True


def test_deleting_everything_does_not_unlock_motion_against_the_system(window, os_motion):
    os_motion.on = True
    d = window()
    page = d.page("Settings")
    page._reset_after_wipe()
    assert page.motion.on is True and not page.motion.isEnabled()
    assert d.window.stage.reduced_motion is True


# ------------------------------------------------------------------------------------------ the frozen Mac app
def test_the_mac_bundle_carries_appkit_so_the_check_works_when_frozen():
    spec = (ROOT / "packaging" / "macos" / "DualHealth.spec").read_text(encoding="utf-8")
    hidden = spec[spec.index("hiddenimports"):]
    for module in ('"objc"', '"Foundation"', '"AppKit"'):
        assert module in hidden, module  # os_reduce_motion() imports AppKit.NSWorkspace


@pytest.mark.real_os_motion
@pytest.mark.skipif(sys.platform != "darwin", reason="AppKit is the Mac's")
def test_the_real_mac_call_answers():
    assert theme.os_reduce_motion() in (True, False)


def test_the_env_override_still_forces_it_for_tests_and_tools(os_motion, monkeypatch):
    monkeypatch.setenv("DSH_REDUCED_MOTION", "1")
    os_motion.on = False
    assert theme.motion_reduced(False) is True
    assert os.environ["DSH_REDUCED_MOTION"] == "1"
