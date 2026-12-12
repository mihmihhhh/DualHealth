"""Export a health report: one self-contained HTML file, a CSV of the per-minute data and (optionally) the summary as
JSON. Inline CSS and inline SVG only: no scripts, no fonts or images from anywhere. Written locally, nothing is sent.
The HTML reads well on paper (print stylesheet, no dark backgrounds).
"""

from __future__ import annotations

import csv
import html
import json
import os
import time
from datetime import datetime
from pathlib import Path

from ..storage.history import HistoryStore
from . import analysis
from .analysis import Summary

INK, MUTED, GRID = "#16181d", "#6b7280", "#e5e7eb"
GOOD, WATCH, BAD, ACCENT = "#1b9a5f", "#b7791f", "#d6393f", "#2f6bff"
LEVEL_COLOUR = {"good": GOOD, "watch": WATCH, "bad": BAD, "info": MUTED}
LEVEL_WORD = {"good": "OK", "watch": "Watch", "bad": "Check", "info": "Note"}  # colour is never the only cue

CSS = """
*{box-sizing:border-box}
body{margin:0;background:#fff;color:#16181d;font:15px/1.5 -apple-system,"Segoe UI",Helvetica,Arial,sans-serif}
main{max-width:820px;margin:0 auto;padding:40px 28px 56px}
h1{font-size:26px;font-weight:300;letter-spacing:.2px;margin:0 0 4px}
h2{font-size:12px;font-weight:600;letter-spacing:1.6px;text-transform:uppercase;color:#6b7280;margin:38px 0 12px}
.sub{color:#6b7280;margin:0 0 28px}
ul.find{list-style:none;margin:0;padding:0}
ul.find li{display:flex;gap:12px;padding:9px 0;border-bottom:1px solid #eceef1;break-inside:avoid}
ul.find .tag{flex:0 0 58px;font-size:11px;font-weight:600;letter-spacing:.8px;text-transform:uppercase;padding-top:3px}
ul.find .dot{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:6px}
ul.find .detail{display:block;color:#6b7280;font-size:13px}
table{border-collapse:collapse;width:100%;font-size:14px}
th{text-align:left;font-size:11px;font-weight:600;letter-spacing:1px;text-transform:uppercase;color:#6b7280;
padding:6px 8px 6px 0;border-bottom:1px solid #d1d5db}
td{padding:6px 8px 6px 0;border-bottom:1px solid #eceef1;font-variant-numeric:tabular-nums}
td.n,th.n{text-align:right;padding-right:12px}
figure{margin:0 0 6px;break-inside:avoid}
figcaption{font-size:13px;color:#6b7280;margin-top:4px}
svg{display:block;width:100%;height:auto;max-width:100%}
.note{color:#6b7280;font-size:13px}
footer{margin-top:44px;padding-top:14px;border-top:1px solid #eceef1;color:#6b7280;font-size:12px}
@page{margin:16mm}
@media print{main{padding:0;max-width:none}h2{margin-top:26px}}
"""


def esc(v) -> str:
    return html.escape(str(v), quote=True)


def default_name(cid: str, now: float | None = None) -> str:
    """'dualsense-health-4D5E6F-2026-12-12' (controller short id + date)."""
    day = time.strftime("%Y-%m-%d", time.localtime(now if now is not None else time.time()))
    return f"dualsense-health-{analysis.short_id(cid)}-{day}"


def _day(ts: float, long: bool = False) -> str:
    d = datetime.fromtimestamp(ts)
    return f"{d:%b} {d.year}" if long else f"{d.day} {d:%b}"


# ---------------------------------------------------------------------------------------------- SVG charts
W, H, ML, MR, MT, MB = 760, 210, 44, 12, 12, 28


