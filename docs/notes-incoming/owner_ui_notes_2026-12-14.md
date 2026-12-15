> **RESOLVED 2026-12-15. Items 1-18 are in the app (gyro switch, light bar, First noticed, History conclusion, Export right, Compatibility page, background translator). Item 18's Windows checks stay open in translator_background_test_plan.md.**

# Owner's UI notes, 2026-12-14: for the Mac agent

Pull `windows-phase` first. It holds your mac-overview-3d merged in, plus:
- Stray-window fixes (known_issues.IssueRow and common.status_slot now only ever *hide* a widget before it has a
  parent; trap: tests/test_no_stray_windows.py);
- `fade_in` doing nothing while AWAY (§94).

**The Windows agent is moving the Xbox translator out of Settings into its own "PS to Xbox" page** (Windows only,
in the dropdown). Pull before translating Settings strings, to avoid conflicts.

**Yours (UI), in the owner's words where it helps:**
1. **Overview gyro:** off by default, with a switch to turn it on, close to "Free view". The gyro test stays where
   it is. The camera-undo icon "is a bit weird": find a clearer one.
2. **Overview sticks:** "when using the joysticks on overview, I believe it's not doing the full motion". Check
   that the 3D stick tilt reaches its full range at full deflection (view3d mapping and limits).
3. **Lighting on the Overview and on the light test:** turn the light bar on or off, and pick colours, including
   the white profiles.
4. **Light cues:** not as a line in the bottom corner of the test pages. Put the choice in a hover on the Fix
   button ("do you want the light-cues help or not").
5. **Known issues:** the date repeats ("messy"). Show it once, as "First noticed".
6. **"Needs attention" is too harsh.** The owner's remote: 6 bounces in 1,511 presses "is fine, still playable",
   and red is too strong for that.
   - Tell the person whether an issue is fixable here (calibration and the like) or needs physical repair.
7. **History conclusion:** a calm summary such as "Controller is playable: these don't affect normal play", when
   true.
   - It must never give a false "all fine" (or a false alarm). Build it with fake scenarios and traps, as
     the games check was built (tests/test_game_translator_advice.py).
8. **Export report:** always on the right, so you don't have to scroll to it.

**Windows findings on your code, FYI:**
- Every QtWebEngine run on Windows logs ~100 Chromium GPU errors ("context lost", d3d_image_backing) at startup;
  the view still renders.
- The 3D view costs ~775 MB on Windows: the app was 615 MB plus 270 MB in QtWebEngineProcess, against ~110 MB
  without it.
- See mac_optimising_brief.md for the pause-when-AWAY request.

**Failing on windows-phase after merging mac-overview-3d (it fails before the Windows changes too):**
- `tests/test_explore_shell_chrome.py::test_action_row_is_centred_on_every_page[size0]`: the Overview's action row
  is 4 px off centre at 930 px (350–588).

**Done on Windows since:** the PS to Xbox page (ui/pages/xbox.py, widgets/xbox_pad.py; Settings has no Xbox row now,
and its Windows-only spacing is gone); Ctrl+1–9 still end at Help (the new page takes no number); the Sounds row and
FAQ no longer show "⌘" on Windows (a box there); test_intro compares paths with as_posix(). Notes §97.

---

## Round 2 (owner, after seeing the PS to Xbox page): yours to finish

**9. PS to Xbox page: finish the UI.** The page works and is tested; it needs your design pass.
- **The Xbox pad drawing is still too close to the text under it.** Give it real air, as on the test pages.
- **The wording reads badly** ("They have nothing like Steam Input… this is the fix"). Rewrite all the page's text
  plainly and properly, without changing what's true:
  - Steam games don't need it: Steam Input does this already, and with both on a Steam game sees two Xbox
    controllers.
  - Epic, the EA app and other launchers have no such layer. Researched 2026-12-14; the owner has both launchers
    but no games in them yet, so it's untested with a real game.
  - Anti-cheat: not fully tested, and using it with online games that have anti-cheat is the person's own
    choice.
  - Two controllers: install HidHide, then turn on the hide switch.
- **Say how HidHide joins in.** The owner asked "how will someone know that once they install HidHide we will
  automatically link it?" The page must say that, once HidHide is installed, DualHealth finds it by itself and
  the switch becomes available.
  - Also say that HidHide may need a controller replug (or a restart) the first time; the `HIDE_REPLUG` state
    already covers that live.
- **Logic already in place** (keep it):
  - Hiding is opt-in (`notice.HIDE_DEFAULT = False`, and the settings default is off).
  - Turning it on asks first (`XboxPage._confirm_hide`, design.ask).
  - The switch is disabled with a "Get HidHide" maker's-page button while HidHide isn't installed.
  - `NOTICE_VERSION` is 3 (anti-cheat wording), so people agree again.
- **Tests that pin the behaviour:** tests/test_xbox_page.py (20 tests). Change wording freely, but keep the facts.

