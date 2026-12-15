> **RESOLVED 2026-12-15. Leftover notes are cosmetic; the small-window note is in docs/LIMITATIONS.md.**

# testpages: Triggers, Haptics, Sound & light, Touch & motion, Buttons (fix round 2026-12-13)

Files: `ui/pages/{triggers,haptics,audio_lights,sensors,buttons}.py`; tests `tests/test_fix_testpages_round2.py`
(+ assertions updated in `test_e2e_sim.py`, `test_traps.py`, `test_audio_lights.py`, see the end).
Screenshots: `<local media folder>/ux-fixes/testpages/` (`v4_*` = final, dark + light, 1280×820 + 930×600).

- **N-8** Haptics status row: each side's verdict is a child of `ActuatorView`, centred under its own grip by
  construction (`GRIP_X`); empty labels are hidden; the HD chip has its own centred row of fixed height.
  → `test_haptics_results_sit_under_their_own_actuator…`, `v4_hap_*`.
- **N-11** Sound & light: ask row, both chip rows and the detail line sit in fixed-height slots (opacity/show only);
  the hero keeps its geometry. → `test_sound_and_light_hero_does_not_move…`, `v4_sl_*`.
- **P2-4** `StatusFlash` (in `haptics.py`, imported by the other four pages): one-off messages fade after 6 s (opacity
  only, the line keeps its height) and clear on page show and on reconnect; progress and result explanations stay.
  → `test_one_off_message_*`, `test_the_status_line_keeps_its_height…`. Sensors now also handles a disconnect during
  a test (it silently produced a bogus result before).
- **P2-6b** Triggers custom editor: shares one reserved slot with the effect picker (`QStackedWidget`), compact
  two-column slider grid, `Back` button, closes when you leave. The hero does not move; all slider rows are visible at
  930×600. Hero minimum shrunk (glyph 80×64, spacing 6) so the whole page fits above the bottom fade.
  → `test_custom_editor_swaps_with_the_picker…`, `v4_trig_fx_*`.
- **P2-19** Rumble ramps 200 ms up / 150 ms down (`_ramp_to`, 25 ms ticks); the check starts recording after the
  ramp so results stay valid. → `test_rumble_ramps_up_and_down…`, `test_check_results_stay_valid_with_the_ramp`.
- **P2-21** Sound & light: Speaker/Headphone/Microphone items and `Check sound` are greyed out with the reason as
  tooltip and as a faint line ("Speaker, headphone and microphone checks need the USB cable.", or the simulated /
  no-device reason); Lights items stay enabled (they work on Bluetooth). Haptics: the HD patterns are greyed out
  with the reason (the HD chip carries it as text + tooltip). → `test_bluetooth_explains_audio_limits…`,
  `test_hd_patterns_are_greyed_out…`.
- **P3-6b** Ask rows: No (secondary) left, Yes (primary) right; Triggers "Feel it?" is No · Weak · Yes (secondary,
  secondary, primary) and its answer replaces the question in the same slot. → `test_yes_is_the_primary_answer…`.
- **P3-12** Haptics check: "Checking, step 2 of 3." + step dots; Sound & light light sequences: "… 3 of 7" + dots.
  → `test_haptics_check_shows_which_step_it_is_on`, `test_light_sequence_shows_progress`.
- **P2-11/12/13** Buttons: Check motors / Check range / Check actuators / Check steadiness / Check motion /
  Check bounce / Check sound. Result words: good · worth a look · needs attention · retest (Triggers, Haptics,
  Touch & motion, Sound & light). Kept "Cross · clean / · bouncing" on Buttons (specific and clearly better; the lead
  asked to keep "bouncing"). Numbers moved to tooltips: "resting 3 mg", "Left 154 mg", "zone 3" (the live readout now
  says "resistance on"), "Steadiness · 0.0 px", gyro/gravity values, dB readings, "(lightbar)" dropped from the menu.
  Status lines for failed motors/actuators are written in plain words (no counts or mg).
  → `test_motor_results_use_the_shared_states…`, `test_haptics_result_has_numbers_only_in_the_tooltip`,
  `test_touch_results_are_plain…`.
- **Readability (prose)** Haptics, Sound & light, Touch & motion and Buttons result text uses `prose()` in a centred
  600 px block (`centred()`), with two lines reserved so it never pushes the hero.

## Not done / notes
- "HD haptics" is kept as the product name (no glossary replacement in the brief).
- `ui/checkup.py` (not mine) still sends rumble as one 200/255 report: same P2-19 ramp wanted there.
- The step dots for the trigger motor check and the Touch checks were not added (audit P3-12 names only the haptics
  check and Sound & light).
- `StatusFlash` lives in `haptics.py` for now; the lead may lift it into `pages/common.py`.

## Test assertions changed on purpose
- `test_e2e_sim.py` actuator checks: "works" → "good", "not moving" → "needs attention" (shared states, P2-11).
- `test_traps.py`: the disconnect message is now a one-off that clears on reconnect, so the two unplug tests read it
  at the moment of the disconnect; double-click test "works" → "good".
- `test_audio_lights.py::test_unplug_mid_lights_test_is_honest`: same reason.
- `test_traps.py::test_bounce_test_with_no_taps`: "No button was tapped" is now a fading status line (`instruction`), not the detail text.

## For the lead
- `prose()` at 150 % gives ~35 px line pitch for the 14 px body font (this font's line spacing is 23 px), so a 2-line paragraph is ~70 px. Looks airy; ~115 % would read as 1.8× the font size. I kept 150 % and wrote one-line sentences on my pages.