def _frame(parts: list[str], xs: tuple[float, float], ymax: float, unit: str, ticks: int = 4) -> None:
    for k in range(ticks + 1):
        y = MT + (H - MT - MB) * (1 - k / ticks)
        v = ymax * k / ticks
        parts.append(f'<line x1="{ML}" x2="{W - MR}" y1="{y:.1f}" y2="{y:.1f}" stroke="{GRID}"/>')
        parts.append(f'<text x="{ML - 6}" y="{y + 4:.1f}" text-anchor="end" font-size="11" fill="{MUTED}">'
                     f'{v:g}{unit}</text>')
    long = xs[1] - xs[0] > 250 * 86400  # a year-long chart needs the year on its axis
    for ts, anchor, x in ((xs[0], "start", ML), (xs[1], "end", W - MR)):
        parts.append(f'<text x="{x}" y="{H - 8}" text-anchor="{anchor}" font-size="11" fill="{MUTED}">'
                     f'{_day(ts, long)}</text>')


def _svg(parts: list[str], label: str) -> str:
    return (f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="{esc(label)}" xmlns="http://www.w3.org/2000/svg">'
            + "".join(parts) + "</svg>")


def _empty_chart(text: str) -> str:
    return (f'<svg viewBox="0 0 {W} 70" role="img" aria-label="{esc(text)}" xmlns="http://www.w3.org/2000/svg">'
            f'<text x="{W / 2}" y="40" text-anchor="middle" font-size="13" fill="{MUTED}">{esc(text)}</text></svg>')


def drift_chart(s: Summary) -> str:
    series = [(st, st.points) for st in s.sticks if len(st.points) >= 2]
    if not series:
        return _empty_chart("Not enough rest data yet for a drift chart")
    all_ts = [p.ts for _, pts in series for p in pts]
    t0, t1 = min(all_ts), max(all_ts)
    ymax = max(10.0, max(p.offset for _, pts in series for p in pts) * 1.2)
    ymax = float(int(ymax / 2 + 1) * 2)
    plot_w, plot_h = W - ML - MR, H - MT - MB
    px = lambda t: ML + (plot_w * (t - t0) / (t1 - t0) if t1 > t0 else plot_w / 2)  # noqa: E731
    py = lambda v: MT + plot_h * (1 - v / ymax)  # noqa: E731
    parts: list[str] = []
    for lo, hi, col in ((0, analysis.REST_OK, GOOD), (analysis.REST_OK, analysis.REST_BAD, WATCH),
                        (analysis.REST_BAD, ymax, BAD)):
        top, bottom = py(min(hi, ymax)), py(lo)
        parts.append(f'<rect x="{ML}" y="{top:.1f}" width="{plot_w}" height="{bottom - top:.1f}" fill="{col}" '
                     'opacity="0.07"/>')
    _frame(parts, (t0, t1), ymax, "%")
    for st, pts in series:
        col = INK if st.side == "left" else ACCENT
        dash = "" if st.side == "left" else ' stroke-dasharray="6 3"'
        path = " ".join(f"{'M' if i == 0 else 'L'}{px(p.ts):.1f},{py(p.offset):.1f}" for i, p in enumerate(pts))
        parts.append(f'<path d="{path}" fill="none" stroke="{col}" stroke-width="2"{dash}/>')
        parts.extend(f'<circle cx="{px(p.ts):.1f}" cy="{py(p.offset):.1f}" r="2.6" fill="{col}"/>' for p in pts)
    lx = ML + 8
    for st, _ in series:
        col = INK if st.side == "left" else ACCENT
        dash = "" if st.side == "left" else ' stroke-dasharray="6 3"'
        parts.append(f'<line x1="{lx}" x2="{lx + 22}" y1="{MT + 10}" y2="{MT + 10}" stroke="{col}" '
                     f'stroke-width="2"{dash}/>')
        parts.append(f'<text x="{lx + 28}" y="{MT + 14}" font-size="12" fill="{INK}">{esc(st.name)}</text>')
        lx += 130
    return _svg(parts, "Distance of each stick's resting position from centre, over time")


