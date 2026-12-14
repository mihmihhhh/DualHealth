"""Language pack: `tr("English source text", **fmt)` and `trn(one, other, n)`.

* The key is the English source string, so a missing translation falls back to English by itself and the English
  UI is byte-identical to before.
* Catalogs are plain JSON, `catalogs/<code>.json`: `{"English text": "Translation"}`; a plural message maps to
  `{"one": ..., "few": ..., ...}` with CLDR categories (see plural.py). Placeholders are `{name}` (str.format).
* No Qt needed to translate; Qt is only touched by the locale helpers (numbers, dates), lazily.
* The language is `settings.language` ("system" follows the OS if it is one of the 12). It is read once, at the
  first lookup; changing it takes effect after a restart (see ui/pages/settings_page.py).
* `mark("text")` returns the text unchanged: it tags a module-level constant for extraction; the text is looked up
  with `tr(CONSTANT)` where it is shown.
"""

from __future__ import annotations

import json
import os
import string
import unicodedata
from functools import lru_cache
from pathlib import Path

from .languages import DEFAULT, LANGUAGES, is_rtl, match_os
from .plural import CATEGORIES, category

__all__ = [
    "CATEGORIES",
    "DEFAULT",
    "LANGUAGES",
    "category",
    "current",
    "fmt_datetime",
    "fmt_num",
    "is_rtl",
    "mark",
    "match_os",
    "resolve",
    "rtl",
    "set_language",
    "tr",
    "trn",
]

CATALOG_DIR = Path(__file__).with_name("catalogs")
CTX_SEP = "\u0004"  # gettext's separator: key "context<EOT>text" for the rare identical-English, different-meaning case
PSEUDO = "pseudo"  # test-only language: every translated string comes back wrapped in ⟦ ⟧ so unwrapped text shows

_lang: str | None = None
_catalog: dict = {}


# ---------------------------------------------------------------------------------------------- the language


def os_language() -> str:
    """The OS locale mapped to one of the 12 (else English)."""
    name = ""
    try:
        from PySide6.QtCore import QLocale

        name = QLocale.system().name()
    except Exception:  # noqa: BLE001 - no Qt: the environment says it
        name = os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or ""
    return match_os(name.split(".")[0])


def resolve(setting: str) -> str:
    """A `settings.language` value ("system" or a code) to a code of the 12."""
    if setting == PSEUDO:
        return PSEUDO
    if setting in LANGUAGES:
        return setting
    return os_language()


def setting() -> str:
    env = os.environ.get("DSH_LANGUAGE")  # tools and tests pin a language without touching settings.json
    if env:
        return env
    try:
        from ..monitor import settings

        return str(settings.load().get("language", "system"))
    except Exception:  # noqa: BLE001 - an unreadable settings file must never stop the app speaking
        return "system"


