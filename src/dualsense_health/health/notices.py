"""In-app health notices: one quiet line at the top of the window when something has got WORSE. Never OS
notifications, never a list.

Noise rules (owner, 2026-12-12: "careful not to make too much information"):
- Only watch/bad findings, never "good" or "not enough data", and nothing while the history is thin.
- A finding notifies once. It comes back only if its level rises (watch → bad). Event kinds (phantom, stuck, spike)
  come back only for NEW events, and at most once a day.
- A single stick spike is an electrical blip, not news: spikes notify only when they become "bad".
- Many pending notices still make ONE line: the most serious one, plus "· 2 more" that leads to History.
- Dismissing (×) or opening History acknowledges everything that was showing.
"""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path

from ..i18n import tr, trn
from ..storage.paths import data_dir
from .analysis import ORDER, Summary

EVENT_KINDS = ("phantom", "stuck", "spike", "impact")
EVENT_REPEAT_S = 24 * 3600
MAX_TITLE = 56


@dataclass(frozen=True)
class Notice:
    key: str  # stable: left, right, button:Cross, battery, signal, phantom, stuck, spike
    level: str  # watch | bad
    title: str  # one short sentence, no detail
    stamp: float = 0.0  # event kinds: newest event time


def _short(text: str) -> str:
    """First clause only; a notice is a headline, the History screen has the detail."""
    first = text.split(", ")[0].strip()
    if len(first) <= MAX_TITLE:
        return first
    return first[: MAX_TITLE - 1].rsplit(" ", 1)[0] + "…"


def _event_title(kind: str, text: str, facts: dict | None = None) -> str:
    """'2 phantom presses of Circle while …' → 'Circle pressed itself 2 times'. The finding's `facts` carry the
    names and counts in the language shown; only a finding built without them (older tests, English) is read from
    its English text."""
    facts = facts or {}
    if kind == "phantom":
        if facts.get("who"):
            n, who, stick = int(facts.get("n", 1)), str(facts["who"]), bool(facts.get("stick"))
        else:
            m = re.match(r"(\d+) phantom (press|presses|push|pushes) of (.+?) while", text)
            if not m:
                return _short(text)
            n, who, stick = int(m.group(1)), m.group(3), m.group(2).startswith("push")
        if stick:
            return (trn("{who} moved by itself {n} time", "{who} moved by itself {n} times", n, who=who)
                    if n > 1 else tr("{who} moved by itself", who=who))
        return (trn("{who} pressed itself {n} time", "{who} pressed itself {n} times", n, who=who)
                if n > 1 else tr("{who} pressed itself", who=who))
    if kind == "stuck":
        if facts.get("button"):
            title = tr("{button} stayed down for {duration}", button=facts["button"],
                       duration=facts.get("duration", ""))
            if int(facts.get("times", 1)) > 1:
                title = tr("{text} ({n} times)", text=title, n=int(facts["times"]))
            return _short(title)
        return _short(text.replace(" while idle", "").replace("held down", "stayed down"))
    if kind == "impact":
        if "after" in facts:
            after, which, dropped = bool(facts["after"]), str(facts.get("which", "")), bool(facts.get("drops"))
        else:
            after = text.startswith("After the knock")
            which = next((k for k, words in (("left", "left stick"), ("right", "right stick"), ("phantom", "phantom"),
                                             ("internal", "internal")) if words in text.lower()), "")
            dropped = "drop" in text
        if after:
            if which == "left":
                return tr("Left stick got worse after a knock")
            if which == "right":
                return tr("Right stick got worse after a knock")
            if which == "phantom":
                return tr("Phantom inputs started after a knock")
            if which == "internal":
                return tr("Internals got worse after a knock")
            return tr("Something got worse after a knock")
        return tr("The controller was dropped") if dropped else tr("The controller took a hard knock")
    return _short(text)