def usage_chart(s: Summary) -> str:
    if not s.usage:
        return _empty_chart("No use recorded in this period")
    ymax = max(1.0, max(u.connected_h for u in s.usage))
    ymax = float(int(ymax) + 1)
    n = len(s.usage)
    plot_w, plot_h = W - ML - MR, H - MT - MB
    slot = plot_w / max(n, 1)
    bw = max(2.0, min(26.0, slot * 0.62))
    parts: list[str] = []
    _frame(parts, (s.usage[0].ts, s.usage[-1].ts), ymax, " h")
    for i, u in enumerate(s.usage):
        x = ML + slot * (i + 0.5) - bw / 2
        for v, col, op in ((u.connected_h, ACCENT, 0.28), (u.hand_h, ACCENT, 1.0)):
            h = plot_h * v / ymax
            parts.append(f'<rect x="{x:.1f}" y="{MT + plot_h - h:.1f}" width="{bw:.1f}" height="{h:.1f}" '
                         f'fill="{col}" opacity="{op}" rx="1.5"/>')
    return _svg(parts, "Hours the controller was connected (light) and in hand (solid) per "
                + ("week" if s.bucket == "week" else "day"))


def battery_chart(s: Summary) -> str:
    runs = s.battery.runs
    if len(runs) < 2:
        return _empty_chart("Not enough battery runs yet")
    ymax = float(int(max(r.hours for r in runs) * 1.15) + 1)
    n = len(runs)
    plot_w, plot_h = W - ML - MR, H - MT - MB
    slot = plot_w / n
    bw = max(3.0, min(26.0, slot * 0.62))
    parts: list[str] = []
    _frame(parts, (runs[0].ts, runs[-1].ts), ymax, " h")
    for i, r in enumerate(runs):
        x = ML + slot * (i + 0.5) - bw / 2
        h = plot_h * r.hours / ymax
        op = 1.0 if r.confidence in ("high", "measured") or r.complete else 0.55 if r.confidence == "medium" else 0.3
        parts.append(f'<rect x="{x:.1f}" y="{MT + plot_h - h:.1f}" width="{bw:.1f}" height="{h:.1f}" '
                     f'fill="{ACCENT}" opacity="{op}" rx="1.5"/>')
    if s.battery.baseline_h:
        y = MT + plot_h * (1 - s.battery.baseline_h / ymax)
        parts.append(f'<line x1="{ML}" x2="{W - MR}" y1="{y:.1f}" y2="{y:.1f}" stroke="{INK}" stroke-dasharray="4 4"/>')
        parts.append(f'<text x="{W - MR}" y="{y - 4:.1f}" text-anchor="end" font-size="11" fill="{INK}">'
                     f'starting level {s.battery.baseline_h:g} h</text>')
    return _svg(parts, "Estimated battery runtime per run")


# ---------------------------------------------------------------------------------------------- HTML
def _table(head: list[tuple[str, bool]], rows: list[list[str]]) -> str:
    th = "".join(f'<th class="{"n" if num else ""}">{esc(t)}</th>' for t, num in head)
    body = "".join("<tr>" + "".join(f'<td class="{"n" if head[i][1] else ""}">{c}</td>' for i, c in enumerate(r))
                   + "</tr>" for r in rows)
    return f"<table><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table>"


