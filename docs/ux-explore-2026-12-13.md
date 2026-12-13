# UX exploration, 2026-12-13 (after the page menu, plain background, no hints)

Read-only pass. No file in `src/`, `tests/` or `tools/` was touched. Screenshots, scripts and logs are in
`<local media folder>/ux-explore/` (`sweep/` = 80 page shots, `flows/` = every flow step, `scripts/` = the drivers,
`centre_check.txt` / `centre_check2.txt` = tool output).

## How

- Simulator only (`AppDriver`), offscreen Qt, `DSH_SILENT=1`, scratch `DSH_DATA_DIR`. History seeded with
  `tools/seed_history.py --id 00:00:5E:00:53:01` (23 sessions, 4,233 minutes, 3 events).
- Sweep: 10 pages x dark/light x 1280x820, 930x600, 1920x1080, 2560x1440 = 80 shots. I looked at every page at
  1280 (dark and light), 930 dark, 2560 dark, and at contact sheets of the rest (930 light, 1920 dark and light,
  2560 light) plus full-size 1920 light History/Sticks/Settings/Touch.
- Flows driven step by step: Checkup, Internals only, Sticks (drift, range, corner wizard incl. a deliberate wrong
  flick per stick, Cancel, Keep/Undo, fine-tune, centre from flicks, range fix), Buttons (19 buttons, bounce clean /
  chatter / wrong button / empty, hold R1), Triggers (effects, Feel it, custom editor all 4 modes, motor check,
  range), Haptics (rumble, Feel menu, check, dead-rumble), Sound & light (lights, ask rows; audio refused on the
  simulator), Touch & motion, History (seeded, empty, 7d/30d/all, hover, export), Help (every row, all 17 FAQ
  answers, connection check, reset, restart, charging test), Settings (all 6 switches, sliders 0/50/90,
  Delete-history dialog, Edit controller sheet), page menu (mouse, keyboard, controller Options/D-pad/Cross/Circle,
  Esc, click outside, theme switch while open), not connected, Bluetooth (`Transport.BLUETOOTH`), PS4 message, low
  battery, registration sheet, intro.
- Errors: Python exceptions go to my excepthook, Qt messages to a handler. **No crash, no traceback, no Qt warning
  from the app** in any flow. The only Qt messages were "plugin does not support raise() / grabbing the keyboard"
  when I popped a QMenu offscreen (offscreen platform, not the app).
- Caveats, so you can trust the numbers:
  1. `AppDriver.pump()` only calls `processEvents()`, so `deleteLater()` widgets stay on screen. That made Checkup
     results look overlapped after Internals → Done → Checkup. I flushed deferred deletes in my scratch pump and the
     overlap is gone. **It is a harness artefact, not an app bug.** Modal dialogs (Restart, Delete history) block the
     driver; I grabbed and closed them with a timer.
  2. `tools/centre_check.py` measures the bounds of drawn leaf widgets. A page whose widget fills the area (Overview,
     History, Sound & light) always reads about 0. I used it for the numbers below and checked them against the
     pixels: they agree for Buttons (-36), Touch (-40), Settings (-30), Help (-24), Sticks (-10). At 930x600 its
     Sticks line was stale (it printed +98); I re-measured from the widgets instead.
  3. The tree moved while I worked: `sticks.py` was edited at 18:11, after my first sweep. I re-shot Sticks at all
     sizes. `design.py` (Chip) changed at 18:44; nothing else after 18:11.
  4. My scripted presses wrote a phantom "L2 pressed itself 3 times" note into the scratch history. It shows as the
     health note in later shots. Not an app bug.
  5. Simulator limits, not judged: audio tests refused, HD haptics "not simulated", Help ▸ Check connection says
     "Controller detected: needs attention" because the sim is not a HID device.

### centre_check numbers (dx / dy in px, + = right / below page-area centre; ← = tool's off-centre flag)

| Page | 1280x820 | 930x600 | 1920x1080 | 2560x1440 |
|---|---|---|---|---|
| Overview | -1 / -6 | -1 / -6 | -1 / -6 | -1 / -6 |
| Sticks (now) | -1 / -10 | -1 / -14 | -12 / -10 | -12 / -48 ← |
| Buttons | -1 / -36 | -3 / -34 | -1 / -36 | -1 / -36 |
| Triggers | -1 / +26 | -1 / +26 | -1 / +26 | -1 / +26 |
| Haptics | -1 / +4 | -1 / +4 | -1 / +4 | -1 / +4 |
| Sound & light | -1 / +30 | -1 / +30 | -1 / +30 | -1 / +30 |
| Touch & motion | -1 / -40 ← | -1 / -40 ← | -1 / -40 ← | -1 / -40 ← |
| History | -1 / +2 | -1 / +66 ← | -1 / +2 | -1 / +2 |
| Help | -1 / -24 | +49 / +50 ← | -1 / **-154** ← | -1 / **-334** ← |
| Settings | -1 / -30 | -3 / +106 ← | -1 / **-160** ← | -1 / **-340** ← |

