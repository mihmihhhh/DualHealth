"""Known issues: a lasting, dated record of what is wrong with ONE controller (owner's idea, 2026-12-13).

History's verdicts are recalculated from a time window each time they are shown, and the page tests keep their
results only on screen. This keeps what was found, per controller (its MAC address, as everywhere in History):

- when it was first noticed and by which test, every later change (worse, better, confirmed by another test), when it
  was last seen, and when a test showed it fixed;
- so a person can see "L1 started bouncing on 13 Dec during play, confirmed by the bounce test", instead of being
  surprised by it later, and a second controller never inherits the first one's issues.

Every source feeds it the same way: `note()` for a problem (level watch or bad), `passed()` when a test that measures
the same thing comes out good. Keys name the part, e.g. "button:l1:bounce", "stick:left:drift" (see KEYS). The
background tracker and the app feed it from History's own verdicts (`sync_history`); Checkup and the internal check
from their results; the page tests from theirs. Nothing here raises into the caller: a health log must never break a
test (`note_quietly` / `passed_quietly`).

The screens (a "Known issues" part of History) are the Mac UI session's; `known()` gives them everything to show.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field

from ..i18n import mark, tr, trn

LEVELS = ("watch", "bad")
RANK = {"good": 0, "info": 0, "watch": 1, "bad": 2}
ACTIVE, RESOLVED = "active", "resolved"
QUIET_DAYS = 14  # not seen for this long while still open: the screen can say "not seen lately"

# What a source is called in the log, in plain words (the screen may show it).
SOURCES = {  # the words are translated where shown (tr(SOURCES[source]))
    "tracking": mark("during play"),
    "checkup": mark("Checkup"),
    "internal": mark("the internal check"),
    "buttons_test": mark("the bounce test"),
    "sticks_test": mark("the stick check"),
    "calibration": mark("a calibration"),
    "triggers_test": mark("the trigger test"),
    "haptics_test": mark("the haptics check"),
    "sound_test": mark("the sound test"),
    "lights_test": mark("the light test"),
    "touch_motion_test": mark("the touch and motion check"),
}


@dataclass
class Issue:
    key: str
    title: str
    level: str
    status: str
    first_seen: float
    last_seen: float
    resolved: float | None = None
    times: int = 0
    source: str = ""
    detail: str = ""
    log: list[dict] = field(default_factory=list)

    @property
    def active(self) -> bool:
        return self.status == ACTIVE

    def quiet(self, now: float | None = None) -> bool:
        """Still open, but not seen for QUIET_DAYS: worth saying so rather than sounding current."""
        return self.active and (now or time.time()) - self.last_seen >= QUIET_DAYS * 86400

    def first_source(self) -> str:
        return self.log[0]["source"] if self.log else self.source


def _as_issue(row: dict, log: list[dict]) -> Issue:
    return Issue(**{k: row[k] for k in ("key", "title", "level", "status", "first_seen", "last_seen", "resolved")},
                 times=int(row.get("times") or 0), source=row.get("source") or "", detail=row.get("detail") or "",
                 log=log)


# ------------------------------------------------------------------------------------------ writes
_lock = threading.Lock()  # the tracker's sync thread and a page test can write the same issue at once


def note(store, cid: str, key: str, level: str, title: str, detail: str = "", source: str = "",
         now: float | None = None) -> str:
    """Record a problem. Returns what happened: noticed | returned | worse | better | confirmed | seen."""
    if level not in LEVELS:
        raise ValueError(f"an issue is watch or bad, not {level!r}")
    now = now or time.time()
    with _lock:
        row = store.issue(cid, key)
        if row is None:
            what = "noticed"
            row = {"key": key, "first_seen": now, "times": 0}
        elif row["status"] != ACTIVE:
            what = "returned"
        elif RANK[level] > RANK.get(row["level"], 0):
            what = "worse"
        elif RANK[level] < RANK.get(row["level"], 0):
            what = "better"
        elif source and source != row.get("source"):
            what = "confirmed"  # another test saw the same thing: worth its own line
        else:
            what = "seen"
        row.update(title=title, level=level, status=ACTIVE, last_seen=now, resolved=None,
                   times=int(row.get("times") or 0) + 1, source=source, detail=detail)
        store.save_issue(cid, row)
        if what != "seen":  # an hourly re-check that finds the same thing only moves "last seen"
            store.add_issue_log(cid, key, now, what, level, source, title)
    return what


def passed(store, cid: str, key: str, source: str = "", text: str = "", now: float | None = None) -> bool:
    """A test that measures the same thing came out good: an open issue is marked resolved (it stays in the
    record, with its dates). Returns True if something was resolved."""
    now = now or time.time()
    with _lock:
        row = store.issue(cid, key)
        if row is None or row["status"] != ACTIVE:
            return False
        row.update(status=RESOLVED, resolved=now)
        store.save_issue(cid, row)
        store.add_issue_log(cid, key, now, "resolved", "good", source, text or row["title"])
    return True


def note_quietly(*args, **kwargs) -> str:
    try:
        return note(*args, **kwargs)
    except Exception:  # noqa: BLE001 - a health log must never break the test that feeds it
        return ""


def passed_quietly(*args, **kwargs) -> bool:
    try:
        return passed(*args, **kwargs)
    except Exception:  # noqa: BLE001
        return False


# ------------------------------------------------------------------------------------------ reads
def known(store, cid: str) -> list[Issue]:
    """Everything recorded for this controller: open issues first (bad before watch, newest first), then the
    resolved ones (most recently fixed first). Each with its dated log."""
    logs: dict[str, list[dict]] = {}
    for entry in store.issue_log(cid):
        logs.setdefault(entry["key"], []).append(entry)
    out = [_as_issue(r, logs.get(r["key"], [])) for r in store.issues(cid)]
    open_ = sorted((i for i in out if i.active), key=lambda i: (-RANK.get(i.level, 0), -i.last_seen))
    done = sorted((i for i in out if not i.active), key=lambda i: -(i.resolved or 0))
    return open_ + done


def open_count(store, cid: str) -> int:
    return sum(1 for r in store.issues(cid) if r["status"] == ACTIVE)


# ------------------------------------------------------------------------------------------ from History's verdicts
def from_summary(s) -> tuple[list[tuple[str, str, str, str]], list[str]]:
    """History's verdicts (health/analysis.Summary) as (key, level, title, detail) problems, plus the keys they show
    as fine. Only what the background record itself measures: Checkup and the internal check feed their own."""
    problems: list[tuple[str, str, str, str]] = []
    fine: list[str] = []
    if s.empty:
        return problems, fine
    for st in s.sticks:
        key = f"stick:{st.side}:drift"
        if st.level in LEVELS:
            problems.append((key, st.level, st.headline, " ".join(st.details)))
        elif st.level == "good":
            fine.append(key)
    for b in s.buttons:
        key = f"button:{b.key}:bounce"
        if b.level in LEVELS:
            bits = ([trn("{n} bounce in {presses} presses", "{n} bounces in {presses} presses", b.chatter,
                         presses=b.presses)] if b.chatter else [])
            if b.short:
                bits.append(trn("{n} impossibly short press", "{n} impossibly short presses", b.short))
            problems.append((key, b.level, tr("{name} is bouncing", name=b.name), ", ".join(bits)))
        elif b.presses >= 200:  # enough clean presses to call it fine
            fine.append(key)
    for f in s.findings:
        if f.key not in ("phantom", "stuck", "spike", "signal", "battery", "impact"):
            continue  # sticks and buttons above; internal / checkup come from those tests themselves
        if f.level in LEVELS:
            problems.append((f.key, f.level, f.text, f.detail))
        elif f.level == "good":
            fine.append(f.key)
    return problems, fine


def sync_history(store, cid: str, now: float | None = None) -> int:
    """Bring the issue record in line with History's current verdicts for this controller (30 days). Returns how
    many issues were noticed, changed or resolved. Called hourly by whoever records (app or tracker)."""
    from . import analysis

    now = now or time.time()
    s = analysis.analyse(store, cid, "30d", now)
    problems, fine = from_summary(s)
    # An issue a test marked resolved comes back only on evidence from AFTER the fix: the 30-day window still holds
    # the old bounces / drift, which must not reopen it an hour later.
    resolved = {r["key"]: r["resolved"] for r in store.issues(cid) if r["status"] != ACTIVE and r["resolved"]}
    later: dict[float, set[str]] = {}
    for key, *_ in problems:
        if key in resolved:
            when = resolved[key]
            if when not in later:
                later[when] = {p[0] for p in from_summary(analysis.analyse(store, cid, "30d", now, since=when))[0]}
    problems = [p for p in problems if p[0] not in resolved or p[0] in later[resolved[p[0]]]]
    changed = 0
    for key, level, title, detail in problems:
        changed += note(store, cid, key, level, title, detail, "tracking", now) != "seen"
    for key in fine:
        changed += passed(store, cid, key, "tracking", "", now)
    return changed


# ------------------------------------------------------------------------------------------ from Checkup / internals
def from_internal(report: dict) -> tuple[list[tuple[str, str, str, str]], list[str]]:
    """The internal check's rows (diagnostics/internals.InternalReport.to_dict)."""
    problems, fine = [], []
    for c in report.get("checks") or []:
        key = f"internal:{c.get('key')}"
        verdict = c.get("verdict")
        if verdict in LEVELS:
            title = tr("{name}: {result}", name=c.get("name", tr("Internal check")), result=c.get("result", ""))
            problems.append((key, verdict, title.strip(": "), str(c.get("detail") or "")))
        elif verdict == "good":
            fine.append(key)
    return problems, fine


