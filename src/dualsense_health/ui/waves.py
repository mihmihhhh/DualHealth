"""The ribbon of thin wave lines behind the app (the PS3 menu's waves): ONE definition for both renderers.

The Overview draws it in the 3D page (view3d/web/js/bg.js, a compositor animation); every other page draws it in Qt
(ui/ambient.py). Both build the same pattern: LAYERS of thin lines, each line a sum of two integer-cycle sines over one
PERIOD (so a layer is a seamless tile), centred in a band BAND of the window's height. Both slide the finished layer (a
blit / a texture move) instead of redrawing lines, at the display rate. A test keeps the constants below equal to bg.js.
The opening titles (ui/intro.py) draw the same lines, brighter, so the intro flows into the waves.
"""

from __future__ import annotations

import math

SPEED = 9.0  # px per second of the first layer (= bg.js SPEED); the others scale it
BAND = 0.56  # height of the band as a fraction of the window (= bg.js BAND)
CENTRE = 0.5  # where its middle sits, as a fraction of the WINDOW's height (= bg.js CENTRE): the same on every page
LINES = 9
# (line indices, period as a fraction of the window width, speed multiplier: sign = direction)
LAYERS = (((0, 2, 4, 6, 8), 0.5, 1.0), ((1, 3, 5, 7), 0.37, -0.62))
MIN_PERIOD = 240

# The opening whip (owner, 2026-12-14): in the first second the lines come in fast, then slow smoothly into the slow
# background motion. It is a warp of the ONE shared wave clock, so the intro, the Qt pages and bg.js stay in step:
#     clock(t) = t + WHIP_EXTRA_S * (1 - exp(-t / WHIP_TAU))
# The speed (d clock / dt) is 1 + WHIP_EXTRA_S/WHIP_TAU / e^(t/TAU) times the base speed: very fast at t = 0, easing
# continuously down to exactly the base speed (no step in position or speed anywhere), and after ~12 TAU the extra is a
# constant phase offset, so everything that runs on the clock afterwards is the plain slow motion. Equal in bg.js.
WHIP_PX = 320.0  # extra travel of the first layer during the whip (the second layer: its speed multiplier times this)
WHIP_EXTRA_S = WHIP_PX / SPEED  # ... as seconds of base-speed motion
WHIP_TAU = 0.45  # s: the speed falls to 1/e of its excess every 0.45 s (1 s to ~11 % of it)
SETTLED_S = 12 * WHIP_TAU  # after this long the whip is over (5.4 s; < 0.001 px of its extra travel left)

# The opening undulation (owner, 2026-12-14: "the waves THEMSELVES are moving with speed and it slows down softly"):
# sliding a fixed shape reads as lines going side to side, so during the intro the lines also MORPH, like the reference
# ribbon (measured on the PSP boot, docs/notes-incoming/2026-12-14-intro-morph.md): the crests rise and fall and travel
# along the ribbon, each line in its own phase. Every line is the background's sum of two sines plus a PHASE that runs
# on a decaying curve and an amplitude that swells and settles, both driven by ONE factor E(t) (1 at the start,
# exactly 0 from MORPH_END on):
#     phase_j(t) = base_j - D_j * E(t)      amp(t) = amp * (1 + SWELL * E(t))
# so the morph speed is D_j * |E'(t)|: fast at t = 0, easing out exponentially (MORPH_TAU, the reference's shape-change
# rate falls to 1/e every ~0.8 s), then tapering to a true zero. From MORPH_END (before the earliest hand-off) the
# intro's lines ARE the background's lines, shape, position and speed: the background itself stays a rigid, cheap,
# translating tile (ambient.py tiles / bg.js compositor animation), and the lines never need to morph there.
MORPH_TAU = 0.7  # s: e-folding time of the morph speed
MORPH_HOLD = 2.0  # s: the pure exponential holds until here (E = 6 %), then tapers (smooth) to exactly 0
MORPH_END = 4.0  # s: the morph is over (before intro.HANDOFF_AT, 4.2 s); E = 0 and E' = 0 from here on
SWELL = 0.45  # the amplitude starts this much taller (x1.45) and settles
MAX_E = 1.0 + SWELL  # (tallest the lines get, as a multiple of the background's amplitude)


