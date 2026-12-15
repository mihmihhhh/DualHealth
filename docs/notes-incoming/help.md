> **RESOLVED 2026-12-15. Help has its own line spacing; PROSE_LINE is now 118 and the page-actions check uses isinstance.**

# Help & FAQ fix round (area `help`), 2026-12-13

- Owner readability (all Help text): answers/steps/detail → `help_prose()` (games_check.py), paragraphs and numbered
  steps, shared 560 px measure, glyph column + answer share one left edge, equal gaps between questions and after an
  open answer → `tests/test_fix_help_readability.py::test_faq_answers_are_prose_with_paragraphs_and_a_shared_left_edge`,
  shots `faq_*`, `row_*`.
- N-13 pairing steps once: `diagnose()` no longer embeds them; the page prints `pairing_steps()` once (no "For Bluetooth:"
  doubling) → `test_pairing_steps_are_shown_once`, `off_row2_*`.
- P2-14 (Help): connection and games rows say good / worth a look / needs attention / info next to the dot
  (`StateRow`) → `test_connection_rows_say_the_state_in_words`.
- P2-10 restart: `ask("Restart the controller?")` names the lost temporary calibration and how it comes back; "The
  controller is back." on reconnect; 20 s fallback line → `test_restart_asks_first_and_says_when_it_is_back`.
- P3-7 primaries: corner "Run check" removed; each row has its own primary ("Check connection", "Check this
  computer", "Reset triggers and vibration", "Restart controller", "Check charging"); rows open by keyboard
  → `test_each_row_has_its_own_primary_and_no_corner_action`, `test_rows_open_from_the_keyboard_and_the_check_runs_from_its_row`.
- P3-12 (Help): charge test shows "Checking… 14 s" on its button (fixed width, no jump) → `test_charge_test_counts_down`.
- P2-11/12/13 wording: "updates/s" → "updates a second", "voice-coil actuators" → "precise vibration units", "Charging
  test · 15 s" → "Check charging", states in words, "Run check" → "Check connection".
- Brief rules 4/5 (extra): one-off results fade after ~6 s and clear on page show; Reset/Restart/Check charging are
  disabled with a reason when no controller is connected → `test_one_off_messages_fade_and_clear`,
  `test_controls_say_why_before_the_click`.
- Existing test edited: `tests/test_games_check.py` reads the prose status via `accessibleDescription()` (rich text
  escapes the apostrophe in "can't").

Not done / for the lead
- `common.PROSE_LINE = 150` renders far too loose in Hind (font metrics height is already 1.64 em, so 150 % ≈ 2.4 em per
  line and a paragraph gap no longer reads as a gap). Help uses its own `HELP_LINE = 105`, `HELP_GAP = 14`
  (games_check.py). Consider lowering `PROSE_LINE` to ~105 for every page.
- `main_window` reads `getattr(page, "actions", None) or QWidget()`; `QWidget.actions` is a method, so a page with no
  corner action must set `self.actions = QWidget()` (done in troubleshoot.py). Cleaner: check `isinstance(x, QWidget)`.
- Test harness: `deleteLater` widgets stay painted under `processEvents`, so removed rows are hidden first.