**10. Intro waves:** in the first second, the waves should come in fast, "like a whip", then slow down smoothly
into the slow background shape.

**11. Theme switch freezes everything (sound included).** The owner found it: clicking light/dark freezes the whole
app, so the click sound and every animation stop together. Measured on Windows (i5-12600K): `_apply_theme` takes
**240–280 ms** on the main thread, almost all of it `QApplication.setStyleSheet` repolishing every widget. The audio
engine itself never ran dry (0 underflows, longest gap 44 ms), so the fix is making the switch fast, not the sound.
Ideas:
- Restyle the visible page first and the hidden pages lazily, when they are next shown.
- Or change colours through the palette and properties instead of replacing the app-wide stylesheet.

Keep the 30 ms delay so the click starts first.

**12. Say plainly that DualHealth never takes over the controller.**
- The owner asked for a "tracking only" mode so DSX, Steam Input and other translators keep working. They already
  do:
  - the background tracker only reads (opened shared, `device.share_with_games`) and never writes to the
    controller;
  - the open app writes only during a test the person starts, or when they turn the Xbox translator on (off by
    default).
- Recommended (owner to confirm): **no extra switch.** One plain sentence instead, where people would worry (the welcome
  screen, and Settings ▸ Track in the background), for example: "DualHealth only reads your controller. Your
  games, Steam Input and other tools keep working as usual."

**13. PS4 mode on the PS to Xbox page (new, §98).**
- The translator now has a "Games see: Xbox / PS4" choice (`XboxPage.kind_row`, two pills, `_show_kind`).
- In PS4 mode:
  - the switch's title becomes "PS4 translator";
  - the Xbox pad drawing and its count hide;
  - a plain line ("A PS4 controller: games see your own buttons") shows instead.
- Yours:
  - draw a PS4 pad for that side, so people can test every input in PS4 mode too (the report is
    `translator/ds4.py`; `ds4.unpack()` gives the fields);
  - the page is now taller than an 820 px window, so the last two facts need room;
  - there's a 2–4 px sideways shift between the two modes;
  - the page's name: "PS to Xbox" no longer covers it all. Maybe "Translator"? Owner to decide.
- Tests pinning the behaviour: tests/test_xbox_page.py (the last two) and tests/test_ps4_translator.py.

**14. A crash in `theme.apply` (found 2026-12-14, existed before the PS4 work).**
- Running `tests/test_explore_flows_help_settings.py` then `tests/test_intro.py` in one pytest process crashes Python
  ("Windows fatal exception: access violation") inside `ui/theme.py` line 237, `apply`, called from test_intro.
- Each file passes on its own. The same crash happens on commit 2bd5bbf, before the PS4 work.
- Probably a widget from an earlier test's window is restyled after it's gone. It's worth a look together with the
  theme-switch freeze (item 11), since both go through `apply`.
- (13, continued) The texts you lay out changed for PS4 mode:
  - the notice is now titled **"Controller translator"** (NOTICE_VERSION 4) and its lead covers both modes;
  - the welcome lead has a translator sentence on Windows (WELCOME_VERSION 3);
  - the FAQ entry is "Using the translator (Xbox or PS4)".
  Check that they still fit the sheets at the smallest window.

**15. History needs 6 px of scrolling at 1280 wide** (`tests/test_fix_history_settings_ui.py::
test_history_fits_without_scrolling_at_1280`). It already failed on commit 2bd5bbf, before the PS4 work, probably
after the latest History or Known issues layout changes.

**16. A Mac download (new README, 2026-12-14).**
- The README now has a one-click Windows download: the latest GitHub Release's `DualHealth-setup.exe`, published by
  CI on a version tag.
- For the Mac it says "a Mac download is on its way" and points to docs/DEVELOPMENT.md (run from source) until then.
- Yours when you get to packaging:
  - a `DualHealth.app` in a `.dmg`, built from the Mac, ideally signed and notarised;
  - a matching "Download for Mac" button. `docs/assets/download-windows-*.svg` is the pattern: one for each GitHub
    theme.
- `tools/readme_shots.py` re-takes the README pictures after your UI pass (it needs a real screen, and supports the
  Mac too).
- DualHealth Lite (no 3D view) will want its own download button next to these, later.

**17. The very last step: `docs/FINAL_PRESENTATION_PASS.md`.**
After all of the above (and DualHealth Lite), work through that checklist, so the GitHub page matches the finished
app. That covers:
- re-taking the pictures (`tools/readme_shots.py`, `tools/social_preview.py`);
- checking every README claim against the finished UI, and rewording or explaining anything that changed;
- the Mac and Lite download buttons;
- the merge to main (the landing page), and the first release.

