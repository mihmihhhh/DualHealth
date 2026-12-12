#!/usr/bin/env python3
"""Generate the DualSense (CFI-ZCT1W) back regulatory label as clean vector artwork, in millimetres.

    uv run --with fonttools --with shapely --with matplotlib python tools/model3d/blender/make_back_label.py
        [--ink "#8C8C8C"] [--out-dir tools/model3d/blender]

Writes two files from ONE layout table:
  back_label.svg        real <text> (IBM Plex Sans) + marks as vector paths. Source of truth, editable.
  back_label_paths.svg  same artwork with every glyph converted to an outline path (fontTools). This is the file
                        Blender imports (Blender's SVG importer ignores <text>) and the one the preview rasteriser
                        uses (no system font needed).

Layout source: the owner's photo reference/photos/owner_supplied/10_back_label_closeup.jpg, rotated 35 degrees and
rectified, then measured in pixels (the "px" numbers below are those measurements, kept so they can be re-checked).
Scale: the SONY wordmark is 10.8 mm wide in Sony's turntable render (frame 1019, 16.3 px/mm from the 160 mm
silhouette), which is 265 px in the rectified photo -> 24.5 px/mm (+-5 %; the hole-to-SONY distance agrees within 5 %).
Nothing from the photo is embedded or traced: text is typeset, marks are drawn from geometric primitives.

Canvas: 42.4 x 21.2 mm, origin top-left, +y down. The canvas centre line x = 21.2 mm is the controller centre line
(X = 0): the SONY(R) group is centred on it, as in frame 1019. "Up" on the label = toward the rear edge (triggers).

Fonts: IBM Plex Sans Regular/Medium (OFL, already in src/dualsense_health/ui/assets/fonts/). The SONY wordmark is
approximated with DejaVu Serif Bold (Bitstream Vera licence; outlines only), stretched to the measured box.
"""

from __future__ import annotations

import argparse
import os
import random

import matplotlib
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from shapely import affinity
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
FONTS = os.path.join(ROOT, "src", "dualsense_health", "ui", "assets", "fonts")
MPL_FONTS = os.path.join(os.path.dirname(matplotlib.__file__), "mpl-data", "fonts", "ttf")

# ---------------------------------------------------------------------------------------------------------------
# INK COLOUR = SONY_LOGO_INK, sampled from the base model's SONY logo (Sketchfab 878c1f, texture 1002_baseColor,
# median of the darker half of the logo pixels = sRGB (141, 141, 141); the logo sits on the rear edge under the
# USB-C port). Sampled 2026-12-12 by the Blender build session. Linear = 0.266.
SONY_LOGO_INK_DEFAULT = "#8D8D8D"
# ---------------------------------------------------------------------------------------------------------------

W_MM, H_MM = 42.4, 21.2
PX_PER_MM = 24.5
X_OFF_PX, Y_OFF_PX = 9.6, 15.0


def fx(px):
    """rectified-photo x pixel -> label mm"""
    return (px - X_OFF_PX) / PX_PER_MM


def fy(py):
    return (py - Y_OFF_PX) / PX_PER_MM


# ================================================================================================ fonts
class Font:
    def __init__(self, path):
        self.f = TTFont(path)
        self.gs = self.f.getGlyphSet()
        self.cmap = self.f.getBestCmap()
        self.upm = self.f["head"].unitsPerEm
        os2 = self.f["OS/2"]
        self.cap = getattr(os2, "sCapHeight", 0) or 0.7 * self.upm
        self.hmtx = self.f["hmtx"]
        self.family = self.f["name"].getDebugName(1)

    def glyph(self, ch):
        g = self.cmap.get(ord(ch))
        if g is None:
            raise KeyError(f"glyph missing for {ch!r} in {self.family}")
        return g


PLEX = Font(os.path.join(FONTS, "IBMPlexSans-Regular.ttf"))
PLEX_MED = Font(os.path.join(FONTS, "IBMPlexSans-Medium.ttf"))
SERIF_BOLD = Font(os.path.join(MPL_FONTS, "DejaVuSerif-Bold.ttf"))