(930x600: History, Help and Settings are taller than the window and scroll, so their "+" numbers are scroll
offsets, not a layout fault.)

## Findings

P1 = broken / misleading, P2 = clearly off (centring, symmetry, clutter), P3 = polish.
Screenshot names are in `flows/` or `sweep/` (`name_mode_WxH.png`).

### P1

| # | Page / flow | What's wrong | Evidence | Suggested fix |
|---|---|---|---|---|
| 1 | Help ▸ Questions | Questions 12–17 open **below the fold and nothing scrolls**. A click looks dead. The USB/Bluetooth answer is 693 px tall, taller than the 607 px page area. | `help3_last_answer.png`: last answer at y=878 in a 607 px viewport, inner scroll stays 0 (max 690). `faq.py:179` `Faq.toggle` never scrolls. 1280x820. | After opening, scroll the answer (or its question) into view; cap the comparison answer height. |
| 2 | Sticks ▸ Check drift (offset stick) | Result says **"Drift · good"** for a stick that rests 4.7 % off centre (readout 127 · 134). Overview says "Sticks 5% off centre" for the same stick; the Sticks page never mentions the offset, yet offers Fix ▸ Recalibrate centre. Contradiction for a first-time user. | `sticks_drift_drift_result.png`, `edge_bt_overview.png` (scenario `offset`). | Say what was measured: "Doesn't wander · rests 5 % low" with a pointer to Fix, or add a rest-offset chip next to the drift chip. |

### P2

