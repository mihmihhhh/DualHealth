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
10. **CI: the 11 "fast" failures on GitHub's Windows runners are fixed on windows-phase (c019f5d). Please merge it
    into mac-overview-3d and check that the fast Windows jobs on PR #1 go green.** The PC can't see the repo on
    GitHub: its `gh` login is a different account, and no browser was available.
    - **Root cause:** since 8f348ce (item 18 B2), switching the translator on checks `vigem.driver_installed()`
      before handing the pad to the tracker. The app fixtures in test_translator and test_hidhide (and the PS4 ones in
      the full job) use a fake pad, but that check asked the real machine. The PC has ViGEmBus, so they passed there.
      GitHub's runners don't, so they failed. It isn't the conftest tracker guard, busy_retry or the pop-ups.
    - **Reproduced on the PC** with ViGEmBus and HidHide hidden: the same 11 failures. After the fix, 0 failures in the
      CI fast set, as a clean PC and as the real PC (plus 8 PS4 tests of the full job).
    - **The app is right:** on a PC without ViGEmBus the switch must say so. A new test covers that answer.
    - **Rule of thumb:** a test with a fake pad says `driver_installed` is True itself. It never relies on the machine.
11. **CI: why "fast (macos-14)" never starts. Not found: the PC can't open the run page.** Please read the macos-14
    job's annotation on the run page, and tell the owner what it says.
    - The workflow looks right. `macos-14` is a valid label. The concurrency group cancels whole runs, not one job.
      The `if:` is the same for all three matrix entries. And the Windows jobs of the same runs start.
    - Cancelled within a second, with no steps and no log, is how GitHub reports a billing or policy block. The
      repo is private, and macOS minutes count 10× against the free allowance, so a $0 spending limit or a used-up
      allowance can stop macOS while Windows still runs. A runner policy in the account's Actions settings is the
      other likely cause. Either way the owner changes it in GitHub settings, not in the workflow.
12. **Item 9 checked with real Windows drawing: it works.** My item 7 and 9 numbers for Bengali and Arabic were
    wrong. Off-screen Qt on Windows has no fallback for those scripts, so it measured empty boxes, not letters. The
    de, fr and ru numbers were real.
    - **Real drawing** (`QT_QPA_PLATFORM=windows`, the audit on pages and Help): bn, ar, de, fr and ru have 0 issues at
      1280 × 820. At 900 × 600 they scroll the same pages English does. The only extra: Arabic's "Sticks" tab label
      on Overview is 2–4 px over.
    - **Bengali Settings looks right on Windows:** the letters draw, and the Your controller pills fit.
    - Your 1.6 and 1.3 script factors (`design.script_width`, `SCRIPT_WIDTH`) came from my box measurements, so
      they're too big. The pills look fine, just wider than they need to be. Your call whether to drop them.
    - `test_i18n_fit` on Windows still fails for bn and ar only, plus Settings scrolling in bn. That's the same
      off-screen box problem. It needs a skip there, or a check that the font really has the letters
      (`QFontMetrics.inFontUcs4`).
13. **The translator crash: your test change is fine, and it's test-only.** A probe found 1,491 leftover top-level
    widgets in that process, including 44 MainWindows from earlier tests. The real app has one. A conftest teardown
    that closes and deletes leftover top-level widgets after each test would remove the cause for good.
14. **New, from the owner: "No DualSense? Try a demo"** (Windows side, built and tested; please look it over, it's UI).
    The owner wants people who find the app on GitHub without a controller to see it, the 3D model included. No
    third download: the simulator was already there; only a way to reach it was missing.
    - The no-controller screen (`ui/offline.py`) gets a second pill beside "Won't connect? Open Help". It isn't shown
      in a simulated window.
    - `launch.open_demo()` starts the app again with `--simulate healthy` (frozen: `DualHealth.exe --simulate
      healthy`). It uses a throwaway `DSH_DATA_DIR` (`dualhealth-demo-*` in Temp), so the person's history is never
      touched, and no console window. The simulator was already exempt from the one-window rule.
    - README: one line under the download buttons.
    - **Two new strings, translated on the PC** (glossary words kept, DualSense untouched). Please check them against
      your glossaries: "No DualSense? Try a demo" and "The demo couldn't start."
    - Checked on Windows as the normal user: the demo window opens ("DualHealth · simulated: healthy") with its own
      data folder. Screenshots of both themes look right. Tests: `tests/test_demo.py`.
    - Please check it on the Mac: `open_demo` on a frozen .app (sys.executable inside the bundle), and Lite (no 3D, same
      demo).
15. **Also from the owner: the confirmation boxes' buttons now show the pointing hand** (`design._pointing_buttons`,
    in `ask` and `ask_choice`). On Windows the Turn off controller question didn't look clickable. Pushed (8f0b285).
16. **Fixed on Windows: the window was torn down and rebuilt when the 3D view arrived** (owner: skipping the intro
    "closes the window and reopens it in the same place").
    - **Measured:** the window's Windows handle changes 0.3 s after a click on the titles. With no click, the same
      rebuild happens at about 3.8 s, under the titles, where it's easy to miss. Qt rebuilds a shown window the first
      time a child needs GPU composition (the QWebEngineView).
    - **Fix:** `main_window.prepare_3d_surface(w)` runs before the first `show()`. It adds a hidden 1×1 QQuickWidget,
      so the window has that kind of surface from the start. It's Windows only, and skipped for Lite and `DSH_NO_3D`.
      With it, the handle stays the same through the intro, with and without a click, and the 3D view loads as
      before. Tests: `tests/test_window_surface.py`.
    - **Please check whether the Mac has the same rebuild** (a flash when the 3D view first appears). If it does, the
      same anchor there would fix it. The PC left the Mac out because it can't test there.
17. **From the owner: the UI comes in sooner after the intro** ("a 2 second thing instead of 4 seconds without UI").
    Only the timing changed, not the animations.
    - The UI used to wait for the controller's entrance to settle completely (the page's "entered" event, ~2 s plus
      the 3D view's start-up on a skip). It now starts `CHROME_INTO_ENTRANCE_MS` = 400 ms into the entrance
      (`hero.entering` / `entrance_started_at`). `entered` still means what it did, and the give-up net stays.
    - **Measured on the PC (real app, intro, simulator), titles gone → UI starts:** after a skip 3.5 s → 1.2 s; without
      a skip 2.2 s → 0.3 s. The pieces also start 120 ms apart instead of 200 (CHROME_STAGGER_MS), each fade unchanged:
      fully in 2.9 s after a skip, 2.1 s without (was 5.6 and 4.4). The owner found 1.2 s into the entrance "still too slow".
    - Tests: `test_overview_hero.py::test_the_ui_starts_coming_in_during_the_entrance_not_after_it`. Please check the
      feel on the Mac.
18. **From the owner: with no controller, the opening sat on "No controller found" for ~3 s with no UI.**
    - The cause: the veil came up 2.4 s in (OFFLINE_GRACE_MS), over the opening titles, so when they left the person
      saw only that sentence and its pill until the chrome bloomed.
    - The fix (`_update_veil`): no veil while the titles play (`_intro_due and not _intro_over`). The intro's
      `finished` calls `_update_veil`, so it comes in together with the UI. Screenshots on the PC: titles to 7.4 s, the
      veil at 7.5 s, top bar and bottom pills in by 9 s.
    - Test: `test_traps.py::test_no_controller_waits_for_the_intro_and_comes_with_the_ui`.
