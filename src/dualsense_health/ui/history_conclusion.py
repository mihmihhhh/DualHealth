"""The one calm line at the top of History: what all of it adds up to (owner, 2026-12-14: "Controller is playable:
these don't affect normal play", when true).

It must NEVER give a false all-clear and never a false alarm. So it is a pure function (no Qt, no database), built the
way the games check was: every branch has a fake scenario and a trap in tests/test_history_conclusion.py.

Evidence, both of which count (History's own verdicts are fresher than the hourly issue record, the record remembers
what a test found and History has since forgotten):
    - the controller's open issues (health/issues.py), each at the level it DISPLAYS at (issue_advice.display_level:
      "Worth a look" or "Needs attention"), and "quiet" when not seen for QUIET_DAYS;
    - History's current verdicts for the period on screen (analysis.Summary, via issues.from_summary).

The line, in the order it is decided (the first that applies):
    away         the controller is not connected: it shows what was recorded and claims nothing about it.
    nothing      no data and nothing noted: no line (the page already says "No history yet").
    attention    something open may affect play (display level bad, seen lately), or a fixed problem came back.
    unconfirmed  an old problem that may affect play has not been seen lately: neither alarm nor all-clear; run its
                 check again. (A person may have fixed it without a test saying so.)
    playable     everything open is mild and seen lately: "Controller is playable: these don't affect normal play."
    quiet        only old mild issues remain: nothing new lately.
    early        nothing wrong, but too little data (or a stick not yet judged) to call it healthy.
    healthy      enough data, both sticks judged good, nothing open: "Controller looks healthy".
The claim "playable" or "healthy" is only ever made on those grounds, never from silence.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from ..health import issues as issue_log
from ..i18n import tr, trn
from . import issue_advice


@dataclass(frozen=True)
class Conclusion:
    kind: str  # away | attention | unconfirmed | playable | quiet | early | healthy
    text: str
    level: str  # the dot: good | watch | bad | info


@dataclass
class _Item:
    key: str
    level: str  # the display level: watch | bad
    quiet: bool = False  # open, but not seen for QUIET_DAYS
    returned: bool = False  # it had been fixed and came back


def _returned(issue) -> bool:
    return issue.active and any(e.get("what") == "returned" for e in issue.log)


def collect(summary, items, now: float) -> dict[str, _Item]:
    """Everything open or currently found, one entry per key, at its display level."""
    out: dict[str, _Item] = {}
    for i in items or ():
        if not i.active:
            continue
        out[i.key] = _Item(i.key, issue_advice.for_issue(i), i.quiet(now), _returned(i))
    if summary is not None and not summary.empty:
        problems, _fine = issue_log.from_summary(summary)
        for key, level, _title, _detail in problems:  # History says it now: it is current evidence, never "quiet"
            shown = issue_advice.display_level(key, level, source="tracking")
            old = out.get(key)
            if old is None:
                out[key] = _Item(key, shown)
            else:
                old.quiet = False
                if issue_log.RANK[shown] > issue_log.RANK[old.level]:
                    old.level = shown
    return out


def _judged(summary) -> bool:
    """Enough data to call the controller healthy: not thin, and every stick has a verdict, and it is good."""
    return bool(summary is not None and not summary.empty and not summary.thin and summary.sticks
                and all(st.level == "good" for st in summary.sticks))


def conclude(summary, items, *, connected: bool, cid: str | None = None, now: float | None = None) -> Conclusion | None:
    """The line to show, or None for no line. `summary` is analysis.Summary (or None), `items` the controller's known
    issues (health.issues.known), `connected` whether a controller is plugged in, `cid` the connected controller's id
    (a summary of ANOTHER controller, which History falls back to, is not this one's and says nothing about it)."""
    now = now or time.time()
    if summary is not None and cid and summary.controller_id != cid:
        summary = None
    have = {k: v for k, v in collect(summary, items, now).items()}
    nothing = (summary is None or summary.empty) and not have
    if not connected:
        if nothing:
            return None
        return Conclusion("away", tr("Controller not connected. This shows what was recorded."), "info")
    attention = [v for v in have.values() if v.level == "bad" and not v.quiet]
    unconfirmed = [v for v in have.values() if v.level == "bad" and v.quiet]
    mild = [v for v in have.values() if v.level == "watch" and not v.quiet]
    quiet = [v for v in have.values() if v.quiet]
    if attention:
        if any(v.returned for v in attention):
            return Conclusion("attention", tr("Something fixed earlier has come back, and it may affect play. "
                                              "See Known issues."), "bad")
        return Conclusion("attention", trn("{n} issue may affect play. See Known issues.",
                                           "{n} issues may affect play. See Known issues.", len(attention)), "bad")
    if unconfirmed:
        return Conclusion("unconfirmed", trn("An earlier issue has not been seen lately. Run its check again to "
                                             "confirm.", "{n} earlier issues have not been seen lately. Run their "
                                             "checks again to confirm.", len(unconfirmed)), "info")
    if mild:
        if any(v.returned for v in mild):
            return Conclusion("playable", tr("Something fixed earlier has come back. It doesn't affect normal play, "
                                             "but keep an eye on it."), "watch")
        return Conclusion("playable", trn("Controller is playable: this doesn't affect normal play.",
                                          "Controller is playable: these don't affect normal play.", len(mild)),
                          "watch")
    if quiet:
        return Conclusion("quiet", trn("Nothing new lately. A small earlier issue has not been seen for a while.",
                                       "Nothing new lately. {n} small earlier issues have not been seen for a while.",
                                       len(quiet)), "info")
    if nothing:
        return None
    if _judged(summary):
        return Conclusion("healthy", tr("Controller looks healthy: nothing needs attention."), "good")
    return Conclusion("early", tr("Nothing wrong so far, but there isn't enough data yet to be sure."), "info")


__all__ = ["Conclusion", "collect", "conclude"]
