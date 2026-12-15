> **RESOLVED 2026-12-15. The Sticks drift-check line exists ("Thumbs off for the drift check.").**

# Explore fix round, area `flows` (Sticks, Help, Settings), 2026-12-13

Files: `ui/pages/sticks.py`, `calibrate_card.py`, `range_card.py`, `landing_centre.py`, `flow_fx.py`, `faq.py`,
`troubleshoot.py`, `connection_compare.py`, `settings_page.py`. New tests: `tests/test_explore_flows_sticks.py`,
`tests/test_explore_flows_help_settings.py`. Screenshots: `<local media folder>/ux-fixes2/flows/` (`d`/`l` = dark/light,
then the width: `sticks_*_d1280.png`, `help_*`, `settings_*`; scripts in `flows/scripts/`).

- **#1** Opening a Help answer scrolls it into view (`faq.reveal_in_scroll`: the whole answer when it fits, else its
  question at the top; glide, a jump with reduced motion). Opening a Help *row* does the same. The USB/Bluetooth answer
  is 456 px (was 693): shorter row names, one short closing paragraph → `test_opening_any_answer_brings_it_into_view`
  (every question, 1280×820 and 930×600), `test_the_usb_bluetooth_answer_fits_a_default_window`.
- **#2** A steady stick resting off centre (> 2.5 %, the Overview chip's line) is no longer "Drift · good": the chip says
  "Steady · rests 5 % low" (amber), the status line says "Left stick rests 5 % low. … Fix ▸ Recalibrate centre."
  A centred steady stick still says "Drift · good". Worse verdicts keep "worth a look / needs attention" →
  `test_a_steady_stick_that_rests_off_centre_is_not_called_good`, `test_a_centred_steady_stick_is_still_drift_good`,
  `test_rest_where_says_amount_and_side`. (Calibration's own "centred" mark stays 1.6 %; the page and the Overview
  share 2.5 %, so they never disagree.)
- **#6** Dials keep their size and place whatever opens: a flow card is no longer in the layout, it hangs over the room
  under the dials (room reserved from the start, equal gap above so the dials stay centred). Measured at 1280×820:
  plot 399×205, centre dy −10 in every state (before: 305 px → 200 px, centre moved 52 px; at 930×600 it jumped 85 px).
  The price is smaller dials at the default size (205 px high, was 305 idle); on 1920×1080 they are 463 px. Instruction
  text one step down (19 px), shorter sentences, a 7 px + footnote gap above "Temporary until you press Keep…", the
  footnote sits below the buttons. A drift result line steps aside when a card opens; a card waiting for Keep steps
  aside for a check and comes back → `test_dials_keep_their_size_and_place_whatever_opens_or_closes` (3 sizes, both
  cards, fine-tune result, revert, drift chips), `test_a_card_fits_under_the_dials_without_touching_them`,
  `test_a_card_needs_about_what_the_page_reserves`, `test_the_note_has_a_real_gap_above_it`,
  `test_a_card_replaces_the_drift_result_line…`, `test_a_result_waiting_for_keep_steps_aside…`.
  Old test `test_dials_are_centred_and_only_glide_when_a_card_opens` (test_fix_sticks_round.py) rewritten to the new
  rule: "never resize or move" (930×600 allows dy up to 60 there, same in every state).
- **#7** Button rows are one centred group (`flow_fx.button_row`: Cancel + primary, Undo / Again / Keep; hidden
  buttons take no room). "Temporary: lost on unplug" badge removed (the footnote says it); the badge cell now shares the
  footnote's place for "Saved + verified" → `test_button_rows_are_centred_as_a_group`,
  `test_the_temporary_badge_is_gone_from_the_button_row`.
- **#12** Help: the column sits in the vertical middle, worked out from the CLOSED list so opening a row moves nothing
  above it; scrolls (no pad) when it doesn't fit. Settings: page centred with `AlignVCenter` → centre_check numbers
  below → `test_column_is_centred_vertically_when_it_fits` (6 cases), `test_a_short_window_scrolls_instead_of_squashing`,
  `test_opening_a_row_does_not_move_the_rows_above_it`.
- **#20** Settings "Use the controller here" now says "Options opens the page list". FAQ shortcuts: "Ctrl+1 to Ctrl+9 open the pages,
  Overview to Help" (matches the shell's decision in `explore-shell.md`; the next line already says Ctrl+, = Settings). Help hint text says 1–9; the
  stale "section bar" comment is gone → `test_the_shortcut_answer_matches_the_nine_pages`,
  `test_the_controller_row_in_settings_mentions_options`.
