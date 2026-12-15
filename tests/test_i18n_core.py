"""The language layer: lookup and fallback, placeholders, CLDR plurals, locale numbers, the setting."""

import json

import pytest

from dualsense_health import i18n
from dualsense_health.i18n import plural
from dualsense_health.i18n.languages import LANGUAGES, match_os
from dualsense_health.monitor import settings


@pytest.fixture
def fake_catalog(monkeypatch):
    def use(code, data):
        i18n.set_language(code)
        monkeypatch.setattr(i18n, "_catalog", data)

    return use


def test_english_is_the_source_and_formats_placeholders():
    assert i18n.tr("Hello") == "Hello"
    assert i18n.tr("{n} of {m}", n=1, m=2) == "1 of 2"
    assert i18n.tr("{x:.1f} %", x=1.25) == "1.2 %"  # Python's rounding, point as before


def test_a_missing_translation_falls_back_to_english(fake_catalog):
    fake_catalog("de", {"Hello": "Hallo"})
    assert i18n.tr("Hello") == "Hallo"
    assert i18n.tr("Not translated") == "Not translated"


def test_placeholders_are_filled_and_a_broken_catalog_entry_cannot_crash(fake_catalog):
    fake_catalog("de", {"Ran {n}": "{n} gelaufen", "Bad {n}": "Kaputt {nn}"})
    assert i18n.tr("Ran {n}", n=3) == "3 gelaufen"
    assert i18n.tr("Bad {n}", n=3) == "Kaputt {nn}"  # a wrong placeholder shows the entry, never an exception


def test_floats_use_the_languages_decimal_separator(fake_catalog):
    fake_catalog("de", {})
    assert i18n.tr("{x:.1f} %", x=1.5) == "1,5 %"
    assert i18n.fmt_num(2.25, 2) == "2,25"
    i18n.set_language("ja")
    assert i18n.fmt_num(2.25, 2) == "2.25"


@pytest.mark.parametrize(
    "lang,cases",
    [
        ("en", {1: "one", 2: "other", 0: "other"}),
        ("de", {1: "one", 2: "other"}),
        ("ru", {1: "one", 2: "few", 5: "many", 11: "many", 21: "one", 22: "few", 25: "many", 1.5: "other"}),
        ("pl", {1: "one", 2: "few", 5: "many", 12: "many", 22: "few", 112: "many", 1.5: "other"}),
        (
            "ar",
            {0: "zero", 1: "one", 2: "two", 3: "few", 10: "few", 11: "many", 99: "many", 100: "other", 102: "other"},
        ),
        ("fr", {0: "one", 1: "one", 2: "other"}),
        ("pt", {0: "one", 1: "one", 2: "other"}),
        ("es", {1: "one", 2: "other", 0: "other"}),
        ("hi", {0: "one", 1: "one", 2: "other"}),
        ("bn", {0: "one", 1: "one", 2: "other"}),
        ("ja", {1: "other", 5: "other"}),
        ("zh_CN", {1: "other", 5: "other"}),
    ],
)
def test_cldr_plural_categories(lang, cases):
    for n, want in cases.items():
        assert plural.category(lang, n) == want, (lang, n)


def test_every_language_declares_the_categories_its_rules_can_return():
    for lang in LANGUAGES:
        seen = {plural.category(lang, n) for n in [*range(0, 200), 1.5, 1_000_000]}
        assert seen <= set(plural.CATEGORIES[lang]), (lang, seen)


def test_trn_picks_the_form_for_the_count(fake_catalog):
    fake_catalog(
        "ru", {"{n} run": {"one": "{n} запуск", "few": "{n} запуска", "many": "{n} запусков", "other": "{n} запуска"}}
    )
    assert [i18n.trn("{n} run", "{n} runs", n) for n in (1, 2, 5, 21)] == [
        "1 запуск",
        "2 запуска",
        "5 запусков",
        "21 запуск",
    ]
    i18n.set_language("en")
    assert i18n.trn("{n} run", "{n} runs", 1) == "1 run"
    assert i18n.trn("{n} run", "{n} runs", 3) == "3 runs"


def test_the_os_language_maps_to_one_of_the_twelve():
    assert match_os("de_AT") == "de" and match_os("pt-PT") == "pt" and match_os("pt_BR") == "pt"
    assert match_os("zh_CN") == "zh_CN" and match_os("zh-Hans-CN") == "zh_CN"
    assert match_os("zh_TW") == "en" and match_os("zh-Hant") == "en"  # no Traditional pack
    assert match_os("ar_SA") == "ar" and match_os("fil_PH") == "en" and match_os("C") == "en" and match_os("") == "en"


def test_system_follows_the_os_and_a_code_wins(monkeypatch):
    monkeypatch.setattr(i18n, "os_language", lambda: "pl")
    assert i18n.resolve("system") == "pl"
    assert i18n.resolve("fr") == "fr"
    assert i18n.resolve("klingon") == "pl"  # an unknown value behaves like "system"


def test_the_language_setting_defaults_to_system_and_persists():
    assert settings.DEFAULTS["language"] == "system"
    settings.save("language", "ar")
    assert settings.load()["language"] == "ar"
    settings.save("language", "system")


def test_the_dropdown_lists_each_language_in_its_own_name():
    names = [v[0] for v in LANGUAGES.values()]
    assert names == [
        "English",
        "中文（简体）",
        "हिन्दी",
        "Español",
        "Français",
        "Português",
        "Русский",
        "বাংলা",
        "日本語",
        "Polski",
        "Deutsch",
        "العربية",
    ]


def test_catalogs_are_valid_json_for_known_languages():
    for code in LANGUAGES:
        if code != "en" and (i18n.CATALOG_DIR / f"{code}.json").exists():
            assert isinstance(json.loads((i18n.CATALOG_DIR / f"{code}.json").read_text(encoding="utf-8")), dict)


def test_stored_text_is_shown_in_the_language_now_in_use(monkeypatch, tmp_path):
    cats = {
        "de": {"Left stick drifts {pct:.1f} %": "Linker Stick driftet {pct:.1f} %", "Centre kept": "Mitte behalten"},
        "pl": {"Left stick drifts {pct:.1f} %": "Lewy drążek dryfuje {pct:.1f} %", "Centre kept": "Środek zachowany"},
    }
    monkeypatch.setattr(i18n, "_load", lambda code: cats.get(code, {}))
    monkeypatch.setattr(i18n, "LANGUAGES", {"en": 0, "de": 0, "pl": 0})
    i18n._INDEX.clear()
    try:
        i18n.set_language("pl")
        assert i18n.tr_stored("Centre kept") == "Środek zachowany"  # stored in English
        assert i18n.tr_stored("Left stick drifts 2.5 %") == "Lewy drążek dryfuje 2.5 %"
        assert i18n.tr_stored("Mitte behalten") == "Środek zachowany"  # stored in German, shown in Polish
        assert i18n.tr_stored("Linker Stick driftet 2.5 %") == "Lewy drążek dryfuje 2.5 %"
        assert i18n.tr_stored("Something nobody translated") == "Something nobody translated"
        i18n.set_language("en")
        assert i18n.tr_stored("Linker Stick driftet 2.5 %") == "Left stick drifts 2.5 %"
        assert i18n.tr_stored("Centre kept") == "Centre kept"
    finally:
        i18n._INDEX.clear()
