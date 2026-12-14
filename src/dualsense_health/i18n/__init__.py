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
import re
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
    "bidi",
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
_rtl = False  # the language in use is right-to-left: tr() isolates its Latin/number runs (see bidi())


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
    global _lang, _catalog, _rtl
    _lang = resolve(code)
    _catalog = _load(_lang)
    _rtl = is_rtl(_lang)
    _formatter_cache.clear()
    return _lang


def current() -> str:
    if _lang is None:
        set_language(setting())
    return _lang  # type: ignore[return-value]


def rtl() -> bool:
    return is_rtl(current())


def apply_direction(app) -> None:
    """Mirror the whole interface for a right-to-left language (Arabic): layouts, alignment of text, menus. Painted
    widgets that draw their own geometry read `widget.isRightToLeft()`; physical things (the 3D controller, stick
    plots, the time axis of charts) do not mirror (docs in i18n/README.md)."""
    from PySide6.QtCore import Qt

    app.setLayoutDirection(Qt.LayoutDirection.RightToLeft if rtl() else Qt.LayoutDirection.LeftToRight)


def visual(items):
    """Items that stand for physical left and right (two sticks, L2 and R2) in the order a layout must add them so
    they stay where the controller has them: a mirrored (RTL) layout adds right-to-left, so the order is reversed."""
    return tuple(reversed(items)) if rtl() else tuple(items)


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


# ---------------------------------------------------------------------------------------------- bidi
LRI, PDI = "\u2066", "\u2069"  # left-to-right isolate / pop directional isolate: zero width, no visible mark
_SKIP = re.compile(r"(<[^>]*>|&#?\w+;)")  # HTML tags and entities are never touched
# a left-to-right run inside Arabic text: Latin words, numbers, units, ranges ("360 Hz", "80–90%", "L1 / R1", "17 MB")
_LTR_RUN = re.compile(r"[A-Za-z0-9][A-Za-z0-9 .,:/%+\-–×²°]*[A-Za-z0-9%°]|[A-Za-z0-9]")


@lru_cache(maxsize=8192)
def _isolate(text: str) -> str:
    return "".join(part if i % 2 else _LTR_RUN.sub(lambda m: LRI + m.group() + PDI, part)
                   for i, part in enumerate(_SKIP.split(text)))


def bidi(text: str) -> str:
    """In a right-to-left language, wrap each left-to-right run (numbers with units, ranges, product names) in an
    isolate so it keeps its own order: without it "360 Hz" shows as "Hz 360" and "80–90%" as "90–80%" in Arabic text.
    The text is unchanged in every other language. `tr_stored` strips these marks again before it looks a text up."""
    current()  # makes sure the language (and so _rtl) is set
    return _isolate(text) if _rtl else text


def strip_bidi(text: str) -> str:
    return text.replace(LRI, "").replace(PDI, "") if (LRI in text or PDI in text) else text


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
    return _isolate(out) if _rtl else out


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
                out = _format(got, fmt)
                return _isolate(out) if _rtl else out
    return _format(one if category("en", n) == "one" else other, fmt)


_SPEC = re.compile(r"\{(\w+)[^}]*\}")
_INDEX: dict = {}


def _compile(template: str):
    """A message template to a regex that captures its placeholders (None when it has none to capture)."""
    pattern, pos = "", 0
    for m in _SPEC.finditer(template):
        pattern += re.escape(template[pos:m.start()]) + f"(?P<{m.group(1)}>.+?)"
        pos = m.end()
    if not pos:
        return None
    try:
        return re.compile(pattern + re.escape(template[pos:]) + r"\Z", re.S)
    except re.error:
        return None


def _index() -> dict:
    """What tr_stored needs, built once from every catalog: the English keys, their regexes, and the same for the
    translated texts (so text stored in German can be shown in Polish, or English)."""
    if not _INDEX:
        keys, key_rx, rev_exact, rev_rx = set(), [], {}, []
        for code in LANGUAGES:
            if code == DEFAULT:
                continue
            for key, val in _load(code).items():
                if not isinstance(val, str):
                    continue
                keys.add(key)
                if val not in rev_exact:
                    rev_exact[val] = key
                if "{" in val and (rx := _compile(val)):
                    rev_rx.append((len(_SPEC.sub("", val)), rx, key))
        for key in keys:
            if "{" in key and (rx := _compile(key)):
                key_rx.append((len(_SPEC.sub("", key)), rx, key))
        # the most specific template first: the one with the most fixed text ("{name} is bouncing" before the generic
        # "{name} {value}", which would match anything of two words)
        key_rx = [(rx, k) for _n, rx, k in sorted(key_rx, key=lambda t: -t[0])]
        rev_rx = [(rx, k) for _n, rx, k in sorted(rev_rx, key=lambda t: -t[0])]
        _INDEX.update(keys=keys, key_rx=key_rx, rev_exact=rev_exact, rev_rx=rev_rx)
    return _INDEX


def _translate_value(value: str) -> str:
    """A value captured from stored text ('LEFT', 'Left', 'Speaker'): translated when the catalog knows the word."""
    if current() in (DEFAULT, PSEUDO):
        return value
    for cand, shape in ((value, str), (value.capitalize(), str.upper if value.isupper() else str)):
        got = _catalog.get(cand)
        if isinstance(got, str) and got:
            return shape(got)
    return value


def tr_stored(text: str) -> str:
    """`_tr_stored` for the marks `tr` leaves in right-to-left text: they are taken off before the lookup (text saved
    in Arabic carries them) and put on again for the screen."""
    return bidi(_tr_stored(strip_bidi(text))) if text else text


def _tr_stored(text: str) -> str:
    """Show text that was stored earlier (a known issue's title, a saved event) in the language now in use.
    It may be English or the language of the day it was written (the setting can change in between): the English
    source is found by an exact hit or by a template whose placeholders match the stored values, then translated
    again. Unknown text comes back unchanged."""
    if not text:
        return text
    lang = current()
    if lang == PSEUDO:
        return "⟦" + text + "⟧"
    idx = _index()
    key, groups = None, {}
    if text in idx["keys"]:
        key = text
    elif text in idx["rev_exact"]:
        key = idx["rev_exact"][text]
    else:
        for rx, k in (*idx["key_rx"], *idx["rev_rx"]):
            m = rx.match(text)
            if m:
                key, groups = k, m.groupdict()
                break
    if key is None:
        return text
    groups = {k: _translate_value(v) for k, v in groups.items()}
    tpl = key if lang == DEFAULT else _catalog.get(key)
    if not isinstance(tpl, str) or not tpl:
        tpl = key
    try:
        return _SPEC.sub(lambda g: "{" + g.group(1) + "}", tpl).format(**groups) if groups else tpl
    except (KeyError, IndexError, ValueError):
        return text


def store(text: str, /, **fmt) -> str:
    """English text for something that is saved and shown later (a known issue's title): always English, so the
    record does not depend on the language of the day; `tr_stored()` translates it when it is shown."""
    return _format(text, fmt)


def lower(text: str) -> str:
    """A translated name set inside a sentence: lower-cased where that is right (not German nouns, no case in
    Arabic/Hindi/Bengali/CJK, where lower() changes nothing anyway)."""
    return text if current() == "de" else text.lower()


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
