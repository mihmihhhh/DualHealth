> **RESOLVED 2026-12-15. Working log or brief for finished work; nothing in it is still open (checked against the code).**

# Brief: fix round after the UX exploration (2026-12-13, evening)

Read this first, then `docs/ux-explore-2026-12-13.md` (the findings, numbered #1–#33), then your own task.
Also read `docs/notes-incoming/BRIEF.md` for the house rules: readability, plain words, no jumps, messages fade,
explain before the click, tests, ruff and line length 120. They all still apply.

## What the owner wants (direct quotes and decisions, today)
- "Minimal", "calm", "everything centred and symmetric", "text with enough empty space", nothing that "reads too
  AI".
- Navigation is ONE dropdown pill at the top centre (`ui/page_menu.py`).
  - **No dot** marks the current page in the list: the owner asked to remove it, so keep only the highlight.
    Ignore that part of finding #4.
- The bottom-left hint text is gone on purpose. Do NOT bring it back. If a page needs an idle instruction, it is
  ONE quiet line in the page itself, under the hero (finding #5/#9).
- Background: plain, with neutral flowing lines. No blue glow, no dots. Blue accents should go too (#8); the status
  colours green / amber / red stay.
- The sticks never navigate; only the D-pad does.
- Background tracking stays off by default.

## Ownership (parallel helpers: edit ONLY your files)
- **shell**: `ui/main_window.py`, `ui/page_menu.py`, `ui/hold_hint.py`, `ui/design.py`, `ui/theme.py`,
  `ui/widgets/*`, `ui/offline.py`, `ui/register.py`, `ui/intro.py`, `ui/notice.py`, `ui/gamepad_nav.py`.
- **flows**: `ui/pages/sticks.py`, `calibrate_card.py`, `range_card.py`, `fine_centre.py`, `landing_centre.py`,
  `flow_fx.py`, `persist.py`, `troubleshoot.py`, `faq.py`, `connection_compare.py`, `games_check.py`,
  `settings_page.py`, `diagnostics/sticks.py` (wording only).
- **pages**: `ui/pages/buttons.py`, `triggers.py`, `haptics.py`, `sensors.py`, `history.py`, `dashboard.py`,
  `common.py`, `ui/checkup.py`, `ui/internal_check.py`.
- **Nobody** touches `ui/pages/audio_lights.py` or `haptics/audio.py`/`diagnostics/audio.py` (the Windows session is
  working there), or `ui/view3d/` (the 3D session).
  - Sound & light finding #17 goes to the Windows session as a note. Write it in your notes file if you're
    "pages".
- Need a change in someone else's file? Write it in your notes file, don't make it.
- New tests go in `tests/test_explore_<area>_*.py`. Update old tests only where they assert behaviour you changed
  on purpose, and say so.

## Verify
- `.venv/bin/ruff check <your files>` must be clean.
- Run the tests that cover your files (grep `tests/`) plus your new ones. Not the whole suite.
- Run `tools/centre_check.py` for your pages, and take screenshots in dark and light at 1280×820, 930×600 and
  1920×1080 into `<local media folder>/ux-fixes2/<area>/`. Look at them and iterate.
- Notes: `docs/notes-incoming/explore-<area>.md`, one line per finding number: what changed, and the test or
  screenshot that shows it.
- Final reply, under 250 words:
  - findings done, by number;
  - findings not done, and why;
  - files changed;
  - tests run, with pass counts;
  - anything needed from another owner.
