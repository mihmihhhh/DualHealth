"""History analysis: turn the per-minute rows, events and battery runs into a plain-language summary.

Pure Python (no Qt). One pass over the minutes (streamed from SQLite, so a year of history stays cheap in memory),
then small calculations on per-day buckets. Honesty rules (PROJECT_NOTES §7.3, §25.5, §25.7):
- one reading never decides drift: levels use medians over many rest minutes, trends compare the first and the last
  week of the period and need about two weeks of data
- thin data says "not enough data yet" instead of a verdict
- phantom inputs only count when the recorder saw the controller lying still before and after the input
"""

from __future__ import annotations

import json
import math
import statistics
import time
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta

from .. import i18n
from ..i18n import mark, tr, trn
from ..storage.history import HistoryStore
from . import battery

PERIODS = {"7d": 7, "30d": 30, "all": None}
# shown through tr(PERIOD_LABELS[key]) where displayed (the exported report keeps the English words)
PERIOD_LABELS = {"7d": mark("Last 7 days"), "30d": mark("Last 30 days"), "all": mark("All time")}

# --- thresholds (same bands as diagnostics/sticks.py, §25.5; % of full deflection) -----------------------------------
REST_OK = 5.0
REST_BAD = 8.0
RISE_PCT = 1.5  # last week vs first week: at least this much further off centre …
RISE_SLOPE = 0.02  # … and a clearly positive Theil–Sen slope (% per week; a year-long +4 % is 0.08)
CREEP_PCT = 3.0  # a rise that ends below this is still tiny (game deadzones hide it)
IQR_WATCH, IQR_BAD = 2.0, 4.0  # raw counts of spread at rest (a healthy resting stick shows 0–1)
REACH_DROP_WATCH, REACH_DROP_BAD = 0.08, 0.15
MIN_REST_MINUTES = 20  # for any stick verdict
MIN_TREND_SPAN_DAYS = 14
MIN_WINDOW_MINUTES = 15  # rest minutes needed in both the first and the last week
THIN_MINUTES = 30
HAND_MOVING = 0.2  # a minute with this share of 0.2 s windows in motion counts as "in hand"
CHATTER_WATCH, CHATTER_BAD = 0.005, 0.02  # re-presses < 15 ms as a share of presses
DROP_WATCH, DROP_BAD = 0.1, 1.0  # % of reports lost
HEALTH_WATCH, HEALTH_BAD = 85.0, 70.0  # battery runtime vs the personal baseline (§18.4)
MIN_RUN_STEPS = 2  # runs shorter than two 10 % steps aren't drawn
BASELINE_STEPS = 3  # a run must cover this many 10 % steps (medium confidence, §18.2) to count for battery health
BASELINE_RUNS = 3  # the personal baseline is the median of the first runs measured (§18.4)
EVENT_LIST_MAX = 200
SPIKES_WATCH = 3  # fewer stick spikes than this in the period are normal

# the English names (ids for the exported report); button_name() translates them where they are shown
BUTTON_NAMES = {
    "cross": mark("Cross"), "circle": mark("Circle"), "square": mark("Square"), "triangle": mark("Triangle"),
    "dpad_up": mark("D-pad up"), "dpad_down": mark("D-pad down"), "dpad_left": mark("D-pad left"),
    "dpad_right": mark("D-pad right"),
    "l1": "L1", "r1": "R1", "l2": "L2", "r2": "R2", "l3": "L3", "r3": "R3", "create": "Create",
    "options": "Options", "ps": "PS", "touchpad": mark("Touchpad click"), "mute": mark("Mute"),
}
AXES = {"lx": mark("left stick X"), "ly": mark("left stick Y"), "rx": mark("right stick X"),
        "ry": mark("right stick Y")}
ORDER = {"good": 0, "info": 0, "watch": 1, "bad": 2}
CONFIDENCE_WORDS = {"none": mark("none"), "low": mark("low"), "medium": mark("medium"), "high": mark("high"),
                    "measured": mark("measured")}


def button_name(key: str) -> str:
    """The name of an input in the language shown (unknown keys: the key, title-cased)."""
    return tr(BUTTON_NAMES[key]) if key in BUTTON_NAMES else key.replace("_", " ").title()


def english_button_name(key: str) -> str:
    """The same name in English: a stable id (notices remember what they showed by it)."""
    return BUTTON_NAMES.get(key, key.replace("_", " ").title())


def stick_name(side: str) -> str:
    """'Left stick' / 'Right stick' in the language shown (anything else: '<Side> stick')."""
    key = side.strip().lower()  # "left", "Left" and "LEFT" are the same stick, however a caller spelled it
    if key == "left":
        return tr("Left stick")
    if key == "right":
        return tr("Right stick")
    # any other word: its own translation if the catalog has one (never an English .title() in another language)
    return tr("{side} stick", side=tr(side.strip().title()))


def short_id(cid: str) -> str:
    """Last three bytes of the MAC, no colons ('1A:2B:3C:4D:5E:6F' → '4D5E6F')."""
    tail = "".join(c for c in cid if c.isalnum())
    return tail[-6:] or "controller"


