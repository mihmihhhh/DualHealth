"""CLDR plural categories for the app's 12 languages (no dependency: the rules are a few lines each).

`category(lang, n)` returns one of zero / one / two / few / many / other. A float with a fraction is `other`
everywhere (CLDR's v != 0 rows); a whole-valued float counts as its integer.
"""

from __future__ import annotations


def _split(n) -> tuple[int, bool]:
    """(integer part, has a visible fraction)."""
    if isinstance(n, float):
        if n != int(n):
            return abs(int(n)), True
        n = int(n)
    return abs(int(n)), False


def _slavic_few(i: int) -> bool:
    return 2 <= i % 10 <= 4 and not 12 <= i % 100 <= 14


def category(lang: str, n) -> str:
    i, frac = _split(n)
    if lang in ("ja", "zh_CN"):
        return "other"
    if lang == "ar":
        if frac:
            return "other"
        if i == 0:
            return "zero"
        if i == 1:
            return "one"
        if i == 2:
            return "two"
        if 3 <= i % 100 <= 10:
            return "few"
        if 11 <= i % 100 <= 99:
            return "many"
        return "other"
    if lang == "ru":
        if frac:
            return "other"
        if i % 10 == 1 and i % 100 != 11:
            return "one"
        if _slavic_few(i):
            return "few"
        return "many"
    if lang == "pl":
        if frac:
            return "other"
        if i == 1:
            return "one"
        if _slavic_few(i):
            return "few"
        return "many"
    if lang in ("hi", "bn"):
        return "one" if i == 0 or (not frac and i == 1) else "other"
    if lang in ("fr", "pt"):
        if i in (0, 1):
            return "one"
        if i != 0 and i % 1_000_000 == 0 and not frac:
            return "many"
        return "other"
    if lang == "es":
        if i == 1 and not frac:
            return "one"
        if i != 0 and i % 1_000_000 == 0 and not frac:
            return "many"
        return "other"
    # en, de: one is exactly 1
    return "one" if i == 1 and not frac else "other"


# the categories each language's catalog must supply for a plural message
CATEGORIES = {
    "en": ("one", "other"),
    "de": ("one", "other"),
    "zh_CN": ("other",),
    "ja": ("other",),
    "hi": ("one", "other"),
    "bn": ("one", "other"),
    "es": ("one", "many", "other"),
    "fr": ("one", "many", "other"),
    "pt": ("one", "many", "other"),
    "ru": ("one", "few", "many", "other"),
    "pl": ("one", "few", "many", "other"),
    "ar": ("zero", "one", "two", "few", "many", "other"),
}
