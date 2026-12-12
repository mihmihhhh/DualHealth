"""History: what the recorder learned over days and weeks. Verdicts in plain words, three calm charts, the odd events.

Reads the SQLite history (written by the app window and the background tracker). Nothing is computed while the page
is hidden; while visible it refreshes at most every 30 s, and the queries run on a worker thread, so the UI never waits.
"""

from __future__ import annotations

import os
import time
from datetime import datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QObject, QPointF, QRectF, QRunnable, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ...health import analysis, report
from ...health.analysis import ORDER, Summary
from ...storage.history import HistoryStore
from ...storage.paths import data_dir
from .. import theme
from ..design import Pill, eased, fade_in, glow, mix, run
from ..hub import ControllerHub
from .common import VerdictDot, VerdictRow, actions_bar, hint, label

REFRESH_MS = 30_000
STALE_S = 10.0  # showing the page again within this time reuses what is on screen
PERIOD_ITEMS = (("7d", "7 days"), ("30d", "30 days"), ("all", "All time"))


def _day(ts: float) -> str:
    d = datetime.fromtimestamp(ts)
    return f"{d.day} {d:%b}"  # no %-d: not supported on Windows


def _axis_day(ts: float, span_s: float) -> str:
    """Axis end labels: '13 Nov', or 'Dec 2025' once the chart spans most of a year."""
    d = datetime.fromtimestamp(ts)
    return f"{d:%b} {d.year}" if span_s > 250 * 86400 else f"{d.day} {d:%b}"


def _motion_off() -> bool:
    return os.environ.get("DSH_REDUCED_MOTION") == "1"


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
_Dot, _Row = VerdictDot, VerdictRow  # shared with the Overview's internal check (common.py)