# ---------------------------------------------------------------------------------------------- result types
@dataclass
class Finding:
    """One line in the verdict list. level: good | watch | bad | info."""
    key: str
    level: str
    text: str
    detail: str = ""
    facts: dict = field(default_factory=dict)  # the numbers/names behind the text, so notices never parse prose


@dataclass
class TrendPoint:
    ts: float  # start of the bucket (local midnight / Monday)
    offset: float  # median distance from centre, % of full deflection
    iqr: float  # median spread at rest, raw counts
    n: int  # rest minutes in the bucket


@dataclass
class StickReport:
    side: str  # left | right
    name: str
    level: str = "info"
    headline: str = ""
    details: list[str] = field(default_factory=list)
    points: list[TrendPoint] = field(default_factory=list)
    reach: list[tuple[float, float]] = field(default_factory=list)  # (week start, 0..1)
    rest_minutes: int = 0
    rest_days: int = 0
    current: float | None = None  # % off centre, median of the last week with data
    baseline: float | None = None  # first week of the period
    slope_week: float | None = None  # % per week
    trend: str = "unknown"  # unknown | steady | worse | better
    spread: float | None = None  # median IQR, raw counts


@dataclass
class ButtonReport:
    key: str
    name: str
    presses: int
    chatter: int
    short: int
    level: str


@dataclass
class EventItem:
    ts: float
    kind: str  # phantom | stuck | spike
    text: str
    when: str


@dataclass
class UsagePoint:
    ts: float
    connected_h: float
    hand_h: float


@dataclass
class RunPoint:
    ts: float
    hours: float
    steps: int
    confidence: str
    reason: str
    complete: bool


@dataclass
class BatteryReport:
    level: str = "info"
    headline: str = ""
    runs: list[RunPoint] = field(default_factory=list)  # in the period, oldest first
    run_count: int = 0
    hours: float | None = None  # pooled estimate of one full charge
    confidence: str = "none"
    baseline_h: float | None = None
    recent_h: float | None = None
    health_pct: float | None = None


@dataclass
class Summary:
    controller_id: str
    short_id: str
    period: str
    since: float
    until: float
    first_ts: float | None = None
    last_ts: float | None = None
    minutes: int = 0
    days: int = 0
    connected_h: float = 0.0
    hand_h: float = 0.0
    reports: int = 0
    dropped: int = 0
    dropped_pct: float = 0.0
    transports: list[str] = field(default_factory=list)
    bucket: str = "day"  # charts use days, or weeks for long periods
    sticks: list[StickReport] = field(default_factory=list)
    buttons: list[ButtonReport] = field(default_factory=list)
    events: list[EventItem] = field(default_factory=list)  # newest first
    event_counts: dict[str, int] = field(default_factory=dict)
    usage: list[UsagePoint] = field(default_factory=list)
    battery: BatteryReport = field(default_factory=BatteryReport)
    findings: list[Finding] = field(default_factory=list)
    impacts: int = 0
    internal: dict | None = None  # the latest internal check in the period (§39)
    overall: str = "info"
    empty: bool = True
    thin: bool = True
    skipped_rows: int = 0

    def to_dict(self) -> dict:
        return asdict(self)


# ---------------------------------------------------------------------------------------------- loading
@dataclass(frozen=True)
class Row:
    ts: float
    dur_s: float  # how much time this row covers (≤ 60 s)
    session: int | None
    data: dict


def period_since(period: str, now: float) -> float:
    days = PERIODS.get(period)
    return 0.0 if days is None else now - days * 86400


def iter_minutes(store: HistoryStore, cid: str, since: float = 0.0, until: float | None = None,
                 skipped: list[int] | None = None) -> Iterator[Row]:
    """Per-minute rows, oldest first. Unreadable rows (corrupt JSON, wrong shape) are skipped, never fatal."""
    cur = store._db().execute(
        "SELECT m.ts, m.session_id, m.data, s.started FROM minutes m LEFT JOIN sessions s ON s.id = m.session_id "
        "WHERE m.controller_id=? AND m.ts>=? AND m.ts<? ORDER BY m.ts", (cid, since, until or 1e12))
    last: dict[int | None, float] = {}
    for ts, sid, raw, started in cur:
        try:
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError("not an object")
            ts = float(ts)
        except (TypeError, ValueError):
            if skipped is not None:
                skipped.append(1)
            continue
        prev = last.get(sid)
        if prev is None:
            prev = started if started and 0 < ts - started <= 60 else ts - 60
        last[sid] = ts
        yield Row(ts, min(60.0, max(1.0, ts - prev)), sid, data)


def load_events(store: HistoryStore, cid: str, since: float = 0.0, skipped: list[int] | None = None) -> list[dict]:
    rows = store._db().execute("SELECT ts, kind, detail FROM events WHERE controller_id=? AND ts>=? ORDER BY ts",
                               (cid, since)).fetchall()
    out = []
    for ts, kind, raw in rows:
        try:
            detail = json.loads(raw)
            out.append({**(detail if isinstance(detail, dict) else {}), "ts": float(ts), "kind": str(kind)})
        except (TypeError, ValueError):
            if skipped is not None:
                skipped.append(1)
    return out


def controllers(store: HistoryStore) -> list[dict]:
    try:
        return store.controllers()
    except Exception:  # noqa: BLE001 - a damaged database must not take the page down
        return []


