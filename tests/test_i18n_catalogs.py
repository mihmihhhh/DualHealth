"""Every extracted string is in every catalog, with the same placeholders and markup, and nothing stale is left."""

import json
import re

import pytest

from dualsense_health.i18n import CATALOG_DIR, extract
from dualsense_health.i18n.languages import LANGUAGES
from dualsense_health.i18n.plural import CATEGORIES

CODES = [c for c in LANGUAGES if c != "en"]
MSGS = extract.messages()
PROTECTED = [
    "DualHealth",
    "DualSense",
    "PlayStation",
    "Xbox",
    "Steam",
    "HidHide",
    "ViGEmBus",
    "Bluetooth",
    "USB",
    "Windows",
    "macOS",
    "Mac",
]
TAG = re.compile(r"</?[a-zA-Z][^>]*>")


def _catalog(code):
    return json.loads((CATALOG_DIR / f"{code}.json").read_text(encoding="utf-8"))


def _texts(value):
    return list(value.values()) if isinstance(value, dict) else [value]


def test_there_is_something_to_translate():
    assert len(MSGS) > 1000, len(MSGS)


@pytest.mark.parametrize("code", CODES)
def test_the_catalog_has_every_string(code):
    cat = _catalog(code)
    missing = [k for k in MSGS if k not in cat]
    assert not missing, f"{code}: {len(missing)} missing, e.g. {missing[:3]}"


@pytest.mark.parametrize("code", CODES)
def test_nothing_stale_or_empty(code):
    cat = _catalog(code)
    stale = [k for k in cat if k not in MSGS]
    assert not stale, f"{code}: {len(stale)} stale keys, e.g. {stale[:3]}"
    empty = [k for k, v in cat.items() if not all(isinstance(t, str) and t.strip() for t in _texts(v))]
    assert not empty, f"{code}: empty translations, e.g. {empty[:3]}"


@pytest.mark.parametrize("code", CODES)
def test_plural_messages_carry_the_languages_categories(code):
    cat = _catalog(code)
    for key, m in MSGS.items():
        if m.plural:
            forms = cat[key]
            assert isinstance(forms, dict) and set(forms) == set(CATEGORIES[code]), (code, key, forms)
        else:
            assert isinstance(cat[key], str), (code, key)


@pytest.mark.parametrize("code", CODES)
def test_placeholders_match_the_english(code):
    cat = _catalog(code)
    bad = []
    for key, m in MSGS.items():
        for text in _texts(cat[key]):
            got = extract.placeholders(text)
            want = m.placeholders
            if (got != want) if not m.plural else not (got <= want):
                bad.append((key, text, sorted(want), sorted(got)))
    assert not bad, f"{code}: {len(bad)} placeholder mismatches, e.g. {bad[:2]}"


@pytest.mark.parametrize("code", CODES)
def test_markup_and_product_names_survive(code):
    cat = _catalog(code)
    bad = []
    for key, m in MSGS.items():
        for text in _texts(cat[key]):
            if sorted(TAG.findall(text)) != sorted(TAG.findall(key)) and not m.plural:
                bad.append(("markup", key, text))
            for name in PROTECTED:
                if re.search(rf"\b{name}\b", key) and name not in text and not m.plural:
                    bad.append((name, key, text))
    assert not bad, f"{code}: {len(bad)}, e.g. {bad[:2]}"
