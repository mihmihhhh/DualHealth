> **OPEN: work in flight. The Windows checks below are still owed by the PC agent.**

# Translator keeps running after the window closes: Windows test plan (item 18)

Built on the Mac with fakes (tracker, ViGEm, HidHide, the HID device). The Mac can't run the translator, so every step
below is the first real run. Design and traps: `docs/PROJECT_NOTES.md` §99.

**Setup.** Normal user (not admin). DSX and Steam closed unless a step says otherwise. ViGEmBus installed. Accept the
notice (it shows again because it changed: version 5) and switch the translator on from the PS to Xbox page.
For the tools: `uv run python tools/ps4_translator_check.py --live --xbox --wait` (Xbox) and `--live --wait` (PS4).
Data folder: `%APPDATA%\DualSenseHealth`. Logs: `tracker.log` there (one line per start/stop/error, beside
`tracker.pid`) and `logs\tracker.log` (tracebacks). Look for the lines in **bold** below.

**How it works, in one breath.** While the translator is on, the background tracker plugs in the one virtual pad and
keeps it, window open or closed. The window only asks (settings) and reads the tracker's state file
(`translator_state.json`). Only if no tracker can start does the window run a pad itself, and then it asks before
closing.

## The 9 steps

1. **Close the window, Xbox.** Translator on (Xbox), tracker line says **translator on: games see an Xbox
   controller**. Close the window (no question should appear: the tracker holds the pad). The check tool, or an
   Xbox-only game, still sees the pad and every input still arrives.
   *Look for:* Game Controllers list shows one pad before and after; tracker.pid process still alive in Task
   Manager; `translator_state.json` in the data folder refreshed every second.
2. **The same in PS4 mode** (`--live --wait`): every input, touchpad, motion. Switching Xbox↔PS4 with the window open
   swaps the pad within about a second (one pad at any moment).
3. **Reopen the window while a game is reading.** The game never sees the controller drop: no gap, never two virtual
   pads (Game Controllers shows one, same player number before and after).
   *Look for:* no new **translator on** line in tracker.log when the window opens; no pad churn in the check tool's
   output.
4. **Turn the translator off from the window.** Within about a second the virtual pad is gone, rumble is off and
   the light bar is back (the window's own colour, or blue). Tracker line: **translator off**; with background
   tracking also off, the tracker process ends (**stopped normally**).
5. **Bluetooth, steps 1–4.** Unplug the cable first; the controller stays on over Bluetooth. Also hammer rumble from a
   game or `tools/xbox_translator_stress.py`: no freeze, no stalled link (a stalled write pauses sending for 2 s;
   the stop is never lost).
6. **The DualSense dies or disconnects while only the tracker translates** (window closed). The game gets a neutral
   pad (nothing held down) and keeps its controller; reconnecting (cable or Bluetooth) carries on with the same pad.
   *Look for:* the pad never disappears from Game Controllers during the drop.
7. **Kill the tracker** (Task Manager: End task on the tracker process). The virtual pad goes away. With HidHide
   hiding on, the DualSense stays hidden until the next start, then is undone: open the window (or the tracker
   starts at login). The window notices the tracker is gone and starts one again (~3 s), or after ~10 s runs the
   pad itself. *Look for:* `hidhide_journal.json` gone after the next start; HidHide's own list back to what it was.
8. **Sign out and back in with the translator left on.** The tracker starts at login (the start-at-login entry is
   registered whenever the translator is on) and plugs the pad in, **only if** the notice was accepted and the
   setting is on. Check both negatives: accept never given (fresh data folder) and translator switched off: nothing
   starts.
9. **CPU and memory of the tracker while translating:** `uv run python tools/background_bench.py --tracker` with a
   real controller, or Task Manager during a game. Mac estimate (fake pad): ~10 µs per report = 0.25 % of a core at
   250 Hz. On Windows the pad updates add driver time, so expect a few percent at most; if it is above ~5 % or
   memory grows over an hour, look at it.

## Extra checks that only Windows can answer

- **Hand-over from the window (fallback path).** Only if the tracker can't start: the window runs the pad itself and
  closing it asks: *Your game will lose its controller.* (Keep it running in the background / Close anyway / Keep the
  window open). To force it: kill the tracker and block its restart (rename the exe copy), switch on from the
  window, close it. *Keep it running* must give the tracker the pad without the game losing it; for a moment (well
  under a second) both pads exist, then the window's goes. Esc/Cancel keeps everything as it was.
- **Close anyway** switches the translator off for good (the setting goes off), so the tracker does not bring it back.
- **HidHide on (hiding switch):** with the tracker holding the pad, the game sees one controller; the window still
  sees the DualSense (same program path, `own_image`: the tracker is the same exe as the window). If the window
  shows a blank DualSense with hiding on, the whitelist path differs between window and tracker (from-source
  launches): report it.
- **Settings ▸ Track in the background off** while the translator is on: recording stops, the translator keeps
  going, the line says *Only the translator is running in the background.*
- **Uninstall / Delete everything:** both end the tracker and the translator.
- **Window open + translator on:** the window shows *On: games see…* from the tracker's words; the history is
  recorded by the window only (no doubled minutes in History).

## What to send back

`tracker.log` and `logs\tracker.log` from the data folder, the output of the check tool, and for any failing step
which of: pad vanished, two pads, input missing, light/rumble stuck, CPU high.
