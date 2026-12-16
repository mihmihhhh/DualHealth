> **OPEN (one item): the post-ship item P1 (Compatibility on Mac) is still waiting for the owner. Everything numbered 1-19 is in the app; item 20 (demo video) was dropped. Checked 2026-12-15.**

# Mac roadmap, 2026-12-14 evening (Mac agent; owner away, reviews afterwards)

Source: docs/notes-incoming/owner_ui_notes_2026-12-14.md items 1–18, from the Windows agent and the owner.

| # | Item | Where | Status |
|---|---|---|---|
| 1–8 | gyro switch, full stick tilt (UP read as centre), light bar picker, cues in Fix, "First noticed" once, calmer severity + fixable-here, History summary, Export right | worktree `uinotes`, branch mac-ui-notes | running |
| 9, 13 | PS to Xbox page design pass + wording, HidHide joins by itself, PS4 pad drawing, room for the last facts, 2–4 px shift; page name ("Translator"?) is the owner's choice | after 1–8 merge | queued |
| 10, 11, 14 | intro "whip" waves, theme switch freeze (240–280 ms setStyleSheet), theme.apply crash | worktree `theme`, branch mac-theme-intro | running |
| 12 | one sentence: "DualHealth only reads your controller…" on the welcome and next to Track in the background; NO extra switch (owner confirmed) | with 9/13 | queued |
| 9b | RENAME "PS to Xbox" → **"Compatibility"** (owner decided) everywhere the person sees it: page menu, page title, Settings/FAQ/Help references, notice title, welcome, README/LIMITATIONS, tests; translated in all 12 languages; HidHide re-detected when the window regains focus + a plain line that it's found by itself (replug/restart the first time) | with 9/13 | queued |
| 15 | History 6 px scroll at 1280 | with 9/13 (after 1–8 touches History) | queued |
| 18 | translator keeps running after the window closes: ask first + background tracker translator, Windows test plan | worktree `trbg`, branch mac-translator-bg | running |
| — | translate all new strings (11 languages) + fit audit | after the merges | queued |
| 16 | Mac .dmg download | with Lite (owner: last) | held |
| — | DualHealth Lite | owner: last | held |
| 17 | FINAL_PRESENTATION_PASS | the very last step | held |

## Follow-ups noticed in review (Mac agent)
- Overview: the one-time "Tap the sun…" hint can open on top of the light-bar colour row (a-dark-1280x820-barmenu.png): hide the hint while the bar menu is open.
- Proposal for Windows: diagnostics/buttons.chatter_summary returns "bad" for any single bounce; suggest "watch" below ~3 bounces (display already softened in ui/issue_advice.py).
- Owner to confirm: a remembered light-bar colour is re-applied when the controller connects (the one write without a test); keep or remove.
- Owner to confirm: intro lines rise over 1.4 s (was 2.7 s) for the whip.

## Queued after all current workers (owner, 2026-12-15)
| # | Item | Notes |
|---|---|---|
| 19 | In-app guide in Settings: an illustrated "How to use DualHealth" (like the README but in the app style) with real screenshots annotated with drawn circles and arrows showing where to click for each test, calibration, History, light cues, Compatibility (Windows) | translated (12 languages), screenshots per theme; Lite variant without the Overview |
| 20 | ~~Demo video~~ | DROPPED for now (owner, 2026-12-15) |

Merge plan: fit_fixes (main checkout: Compatibility page fit + catalogs) and lite_build (worktree lite) run apart; the integration worker merges them and resolves any overlap (main_window page list, xbox.py, settings_page, catalogs), keeping both.

## Follow-ups from Lite review (Mac agent)
- Sound & light ▸ Lights menu shows both pickers ("Player lights", "Mute light") and tests ("Player LEDs", "Mute LED"): confusing. Group them: a "Set" section and a "Test" section, or name the tests "Test player LEDs" / "Test mute LED".
- `*.spec` was gitignored: packaging/macos/DualHealth.spec only enters git with mac-lite (negation added there). The integrate-final Mac build may lack it until mac-lite merges.
- Lite running memory 221 MB (target was ~110): ~55 MB is the wave tile cache; owner to decide whether Lite trims it.

- Wording rule (owner): every mention of the Create button says where it is: "Create (the small button left of the touchpad)" — in pairing_steps, the Settings switch note, the new Q&A, the guide, all 12 languages.
- New Help Q&A (next round): "Turning it off, using it with another device, and a full reset" (hold PS 10 s; Settings ▸ Turn off controller; pairing with Create + PS; the reset hole on the back next to SONY, pin 5 s); same in the in-app guide with drawn arrows.