- **#22** Range: "Circle the whole edge, then check again.   Left 86 %  ·  Right 83 %". Landing: "Flick each stick out and let go,
  8 times. Any direction." (the "two-thirds out" hint is the step's tooltip). Bluetooth wizard: forced two-line break,
  no hyphen split → `test_range_message_starts_with_the_verb_and_has_no_orphan`, `test_landing_instruction_is_short`,
  `test_bluetooth_wizard_message_breaks_on_purpose_not_at_a_hyphen`.
- **#23** Both wrong: "Both sticks went to the bottom-right. Flick them to the top-left and let go."; different
  ways: "Left went down, right went up. Flick both to the top-left." → `test_wrong_flick_names_both_sticks`,
  `test_wrong_flick_text_forms`. (`tests/test_hands_on_feedback.py` single-stick wording still passes.)
- **#26** Volume is folded into the Sounds and Music rows (slider under the text; dimmed and locked while the switch is
  off; a click on it never flips the switch), "Show data folder", no "Background tracking is off." sentence, columns
  end within 4 px of each other at 1280×820 → `test_volume_lives_in_the_sounds_and_music_rows`,
  `test_a_slider_dims_and_locks_with_its_switch`, `test_data_folder_button_says_what_it_shows`,
  `test_the_two_columns_end_at_about_the_same_height`. Updated old assertion:
  `test_fix_history_settings_ui.py::test_tracking_state_lives_in_the_tracking_row` (status is now "" when off).
- **#28** Help rows: Won't connect, Questions, Reset, Restart, Battery, Will games see it?, then the page links →
  `test_help_rows_are_in_the_order_people_need_them`.
- **#29** Dial pair centred: holders no wider/taller than the dial's own maximum, and the stage splits spare height
  equally → `test_dials_are_centred_in_the_page` (1280/1920/2560).

## centre_check (`tools/centre_check.py`, dx / dy in px; before = the exploration's table, after = today)

| Page | 1280×820 | 930×600 | 1920×1080 | 2560×1440 |
|---|---|---|---|---|
| Sticks before | -1 / -10 | -1 / -14 (card open: ~ -99) | -12 / -10 | -12 / -48 |
| Sticks after | -2 / -4 | -1 / -78 (same in every state) | -1 / -10 | -1 / -10 |
| Help before | -1 / -24 | +49 / +50 (scrolls) | -1 / -154 | -1 / -334 |
| Help after | -1 / -10 | +49 / +46 (scrolls) | -1 / -10 | -1 / -10 |
| Settings before | -1 / -30 | -3 / +106 (scrolls) | -1 / -160 | -1 / -340 |
| Settings after | -1 / -16 | -3 / +72 (scrolls) | -1 / -16 | -1 / -16 |

930×600 Sticks is the one flagged "off-centre": the window has no room to centre dials that keep one size while a
card hangs under them, so there the dials sit as high as they can (the gap above closes below ~580 px of page height)
and are identical in every state. Before, they were centred when idle and jumped 85 px up when a card opened. Help's
+49 at 930 is the scroll bar being counted (the list scrolls there).

## Later changes in the same round (found while looking at the screenshots / running the tests)
- Opening a card hides the drift result line (it hung over the same spot); a card waiting for Keep steps aside while
  a drift or range check runs and comes back after (`Sticks._parked`). Old assertion in
  `tests/test_audit_final_fixes.py::test_drift_check_closes_finished_cards_and_locks_a_waiting_one` now reads "Keep is
  still waiting" instead of "the card is visible".
- Settings ▸ Your data: the one-off status line moved under the two buttons (beside them it squeezed "Show data
  folder" / "Delete history" at 930 wide → `tests/test_sizes.py::test_every_page_fits[size0]` failed until then). Its
  line is reserved, so nothing moves. Columns end 22 px apart at 1280×820 (were 62).
- Old assertions updated on purpose (wording): `tests/test_hands_on_feedback.py` (range message "whole edge"),
  `tests/test_today_traps.py` (landing instruction text + hint tooltip), `tests/test_fix_sticks_round.py`
  (dial rule above), `tests/test_fix_history_settings_ui.py` (status ""). Restore wording keeps "The earlier
  calibration is back" (`tests/test_e2e_sim.py` untouched).
- The explore tests wait on conditions (`_until`) instead of fixed pumps: the simulator runs on the wall clock and
  a busy machine turned two of them into false failures.

Not done / for others:
- Sticks idle has no quiet instruction line (finding #9 is the "pages" owner's list; the Sticks page now has the
  slot for it: `self.say.keep("Thumbs off for the drift check.")` would be enough). Not added, not in my list.
- `design.py` / `theme.py` untouched. If the shell wants the instruction size as a theme token, `flow_fx.STEP_CSS`
  is the one place to change.
