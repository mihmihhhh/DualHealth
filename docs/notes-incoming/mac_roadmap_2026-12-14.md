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
| 20 | Demo video with subtitles explaining the app, to send to people: includes the 3D DualSense moving | after the final UI; subtitles in English (others optional) |

Merge plan: fit_fixes (main checkout: Compatibility page fit + catalogs) and lite_build (worktree lite) run apart; the integration worker merges them and resolves any overlap (main_window page list, xbox.py, settings_page, catalogs), keeping both.
