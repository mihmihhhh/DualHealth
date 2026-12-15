> **RESOLVED 2026-12-15. Working log or brief for finished work; nothing in it is still open (checked against the code).**

# Intro reference study (2026-12-14, round 5)

Reference: the PS3 boot (https://www.youtube.com/watch?v=IwACMQTcrEA), the only format yt-dlp could get was 854x480, 30 fps, 10.2 s.
Used for timing and easing only. Nothing was copied (no logo, wordmark, sound or asset); the clip and the scratch frames were deleted.

## What the clip shows (one contact sheet at fps=1, tile 4x3)
Black -> a deep violet haze rises -> two or three very soft, translucent satin ribbons lie across the middle -> the haze dims -> the menu row appears.
The ribbons are wide, soft-edged and low in contrast; they are NOT busy: no flares, no glints, no bright thin bundles.

## Numbers (ffmpeg raw gray frames at 10 fps, numpy; mean luma = the whole picture's light)
- Black hold: 0 - 2.7 s (luma < 2 % of peak).
- Rise: 10 % at 3.1 s, 50 % at 4.4 s, 90 % at 6.0 s, peak (73 / 255) at 6.7 s. So 10 -> 90 % takes 2.9 s and the whole rise ~4 s.
- Shape of the rise: slow start (0.6 -> 3.4 luma per 0.3 s), then ~+20 luma/s through the middle, rounding off at the top = a smooth S
  (ease-in-out, close to smoothstep stretched over ~4.8 s).
- Exit: peak 73 -> ~20 (the menu's own level) in ~1.4 s (falls through 50 % at +0.7 s), then it settles and stays at 21 +/- 1.
- Wave travel: phase correlation (high-passed, 854 px wide frame, 1 s apart, 4 -> 5 s) = 0 px horizontally, 0 px vertically
  (resolution 1 px, correlation peak 0.5). At 5 -> 6 s the picture only breathes vertically a few px while the light changes.
  So the ribbon's horizontal travel is **< 1 px/s at 854 px wide (< 0.12 % of the width per second)**: the ribbons are
  effectively still, the motion you perceive is the light changing and a very slow undulation.
- Ribbon shape: crest-to-trough about 12-15 % of the frame height over one width (ridge y 222 .. 260 of 480 at 100-px steps).

## How it was applied (ui/intro.py)
- No sweep. The previous intro ran the ribbons 28x faster than the app and eased down (=240 px/s at the start). Now the lines move at the
  app's own speed (waves.SPEED = 9 px/s, 0.7 % of a 1280 px window per second) - the same order as the reference, a bit livelier than "still",
  and, necessarily, the same phase and speed the app's background has after the hand-off.
- Easing: everything is a smoothstep (S curve) like the reference's light. Lines 0.3 -> 3.0 s (2.7 s), glow 0.6 -> 3.0 s, wordmark 1.3 -> 3.1 s.
  (The reference rises over ~4 s; the intro is compressed to ~2.7 s so the whole sequence stays under ~6 s.)
- Exit: the hand-off dissolve is 1.6 s (reference 1.4 s), the wordmark dissolves in the first 1.1 s.
- Look: no glow bundles, no flares, no glints; thin 1 px lines only, a little brighter than in the app (gain 2.6 dark / 2.2 light);
  the "light" is one faint, flat pool behind them that is exactly the app's background at 0 %.
- Frame rate: 30 repaints a second are enough for opacity curves >= 1 s and a 9 px/s drift (0.3 px/frame) and cost half.
