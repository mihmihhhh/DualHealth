"""Settings ▸ Language: the dropdown lists the twelve languages in their own names, saves the choice at once, and the
saved value is what the next start resolves."""

import pytest

from dualsense_health import i18n
from dualsense_health.monitor import settings
from dualsense_health.sim.driver import AppDriver


@pytest.fixture
def drv():
    settings.save("language", "system")
    d = AppDriver("healthy", mode="dark", size=(1280, 820))
    yield d
    d.close()
    settings.save("language", "system")


def test_the_dropdown_has_system_plus_the_twelve_names(drv):
    page = drv.page("Settings")
    items = page.lang_menu.all_items
    assert items[0] == "System default"
    assert items[1:] == [v[0] for v in i18n.LANGUAGES.values()]
    assert page.lang_menu.items[page.lang_menu.index] == "System default"
    assert not page.lang_menu.caps  # names keep their own spelling


@pytest.mark.parametrize("code", ["de", "ar", "zh_CN", "system"])
def test_choosing_a_language_saves_it(drv, code):
    page = drv.page("Settings")
    page.lang_menu.select(page._lang_codes.index(code))
    drv.pump(0.2)
    assert settings.load()["language"] == code


def test_a_new_language_says_restart_calmly(drv):
    page = drv.page("Settings")
    page.lang_menu.select(page._lang_codes.index("de"))
    drv.pump(0.3)
    assert drv.window.toast_pill.text == "Saved. Restart to apply."


def test_the_choice_is_what_the_next_start_resolves(drv, monkeypatch):
    monkeypatch.delenv("DSH_LANGUAGE", raising=False)
    settings.save("language", "pl")
    assert i18n.resolve(i18n.setting()) == "pl"
    settings.save("language", "system")
    monkeypatch.setattr(i18n, "os_language", lambda: "de")
    assert i18n.resolve(i18n.setting()) == "de"


def test_the_picker_reopens_on_the_saved_language(drv):
    settings.save("language", "fr")
    from dualsense_health.ui.pages.settings_page import SettingsPage

    page = SettingsPage(drv.hub, lambda m: None, lambda on: None)
    assert page.lang_menu.all_items[page.lang_menu.index] == "Français"
