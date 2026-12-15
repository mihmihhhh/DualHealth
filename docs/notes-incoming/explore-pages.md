> **RESOLVED 2026-12-15. Sound & light points are done (status_slot, idle line "Tests need the USB cable"). The small-window scroll is in docs/LIMITATIONS.md.**

# Explore fixes: pages (Buttons, Triggers, Haptics, Touch & motion, History, Overview)

One line per finding: what changed → test / screenshot. Screenshots: `<local media folder>/ux-fixes2/pages/`
(`<page>_<state>_<dark|light>_<WxH>.png`). Tests: `tests/test_explore_pages_round.py`.

- **#5 / #9** One idle line under the hero, same slot on every page; the reserved 36 px top line is gone.
  `common.status_slot(status, idle_text)` = one fixed-height slot holding the live line and the quiet idle line;
  `StatusFlash(..., idle=)` shows the idle line only while the live line is empty. Touch "Touch the pad", Triggers
  "Pick an effect, then press a trigger", Haptics "Put it on a table, then Check actuators"; Buttons keeps its
  counter as its idle line. The dead `self.hint` objects are removed from Buttons, Triggers, Haptics, Touch & motion
  and Overview (nothing read them; `main_window` falls back to an empty label). History keeps `self.hint`: three
  tests read it as the record of a flashed message. → `test_each_idle_page_has_one_quiet_line_under_its_hero`,
  `test_no_reserved_36px_line_on_top`, `test_dead_hint_objects_are_gone_on_my_pages`.
- **#10** Haptics: LEFT / RIGHT drawn under the capsules, the live rumble level fills the capsule from the bottom,
  each verdict sits under its name. "HD haptics: not simulated" is said only once HD is tried. →
  `test_haptics_idle_has_no_dev_string_and_names_the_capsules`, `test_haptics_says_not_simulated_only_when_hd_is_tried`,
  `haptics_idle_*`, `haptics_rumble_*`.
- **#11** Triggers: chips row (32 px) and the effect slot (`FX_SLOT_H` 124, fits the 2-row editor) are reserved from
  the start; the hero takes the rest, glyph 50×71 → ~128×185 at 1280×820; the lone third slider is centred (spans both
  columns); "zone" → "Start point / Break point / From point / To point" (tooltip "Starts at point N"). →
  `test_triggers_hero_never_shifts`, `test_triggers_glyph_is_bigger_and_says_start_point`,
  `test_triggers_lone_third_slider_is_centred`, `triggers_custom3_*`.
  **Old test updated:** `test_fix_testpages_round2.py:285` asserted `"zone" in tooltip` → now `"point"`.
- **#13** History: centred page, `PAGE_MAX` 1100 px, two even columns (gap 56), 18 px margin each side; findings'
  text is left-aligned right next to its dot, spare width goes to the right of the text. →
  `test_history_is_a_centred_page_with_a_max_width`, `history_*_1920x1080.png`.
- **#14** History at 930×600: Export is the last row of the scrolling page (secondary pill, centred); `actions` bar is
  empty, so nothing floats over a chart; 22 px above the period switch so the health note has air. → same test,
  `history_dark_930x600.png`.
- **#16** Checkup result: "Grade B · 2 skipped"; the sub-line is the problem sentence only; one line per group
  ("3 fine", "2 skipped", names in the tooltip), problems keep their row + "Open <page>"; the block is 620 px, centred.
  → `test_checkup_result_is_a_short_centred_block`, `checkup_result_*`.
- **#18 (Overview, small)** The chips and the Checkup's words share ONE 96 px slot under the hero (`status_stack`);
  starting a Checkup no longer shrinks the hero or re-flows the page (the hero only steps back when the results
  arrive). One-off failure messages take the slot for 6 s, then the chips return. Orbit hero untouched. →
  `test_starting_a_checkup_does_not_reflow_the_hero`, `checkup_running_*`.
- **#19** Buttons: one centred column, drawing (bottom padding cropped) → counter → instruction → verdict. The
  "Still to press" list is gone: the last ≤ 4 untested parts pulse softly on the drawing and every part shows its
  name on hover (`LabelledConstellation`, no change to `glyphs.py`); the names are also in the counter's tooltip. A
  wrong-button or too-few-taps bounce says "Cross · retest" (never "worth a look"). →
  `test_wrong_button_bounce_says_retest_not_worth_a_look`, `test_missing_buttons_pulse_instead_of_a_text_list`,
  `test_buttons_column_counter_sits_right_under_the_drawing`, `buttons_15_*`, `buttons_wrong_result_*`.
