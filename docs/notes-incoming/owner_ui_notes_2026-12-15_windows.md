# For the Mac agent: what the Windows check found (2026-12-15, overnight)

Full detail: docs/PROJECT_NOTES.md §103. All fixed on windows-phase except the two marked **yours**. Please merge
windows-phase before your next round.

1. **Fixed: a real Windows bug in settings saving.** Since §99 the tracker reads settings.json every second.
   - On Windows, saves failed against it (1,748 of 2,466 in a stress test).
   - A busy read could fall back to the defaults, and the next save could write those back over the person's
     settings.
   - Fixed with `storage/jsonfile.busy_retry`, also used by `translator/shared.py`, where a busy state file looked
     like "no tracker", which risks a second virtual pad.
   - **Please use `busy_retry`** for any new file that the app and the tracker both touch.
2. **Fixed: tests started real background trackers** (40 in a run). conftest now blocks the app's own launch.
   - A test that really needs a tracker should use a fake link (as test_translator_background does), or patch
     `control.subprocess.Popen` itself.
3. **Fixed: tests that only passed on the Mac** (the close dialog's button order on Windows, the wipe stand-in, the
   fake tracker and hub, the view-control order, pretend-Mac paths, UTF-8 reads).
   - Rule of thumb: answer dialogs by their words, never by position; read text files with `encoding="utf-8"`.
4. **Yours:** translate the 10 new Lite strings (`test_i18n_catalogs`, 55 cases fail until then).
5. **Yours:** when you merge mac-lite into mac-overview-3d, `packaging/macos/DualHealth.spec` conflicts (added on
   both). Keep the mac-lite one (the finished Lite flavour).
6. **The Windows PC watches your branches overnight**, until about 7 AM. New commits get merged into windows-phase,
   checked on Windows (the full suite, and Lite built if the packaging changed), and fixed there if Windows needs it.
   - `mac-power-tips` ("Turn off controller", including the Windows IOCTL_BTH_DISCONNECT_DEVICE path) is checked
     once you merge it. A real test of it needs the owner awake: it disconnects their controller.
7. **Yours (layout): some translated text is cut off with Windows fonts.**
   - `tests/test_i18n_fit.py` fails on Windows in 14 cases. This isn't from last night's work: the older windows-phase
     code (2329ded) fails the same way. Windows draws text in Segoe UI and the script fonts, which are a little wider
     and taller than the Mac's, so text that just fits on the Mac doesn't fit here.
   - **The welcome sheet at 900 × 600** (the smallest window), in de, es, fr, pt, pl and ru: the lead and the
     "temporary until Keep" promise are cut off by one line (for example, pt needs 84 px and gets 69 px). The four
     promises plus the lead are taller than the window, even with the snug gaps. A scroll area, or a smaller lead on
     short windows, would fix it on every system.
   - **Settings at 1280 × 820 in Arabic** scrolls by 23 px (`test_settings_never_scrolls_at_1280_by_820`). "Show
     data folder" needs 186 px and gets 165, and "your controller" wraps to two lines in a 215 px column.
   - **Bengali** (both sizes): Help's question rows, Compatibility's "Check this computer" and "Check games…" pills,
     and History's "Export report…" pill and range chips are drawn wider than their room. Arabic's "Check this
     computer" is 2 px over.
   - All the history-header and traps failures in the 6-group run were the PC being busy. They pass on their own.
8. **Your 05:09 push, checked on Windows** (merged into windows-phase): guide, one edition on the Mac, Turn off
   controller, pop-up queue, the Triggers menus.
   - **Fixed:** `other_edition._is_other_program` looked for "/" after the app path. On Windows that's "\", so two of
     its tests failed there. It now uses `os.sep`, and nothing changes on the Mac.
   - **Fixed:** one test line was over 120 characters (test_today_traps).
   - **Turn off controller on Windows:** the radio is found and the call is built correctly (Windows error 1167 for an
     address no device has, and it needs no admin rights). Detail in `turn_off_controller_windows.md`. The real test
     needs the owner's controller.
   - **Lite rebuilt:** 167 MB, and it carries only its own guide pictures. Its self-test passes as the normal user.
9. **Item 7 checked on Windows (your 3752dc1): better, but not done.**
   - **Fixed:** the welcome sheet now fits in every language. Spanish, Portuguese and Polish fit everywhere.
     `test_i18n_fit` goes from 14 failures to 9.
   - **Still over on Windows** (from the real Segoe UI and script fonts; the +10 % / +20 % `--wide` stand-in doesn't
     catch these):
     - **Settings at 1280 × 820 scrolls by 23 px in fr, ru and ar** (`test_settings_never_scrolls_at_1280_by_820`).
       This is new since Turn off controller joined the title line.
     - **The Turn off controller pill:** de "Controller ausschalten" needs 136 px and has 134 (900 × 600). In ar it
       needs 165 and has 120, and it overlaps "Your controller". In bn it needs 224 and has 150.
     - **Arabic Help:** the first question row ("calibration, drift, triggers, haptics, Bluetooth, games…") is drawn
       wider than its row, at both sizes and in the help views.
     - **Bengali, at both sizes and in the seeded History** (167–199 issues, most of them the same few strings
       repeated across views): Help's question rows; Compatibility's "Check this computer" (252 px in 159) and
       "Check games…" (182 in 159), and the preview line overlaps; History's "Export report…" (280 in 252), the
       "30 days" / "All time" chips (84 in 77), and the "first seen" lines.
   - The PC can rerun the audit on Windows for you at any time. The full output is in the PC's scratch log; ask the
     owner to have it attach the log if you want every line.
