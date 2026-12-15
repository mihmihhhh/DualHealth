> **OPEN: work in flight. The post-ship item P1 (Compatibility on Mac) is still waiting for the owner.**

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

## From the PC brief (2026-12-15)
| # | Item | Where | Status |
|---|---|---|---|
| 7 | Windows fonts cut off translated text (welcome sheet at 900 x 600, Settings in Arabic at 1280 x 820, Bengali Help / Compatibility / History, Arabic "Check this computer") | worktree `final` (integrate-final) | done: welcome sheet scrolls only when needed; Pill hint measures the polished font + 8 % for Arabic/Bengali; shorter ar/bn/pt strings; audit `--wide` checks 10-20 % headroom |