- **#27** Touch & motion: tilt dial (bubble in a ring, from the accelerometer) beside the pad, the pair centred as one
  block; the raw gyro / accel line is gone from the page and lives in the dial's tooltip. →
  `test_touch_pad_and_tilt_dial_are_one_centred_pair`, `touch_idle_*`.
- **#30** The page's top margin is 22 px everywhere on my pages, and the instruction is under the hero, so the health
  note never touches either. → `*_930x600.png` (note present).
- **#8** My files only: History charts + legend now ink + two greys (`"text"`, `"grey"`, `"soft"`; no `ACCENT`, no
  `#552F7BFF`), Touch finger markers and glow in ink, Haptics glow neutral. GOOD / WATCH / BAD untouched. →
  `test_no_blue_in_my_pages`.

## centre_check (dx / dy px, + = right / below the page-area centre; before → after; 1280×820 / 930×600 / 1920×1080)

| Page | before | after |
|---|---|---|
| Overview | -1/-6 · -1/-6 · -1/-6 | -1/0 · -1/0 · -1/0 |
| Buttons | -1/-36 · -3/-34 · -1/-36 | -1/0 · -1/-38 · -1/+34 |
| Triggers | -1/+26 · -1/+26 · -1/+26 | -1/+10 · -3/+16 · -1/+10 |
| Haptics | -1/+4 · -1/+4 · -1/+4 | -1/-42 · -3/-38 · -1/-42 |
| Touch & motion | -1/-40 · -1/-40 · -1/-40 | -1/-16 · -1/-38 · -1/-16 |
| History | -1/+30 · -1/+56 · -1/+2 | -1/+10 · -1/+96 (scrolls) · -1/+10 |

Reading them honestly: the tool measures the bounds of every drawn widget. (1) Haptics' `ActuatorView` and Buttons'
cropped drawing are single large widgets: the tool counts their whole box, including empty padding / the clipped bottom
(Buttons 1920 reads +34 because the full-height child is counted), so those numbers are not what the eye sees; in the
screenshots the capsules, labels and idle line are centred. (2) Pages that keep empty reserved rows below the content
(results, explanation) read negative; on tall windows Touch and Buttons now lower their content by half that reserve
(`RESERVE_BIAS`), so -40 → -16 and -36 → 0. A short window (930×600) gets no bias: it needs every pixel. (3) History
at 930×600 scrolls, so its "+96" is a scroll offset, not a layout fault.

## Not done / needs another owner
- **#17 Sound & light** is not edited here (see the note below).
- Overview orbit hero is kept as asked; no further Overview work.
- The Triggers glyph at 930×600 stays small (≈ 60 px wide): the fixed effect slot and the chips row use the height.
- Three old tests fail on the flows owner's Sticks / calibrate-card wording, not on my pages:
  `test_hands_on_feedback.py::test_range_check_half_circle_is_a_retest_not_a_weak_stick` (expects "all the way round"),
  `test_audit_final_fixes.py::test_drift_check_closes_finished_cards_and_locks_a_waiting_one`,
  `test_e2e_sim.py::test_restore_an_earlier_calibration` (expects "earlier calibration is back"). Final run of my
  set: 177 passed, those 3 failed.

## Ready to paste: note for the Windows session (Sound & light, `ui/pages/audio_lights.py`, finding #17)

1. **Clear the ask row.** After "Reset lights" (and after Stop), "Did the orange light come on, then pulse? No / Yes"
   stays under "Lights back to the defaults." Hide the ask row and its question whenever the lights are reset or a
   test stops. (`snd_reset.png`)
2. **One line, not three.** The ask row, the jack line and the note are three centred lines stacked in the wave area.
   Show ONE status line under the hero; the ask row replaces it while a question is open, never next to it. Same
   rule as the other pages: `common.status_slot(status, idle_text)` gives that slot (fixed height, idle line when the
   live line is empty).
3. **Group the three icons.** At 2560 wide they sit at 20 / 50 / 80 % of the width, ~790 px apart. Put them in one
   centred block, max ~900 px wide, the same gap between them. (`sweep/sound-light_dark_2560x1440.png`)
4. **No dead grey pill.** "Check sound" is greyed out and says nothing. If the cause is permanent (simulator, no
   audio device) hide the action; if it can be fixed (needs the USB cable) keep it disabled with the reason as a
   tooltip and one faint line, as the brief says. Also give the page its idle line under the hero
   ("Tests need the USB cable"), and drop the dead `self.hint`.