def layout_run(font, text, cap_mm, x0, x1, baseline, sx=1.0, fit=True, sx_range=(0.72, 1.6)):
    """Typeset `text` so its INK spans x0..x1 mm, cap height cap_mm, on `baseline`.
    Fit: first a horizontal glyph scale sx (the label's own typeface is wider than Plex, so stretching reads closer
    than letter-spacing), clamped to sx_range; any remainder goes into letter-spacing.
    Returns (svg path d, dict for the <text> element)."""
    size = cap_mm * font.upm / font.cap          # font-size in mm
    k = size / font.upm                          # font units -> mm
    names = [font.glyph(c) for c in text]

    def place(spacing):
        pen_x, pos = 0.0, []
        for n in names:
            pos.append(pen_x)
            pen_x += font.hmtx[n][0] * k * sx + spacing
        return pos

    def ink(pos):
        lo, hi = None, None
        for n, p in zip(names, pos):
            bp = BoundsPen(font.gs)
            font.gs[n].draw(bp)
            if bp.bounds is None:
                continue
            a, _, b, _ = bp.bounds
            a, b = p + a * k * sx, p + b * k * sx
            lo = a if lo is None else min(lo, a)
            hi = b if hi is None else max(hi, b)
        return lo, hi

    spacing = 0.0
    if fit:
        lo, hi = ink(place(0.0))
        sx = min(max(sx * (x1 - x0) / (hi - lo), sx_range[0]), sx_range[1])
        if len(text) > 1:
            lo, hi = ink(place(0.0))
            spacing = ((x1 - x0) - (hi - lo)) / (len(text) - 1)
    pos = place(spacing)
    lo, hi = ink(pos)
    shift = x0 - lo
    pen = SVGPathPen(font.gs, ntos=lambda v: f"{v:.4f}".rstrip("0").rstrip("."))
    for n, p in zip(names, pos):
        tp = TransformPen(pen, (k * sx, 0, 0, -k, p + shift, baseline))
        font.gs[n].draw(tp)
    text_el = {"x": shift, "y": baseline, "size": size, "spacing": spacing, "sx": sx, "family": font.family,
               "weight": 500 if "Medium" in font.f["name"].getDebugName(2) + font.f["name"].getDebugName(4) else 400,
               "text": text, "ink": (lo + shift, hi + shift)}
    return pen.getCommands(), text_el


# ================================================================================================ geometry helpers
def ring(c, r_out, w, res=48):
    return Point(c).buffer(r_out, res).difference(Point(c).buffer(r_out - w, res))


def stroke(pts, w, cap="flat", join="mitre"):
    return LineString(pts).buffer(w / 2, cap_style=cap, join_style=join, mitre_limit=3.0, quad_segs=12)


