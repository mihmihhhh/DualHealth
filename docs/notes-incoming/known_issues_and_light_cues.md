> **RESOLVED 2026-12-15. Known issues, light cues, welcome, About and Delete everything all have screens now (checked in ui/). The open range question is in docs/LIMITATIONS.md.**

# For the Mac UI session: Known issues and light-bar cues (from Windows, 2026-12-13)

The owner asked for both. All the logic is built, wired and tested on `windows-phase`. Nothing here is
platform-specific: it is the same shared code on macOS. **The screens are yours.** There is no UI for either yet.

## 1. Known issues (History)

A lasting, dated record **per controller** of what went wrong and when it was first noticed, so that a person
remembers ("L1 started bouncing on 13 Dec") instead of being startled each time. A newly connected controller
shows only its own issues (owner's rule).

**Read it:** `health.issues.known(store, cid) -> list[Issue]`. Open issues come first (bad before watch, newest
first), then resolved ones. `issues.open_count(store, cid)` gives a badge count.

`Issue` fields: `key, title, level ("watch"|"bad"), status ("active"|"resolved"), first_seen, last_seen, resolved,
times, source, detail, log`, plus `.active`, `.quiet(now)` (open but unseen for 14 days: say "not seen since …"),
and `.first_source()` (where it was first noticed).

`log` lists every change, oldest first: `{"ts", "what", "level", "source", "text"}`. The `what` values are
`noticed | confirmed | worse | better | resolved | returned`. Repeat sightings only update `last_seen`/`times`; they
add no log line. Use this list for the timeline in the UI.

`issues.SOURCES[source]` gives plain words for "where": "during play", "Checkup", "the bounce test", …

**Who feeds it (already wired):**
- Tracking and the app's own recording: `HealthRecorder` runs `issues.sync_history` 5 minutes after it starts and
  then every hour, on its own thread. It uses History's 30-day verdicts: sticks, buttons, phantom, stuck, spikes,
  signal, battery, impact.
- Checkup → `checkup:<kind>`. The internal check → `internal:<key>`.
- Buttons bounce test, Sticks drift/range, a kept verified calibration (it resolves drift/range), Triggers
  range/motor, Haptics, Sound & light (speaker/headphones/lights answers, mic, speaker→mic), Touch & motion.
- A retest result ("moved", "two buttons", unfinished circle) is never recorded.
- Pages use `issues.report_result(hub, key, verdict, title, detail, source)`, which never raises.

The same key is used from every source: `button:l1:bounce` from play is **confirmed** by the bounce test and
**resolved** by a clean one. Once resolved, it reopens only on evidence dated **after** the fix (the old minutes in
the 30-day window can't reopen it).

**Storage:** two new tables, `issues` and `issue_log`, in history.sqlite. The change is additive (old files gain
them), and "Delete all history" removes them too.

**UI to build (your call on the look):** a "Known issues" section in History for the selected controller. For each
issue: title, level, "first noticed <date> <source>", the latest change, and a short timeline from `log`. Resolved
issues go in a collapsed group. Show "quiet" issues gently. Maybe a count on the History item.

## 2. Light-bar cues (optional guidance)

These follow a test by the controller's own light, as in the L1/R1 bounce stress test the owner liked. White means
get ready, blue means do it, red means stop/hands off, green means done.

`diagnostics/light_cues.py`:
- Setting `"light_cues"` is **off by default** (monitor.settings). It needs a switch in Settings.
- **The lights must be confirmed first.** The cues are offered only on a controller whose person answered **Yes**
  in Sound & light ▸ Side light colours (stored as a History event per controller). A later **No** locks them
  again. Nothing on the controller can tell us whether its LEDs work, so a person has to say so.
  `light_cues.available(hub, test) -> (ok, why_not)`. Use `why_not` as the disabled switch's tooltip.
- Never in the internal check (owner) or in Sound & light's own light tests (`NEVER`).
- `cue = LightCue(hub, test)`. Then `cue.show("ready"|"go"|"stop"|"done")` (or the `READY/GO/STOP/DONE` constants,
  each with `.colour` and `.meaning`), and `cue.end()` when the test ends, is cancelled or disconnects. `end()` puts
  the light back and is safe to call twice or after a disconnect. Everything does nothing when the setting is off,
  so pages can call it unconditionally.
- The test names in `TESTS` are bounce, drift, range, trigger range/motor, haptics, touch/motion, checkup and
  calibration. Choosing which moment of each flow gets which phase is up to you. The bounce test is the model: ready
  → go while tapping → done.

## 3. Other things from Windows you should know

- **"Impossibly short" presses depend on the report rate.** Bluetooth on Windows gives ~690 reports/s (the Mac
  gives ~66), so blips under 5 ms are visible there, and the History verdict can flag a button sooner on Windows.
  The owner's L1 showed 13 in 627 presses over 3 matches. A stress test confirmed mild early wear (1 re-press at
  1.2 ms in 89 taps). Keep it in mind if a Windows report looks harsher than a Mac one.
- **Range calibration over Bluetooth** works on Windows (`device.BT_RANGE_ON = {"win32"}`). It is temporary and
  Undo is a restart; Keep still needs the cable. To allow it on the Mac, add `"darwin"` after a hardware test there.
  Open question: does a temporary range survive plugging the cable in?
- The `⌃` glyph on the menu pill draws as a box on Windows (fonts).
- Windows keeps "Cross/Circle" words instead of ✕ ○ where the glyphs don't render.
- `audio_lights` page: `page.hint` was removed with UX #17. The mute-button line it carried is gone, so check
  whether you want it back somewhere.

## 4. More screens to build (added 2026-12-14, §84)

All the logic is done and tested; only the look is yours.
- **Welcome notice (first launch).** `about.welcome_due()` says when it's due; `about.welcome_seen()` is the
  "Got it" button. The words are `WELCOME_TITLE`, `WELCOME_LEAD`, `WELCOME_POINTS` (title + text each),
  `WELCOME_BUTTON` and `WELCOME_FOOT`. Show it after the intro and before the controller registration, as an opaque
  sheet like `ui/register.py`. Keep the words as they are: tests check they're true.
- **Settings ▸ About.** `about.facts()` gives the rows (version, system, data folder, logs, licence, trademarks).
  Add a "Read the welcome again" link, an "Open licences" link to `about.licences_dir()`, and "Copy for a bug
  report" (`about.support_text()`, which has nothing personal in it).
- **Settings ▸ Your data ▸ Delete everything.** Call `storage.wipe.everything(store)`. Its confirmation must say
  what goes: the history, the controller names, the saved calibrations Restore uses, settings, logs and backups.
  Calibrations kept on the controller stay on the controller. Make "Keep" the default.
- **Settings ▸ Your data ▸ Open logs**: the `applog.log_dir()` folder.
- `ui/main_window.py` `main()` gained a few logic lines (the log, one window, the login-entry repair, the version).
  Please keep them if you change it.

## 5. Xbox translator screens (added 2026-12-14, §85)

Windows only, and working on the owner's controller. On the Mac, show it as unavailable with `notice.UNSUPPORTED`,
or hide it.
- **Settings ▸ Xbox translator:** a switch. Its line comes from `win.translator.status()` → (state, words), with
  state one of unsupported / no_driver / ready / running / error. Refresh on `win.translator.changed`.
- **First time on:** show the notice (`translator.notice`: `TITLE`, `LEAD`, `POINTS` (title, text), `AGREE`,
  `CANCEL`). On agree, call `notice.accept()` then `win.translator.set_enabled(True)`, which returns (ok, words).
  Off: `set_enabled(False)`. Keep the words as they are (tests check them).
- Pressing PS on the virtual pad is the Xbox Guide button, which may open the Windows Game Bar. A one-line hint near
  the switch would help.

## 6. Xbox translator: the notices are a must (owner, 2026-12-14, §87) — overnight task

The owner: *"these notices are important since someone downloading it for the purpose of xbox input translation needs
to be alerted."* People who install DualHealth to use the translator must see, before it turns on: the risks, what it
needs on their PC, and that DualHealth installs nothing. The Windows session built working screens; **please review
and polish them visually** to the app's standard, keeping the behaviour and the words below.

**Already built (Windows, logic plus a first version of the screens):**
- `ui/translator_sheet.py` `TranslatorSheet`: a full-page sheet like `RegisterSheet`.
  - Eyebrow "XBOX TRANSLATOR", the lead, then the four `notice.POINTS` in a 2 × 2 grid: you choose what to install,
    anti-cheat, one controller not two, stays on this computer.
  - Then **"What it needs on this PC"** (`notice.requirements()`): ViGEmBus (required) and HidHide (optional). Each
    shows Installed / Not installed, plus a "Download page" pill that only opens the maker's official page in the
    browser. Without ViGEmBus, "Turn it on" is disabled and `notice.NEED_VIGEM_FIRST` explains why.
  - Buttons "Not now" (focused, the default) and "Turn it on". **Enter, Esc and ○ all decline**; only a click
    agrees. Opened by `MainWindow.ask_translator()`; agreeing calls `notice.accept()` then
    `translator.set_enabled(True)`.
- **Settings (Windows only, `sys.platform == "win32"`):** an "Xbox translator" row under "This app".
  - Switching on opens the sheet if the notice isn't accepted yet or ViGEmBus is missing.
  - The live line under the row comes from `translator.status()` plus `translator.hide_status()`: on / player N /
    missing driver / hidden from games.
  - No heading of its own, because Settings must fit 1280 × 820 without scrolling (N-10 test).
- **The Mac shows nothing new.** A test builds Settings with `sys.platform = darwin` and checks there's no row.
- Screenshots at 1280 × 820 and 1280 × 720, light and dark, were checked: everything fits, nothing is cut off.

**Please do (visual only; keep the words, they're tested in tests/test_translator_ui.py and test_translator*.py):**
1. Polish the sheet: spacing, the needs list alignment (name / why / state / pill), a clear but calm warning tone
   for the anti-cheat point, the disabled "Turn it on" look.
2. Decide whether the welcome notice (`about.py`, WELCOME_VERSION) should mention the translator ("optional, off
   until you switch it on, needs drivers you install yourself"). If so, bump `WELCOME_VERSION` so everyone sees it
   once.
3. About / the help FAQ: one short entry, "Using the Xbox translator", with the same three facts: risks, what it
   needs, nothing installed by DualHealth.
4. Settings row: make sure the status line reads well in both themes when it shows an error.
5. A hint that PS on the virtual pad is the Xbox Guide button (it may open the Windows Game Bar).
6. **Find the row a better home in Settings.** Under "This app", the left column ends 48 px below the right (the
   column-balance test allows 30), so that test currently skips the Windows-only row. A "Games" heading in the
   right column made Settings scroll at 1280 × 820 instead. Whatever you choose, remove the skip in
   `tests/test_explore_flows_help_settings.py::test_the_two_columns_end_at_about_the_same_height`.
You can see the screens on the Mac too: `AppDriver` plus `win.ask_translator()` work there. Settings simply has no
row on macOS.
