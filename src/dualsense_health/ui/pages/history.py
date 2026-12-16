"""History: what the recorder learned over days and weeks. Verdicts in plain words, three calm charts, the odd events.

Reads the SQLite history (written by the app window and the background tracker). Nothing is computed while the page
is hidden; while visible it refreshes at most every 30 s, and the queries run on a worker thread, so the UI never waits.
"""

from __future__ import annotations

import os
import re
import time
from datetime import datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QObject, QPoint, QPointF, QRectF, QRunnable, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ... import i18n
from ...health import analysis, issues, report
from ...health.analysis import ORDER, Summary
from ...i18n import mark, tr, trn
from ...storage.history import HistoryStore
from ...storage.paths import data_dir
from .. import history_conclusion, issue_advice, theme
from ..design import Pill, eased, fade_in, glow, mix, run
from ..hub import ControllerHub
from .common import VerdictDot, actions_bar, hint, label, prose, prose_html, set_prose
from .known_issues import Caption, KnownIssues

REFRESH_MS = 30_000
BADGE_MS = 60_000  # how often the page menu's open-issue count is re-read, whichever page is showing (one small query)
STALE_S = 10.0  # showing the page again within this time reuses what is on screen
PAGE_MAX = 1100  # px: the page is centred and never wider than this (UX explore #13)
COL_GAP = 56
MARGIN = 18  # the same either side of the page (it used to be 14 on the right only)
PERIOD_ITEMS = (("7d", mark("7 days")), ("30d", mark("30 days")), ("all", mark("All time")))


def _day(ts: float) -> str:
    return i18n.fmt_datetime(ts, "d MMM")


def _axis_day(ts: float, span_s: float) -> str:
    """Axis end labels: '13 Nov', or 'Dec 2025' once the chart spans most of a year."""
    return i18n.fmt_datetime(ts, "MMM yyyy" if span_s > 250 * 86400 else "d MMM")


def _when(ts: float) -> str:
    """One date-and-time format for the whole page: '11 Dec, 22:36' (UX audit P3-10; no %-d: not on Windows)."""
    return i18n.fmt_datetime(ts, "d\u00a0MMM, HH:mm")  # a no-break space: a line never splits "11" from "Dec"


_WHEN_RE = re.compile(r"\b(Today|Yesterday|\d{1,2} [A-Z][a-z]{2}) (\d{2}:\d{2})\b")


def _absolute_times(text: str, now: float) -> str:
    """The analysis writes 'Today 00:47' next to '11 Dec 22:36'; show every time the same way (UX audit P3-10)."""
    base = datetime.fromtimestamp(now).date()

    def fix(m: re.Match) -> str:
        word, hm = m.group(1), m.group(2)
        if word in ("Today", "Yesterday"):
            day = base - timedelta(days=0 if word == "Today" else 1)
            return i18n.fmt_datetime(datetime(day.year, day.month, day.day).timestamp(), "d\u00a0MMM") + f", {hm}"
        return f"{word.replace(' ', chr(0xA0))}, {hm}"

    return _WHEN_RE.sub(fix, text)


# the word that goes with each dot, so the colour is never the only signal (UX audit P2-14)
SEVERITY_WORDS = {"good": mark("Good"), "watch": mark("Worth a look"),  # labels: sentence case
                  "bad": mark("Needs attention")}


def _motion_off() -> bool:
    return os.environ.get("DSH_REDUCED_MOTION") == "1" or bool(theme.REDUCED_MOTION)  # tests, or Settings / the system


# ---------------------------------------------------------------------------------------------- background work
class _Signals(QObject):
    done = Signal(int, object)
    failed = Signal(int, str)


class _Job(QRunnable):
    def __init__(self, token: int, fn, sig: _Signals) -> None:
        super().__init__()
        self.token, self.fn, self.sig = token, fn, sig

    def run(self) -> None:
        try:
            result = self.fn()
        except Exception as exc:  # noqa: BLE001 - a damaged database must show a message, not a traceback
            self.sig.failed.emit(self.token, str(exc))
        else:
            self.sig.done.emit(self.token, result)


# ---------------------------------------------------------------------------------------------- small widgets
class _Word(QWidget):
    """The severity word in the dot's colour. Painted, so it follows a light/dark switch without a rebuild."""

    def __init__(self, level: str, text: str) -> None:
        super().__init__()
        self.level, self.text = level, text
        self._font = theme.ui_font(11, QFont.Weight.Medium, 0.4)
        self.setFixedHeight(16)
        self.setFixedWidth(QFontMetrics(self._font).horizontalAdvance(text) + 4)

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setFont(self._font)
        p.setPen(QColor(theme.VERDICT_COLOURS.get(self.level, theme.MUTED)))
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.text)


class _Conclusion(QWidget):
    """The calm line at the top of the page: a small dot in the level's colour and one sentence
    (ui/history_conclusion.py). Painted dot, wrapping text; hidden when there is nothing true to say."""

    DOT = 8

    def __init__(self) -> None:
        super().__init__()
        self.level = "info"
        self.dot = QWidget()
        self.dot.setFixedSize(self.DOT + 4, 20)
        self.dot.paintEvent = self._paint_dot  # a tiny painted widget: no class of its own
        self.text = QLabel("")
        self.text.setFont(theme.ui_font(13))
        self.text.setWordWrap(True)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(8)
        lay.addWidget(self.dot, 0, Qt.AlignmentFlag.AlignTop)
        lay.addWidget(self.text, 1)
        self.kind = ""
        self.set(None)

    def _paint_dot(self, _e) -> None:
        p = QPainter(self.dot)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.VERDICT_COLOURS.get(self.level, theme.MUTED)))
        p.drawEllipse(QRectF(2, 7, self.DOT, self.DOT))

    def set(self, c) -> None:
        self.kind = c.kind if c else ""
        self.level = c.level if c else "info"
        self.text.setText(c.text if c else "")
        self.setAccessibleName(self.text.text())
        self.setVisible(bool(c))
        self.dot.update()

    def fit(self, width: int) -> None:
        w = max(120, width)
        self.text.setMinimumSize(0, 0)
        self.text.setMaximumSize(16777215, 16777215)
        self.text.setFixedWidth(max(60, w - self.DOT - 12 - 8))
        self.text.setFixedHeight(max(0, self.text.heightForWidth(self.text.width())))


