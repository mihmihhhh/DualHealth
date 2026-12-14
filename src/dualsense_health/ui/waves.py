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


def period_px(width: int, frac: float) -> int:
    return max(MIN_PERIOD, round(width * frac))


def line_alpha(k: int, dark: bool) -> float:
    return (0.07 if dark else 0.075) + 0.012 * math.sin(k * 1.3)


def line_y(k: int, s: float, period: int, band_h: float, win_h: float) -> float:
    """y (px, inside the band) of line k at x = s px of its tile."""
    amp = win_h * (0.03 + 0.0075 * k)
    ph = k * 0.62
    u = s / period * 2 * math.pi
    return band_h / 2 + (k - LINES / 2) * 3.2 + amp * math.sin(u + ph) + amp * 0.45 * math.sin(2 * u - ph * 1.7)


def offset(t: float, speed: float, period: int) -> float:
    """Left shift (px, 0 <= x < period) of a layer at time t seconds: the layer moves left for speed > 0."""
    return (t * SPEED * speed) % period if speed > 0 else period - (t * SPEED * -speed) % period