| # | Page / flow | What's wrong | Evidence | Suggested fix |
|---|---|---|---|---|
| 3 | Global: actions | Every page's action pills sit bottom **right**, everything else is centred (menu pill, hero, toast, hold cue). It is the biggest left/right imbalance in the app. On Overview the one primary action ("Checkup") is 450 px from the content. | Any sweep shot; `main_window.py:~228` `bottom.addWidget(self.actions, …AlignRight)`. | Centre the action row at the bottom (or put one centred primary under the hero); move the toast above it. |
| 4 | Page menu pill | Label is left-aligned in the pill: "OVERVIEW"/"STICKS" sit about 35 px left of the pill centre, chevron right. Short names leave a hole. The open list is left-aligned too. | `menu_open_dark_1280.png`; `page_menu.py:112-113`, `:262`. | Centre the label (reserve the chevron width on the left as well) and centre the rows; mark the current row with a dot, not only a faint tint. |
| 5 | Instruction line position | Buttons, Triggers, Haptics, Sound & light, Touch put their instruction **above** the hero (y≈142, right under the menu pill / health note). Sticks and Overview put it **below**. Every page also reserves a 36 px empty line at the top, which pushes the hero up. | `buttons_healthy_bounce_wrong.png` (top) vs `sticks_wizard_wiz_c1.png` (below); Buttons dy -36, Touch dy -40. | One rule: the instruction lives under the hero, in the same place on every page; drop the reserved top line. |
| 6 | Sticks ▸ Fix cards | Instruction is 24 px light text, the "Temporary until you press Keep…" note is 11 px, 6 px below it. Two-line instructions touch the note. The `top_pad` comment says the dials shrink "in place"; they don't: ø228 → ø130 and the centre moves up ~48 px when any card opens (plot 305→200 px high at 1280; at 930x600 the dials jump up 85 px). | `sticks_wizard_wiz_wrong_both.png`, `sticks_offset_idle.png` vs `…wiz_open.png`; `f3_dials.py`; `sticks.py:240-262`. | Shorter sentences (say less), a real gap above the note, and either keep the dial size fixed or let the card overlay below the dials. |
| 7 | Sticks cards: button rows | Cancel + "Sample now"/Start: the primary is centred, Cancel sits to its left, so the pair reads about 48 px left of centre. The result row "Undo Again Keep ● Temporary: lost on unplug" is **+86 px right** of the text above it. | `sticks_wizard_wiz_c1.png` (pair 450–655, page centre 600); `sticks_wizard_full_wizfull_result.png` (row 475–898). `flow_fx.button_row`. | Centre the whole row; move the badge above the buttons or into the note line (it repeats the note anyway). |
| 8 | Leftover blue | Blue (`ACCENT`) still shows in: range polygon, trigger effect markers + "resistance on", finger markers and glow on the touch pad, History charts/legend dots/lines (all three charts), hold-R1 cue fill, Haptics glow, speaker jack dot, focus ring and input focus border (also registration sheet). | `stick_plot.py:66-73`, `glyphs.py:266`, `sensors.py:58-60`, `history.py:248,436`, `hold_hint.py:108`, `haptics.py:141`, `audio_lights.py:121`, `design.py:95,285`, `theme.py:183,187`. Shots: `sticks_range_range_result.png`, `trig_healthy_preset_Medium.png`, `touch_two_fingers.png`, `history_dark_1280x820.png`. | Make `ACCENT` a neutral (white/ink) for everything but the 3D lightbar demo; keep green/amber/red as status colours only. History charts: ink + two greys. |
| 9 | Hints removed, nothing replaced | Idle pages no longer say what to do: Touch & motion (was "Paint the whole pad with one finger"), Triggers ("Pick an effect, then press the trigger"), Haptics ("Put it on a table"), Sticks ("Thumbs off for the drift check"), Sound & light ("tests need the USB cable"). A first-time user sees an empty pad / two blank capsules. The hint widgets are still built and updated (dead code). | `touch_*` idle, `hap_healthy_idle.png`; `main_window.py:235` `self.hints.hide()`; `hint(...)` in every page. | One quiet idle line under each hero (Buttons already does it: "PRESS EVERY BUTTON ONCE"); delete the hint objects. |
| 10 | Haptics idle | Two big **empty, unlabelled capsules** and the dev string "HD haptics: not simulated". "Left/Right" appear only after a check. Hero is a low-information shape. | `sweep/haptics_dark_1280x820.png`. | Label LEFT / RIGHT under the capsules; show the live rumble level inside them. |
| 11 | Triggers: layout shifts | Hero shrinks and moves when something appears below it: glyph 48x68 → 40x57 px, number and label jump about 23 px up when "Motor · good" chips or the 2-row custom editor appear. The glyph is tiny at 1280 (50x71 px in a 1192x607 area) but 190x277 at 2560. Custom editor: 3 sliders = 2+1 grid, the lone "Frequency" row is left-aligned (asymmetric); "zone" is jargon. | `trig_healthy_preset_Medium.png` vs `…custom_mode2.png` vs `…motor_done.png`. | Reserve the chip row and a 2-row editor from the start; bigger glyph; centre the lone slider; say "Start point". |
| 12 | Settings and Help: top-pinned | Content hugs the top. 1920x1080: dy -160 / -154; 2560x1440: dy -340 / -334 (a third of the screen empty below). At 1280 they are -30 / -24. | `centre_check2.txt`; `settings_light_1920x1080.png`, `help_dark_2560x1440.png`; `troubleshoot.py:107-122`, `col.addStretch(1)` at the end. | Centre the column vertically when it fits, scroll only when it doesn't. |
| 13 | History at ≥1920 wide | Finding text and its status dot **drift apart**: dot at the far left, text ~100 px (1920) / ~200 px (2560) to the right. The left column is left-aligned and the charts right: not centred or symmetric at any size (left margin 41 px, right gap 55 px at 1280). | `history_light_1920x1080.png`, `history_dark_2560x1440.png`; `history.py:123` `_Finding`, `cols.addLayout(self.left, 5)` / `right, 6`. | Fix the dot to the text (one fixed gap); cap the page at about 1100 px and centre it. |
| 14 | History at 930x600 | "Export report…" pill floats over the third chart ("TIME CONNECTED" is cut at its 6 h line). Three pills stack at the top when a health note is shown (menu pill, note, 7/30/All). | `history_dark_930x600.png`; `…hist_seeded_period_7d.png`. | Export into the page flow (end of the scroll) or into the menu; give the note its own row above the period switch with more air. |
| 15 | Toast / hold cue at 930 | The toast pill (x 249–680) overlaps the "Reset" action pill (x 662–743) at the minimum width. The toast and the hold cue are two instances at the same spot: during a toast, holding R1 prints both texts on top of each other. | `edge_narrow_toast_buttons.png`, `edge_narrow_holdcue_buttons.png`; `main_window.py` `hold_hint` + `toast_pill`. | One pill instance with a message queue; keep it above the actions row. |
| 16 | Checkup result | Grade is centred, the result block is a left-aligned 700 px column about 8 px left of centre, ragged: "Fine:" is one run-on line of 9 names that wraps with "R2 / trigger motor, …". "Grade A" next to "2 not checked". | `checkup_result_after_internals.png`. | Centre the block, one line per group (or "9 fine" + names in a tooltip), say "Grade A · 2 skipped". |
| 17 | Sound & light (coordinate) | (a) After "Reset lights" the question "Did the orange light come on, then pulse? No / Yes" stays on screen under "Lights back to the defaults." (b) Ask row, jack line and note are three centred lines stacked in the wave area. (c) At 2560 the three icons sit at 20 / 50 / 80 % of the width: about 790 px gaps around 60 px icons. (d) "Check sound" is a dead grey pill. | `snd_reset.png`, `snd_players.png`, `sweep/sound-light_dark_2560x1440.png`. `audio_lights.py:459-480`. | Clear the question on reset/stop; group the three icons (max width ~900 px); hide an unavailable action instead of greying it. |
| 18 | Overview first impression | Ring hero is nicely centred but is the only thing; the status row and the corner pills carry all meaning. While a Checkup runs the hero shrinks to 120–170 px and the whole page re-flows. | `checkup_healthy_step0.png`. | See revamp section. |