## After shipping (post-v1, owner 2026-12-15)
| # | Item | Notes |
|---|---|---|
| P1 | **Compatibility on Mac** (DualSense as an Xbox / PS4 pad for games that only understand those) | Not in v1: Mac games mostly read the DualSense natively (GameController since macOS 11.3, Steam Input). Needs a DriverKit/HID virtual-device system extension → an Apple-granted entitlement (request + wait), a paid Developer ID, a user-approved System Extension, and no HidHide equivalent (games may see two pads). Research first: the entitlement request, Karabiner's DriverKit virtual HID as prior art, which Mac games actually fail without an Xbox pad. Start only with a real game that needs it. |
| P2 | **Trigger calibration and repair** | v1 tests the triggers (full range, skipped values, both motors, effects) but does not calibrate them. Research whether and how the trigger range can be recalibrated safely (with Undo, as for the sticks), after v0.1.0. Owner, 2026-12-15. |
| P3 | **Support other controllers**: cheap and third-party / clone DualSense pads, and generic gamepads (owner idea, 2026-12-16) | Not in v1: DualHealth checks the DualSense only, and says so when it sees another pad (`other_pad`, `other_edition`). What it would need, no code yet. (a) **Clones that report Sony's IDs** (VID 054C, PID 0CE6) but behave differently: they may answer the feature reports (calibration, firmware, MAC) differently or not at all, have no adaptive-trigger motors, a different or no haptic/speaker path, other stick modules and a different battery report. Detect them first (compare the feature-report answers and the firmware info with what a real DualSense gives) and then say so plainly, instead of showing a wrong grade or writing a calibration command the clone mishandles. The calibrator writes to the controller, so it must stay off for anything not recognised as genuine. (b) **Generic HID / XInput pads** (Xbox, Switch Pro, 8BitDo, no-name pads): no Sony protocol at all; only the generic parts of the health check make sense: buttons, sticks, triggers (analog or digital), rumble, battery where reported. Reading them could go through **SDL's controller database** (`SDL_GameControllerDB`: one mapping per pad, so names and button layout come for free; the app already ships SDL2) or the system's GameController framework on the Mac and XInput/Windows.Gaming.Input on Windows. Each family needs its own page set, its own wording (no "adaptive triggers" on an Xbox pad) and real pads to test on. Start with a measured list of which pads people have, from the issues. |

## From the PC brief (2026-12-15)
| # | Item | Where | Status |
|---|---|---|---|
| 7 | Windows fonts cut off translated text (welcome sheet at 900 x 600, Settings in Arabic at 1280 x 820, Bengali Help / Compatibility / History, Arabic "Check this computer") | worktree `final` (integrate-final) | done: welcome sheet scrolls only when needed; Pill hint measures the polished font + 8 % for Arabic/Bengali; shorter ar/bn/pt strings; audit `--wide` checks 10-20 % headroom |
| 9 | Item 7 checked on Windows: Settings scrolled 23 px in fr/ru/ar, the Turn off controller pill (de 136 in 134, ar 165 in 120, bn 224 in 150, overlapping "Your controller"), Arabic Help first row, Bengali Help / Compatibility / History rows | worktree `final` (integrate-final) | done on the Mac, **needs the PC to confirm**: see below |

Item 9, what changed (every fix is a layout that cannot overflow, not only tighter text):
- **Settings height**: row padding 6 → 4, group gap 20 → 16, page margin 12 → 8: about 32 px recovered on the right column, against the 23 px the PC measured (the pills stay 40 px, the owner's hit-area rule). The "Your controller" title is a one-line `_ElidedTitle` that never wraps (a wrapped title costs height) and gives way with an ellipsis; the pills sit tighter (8 px gap, 40 px padding) and never squeeze below their hint.
- **Turn off controller pill**: shorter labels in all 11 translations (de "Ausschalten", ar "إطفاء", bn "বন্ধ করুন", fr "Éteindre"...; the English key stays, the row title says what it turns off, the tooltip and dialog say the rest). `Pill` now has a paint-time fit (`design.fit_text`): too wide for its rect, the label steps down to 75 %, then ends in an ellipsis, so no pill label can reach a neighbour. `Pill.sizeHint` multiplies the measured width by a per-script factor (Bengali 1.6, Arabic 1.3, other complex scripts 1.08), the PC's own ratios.
- **Rows beside pills** (`PlainRow.add_pill`): the text next to a button is wrapped to what the pill's real width leaves, not a number picked for English (Compatibility's preview line overlapped "Check…").
- **Wrapping row** (`design.FlowLayout`): Compatibility's "Check this computer" / "Check a game…" wrap onto a second line when a language's labels don't fit. History's range chips and "Export report…" stay on one line but may shrink (min 56 / 96 px, label fitted at paint time) — a wrapping layout there made the page scroll.
- **Help rows** (`troubleshoot.Row`): title and subtitle are fitted at paint time like the pills; ar and bn "Calibration, drift, triggers…" shortened.
- **Known issues** ("First noticed…" lines, level word): the dated line wraps beside its level word; the level word's width follows the script factor.
- **Audit**: `tools/i18n_audit.py --script-wide` spaces letters out by per-script factors (bn 1.6, ar 1.3, hi 1.3; heights unchanged) as a Mac stand-in. It is harsher than the PC for the nav labels (not flagged on the PC), so `tests/test_i18n_fit.py` does not use it; it is a headroom check on the pills and rows. `DSH_FIT_SHARD=i/n` runs every n-th language of the fit test, for parallel shards.
- **Cannot be verified without the PC**: the real Segoe UI / Nirmala / Arabic font widths. The Mac stand-in is clean for bn and ar at both sizes and seeded; `tests/test_i18n_fit.py` on Windows is the proof. The PC's numbers (136/134, 165/120, 224/150, 252/159, 182/159, 280/252, 84/77, +23 px) are the ground truth.

