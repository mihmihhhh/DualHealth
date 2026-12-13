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

from ..storage.history import HistoryStore
from . import battery

PERIODS = {"7d": 7, "30d": 30, "all": None}
PERIOD_LABELS = {"7d": "Last 7 days", "30d": "Last 30 days", "all": "All time"}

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

BUTTON_NAMES = {
    "cross": "Cross", "circle": "Circle", "square": "Square", "triangle": "Triangle",
    "dpad_up": "D-pad up", "dpad_down": "D-pad down", "dpad_left": "D-pad left", "dpad_right": "D-pad right",
    "l1": "L1", "r1": "R1", "l2": "L2", "r2": "R2", "l3": "L3", "r3": "R3", "create": "Create",
    "options": "Options", "ps": "PS", "touchpad": "Touchpad click", "mute": "Mute",
}
AXES = {"lx": "left stick X", "ly": "left stick Y", "rx": "right stick X", "ry": "right stick Y"}
ORDER = {"good": 0, "info": 0, "watch": 1, "bad": 2}


def button_name(key: str) -> str:
    return BUTTON_NAMES.get(key, key.replace("_", " ").title())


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
    """'Today 14:05', 'Yesterday 09:30' or '3 Dec 21:12' (no %-d: not portable to Windows)."""
    tm = time.localtime(ts)
    hm = f"{tm.tm_hour:02d}:{tm.tm_min:02d}"
    today = _day(now if now is not None else time.time())
    d = _day(ts)
    if d == today:
        return f"Today {hm}"
    if d == today - timedelta(days=1):
        return f"Yesterday {hm}"
    return f"{tm.tm_mday} {time.strftime('%b', tm)} {hm}"


def _plural(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one if n == 1 else (many or one + 's')}"


def _span_text(days: float) -> str:
    if days >= 56:
        return f"{round(days / 30.4)} months"
    if days >= 10:
        return f"{round(days / 7)} weeks"
    return _plural(max(1, round(days)), "day")


