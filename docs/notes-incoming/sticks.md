> **RESOLVED 2026-12-15. The small-window size note is in docs/LIMITATIONS.md.**

# Sticks & calibration fix round (area `sticks`), 2026-12-13

Files: `ui/pages/sticks.py`, `calibrate_card.py`, `range_card.py`, `landing_centre.py`, `fine_centre.py`, new
`ui/pages/flow_fx.py`; tests `tests/test_fix_sticks_round.py` (16) and two assertions updated in `tests/test_e2e_sim.py`.
Screenshots: `<local media folder>/ux-fixes/sticks/` (`d`/`l` = dark/light, then the width: `d1280_*`, `d930_*`).

- **P2-2 hero jumps** → the instruction and flow card live in a fixed-height slot (190 px) under the dials; the chip
  row under each dial is a fixed 26 px; inside the cards Keep/Undo/Cancel/badge/note keep their space when hidden
  (`reserve`), the step has two lines of room, and the range bars share one cell with the result. Dial y/height measured
  identical in every state at 1280×820 and 930×600 → `test_dials_never_move_when_a_card_opens_or_chips_appear`,
  `test_card_buttons_appearing_move_nothing`.
- **P2-3 (rest)** → Check drift / Check range are disabled with the tooltip "Finish or cancel the calibration first."
  while a flow card is busy (a result waiting for Keep is not busy); `start_rest` and `toggle_circ` refuse to start
  and say so → `test_checks_are_disabled_with_a_reason_while_a_flow_runs`, `test_waiting_for_keep_still_allows_the_checks`.
- **P2-4 (my page)** → `OneOff` (flow_fx.py): errors, "Finish or undo…", "Disconnected…" fade after 6 s by opacity
  only and clear on page show and on reconnect. Instructions (countdown, circle prompt) and results (`why`) stay.
  The "Stopped because you left Sticks" note waits for you to come back, then fades → `test_one_off_status_*`.
- **P2-7 range bars** → "Left · 2 of 4 circles" label above each 6 px bar (own stylesheet, colours read from the
  theme at show time so a theme switch is followed). No theme.py change needed → `test_range_bars_are_labelled`.
- **P2-21 Bluetooth** → over Bluetooth the Fix menu shows "Recalibrate centre · needs the USB cable" and the range
  one, both disabled with a tooltip, plus a faint line in the page hint. Quick fine-tune, centre from flicks and
  Restore stay enabled (they work over Bluetooth) → `test_bluetooth_explains_before_the_click`.
- **P3-3** → Keep/Undo fade in; on hiding they hide at once (the flows' own `isHidden()` safety checks need that) and
  a picture of the button fades where it stood (`hide_fade`) → `test_keep_hides_at_once_but_leaves_a_fading_picture`.
- **P3-6** → one place for the current instruction: directly under the dials, top of the slot. Drift countdown,
  circle prompt and every wizard step sit at the same y → `test_one_place_for_the_instruction`.
- **P3-11** → every Fix item has a "when to use" part; tooltips for the two fine-tune items →
  `test_every_fix_item_says_when_to_use_it`.
- **P2-11/12/13 wording** → chips use the shared states (Drift/Range · good / worth a look / needs attention / retest);
  fine-tune result shows "4.8% off → now 0.0%" with the raw counts in the tooltip; shorter one-line steps (landing,
  fine-tune, "not centred yet", restore).
- Button row: Cancel/Undo share the left cell, Keep + badge the right cell, same width, so the main button is dead
  centre and nothing shifts when a button appears.

Updated old assertions (deliberate wording change): `tests/test_e2e_sim.py` lines 105–106 ("weak spot"/"full circle" →
"needs attention"/"good") and 146/194 ("→ now 128/128" → "→ now 0.").

Not done / notes: dial size at 930×600 is smaller than before (plot min 208 px) because the fixed slot now takes its
space; before, the open card ran under the bottom bar there. Help-row expand jump (P3-3 second half) is not on this page.