def clock(t: float) -> float:
    """The wave clock's phase time for t seconds since the clock started (t = 0: the intro's first moment)."""
    if t <= 0:
        return t
    return t + WHIP_EXTRA_S * (1.0 - math.exp(-t / WHIP_TAU))


def clock_speed(t: float) -> float:
    """d clock / dt: the multiple of the base speed at t seconds (1.0 once the whip is over)."""
    return 1.0 if t < 0 else 1.0 + (WHIP_EXTRA_S / WHIP_TAU) * math.exp(-t / WHIP_TAU)


def morph(t: float) -> float:
    """E(t): 1 at the start, falling exponentially (MORPH_TAU), tapering to exactly 0 at MORPH_END (C1 there)."""
    if t <= 0:
        return 1.0
    if t >= MORPH_END:
        return 0.0
    x = max(0.0, (t - MORPH_HOLD) / (MORPH_END - MORPH_HOLD))
    return math.exp(-t / MORPH_TAU) * (1.0 - x * x * (3 - 2 * x))


def morph_rate(t: float) -> float:
    """-dE/dt >= 0: how fast the morph runs (per second; the phases move D_j times this)."""
    if t < 0 or t >= MORPH_END:
        return 0.0
    e = math.exp(-t / MORPH_TAU)
    x = max(0.0, (t - MORPH_HOLD) / (MORPH_END - MORPH_HOLD))
    s = 1.0 - x * x * (3 - 2 * x)
    ds = 0.0 if t < MORPH_HOLD else -6.0 * x * (1 - x) / (MORPH_END - MORPH_HOLD)
    return e * s / MORPH_TAU - e * ds


def morph_phases(k: int) -> tuple[float, float]:
    """D_1, D_2 (radians) of line k: how far its two sines' phases travel during the morph. Different per line and
    mixed in sign, so the lines peel apart and come back; the harmonic runs against the fundamental."""
    return (2 * math.pi * (2.4 + 0.9 * math.sin(k * 1.9 + 0.5)), -2 * math.pi * (2.9 + 1.1 * math.sin(k * 1.1 + 1.9)))


def period_px(width: int, frac: float) -> int:
    return max(MIN_PERIOD, round(width * frac))


# Ink opacity of a line, by theme. The light values are about half the dark ones ON PURPOSE: light ink on black is a
# separation of ~5 L* (CIE lightness) while the UI's own hairlines (theme HAIRLINE) sit at ~15.5 L*, so the lines stay
# a third as strong as the UI's. Dark ink on white at the same opacity separates by 6.3 L*, MORE than a light-theme
# hairline (6.0 L*): the ribbon and the card edges / chart grids / rings were the same line. Light is now 3.0 L*
# against a hairline of 8.0 L* (ratio ~0.37, dark 0.33). tests/test_waves_light.py holds the ratio.
ALPHA = {"dark": (0.07, 0.012), "light": (0.036, 0.006)}  # (base, spread) = bg.js


def line_alpha(k: int, dark: bool) -> float:
    base, spread = ALPHA["dark" if dark else "light"]
    return base + spread * math.sin(k * 1.3)


def line_y(k: int, s: float, period: int, band_h: float, win_h: float, e: float = 0.0) -> float:
    """y (px, inside the band) of line k at x = s px of its tile. e = the morph factor (waves.morph(t)); 0 = the
    background's resting shape."""
    amp = win_h * (0.03 + 0.0075 * k) * (1.0 + SWELL * e)
    ph = k * 0.62
    u = s / period * 2 * math.pi
    d1, d2 = morph_phases(k)
    return (band_h / 2 + (k - LINES / 2) * 3.2 + amp * math.sin(u + ph - d1 * e)
            + amp * 0.45 * math.sin(2 * u - ph * 1.7 - d2 * e))


def offset(t: float, speed: float, period: int) -> float:
    """Left shift (px, 0 <= x < period) of a layer at time t seconds: the layer moves left for speed > 0."""
    t = clock(t)
    return (t * SPEED * speed) % period if speed > 0 else period - (t * SPEED * -speed) % period