def _rate_text(slope_week: float | None, span_days: int) -> str:
    if not slope_week:
        return "."
    if span_days >= 56:
        return f", about {slope_week * 4.35:+.1f}% a month."
    return f", about {slope_week:+.1f}% a week."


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
    rep = StickReport(side, f"{side.title()} stick", rest_minutes=rest_minutes)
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
        rep.headline = f"{rep.name}: not enough data yet"
        rep.details.append("The app notes where the stick rests while you play. A verdict needs about "
                           f"{MIN_REST_MINUTES} minutes of it.")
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

    cur_txt = f"{rep.current:.1f}%"
    parts: list[tuple[str, str]] = []  # (level, headline) candidates; on equal level the first one wins
    if rep.trend == "worse":
        level = "bad" if rep.current >= REST_BAD else "watch" if rep.current >= CREEP_PCT else "good"
        word = "drifting more" if rep.current >= CREEP_PCT else "creeping off centre"
        parts.append((level, f"{rep.name} {word} over {_span_text(span)}"))
        rep.details.append(f"Rest position {rep.baseline:.1f}% → {rep.current:.1f}% off centre"
                           + _rate_text(rep.slope_week, span))
    elif rep.trend == "better":
        rep.details.append(f"Rest position {rep.baseline:.1f}% → {rep.current:.1f}% off centre. "
                           "Better than it was, maybe after a recalibration.")
    if rep.current >= REST_BAD:
        parts.append(("bad", f"{rep.name} rests {cur_txt} off centre"))
    elif rep.current >= REST_OK:
        parts.append(("watch", f"{rep.name} rests {cur_txt} off centre"))
    if rep.spread is not None and rep.spread >= IQR_WATCH:
        parts.append(("bad" if rep.spread >= IQR_BAD else "watch", f"{rep.name} jitters at rest"))
        rep.details.append(f"The resting position wanders by about {rep.spread:g} steps; a healthy stick is 0–1.")
    if len(rep.reach) >= 3:
        head = statistics.fmean(v for _, v in rep.reach[:2])
        tail = statistics.fmean(v for _, v in rep.reach[-2:])
        if head - tail >= REACH_DROP_WATCH:
            parts.append(("bad" if head - tail >= REACH_DROP_BAD else "watch", f"{rep.name} reaches less far"))
            rep.details.append(f"Range {head * 100:.0f}% → {tail * 100:.0f}% of full travel.")
    if parts:
        rep.level, rep.headline = max(parts, key=lambda p: ORDER[p[0]])
    else:
        rep.level = "good"
        rep.headline = {"steady": f"{rep.name}: steady", "better": f"{rep.name}: settled"}.get(
            rep.trend, f"{rep.name}: " + ("centred" if rep.current < 2.5 else "steady for now"))
    if rep.trend == "unknown":
        rep.details.append(f"Rests {cur_txt} off centre. A trend needs about two weeks of data.")
    elif not rep.details or rep.trend == "steady":
        rep.details.append(f"Rests {cur_txt} off centre over {_span_text(span)}"
                           + (f" (was {rep.baseline:.1f}%)." if rep.baseline is not None else "."))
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
            return f"{str(e.get('stick', '')).title()} stick pushed while the controller lay still".strip()
        return f"{button_name(str(e.get('button', 'button')))} pressed while the controller lay still"
    if kind == "stuck":
        secs = _num(e.get("held_s")) or 0
        held = f"{secs / 60:.0f} min" if secs >= 90 else f"{secs:.0f} s"
        return f"{button_name(str(e.get('button', 'button')))} held down for {held} while idle"
    if kind == "spike":
        return f"Single-report jump on the {AXES.get(str(e.get('axis')), 'stick')}"
    if kind == "impact":
        g = "4 g or more" if e.get("pinned") else f"{_num(e.get('peak_g')) or 0:.1f} g"
        return f"{'Dropped' if e.get('fell') else 'Hard knock'}: {g}"
    if kind == "internal_check":
        return str(e.get("headline") or "Internal check")
    if kind == "checkup":
        return f"Checkup: grade {e.get('grade', '–')}"
    return kind.title()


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
    text = _plural(len(knocks), "hard knock") + (f" ({drops} {'drop' if drops == 1 else 'drops'})" if drops else "")
    worse: list[str] = []
    last = knocks[-1]
    kday = _day(last["ts"])
    before = (kday - timedelta(days=KNOCK_WINDOW_DAYS), kday - timedelta(days=1))
    after = (kday + timedelta(days=1), kday + timedelta(days=KNOCK_WINDOW_DAYS))  # the knock's own day is mixed
    for i, side in enumerate(("Left", "Right")):
        b, a = _rest_between(days, i, *before), _rest_between(days, i, *after)
        if b is not None and a is not None and a - b >= KNOCK_DRIFT_RISE:
            worse.append(f"the {side.lower()} stick rests further off centre ({b:.1f}% → {a:.1f}%)")
    span = KNOCK_WINDOW_DAYS * 86400
    ph_before = sum(1 for e in events if e["kind"] == "phantom" and last["ts"] - span <= e["ts"] < last["ts"])
    ph_after = sum(1 for e in events if e["kind"] == "phantom" and last["ts"] < e["ts"] <= last["ts"] + span)
    if ph_after - ph_before >= KNOCK_PHANTOM_RISE:
        worse.append(f"phantom inputs went from {ph_before} to {ph_after}")
    checks = [e for e in events if e["kind"] == "internal_check"]
    pre = next((e for e in reversed(checks) if e["ts"] < last["ts"]), None)
    post = next((e for e in checks if e["ts"] > last["ts"]), None)
    if pre and post and ORDER.get(post.get("verdict"), 0) > ORDER.get(pre.get("verdict"), 0):
        worse.append("the internal check got worse")
    when = when_text(last["ts"], now)
    if worse:
        return [Finding("impact", "bad", f"After the knock on {when}, " + worse[0],
                        ("Also: " + "; ".join(worse[1:]) + ". " if len(worse) > 1 else "")
                        + "Run Check internals and the stick tests to see what changed.")]
    detail = ("The motion sensor pinned at its 4 g limit, so the real force was higher. " if hard else "")
    tail = ("Nothing changed after it so far." if any(d > kday for d in days)
            else "Too soon to tell whether anything changed; History compares the days before and after.")
    return [Finding("impact", "watch", text, detail + tail)]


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
        detail = f"Command response slowed from {first_ms:.0f} ms to {last_ms:.0f} ms. " + detail
    text = str(latest.get("headline", "Internal check"))
    return [Finding("internal", level, f"{text} ({when_text(latest['ts'], s.until)})", detail.strip())]