def _load(code: str) -> dict:
    if code in (DEFAULT, PSEUDO):
        return {}
    try:
        return json.loads((CATALOG_DIR / f"{code}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def set_language(code: str) -> str:
    """Use `code` ("system" resolves). Returns the code in use. Module-level text read earlier stays as it was, so
    the app sets this before the UI is built (and a language change asks for a restart)."""
    global _lang, _catalog
    _lang = resolve(code)
    _catalog = _load(_lang)
    _formatter_cache.clear()
    return _lang


def current() -> str:
    if _lang is None:
        set_language(setting())
    return _lang  # type: ignore[return-value]


def rtl() -> bool:
    return is_rtl(current())


def locale_name() -> str:
    return LANGUAGES.get(current(), LANGUAGES[DEFAULT])[1]


# ---------------------------------------------------------------------------------------------- formatting


def _digits_to_ascii(s: str) -> str:
    """Western digits everywhere (decision recorded in i18n/README.md): painted numbers, charts and tests stay
    consistent, and Arabic/Bengali users read Latin digits in app UIs every day."""
    if s.isascii():
        return s
    return "".join(str(unicodedata.digit(c)) if c.isdigit() and not c.isascii() else c for c in s)


def decimal_point() -> str:
    return _decimal_point(current())


@lru_cache(maxsize=16)
def _decimal_point(code: str) -> str:
    if code in (DEFAULT, PSEUDO, "zh_CN", "ja", "hi", "bn"):
        return "."
    return {"ar": "٫", "de": ",", "es": ",", "fr": ",", "pt": ",", "ru": ",", "pl": ","}.get(code, ".")


_formatter_cache: dict = {}


class _Formatter(string.Formatter):
    """str.format, except a float comes out with the language's decimal separator ('1,5' in German)."""

    def format_field(self, value, format_spec):
        s = super().format_field(value, format_spec)
        if isinstance(value, float):
            point = decimal_point()
            if point != ".":
                s = s.replace(".", point)
        return s


_FMT = _Formatter()


def _format(text: str, fmt: dict) -> str:
    if not fmt:
        return text
    try:
        return _FMT.vformat(text, (), fmt)
    except (KeyError, IndexError, ValueError):
        return text


# ---------------------------------------------------------------------------------------------- lookup


def _lookup(key: str):
    return _catalog.get(key)


def tr(text: str, /, _ctx: str | None = None, **fmt) -> str:
    """Translate `text` (the English source). `{name}` placeholders are filled from `fmt`."""
    lang = current()
    if lang == DEFAULT:
        return _format(text, fmt)
    if lang == PSEUDO:
        return "⟦" + _format(text, fmt) + "⟧"
    got = _catalog.get(_ctx + CTX_SEP + text) if _ctx else None
    if got is None:
        got = _catalog.get(text)
    if not isinstance(got, str) or not got:
        got = text
    out = _format(got, fmt)
    if out is got and not fmt:
        return got
    return out


def trn(one: str, other: str, n, /, **fmt) -> str:
    """A message with a count. `one`/`other` are the English singular and plural (both may use `{n}`); the key is
    `one`. A catalog entry is `{"one": ..., "other": ...}` with the language's CLDR categories."""
    lang = current()
    fmt["n"] = n
    if lang == PSEUDO:
        return "⟦" + _format(one if category("en", n) == "one" else other, fmt) + "⟧"
    if lang != DEFAULT:
        forms = _catalog.get(one)
        if isinstance(forms, dict):
            cat = category(lang, n)
            got = forms.get(cat) or forms.get("other")
            if isinstance(got, str) and got:
                return _format(got, fmt)
    return _format(one if category("en", n) == "one" else other, fmt)


def mark(text: str) -> str:
    """Tag a constant for extraction; translate it where it is shown with `tr(CONSTANT)`."""
    return text


# ---------------------------------------------------------------------------------------------- numbers, dates


def fmt_num(x, decimals: int = 0) -> str:
    """A number with the language's decimal separator and Western digits, no thousands separator."""
    s = f"{x:.{decimals}f}"
    p = decimal_point()
    return s.replace(".", p) if p != "." else s


@lru_cache(maxsize=16)
def _qlocale(code: str):
    from PySide6.QtCore import QLocale

    return QLocale(LANGUAGES.get(code, LANGUAGES[DEFAULT])[1])


def fmt_datetime(ts: float, pattern: str) -> str:
    """A local timestamp in a Qt date/time pattern ('d MMM', 'HH:mm', 'ddd d MMM'), names in the language, digits
    Western. Falls back to English names without Qt."""
    import time as _t

    try:
        from PySide6.QtCore import QDate, QDateTime, QTime

        tm = _t.localtime(ts)
        dt = QDateTime(QDate(tm.tm_year, tm.tm_mon, tm.tm_mday), QTime(tm.tm_hour, tm.tm_min, tm.tm_sec))
        code = current()
        return _digits_to_ascii(_qlocale(DEFAULT if code == PSEUDO else code).toString(dt, pattern))
    except Exception:  # noqa: BLE001
        return _t.strftime("%d %b %H:%M", _t.localtime(ts))
