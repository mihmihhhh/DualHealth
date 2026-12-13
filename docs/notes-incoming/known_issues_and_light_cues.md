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
