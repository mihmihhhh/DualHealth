"""Opening titles (§41): a calm, slow sequence with its own music (sound/synth.intro), in the mood of a console's boot
of the XMB era but entirely our own: the app's own thin wave lines come up out of the dark, the "DualHealth" wordmark
arrives, and then the titles dissolve INTO the app: the lines stay, the wordmark leaves, the background eases into the
app's. ~5.8 s, skippable with any key or click, shown once per launch, off with reduced motion or in Settings.

Design numbers come from a measured reference (docs/notes-incoming/2026-12-14-intro-reference.md): the reference's
light eases in over ~4 s with a smooth S curve (10 -> 90 % in ~2.9 s), its wave lines hardly translate at all (< 1 px/s
at 854 px wide), and the exit is a ~1.4 s dim. So nothing here sweeps (bar the opening whip of the shared clock:
the owner asked for it, 2026-12-14): the lines are the app's lines, thin single
strokes at the app's own speed and place, only a little brighter, and the only things that animate are opacity curves.

    0.0 s  the app's background (nothing yet), the lines come up out of it (0 -> 1.4 s, fast then easing) and the
           WHIP: the
           shared wave clock starts with the titles, runs fast for a second, eases into slow motion (waves.clock)
    1.3 s  "DualHealth" fades in (1.8 s, with the music's chord); a faint glow gathers behind the lines
    2.9 s  "developed by M", small and quiet
    2.6 s  (unseen) the app starts making the 3D controller, so it is ready when the titles leave
    4.2 s  the hand-off (as soon as the 3D page is up under the titles): the page's own, identical lines fade in
           underneath (same phase, same place), the glow and the intro's brighter copy of the lines ease away over
           1.6 s and the wordmark dissolves over the first 1.1 s
    5.8 s  the intro is gone, only the app's waves remain; THEN the controller enters alone (2.0 s), then the UI.

The hand-off needs no trick, only a shared clock: the lines are drawn by the same WaveRenderer the pages use, from
the stage's own wave clock (AmbientStage._t0), and the 3D page's bg.js is told the wall-clock moment of that clock's
zero (wt0), so a page that finishes loading late still draws the identical phase.

Cost: everything heavy is drawn ONCE (glow, line tiles, wordmark); a frame is a fill and a handful of blits, and while
only the lines move (2.9 s -> hand-off) just the band they live in is repainted.
"""

from __future__ import annotations

import math
import os
import time

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetricsF,
    QPainter,
    QPixmap,
    QRadialGradient,
    QRegion,
)
from PySide6.QtWidgets import QWidget

from ..i18n import tr
from . import theme, waves
from .ambient import WaveRenderer
from .brand import APP_NAME

LINES_AT, LINES_S = 0.0, 1.0  # the lines come up out of the background, quickly at first (ease-out): the whip shows
GLOW_AT, GLOW_S = 0.6, 2.4
NAME_AT, NAME_S = 1.3, 1.8  # the wordmark arrives with the music's chord
CREDIT_AT = 2.9
PRELOAD_AT = 2.6  # the app may start its heavy parts (the 3D view) now: they are ready when the hand-off comes
HANDOFF_AT = 4.2  # the earliest hand-off (it waits for the 3D page to be up, but never longer than HANDOFF_MAX)
HANDOFF_MAX = 7.5
WEB_LEAD_S = 0.15  # the dissolve starts this long after the page says its lines are on (a few frames to present them)
WEB_WAIT_S = 2.0  # ...or, if the page never says, this long after it was told
DISSOLVE_S = 1.6  # glow + bright lines ease away (the reference's exit dim is ~1.4 s)
NAME_OUT_S = 1.1  # the wordmark dissolves within the first part of it
PAGE_LINES_S = 0.0  # the page's own lines come on at once, still hidden under the cover (see _paint_lines)
FILL_OUT_S = 0.4  # the plain cover lifts at once (it is the app's own colour): it must not hide the page's lines
REVEAL_LEAD_S = 0.1  # the controller's entrance is released this long before the last pixel of the intro is gone
SKIP_S = 0.35
MAX_SYNC_WAIT_S = 0.8  # the music is rendered on the fly: hold the first (empty) frame until its first note
CREDIT = tr("developed by M")
FPS = 30  # everything moves slowly (lines ~9 px/s, fades >= 1 s): 30 repaints a second look the same, at half the cost

