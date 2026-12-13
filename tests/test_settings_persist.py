"""Every setting survives a restart, a close straight after a change, and a damaged file (owner, 2026-12-13)."""

from __future__ import annotations

import json

import pytest

from dualsense_health.monitor import settings
from dualsense_health.storage import jsonfile


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    return tmp_path


# ------------------------------------------------------------------------------------------ the file itself
def test_damaged_file_falls_back_to_the_last_good_copy(data):
    settings.save("background_tracking", True)
    settings.save("music", False)
    (data / "settings.json").write_text('{"background_tracking": tr')  # torn / bad hand edit
    cfg = settings.load()
    assert cfg["background_tracking"] is True and cfg["music"] is False  # not reset to defaults
    assert list(data.glob("settings.json.corrupt-*")), "the damaged file is kept aside for recovery"
    settings.save("sounds", False)  # and the next save carries everything forward
    cfg = json.loads((data / "settings.json").read_text())
    assert cfg["background_tracking"] is True and cfg["music"] is False and cfg["sounds"] is False


def test_writes_leave_no_temp_files_and_refresh_the_backup(data):
    settings.save("intro", False)
    assert json.loads((data / "settings.json.bak").read_text())["intro"] is False
    assert not list(data.glob("*.tmp"))


def test_a_failed_write_leaves_the_old_file_intact(data, monkeypatch):
    settings.save("music", False)
    real = jsonfile.os.replace

    def full_disk(src, dst):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(jsonfile.os, "replace", full_disk)
    with pytest.raises(OSError):
        settings.save("music", True)
    monkeypatch.setattr(jsonfile.os, "replace", real)
    assert settings.load()["music"] is False and not list(data.glob("*.tmp"))


# ------------------------------------------------------------------------------------------ theme
def test_theme_lives_in_settings_json(data):
    from dualsense_health.ui import theme

    assert theme.saved_mode() == "dark"  # scratch folder: never the owner's real preference
    theme.save_mode("light")
    assert settings.load()["theme"] == "light" and theme.saved_mode() == "light"


def test_theme_carries_over_from_the_old_preference_once(data, monkeypatch):
    from dualsense_health.ui import theme

    monkeypatch.setattr(settings, "is_scratch", lambda: False)
    monkeypatch.setattr(theme.QSettings, "value", lambda self, key, default=None: "light")
    assert theme.saved_mode() == "light"
    assert settings.load()["theme"] == "light"  # now stored with everything else


# ------------------------------------------------------------------------------------------ the real window
pytest.importorskip("PySide6")


@pytest.fixture
def driver(data):
    from dualsense_health.sim.driver import AppDriver

    made = []

    def make():
        d = AppDriver("healthy")
        made.append(d)
        return d

    yield make
    for d in made:
        d.close()


def test_every_switch_and_slider_is_remembered_after_a_restart(driver, data):
    d = driver()
    page = d.page("Settings")
    for name in ("notes", "sounds", "music", "intro", "pad", "motion"):
        sw = getattr(page, name)
        sw.set_on(not sw.on, emit=True)
    page.volume.sliders["sound_volume"].setValue(80)
    page.volume.sliders["music_volume"].setValue(20)
    d.window.toggle_theme()
    d.pump(0.1)  # the restyle runs a moment after the click (so its sound starts cleanly)
    flipped = {n: getattr(page, n).on for n in ("notes", "sounds", "music", "intro", "pad", "motion")}
    theme_now = settings.load()["theme"]
    d.close()  # straight away: the slider's 0.3 s save pause has not passed

    cfg = settings.load()
    assert cfg["sound_volume"] == pytest.approx(0.8) and cfg["music_volume"] == pytest.approx(0.2)
    keys = {"notes": "health_notices", "sounds": "sounds", "music": "music", "intro": "intro", "pad": "controller_nav",
            "motion": "reduced_motion"}
    assert {n: cfg[k] for n, k in keys.items()} == flipped

    d2 = driver()  # "restart"
    page2 = d2.page("Settings")
    assert {n: getattr(page2, n).on for n in flipped} == flipped
    assert page2.volume.sliders["sound_volume"].value() == 80 and page2.volume.sliders["music_volume"].value() == 20
    assert settings.load()["theme"] == theme_now