# ---------------------------------------------------------------------------------------------- small helpers
def _num(v) -> float | None:
    if isinstance(v, bool) or not isinstance(v, int | float) or not math.isfinite(v):
        return None
    return float(v)


def _day(ts: float) -> date:
    return datetime.fromtimestamp(ts).date()


def _midnight(d: date) -> float:
    return datetime(d.year, d.month, d.day).timestamp()


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def when_text(ts: float, now: float | None = None) -> str:
    """'Today 14:05', 'Yesterday 09:30' or '3 Dec 21:12' (month names in the language shown)."""
    tm = time.localtime(ts)
    hm = f"{tm.tm_hour:02d}:{tm.tm_min:02d}"
    today = _day(now if now is not None else time.time())
    d = _day(ts)
    if d == today:
        return tr("Today {time}", time=hm)
    if d == today - timedelta(days=1):
        return tr("Yesterday {time}", time=hm)
    return i18n.fmt_datetime(ts, "d MMM HH:mm")


def _span_text(days: float) -> str:
    if days >= 56:
        return trn("{n} month", "{n} months", round(days / 30.4))
    if days >= 10:
        return trn("{n} week", "{n} weeks", round(days / 7))
    return trn("{n} day", "{n} days", max(1, round(days)))


def _rest_shift(baseline: float, current: float, slope_week: float | None, span_days: int) -> str:
    """'Rest position 1.8% → 4.6% off centre, about +0.5% a week.' (a whole sentence per case)."""
    if not slope_week:
        return tr("Rest position {baseline:.1f}% → {current:.1f}% off centre.", baseline=baseline, current=current)
    if span_days >= 56:
        return tr("Rest position {baseline:.1f}% → {current:.1f}% off centre, about {rate:+.1f}% a month.",
                  baseline=baseline, current=current, rate=slope_week * 4.35)
    return tr("Rest position {baseline:.1f}% → {current:.1f}% off centre, about {rate:+.1f}% a week.",
              baseline=baseline, current=current, rate=slope_week)


def _theil_sen(xs: list[float], ys: list[float]) -> float | None:
    """Median pairwise slope: robust against the odd bad day."""
    slopes = [(ys[j] - ys[i]) / (xs[j] - xs[i]) for i in range(len(xs)) for j in range(i + 1, len(xs))
              if xs[j] != xs[i]]
    return statistics.median(slopes) if slopes else None


def _worst(levels) -> str:
    return max(levels, key=lambda lv: ORDER.get(lv, 0), default="info")


# ---------------------------------------------------------------------------------------------- aggregation
class _Day:
    __slots__ = ("connected_s", "hand_s", "offsets", "iqrs", "reach")

    def __init__(self) -> None:
        self.connected_s = self.hand_s = 0.0
        self.offsets: list[list[float]] = [[], []]
        self.iqrs: list[list[float]] = [[], []]
        self.reach: list[list[float]] = [[0.0] * 4, [0.0] * 4]  # per stick: left, right, up, down extent 0..1


def _reach_of(r) -> list[float] | None:
    """Stored [min x, max x, min y, max y] raw → extent 0..1 left/right/up/down."""
    if not isinstance(r, list) or len(r) != 4 or any(_num(v) is None for v in r):
        return None
    mnx, mxx, mny, mxy = (float(v) for v in r)
    if mxx < mnx or mxy < mny:
        return None
    clip = lambda v: max(0.0, min(1.0, v))  # noqa: E731
    return [clip((128 - mnx) / 128), clip((mxx - 128) / 127), clip((128 - mny) / 128), clip((mxy - 128) / 127)]