# (light gain 4.3 = the old 2.2 x 0.075/0.036: the waves' light lines got fainter, the titles' keep their strength)
# palettes: glow = (centre colour, alpha) over the app's own background; gain = how much brighter than the app's lines;
# page = how bright the 3D page's copy of the lines measures next to Qt's at the same strength (filmed: .75 / .80)
_DARK = dict(glow=(46, 56, 96), glow_a=0.55, gain=2.6, page=0.75)
_LIGHT = dict(glow=(200, 206, 232), glow_a=0.60, gain=4.3, page=0.80)


def _smooth(x: float) -> float:
    """Smoothstep on 0..1: slow in, slow out (the reference's light is an S curve)."""
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def _span(t: float, start: float, length: float) -> float:
    return _smooth((t - start) / length)


def _rise(t: float, start: float, length: float) -> float:
    """0 -> 1 on an ease-out curve (fast first, then settling): the lines arrive with the whip."""
    x = min(1.0, max(0.0, (t - start) / length))
    return 1.0 - (1.0 - x) ** 3


def line_boost(gain: float, page: float, dissolve: float, fill: float) -> float:
    """How strong (in units of the app's own line strength) the titles' copy of the lines is drawn: together with the
    page's copy that shows (`page` * (1 - fill)) the total is `gain` while the titles hold, then falls to `page`."""
    return (gain - page) * (1.0 - dissolve) + page * fill


def _col(rgb: tuple, a: float) -> QColor:
    return QColor(rgb[0], rgb[1], rgb[2], max(0, min(255, round(a * 255))))