### P3

| # | Page / flow | What's wrong | Evidence | Suggested fix |
|---|---|---|---|---|
| 19 | Buttons | Drawing has no labels: "Still to press: Touchpad click  Mute" names parts nobody can find (PS, Mute, Create, Options are small unlabelled shapes). Counter ("ALL 19 WORK") and the bounce verdict stack in the waves, about 400 px below the drawing. The verdict label says "Cross · worth a look" for a wrong-button test. | `buttons_healthy_press17.png`, `…bounce_wrong.png`. | Label the unpressed parts on hover/while missing; put the counter right under the drawing. |
| 20 | Stale words | `troubleshoot.py:218` still holds the shortcut hint (hidden now); `faq.py:78` says "Ctrl+1 to Ctrl+8" but Ctrl+9 opens Help (`main_window.py:239`); Settings ▸ "Use the controller here" lists L1/R1, D-pad, ✕, ○ but not Options. Comments still say "round buttons", "section bar". | `settings_light_1280x820.png`. | Update the words; remove the hint objects. |
| 21 | Controller L1/R1 | From Help or Settings both L1 and R1 go to Overview (`main_window.step_page`: `i = 0 if i >= count`). On Buttons, Options does not open the menu (the page is a test); only a 1 s hold of L1/R1 leaves. By design, but nothing says so. | `f13_pad.py` output; `gamepad_nav.py:blocked`. | L1 from Help → History, R1 → Overview. Mention the exception in the FAQ answer. |
| 22 | Range check wording | "Not all the way round (left 86 %, right 83 %). Circle the whole edge, then press Done." wraps with the orphan "Done." in 24 px text over the waves. The landing card sentence is 130 characters in the same 24 px style. BT wizard message wraps "fine-/tune". | `sticks_range_range_result.png`, `sticks_landing_land_run.png`, `edge_bt_wizard_bt.png`. | Shorter copy; instruction size one step down; start with the verb. |
| 23 | Wizard feedback | After a wrong flick of both sticks the message names only the left stick ("The left stick went to the bottom-right…"); the right was wrong too. | `sticks_wizard_wiz_wrong_both.png`. | Name both: "Both sticks went to the bottom-right." |
| 24 | Offline / PS4 veil | The page ghost shows through the veil: "LEFT 128 · 128" and the dial rings sit right under "No controller found". Page action pills stay visible (dimmed). PS4 text appears three times (top-left status clipped mid-sentence "…DualH…", veil title, veil line). | `edge_offline_sticks.png`, `edge_offline_ps4.png`. | Veil at 0.96+ with the page content hidden; status line says just "DualShock 4 found". |
| 25 | Registration sheet | Chips and action pills of the page behind show through the veil beside the Skip button (ghost text at y 663). Menu pill stays clickable under the sheet. | `edge_register_t2.0.png`. | Raise the veil opacity under the sheet; block the pill. |
| 26 | Settings copy | "Volume" repeats "Sounds / Music" (labels twice, sliders stay active when the switch is off); "50 % is how they were made to sound." reads odd; "Show" does not say what it shows; "Background tracking is off." repeats the switch. Left column ends 62 px above the right. | `set_vol0.png`, `set_toggled.png`. | Fold volume into the two rows; "Show data folder"; dim sliders when off. |
| 27 | Touch & motion | The page has no motion visual, only a raw line "gyro 0.0 0.0 0.0 °/s accel 0.00 1.01 0.00 g" during the test. Pad is 800 px wide at 2560. | `touch_motion_run.png`. | Show a small tilt dial for motion; hide raw numbers behind the tooltip. |
| 28 | Help structure | "Will games see it?" (a niche check) is first; 17 FAQ items in one flat list; row 7 "Drift, buttons…" is a link list in the same style as the real answers. | `help_dark_1280x820.png`. | Order by how often people need it: Won't connect, Questions, Reset, Restart, Battery, Games. |
| 29 | Sticks 1920 / 2560 | Dial pair is 12 px left of centre (dx -12) and 48 px high at 2560. Small, but the page is otherwise exact. | `centre_check2.txt`. | Check the chip row / holder margins (`holder.setMaximumWidth(600)`). |
| 30 | Health note crowding | The note pill sits 15 px above the instruction text on Haptics / Sound & light / Buttons (note y 85–118, text y 130+). | `hap_dead-rumble_check_after8.png`. | Give the note slot 10 px more, or fade the instruction in below it. |
| 31 | Fix menus | Native QMenus with "action · when to use it" strings and an embedded sub-menu; plain left-aligned text, different look from the page menu panel. | `sticks_fix_menu.png`, `hap_feel_menu.png`. | Re-use `MenuPanel` styling for the action menus (centred, short labels, hints as a second line). |
| 32 | Resolution | UI chrome is the same pixel size at 2560x1440 (auto-scale starts at ratio ≥ 1.6, `main_window.auto_scale_factor`), so brand text, pill labels and captions are 10–12 px on a QHD screen. Fine on a 27", small on 14". | `sweep/*_2560x1440.png`. | Start scaling at 1.3 or scale text with page-area width. |
| 33 | Light mode menu | The open page list has only a hairline in light mode and the page content shows through at 3 %: it reads as text floating over text near "L2 / R2". | `theme_t0.6.png`. | Slightly stronger border or 100 % fill in light. |