class _Finding(QWidget):
    """Dot, then the severity word, the sentence and a quieter detail line. Unboxed, on the stage."""

    def __init__(self, level: str, text: str, detail: str = "", quiet: bool = False) -> None:
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 6, 0, 6)
        lay.setSpacing(10)
        lay.addWidget(VerdictDot(level, top=9), 0, Qt.AlignmentFlag.AlignTop)
        self.labels: list[QLabel] = []  # the text is left-aligned right next to its dot, whatever the width (#13)
        col = QVBoxLayout()
        col.setSpacing(3)
        word = SEVERITY_WORDS.get(level)
        if word:
            col.addWidget(_Word(level, tr(word)), 0, Qt.AlignmentFlag.AlignLeft)
        t = QLabel(text)
        t.setWordWrap(True)
        t.setFont(theme.ui_font(13 if quiet else 14))
        if quiet:
            t.setObjectName("muted")  # the all-clear line under the problems: present, not competing
        col.addWidget(t, 0, Qt.AlignmentFlag.AlignLeft)
        self.labels.append(t)
        if detail and level != "good":
            d = QLabel(prose_html(detail, line=120, gap_px=0).replace('<p style="', '<p style="font-size:12px; '))
            d.setTextFormat(Qt.TextFormat.RichText)
            d.setObjectName("faint")
            d.setWordWrap(True)
            col.addWidget(d, 0, Qt.AlignmentFlag.AlignLeft)
            self.labels.append(d)
        elif detail:
            t.setToolTip(detail)
        lay.addLayout(col, 0)
        lay.addStretch(1)  # spare width goes to the right of the text, never between the dot and the text
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

    def fit(self, width: int) -> None:
        """Give the text its real width and the height that wrapping needs. A wrapping QLabel in a row of columns
        otherwise reports its narrowest wrap, and the page scrolled although everything fits (UX audit N-10)."""
        w = max(120, min(480, width - 24))  # 24 = the dot and its gap; 480 keeps lines a readable length
        for lab in self.labels:
            lab.setMinimumSize(0, 0)  # an earlier fixed size would clamp heightForWidth to itself
            lab.setMaximumSize(16777215, 16777215)
            lab.setFixedWidth(w)
            lab.ensurePolished()  # the stylesheet's font first: measured before it, the line came out 2 px short
            lab.setFixedHeight(lab.heightForWidth(w))


class _Head(QWidget):
    """A section heading of the page: the same tracked small caps as a chart's title, in a row as tall as the range
    chips so that the left column's heading and the right column's chips share one line."""

    HEIGHT = 40

    def __init__(self, text: str) -> None:
        super().__init__()
        self.setFixedHeight(self.HEIGHT)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.label = Caption(text.upper())
        lay.addWidget(self.label, 0, Qt.AlignmentFlag.AlignVCenter)
        lay.addStretch(1)


class PeriodSwitch(QWidget):
    """7 days / 30 days / All time: the chosen one is the solid pill."""

    changed = Signal(str)

    def __init__(self, current: str = "30d") -> None:
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        lay.addStretch(1)  # a leading spacer centres the chips (the empty page); set_centred(False) removes it
        self._lay = lay
        self._centred = True
        self.pills: dict[str, Pill] = {}
        for key, text in PERIOD_ITEMS:
            pill = Pill(tr(text))
            pill.setFont(theme.ui_font(12, QFont.Weight.Medium))
            pill.set_pill_height(40, min_width=56)  # 40 px target (UX audit P2-18); shrinks if the row is short
            pill.clicked.connect(lambda _=False, k=key: self.select(k))
            self.pills[key] = pill
            lay.addWidget(pill)
        lay.addStretch(1)
        sp = self.sizePolicy()
        sp.setRetainSizeWhenHidden(True)  # hidden on the empty page without moving what is below it
        self.setSizePolicy(sp)
        self.current = current
        self._paint()

    def set_centred(self, on: bool) -> None:
        if on and not self._centred:
            self._lay.insertStretch(0, 1)
        elif not on and self._centred:
            self._lay.takeAt(0)  # the leading spacer: the chips start at the left edge of the charts
        self._centred = on

    def select(self, key: str, emit: bool = True) -> None:
        if key == self.current:
            return
        self.current = key
        self._paint()
        if emit:
            self.changed.emit(key)

    def _paint(self) -> None:
        for key, pill in self.pills.items():
            pill.setObjectName("" if key == self.current else "secondary")
            pill.update()