def _checkup_findings(s: Summary, events: list[dict]) -> list[Finding]:
    """The latest checkup's grade, and whether it dropped since the previous one (§42)."""
    ups = [e for e in events if e["kind"] == "checkup" and e.get("grade") not in (None, "–")]
    if not ups:
        return []
    last = ups[-1]
    grade = str(last["grade"])
    level = {"A": "good", "B": "good", "C": "watch"}.get(grade, "bad")
    text = f"Checkup: grade {grade} ({when_text(last['ts'], s.until)})"
    detail = str(last.get("headline", ""))
    if len(ups) >= 2 and str(ups[-2].get("grade")) < grade:  # letters: A < B < … means it got worse
        level = _worst([level, "watch"])
        detail = f"Down from {ups[-2]['grade']} last time. " + detail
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
        rep.headline = "Battery: not enough runs yet" if not points else "Battery: not enough runs in this period"
        rep.level = "info"
    elif rep.health_pct is None:
        rep.headline = f"Battery lasts about {rep.hours:g} h per charge"
        rep.level = "info"
    else:
        rep.level = "bad" if rep.health_pct < HEALTH_BAD else "watch" if rep.health_pct < HEALTH_WATCH else "good"
        rep.headline = f"Battery lasts about {rep.recent_h:g} h, {rep.health_pct:.0f}% of when tracking began"
    return rep


# ---------------------------------------------------------------------------------------------- findings
def _findings(s: Summary, events: list[dict]) -> list[Finding]:
    out: list[Finding] = []
    if s.empty:
        return [Finding("data", "info", "No history yet")]
    if s.thin:
        out.append(Finding("data", "info", "Not enough data yet",
                           f"{_plural(s.minutes, 'minute')} recorded so far. "
                           "Verdicts firm up after a few hours of play."))
    for st in s.sticks:
        out.append(Finding(st.side, st.level, st.headline, " ".join(st.details)))

    flagged = [b for b in s.buttons if b.level != "good"]
    if flagged:
        for b in flagged[:3]:
            bits = []
            if b.chatter:
                bits.append(f"{_plural(b.chatter, 'bounce')} in {b.presses} presses")
            if b.short:
                bits.append(f"{_plural(b.short, 'impossibly short press', 'impossibly short presses')}")
            out.append(Finding("buttons", b.level, f"{b.name}: {', '.join(bits)}",
                               "Bouncing or too-short presses point at a dirty or worn contact."))
    elif sum(b.presses for b in s.buttons) >= 200:
        total = sum(b.presses for b in s.buttons)
        out.append(Finding("buttons", "good", "Buttons: clean", f"{total:,} presses, no bouncing."))
    elif s.buttons:
        out.append(Finding("buttons", "info", "Buttons: not enough presses yet"))

    out.extend(_event_findings(s, events))

    if s.reports >= 20000:
        pct = s.dropped_pct
        level = "bad" if pct >= DROP_BAD else "watch" if pct >= DROP_WATCH else "good"
        text = "Signal: clean" if level == "good" else f"Signal: {pct:.1f}% of reports lost"
        out.append(Finding("signal", level, text, f"{s.dropped:,} of {s.reports + s.dropped:,} reports missing."))

    b = s.battery
    detail = "" if b.hours is None else f"{_plural(b.run_count, 'run')} measured, {b.confidence} confidence."
    out.append(Finding("battery", b.level, b.headline, detail))
    return out


def _event_findings(s: Summary, events: list[dict]) -> list[Finding]:
    out = []
    phantoms = [e for e in events if e["kind"] == "phantom"]
    if phantoms:
        groups: dict[str, int] = defaultdict(int)
        for e in phantoms:
            who = (f"{str(e.get('stick', 'a')).title()} stick" if e.get("input") == "stick"
                   else button_name(str(e.get("button", "a button"))))
            groups[who] += 1
        top, n = max(groups.items(), key=lambda kv: kv[1])
        verb = "push" if "stick" in top else "press"
        text = f"{n} phantom {verb if n == 1 else verb + 'es'} of {top} while the controller lay still"
        if len(groups) > 1:
            text += f", {len(phantoms) - n} more on other inputs"
        level = "bad" if len(phantoms) >= 5 or n >= 3 else "watch"
        out.append(Finding("phantom", level, text,
                           "Nobody was touching it: the controller lay perfectly still."))
    elif s.minutes >= 120:
        out.append(Finding("phantom", "good", "No phantom inputs"))
    stuck = [e for e in events if e["kind"] == "stuck"]
    if stuck:
        times = f" ({len(stuck)} times)" if len(stuck) > 1 else ""
        out.append(Finding("stuck", "watch", _event_text(stuck[-1]) + times))
    spikes = [e for e in events if e["kind"] == "spike"]
    if len(spikes) >= SPIKES_WATCH:
        out.append(Finding("spike", "bad" if len(spikes) >= 5 else "watch",
                           f"{_plural(len(spikes), 'stick spike')}",
                           "A one-report jump that snaps straight back is an electrical glitch, not a movement."))
    elif spikes:  # one or two blips in a month happen on healthy controllers: reassure, don't alarm
        out.append(Finding("spike", "good", f"Stick spikes: rare ({len(spikes)})",
                           "A one-report jump that snaps straight back. Only a pattern of them points at a fault."))
    return out
