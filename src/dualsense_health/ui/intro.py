"""Opening titles (§41): a calm, slow sequence with its own music (sound/synth.intro), in the spirit of a console's boot
of the XMB era, but entirely our own: a deep gradient, two ribbons of light that sweep slowly across, a few soft glints,
the "DualHealth" wordmark arriving out of the light, then a graceful fade into the app. ~5.6 s, skippable with any
key or click, shown once per launch, off with reduced motion or in Settings.

The ribbons are the app's own wave ribbon (ui/waves.py): the same lines, the same band, the same periods. The titles
fill the space between some of those lines with light and draw all of them brighter, and they sweep fast at first and
slow down to nearly the app's speed, so what stays behind the controller is the same ribbon, only quieter.

    0.0 s  a deep gradient; the ribbons of light sweep in (fast, easing to the app's pace)
    0.5 s  first soft flare travelling along a ribbon
    1.3 s  "DualHealth" fades in out of the light, left to right (with the music's chord)
    2.5 s  three small glints (the music's three sparkles); "developed by M", small and quiet
    3.3 s  (unseen) the app starts making the 3D controller, so it is ready when the titles leave
    4.2 s  the wordmark leaves; the ribbons stay
    4.8 s  the gradient lifts; the thin ribbon stays as the app's own waves (MainWindow._bloom, controller entrance)

Cost: everything heavy is drawn ONCE (gradient, two ribbon tiles, the wave lines, sprites, the wordmark) and each frame
only slides and blends those pixmaps (a handful of blits, no paths, no gradients, no text layout).
"""

from __future__ import annotations

import math
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetricsF,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget

from . import theme, waves
from .ambient import WaveRenderer
from .brand import APP_NAME

NAME_AT, NAME_S = 1.3, 1.7  # the wordmark arrives with the music's chord
CREDIT_AT = 2.9
GLINTS = ((2.5, 0.36, 0.40), (2.85, 0.62, 0.55), (3.2, 0.47, 0.64))  # (time, x as a fraction of the width, y)
PRELOAD_AT = 3.3  # the app may start its heavy parts (the 3D view) now: they are ready as the titles leave
TITLES_OUT_AT = 4.2  # the wordmark leaves first...
FADE_OUT_AT = 4.8  # ...then the gradient lifts and the app arrives (no double exposure)
TOTAL_S = 5.6
SKIP_S = 0.35
MAX_SYNC_WAIT_S = 0.8  # the music is rendered on the fly: hold the first (black) frame until its first note
CREDIT = "developed by M"
FPS = 60
SWEEP = 28.0  # how much faster than the app the ribbons move at 0 s...
SWEEP_TAU = 1.5  # ...easing down to the app's own pace with this time constant
# gentle flares that travel along a ribbon: (start s, layer, line, x at start as a fraction of the width, px/s, life s)
FLARES = ((0.45, 0, 4, 0.10, 230.0, 2.6), (0.9, 1, 5, 0.92, -210.0, 2.6), (1.9, 0, 3, 0.30, 200.0, 2.4),
          (3.0, 1, 3, 0.70, -170.0, 1.8))

# palettes: (gradient top, gradient bottom, glow centre, ribbon light, ribbon fill, flare)
_DARK = dict(top="#04050a", bottom="#0b1020", glow=(70, 90, 160), light=(196, 214, 255), flare=(190, 208, 255))
_LIGHT = dict(top="#ffffff", bottom="#eceef6", glow=(150, 160, 205), light=(92, 104, 160), flare=(120, 132, 190))


def _ease(x: float) -> float:
    """OutCubic on 0..1 (the app's soft attack)."""
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


def _span(t: float, start: float, length: float) -> float:
    return _ease((t - start) / length)