# ---------------------------------------------------------------------------------------------- charts
class _Chart(QWidget):
    """Shared frame: tracked title top-left, legend (or hover read-out) top-right, hairline grid, first/last date."""

    PAD_L, PAD_R, PAD_T, PAD_B = 34, 6, 26, 20

    def __init__(self, title: str, height: int = 150) -> None:
        super().__init__()
        self.setLayoutDirection(Qt.LayoutDirection.LeftToRight)  # physical: never mirrored (RTL)
        self.title = title
        self.legend: list[tuple[str, str]] = []  # (text, colour key: "text" ink | "grey" | "soft" light grey | hex)
        self.empty_text = tr("Not enough data yet")
        self.hover_text = ""
        self._reveal = 1.0
        self._sig: object = None
        self._anim = eased(self, self._set_reveal, theme.DURATION_SLOW + 200)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumHeight(height)  # grows with a tall window (up to ~1.8×), never below a readable chart
        self.setMaximumHeight(round(height * 1.8))
        self.setMouseTracking(True)

    def _set_reveal(self, v: float) -> None:
        self._reveal = v
        self.update()

    def _changed(self, sig) -> None:
        """Animate the draw-in only when the data really changed (not on every 30 s refresh)."""
        if sig != self._sig:
            self._sig = sig
            if _motion_off() or not self.isVisible():
                self._reveal = 1.0
            else:
                run(self._anim, 0.0, 1.0)
        self.update()

    def plot(self) -> QRectF:
        return QRectF(self.pad_l(), self.PAD_T, self.width() - self.pad_l() - self.PAD_R,
                      self.height() - self.PAD_T - self.PAD_B)

    @staticmethod
    def colour(key: str) -> QColor:
        if key == "text":
            return QColor(theme.TEXT)
        if key == "grey":  # the second series: a mid grey, readable on both backgrounds
            return QColor(theme.OUTLINE_HOVER)
        if key == "soft":  # the quiet bar behind the ink one
            c = QColor(theme.TEXT)
            c.setAlphaF(0.28)
            return c
        return QColor(key)

    def pad_l(self) -> int:
        """The left margin holds the value labels: 34 px, more when a language writes "10 h" wider (zh_CN "10 小时")."""
        unit = getattr(self, "unit", " h")
        wide = QFontMetrics(theme.ui_font(10)).horizontalAdvance(self._axis_label(10, unit)) + 8
        return max(self.PAD_L, wide)

    @staticmethod
    def _axis_label(v: float, unit: str) -> str:
        return tr("{v:g} h", v=float(v)) if unit == " h" else f"{v:g}{unit}"

    def has_data(self) -> bool:
        return False

    def draw_data(self, p: QPainter, r: QRectF) -> None:  # filled in by subclasses
        raise NotImplementedError

    def axis(self) -> tuple[float, str, float, float]:
        """(ymax, unit, t0, t1) for the grid and the date labels."""
        raise NotImplementedError

    def leaveEvent(self, _e) -> None:  # noqa: N802
        if self.hover_text:
            self.hover_text = ""
            self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setFont(theme.label_font(10))
        p.setPen(QColor(theme.MUTED))
        p.drawText(QRectF(0, 0, self.width() * 0.5, 16), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   self.title.upper())
        r = self.plot()
        if not self.has_data():
            p.setFont(theme.ui_font(12))
            p.setPen(QColor(theme.MUTED))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, self.empty_text)
            return
        ymax, unit, t0, t1 = self.axis()
        p.setFont(theme.ui_font(10))
        for k in range(3):  # three hairlines: 0, half, max
            y = r.bottom() - r.height() * k / 2
            p.setPen(QPen(QColor(theme.HAIRLINE), 1))
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
            p.setPen(QColor(theme.MUTED))
            p.drawText(QRectF(0, y - 8, self.pad_l() - 6, 16),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       self._axis_label(ymax * k / 2, unit))
        p.setPen(QColor(theme.MUTED))
        p.drawText(QRectF(r.left(), r.bottom() + 4, 80, 14), Qt.AlignmentFlag.AlignLeft, _axis_day(t0, t1 - t0))
        p.drawText(QRectF(r.right() - 80, r.bottom() + 4, 80, 14), Qt.AlignmentFlag.AlignRight,
                   _axis_day(t1, t1 - t0))
        self.draw_data(p, r)
        # top-right: hover read-out, otherwise the legend
        p.setFont(theme.ui_font(11))
        if self.hover_text:
            p.setPen(QColor(theme.TEXT))
            p.drawText(QRectF(self.width() * 0.3, 0, self.width() * 0.7, 16),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, self.hover_text)
        else:
            x = float(self.width())
            for text, key in reversed(self.legend):
                w = p.fontMetrics().horizontalAdvance(text)
                x -= w
                p.setPen(QColor(theme.MUTED))
                p.drawText(QRectF(x, 0, w + 2, 16), Qt.AlignmentFlag.AlignVCenter, text)
                x -= 12
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(self.colour(key))
                p.drawEllipse(QPointF(x + 4, 8), 2.6, 2.6)
                x -= 12