class _Art:
    """Everything the titles draw, rendered once for one window size / theme."""

    def __init__(self, w: int, h: int, dpr: float) -> None:
        self.key = (w, h, dpr, theme.MODE)
        self.w, self.h, self.dpr = w, h, dpr
        self.dark = theme.MODE == "dark"
        pal = _DARK if self.dark else _LIGHT
        self.pal = pal
        self.bh = math.ceil(h * waves.BAND)
        self.band_top = round(h * waves.CENTRE - self.bh / 2)
        self.lines = WaveRenderer(gain=pal["gain"])  # the app's own lines, a little brighter
        self.glow = self._glow(pal)
        self.name, self.name_size = self._wordmark()
        self.scrim = self._scrim()
        self.credit = self._text(CREDIT, theme.ui_font(13, QFont.Weight.Normal, tracking=1.5), theme.MUTED)
        self.hint = self._text(tr("Press any key to skip"), theme.ui_font(11, tracking=1.0), theme.SUBTLE)

    def band(self, margin: int = 24) -> QRect:
        """Where everything that moves while the titles hold lives: the lines' band (the wordmark sits inside it)."""
        return QRect(0, self.band_top - margin, self.w, self.bh + 2 * margin)

    def hint_rect(self) -> QRect:
        """Where the skip hint sits: the one thing outside the band that changes while the titles hold."""
        return QRect(self.w // 2 - 130, self.h - 56, 260, 40)

    # ------------------------------------------------------------------------------------------ pixmaps
    def _pm(self, w: float, h: float) -> QPixmap:
        pm = QPixmap(max(1, round(w * self.dpr)), max(1, round(h * self.dpr)))
        pm.setDevicePixelRatio(self.dpr)
        pm.fill(Qt.GlobalColor.transparent)
        return pm

    def _glow(self, pal: dict) -> QPixmap:
        """One quiet pool of light, centred, that lifts the background a little behind the lines (not a gradient fill:
        at 0 % it is the app's background exactly, so the titles start from, and return to, the real thing)."""
        w, h = self.w, self.h
        pm = self._pm(w, h)
        q = QPainter(pm)
        q.translate(w / 2, h / 2)
        q.scale(1.0, 0.36)  # a flat pool, inside the lines' band
        r = max(w, h) * 0.62
        g = QRadialGradient(QPointF(0, 0), r)
        g.setColorAt(0.0, _col(pal["glow"], pal["glow_a"]))
        g.setColorAt(0.5, _col(pal["glow"], pal["glow_a"] * 0.30))
        g.setColorAt(1.0, _col(pal["glow"], 0.0))
        q.fillRect(QRectF(-r, -r, 2 * r, 2 * r), QBrush(g))
        q.end()
        return pm

    def _scrim(self) -> QPixmap:
        """A wide, soft pool of the background colour behind the wordmark: the lines calm where it sits."""
        hw, hh = 720, 200
        pm = self._pm(hw, hh)
        q = QPainter(pm)
        q.translate(hw / 2, hh / 2)
        q.scale(1.0, hh / hw)
        base = QColor(theme.BG)
        rgb = (base.red(), base.green(), base.blue())
        g = QRadialGradient(QPointF(0, 0), hw / 2)
        g.setColorAt(0.0, _col(rgb, 0.78))
        g.setColorAt(0.5, _col(rgb, 0.45))
        g.setColorAt(1.0, _col(rgb, 0.0))
        q.fillRect(QRectF(-hw / 2, -hw / 2, hw, hw), QBrush(g))
        q.end()
        return pm

    def _wordmark(self) -> tuple[QPixmap, float]:
        """"Dual" (medium) + "Health" (light), the brand's two weights, set once."""
        size = max(30.0, min(58.0, self.w / 22))
        f1 = theme.ui_font(size, QFont.Weight.Medium, tracking=1.0)
        f2 = theme.ui_font(size, QFont.Weight.Light, tracking=1.0)
        a, b = QFontMetricsF(f1).horizontalAdvance("Dual"), QFontMetricsF(f2).horizontalAdvance("Health")
        tw, th = a + b + 16, size * 1.6
        pm = self._pm(tw, th)
        q = QPainter(pm)
        q.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        q.setPen(QColor(theme.TEXT))
        left = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        q.setFont(f1)
        q.drawText(QRectF(8, 0, a + 4, th), left, "Dual")
        q.setFont(f2)
        q.drawText(QRectF(8 + a, 0, b + 4, th), left, "Health")
        q.end()
        return pm, size

    def _text(self, text: str, font: QFont, colour: str) -> QPixmap:
        fm = QFontMetricsF(font)
        tw, th = fm.horizontalAdvance(text) + 16, fm.height() + 6
        pm = self._pm(tw, th)
        q = QPainter(pm)
        q.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        q.setPen(QColor(colour))
        q.setFont(font)
        q.drawText(QRectF(0, 0, tw, th), Qt.AlignmentFlag.AlignCenter, text)
        q.end()
        return pm



class IntroOverlay(QWidget):
    preload = Signal()  # the titles are well under way: the 3D view can be made now, so it is ready at the hand-off
    handoff = Signal()  # the titles start to dissolve: the page's own lines fade in underneath (same lines, same phase)
    revealing = Signal()  # the dissolve is (almost) done: the controller may enter, alone
    finished = Signal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(tr("{app} intro. Press any key to skip.", app=APP_NAME))
        self._t0 = time.monotonic()
        # the wave clock of the app (AmbientStage._t0): the lines are drawn at THIS phase, so they ARE the app's lines
        self._wave_t0 = float(getattr(parent, "_t0", self._t0))
        self._syncing = False
        self._skip_at: float | None = None
        self._handed: float | None = None  # when the page was told to bring its lines in
        self._handoff_at: float | None = None  # when the dissolve starts (the page's lines have begun to fade in)
        self._ready = None  # () -> bool: is whatever sits under the titles (the 3D page) up? (set_ready_check)
        self._done = False
        self._revealed = False
        self._preloaded = False
        self._full = True  # the next frame repaints everything (not only the band the lines live in)
        self._art: _Art | None = None
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)  # even 60 fps pacing
        self._timer.timeout.connect(self._tick)
        self.setGeometry(parent.rect())

    def set_ready_check(self, fn) -> None:
        """`fn()` says whether the page under the titles can take over the lines; the hand-off waits for it."""
        self._ready = fn

    def _art_for(self) -> _Art:
        """The cached pixmaps; made again only if the window size or the theme changed."""
        w, h, dpr = max(2, self.width()), max(2, self.height()), self.devicePixelRatioF()
        if self._art is None or self._art.key != (w, h, dpr, theme.MODE):
            self._art = _Art(w, h, dpr)
            self._full = True
        return self._art

    def start(self) -> None:
        from ..sound import player
        from .activity import activity

        activity().changed.connect(self._on_level)

        self._art_for()  # draw the art before the clock starts, so the first frames are not late
        self._t0 = time.monotonic()
        self._syncing = player().will_play()  # silent (sounds off, no device, tests): nothing to wait for
        if not self._syncing:
            self._start_waves()
        self.show()
        self.raise_()
        self.setFocus()
        self._timer.start(1000 // FPS)

    def _on_level(self, level: str) -> None:
        """Minimised or covered during the titles: nobody's watching, so they end now (and the music with them)."""
        from .activity import AWAY

        if level == AWAY and not self._done:
            from ..sound import player

            player().fade_out("intro", 0.3)
            self._finish()

    def skip(self) -> None:
        if self._skip_at is None and not self._done:
            self._syncing = False
            self._skip_at = self.elapsed()
            self._full = True
            from ..sound import player

            player().fade_out("intro", SKIP_S + 0.2)

    def elapsed(self) -> float:
        return 0.0 if self._syncing else time.monotonic() - self._t0

    def wave_time(self) -> float:
        """The app's wave clock now: the lines' phase (shared with the stage and, through wt0, with the 3D page)."""
        return time.monotonic() - self._wave_t0

    def _sync(self) -> None:
        """Start the clock with the music: when the intro sound starts, or after MAX_SYNC_WAIT_S without it."""
        from ..sound import player

        began = player().started.get("intro")
        now = time.monotonic()
        if began is not None and began >= self._t0 - 0.5:
            self._t0, self._syncing = max(began, self._t0), False
            self._start_waves()
        elif now - self._t0 >= MAX_SYNC_WAIT_S:
            self._t0, self._syncing = now, False
            self._start_waves()

    def _start_waves(self) -> None:
        """The wave clock starts WITH the titles: its first second is the whip (waves.clock), so the app's clock (the
        stage's, which the 3D page's bg.js is told) is restarted at the titles' own zero. After the whip the clock is
        the plain slow motion, and the hand-off (>= HANDOFF_AT, 4 s later) sees no trace of it."""
        self._wave_t0 = self._t0
        if isinstance(getattr(self.parent(), "_t0", None), float):
            self.parent()._t0 = self._t0

    # ------------------------------------------------------------------------------------------ input
    def keyPressEvent(self, _e) -> None:  # noqa: N802
        self.skip()

    def mousePressEvent(self, _e) -> None:  # noqa: N802
        self.skip()

    # ------------------------------------------------------------------------------------------ timeline
    def _dissolve(self, t: float) -> float:
        """0 while the titles hold, then 0 -> 1 over DISSOLVE_S (a skip: over SKIP_S)."""
        if self._skip_at is not None:
            return _smooth((t - self._skip_at) / SKIP_S)
        if self._handoff_at is None:
            return 0.0
        return _smooth((t - self._handoff_at) / DISSOLVE_S)

    def _since_handoff(self, t: float) -> float:
        return 0.0 if self._handoff_at is None else t - self._handoff_at

    def _veil(self, t: float) -> float:
        """How much of the intro covers the app (the background fill and the glow): 1, then down to 0."""
        return 1.0 - self._dissolve(t)

    def _titles(self, t: float) -> float:
        """How much of the wordmark is left: 1 until the hand-off, then it dissolves a little ahead of the rest."""
        if self._skip_at is not None:
            return self._veil(t)
        if self._handoff_at is None:
            return 1.0
        return 1.0 - _smooth((t - self._handoff_at) / NAME_OUT_S)

    def _tick(self) -> None:
        if self._syncing:
            self._sync()
        if self.parent() is not None and self.geometry() != self.parent().rect():
            self.setGeometry(self.parent().rect())
            self._full = True
        t = self.elapsed()
        if not self._preloaded and (self._skip_at is not None or t >= PRELOAD_AT):
            self._preloaded = True
            self.preload.emit()
        if self._handed is None and self._skip_at is None and t >= HANDOFF_AT:
            if t >= HANDOFF_MAX or self._ready is None or self._ready():
                self._handed = t
                self._full = True
                self.handoff.emit()  # the page is told; the dissolve waits for its lines
        if self._handed is not None and self._handoff_at is None and t >= self._handed + WEB_WAIT_S:
            self.begin_dissolve()  # the page never answered: carry on
        if self._skip_at is not None and not self._revealed:
            self.handoff.emit()  # (the page's lines come up at once, the intro fades in SKIP_S)
        if not self._revealed:
            end = (self._handoff_at + DISSOLVE_S) if self._handoff_at is not None else None
            if self._skip_at is not None or (end is not None and t >= end - REVEAL_LEAD_S):
                self._revealed = True
                self.revealing.emit()
        if self._veil(t) <= 0.0:
            self._finish()
            return
        # while the titles hold, everything that changes lives in the lines' band (the glow is confined to it, the
        # wordmark sits in it) plus the small skip hint: only that is repainted and presented, not the whole window
        if self._full or self._handoff_at is not None or self._skip_at is not None:
            self.update()
            self._full = False
        else:
            art = self._art_for()
            region = QRegion(art.band())
            if t < CREDIT_AT + 0.1:
                region += QRegion(art.hint_rect())
            self.update(region)

    def begin_dissolve(self) -> None:
        """The page's own lines have begun to fade in underneath: the titles thin out on the same curve, now."""
        if self._handed is not None and self._handoff_at is None and not self._done:
            self._handoff_at = self.elapsed() + WEB_LEAD_S
            self._full = True
            if os.environ.get("DSH_INTRO_DEBUG"):
                print(f"intro: page told {self._handed:.2f} s, its lines began {self._handoff_at:.2f} s", flush=True)

    def _finish(self) -> None:
        if self._done:
            return
        if not self._preloaded:
            self._preloaded = True
            self.preload.emit()
        if self._handed is None and self._skip_at is None:
            self._handed = self.elapsed()  # (a hand-off the intro never made: the page's lines come up now)
            self.handoff.emit()
        if not self._revealed:
            self._revealed = True
            self.revealing.emit()
        self._done = True
        self._timer.stop()
        parent = self.parentWidget()
        if parent is not None:  # hand focus back quietly (never as a keyboard focus ring on the nav)
            parent.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
            parent.setFocus(Qt.FocusReason.OtherFocusReason)
        self.hide()
        self.finished.emit()
        self.deleteLater()

    # ------------------------------------------------------------------------------------------ painting
    def paintEvent(self, _e) -> None:  # noqa: N802
        t = self.elapsed()
        dis = self._dissolve(t)
        veil = max(0.0, 1.0 - dis)
        art = self._art_for()
        w, h = art.w, art.h
        p = QPainter(self)
        p.setClipRegion(_e.region())

        # 1. the app's own background, opaque while the titles hold (so the stage's waves under it stay unseen), lifting
        #    at the hand-off (it IS the app's background: nothing changes colour, and it must not hide the page's lines)
        fill = veil if self._skip_at is not None else 1.0 - _smooth(self._since_handoff(t) / FILL_OUT_S)
        p.setOpacity(fill)
        p.fillRect(self.rect(), QColor(theme.BG))
        # 2. a faint pool of light behind the lines, gathering slowly and leaving with the dissolve
        glow = _span(t, GLOW_AT, GLOW_S) * veil
        if glow > 0.004:
            p.setOpacity(glow)
            p.drawPixmap(0, 0, art.glow)

        # 3. the app's own wave lines, from the app's own clock, a little brighter. The page's identical lines are
        #    already on, hidden under the cover. What is drawn here adds up, with the page's lines that show (1 - fill),
        #    to the page's own strength + the extra brightness, the extra easing out on an S curve: the lines'
        #    total brightness only ever falls, from `gain` to the page's own, with no dip.
        gain, page = art.pal["gain"], art.pal["page"]
        boost = line_boost(gain, page, dis, fill)
        lines = _rise(t, LINES_AT, LINES_S) * min(1.0, boost / gain)
        if lines > 0.004:
            wt = self.wave_time()
            if wt < waves.MORPH_END:  # the lines undulate (a vector redraw per frame); after it they ARE the tiles
                art.lines.paint_morph(p, w, h, 0, art.band_top, wt, lines)
            else:
                art.lines.paint(p, w, h, art.dpr, 0, art.band_top, wt, lines)

        # 4. the wordmark, out of the dark; it dissolves at the hand-off
        mark_y = h * 0.5 + art.name_size * 0.2
        titles = max(0.0, self._titles(t))
        arrive = _span(t, NAME_AT, NAME_S)
        if titles > 0.004 and arrive > 0.0:
            sw, sh = art.scrim.width() / art.dpr, art.scrim.height() / art.dpr
            p.setOpacity(arrive * titles)
            p.drawPixmap(QPointF(w / 2 - sw / 2, mark_y - sh / 2), art.scrim)
            nw, nh = art.name.width() / art.dpr, art.name.height() / art.dpr
            p.setOpacity(arrive * titles)
            p.drawPixmap(QPointF(w / 2 - nw / 2, mark_y - nh / 2), art.name)
            ca = _span(t, CREDIT_AT, 1.0) * titles
            if ca > 0.004:
                p.setOpacity(ca)
                cw_ = art.credit.width() / art.dpr
                p.drawPixmap(QPointF(w / 2 - cw_ / 2, mark_y + art.name_size * 1.15), art.credit)
            ha = 0.8 * _span(t, 1.8, 1.0) * titles
            if ha > 0.004:
                p.setOpacity(ha)
                hw_ = art.hint.width() / art.dpr
                p.drawPixmap(QPointF(w / 2 - hw_ / 2, h - 48), art.hint)
        p.end()
