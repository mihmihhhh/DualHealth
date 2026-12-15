> **RESOLVED 2026-12-15. Working log or brief for finished work; nothing in it is still open (checked against the code).**

# Shared brief: minor-fix round after the final audit (2026-12-13)

Read this whole file first. Then read your own task in the spawn message.

## Context
- App: DualHealth, PySide6 desktop app for DualSense health. Repo: `~/side-projects/dualsense-health`.
  Use only `.venv/bin/python` and `.venv/bin/ruff`, never the system Python.
- The audit to fix: `docs/ux-audit-2026-12-13.md`.
  - Codes: N-x = new findings; P2-x / P3-x = old findings, with their status table.
  - For details of an old item, see `docs/ux-audit-2026-12-12.md`.
  - What is already fixed: `docs/PROJECT_NOTES.md` §60–§64.
- Several helpers work in parallel, and **each owns a fixed set of files**.
  - Edit ONLY your own files. You may also create new test files named `tests/test_fix_<area>_*.py`.
  - If you need a change in a file you don't own, do not make it. Write it in your report instead.
  - Never touch `src/dualsense_health/ui/view3d/` or `ui/widgets/glyphs.py` `OrbitView`. Another session is building the 3D controller there.
- Shared files are owned by the lead:
  - `design.py`, `theme.py`, `pages/common.py`, `main_window.py`, `glyphs.py`, `notice.py`, `offline.py`, `register.py`, `dashboard.py`.
  - You may *use* what they provide, as listed below.

## Shared tools already available (use them)
- `pages/common.py`:
  - `prose(text, name="muted", width=600)` and `set_prose(label, text)`: running text with a 150 % line height, paragraph spacing (blank line = new paragraph) and a 600 px reading measure. Use them for **every text longer than one line**.
  - `why(summaries)` gives the first sentence of each non-good summary, for the page's status line.
  - `verdict_badge`, `clear_badge`, `label`, `hint`, `menu_pill`, `actions_bar`.
- `design.py`:
  - `ask(parent, title, text, yes, no="Not now") -> bool` is the app-styled confirm, with the safe answer as default. Use it instead of `QMessageBox`.
  - Also `Pill`, `fade_in(widget)`, `fade_out(widget, then=None)`, `eased`, `run`.
- Simulator: `src/dualsense_health/sim/driver.py` `AppDriver(scenario, mode="dark"|"light", size=(w, h))`.
  - It runs the real window offscreen.
  - Methods: `.page(name)`, `.sim.*` (press/hold/move_stick/set_triggers/touch/set_battery/unplug), `.pump(s)`, `.shot(path)`.
  - Scenarios are in `sim/device.py` `SCENARIOS`.
  - Always set `DSH_DATA_DIR` to a scratch folder and `DSH_SILENT=1`.

## House rules for every change
1. **Readability (owner's explicit request).** Text needs empty space and symmetry.
   - Paragraphs: at most ~600 px wide, line height ~150 %, real paragraph gaps, no walls of text.
   - Break long explanations into short paragraphs or steps. No orphan single words on a last line, where shortening the text fixes it.
   - Keep consistent left edges, and centre what is centred.
   - Same spacing between equal things.
2. **Words (UX audit P2-11/12/13).** Plain English, short sentences, no jargon on the main line.
   - Raw units belong in tooltips or a details line: mg, px, °/s, "zone 3", "g", "hw_info".
   - Result states, after the dot: **good · worth a look · needs attention · retest** (retest = the measurement was disturbed).
     - Use a more specific word only if it is clearly better for the user, e.g. "not moving" may stay in the detail sentence.
   - Action buttons: verb first, "Check …" for measurements. Examples: Check drift, Check range, Check motors, Check actuators, Check steadiness, Check connection.
   - The same thing gets the same name on every page.
3. **No layout jumps.** When a result, an ask row or a card appears, reserve its space or animate opacity only. The hero must not move.
4. **Status lines clear themselves.** A one-off message (error, "not available…", "Disconnected…"):
   - fades out after ~6 s;
   - also clears on page show and on reconnect;
   - never stays as a permanent headline.
5. **Explain before the click.** If something can't work in the current state (e.g. needs the USB cable), the control says so before you click it: disabled, with the reason as a tooltip and a short faint line. Not only after clicking.
6. Keep every existing behaviour and safety check. In particular, never weaken the calibration and permanent-save safety code.
7. Code style:
   - ruff clean, max line 120.
   - Comments say *why*, briefly, citing the audit code, e.g. `(UX audit P2-4)`.
   - No new dependencies.

## Verify before you report
- `.venv/bin/ruff check <your files>` is clean.
- Run the existing tests that cover your files (grep `tests/` for your page names and classes) plus your new tests. They must pass.
  - Do NOT run the whole suite (it takes ~25 min; the lead runs it).
  - If an existing test asserts the old wording or behaviour that you deliberately changed, update that assertion. Say so in your report.
- Screenshots:
  - Render your pages and flows with `AppDriver` in **dark and light** at **1280×820 and 930×600**.
  - Save them to `<local media folder>/ux-fixes/<area>/`.
  - **Look at them** (view_image) and fix what is off: clipping, jumps, cramped text, asymmetry.
- Write a short entry `docs/notes-incoming/<area>.md`: one line per item (audit code → what changed → test or screenshot name), plus anything you could not do and why.

## Final reply to the lead
In under 250 words:
- items done, with their codes;
- items not done, and why;
- files changed;
- tests run, with pass counts;
- any change you need in a file you don't own.