def from_checkup(result: dict) -> tuple[list[tuple[str, str, str, str]], list[str]]:
    """Checkup's items (diagnostics/checkup.Result.to_dict: kind, name, verdict, result, detail)."""
    problems, fine = [], []
    for it in result.get("items") or []:
        key = f"checkup:{it.get('kind')}"
        verdict = it.get("verdict")
        if verdict in LEVELS:
            title = tr("{name}: {result}", name=it.get("name", tr("Checkup")), result=it.get("result", "")).strip(": ")
            problems.append((key, verdict, title, str(it.get("detail") or it.get("cause_note") or "")))
        elif verdict == "good":
            fine.append(key)
    return problems, fine


def record(store, cid: str, found: tuple[list, list], source: str, now: float | None = None) -> None:
    """Write one test's problems and passes. Never raises."""
    problems, fine = found
    for key, level, title, detail in problems:
        note_quietly(store, cid, key, level, title, detail, source, now)
    for key in fine:
        passed_quietly(store, cid, key, source, "", now)


# ------------------------------------------------------------------------------------------ from the app's tests
def _with_store(hub, fn) -> None:
    """Open History for the connected controller, run fn(store, cid), close. Never raises; nothing without a
    controller (the issue belongs to a controller, never to "whatever was plugged in")."""
    info = getattr(hub, "info", None)
    cid = getattr(info, "mac", None)
    if not cid:
        return
    try:
        from ..storage.history import HistoryStore

        store = HistoryStore()
        try:
            fn(store, cid)
        finally:
            store.close()
    except Exception:  # noqa: BLE001 - a health log must never break the test that feeds it
        pass


def report_problem(hub, key: str, level: str, title: str, detail: str = "", source: str = "") -> None:
    """A page test found a problem on the connected controller."""
    _with_store(hub, lambda store, cid: note_quietly(store, cid, key, level, title, detail, source))


def report_pass(hub, key: str, source: str = "", text: str = "") -> None:
    """A page test measured this and it was fine: resolves an open issue of the connected controller."""
    _with_store(hub, lambda store, cid: passed_quietly(store, cid, key, source, text))


def report_result(hub, key: str, verdict: str, title: str, detail: str = "", source: str = "") -> None:
    """One call for a page test's verdict: watch/bad note a problem, good resolves, anything else is ignored."""
    if verdict in LEVELS:
        report_problem(hub, key, verdict, title, detail, source)
    elif verdict == "good":
        report_pass(hub, key, source, title)


def report_found(hub, found: tuple[list, list], source: str) -> None:
    """A whole result (Checkup, the internal check) for the connected controller."""
    _with_store(hub, lambda store, cid: record(store, cid, found, source))