## Per page: revamp?

| Page | Clean revamp? | Sketch |
|---|---|---|
| Overview | Yes (small) | Centre column: rings, then one line of 3 status words, then one centred primary "Checkup" with "Internals only" as a quiet text link under it. While a check runs keep the rings the same size and swap the status words for the step text. |
| Sticks | No (finish) | Already centred. Fix cards: shorter text, fixed dial size, one centred button row, note folded into the instruction. Add a rest-offset line under each dial ("rests 5 % low"). |
| Buttons | Yes | One column: drawing (labelled on demand) → counter → verdict, all centred, no top line. Missing parts pulse instead of a text list. |
| Triggers | Yes | Bigger glyphs with the number inside, effect picker as one centred row, "Feel it?" replaces the description line in the same slot. Reserve all rows so nothing shifts. |
| Haptics | Yes | Two labelled capsules that fill with the live level; one idle line; results as the same label under each capsule. |
| Sound & light | Yes (coordinate) | Three icons grouped in a ~900 px block, one status line, ask row that clears itself; unavailable actions hidden. |
| Touch & motion | Yes | Pad plus a small tilt dial next to it (centred pair); chips under the pad; one idle line ("Touch the pad"). |
| History | Yes | A centred 1100 px page: period switch, then the three charts in one column or two even columns, findings as a short list above them with the dot fixed to the text. No blue. Export at the end of the page. |
| Help | Small | Centre vertically; reorder rows; scroll the opened answer into view; answers as centred 520 px blocks. |
| Settings | Small | Centre vertically; one column of about 560 px (6 switches, 2 sliders, controller, data) or keep two even columns; drop duplicate labels. |

## Top 10 (fix in this order)

1. P1 Help ▸ Questions: answers below the fold open without scrolling (#1).
2. P1 Sticks: "Drift · good" next to "5 % off centre" on Overview (#2).
3. P2 Move the action pills to the centre (or one centred primary) so the app is symmetric (#3).
4. P2 Make the page-menu label and list centred (#4).
5. P2 One position for the instruction line, under the hero; remove the reserved top line (#5, #9).
6. P2 Replace `ACCENT` blue with neutral everywhere except status colours (#8).
7. P2 Sticks cards: fixed dial size, shorter text, centred button rows (#6, #7).
8. P2 Settings / Help / History: vertical centring and a max width; dot fixed to the text in History (#12, #13, #14).
9. P2 Triggers and Haptics: reserve rows so the hero stops shifting; label the capsules (#10, #11).
10. P2 One toast/hold-cue pill above the actions row, no overlap at 930 wide (#15).

Counts: **P1 2 · P2 16 · P3 15** (33 numbered findings; #17 is Sound & light, coordinate).
