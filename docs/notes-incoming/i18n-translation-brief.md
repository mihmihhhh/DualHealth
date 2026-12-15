> **RESOLVED 2026-12-15. Working log or brief for finished work; nothing in it is still open (checked against the code).**

# i18n translation brief (stage 3)

Worktree `~/side-projects/dualsense-health-wt/i18n` (branch mac-i18n). You translate the UI of **DualHealth**, a calm
desktop app that checks the health of a PlayStation DualSense controller, into ONE language. You only write files for
your language; never run git add/commit/stash, never push, never touch `~/side-projects/dualsense-health`.

## Inputs and outputs
- Source list: `tools/_i18n_todo/<code>.json` (made by `uv run python tools/i18n_extract.py --todo <code>`): an object
  of `"English source": "English source"` (plural entries: `"one-form": {"one": ..., "other": ...}`). Read it in ranges
  of <=150 lines (`read` with offset/limit). Never print the whole file in a shell.
- Write translations in chunks of ~120 keys to `/tmp/dsh-i18n-<code>/chunk-NN.json` (same keys, translated values),
  then merge each chunk: `uv run python tools/i18n_merge.py <code> /tmp/dsh-i18n-<code>/chunk-NN.json | tail -20`.
  The merge tool REJECTS an entry with wrong/missing placeholders, wrong plural categories, changed HTML tags or a lost
  product name, and prints why; fix those and merge again. It warns when a short UI string grew by more than 40 %.
- `uv run python tools/i18n_merge.py <code> --check` shows what is still missing. Finish with 0 missing, 0 invalid.
- Also write the glossary for your language: `src/dualsense_health/i18n/glossary/<code>.md` (about 40-60 lines): the
  address form chosen, the fixed terms (stick, trigger, drift, deadzone, haptics, calibration, battery, checkup,
  history, known issue, controller, ...), how the controller buttons are named, any rule you applied.
- Read the app's copy rules first: the English strings are short, plain, calm, sentence case, no exclamation marks, no
  hype. Keep that voice in your language. Read `docs/PROJECT_NOTES.md` lines around "Copy" only if you need context
  (it is huge, never read it whole).

## Rules
1. **Natural, not literal.** Write what a native speaker of a polished product would write. Calm, concise, plain.
2. **SHORT.** UI space is tight (pills, chips, one-line rows, the nav menu). Prefer the shortest natural phrasing,
   especially German and Polish (compound words are fine, but not longer than needed); keep every short English string
   (<= 28 chars) at most ~1.3x its length (CJK: shorter than English). A text that is a button/label must stay one line.
3. **Placeholders** like `{n}`, `{pct:.1f}`, `{name}` must be copied EXACTLY (same names, same format spec) and may be
   moved to where the grammar wants them. HTML tags (`<b>`, `<p>`, `<br>`) stay as written. `\n` stays a line break.
   Keep `{{`/`}}` doubled braces. Do not translate anything inside `{...}`.
4. **Plurals**: give exactly the categories listed in the merge tool's message for your language (CLDR): en/de/hi/bn:
   one, other; es/fr/pt: one, many, other; ru/pl: one, few, many, other; ar: zero, one, two, few, many, other;
   ja/zh_CN: other only. `many` for es/fr/pt is the "millions" form: reuse the `other` wording ("de ...").
   For a language that has no plural distinction (ja, zh_CN) one `other` form is enough.
5. **Product names stay as written**: DualHealth, DualSense, PlayStation, Xbox, Steam, HidHide, ViGEmBus, Bluetooth,
   USB, Windows, macOS/Mac. Buttons the controller prints stay: ✕ ○ △ □, L1 L2 R1 R2, PS, Create, Options (use the
   official local PlayStation naming only where you are sure it exists, e.g. the localized names Sony prints for the
   touchpad, adaptive triggers, the Create button; if unsure keep the English word). Units/abbreviations: ms, Hz, %, mm,
   dB, mA stay. Key names: Ctrl, Esc, Enter, Tab, ⌘ stay as written.
6. **Sentence case** where the script has case; no ALL CAPS unless the English has it (the app uppercases some labels
   itself). Keep final punctuation style of the language (… stays …; use native quotes/spaces where normal: French
   uses a non-breaking space before ? ! : ; and « »; do use U+00A0 there).
7. **Address form**: choose one and keep it everywhere (informal "you" where the language's modern apps use it:
   es tú, de du, pl bezosobowo/short, fr vous, ru вы, pt você, ja です/ます, zh 你/省略, hi आप, bn আপনি, ar neutral
   MSA with masculine singular address or impersonal phrasing). Write it in the glossary.
8. **Consistency**: the same English term always gets the same translation (stick, trigger, haptics, calibration,
   deadzone, drift, checkup, ...). Decide each in your glossary first (step 1 of your work) and then apply it.
9. **Do not translate**: file names, paths, URLs, code-ish tokens, the exact tokens inside `{}`.
10. **Digits** stay Western (0-9) in every language including Arabic and Bengali. Decimal separator is applied by the
    app (`{x:.1f}` becomes `1,5` in German): never write the separator yourself inside a placeholder.
11. **Arabic (ar)**: right-to-left. Do not insert directional marks around placeholders unless a sentence mixes Latin
    product names with numbers in a way that scrambles (then a RLM U+200F after the Latin run is acceptable). Keep
    Arabic copy short.
12. **Context** is in the source: if a string is ambiguous ("Light", "Open", "Reset", "Test") grep
    `src/dualsense_health` for the exact literal to see where it is used (`rg -n -F '"Light"' src`), and translate for
    that role (verb on a button vs noun in a heading).
13. Never invent facts; the English says what the app does; translate the claim as it is (some are tested to be
    true: privacy, "nothing is sent anywhere", what the Xbox translator does).

## Final reply (under 15 lines)
Count merged, any strings you kept English on purpose (and why), the address form and 3-5 key terms, anything an
English-speaking reviewer should double-check, the glossary path, and the final `--check` line.