def build_html(s: Summary, now: float | None = None) -> str:
    now = now if now is not None else time.time()
    period = analysis.PERIOD_LABELS.get(s.period, s.period)
    parts = [
        '<!doctype html><html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        f"<title>DualSense health report · {esc(s.short_id)}</title><style>{CSS}</style></head><body><main>",
        "<h1>DualSense health report</h1>",
        f'<p class="sub">Controller …{esc(s.short_id)} · {esc(period.lower())} · made '
        f"{esc(time.strftime('%d %b %Y %H:%M', time.localtime(now)))}</p>",
    ]
    if s.empty:
        parts.append('<p class="note">No history recorded yet. Turn on background tracking in Settings, or keep the '
                     "app open while you play.</p>")
    else:
        parts.append("<h2>Summary</h2><ul class=\"find\">")
        for f in s.findings:
            col = LEVEL_COLOUR.get(f.level, MUTED)
            parts.append(f'<li><span class="tag" style="color:{col}"><span class="dot" style="background:{col}"></span>'
                         f'{LEVEL_WORD.get(f.level, "Note")}</span><span>{esc(f.text)}'
                         + (f'<span class="detail">{esc(f.detail)}</span>' if f.detail else "") + "</span></li>")
        parts.append("</ul>")
        first = _day(s.first_ts) if s.first_ts else "-"
        last = _day(s.last_ts) if s.last_ts else "-"
        parts.append(f'<p class="note">{s.minutes:,} minutes recorded on {s.days} days ({esc(first)} to {esc(last)}): '
                     f"{s.connected_h:.1f} h connected, {s.hand_h:.1f} h in hand.</p>")

        parts.append("<h2>Stick drift</h2>")
        parts.append(f"<figure>{drift_chart(s)}<figcaption>How far each stick rests from centre (median per "
                     f"{'week' if s.bucket == 'week' else 'day'}). Green: hidden by typical game deadzones (under "
                     f"{analysis.REST_OK:g}%). Yellow: slight. Red: over {analysis.REST_BAD:g}%.</figcaption></figure>")
        rows = []
        for st in s.sticks:
            rows.append([esc(st.name), f"{st.current:.1f}%" if st.current is not None else "-",
                         f"{st.baseline:.1f}%" if st.baseline is not None else "-",
                         f"{st.spread:g}" if st.spread is not None else "-", f"{st.rest_minutes:,}",
                         esc(st.headline.split(': ', 1)[-1] if ': ' in st.headline else st.headline)])
        parts.append(_table([("Stick", False), ("Now", True), ("Start", True), ("Spread", True), ("Rest min", True),
                             ("Verdict", False)], rows))

        parts.append("<h2>Buttons</h2>")
        if s.buttons:
            parts.append(_table([("Button", False), ("Presses", True), ("Bounces", True), ("Too short", True),
                                 ("Status", False)],
                                [[esc(b.name), f"{b.presses:,}", str(b.chatter), str(b.short),
                                  LEVEL_WORD[b.level]] for b in s.buttons]))
            parts.append('<p class="note">A bounce is a re-press within 15 ms; too short means a press under 5 ms. '
                         "A few in thousands of presses is normal.</p>")
        else:
            parts.append('<p class="note">No presses recorded in this period.</p>')

        parts.append("<h2>Phantom inputs and glitches</h2>")
        if s.events:
            parts.append(_table([("When", False), ("Kind", False), ("What", False)],
                                [[esc(e.when), esc(e.kind), esc(e.text)] for e in s.events[:60]]))
            if len(s.events) > 60:
                parts.append(f'<p class="note">Showing the latest 60 of {len(s.events)}.</p>')
        else:
            parts.append('<p class="note">None recorded.</p>')

        parts.append("<h2>Battery</h2>")
        parts.append(f"<figure>{battery_chart(s)}<figcaption>Estimated runtime of a full charge, per discharge run "
                     "(fainter bars cover fewer steps, so they are rougher).</figcaption></figure>")
        b = s.battery
        parts.append(f'<p class="note">{esc(b.headline)}.'
                     + (f" Starting level {b.baseline_h:g} h, recent {b.recent_h:g} h." if b.baseline_h else "")
                     + "</p>")

        parts.append("<h2>Use</h2>")
        parts.append(f"<figure>{usage_chart(s)}<figcaption>Hours connected (light) and in hand (solid) per "
                     f"{'week' if s.bucket == 'week' else 'day'}.</figcaption></figure>")
        if s.reports:
            parts.append(f'<p class="note">{s.dropped:,} of {s.reports + s.dropped:,} reports missing '
                         f"({s.dropped_pct:g}%).</p>")
    if s.skipped_rows:
        parts.append(f'<p class="note">{s.skipped_rows} unreadable records were skipped.</p>')
    parts.append("<footer>Made on this computer by DualSense Health. Nothing was sent anywhere. "
                 "The CSV next to this file holds the per-minute data.</footer></main></body></html>")
    return "".join(parts)