def candidates(s: Summary) -> list[Notice]:
    if s.empty or s.thin:
        return []
    newest = {}
    for e in s.events:  # newest first
        newest.setdefault(e.kind, e.ts)
    out: list[Notice] = []
    for f in s.findings:
        if f.level not in ("watch", "bad"):
            continue
        if f.key in ("left", "right"):
            st = next((x for x in s.sticks if x.side == f.key), None)
            left = f.key == "left"
            if st is not None and st.trend == "worse":
                title = tr("Left stick drift is getting worse") if left else tr("Right stick drift is getting worse")
            elif st is not None and st.current is not None:
                title = (tr("Left stick rests {pct:.0f}% off centre", pct=st.current) if left
                         else tr("Right stick rests {pct:.0f}% off centre", pct=st.current))
            else:
                title = _short(f.text)
            out.append(Notice(f.key, f.level, title))
        elif f.key == "buttons":
            name = str(f.facts.get("button") or f.text.split(":")[0])
            bouncing = f.facts["bouncing"] if "bouncing" in f.facts else "bounce" in f.text
            title = tr("{name} button is bouncing", name=name) if bouncing else tr("{name} button misfires", name=name)
            out.append(Notice(f"button:{f.facts.get('button_en') or name}", f.level, title))
        elif f.key in EVENT_KINDS:
            if f.key == "spike" and f.level != "bad":
                continue
            out.append(Notice(f.key, f.level, _event_title(f.key, f.text, f.facts), newest.get(f.key, 0.0)))
        elif f.key == "battery":
            b = s.battery
            if b.baseline_h and b.recent_h:
                out.append(Notice("battery", f.level, tr("Battery now lasts {recent:.1f} h, down from {base:.1f} h",
                                                         recent=b.recent_h, base=b.baseline_h)))
        elif f.key == "signal":
            out.append(Notice(f.key, f.level, _short(f.text)))
        elif f.key == "internal":
            if f.level in ("watch", "bad"):
                out.append(Notice("internal", f.level, _short(str(f.facts.get("headline") or f.text.split(" (")[0]))))
    return out


# ---------------------------------------------------------------------------------------------- seen state
def _file() -> Path:
    return data_dir() / "notices.json"


def _load() -> dict:
    try:
        from ..storage.jsonfile import _decode

        data = json.loads(_decode(_file().read_bytes()))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def pending(cid: str, found: list[Notice], now: float | None = None) -> list[Notice]:
    """What deserves the user's attention now, most serious first."""
    now = now if now is not None else time.time()
    seen = _load().get(cid, {})
    out = []
    for n in found:
        old = seen.get(n.key)
        if old is None:
            out.append(n)
        elif ORDER.get(n.level, 0) > ORDER.get(old.get("level"), 0):
            out.append(n)
        elif n.key in EVENT_KINDS and n.stamp > old.get("stamp", 0) and now - old.get("at", 0) >= EVENT_REPEAT_S:
            out.append(n)
    out.sort(key=lambda n: -ORDER.get(n.level, 0))
    return out


def acknowledge(cid: str, shown: list[Notice], now: float | None = None) -> None:
    now = now if now is not None else time.time()
    data = _load()
    mine = data.setdefault(cid, {})
    for n in shown:
        old = mine.get(n.key, {})
        level = n.level if ORDER.get(n.level, 0) >= ORDER.get(old.get("level"), 0) else old.get("level")
        mine[n.key] = {"level": level, "stamp": max(n.stamp, old.get("stamp", 0)), "at": now}
    tmp = _file().with_suffix(".tmp")
    try:
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        os.replace(tmp, _file())
    except OSError:
        pass  # worst case the same notice shows again next time


def headline(found: list[Notice]) -> tuple[str, str] | None:
    """The single line to show: (text, level), or None."""
    if not found:
        return None
    top = found[0]
    more = "  ·  " + trn("{n} more", "{n} more", len(found) - 1) if len(found) > 1 else ""
    return top.title + more, top.level
