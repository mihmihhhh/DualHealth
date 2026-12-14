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
WHIP_PX = 640.0  # extra travel of the first layer during the whip (the second layer: its speed multiplier times this)
WHIP_EXTRA_S = WHIP_PX / SPEED  # ... as seconds of base-speed motion
WHIP_TAU = 0.42  # s: the speed falls to 1/e of its excess every 0.42 s (1 s to ~9 % of it); measured on a reference
SETTLED_S = 12 * WHIP_TAU  # after this long the whip is over (5 s; < 0.004 px of its extra travel left)


def clock(t: float) -> float:
    """The wave clock's phase time for t seconds since the clock started (t = 0: the intro's first moment)."""
    if t <= 0:
        return t
    return t + WHIP_EXTRA_S * (1.0 - math.exp(-t / WHIP_TAU))


def clock_speed(t: float) -> float:
    """d clock / dt: the multiple of the base speed at t seconds (1.0 once the whip is over)."""
    return 1.0 if t < 0 else 1.0 + (WHIP_EXTRA_S / WHIP_TAU) * math.exp(-t / WHIP_TAU)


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


def line_y(k: int, s: float, period: int, band_h: float, win_h: float) -> float:
    """y (px, inside the band) of line k at x = s px of its tile."""
    amp = win_h * (0.03 + 0.0075 * k)
    ph = k * 0.62
    u = s / period * 2 * math.pi
    return band_h / 2 + (k - LINES / 2) * 3.2 + amp * math.sin(u + ph) + amp * 0.45 * math.sin(2 * u - ph * 1.7)


def offset(t: float, speed: float, period: int) -> float:
    """Left shift (px, 0 <= x < period) of a layer at time t seconds: the layer moves left for speed > 0."""
    t = clock(t)
    return (t * SPEED * speed) % period if speed > 0 else period - (t * SPEED * -speed) % period