class TrendChart(_Chart):
    """Resting distance from centre over time, one line per stick, with the 5 % 'games hide this' line."""

    def __init__(self, title: str | None = None) -> None:
        super().__init__(title or tr("Stick drift"))
        self.series: list[tuple[str, str, list[tuple[float, float]]]] = []
        self.now: dict[str, float | None] = {}
        self.empty_text = tr("Needs a few days of rest data")
        self.setToolTip(tr("How far each stick rests from centre (median per day).\n"
                           "Under the dashed 5% line, most games ignore it."))

    def set_series(self, series: list[tuple[str, str, list[tuple[float, float]]]],
                   now: dict[str, float | None] | None = None) -> None:
        """now = the figure the verdict uses (median of the last week), shown in the legend."""
        self.series = [s for s in series if len(s[2]) >= 2]
        self.now = now or {}

        def level(n: str, pts) -> float:
            v = self.now.get(n)
            return float(v if v is not None else pts[-1][1])

        self.legend = [(tr("{name} {value:.1f}%", name=n, value=level(n, pts)), c) for n, c, pts in self.series]
        self._changed([(n, tuple(pts)) for n, _, pts in self.series])

    def has_data(self) -> bool:
        return bool(self.series)

    def axis(self):
        ts = [t for _, _, pts in self.series for t, _ in pts]
        top = max(v for _, _, pts in self.series for _, v in pts)
        ymax = float(max(6, int(top * 1.25 / 2 + 1) * 2))
        return ymax, "%", min(ts), max(ts)

    def _xy(self, r: QRectF, t: float, v: float) -> QPointF:
        ymax, _u, t0, t1 = self.axis()
        x = r.left() + (r.width() * (t - t0) / (t1 - t0) if t1 > t0 else r.width() / 2)
        return QPointF(x, r.bottom() - r.height() * min(v, ymax) / ymax)

    def draw_data(self, p: QPainter, r: QRectF) -> None:
        ymax = self.axis()[0]
        for limit in (analysis.REST_OK, analysis.REST_BAD):
            if limit < ymax * 0.97:
                y = r.bottom() - r.height() * limit / ymax
                col = QColor(theme.WATCH if limit == analysis.REST_OK else theme.BAD)
                col.setAlphaF(0.55)
                p.setPen(QPen(col, 1, Qt.PenStyle.DashLine))
                p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
                p.setFont(theme.ui_font(10))
                p.drawText(QRectF(r.left() + 4, y - 15, 60, 13), Qt.AlignmentFlag.AlignLeft, f"{limit:g}%")
        p.save()
        p.setClipRect(QRectF(0, 0, r.left() + r.width() * self._reveal + 4, self.height()))
        for _n, key, pts in self.series:
            col = self.colour(key)
            path = QPainterPath()
            for i, (t, v) in enumerate(pts):
                pt = self._xy(r, t, v)
                path.moveTo(pt) if i == 0 else path.lineTo(pt)
            p.setPen(QPen(col, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
            end = self._xy(r, *pts[-1])
            glow(p, end, 9, col, 0.12)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawEllipse(end, 2.8, 2.8)
        p.restore()
        if self.hover_text:
            ts = self._hover_ts
            x = self._xy(r, ts, 0).x()
            p.setPen(QPen(QColor(theme.OUTLINE_HOVER), 1))
            p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
            for _n, key, pts in self.series:
                near = min(pts, key=lambda tv: abs(tv[0] - ts))
                p.setPen(QPen(QColor(theme.BG), 1.5))
                p.setBrush(self.colour(key))
                p.drawEllipse(self._xy(r, *near), 3.4, 3.4)

    _hover_ts = 0.0

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if not self.series:
            return
        r = self.plot()
        _y, _u, t0, t1 = self.axis()
        frac = max(0.0, min(1.0, (e.position().x() - r.left()) / max(1.0, r.width())))
        want = t0 + frac * (t1 - t0)
        all_ts = sorted({t for _, _, pts in self.series for t, _ in pts})
        self._hover_ts = ts = min(all_ts, key=lambda t: abs(t - want))
        bits = []
        for name, _c, pts in self.series:
            t, v = min(pts, key=lambda tv: abs(tv[0] - ts))
            bits.append(tr("{name} {value:.1f}%", name=name.split()[0], value=float(v)))
        self.hover_text = f"{_day(ts)}   " + "   ".join(bits)
        self.update()


class BarChart(_Chart):
    """Equal-width bars. bars = (ts, value, inner value or None, opacity, tip text)."""

    def __init__(self, title: str, unit: str = " h") -> None:
        super().__init__(title)
        self.unit = unit
        self.bars: list[tuple[float, float, float | None, float, str]] = []
        self.baseline: float | None = None
        self._hover = -1

    def set_bars(self, bars, baseline: float | None = None, legend=None) -> None:
        self.bars, self.baseline = bars, baseline
        self.legend = legend or []
        self._changed((tuple(bars), baseline))

    def has_data(self) -> bool:
        return bool(self.bars)

    def axis(self):
        top = max(b[1] for b in self.bars)
        if self.baseline:
            top = max(top, self.baseline)
        ymax = float(max(2, int(top * 1.15 / 2 + 1) * 2))
        return ymax, self.unit, self.bars[0][0], self.bars[-1][0]

    def _slot(self, r: QRectF) -> float:
        return r.width() / len(self.bars)

    def draw_data(self, p: QPainter, r: QRectF) -> None:
        ymax = self.axis()[0]
        slot = self._slot(r)
        bw = max(2.0, min(22.0, slot * 0.6))
        ink = QColor(theme.TEXT)
        for i, (_t, v, inner, op, _tip) in enumerate(self.bars):
            x = r.left() + slot * (i + 0.5) - bw / 2
            for value, alpha in ((v, op * (0.28 if inner is not None else 1.0)), (inner, 1.0)):
                if value is None:
                    continue
                h = r.height() * value / ymax * self._reveal
                col = QColor(ink)
                col.setAlphaF(min(1.0, alpha * (1.0 if i != self._hover else 1.0)))
                if i == self._hover:
                    col = mix(col, QColor(theme.TEXT), 0.35)
                    col.setAlphaF(max(0.5, alpha))
                path = QPainterPath()
                path.addRoundedRect(QRectF(x, r.bottom() - h, bw, h), min(2.0, bw / 2), min(2.0, bw / 2))
                p.fillPath(path, col)
        if self.baseline:
            y = r.bottom() - r.height() * self.baseline / ymax
            p.setPen(QPen(QColor(theme.OUTLINE_HOVER), 1, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
            p.setFont(theme.ui_font(10))
            p.setPen(QColor(theme.MUTED))
            p.drawText(QRectF(r.right() - 120, y - 15, 120, 13), Qt.AlignmentFlag.AlignRight,
                       tr("At the start {h:g} h", h=float(self.baseline)))

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if not self.bars:
            return
        r = self.plot()
        i = int((e.position().x() - r.left()) // self._slot(r))
        i = i if 0 <= i < len(self.bars) else -1
        if i != self._hover:
            self._hover = i
            self.hover_text = self.bars[i][4] if i >= 0 else ""
            self.update()

    def leaveEvent(self, e) -> None:  # noqa: N802
        self._hover = -1
        super().leaveEvent(e)


# ---------------------------------------------------------------------------------------------- the page
class HistoryPage(QWidget):
    issues_open = Signal(int)  # how many known issues the connected controller has open: the page menu shows it

    def __init__(self, hub: ControllerHub, store_path: Path | None = None) -> None:
        super().__init__()
        self.hub = hub
        self._path = store_path
        self.period = "30d"
        self.summary: Summary | None = None
        self._cid: str | None = None
        self._token = 0
        self._busy = False
        self._dirty = False
        self._last_refresh = 0.0
        self._sig_findings: object = None
        self._note_until = 0.0

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 10, 0, 0)  # air above the chips / headings (#14/#30)
        outer.setSpacing(8)
        # the range chips belong to the charts: they sit in the right column's header (range_row), above the first
        # chart, with room below. On the empty page ("Nothing in this period") they stand centred above the message.
        self.switch = PeriodSwitch(self.period)
        self.switch.set_centred(False)
        self.switch.changed.connect(self._on_period)
        self.range_row = QHBoxLayout()
        self.range_row.setContentsMargins(0, 0, 0, 0)
        self.empty_range = QHBoxLayout()
        self.empty_range.setContentsMargins(0, 0, 0, 0)
        self._switch_on_empty = False

        # the header: the conclusion, above the scrolling page. Export sits at the right end of the chips' row, on the
        # same line as 7 days / 30 days / All time (owner, 2026-12-14); both are hidden on the empty page.
        self.conclusion = _Conclusion()
        self.export_btn = Pill(tr("Export report…"))
        self.export_btn.setEnabled(False)
        sp = self.export_btn.sizePolicy()
        sp.setRetainSizeWhenHidden(True)
        self.export_btn.setSizePolicy(sp)
        self.export_btn.setObjectName("secondary")
        self.export_btn.set_pill_height(40, min_width=96)  # a short row shrinks it (label fitted), never overlaps
        self.export_btn.clicked.connect(self.export)
        self.head = QWidget()
        head_row = QHBoxLayout(self.head)
        head_row.setContentsMargins(MARGIN, 0, MARGIN, 0)
        self.head_inner = QWidget()
        self.head_inner.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        hi = QHBoxLayout(self.head_inner)
        hi.setContentsMargins(0, 0, 0, 0)
        hi.setSpacing(16)
        hi.addWidget(self.conclusion, 1, Qt.AlignmentFlag.AlignVCenter)
        head_row.addWidget(self.head_inner)  # (its margins follow the page's content box: _fit_head)
        self.head.setVisible(False)
        outer.addWidget(self.head)
        self._items: list = []

        self.stack = QStackedWidget()
        outer.addWidget(self.stack, 1)

        empty = QWidget()
        el = QVBoxLayout(empty)
        el.setSpacing(14)
        el.addStretch(2)
        el.addLayout(self.empty_range)
        # one calm message and one thing to do; no controls that have nothing to act on (UX audit P3-9)
        self.empty_title = label(tr("No history yet"), "instruction")
        self.empty_sub = prose("", "muted", 460, Qt.AlignmentFlag.AlignHCenter)
        self.empty_sub.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self.empty_sub.setFixedWidth(460)  # centred block: a fixed measure, or the wrap is computed too narrow
        self.empty_open = Pill(tr("Open Settings"))
        self.empty_open.setObjectName("secondary")
        self.empty_open.setToolTip(tr("Settings ▸ Track in the background"))
        self.empty_open.clicked.connect(self._open_settings)
        el.addWidget(self.empty_title)
        el.addWidget(self.empty_sub, 0, Qt.AlignmentFlag.AlignHCenter)
        el.addSpacing(6)
        el.addWidget(self.empty_open, 0, Qt.AlignmentFlag.AlignHCenter)
        # a controller can have known issues before History has a minute for it (a test found something): they are
        # not hidden behind "No history yet"
        self.empty_issues = KnownIssues()
        self.empty_issues.setFixedWidth(460)
        self.empty_issues.fit(460)
        self.empty_issues.setVisible(False)
        el.addSpacing(18)
        el.addWidget(self.empty_issues, 0, Qt.AlignmentFlag.AlignHCenter)
        el.addStretch(3)
        self._set_empty(False)
        self.stack.addWidget(empty)

        scroll = QScrollArea()
        scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # not a stop for Tab / the D-pad
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        # a centred page, at most PAGE_MAX wide, two even columns with the same gap either side (UX explore #13)
        page_row = QHBoxLayout(body)
        page_row.setContentsMargins(MARGIN, 4, MARGIN, 0)
        page_row.addStretch(1)
        self.inner = QWidget()
        self.inner.setMaximumWidth(PAGE_MAX)
        self.inner.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        page_row.addWidget(self.inner, 100)
        page_row.addStretch(1)
        flow = QVBoxLayout(self.inner)
        flow.setContentsMargins(0, 0, 0, 0)
        flow.setSpacing(8)
        cols = QHBoxLayout()
        cols.setContentsMargins(0, 0, 0, 0)
        cols.setSpacing(COL_GAP)
        self.left = QVBoxLayout()
        self.left.setSpacing(2)
        self.left.addWidget(_Head(tr("Findings")))
        self.left.addSpacing(6)
        self.findings_box = QVBoxLayout()
        self.findings_box.setSpacing(2)
        self.left.addLayout(self.findings_box)
        self.left.addSpacing(22)
        self.issues = KnownIssues()  # the lasting record: what went wrong with this controller, and since when
        self.left.addWidget(self.issues)
        self.left.addStretch(1)
        right = QVBoxLayout()
        right.setSpacing(14)
        self.range_row.addWidget(self.switch)
        self.range_row.addStretch(1)
        self.range_row.addWidget(self.export_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        right.addLayout(self.range_row)
        right.addSpacing(6)  # room between the chips and the first chart (14 + 6)
        self.drift = TrendChart(tr("Stick drift"))
        self.runs = BarChart(tr("Battery per charge"))
        self.usage = BarChart(tr("Time connected"))
        for c in (self.drift, self.runs, self.usage):
            right.addWidget(c, 1)
        right.addStretch(0)
        cols.addLayout(self.left, 1)
        cols.addLayout(right, 1)
        flow.addLayout(cols)
        scroll.setWidget(body)
        self.stack.addWidget(scroll)
        self.content = scroll
        self._body = body

        self.actions = actions_bar()  # nothing in the corner: Export sits at the end of the chips' row
        self.hint = hint("")
        self.hint.setText(self._default_hint())

        self._sig = _Signals()
        self._sig.done.connect(self._on_done)
        self._sig.failed.connect(self._on_failed)
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._seen_print: tuple = ()
        self._issue_cid: str | None = None
        self._badge_sig = _Signals()
        self._badge_sig.done.connect(self._on_badge)
        self._badge_sig.failed.connect(lambda _t, _m: setattr(self, "_badge_busy", False))
        self._badge_busy = False
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        # the open-issue count is read even while History is hidden (it is one COUNT over a tiny table)
        self._badge_timer = QTimer(self)
        self._badge_timer.timeout.connect(self.refresh_badge)
        self._badge_timer.start(BADGE_MS)
        QTimer.singleShot(1500, self.refresh_badge)
        hub.disconnected.connect(lambda *_: self._update_conclusion())  # "not connected": no verdict either way
        hub.connected.connect(lambda _i: self.refresh(force=True) if self.isVisible() else None)
        hub.connected.connect(lambda _i: QTimer.singleShot(800, self.refresh_badge))

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self._fit_findings()
        QTimer.singleShot(0, self._refit_head)  # the scroll area has its new width by then

    def _fit_findings(self) -> None:
        """The findings column is half of the centred page (two even columns)."""
        vw = self.content.viewport().width() or self.width()
        inner_w = min(PAGE_MAX, vw - 2 * MARGIN)
        self._fit_head(min(PAGE_MAX, (self.width() or vw) - 2 * MARGIN))
        left_w = (inner_w - COL_GAP) // 2
        for i in range(self.findings_box.count()):
            w = self.findings_box.itemAt(i).widget()
            if isinstance(w, _Finding):
                w.fit(left_w)
        self.issues.fit(left_w)

    def _refit_head(self) -> None:
        self._fit_head(min(PAGE_MAX, self.width() - 2 * MARGIN))

    def _fit_head(self, inner_w: int) -> None:
        """The header lines up with the page under it: the scroll bar's width comes off its right side. The conclusion
        takes the header's full width (a wrapping label needs its real width)."""
        left, right = MARGIN, MARGIN
        if self.stack.currentIndex() == 1 and self.inner.width() > 100:  # the page's own content box, exactly
            left = max(0, self.inner.mapTo(self, QPoint(0, 0)).x())
            right = max(0, self.width() - left - self.inner.width())
            inner_w = self.inner.width()
        self.head.layout().setContentsMargins(left, 0, right, 0)
        self.conclusion.fit(min(inner_w, self.width() - left - right))

    # ------------------------------------------------------------------------------------- visibility
    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        self._timer.start(REFRESH_MS)
        if time.monotonic() - self._last_refresh > STALE_S:
            self.refresh()

    def hideEvent(self, e) -> None:  # noqa: N802
        self._timer.stop()  # nothing runs while the page is hidden
        super().hideEvent(e)

    def _tick(self) -> None:
        if self.isVisible() and self._fingerprint() != self._seen_print:
            self.refresh()  # nothing new written since the last read: skip the whole analysis

    def _fingerprint(self) -> tuple:
        """Cheap 'has anything been written?': the database and its WAL file's size and modification time."""
        out = []
        base = self._store_path()
        for p in (base, base.with_name(base.name + "-wal")):
            try:
                st = p.stat()
                out.append((st.st_size, st.st_mtime_ns))
            except OSError:
                out.append(None)
        return tuple(out)

    # ------------------------------------------------------------------------------------- loading
    def _store_path(self) -> Path:
        if self._path is not None:
            return self._path
        store = getattr(self.hub, "_store", None)
        return store.path if store is not None else data_dir() / "history.sqlite"

    def _preferred_id(self) -> str | None:
        info = getattr(self.hub, "info", None)
        return info.mac if info is not None else self._cid

    def refresh(self, force: bool = False) -> None:
        if self._busy:
            self._dirty = True
            return
        self._busy, self._dirty = True, False
        self._seen_print = self._fingerprint()
        self._token += 1
        self._last_refresh = time.monotonic()
        path, pref, period = self._store_path(), self._preferred_id(), self.period
        self._pool.start(_Job(self._token, lambda: self._compute_all(path, pref, period), self._sig))

    @classmethod
    def _compute_all(cls, path: Path, pref: str | None, period: str) -> tuple[Summary | None, bool, tuple]:
        """What the page shows, plus the known issues. Issues are the CONNECTED controller's (a new controller never
        shows another's); with nothing connected, the controller whose History is on screen."""
        s, anything = cls._compute(path, pref, period)
        cid = pref or (s.controller_id if s is not None else None)
        return s, anything, (cid, cls._read_issues(path, cid))

    @staticmethod
    def _read_issues(path: Path, cid: str | None) -> list:
        if not cid or not path.exists():
            return []
        store = HistoryStore(path)
        try:
            return issues.known(store, cid)
        finally:
            store.close()

    @staticmethod
    def _compute(path: Path, pref: str | None, period: str) -> tuple[Summary | None, bool]:
        """(summary, anything_recorded_at_all): an empty week with older data still shows the period pills."""
        if not path.exists():
            return None, False
        store = HistoryStore(path)
        try:
            known = [c["id"] for c in analysis.controllers(store)]
            order = ([pref] if pref else []) + [c for c in known if c != pref]
            first: Summary | None = None
            for cid in order[:3]:
                s = analysis.analyse(store, cid, period)
                first = first or s
                if not s.empty:
                    return s, True
            anything = period != "all" and any(not analysis.analyse(store, c, "all").empty for c in order[:3])
            return first, anything
        finally:
            store.close()

    def _on_done(self, token: int, result) -> None:
        self._busy = False
        if token == self._token:
            self._apply(*result)
        if self._dirty:
            self.refresh()

    def _on_failed(self, token: int, message: str) -> None:
        self._busy = False
        self._flash(tr("History couldn't be read."))
        if self._dirty:
            self.refresh()

    def refresh_badge(self) -> None:
        """Re-read how many issues the connected controller has open, off the UI thread, and say so (issues_open)."""
        if self._badge_busy:
            return
        path, cid = self._store_path(), self._preferred_id()
        if not cid or not path.exists():
            return
        self._badge_busy = True

        def work() -> int:
            store = HistoryStore(path)
            try:
                return issues.open_count(store, cid)
            finally:
                store.close()

        self._pool.start(_Job(0, work, self._badge_sig))

    def _on_badge(self, _token: int, n: int) -> None:
        self._badge_busy = False
        self.issues_open.emit(int(n))

    def _on_period(self, key: str) -> None:
        self.period = key
        self.refresh(force=True)

    # ------------------------------------------------------------------------------------- showing
    def _set_empty(self, other_periods: bool) -> None:
        """The empty page: say what is missing and what to do (UX audit P3-9)."""
        if other_periods:
            self.empty_title.setText(tr("Nothing in this period"))
            set_prose(self.empty_sub,
                      tr("Nothing was recorded in this time.\n\nTry All time to see everything so far."))
            self.empty_open.setVisible(False)
        else:
            self.empty_title.setText(tr("No history yet"))
            set_prose(self.empty_sub, tr("Nothing has been recorded yet.\n\nTurn on Track in the background in "
                                         "Settings, or keep the app open while you play. This page fills in by "
                                         "itself."))
            self.empty_open.setVisible(True)
        self.empty_sub.setMinimumHeight(0)  # a fixed measure needs its own height
        self.empty_sub.setMaximumHeight(16777215)
        self.empty_sub.setFixedHeight(self.empty_sub.heightForWidth(460))

    def _open_settings(self) -> None:
        go = getattr(self.window(), "go", None)
        if callable(go):
            go("Settings")

    def _apply(self, s: Summary | None, anything: bool = False, known: tuple | None = None) -> None:
        self.summary = s
        if known is not None:
            self._issue_cid, items = known
            self._items = items
            self.issues.set_issues(items)
            self.empty_issues.set_issues(items)
            self.issues_open.emit(sum(1 for i in items if i.active))
        else:
            items = []
        empty = s is None or s.empty
        # period pills and Export only when they can do something (UX audit P3-9)
        self._seat_switch(empty)
        self.switch.setVisible(not empty or anything)
        self.export_btn.setVisible(not empty)
        self.empty_issues.setVisible(empty and bool(items))
        self._update_conclusion()
        if empty:
            self._set_empty(anything)
            self.stack.setCurrentIndex(0)
            self.export_btn.setEnabled(False)
            self._update_hint()
            return
        self._cid = s.controller_id
        first_time = self.stack.currentIndex() == 0
        self.stack.setCurrentIndex(1)
        self.export_btn.setEnabled(True)
        self._show_findings(s)
        self._show_charts(s)
        self._update_hint()
        if first_time:
            fade_in(self.content, theme.DURATION)

    def _update_conclusion(self) -> None:
        """The line at the top: what everything adds up to (history_conclusion.conclude), or none. The header row,
        with Export, shows while either has something to do."""
        info = getattr(self.hub, "info", None)
        connected = getattr(self.hub, "ds", None) is not None
        c = history_conclusion.conclude(self.summary, self._items, connected=connected,
                                        cid=info.mac if info is not None else None)
        self.conclusion.set(c)
        empty = self.summary is None or self.summary.empty
        self.head.setVisible(not empty or c is not None)
        self._fit_head(min(PAGE_MAX, self.width() - 2 * MARGIN))
        QTimer.singleShot(0, self._refit_head)

    def _seat_switch(self, empty: bool) -> None:
        """The chips live in the charts' header; on the empty page they are centred above the message instead."""
        if empty == self._switch_on_empty:
            return
        self._switch_on_empty = empty
        (self.range_row if not empty else self.empty_range).removeWidget(self.switch)
        if empty:
            self.empty_range.addWidget(self.switch)
        else:
            self.range_row.insertWidget(0, self.switch)  # the chips first, Export stays at the row's right end
        self.switch.set_centred(empty)

    @staticmethod
    def _clear(layout: QVBoxLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()

    def _show_findings(self, s: Summary) -> None:
        """Problems first (worst on top, each with one quiet detail line); everything that's fine collapses into a
        single line at the end, so the eye lands on what needs attention. Events don't get their own list: the
        finding says what happened and when it last did (the exported report keeps every event)."""
        sig = tuple((f.level, f.text, f.detail) for f in s.findings) + tuple((e.kind, e.ts) for e in s.events[:3])
        if sig == self._sig_findings:
            return
        self._sig_findings = sig
        self._clear(self.findings_box)
        latest: dict[str, str] = {}
        for e in s.events:  # newest first
            latest.setdefault(e.kind, _when(e.ts))
        def shown(f) -> str:  # how loudly this one reads (issue_advice): the same rule as Known issues and the summary
            if f.level not in ("bad", "watch"):
                return f.level
            return issue_advice.display_level(f.key, f.level, source="tracking")

        problems = sorted((f for f in s.findings if f.level in ("bad", "watch")), key=lambda f: -ORDER[shown(f)])
        for f in [f for f in s.findings if f.level == "info"] + problems:
            detail = _absolute_times(f.detail, s.until)
            if f.key in latest:
                detail = f"{detail} {tr('Last: {when}.', when=latest[f.key])}".strip()
            self.findings_box.addWidget(_Finding(shown(f), _absolute_times(f.text, s.until), detail))
        fine = [_absolute_times(f.text, s.until) for f in s.findings if f.level == "good"]
        if fine:
            if problems:
                self.findings_box.addSpacing(12)
            self.findings_box.addWidget(_Finding("good", "  ·  ".join(fine), "", quiet=bool(problems)))
        self._fit_findings()

    def _show_charts(self, s: Summary) -> None:
        self.drift.set_series([(st.name.split()[0], "text" if st.side == "left" else "grey",
                                [(p.ts, p.offset) for p in st.points]) for st in s.sticks],
                              {st.name.split()[0]: st.current for st in s.sticks})
        # battery: one bar per run, rougher runs fainter
        b = s.battery
        bars = [(r.ts, r.hours, None, 1.0 if r.confidence in ("high", "measured") or r.complete else 0.65
                 if r.confidence == "medium" else 0.4,
                 tr("{day}   {hours:g} h · {steps} steps", day=_day(r.ts), hours=float(r.hours), steps=r.steps))
                for r in b.runs]
        lasts = b.recent_h or b.hours
        self.runs.set_bars(bars, b.baseline_h, [(tr("Lasts about {h:g} h", h=float(lasts)), "text")]
                          if bars and lasts else [])
        self.runs.empty_text = tr("Needs a few runs over Bluetooth")
        # use: fill the days without play, so gaps look like gaps
        step = timedelta(days=7 if s.bucket == "week" else 1)
        by_ts = {datetime.fromtimestamp(u.ts).date(): u for u in s.usage}
        use = []
        if by_ts:
            d, end = min(by_ts), max(by_ts)
            while d <= end:
                u = by_ts.get(d)
                ts = datetime(d.year, d.month, d.day).timestamp()
                conn, hand = (u.connected_h, u.hand_h) if u else (0.0, 0.0)
                use.append((ts, conn, hand, 1.0, tr("{day}   {conn:.1f} h · {hand:.1f} h in hand",
                                                    day=_day(ts), conn=float(conn), hand=float(hand))))
                d += step
        self.usage.set_bars(use, None, [(tr("In hand"), "text"), (tr("Connected"), "soft")] if use else [])
        self.usage.empty_text = tr("No use recorded yet")

    # ------------------------------------------------------------------------------------- hint + export
    def _default_hint(self) -> str:
        s = self.summary
        if s is None or s.empty:
            return ""  # the page itself already says what to do
        who = trn("Controller …{id} · {h:.0f} h over {n} day",
                  "Controller …{id} · {h:.0f} h over {n} days", s.days,
                  id=s.controller_id[-8:], h=float(s.connected_h))
        return who + "\n" + tr("Trends need about two weeks of data.")

    def _update_hint(self) -> None:
        if time.monotonic() >= self._note_until:
            self.hint.setText(self._default_hint())

    def _flash(self, text: str, seconds: float = 8.0) -> None:
        self.hint.setText(text)  # kept as a record (tests, tools); the person sees it in the soft pill
        self._note_until = time.monotonic() + seconds
        QTimer.singleShot(int(seconds * 1000) + 50, self._update_hint)
        win = self.window()
        if hasattr(win, "toast"):
            win.toast(text.replace("\n", " "), min(seconds, 6.0))

    def export(self) -> None:
        s = self.summary
        if s is None or s.empty:
            return
        base = Path.home() / "Documents"
        folder = base if base.is_dir() else Path.home()
        start = str(folder / (report.default_name(s.controller_id) + ".html"))
        chosen, _ = QFileDialog.getSaveFileName(self, tr("Export report"), start, tr("HTML report (*.html)"))
        if not chosen:
            return
        target = Path(chosen)
        if target.suffix.lower() != ".html":
            target = target.with_suffix(".html")
        path, cid, period = self._store_path(), s.controller_id, s.period
        self.export_btn.setEnabled(False)
        self._flash(tr("Saving the report…"), 60)

        def work():
            store = HistoryStore(path)
            try:
                return report.write_report(store, cid, target, period)
            finally:
                store.close()

        sig = _Signals()
        sig.done.connect(lambda _t, files: self._exported(files, sig))
        sig.failed.connect(lambda _t, msg: self._export_failed(msg, sig))
        self._export_sig = sig
        self._pool.start(_Job(0, work, sig))

    def _exported(self, files, _sig) -> None:
        self.export_btn.setEnabled(True)
        self._flash(tr("Saved {name}\nand a CSV of the per-minute data next to it.", name=files[0].name))
        self.last_export = list(files)

    def _export_failed(self, message: str, _sig) -> None:
        self.export_btn.setEnabled(True)
        self._flash(tr("Couldn't save the report. Check the folder is writable."))

    last_export: list[Path] = []