class PeriodSwitch(QWidget):
    """7 days / 30 days / All time: the chosen one is the solid pill."""

    changed = Signal(str)

    def __init__(self, current: str = "30d") -> None:
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.pills: dict[str, Pill] = {}
        for key, text in PERIOD_ITEMS:
            pill = Pill(text)
            pill.setFont(theme.ui_font(12, QFont.Weight.Medium))
            pill.setFixedHeight(30)
            pill.clicked.connect(lambda _=False, k=key: self.select(k))
            self.pills[key] = pill
            lay.addWidget(pill)
        lay.addStretch(1)
        self.current = current
        self._paint()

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
        self.title = title
        self.legend: list[tuple[str, str]] = []  # (text, colour key: "text" | "accent" | hex)
        self.empty_text = "Not enough data yet"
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
        return QRectF(self.PAD_L, self.PAD_T, self.width() - self.PAD_L - self.PAD_R,
                      self.height() - self.PAD_T - self.PAD_B)

    @staticmethod
    def colour(key: str) -> QColor:
        return QColor(theme.TEXT if key == "text" else theme.ACCENT if key == "accent" else key)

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
            p.drawText(QRectF(0, y - 8, self.PAD_L - 6, 16),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{ymax * k / 2:g}{unit}")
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

    def __init__(self, title: str = "Stick drift") -> None:
        super().__init__(title)
        self.series: list[tuple[str, str, list[tuple[float, float]]]] = []
        self.now: dict[str, float | None] = {}
        self.empty_text = "Needs a few days of rest data"
        self.setToolTip("How far each stick rests from centre (median per day).\n"
                        "Under the dashed 5% line, most games ignore it.")

    def set_series(self, series: list[tuple[str, str, list[tuple[float, float]]]],
                   now: dict[str, float | None] | None = None) -> None:
        """now = the figure the verdict uses (median of the last week), shown in the legend."""
        self.series = [s for s in series if len(s[2]) >= 2]
        self.now = now or {}
        self.legend = [(f"{n} {(self.now.get(n) if self.now.get(n) is not None else pts[-1][1]):.1f}%", c)
                       for n, c, pts in self.series]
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
            glow(p, end, 9, col, 0.4 if key != "text" else 0.12)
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
            bits.append(f"{name.split()[0]} {v:.1f}%")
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
        accent = QColor(theme.ACCENT)
        for i, (_t, v, inner, op, _tip) in enumerate(self.bars):
            x = r.left() + slot * (i + 0.5) - bw / 2
            for value, alpha in ((v, op * (0.28 if inner is not None else 1.0)), (inner, 1.0)):
                if value is None:
                    continue
                h = r.height() * value / ymax * self._reveal
                col = QColor(accent)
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
                       f"at the start {self.baseline:g} h")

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
        outer.setContentsMargins(0, 6, 0, 0)
        outer.setSpacing(10)
        self.switch = PeriodSwitch(self.period)
        self.switch.changed.connect(self._on_period)
        outer.addWidget(self.switch)

        self.stack = QStackedWidget()
        outer.addWidget(self.stack, 1)

        empty = QWidget()
        el = QVBoxLayout(empty)
        el.addStretch(2)
        self.empty_title = label("No history yet", "instruction")
        self.empty_sub = label("Turn on background tracking in Settings, or keep the app open while you play.",
                               "faint")
        el.addWidget(self.empty_title)
        el.addWidget(self.empty_sub)
        el.addStretch(3)
        self.stack.addWidget(empty)

        scroll = QScrollArea()
        scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # not a stop for Tab / the D-pad
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        cols = QHBoxLayout(body)
        cols.setContentsMargins(0, 4, 14, 8)
        cols.setSpacing(56)
        self.left = QVBoxLayout()
        self.left.setSpacing(2)
        self.findings_box = QVBoxLayout()
        self.findings_box.setSpacing(2)
        self.left.addLayout(self.findings_box)
        self.left.addStretch(1)
        right = QVBoxLayout()
        right.setSpacing(14)
        self.drift = TrendChart("Stick drift")
        self.runs = BarChart("Battery per charge")
        self.usage = BarChart("Time connected")
        for c in (self.drift, self.runs, self.usage):
            right.addWidget(c, 1)
        right.addStretch(0)
        cols.addLayout(self.left, 5)
        cols.addLayout(right, 6)
        scroll.setWidget(body)
        self.stack.addWidget(scroll)
        self.content = scroll

        self.export_btn = Pill("Export report…")
        self.export_btn.setEnabled(False)
        self.export_btn.clicked.connect(self.export)
        self.actions = actions_bar(self.export_btn)
        self.hint = hint("")
        self.hint.setText(self._default_hint())

        self._sig = _Signals()
        self._sig.done.connect(self._on_done)
        self._sig.failed.connect(self._on_failed)
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._seen_print: tuple = ()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        hub.connected.connect(lambda _i: self.refresh(force=True) if self.isVisible() else None)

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
        self._pool.start(_Job(self._token, lambda: self._compute(path, pref, period), self._sig))

    @staticmethod
    def _compute(path: Path, pref: str | None, period: str) -> Summary | None:
        if not path.exists():
            return None
        store = HistoryStore(path)
        try:
            known = [c["id"] for c in analysis.controllers(store)]
            order = ([pref] if pref else []) + [c for c in known if c != pref]
            first: Summary | None = None
            for cid in order[:3]:
                s = analysis.analyse(store, cid, period)
                first = first or s
                if not s.empty:
                    return s
            return first
        finally:
            store.close()

    def _on_done(self, token: int, result) -> None:
        self._busy = False
        if token == self._token:
            self._apply(result)
        if self._dirty:
            self.refresh()

    def _on_failed(self, token: int, message: str) -> None:
        self._busy = False
        self._flash("History couldn't be read.")
        if self._dirty:
            self.refresh()

    def _on_period(self, key: str) -> None:
        self.period = key
        self.refresh(force=True)

    # ------------------------------------------------------------------------------------- showing
    def _apply(self, s: Summary | None) -> None:
        self.summary = s
        self.switch.setVisible(not (s is None or s.empty and not s.minutes and self.period == "all"))
        if s is None or s.empty:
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
            latest.setdefault(e.kind, e.when)
        problems = sorted((f for f in s.findings if f.level in ("bad", "watch")), key=lambda f: -ORDER[f.level])
        for f in [f for f in s.findings if f.level == "info"] + problems:
            detail = f.detail
            if f.key in latest:
                detail = f"{detail} Last: {latest[f.key]}.".strip()
            self.findings_box.addWidget(_Row(f.level, f.text, detail))
        fine = [f.text for f in s.findings if f.level == "good"]
        if fine:
            if problems:
                self.findings_box.addSpacing(10)
            self.findings_box.addWidget(_Row("good", "  ·  ".join(fine), "", quiet=bool(problems)))

    def _show_charts(self, s: Summary) -> None:
        self.drift.set_series([(st.name.split()[0], "text" if st.side == "left" else "accent",
                                [(p.ts, p.offset) for p in st.points]) for st in s.sticks],
                              {st.name.split()[0]: st.current for st in s.sticks})
        # battery: one bar per run, rougher runs fainter
        b = s.battery
        bars = [(r.ts, r.hours, None, 1.0 if r.confidence in ("high", "measured") or r.complete else 0.65
                 if r.confidence == "medium" else 0.4,
                 f"{_day(r.ts)}   {r.hours:g} h · {r.steps} steps") for r in b.runs]
        lasts = b.recent_h or b.hours
        self.runs.set_bars(bars, b.baseline_h, [(f"lasts about {lasts:g} h", "accent")] if bars and lasts else [])
        self.runs.empty_text = "Needs a few runs over Bluetooth"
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
                use.append((ts, conn, hand, 1.0, f"{_day(ts)}   {conn:.1f} h · {hand:.1f} h in hand"))
                d += step
        self.usage.set_bars(use, None, [("In hand", "accent"), ("Connected", "#552F7BFF")] if use else [])
        self.usage.empty_text = "No use recorded yet"

    # ------------------------------------------------------------------------------------- hint + export
    def _default_hint(self) -> str:
        s = self.summary
        if s is None or s.empty:
            return "Tracking fills this in as you play."
        who = "Controller …" + s.controller_id[-8:]
        return f"{who} · {s.connected_h:.0f} h over {s.days} days\nTrends need about two weeks of data."

    def _update_hint(self) -> None:
        if time.monotonic() >= self._note_until:
            self.hint.setText(self._default_hint())

    def _flash(self, text: str, seconds: float = 8.0) -> None:
        self.hint.setText(text)
        self._note_until = time.monotonic() + seconds
        QTimer.singleShot(int(seconds * 1000) + 50, self._update_hint)

    def export(self) -> None:
        s = self.summary
        if s is None or s.empty:
            return
        base = Path.home() / "Documents"
        folder = base if base.is_dir() else Path.home()
        start = str(folder / (report.default_name(s.controller_id) + ".html"))
        chosen, _ = QFileDialog.getSaveFileName(self, "Export report", start, "HTML report (*.html)")
        if not chosen:
            return
        target = Path(chosen)
        if target.suffix.lower() != ".html":
            target = target.with_suffix(".html")
        path, cid, period = self._store_path(), s.controller_id, s.period
        self.export_btn.setEnabled(False)
        self._flash("Saving the report…", 60)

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
        self._flash(f"Saved {files[0].name}\nand a CSV of the per-minute data next to it.")
        self.last_export = list(files)

    def _export_failed(self, message: str, _sig) -> None:
        self.export_btn.setEnabled(True)
        self._flash("Couldn't save the report. Check the folder is writable.")

    last_export: list[Path] = []
