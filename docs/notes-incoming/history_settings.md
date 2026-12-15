> **RESOLVED 2026-12-15. The small-window scroll is in docs/LIMITATIONS.md.**

# history_settings (History and Settings pages)

Files: `ui/pages/history.py`, `ui/pages/settings_page.py`, `tests/test_fix_history_settings_ui.py`
(and one assertion in `tests/test_history.py`). Screenshots: `<local media folder>/ux-fixes/history_settings/`
(`before_*` = start, `c_*` = final; seeded and empty, dark and light, 1280×820 / 930×600 / 1920×1080).

- **N-10** Settings no longer scrolls at 1280×820 and up. It is now two groups side by side (Tracking · This app |
  Sound · You), each with a small heading; rows keep 8 px above and below. Scrolls only at about 930×600 (nothing
  squashed). Measured scroll range: 0 at 1280×820, 1440×900, 1920×1080; test `test_settings_fits_without_scrolling`.
  Root cause of the old overflow: wrapping labels in rows reported their narrowest wrap; `WrapLabel.fit()` now
  gives them their real width and height. The ghost line is the lead's `_MoreBelow` fade in `main_window.py`: it
  only shows when the page really scrolls, so it is gone at normal sizes (see "for the lead").
- **P3-8** The "Dark" row is gone; the round button top right is the one light/dark control (`SettingsPage.dark`
  removed, `on_theme` kept in the signature). "Background tracking is off." is now the status line inside the
  "Track in the background" row (`track_status`); raw figures (CPU, MB) moved to its tooltip. Test
  `test_tracking_state_lives_in_the_tracking_row`, `test_settings_has_no_second_dark_switch`.
- **P2-18** Switch hit area 46×26 → 46×40 (track still drawn 26 px high; the whole row also toggles). History
  period pills 30 → 40 px. Tests `test_switch_and_pills_are_at_least_40px_tall`, `test_period_pills_are_40px_and_centred`.
  Slider handle (14 px, `theme.py`) is not mine.
- **P3-9** Period pills are centred under the navigation (not under the brand line). With nothing recorded the page
  shows one calm message plus an "Open Settings" button; pills and Export report… are hidden (their space is kept
  so nothing jumps). An empty period with older data ("Nothing in this period") keeps the pills so you can pick All
  time (`_compute` now also asks whether anything exists in All time). The bottom hint no longer repeats the advice.
  Tests `test_empty_history_*`, `test_empty_period_with_older_data_keeps_the_pills`, `test_open_settings_button_*`.
- **P2-14 (History)** Every finding dot has its word: "worth a look" / "needs attention" / "good", painted in the
  dot's colour (`_Word`). Test `test_every_dot_has_its_severity_word`.
- **P3-10** One format for every date and time on the page: "11 Dec, 22:36" (no-break space inside the date).
  `Last: …` uses the event timestamp; times written by the analysis ("Today 00:47") are rewritten
  (`_absolute_times`). Test `test_history_uses_one_date_format`, `test_when_and_absolute_times`.
- **Readability / words** Detail lines use paragraph line height with an explicit 12 px (the layout measured them
  at the 13 px default); row text keeps a ≤ 540 px measure; "Use the controller here" is one sentence shorter (no
  orphan word). Status lines under Settings clear themselves after 6 s and on page show (`_note`).
- History also fits at 1280×820 without the inner scroll, as it did before the bigger pills (test
  `test_history_fits_without_scrolling_at_1280`).
- Changed assertion: `tests/test_history.py` empty-state text now looks for "Track in the background" (the Settings
  row name) instead of "background tracking in Settings".

## For the lead (files I don't own)
- `common.py` `PROSE_LINE = 150`: Qt applies the percentage to the font's full line box (~1.45 × the size), so 150 %
  reads as nearly double spacing at 12–13 px. I used 120 % in my two files; consider ~120–125 % for the shared
  default.
- `main_window.py` `_MoreBelow` (the bottom fade) paints over the last visible row whenever the page can scroll,
  which is what read as a ghost line. Suggest 28 px instead of 40 and no fade when the scroll range is < 24 px.
- `analysis.py` `when_text()` still returns "Today 00:47" / "11 Dec 22:36" (used in finding text). History
  normalises them itself; other pages that show findings may want one format too.
- `theme.py`: slider handle 14 px (P2-18 remainder). Volume sliders on Settings are now 28 px tall rows, but the
  handle itself is still 14 px.

## Not done
- History at 930×600 still scrolls inside the page (charts have a 150 px minimum); fine for "really small".