def arc_pts(c, r, a0, a1, n=48):
    import math
    return [(c[0] + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             c[1] + r * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


def geom_to_d(g):
    """shapely (Multi)Polygon -> SVG path d (use fill-rule evenodd)."""
    out = []
    polys = getattr(g, "geoms", [g])
    for p in polys:
        if p.is_empty:
            continue
        for r in [p.exterior] + list(p.interiors):
            cs = list(r.coords)
            out.append("M" + " L".join(f"{x:.4f} {y:.4f}" for x, y in cs[:-1]) + " Z")
    return " ".join(out)


# ================================================================================================ marks
def mark_ua(c=(fx(73), fy(142)), r=2.42):
    """Ukrainian national conformity mark: circle + three-pronged arrow (drawn as seen in the photo; approximate)."""
    cx, cy = c
    g = [ring(c, r, 0.17)]
    # outer V (arms) meeting at the bottom point, central spike pointing up
    bot = (cx, cy + 0.48 * r)
    g.append(stroke([(cx - 0.74 * r, cy - 0.12 * r), bot, (cx + 0.74 * r, cy - 0.12 * r)], 0.30))
    g.append(stroke([(cx - 0.40 * r, cy - 0.04 * r), (cx, cy + 0.26 * r), (cx + 0.40 * r, cy - 0.04 * r)], 0.22))
    g.append(Polygon([(cx, cy - 0.78 * r), (cx + 0.15 * r, cy + 0.1 * r), (cx, cy + 0.48 * r),
                      (cx - 0.15 * r, cy + 0.1 * r)]))
    return unary_union(g)


def mark_ukca(x0=fx(232), y0=fy(80), x1=fx(355), y1=fy(200)):
    """UKCA: U K / C A in heavy geometric letters on a 2 x 2 grid."""
    w = 0.52                                   # stroke
    gw = (x1 - x0 - 0.40) / 2                  # letter width
    gh = (y1 - y0 - 0.28) / 2                  # letter height
    out = []

    def U(ox, oy):
        r = gw / 2 - w / 2
        # +y is down: angles 180 -> 0 pass through 90 = the bottom of the bowl
        pts = ([(ox + w / 2, oy - 0.1)] + arc_pts((ox + gw / 2, oy + gh - r - w / 2), r, 180, 0, 24)
               + [(ox + gw - w / 2, oy - 0.1)])
        return stroke(pts, w).intersection(box(ox, oy, ox + gw, oy + gh))

    def K(ox, oy):
        s = stroke([(ox + w / 2, oy), (ox + w / 2, oy + gh)], w)
        mid = (ox + w * 0.9, oy + gh * 0.56)
        a = stroke([(ox + gw + 0.1, oy - 0.1), mid], w * 0.95)
        b = stroke([(ox + gw * 0.38, oy + gh * 0.42), (ox + gw + 0.1, oy + gh + 0.1)], w * 0.95)
        return unary_union([s, a, b]).intersection(box(ox, oy, ox + gw, oy + gh))

    def C(ox, oy):
        r = gh / 2 - w / 2
        c = (ox + gh / 2, oy + gh / 2)
        g = stroke(arc_pts(c, r, 45, 315, 48), w)
        return g.intersection(box(ox, oy, ox + gw, oy + gh))

    def A(ox, oy):
        r = gw / 2 - w / 2
        top = oy + r + w / 2
        pts = [(ox + w / 2, oy + gh + 0.1)] + arc_pts((ox + gw / 2, top), r, 180, 360, 24) + [(ox + gw - w / 2, oy + gh + 0.1)]
        g = unary_union([stroke(pts, w), box(ox + w / 2, oy + gh * 0.56, ox + gw - w / 2, oy + gh * 0.56 + w * 0.85)])
        return g.intersection(box(ox, oy, ox + gw, oy + gh))

    out += [U(x0, y0), K(x0 + gw + 0.40, y0), C(x0, y0 + gh + 0.28), A(x0 + gw + 0.40, y0 + gh + 0.28)]
    return unary_union(out)


def mark_qr(x0=fx(456), y0=fy(81), size=4.90, n=21, seed=1121):
    """Plausible QR-like block (version-1 layout: 3 finders, timing rows, random data). Does NOT scan, by design."""
    rnd = random.Random(seed)
    m = size / n
    grid = [[rnd.random() < 0.48 for _ in range(n)] for _ in range(n)]
    for (r0, c0) in ((0, 0), (0, n - 7), (n - 7, 0)):
        for r in range(-1, 8):
            for c in range(-1, 8):
                rr, cc = r0 + r, c0 + c
                if 0 <= rr < n and 0 <= cc < n:
                    edge = r in (0, 6) or c in (0, 6)
                    core = 2 <= r <= 4 and 2 <= c <= 4
                    grid[rr][cc] = (0 <= r <= 6 and 0 <= c <= 6) and (edge or core)
    for i in range(8, n - 8):
        grid[6][i] = grid[i][6] = i % 2 == 0
    cells = [box(x0 + c * m, y0 + r * m, x0 + (c + 1) * m, y0 + (r + 1) * m)
             for r in range(n) for c in range(n) if grid[r][c]]
    return unary_union(cells)


def mark_ce(cx0=fx(660), cx1=fx(735), ex0=fx(750), ex1=fx(830), y0=fy(85), y1=fy(200)):
    """CE marking: two letters built on circles (open to the right), E with a middle bar."""
    h = y1 - y0
    ro = h / 2
    w = 0.60
    yc = (y0 + y1) / 2

    def letter(x0, x1, bar):
        c = (x0 + ro, yc)
        ann = Point(c).buffer(ro, 64).difference(Point(c).buffer(ro - w, 64))
        g = ann.intersection(box(x0 - 1, y0 - 1, x1, y1 + 1))
        if bar:
            g = g.union(box(x0 + ro * 0.35, yc - w * 0.45, x1 - 0.10, yc + w * 0.45))
        return g

    return unary_union([letter(cx0, cx1, False), letter(ex0, ex1, True)])


def mark_weee(x0=fx(900), x1=fx(1000), y0=fy(85), y1=fy(205), bar=(fx(894), fy(229), fx(988), fy(250))):
    """WEEE crossed-out wheelie bin + solid bar underneath (EN 50419)."""
    lw = 0.14
    cx = (x0 + x1) / 2
    bw_top, bw_bot = 2.30, 1.90
    t, b = y0 + 1.10, y1 - 0.70
    g = [stroke([(cx - bw_top / 2, t), (cx - bw_bot / 2, b), (cx + bw_bot / 2, b), (cx + bw_top / 2, t),
                 (cx - bw_top / 2, t)], lw, join="mitre"),
         stroke([(cx - bw_top / 2 - 0.25, t - 0.22), (cx + bw_top / 2 + 0.25, t - 0.22)], lw),        # lid
         stroke([(cx - 0.38, t - 0.22), (cx - 0.38, t - 0.55), (cx + 0.38, t - 0.55), (cx + 0.38, t - 0.22)], lw),
         ring((cx + bw_bot / 2 - 0.05, b + 0.32), 0.32, lw),                                           # wheel
         stroke([(cx - bw_bot / 2, b + 0.30), (cx + bw_bot / 2 - 0.40, b + 0.30)], lw),               # chassis
         stroke([(x0 + 0.15, y0 + 0.15), (x1 - 0.15, y1 - 0.15)], lw * 1.15),                          # cross
         stroke([(x1 - 0.15, y0 + 0.15), (x0 + 0.15, y1 - 0.15)], lw * 1.15),
         box(*bar)]
    return unary_union(g)


def mark_ul(c=(fx(82), fy(388)), r=1.72):
    """UL mark (C-UL style): ring + 'UL' (U high-left, L low-right) + small 'c' outside lower-left."""
    g = ring(c, r, 0.20)
    d = []
    du, eu = layout_run(PLEX_MED, "U", 1.15, c[0] - 1.05, c[0] - 0.05, c[1] + 0.35, fit=False)
    dl, el = layout_run(PLEX_MED, "L", 1.15, c[0] + 0.05, c[0] + 0.90, c[1] + 0.85, fit=False)
    dc, ec = layout_run(PLEX_MED, "c", 0.75, fx(25), fx(40), fy(418), fit=False)
    d += [du, dl, dc]
    return g, d, [eu, el, ec]


def mark_nom(x0=fx(793), x1=fx(873), y0=fy(348), y1=fy(412)):
    """NOM (Mexico): bold condensed NOM between two rules."""
    th = 0.24
    g = unary_union([box(x0, y0, x1, y0 + th), box(x0, y1 - th, x1, y1)])
    d, e = layout_run(PLEX_MED, "NOM", (y1 - y0) - 2 * th - 0.42, x0 + 0.12, x1 - 0.12, y1 - th - 0.21, sx=0.6,
                      sx_range=(0.45, 1.2))
    return g, [d], [e]


def mark_rcm(x0=fx(896), x1=fx(985), y0=fy(345), y1=fy(420)):
    """RCM (AU/NZ): rounded triangle outline with a circled tick (approximate, see open items)."""
    cx = (x0 + x1) / 2
    tri = Polygon([(cx, y0 + 0.25), (x1 - 0.25, y1 - 0.25), (x0 + 0.25, y1 - 0.25)])
    tri = tri.buffer(0.22, quad_segs=8)
    outline = tri.difference(tri.buffer(-0.20, quad_segs=8))
    inner_c = (cx, y1 - 1.05)
    circ = stroke(arc_pts(inner_c, 0.62, 200, 520 - 30, 48), 0.16)
    tick = stroke([(cx - 0.32, inner_c[1] + 0.02), (cx - 0.06, inner_c[1] + 0.30), (cx + 0.40, inner_c[1] - 0.35)], 0.17)
    return unary_union([outline, circ, tick])


def mark_dc(x0, x1, baseline, cap):
    """DC symbol (U+2393, not in Plex): solid line over three dashes."""
    y_top = baseline - cap * 0.70
    y_bot = baseline - cap * 0.30
    t = cap * 0.11
    g = [box(x0, y_top - t / 2, x1, y_top + t / 2)]
    dw = (x1 - x0) / 5
    for i in (0, 2, 4):
        g.append(box(x0 + i * dw, y_bot - t / 2, x0 + (i + 1) * dw, y_bot + t / 2))
    return unary_union(g)


def mark_small_triangle(cx, baseline, s=0.34):
    """OPEN ITEM: tiny filled mark between 'CFI-ZCT1W' and '5V' — looks like a small triangle; meaning unknown."""
    return Polygon([(cx - s / 2, baseline), (cx + s / 2, baseline), (cx, baseline - s * 0.9)])


def mark_registered(c, r):
    g = ring(c, r, 0.11)
    d, e = layout_run(PLEX_MED, "R", r * 1.05, c[0] - r * 0.40, c[0] + r * 0.42, c[1] + r * 0.52, fit=True)
    return g, [d], [e]


# ================================================================================================ layout table
# (font, text, cap_mm, ink x0 px, ink x1 px, baseline px, sx)
# x extents = word-gap segmentation of the rectified photo (local-contrast threshold, column projection per line band).
HDR_CAP, BODY_CAP = 0.86, 0.78
TEXT = [
    # header line (y 26-55 px)
    (PLEX, "WIRELESS CONTROLLER", HDR_CAP, 25, 427, 50, 1.0),
    (PLEX, "MODEL CFI-ZCT1W", HDR_CAP, 454, 740, 50, 1.0),
    (PLEX, "5V", HDR_CAP, 794, 828, 50, 1.0),
    (PLEX, "1500mA", HDR_CAP, 877, 993, 50, 1.0),
    # certification block, line 1-4
    (PLEX, "IFT No: RCPSOCF20-1880", BODY_CAP, 25, 334, 251, 1.0),
    (PLEX, "ANATEL: 08316-20-06223", BODY_CAP, 355, 663, 251, 1.0),
    (PLEX, "CNC ID: C-25206", BODY_CAP, 682, 875, 251, 1.0),
    (PLEX, "E3330000F12503653", BODY_CAP, 26, 317, 290, 1.0),
    (PLEX, "MADE IN CHINA", BODY_CAP, 337, 535, 290, 1.0),
    (PLEX, "Sony Interactive Entertainment Inc.", BODY_CAP, 558, 982, 290, 1.0),
    (PLEX, "1-7-1 Konan Minato-ku Tokyo, 108-0075 Japan", BODY_CAP, 24, 620, 328, 1.0),
    (PLEX, "CONATEL PY: 2021-04-I-0193", BODY_CAP, 639, 988, 328, 1.0),
    (PLEX, "Вироблено у Китаї", BODY_CAP, 280, 520, 366, 1.0),
    (PLEX, "IC: 4098-CFIZCT1A", BODY_CAP, 542, 770, 366, 1.0),
    # FCC line (larger)
    (PLEX, "FCC ID: AK8CFIZCT1A", 1.47, 280, 771, 421, 1.0),
    # Energy Verified (bold condensed, two lines)
    (PLEX_MED, "Energy", 1.02, 142, 260, 376, 0.86),
    (PLEX_MED, "Verified", 1.02, 142, 262, 419, 0.86),
]
# SONY wordmark (serif, wide) — measured box: x 368-638 px, cap 470-515 px
SONY_BOX = (fx(368), fx(638), fy(515), fy(515) - fy(470))
REG_C, REG_R = (fx(670), fy(478)), 0.80
RESET_HOLE_C, RESET_HOLE_D = (fx(769), fy(490)), 1.30


def build(ink):
    paths, texts, geoms = [], [], {}
    for font, s, cap, a, b, base, sx in TEXT:
        d, e = layout_run(font, s, cap, fx(a), fx(b), fy(base), sx=sx)
        paths.append((s, d))
        texts.append(e)
    # SONY wordmark: fit the serif run into the measured box (stretched; trademark — personal use only)
    sx0, sx1, sbase, scap = SONY_BOX
    d, e = layout_run(SERIF_BOLD, "SONY", scap, sx0, sx1, sbase, sx=1.0, sx_range=(0.5, 2.5))
    paths.append(("SONY", d))
    texts.append(e)

    geoms["mark_ua_conformity"] = mark_ua()
    geoms["mark_ukca"] = mark_ukca()
    geoms["qr_block"] = mark_qr()
    geoms["mark_ce"] = mark_ce()
    geoms["mark_weee"] = mark_weee()
    g, d, e = mark_ul()
    geoms["mark_ul"] = g
    paths += [("mark_ul_U", d[0]), ("mark_ul_L", d[1]), ("mark_ul_c", d[2])]
    texts += e
    geoms["energy_verified_rule"] = box(fx(131), fy(350), fx(131) + 0.12, fy(421))
    g, d, e = mark_nom()
    geoms["mark_nom_rules"] = g
    paths.append(("mark_nom_text", d[0]))
    texts += e
    geoms["mark_rcm"] = mark_rcm()
    geoms["dc_symbol"] = mark_dc(fx(840), fx(865), fy(50), HDR_CAP)
    geoms["open_item_small_mark_before_5V"] = mark_small_triangle(fx(765), fy(50))
    g, d, e = mark_registered(REG_C, REG_R)
    geoms["registered_mark"] = g
    paths.append(("registered_R", d[0]))
    texts += e
    hc, hd = RESET_HOLE_C, RESET_HOLE_D
    geoms["reset_hole_ring"] = ring(hc, hd / 2 + 0.16, 0.10)
    return paths, texts, geoms


HEADER = """<?xml version="1.0" encoding="UTF-8"?>
<!--
  DualSense CFI-ZCT1W back regulatory label - clean vector recreation (generated by make_back_label.py; edit the
  generator, not this file). Units: millimetres (viewBox = mm). Canvas {w} x {h} mm; centre line x = {cx} mm is the
  controller centre line (X = 0). "Up" on the label = toward the rear edge / triggers.
  INK COLOUR: fill of group #ink = SONY_LOGO_INK, sampled from the base model's SONY logo (Sketchfab 878c1f,
  1002_baseColor, rear edge under USB-C): {default}. Current: {ink}.
  Not traced from any photo; no bitmap embedded or linked. Trademarks (SONY, regulatory marks): personal app only;
  remove/replace for any public release (PROJECT_NOTES 20.4).
  {variant}
-->
<svg xmlns="http://www.w3.org/2000/svg" width="{w}mm" height="{h}mm" viewBox="0 0 {w} {h}">
  <title>DualSense CFI-ZCT1W back label (vector)</title>
  <g id="guides" display="none" fill="none" stroke="#FF00FF" stroke-width="0.05">
    <rect id="guide_canvas" x="0" y="0" width="{w}" height="{h}"/>
    <line id="guide_centre_line_X0" x1="{cx}" y1="0" x2="{cx}" y2="{h}"/>
    <circle id="guide_reset_hole" cx="{hx:.4f}" cy="{hy:.4f}" r="{hr:.4f}"/>
  </g>
  <g id="ink" fill="{ink}" fill-rule="evenodd" stroke="none">
"""


def write_svg(path, ink, as_text, paths, texts, geoms):
    hc, hd = RESET_HOLE_C, RESET_HOLE_D
    out = [HEADER.format(w=W_MM, h=H_MM, cx=W_MM / 2, ink=ink, default=SONY_LOGO_INK_DEFAULT,
                         hx=hc[0], hy=hc[1], hr=hd / 2,
                         variant=("Variant: real <text> (needs IBM Plex Sans installed to render exactly)." if as_text
                                  else "Variant: all glyphs outlined to paths (for Blender SVG import / rasterising)."))]
    out.append('    <g id="marks">\n')
    for k, g in geoms.items():
        out.append(f'      <path id="{k}" d="{geom_to_d(g)}"/>\n')
    out.append("    </g>\n")
    if as_text:
        out.append('    <g id="text" font-family="\'IBM Plex Sans\', Helvetica, Arial, sans-serif">\n')
        for i, e in enumerate(texts):
            fam = "'DejaVu Serif', Georgia, serif" if e["text"] == "SONY" else None
            idn = "sony_wordmark" if e["text"] == "SONY" else f"t{i:02d}"
            tr = ""
            x = e["x"]
            if abs(e["sx"] - 1) > 1e-6:
                tr = f' transform="matrix({e["sx"]:.4f} 0 0 1 {x * (1 - e["sx"]):.4f} 0)"'
            sp = e["spacing"] / e["sx"]
            txt = e["text"].replace("&", "&amp;").replace("<", "&lt;")
            out.append(f'      <text id="{idn}" x="{x:.4f}" y="{e["y"]:.4f}" font-size="{e["size"]:.4f}" '
                       f'font-weight="{700 if e["text"] == "SONY" else e["weight"]}" letter-spacing="{sp:.4f}"'
                       + (f' font-family="{fam}"' if fam else "") + f'{tr}>{txt}</text>\n')
        out.append("    </g>\n")
    else:
        out.append('    <g id="text_outlined">\n')
        for i, (s, d) in enumerate(paths):
            idn = "sony_wordmark" if s == "SONY" else (s if s.startswith(("mark_", "registered")) else f"t{i:02d}")
            out.append(f'      <path id="{idn}" data-text="{s.replace(chr(34), "")}" d="{d}"/>\n')
        out.append("    </g>\n")
    out.append("  </g>\n</svg>\n")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("".join(out))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ink", default=SONY_LOGO_INK_DEFAULT, help="ink colour (SONY_LOGO_INK, sampled from the model)")
    ap.add_argument("--out-dir", default=HERE)
    a = ap.parse_args()
    paths, texts, geoms = build(a.ink)
    # the <text> variant keeps the outlined marks-with-letters (U/L/c, NOM, R) as text too
    write_svg(os.path.join(a.out_dir, "back_label.svg"), a.ink, True, paths, texts, geoms)
    write_svg(os.path.join(a.out_dir, "back_label_paths.svg"), a.ink, False, paths, texts, geoms)
    for e in texts:
        print(f"  {e['text'][:40]:40s} size {e['size']:.3f} mm  sx {e['sx']:.3f}  spacing {e['spacing']:+.4f} mm  ink "
              f"{e['ink'][0]:.2f}-{e['ink'][1]:.2f}")
    print("wrote back_label.svg + back_label_paths.svg in", a.out_dir)


if __name__ == "__main__":
    main()