def _smooth(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def sweep_time(t: float) -> float:
    """The ribbon's clock: SWEEP times faster than real time at 0 s, easing to ~1.6x by the end (the app pace)."""
    return t + (SWEEP - 1) * SWEEP_TAU * (1 - math.exp(-t / SWEEP_TAU))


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
        self.band_top = round(h * 0.5 - self.bh / 2)
        self.lines = WaveRenderer(gain=3.6 if self.dark else 2.6)  # the app's lines, brighter
        self.bg = self._gradient(pal)
        self.ribbons = [self._ribbon(layer, pal) for layer in range(2)]
        self.flare = self._flare(pal["flare"], 64)
        self.glint = self._glint(pal["flare"], 70)
        self.halo = self._halo(pal)
        self.name, self.name_size = self._wordmark()
        self.credit = self._text(CREDIT, theme.ui_font(13, QFont.Weight.Normal, tracking=1.5), theme.MUTED)
        self.hint = self._text("Press any key to skip", theme.ui_font(11, tracking=1.0), theme.SUBTLE)

    # ------------------------------------------------------------------------------------------ pixmaps
    def _pm(self, w: float, h: float) -> QPixmap:
        pm = QPixmap(max(1, round(w * self.dpr)), max(1, round(h * self.dpr)))
        pm.setDevicePixelRatio(self.dpr)
        pm.fill(Qt.GlobalColor.transparent)
        return pm

    def _gradient(self, pal: dict) -> QPixmap:
        w, h = self.w, self.h
        pm = self._pm(w, h)
        q = QPainter(pm)
        g = QLinearGradient(0, 0, 0, h)
        g.setColorAt(0.0, QColor(pal["top"]))
        g.setColorAt(1.0, QColor(pal["bottom"]))
        q.fillRect(QRectF(0, 0, w, h), QBrush(g))
        r = QRadialGradient(QPointF(w * 0.5, h * 0.5), max(w, h) * 0.62)  # a deep glow behind the ribbons
        r.setColorAt(0.0, _col(pal["glow"], 0.34 if self.dark else 0.30))
        r.setColorAt(0.55, _col(pal["glow"], 0.10 if self.dark else 0.08))
        r.setColorAt(1.0, _col(pal["glow"], 0.0))
        q.fillRect(QRectF(0, 0, w, h), QBrush(r))
        q.end()
        return pm

    def _ribbon(self, layer: int, pal: dict) -> tuple:
        """One ribbon of light between two of the app's own lines (layer 0: lines 2..6, layer 1: lines 3..7), as a
        seamless tile: a satin fill, three lines inside it and a soft glow along both edges."""
        _lines, per, speed = waves.LAYERS[layer]
        lo, hi = (2, 6) if layer == 0 else (3, 7)
        w, h, bh = self.w, self.h, self.bh
        period = waves.period_px(w, per)
        cw = w + period
        xs = range(0, cw + 8, 8)

        def curve(k: float) -> list[tuple[float, float]]:
            return [(sx, waves.line_y(k, sx, period, bh, h)) for sx in xs]

        edge_a, edge_b = curve(lo), curve(hi)
        ys = [y for _x, y in edge_a + edge_b]
        pad = 30
        top, bot = math.floor(min(ys)) - pad, math.ceil(max(ys)) + pad
        pm = self._pm(cw, bot - top)
        q = QPainter(pm)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        q.translate(0, -top)
        silk = QPainterPath()
        silk.moveTo(*edge_a[0])
        for x, y in edge_a[1:]:
            silk.lineTo(x, y)
        for x, y in reversed(edge_b):
            silk.lineTo(x, y)
        silk.closeSubpath()
        fill_a = 0.10 if self.dark else 0.09
        q.fillPath(silk, _col(pal["light"], fill_a))
        mid = (lo + hi) / 2
        for k, a in ((lo, 1.0), (hi, 1.0), (mid, 0.55), ((lo + mid) / 2, 0.35), ((hi + mid) / 2, 0.35)):
            pts = curve(k)
            path = QPainterPath()
            path.moveTo(*pts[0])
            for x, y in pts[1:]:
                path.lineTo(x, y)
            q.setBrush(Qt.BrushStyle.NoBrush)
            for width, alpha in ((22.0, 0.025), (11.0, 0.05), (5.0, 0.09), (1.4, 0.55)):
                pen = QPen(_col(pal["light"], alpha * a * (1.0 if self.dark else 0.85)), width)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                q.setPen(pen)
                q.drawPath(path)
        q.end()
        return pm, period, speed, top

    def _flare(self, rgb: tuple, r: int) -> QPixmap:
        pm = self._pm(2 * r, 2 * r)
        q = QPainter(pm)
        g = QRadialGradient(QPointF(r, r), r)
        g.setColorAt(0.0, _col((255, 255, 255) if self.dark else rgb, 0.95))
        g.setColorAt(0.12, _col(rgb, 0.55))
        g.setColorAt(0.45, _col(rgb, 0.12))
        g.setColorAt(1.0, _col(rgb, 0.0))
        q.fillRect(QRectF(0, 0, 2 * r, 2 * r), QBrush(g))
        q.end()
        return pm

    def _glint(self, rgb: tuple, r: int) -> QPixmap:
        """A four-pointed glint: a long thin horizontal streak, a shorter vertical one, a small bright core."""
        pm = self._pm(2 * r, 2 * r)
        q = QPainter(pm)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = QPointF(r, r)
        core = (255, 255, 255) if self.dark else rgb
        for ang, ln, wid in ((0, r, 2.2), (90, r * 0.7, 1.8)):
            q.save()
            q.translate(c)
            q.rotate(ang)
            g = QLinearGradient(-ln, 0, ln, 0)
            g.setColorAt(0.0, _col(rgb, 0.0))
            g.setColorAt(0.5, _col(core, 0.9))
            g.setColorAt(1.0, _col(rgb, 0.0))
            q.fillRect(QRectF(-ln, -wid / 2, 2 * ln, wid), QBrush(g))
            q.restore()
        g = QRadialGradient(c, r * 0.28)
        g.setColorAt(0.0, _col(core, 0.95))
        g.setColorAt(1.0, _col(rgb, 0.0))
        q.fillRect(QRectF(0, 0, 2 * r, 2 * r), QBrush(g))
        q.end()
        return pm

    def _halo(self, pal: dict) -> QPixmap:
        """A wide, soft scrim of the background colour behind the wordmark: the ribbon calms where it sits."""
        hw, hh = 760, 230
        pm = self._pm(hw, hh)
        q = QPainter(pm)
        q.translate(hw / 2, hh / 2)
        q.scale(1.0, hh / hw)
        base = (3, 5, 12) if self.dark else (255, 255, 255)
        g = QRadialGradient(QPointF(0, 0), hw / 2)
        g.setColorAt(0.0, _col(base, 0.80))
        g.setColorAt(0.45, _col(base, 0.55))
        g.setColorAt(1.0, _col(base, 0.0))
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
    preload = Signal()  # the titles are nearly over: the 3D view can be made now, so it is ready when they leave
    revealing = Signal()  # the titles start to leave: time for the app to arrive underneath
    finished = Signal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(f"{APP_NAME} intro. Press any key to skip.")
        self._t0 = time.monotonic()
        self._syncing = False
        self._skip_at: float | None = None
        self._done = False
        self._revealed = False
        self._preloaded = False
        self._art: _Art | None = None
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)  # even 60 fps pacing
        self._timer.timeout.connect(self._tick)
        self.setGeometry(parent.rect())

    def _art_for(self) -> _Art:
        """The cached pixmaps; made again only if the window size or the theme changed."""
        w, h, dpr = max(2, self.width()), max(2, self.height()), self.devicePixelRatioF()
        if self._art is None or self._art.key != (w, h, dpr, theme.MODE):
            self._art = _Art(w, h, dpr)
        return self._art

    def start(self) -> None:
        from ..sound import player
        from .activity import activity

        activity().changed.connect(self._on_level)

        self._art_for()  # draw the art before the clock starts, so the first frames are not late
        self._t0 = time.monotonic()
        self._syncing = player().will_play()  # silent (sounds off, no device, tests): nothing to wait for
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
            from ..sound import player

            player().fade_out("intro", SKIP_S + 0.2)

    def elapsed(self) -> float:
        return 0.0 if self._syncing else time.monotonic() - self._t0

    def _sync(self) -> None:
        """Start the clock with the music: when the intro sound starts, or after MAX_SYNC_WAIT_S without it."""
        from ..sound import player

        began = player().started.get("intro")
        now = time.monotonic()
        if began is not None and began >= self._t0 - 0.5:
            self._t0, self._syncing = max(began, self._t0), False
        elif now - self._t0 >= MAX_SYNC_WAIT_S:
            self._t0, self._syncing = now, False

    # ------------------------------------------------------------------------------------------ input
    def keyPressEvent(self, _e) -> None:  # noqa: N802
        self.skip()

    def mousePressEvent(self, _e) -> None:  # noqa: N802
        self.skip()

    # ------------------------------------------------------------------------------------------ timeline
    def _veil(self, t: float) -> float:
        """How much of the intro covers the app: 1 until the fade, then down to 0."""
        if self._skip_at is not None:
            return 1 - _ease((t - self._skip_at) / SKIP_S)
        return 1 - _span(t, FADE_OUT_AT, TOTAL_S - FADE_OUT_AT)

    def _tick(self) -> None:
        if self._syncing:
            self._sync()
        if self.parent() is not None and self.geometry() != self.parent().rect():
            self.setGeometry(self.parent().rect())
        if not self._preloaded and (self._skip_at is not None or self.elapsed() >= PRELOAD_AT):
            self._preloaded = True
            self.preload.emit()
        if not self._revealed and (self._skip_at is not None or self.elapsed() >= FADE_OUT_AT):
            self._revealed = True
            self.revealing.emit()
        if self._veil(self.elapsed()) <= 0.0:
            self._finish()
            return
        self.update()

    def _finish(self) -> None:
        if self._done:
            return
        if not self._preloaded:
            self._preloaded = True
            self.preload.emit()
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

    def _titles(self, t: float) -> float:
        """How much of the wordmark is left: 1 until it leaves, then 0 (with a skip, it leaves with the veil)."""
        if self._skip_at is not None:
            return min(1 - _span(t, TITLES_OUT_AT, FADE_OUT_AT - TITLES_OUT_AT), self._veil(t))
        return 1 - _span(t, TITLES_OUT_AT, FADE_OUT_AT - TITLES_OUT_AT)

    # ------------------------------------------------------------------------------------------ painting
    def paintEvent(self, _e) -> None:  # noqa: N802
        t = self.elapsed()
        veil = max(0.0, self._veil(t))
        art = self._art_for()
        p = QPainter(self)
        w, h = art.w, art.h
        mode = QPainter.CompositionMode
        add = mode.CompositionMode_Plus if art.dark else mode.CompositionMode_SourceOver

        # 1. the gradient: the app's own background shows through as it lifts
        p.setOpacity(veil)
        p.drawPixmap(0, 0, art.bg)

        # 2. the ribbons of light, then the app's own wave lines (brighter) on top: the same lines, the same motion
        tau = sweep_time(t)
        lift = _smooth(t / 1.6)  # the light arrives over the first moments
        for pm, period, speed, top in art.ribbons:
            off = waves.offset(tau, speed, period)
            p.setOpacity(veil * lift)
            p.drawPixmap(-int(off), art.band_top + top, pm)
        p.setOpacity(veil * lift)
        art.lines.paint(p, w, h, art.dpr, 0, art.band_top, tau, 1.0)

        # 3. flares riding the ribbons, and the three glints
        p.setCompositionMode(add)
        for ts, layer, k, x0, v, life in FLARES:
            u = (t - ts) / life
            if 0.0 < u < 1.0:
                _lines, per, speed = waves.LAYERS[layer]
                period = waves.period_px(w, per)
                x = x0 * w + v * (t - ts)
                y = art.band_top + waves.line_y(k, (x + waves.offset(tau, speed, period)) % period, period, art.bh, h)
                a = math.sin(math.pi * u) ** 2 * 0.85
                p.setOpacity(veil * a)
                r = art.flare.width() / art.dpr / 2
                p.drawPixmap(QPointF(x - r, y - r), art.flare)
        mark_y = h * 0.5 + art.name_size * 0.2
        for gt, gx, gy in GLINTS:
            u = (t - gt) / 0.9
            if 0.0 < u < 1.0:
                a = math.sin(math.pi * u) ** 1.5
                s = 0.55 + 0.45 * a
                r = art.glint.width() / art.dpr / 2
                p.save()
                p.translate(gx * w, mark_y - art.name_size * 0.9 + (gy - 0.5) * art.name_size * 1.4)
                p.scale(s, s)
                p.setOpacity(veil * a)
                p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                p.drawPixmap(QPointF(-r, -r), art.glint)
                p.restore()
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)

        # 4. the wordmark, out of the light
        titles = max(0.0, self._titles(t))
        if titles > 0.004:
            arrive = _span(t, NAME_AT, NAME_S)
            if arrive > 0.0:
                hw, hh = art.halo.width() / art.dpr, art.halo.height() / art.dpr
                p.setOpacity(veil * arrive * titles)
                p.drawPixmap(QPointF(w / 2 - hw / 2, mark_y - hh / 2), art.halo)
                nw, nh = art.name.width() / art.dpr, art.name.height() / art.dpr
                dy = (1 - arrive) * 6.0  # settles the last few pixels
                x, y = w / 2 - nw / 2, mark_y - nh / 2 + dy
                p.setOpacity(veil * titles)
                if arrive >= 0.999:
                    p.drawPixmap(QPointF(x, y), art.name)
                else:
                    p.drawPixmap(QPointF(x, y), self._wiped(art.name, arrive))
            ca = _span(t, CREDIT_AT, 1.0) * titles * veil
            if ca > 0.004:
                p.setOpacity(ca)
                cw_ = art.credit.width() / art.dpr
                p.drawPixmap(QPointF(w / 2 - cw_ / 2, mark_y + art.name_size * 1.15), art.credit)
            ha = 0.8 * _span(t, 1.8, 1.0) * titles * veil
            if ha > 0.004:
                p.setOpacity(ha)
                hw_ = art.hint.width() / art.dpr
                p.drawPixmap(QPointF(w / 2 - hw_ / 2, h - 48), art.hint)
        p.end()

    @staticmethod
    def _wiped(pm: QPixmap, progress: float) -> QPixmap:
        """The wordmark revealed left to right with a soft edge (a small pixmap: cheap to mask each frame)."""
        out = QPixmap(pm)
        q = QPainter(out)
        q.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        w = pm.width() / pm.devicePixelRatio()
        soft = 0.45
        head = progress * (1.0 + soft)  # 0 .. 1+soft in units of the width
        g = QLinearGradient(0, 0, w, 0)
        g.setColorAt(0.0, QColor(0, 0, 0, 255))
        g.setColorAt(max(0.0, min(1.0, head - soft)), QColor(0, 0, 0, 255))
        g.setColorAt(max(0.0, min(1.0, head)), QColor(0, 0, 0, 0))
        g.setColorAt(1.0, QColor(0, 0, 0, 0))
        q.fillRect(QRectF(0, 0, w, pm.height() / pm.devicePixelRatio()), QBrush(g))
        q.end()
        return out