# ---------------------------------------------------------------------------------------------- CSV
def csv_header(extra_buttons: list[str] | None = None) -> list[str]:
    buttons = list(analysis.BUTTON_NAMES) + sorted(set(extra_buttons or []) - set(analysis.BUTTON_NAMES))
    cols = ["time", "unix_time", "seconds", "transport", "reports", "dropped", "battery_level", "charging", "moving"]
    for side in ("left", "right"):
        cols += [f"{side}_rest_x", f"{side}_rest_y", f"{side}_rest_samples", f"{side}_rest_iqr",
                 f"{side}_min_x", f"{side}_max_x", f"{side}_min_y", f"{side}_max_y"]
    cols += ["l2_max", "r2_max", "spikes"]
    for kind in ("presses", "bounces", "too_short"):
        cols += [f"{kind}_{b}" for b in buttons]
    return cols


def _cell(v):
    return "" if v is None else v


def write_csv(store: HistoryStore, cid: str, path: Path, since: float = 0.0, until: float | None = None) -> int:
    """Per-minute data, one row per recorded minute (streamed). Returns the number of rows written."""
    names = [k for k in analysis.BUTTON_NAMES]
    n = 0
    tmp = path.with_name(path.name + ".part")
    with tmp.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(csv_header())
        for row in analysis.iter_minutes(store, cid, since, until):
            d = row.data
            rest = d.get("rest") if isinstance(d.get("rest"), list) else []
            reach = d.get("reach") if isinstance(d.get("reach"), list) else []
            rest += [None] * (2 - len(rest))
            reach += [None] * (2 - len(reach))
            out = [time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(row.ts)), round(row.ts, 1), round(row.dur_s),
                   _cell(d.get("transport")), _cell(d.get("reports")), _cell(d.get("dropped")),
                   _cell(d.get("battery")), _cell(d.get("charging")), _cell(d.get("moving"))]
            for r, rc in zip(rest[:2], reach[:2], strict=True):
                r = r if isinstance(r, dict) else {}
                rc = rc if isinstance(rc, list) and len(rc) == 4 else [None] * 4
                out += [_cell(r.get("x")), _cell(r.get("y")), _cell(r.get("n")), _cell(r.get("iqr")), *map(_cell, rc)]
            trig = d.get("trig_max") if isinstance(d.get("trig_max"), list) and len(d["trig_max"]) == 2 else [None] * 2
            out += [*map(_cell, trig), _cell(d.get("spikes"))]
            for key in ("presses", "chatter", "short"):
                src = d.get(key) if isinstance(d.get(key), dict) else {}
                out += [src.get(b, 0) for b in names]
            w.writerow(out)
            n += 1
    os.replace(tmp, path)
    return n


# ---------------------------------------------------------------------------------------------- entry point
def write_report(store: HistoryStore, cid: str, html_path: Path, period: str = "30d", *, csv_too: bool = True,
                 json_too: bool = False, now: float | None = None, summary: Summary | None = None) -> list[Path]:
    """Write <name>.html (+ <name>.csv, + <name>.json) next to each other. Returns the files written."""
    now = now if now is not None else time.time()
    html_path = Path(html_path)
    html_path.parent.mkdir(parents=True, exist_ok=True)
    s = summary or analysis.analyse(store, cid, period, now)
    written = []
    tmp = html_path.with_name(html_path.name + ".part")
    tmp.write_text(build_html(s, now), encoding="utf-8")
    os.replace(tmp, html_path)
    written.append(html_path)
    if csv_too:
        csv_path = html_path.with_suffix(".csv")
        write_csv(store, cid, csv_path, s.since, now + 3600)
        written.append(csv_path)
    if json_too:
        json_path = html_path.with_suffix(".json")
        json_path.write_text(json.dumps(s.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
        written.append(json_path)
    return written
