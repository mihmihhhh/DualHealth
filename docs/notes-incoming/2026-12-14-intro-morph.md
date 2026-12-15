> **RESOLVED 2026-12-15. Working log or brief for finished work; nothing in it is still open (checked against the code).**

# Intro waves: real undulation (2026-12-14)

Owner's verdict on the first "whip" (a time warp of the shared wave clock): "I like it but it's missing dynamism. Since
there is no actual wave movement in the outlines, it just reads as lines showing up and going fast side to side. The
idea was that the waves THEMSELVES are moving with speed and it slows down softly."

## What the reference does (PSP boot, 0:02-0:08, measured on a 4 fps / 10 fps sample, inspiration only)

The ribbon emerges at ~2.5 s and its SHAPE morphs, it does not slide:
- shape-change rate (mean |dy| of the ribbon's edge per 0.1 s, as a fraction of the picture height):
  0.085-0.09 at emergence, 0.047 (+0.2 s), 0.025 (+0.9 s), 0.012 (+1.6 s), 0.005 from +2.6 s on: an exponential ease-out
  with an e-folding of ~0.8 s, down to a calm floor;
- the crest travels ~2.5 picture widths/s at first, ~0.3 widths/s at +1 s, ~0.1 widths/s once calm; it goes round
  the ribbon, so it is a phase running along the line, not a drift of the whole picture;
- the crest rises as it travels (its top edge goes from 0.47 to 0.38 of the picture height over ~2 s) and then holds:
  the amplitude swells and settles; the lines ride in slightly different phases (the highlight edge peels away from the
  body line and comes back).

## What the intro does now (ui/waves.py `morph`, ui/ambient.py `WaveRenderer.paint_morph`)

Each line is the background's sum of two integer-cycle sines, plus a phase that runs and an amplitude that swells, both
on one factor E(t) (1 at the first instant, exactly 0 from MORPH_END = 4.0 s):

    y_k = centre_k + A_k (1 + 0.45 E) [ sin(u + ph_k - D1_k E) + 0.45 sin(2u - 1.7 ph_k - D2_k E) ]

- D1_k ~ 2.4 +- 0.9 cycles, D2_k ~ -2.9 +- 1.1 cycles (opposite way, different per line): the crests travel along the
  ribbon, the lines peel apart and come back;
- E(t) = e^(-t/0.7) up to 2 s, then a smoothstep taper to exactly 0 at 4 s (C1: value and speed are 0 there). Morph
  speed = D |E'|: 0.095 of the window height per 0.1 s at t = 0, 0.050 at 0.5 s, 0.023 at 1 s, 0.011 at 1.5 s, 0.005
  at 2 s (the reference's curve, within ~15 %), 0.0004 (the background's own drift) from 3.5 s;
- the sliding whip stays, smaller (WHIP_PX 640 -> 320, TAU 0.42 -> 0.45): it adds the crest travel; the undulation is
  now what carries the "dynamism".

## Hand-off (no trick)

The BACKGROUND stays a rigid translating tile (ambient.py tiles / bg.js compositor animation), so it costs exactly what
it cost before. The intro's morph ends (E = 0, E' = 0) at 4.0 s, 0.2 s before the earliest hand-off (HANDOFF_AT = 4.2), so
at the hand-off the intro's lines equal the background's: same shape, same position, same speed (differences 0.0 px and
0.0 px/s, pinned by tests/test_waves_morph.py). The remaining sliding whip is the shared clock as before (< 0.03 px
position gap at 4.2 s). A skip during the morph fades the lines in 0.35 s while the page's lines come up at once, so for
that third of a second the two copies differ in shape.

## Cost

Intro: ~9 lines x ~170 points as `QPainterPath` per frame: 0.9 ms a frame offscreen at 1280x720 (the old tile blits:
0.9 ms; the frame is dominated by the cover fill and the glow). Background: unchanged code, constants only: tools/presented_bench.py idle CPU 2.1 % (new) vs 6.1 % (old; run-to-run
noise, post-drag idle 3.4 vs 3.2 %, drag 24.3 vs 25.3 %). Offscreen
renderer: `tools/render_intro_frames.py` (fake clock, no screen capture).
