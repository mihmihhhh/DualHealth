# DualHealth language pack

12 languages: English (source), 中文（简体）, हिन्दी, Español, Français, Português (Brazilian wording), Русский, বাংলা, 日本語,
Polski, Deutsch, العربية (right-to-left).

## Layer
- `tr("English text", **fmt)`, `trn("{n} run", "{n} runs", n)`, `mark("text")` (tag a constant, translate where shown),
  `store("{name} stick drifts", name=n)` (always-English text that is saved; `tr_stored()` translates it when shown).
- The key is the English source string: a missing entry falls back to English and the English UI is byte-identical.
- Catalogs: `catalogs/<code>.json` `{"English": "Translation"}`; a plural entry is `{"one": ..., "few": ...}` with the
  language's CLDR categories (`plural.py`; ru/pl: one few many other, ar: zero one two few many other, es/fr/pt: one
  many other, en/de/hi/bn: one other, ja/zh_CN: other).
- Placeholders are `str.format` names. A float placeholder gets the language's decimal separator (`1,5` in German).
- Why JSON, not .po/QTranslator: no compile step or dependency, works in Qt-free modules (health/, diagnostics/), plain
  data for translators and tests. Extraction = `ast` over `tr/trn/mark/store` (extract.py); the catalog tests read it.

## Language setting
`settings.language` = "system" (default; the OS language if it is one of the 12, else English) or a code. Settings ▸
Language is a glass dropdown (each language in its own name). The choice is saved at once and applies after a restart:
page text is built once at start, module-level tables are translated at import, and the hub, 10 pages and the shell
would all need rebuilding. `DSH_LANGUAGE` pins a language for tools/tests (`pseudo` wraps every translated string in ⟦ ⟧).

## Numbers and dates
Western digits (0-9) in every language, Arabic and Bengali included: painted numbers, charts, key caps and the tests
stay consistent and these users read Latin digits in app UIs daily. Decimal separators follow the language; month and
day names come from `QLocale` (`i18n.fmt_datetime`).

## Right-to-left (Arabic)
`i18n.apply_direction(app)` sets Qt's layout direction. Mirrored: navigation, columns, button rows, progress, chips,
text alignment (painted text with Left/Right alignment flips by itself in Qt). NOT mirrored, because they are physical:
the 3D controller, stick plots, the L/R pairs (items are added in `i18n.visual()` order), controller button glyphs and
the **time axis of charts: older stays on the left**, as in Arabic apps' charts. Letter-spacing is switched off for
Arabic, Hindi and Bengali (tracking breaks joined/stacked letters).

## Fonts
Hind (Latin + Devanagari) first, bundled IBM Plex Sans for Cyrillic, then per-platform system fonts per language
(`ui/theme.py: SYSTEM_FONTS`): PingFang SC / Microsoft YaHei UI, Hiragino Sans / Yu Gothic UI, Kohinoor Devanagari /
Bangla / Nirmala UI, Geeza Pro / Segoe UI.

## Tools
`tools/i18n_extract.py` (counts, coverage, `--todo`), `tools/i18n_merge.py` (validate + merge), `tools/i18n_unwrapped.py`,
`tools/i18n_audit.py` (fit audit + pseudo-language), `tools/i18n_sheets.py` (contact sheets). `glossary.md`: per-language
terms. Not translated: `health/report.py` (the exported HTML report).
