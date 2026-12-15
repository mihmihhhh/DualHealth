> **RESOLVED 2026-12-15. Working log or brief for finished work; nothing in it is still open (checked against the code).**

# i18n extraction brief (stage 2): how to wrap strings

Worktree `~/side-projects/dualsense-health-wt/i18n`, branch `mac-i18n`. Work ONLY on the files you were assigned (other
workers edit the others at the same time). Never run `git add/commit/stash/checkout/reset`, never push, never touch
`~/side-projects/dualsense-health`. Use `DSH_DATA_DIR=$(mktemp -d)` for every run of the app or the tests.

## The API (src/dualsense_health/i18n/__init__.py; read it, 200 lines)
```python
from ...i18n import tr, trn, mark          # adjust the dots to the file's depth
tr("English source text")                  # the KEY is this exact literal; English output is unchanged
tr("Sticks drift {pct:.1f} % to the {side}", pct=x, side=s)   # placeholders: str.format syntax, kwargs
trn("{n} run", "{n} runs", n)              # counts; key = the singular. {n} is filled automatically
mark("text")                               # returns the text unchanged: tags a constant for extraction
i18n.fmt_datetime(ts, "d MMM HH:mm")       # month/day names in the language (Qt patterns), Western digits
i18n.fmt_num(x, 1)                         # decimal separator of the language
```

## Rules
1. **The first argument of tr/trn/mark must be a plain string literal** (adjacent literals "a" "b" are fine; no f-string,
   no `+`, no variable). The extractor and the tests read it with `ast`. English output must stay **byte-identical**
   (tests assert exact English words).
2. **f-strings become templates**: `f"{n} of {m} done"` -> `tr("{n} of {m} done", n=n, m=m)`. Keep format specs in the
   placeholder (`{x:.1f}`), pass floats as floats (the language's decimal separator is applied automatically), and give
   placeholders meaningful names. Do not pre-format numbers into strings when you can avoid it.
3. **Counts**: `"s" if n != 1 else ""` tricks and "1 time / 3 times" become `trn(one, other, n)`.
4. **Whole sentences, never glued fragments.** A sentence assembled from pieces (`"a " + x + " b"`, `" ".join(...)`) must
   become one template with placeholders, because word order differs per language. Joining independent finished
   sentences/lines with " " or "\n" is fine (each one tr'd on its own). A word that is a *value* inserted into a
   sentence (a stick name, a transport) should itself be tr'd where it is chosen, then passed in.
5. **Do wrap**: labels, buttons, pills, chips, tooltips, accessible names/descriptions, menu items, placeholders, window
   titles, dialogs (ask(...)), toasts and status lines, FAQ answers, notices, sheets, test instructions, chart
   legends/axis words painted with drawText, verdict words, finding text, advice, "why" lines, issue descriptions,
   light-cue words, Help text, messages returned by diagnostics that the UI shows.
6. **Do NOT wrap**: log messages (`log.info(...)`), exception messages nobody sees, internal keys / ids / dict keys,
   `setObjectName`, stylesheet text, file names, paths, URLs, env vars, struct/protocol names, strings compared with
   `==`/`in` in code, JSON keys, anything persisted to disk that is later re-displayed (translate at display time, not
   at write time: if a stored string is displayed, wrap where it is displayed). **Product and brand names stay inside the
   strings untranslated**: DualHealth, DualSense, PlayStation, Xbox, Steam, HidHide, ViGEmBus, Bluetooth, USB, Windows,
   macOS, Create, Options, L1/R1/L2/R2, ✕ ○ △ □, PS.
7. **Identity vs display**: if a string is both an id and shown (page names in `PAGES`, section names, verdict codes
   like "good"/"watch", transport names), keep the English id for code and translate at the display point:
   `tr(name)` where it is painted/set. Add `mark("...")` on the constant if it is only ever shown through a variable,
   so the extractor still sees it: `NAMES = {"a": mark("Alpha")}` then `tr(NAMES[k])` where shown. Single words count
   ("Edit", "Sticks", "Light cues").
8. **Module-level constants** may be `X = tr("...")` (the language is fixed per process, chosen before the UI is built)
   *unless* the text is also used as an id. Data tables (FAQ entries, issue sources, effect names): wrap each
   user-visible string inside the table with tr()/mark().
9. **`.upper()` / `.lower()` / `.capitalize()`** apply to the translated text: `tr("Light cues").upper()`. Never
   upper-case English and then look it up. If code lower-cases a *sentence fragment* to splice it in mid-sentence,
   restructure (rule 4).
10. **Markup**: HTML inside strings (`<b>`, `<p>`, `<br>`) may stay in the translatable text when it is short; prefer
    keeping tags outside when easy. Placeholders may sit inside tags. Entities stay as written.
11. **Dates and numbers**: replace `strftime("%b"/"%a"/"%B")` month/day names with `i18n.fmt_datetime(ts, "d MMM")`
    style Qt patterns; times `HH:mm`. Do not change numeric/ISO formats that are data (file names, logs).
12. Strings shown in several places: wrap each occurrence with the identical literal (one catalog key).
13. Do not change layouts, behaviour, names, or comments beyond what wrapping needs. Keep lines <= 120 columns; add the
    import near the other relative imports. No emoji or typographic changes to English text.
14. A local variable or parameter already named `tr` (or `trn`, `mark`) would shadow the function: rename that variable.
15. A comment that explains a quirk of the English text needs no change.

## Verify (every file you touch)
- `uv run python -c "import dualsense_health.<module>"` imports.
- `uv run python tools/i18n_unwrapped.py <your ui files>` -> drive it toward 0. For a literal that must stay, do not
  edit the allow file; list `file|snippet|reason` in your final reply.
- `uv run python tools/i18n_extract.py | head -1` counts messages (all workers share it, so it moves).
- Run the tests that cover your files (grep `tests/` for a quoted UI string of your file to find them). Slow, avoid:
  `tests/test_sizes.py`. Known failures on this branch, ignore: `test_the_usb_bluetooth_answer_fits_a_default_window`,
  `test_every_licence_text_is_found_for_the_build`, 2x `test_bt_polish_traps` (getwindowsversion on macOS).
- A pseudo-language smoke: `DSH_LANGUAGE=pseudo` wraps every translated string in ⟦ ⟧ (stage 5 uses it to find
  unwrapped text); the app/pages must still import and build under it.

## Final reply (short, under 25 lines)
Files done, number of tr/trn/mark call sites added, what you deliberately did NOT wrap and why, allow-list lines
proposed, test results, anything risky (glued fragments you could not restructure, stored text that is shown later).