**18. The translator stops when the window closes, and nothing warns about it (owner, 2026-12-14, important).**
- The owner expected the translator to keep working after the window closes: "if they play a game and then close
  the window, the controller still works". It doesn't today.
  - `MainWindow.closeEvent` → `shutdown_once` → `AppTranslator.shutdown` unplugs the virtual pad.
  - A game loses its controller mid-play.
  - The background tracker keeps running, but it only reads.
- The words say "only while DualHealth is open" (the notice's "Stays on this computer" point, the FAQ, `XBOX_SUB`
  on the page), but nothing says it at the moment it matters.
- **Minimum (do first):** closing the window while the translator is on asks first. For example: "Your game will
  lose the controller. Keep the translator running in the background / Close anyway". Plain words; a test for both
  answers.
- **The full fix (recommended):** the background tracker runs the translator after the window closes.
  - `translator/engine.py` is Qt-free on purpose ("in the app or, later, the background tracker").
  - The tracker already reads every DualSense report (opened shared) and already undoes HidHide after a crash
    (`monitor/tracker.py`, §87).
  - Its needs:
    - the notice accepted and the translator setting on;
    - Xbox/PS4 from `notice.kind()`;
    - rumble and light sent from the tracker, at the same RUMBLE_HZ limit, with `tools/_bt_common`-style care over
      Bluetooth;
    - a clean hand-over between window and tracker, so there are never two virtual pads or a gap a game would
      notice;
    - stopping when the person turns it off, or quits from the tracker.
  - Traps: hand-over both ways, a crash in either process, the DualSense dropping while only the tracker runs, and
    Bluetooth.
  - Then every text changes from "only while DualHealth is open" to what's true, for example "keeps working after
    you close the window, until you turn it off": the notice (raise NOTICE_VERSION), the FAQ, the page, the README
    and LIMITATIONS.
- Whichever is done, the wording must say clearly, in one place a player sees before playing, what happens to the
  game's controller when the window closes.
- **Built by the owner with the Mac agent; tested on the owner's Windows PC afterwards.** The Windows test plan, all
  as the normal user, with DSX and Steam closed unless a step says otherwise:
  1. Translator on (Xbox), then close the window. `tools/ps4_translator_check.py --live --xbox --wait` (or an
     Xbox-only game) still sees the pad, and every input still arrives.
  2. The same in PS4 mode (`--live --wait`): every input, the touchpad and motion.
  3. Reopen the window while a game is reading. The game never sees the controller drop: no gap, never two virtual
     pads (Windows' Game Controllers list shows one).
  4. Turn the translator off from the window. The virtual pad is gone, rumble is off and the light bar is back.
  5. Bluetooth, the same steps 1–4. Unplug the cable first; the controller stays on over Bluetooth.
  6. The DualSense dies or disconnects while only the tracker translates. The game gets a neutral pad (nothing held
     down); reconnecting carries on.
  7. Kill the tracker process (Task Manager). The virtual pad goes away, and HidHide, if it was on, is undone at the
     next start.
  8. Sign out and back in with the translator left on. It comes back only if the notice was accepted and the
     setting is on.
  9. CPU and memory of the tracker while translating, with `tools/background_bench.py --tracker`. It must stay light,
     because it runs while people play.

**19. One edition installed at a time (owner, 2026-12-15).**
- Lite and the full app are no longer installed side by side: both are free, and side by side was never tested.
- On Windows, each Inno setup finds the other edition, asks, and uninstalls it quietly first. The history is kept, so
  the new edition carries on (docs/RELEASE_LITE.md ▸ One edition at a time).
- The README's Lite line now says "install one or the other".
- **Mac: do the same (owner's decision, 2026-12-15; a task, not a suggestion).** Only one edition on a Mac too. A
  dragged-in `.app` can't be blocked by an installer, so the app does it at launch:
  - If the other edition's `.app` is found (`/Applications` and `~/Applications`, by bundle id
    `app.dualhealth.DualHealth` / `app.dualhealth.DualHealthLite`, not by name), show a sheet that matches the
    Windows wording: "*X* is also on this Mac. Only one of the two should be installed. Move *X* to the Bin? Your
    history, settings and calibrations are kept: both use them."
  - Before moving it: stop the shared tracker if the other edition's program started it, and remove its
    LaunchAgent if it points at the other app. Then tell the person to switch background tracking on again, as
    Windows does.
  - If the other app is open, say to quit it first (the one-window lock already tells you).
  - "Not now" is allowed, but ask again at the next launch. Never delete anything without a yes. Move to the Bin
    (NSWorkspace recycle), never `rm`.
  - Translate the new strings (12 languages) and fit-audit the sheet.
  - Tests: found or not found, by bundle id; the yes, no and "it's open" answers; tracker and LaunchAgent handled;
    data untouched.
  - Then make RELEASE_LITE.md's "On the Mac" paragraph and the README's Lite line say it for the Mac too.
- The tracker and login-entry code that copes with both present stays as a safety net. Don't remove it.