def analyse(store: HistoryStore, cid: str, period: str = "30d", now: float | None = None,
            since: float | None = None) -> Summary:
    """Summary of one controller over a period ('7d', '30d' or 'all'), or from `since` (the known-issues record asks
    "since it was fixed"). Cheap enough for a worker thread."""
    now = now if now is not None else time.time()
    since = max(period_since(period, now), since) if since is not None else period_since(period, now)
    skipped: list[int] = []
    s = Summary(cid, short_id(cid), period, since, now)

    days: dict[date, _Day] = defaultdict(_Day)
    presses: dict[str, int] = defaultdict(int)
    chatter: dict[str, int] = defaultdict(int)
    short: dict[str, int] = defaultdict(int)
    transports: set[str] = set()
    rest_n = [0, 0]
    for row in iter_minutes(store, cid, since, now + 3600, skipped):
        try:
            _add_row(row, days, presses, chatter, short, transports, rest_n, s)
        except (TypeError, ValueError, KeyError, AttributeError, IndexError):
            skipped.append(1)

    events = load_events(store, cid, since, skipped)
    discharge = _safe_runs(store, cid)
    s.skipped_rows = len(skipped)
    s.transports = sorted(transports)
    s.days = len(days)
    s.empty = not (s.minutes or events or discharge)
    s.thin = s.minutes < THIN_MINUTES
    if s.reports + s.dropped:
        s.dropped_pct = round(s.dropped / (s.reports + s.dropped) * 100, 3)

    span_days = (_day(s.last_ts) - _day(s.first_ts)).days + 1 if s.first_ts and s.last_ts else 0
    s.bucket = "week" if (span_days if period == "all" else PERIODS.get(period) or 0) > 60 else "day"
    key = _monday if s.bucket == "week" else (lambda d: d)

    usage: dict[date, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for d, agg in days.items():
        u = usage[key(d)]
        u[0] += agg.connected_s / 3600
        u[1] += agg.hand_s / 3600
    s.usage = [UsagePoint(_midnight(d), round(v[0], 3), round(v[1], 3)) for d, v in sorted(usage.items())]

    s.sticks = [_stick_report(side, i, days, key, rest_n[i]) for i, side in enumerate(("left", "right"))]
    s.buttons = _button_reports(presses, chatter, short)
    s.events, s.event_counts = _event_items(events, now)
    s.battery = _battery_report(discharge, since)
    s.findings = _findings(s, events)
    s.findings += _impact_findings(s, events, days, now) + _internal_findings(s, events) + _checkup_findings(s, events)
    s.overall = _worst(f.level for f in s.findings)
    return s


def _add_row(row: Row, days, presses, chatter, short, transports: set[str], rest_n: list[int], s: Summary) -> None:
    d = row.data
    agg = days[_day(row.ts)]
    s.minutes += 1
    s.first_ts = row.ts if s.first_ts is None else s.first_ts
    s.last_ts = row.ts
    agg.connected_s += row.dur_s
    moving = _num(d.get("moving")) or 0.0
    if moving >= HAND_MOVING:
        agg.hand_s += row.dur_s
    s.connected_h += row.dur_s / 3600
    if moving >= HAND_MOVING:
        s.hand_h += row.dur_s / 3600
    s.reports += int(_num(d.get("reports")) or 0)
    s.dropped += int(_num(d.get("dropped")) or 0)
    if isinstance(d.get("transport"), str):
        transports.add(d["transport"])
    for src, dst in ((d.get("presses"), presses), (d.get("chatter"), chatter), (d.get("short"), short)):
        if isinstance(src, dict):
            for k, v in src.items():
                if (n := _num(v)) is not None:
                    dst[str(k)] += int(n)
    rest = d.get("rest") if isinstance(d.get("rest"), list) else []
    reach = d.get("reach") if isinstance(d.get("reach"), list) else []
    for i in (0, 1):
        r = rest[i] if i < len(rest) else None
        if isinstance(r, dict) and (x := _num(r.get("x"))) is not None and (y := _num(r.get("y"))) is not None:
            agg.offsets[i].append(math.hypot(x - 128, y - 128) / 127.5 * 100)
            if (q := _num(r.get("iqr"))) is not None:
                agg.iqrs[i].append(q)
            rest_n[i] += 1
        ext = _reach_of(reach[i]) if i < len(reach) else None
        if ext:
            agg.reach[i] = [max(a, b) for a, b in zip(agg.reach[i], ext, strict=True)]


# ---------------------------------------------------------------------------------------------- sticks
def _stick_report(side: str, i: int, days: dict[date, _Day], key, rest_minutes: int) -> StickReport:
    rep = StickReport(side, stick_name(side), rest_minutes=rest_minutes)
    rest_days = sorted(d for d, a in days.items() if a.offsets[i])
    rep.rest_days = len(rest_days)

    buckets: dict[date, list[_Day]] = defaultdict(list)
    for d in rest_days:
        buckets[key(d)].append(days[d])
    for b, aggs in sorted(buckets.items()):
        offs = [v for a in aggs for v in a.offsets[i]]
        iqrs = [v for a in aggs for v in a.iqrs[i]]
        if len(offs) >= 3:  # a bucket with two rest minutes says nothing
            rep.points.append(TrendPoint(_midnight(b), round(statistics.median(offs), 2),
                                         round(statistics.median(iqrs), 2) if iqrs else 0.0, len(offs)))

    wk_reach: dict[date, list[float]] = defaultdict(lambda: [0.0] * 4)  # furthest reach per direction, per week
    for d, a in days.items():
        w = wk_reach[_monday(d)]
        wk_reach[_monday(d)] = [max(x, y) for x, y in zip(w, a.reach[i], strict=True)]
    rep.reach = [(_midnight(w), round(sum(v) / 4, 3)) for w, v in sorted(wk_reach.items()) if all(x > 0.3 for x in v)]

    if rest_minutes < MIN_REST_MINUTES:
        rep.level = "info"
        rep.headline = tr("{name}: not enough data yet", name=rep.name)
        rep.details.append(tr("The app notes where the stick rests while you play. A verdict needs about "
                              "{minutes} minutes of it.", minutes=MIN_REST_MINUTES))
        return rep

    all_iqrs = [v for d in rest_days for v in days[d].iqrs[i]]
    rep.spread = round(statistics.median(all_iqrs), 2) if all_iqrs else None
    first, last = rest_days[0], rest_days[-1]
    span = (last - first).days + 1
    cur_days = [d for d in rest_days if (last - d).days < 7]
    rep.current = round(statistics.median(v for d in cur_days for v in days[d].offsets[i]), 2)

    # trend: first week against last week, only with two weeks of data and enough rest minutes in both windows
    if span >= MIN_TREND_SPAN_DAYS:
        base_days = [d for d in rest_days if (d - first).days < 7]
        base = [v for d in base_days for v in days[d].offsets[i]]
        cur = [v for d in cur_days for v in days[d].offsets[i]]
        if len(base) >= MIN_WINDOW_MINUTES and len(cur) >= MIN_WINDOW_MINUTES:
            rep.baseline = round(statistics.median(base), 2)
            change = statistics.median(cur) - rep.baseline
            xs = [(datetime.fromtimestamp(p.ts).date() - first).days / 7 for p in rep.points]
            slope = _theil_sen(xs, [p.offset for p in rep.points])
            rep.slope_week = None if slope is None else round(slope, 2)
            if change >= RISE_PCT and (slope or 0) >= RISE_SLOPE:
                rep.trend = "worse"
            elif change <= -RISE_PCT and (slope or 0) <= -RISE_SLOPE:
                rep.trend = "better"
            else:
                rep.trend = "steady"

    parts: list[tuple[str, str]] = []  # (level, headline) candidates; on equal level the first one wins
    if rep.trend == "worse":
        level = "bad" if rep.current >= REST_BAD else "watch" if rep.current >= CREEP_PCT else "good"
        if rep.current >= CREEP_PCT:
            parts.append((level, tr("{name} drifting more over {span}", name=rep.name, span=_span_text(span))))
        else:
            parts.append((level, tr("{name} creeping off centre over {span}", name=rep.name, span=_span_text(span))))
        rep.details.append(_rest_shift(rep.baseline, rep.current, rep.slope_week, span))
    elif rep.trend == "better":
        rep.details.append(tr("Rest position {baseline:.1f}% → {current:.1f}% off centre.",
                              baseline=rep.baseline, current=rep.current) + " "
                           + tr("Better than it was, maybe after a recalibration."))
    if rep.current >= REST_BAD:
        parts.append(("bad", tr("{name} rests {pct:.1f}% off centre", name=rep.name, pct=rep.current)))
    elif rep.current >= REST_OK:
        parts.append(("watch", tr("{name} rests {pct:.1f}% off centre", name=rep.name, pct=rep.current)))
    if rep.spread is not None and rep.spread >= IQR_WATCH:
        parts.append(("bad" if rep.spread >= IQR_BAD else "watch", tr("{name} jitters at rest", name=rep.name)))
        rep.details.append(tr("The resting position wanders by about {steps:g} steps; a healthy stick is 0–1.",
                              steps=rep.spread))
    if len(rep.reach) >= 3:
        head = statistics.fmean(v for _, v in rep.reach[:2])
        tail = statistics.fmean(v for _, v in rep.reach[-2:])
        if head - tail >= REACH_DROP_WATCH:
            parts.append(("bad" if head - tail >= REACH_DROP_BAD else "watch",
                          tr("{name} reaches less far", name=rep.name)))
            rep.details.append(tr("Range {head:.0f}% → {tail:.0f}% of full travel.",
                                  head=head * 100, tail=tail * 100))
    if parts:
        rep.level, rep.headline = max(parts, key=lambda p: ORDER[p[0]])
    else:
        rep.level = "good"
        if rep.trend == "steady":
            rep.headline = tr("{name}: steady", name=rep.name)
        elif rep.trend == "better":
            rep.headline = tr("{name}: settled", name=rep.name)
        elif rep.current < 2.5:
            rep.headline = tr("{name}: centred", name=rep.name)
        else:
            rep.headline = tr("{name}: steady for now", name=rep.name)
    if rep.trend == "unknown":
        rep.details.append(tr("Rests {pct:.1f}% off centre. A trend needs about two weeks of data.", pct=rep.current))
    elif not rep.details or rep.trend == "steady":
        if rep.baseline is not None:
            rep.details.append(tr("Rests {pct:.1f}% off centre over {span} (was {was:.1f}%).",
                                  pct=rep.current, span=_span_text(span), was=rep.baseline))
        else:
            rep.details.append(tr("Rests {pct:.1f}% off centre over {span}.", pct=rep.current, span=_span_text(span)))
    return rep


# ---------------------------------------------------------------------------------------------- buttons, events
def _button_reports(presses, chatter, short) -> list[ButtonReport]:
    out = []
    for k in sorted(set(presses) | set(chatter) | set(short), key=lambda k: (-presses.get(k, 0), k)):
        p, c, sh = presses.get(k, 0), chatter.get(k, 0), short.get(k, 0)
        rate = c / p if p else 0.0
        if c >= 5 and rate >= CHATTER_BAD or sh >= 5:
            level = "bad"
        elif c >= 3 and rate >= CHATTER_WATCH or sh >= 2:
            level = "watch"
        else:
            level = "good"
        out.append(ButtonReport(k, button_name(k), p, c, sh, level))
    return out


def _event_text(e: dict) -> str:
    kind = e["kind"]
    if kind == "phantom":
        if e.get("input") == "stick":
            return tr("{stick} pushed while the controller lay still",
                      stick=stick_name(str(e.get("stick", "")))).strip()
        return tr("{button} pressed while the controller lay still",
                  button=button_name(str(e.get("button", "button"))))
    if kind == "stuck":
        return tr("{button} held down for {duration} while idle", button=button_name(str(e.get("button", "button"))),
                  duration=_held_text(e))
    if kind == "spike":
        return tr("Single-report jump on the {axis}", axis=tr(AXES.get(str(e.get("axis")), mark("stick"))))
    if kind == "impact":
        g = tr("4 g or more") if e.get("pinned") else tr("{g:.1f} g", g=float(_num(e.get("peak_g")) or 0))
        return tr("Dropped: {g}", g=g) if e.get("fell") else tr("Hard knock: {g}", g=g)
    if kind == "internal_check":
        return str(e.get("headline") or tr("Internal check"))  # the headline is stored text (see risks)
    if kind == "checkup":
        return tr("Checkup: grade {grade}", grade=e.get("grade", "–"))
    return kind.title()


def _held_text(e: dict) -> str:
    secs = _num(e.get("held_s")) or 0
    if secs >= 90:
        return tr("{minutes:.0f} min", minutes=secs / 60)
    return tr("{seconds:.0f} s", seconds=secs)


def _event_items(events: list[dict], now: float) -> tuple[list[EventItem], dict[str, int]]:
    counts: dict[str, int] = defaultdict(int)
    items = []
    for e in reversed(events):
        counts[e["kind"]] += 1
        if len(items) < EVENT_LIST_MAX:
            items.append(EventItem(e["ts"], e["kind"], _event_text(e), when_text(e["ts"], now)))
    return items, dict(counts)


# ------------------------------------------------------------------------------------- knocks + internals (§39)
KNOCK_WINDOW_DAYS = 3
KNOCK_DRIFT_RISE = 1.5  # % points further off centre after a knock than before
KNOCK_PHANTOM_RISE = 2  # more phantom inputs in the days after than before


def _rest_between(days: dict, side: int, first: date, last: date) -> float | None:
    vals = [v for d, agg in days.items() if first <= d <= last for v in agg.offsets[side]]
    return statistics.median(vals) if len(vals) >= MIN_WINDOW_MINUTES else None


def _impact_findings(s: Summary, events: list[dict], days: dict, now: float) -> list[Finding]:
    knocks = [e for e in events if e["kind"] == "impact"]
    s.impacts = len(knocks)
    if not knocks:
        return []
    drops = sum(1 for e in knocks if e.get("fell"))
    hard = sum(1 for e in knocks if e.get("pinned"))
    text = trn("{n} hard knock", "{n} hard knocks", len(knocks))
    if drops:
        text = tr("{knocks} ({drops})", knocks=text, drops=trn("{n} drop", "{n} drops", drops))
    worse: list[tuple[str, str, str]] = []  # (what, as a clause, as a whole headline)
    when = when_text(knocks[-1]["ts"], now)
    last = knocks[-1]
    kday = _day(last["ts"])
    before = (kday - timedelta(days=KNOCK_WINDOW_DAYS), kday - timedelta(days=1))
    after = (kday + timedelta(days=1), kday + timedelta(days=KNOCK_WINDOW_DAYS))  # the knock's own day is mixed
    for i in (0, 1):
        b, a = _rest_between(days, i, *before), _rest_between(days, i, *after)
        if b is not None and a is not None and a - b >= KNOCK_DRIFT_RISE:
            if i == 0:
                worse.append(("left",
                              tr("the left stick rests further off centre ({before:.1f}% → {after:.1f}%)",
                                 before=b, after=a),
                              tr("After the knock on {when}, the left stick rests further off centre "
                                 "({before:.1f}% → {after:.1f}%)", when=when, before=b, after=a)))
            else:
                worse.append(("right",
                              tr("the right stick rests further off centre ({before:.1f}% → {after:.1f}%)",
                                 before=b, after=a),
                              tr("After the knock on {when}, the right stick rests further off centre "
                                 "({before:.1f}% → {after:.1f}%)", when=when, before=b, after=a)))
    span = KNOCK_WINDOW_DAYS * 86400
    ph_before = sum(1 for e in events if e["kind"] == "phantom" and last["ts"] - span <= e["ts"] < last["ts"])
    ph_after = sum(1 for e in events if e["kind"] == "phantom" and last["ts"] < e["ts"] <= last["ts"] + span)
    if ph_after - ph_before >= KNOCK_PHANTOM_RISE:
        worse.append(("phantom", tr("phantom inputs went from {before} to {after}", before=ph_before, after=ph_after),
                      tr("After the knock on {when}, phantom inputs went from {before} to {after}", when=when,
                         before=ph_before, after=ph_after)))
    checks = [e for e in events if e["kind"] == "internal_check"]
    pre = next((e for e in reversed(checks) if e["ts"] < last["ts"]), None)
    post = next((e for e in checks if e["ts"] > last["ts"]), None)
    if pre and post and ORDER.get(post.get("verdict"), 0) > ORDER.get(pre.get("verdict"), 0):
        worse.append(("internal", tr("the internal check got worse"),
                      tr("After the knock on {when}, the internal check got worse", when=when)))
    if worse:
        also = (tr("Also: {items}.", items="; ".join(w[1] for w in worse[1:])) + " ") if len(worse) > 1 else ""
        return [Finding("impact", "bad", worse[0][2],
                        also + tr("Run Check internals and the stick tests to see what changed."),
                        {"after": True, "which": worse[0][0], "drops": drops})]
    detail = (tr("The motion sensor pinned at its 4 g limit, so the real force was higher.") + " ") if hard else ""
    tail = (tr("Nothing changed after it so far.") if any(d > kday for d in days)
            else tr("Too soon to tell whether anything changed; History compares the days before and after."))
    return [Finding("impact", "watch", text, detail + tail, {"after": False, "which": "", "drops": drops})]


def _internal_findings(s: Summary, events: list[dict]) -> list[Finding]:
    checks = [e for e in events if e["kind"] == "internal_check"]
    if not checks:
        return []
    latest = checks[-1]
    s.internal = latest
    level = str(latest.get("verdict", "info"))
    rows = latest.get("checks") or []
    detail = next((c.get("detail", "") for c in rows if c.get("verdict") == level and c.get("detail")), "")

    def response(e: dict) -> float | None:
        for c in e.get("checks") or []:
            if c.get("key") == "response":
                return _num((c.get("metrics") or {}).get("median_ms"))
        return None

    first_ms, last_ms = response(checks[0]), response(latest)
    if len(checks) >= 2 and first_ms and last_ms and last_ms > first_ms * 1.5 and last_ms - first_ms >= 5:
        level = _worst([level, "watch"])
        detail = tr("Command response slowed from {first:.0f} ms to {last:.0f} ms.", first=first_ms, last=last_ms) \
            + " " + detail
    text = str(latest.get("headline", tr("Internal check")))  # the headline is stored text (see risks)
    return [Finding("internal", level, tr("{headline} ({when})", headline=text, when=when_text(latest["ts"], s.until)),
                    detail.strip(), {"headline": text})]


def _checkup_findings(s: Summary, events: list[dict]) -> list[Finding]:
    """The latest checkup's grade, and whether it dropped since the previous one (§42)."""
    ups = [e for e in events if e["kind"] == "checkup" and e.get("grade") not in (None, "–")]
    if not ups:
        return []
    last = ups[-1]
    grade = str(last["grade"])
    level = {"A": "good", "B": "good", "C": "watch"}.get(grade, "bad")
    text = tr("Checkup: grade {grade} ({when})", grade=grade, when=when_text(last["ts"], s.until))
    detail = str(last.get("headline", ""))
    if len(ups) >= 2 and str(ups[-2].get("grade")) < grade:  # letters: A < B < … means it got worse
        level = _worst([level, "watch"])
        detail = tr("Down from {grade} last time.", grade=ups[-2]["grade"]) + " " + detail
    return [Finding("checkup", level, text, detail.strip())]


# ---------------------------------------------------------------------------------------------- battery
def _safe_runs(store: HistoryStore, cid: str) -> list[dict]:
    try:
        return store.runs(cid, "discharge", 200)
    except Exception:  # noqa: BLE001
        return []


def _battery_report(runs_new_first: list[dict], since: float) -> BatteryReport:
    rep = BatteryReport()
    runs = list(reversed(runs_new_first))  # oldest first
    points = []
    for run in runs:
        est = battery.estimate([run], "discharge")
        if est.full_h and est.steps >= MIN_RUN_STEPS:
            points.append(RunPoint(run["started"], round(est.full_h, 2), est.steps, est.confidence,
                                   run.get("ended_reason") or ("running" if run.get("open") else ""),
                                   est.complete_runs > 0))
    in_period = [r for r in runs_new_first if r["started"] >= since]
    rep.runs = [p for p in points if p.ts >= since]
    rep.run_count = len(in_period)
    est = battery.estimate(in_period[:10], "discharge")
    if est.full_h:
        rep.hours, rep.confidence = round(est.full_h, 1), est.confidence

    solid = [p for p in points if p.steps >= BASELINE_STEPS]  # personal baseline: the first runs we measured (§18.4)
    if len(solid) > BASELINE_RUNS:
        rep.baseline_h = round(statistics.median(p.hours for p in solid[:BASELINE_RUNS]), 1)
        rep.recent_h = round(statistics.median(p.hours for p in solid[BASELINE_RUNS:][-3:]), 1)
        rep.health_pct = round(rep.recent_h / rep.baseline_h * 100, 0) if rep.baseline_h else None

    if rep.hours is None:
        rep.headline = (tr("Battery: not enough runs yet") if not points
                        else tr("Battery: not enough runs in this period"))
        rep.level = "info"
    elif rep.health_pct is None:
        rep.headline = tr("Battery lasts about {hours:g} h per charge", hours=rep.hours)
        rep.level = "info"
    else:
        rep.level = "bad" if rep.health_pct < HEALTH_BAD else "watch" if rep.health_pct < HEALTH_WATCH else "good"
        rep.headline = tr("Battery lasts about {hours:g} h, {pct:.0f}% of when tracking began", hours=rep.recent_h,
                          pct=rep.health_pct)
    return rep


# ---------------------------------------------------------------------------------------------- findings
def _findings(s: Summary, events: list[dict]) -> list[Finding]:
    out: list[Finding] = []
    if s.empty:
        return [Finding("data", "info", tr("No history yet"))]
    if s.thin:
        out.append(Finding("data", "info", tr("Not enough data yet"),
                           trn("{n} minute recorded so far.", "{n} minutes recorded so far.", s.minutes) + " "
                           + tr("Verdicts firm up after a few hours of play.")))
    for st in s.sticks:
        out.append(Finding(st.side, st.level, st.headline, " ".join(st.details)))

    flagged = [b for b in s.buttons if b.level != "good"]
    if flagged:
        for b in flagged[:3]:
            bits = []
            if b.chatter:
                bits.append(trn("{n} bounce in {presses} presses", "{n} bounces in {presses} presses", b.chatter,
                                presses=b.presses))
            if b.short:
                bits.append(trn("{n} impossibly short press", "{n} impossibly short presses", b.short))
            out.append(Finding("buttons", b.level, tr("{name}: {bits}", name=b.name, bits=", ".join(bits)),
                               tr("Bouncing or too-short presses point at a dirty or worn contact."),
                               {"button": b.name, "button_en": english_button_name(b.key),
                                "bouncing": bool(b.chatter)}))
    elif sum(b.presses for b in s.buttons) >= 200:
        total = sum(b.presses for b in s.buttons)
        out.append(Finding("buttons", "good", tr("Buttons: clean"), tr("{total:,} presses, no bouncing.", total=total)))
    elif s.buttons:
        out.append(Finding("buttons", "info", tr("Buttons: not enough presses yet")))

    out.extend(_event_findings(s, events))

    if s.reports >= 20000:
        pct = s.dropped_pct
        level = "bad" if pct >= DROP_BAD else "watch" if pct >= DROP_WATCH else "good"
        text = tr("Signal: clean") if level == "good" else tr("Signal: {pct:.1f}% of reports lost", pct=pct)
        out.append(Finding("signal", level, text, tr("{dropped:,} of {total:,} reports missing.", dropped=s.dropped,
                                                       total=s.reports + s.dropped)))

    b = s.battery
    detail = "" if b.hours is None else trn("{n} run measured, {confidence} confidence.",
                                            "{n} runs measured, {confidence} confidence.", b.run_count,
                                            confidence=tr(CONFIDENCE_WORDS.get(b.confidence, b.confidence)))
    out.append(Finding("battery", b.level, b.headline, detail))
    return out


def _event_findings(s: Summary, events: list[dict]) -> list[Finding]:
    out = []
    phantoms = [e for e in events if e["kind"] == "phantom"]
    if phantoms:
        groups: dict[tuple[bool, str], int] = defaultdict(int)
        for e in phantoms:
            is_stick = e.get("input") == "stick"
            who = (stick_name(str(e.get("stick", "a"))) if is_stick
                   else button_name(str(e.get("button", "a button"))))
            groups[(is_stick, who)] += 1
        (is_stick, top), n = max(groups.items(), key=lambda kv: kv[1])
        more = len(phantoms) - n
        if is_stick:
            if len(groups) > 1:
                text = trn("{n} phantom push of {who} while the controller lay still, {more} more on other inputs",
                           "{n} phantom pushes of {who} while the controller lay still, {more} more on other inputs",
                           n, who=top, more=more)
            else:
                text = trn("{n} phantom push of {who} while the controller lay still",
                           "{n} phantom pushes of {who} while the controller lay still", n, who=top)
        elif len(groups) > 1:
            text = trn("{n} phantom press of {who} while the controller lay still, {more} more on other inputs",
                       "{n} phantom presses of {who} while the controller lay still, {more} more on other inputs",
                       n, who=top, more=more)
        else:
            text = trn("{n} phantom press of {who} while the controller lay still",
                       "{n} phantom presses of {who} while the controller lay still", n, who=top)
        level = "bad" if len(phantoms) >= 5 or n >= 3 else "watch"
        out.append(Finding("phantom", level, text,
                           tr("Nobody was touching it: the controller lay perfectly still."),
                           {"n": n, "who": top, "stick": is_stick}))
    elif s.minutes >= 120:
        out.append(Finding("phantom", "good", tr("No phantom inputs")))
    stuck = [e for e in events if e["kind"] == "stuck"]
    if stuck:
        text = _event_text(stuck[-1])
        if len(stuck) > 1:
            text = tr("{text} ({n} times)", text=text, n=len(stuck))
        out.append(Finding("stuck", "watch", text,
                           facts={"button": button_name(str(stuck[-1].get("button", "button"))),
                                  "duration": _held_text(stuck[-1]), "times": len(stuck)}))
    spikes = [e for e in events if e["kind"] == "spike"]
    if len(spikes) >= SPIKES_WATCH:
        out.append(Finding("spike", "bad" if len(spikes) >= 5 else "watch",
                           trn("{n} stick spike", "{n} stick spikes", len(spikes)),
                           tr("A one-report jump that snaps straight back is an electrical glitch, not a movement.")))
    elif spikes:  # one or two blips in a month happen on healthy controllers: reassure, don't alarm
        out.append(Finding("spike", "good", tr("Stick spikes: rare ({n})", n=len(spikes)),
                           tr("A one-report jump that snaps straight back. Only a pattern of them points at a fault.")))
    return out
