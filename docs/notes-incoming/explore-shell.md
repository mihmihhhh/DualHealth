> **RESOLVED 2026-12-15. Leftover notes are cosmetic and none changes what a person sees.**

# Explore fixes: shell (2026-12-13)

Files: `ui/main_window.py`, `page_menu.py`, `hold_hint.py`, `design.py`, `theme.py`, `offline.py`, `register.py`,
`widgets/stick_plot.py`, `widgets/glyphs.py` (comment only). Tests: `tests/test_explore_shell_chrome.py` (16).
Screenshots: `<local media folder>/ux-fixes2/shell/` (every page + open menu, dark and light, 930×600 / 1280×820 /
1920×1080; `edge_offline_*`, `edge_ps4_*`, `register_dark_930x600`, `toast_*`, `holdcue_with_toast_*`).

- **#3** Action row centred at the bottom (`main_window._centred` adds the missing trailing stretch to every page's
  `actions_bar`, so it works with the pages' own bars). Row anchor (centre line, bottom edge) is identical on every page.
  Primary stays the solid ink pill, last in each row as before. Test `test_action_row_is_centred_on_every_page`
  (3 sizes × 10 pages), shots `*_930x600.png`.
- **#4** Pill label centred (`CHEVRON_W` = 40 reserved on both sides, tracking nudge), list rows centred, current row =
  highlight only, no dot. Tests `test_menu_label_is_centred_in_the_pill`, `test_open_list_is_centred_and_solid`.
- **#8** `ACCENT` = ink in both palettes (`#F3F4F6` / `#0B0B0C`). Focus ring and input/combo focus border: 1.6 px TEXT; on a
  solid pill the ring is drawn inside in the pill's own text colour (`focus_ring(solid=True)`), otherwise ink-on-ink
  would vanish. Text selection colour is now `PRIMARY_FG` (was white on accent). Hold-cue fill = TEXT 16 %. Stick plot:
  range polygon and trail neutral; a clicked stick (L3/R3) gets a ring round the dot (the accent was its only cue).
  Glyph touch/trigger markers use ACCENT, so they are neutral now. Tests `test_accent_is_neutral`,
  `test_focus_stays_visible_on_a_solid_pill`. GOOD / WATCH / BAD untouched.
  **Uses of ACCENT / blues in files I don't own** (all neutral automatically; each owner decides what to do with them):
  `pages/sensors.py:58,60` (finger glow + marker), `pages/haptics.py:141` (glow), `pages/history.py:248,436` (`"accent"`
  series colour, chart fill: the three charts now draw ink, give the second series a grey), `pages/audio_lights.py:102,121,182`
  (glow, jack dot, hot meter segments: Windows session), `health/report.py:21` (HTML export has its own `#2f6bff`,
  nobody owns it). `widgets/controller_2d.py:111` keeps `#3B82F6`: it is the physical light bar of a drawing nothing uses.
  No hits for `#5B95FF`, `#2F6FE8`, `#1546C8`, `#6FA3FF`, `#9FB8FF` any more in my files.
- **#15** One `HoldHint` instance (`window.toast_pill is window.hold_hint`). Cue wins while held; a toast arriving
  meanwhile waits; a toast that was on show comes back for its remaining time. Placed above the (measured) action row,
  centred, never wider than the stage. Tests `test_one_pill_for_cue_and_toast`,
  `test_pill_sits_above_the_actions_and_inside_the_stage`, shots `toast_*`, `holdcue_with_toast_*`.
- **#20** Comments/docstrings in main_window and page_menu fixed ("round buttons", "section bar", header diagram).
  **Shortcut decision:** Ctrl+1 … Ctrl+9 = Overview … Help, **Ctrl+,** = Settings (code unchanged in effect, now
  documented and guarded). **For "flows": `faq.py:78` should say "Ctrl+1 to Ctrl+9 (Ctrl+9 is Help), Ctrl+, for Settings".**
  Test `test_ctrl_9_is_help_and_ctrl_comma_is_settings`. Also for flows: Settings ▸ "Use the controller here" does not
  mention Options (opens the page list).
- **#21** `_stepped()`: from Help/Settings L1 → History, R1 → Overview (also used by the hold cue's target name). Test
  `test_l1_r1_from_help_or_settings`. For flows: the FAQ answer could mention that on Buttons a tap of L1/R1 is a test.
- **#24** Veil fully opaque (`VEIL_OPACITY` = 1.0, needs ≥ 0.96), page action row hidden and untabbable while veiled
  (`MainWindow._cover_actions`, row keeps its size so nothing moves). Status line for an older pad = "DualShock 4 found"
  (fits the 140 px line). Test `test_veil_hides_the_page_and_its_actions`, shots `edge_offline_*`, `edge_ps4_*`.
- **#25** Registration sheet opaque; row hidden, menu pill disabled and dimmed (`PageMenu.toggle` ignores clicks and
  Options), Ctrl+N shortcuts ignored, an open list is closed when the sheet appears. Test
  `test_registration_sheet_hides_the_page_and_blocks_the_menu`, shot `register_dark_930x600`.
- **#32** `auto_scale_factor`: 1.25 from ratio ≥ 1.25 (QHD 2560×1440 at 100 %), 1.5 from 1.6, 2.0 from 2.4, and **never
  when the screen already reports devicePixelRatio > 1.05** (Windows 125–200 %, Retina) so the OS scale is not doubled.
  `test_sizes.py` expected 1.0 for 2560×1400; changed on purpose to 1.25. Test
  `test_auto_scale_starts_lower_but_never_doubles_the_os_scale`. Not verifiable here: real Windows scaling (Qt reports a
  fractional dpr there; the guard relies on that).
- **#33** Page list: solid fill (was 97 %), 1.2 px OUTLINE border, soft halo in light mode, stronger row highlight.
  Shot `menu_open_light_1280x820.png`.

Not done / for others
- The bottom pill overlays the lowest ~50 px of the page area while it shows (no reserved row, to avoid a permanent gap).
- `tools/centre_check.py` says "page actions bottom right": its docstring is stale (tool not mine).
- Hidden hint widgets are still built by every page (dead code, #9): owners of those pages remove them; `window.hints`
  stays as a hidden stack because `tools/size_sweep.py` reads it.
