"""History's one-line conclusion (ui/history_conclusion.py): "Controller is playable: these don't affect normal play".
Built the way the games check was (tests/test_game_translator_advice.py): fake scenarios for every branch, and traps for
the two mistakes it must never make: a false all-clear (calling a controller fine on silence, on thin data, on an old
unconfirmed problem, or while it is unplugged) and a false alarm (shouting about what only a short tap test saw)."""

from __future__ import annotations

import itertools
import time

import pytest

from dualsense_health.health import analysis as an
from dualsense_health.health import issues as il
from dualsense_health.ui import history_conclusion as hc

NOW = time.time()
DAY = 86400.0
CID, OTHER = "A4:C1:38:5B:7E:21", "00:00:5E:00:53:01"


# ------------------------------------------------------------------------------------------------ fakes
def stick(side="left", level="good", pct=0.4):
    name = f"{side.title()} stick"
    head = f"{name} rests {pct:.1f}% off centre" if level != "good" else f"{name} is steady"
    return an.StickReport(side=side, name=name, level=level, headline=head, details=[], current=pct)


def button(key="l1", presses=1511, chatter=0, short=0, level="good"):
    return an.ButtonReport(key, key.upper(), presses, chatter, short, level)


def summary(*, controller_id=CID, sticks=None, buttons=None, findings=None, thin=False, empty=False, minutes=600):
    s = an.Summary(controller_id=controller_id, short_id="7E21", period="30d", since=NOW - 30 * DAY, until=NOW,
                   minutes=0 if empty else minutes, empty=empty, thin=thin or empty)
    s.sticks = [stick("left"), stick("right")] if sticks is None else sticks
    s.buttons = [button()] if buttons is None else buttons
    s.findings = findings or []
    return s


def issue(key, level="watch", *, source="tracking", days=1.0, status="active", log=None, first_days=None):
    last = NOW - days * DAY
    first = NOW - (first_days if first_days is not None else days) * DAY
    log = log if log is not None else [{"key": key, "ts": first, "what": "noticed", "level": level,
                                        "source": source, "text": key}]
    return il.Issue(key=key, title=key, level=level, status=status, first_seen=first, last_seen=last,
                    resolved=last if status == "resolved" else None, source=source, log=log)


def run(summ=None, items=(), connected=True, cid=CID):
    return hc.conclude(summ, list(items), connected=connected, cid=cid, now=NOW)


def kind(c):
    return c.kind if c else None


# ------------------------------------------------------------------------------------------------ one per branch
def test_healthy_needs_enough_data_both_sticks_judged_good_and_nothing_open():
    c = run(summary())
    assert kind(c) == "healthy" and c.level == "good" and c.text == "Controller looks healthy: nothing needs attention."


def test_playable_when_everything_open_is_mild_and_current():
    c = run(summary(), [issue("impact", "watch")])
    assert kind(c) == "playable" and c.level == "watch"
    assert c.text == "Controller is playable: this doesn't affect normal play."
    several = run(summary(), [issue("impact", "watch"), issue("stick:left:drift", "watch"), issue("signal", "watch")])
    assert several.text == "Controller is playable: these don't affect normal play."


def test_the_owners_case_a_bounce_only_the_tap_test_saw_is_playable_not_an_alarm():
    # "6 bounces in 1,511 presses ... is fine, still playable" (the tap test calls any bounce bad)
    c = run(summary(), [issue("button:l1:bounce", "bad", source="buttons_test")])
    assert kind(c) == "playable" and c.level == "watch"


def test_one_bad_issue_needs_attention_and_says_so_plainly():
    c = run(summary(), [issue("stick:left:drift", "bad")])
    assert kind(c) == "attention" and c.level == "bad"
    assert c.text == "1 issue may affect play. See Known issues."
    two = run(summary(), [issue("stick:left:drift", "bad"), issue("stick:right:drift", "bad")])
    assert two.text == "2 issues may affect play. See Known issues."


def test_a_bounce_the_tracker_measured_at_a_real_rate_needs_attention():
    log = [{"ts": NOW - 5 * DAY, "what": "noticed", "level": "bad", "source": "tracking"},
           {"ts": NOW - DAY, "what": "confirmed", "level": "bad", "source": "buttons_test"}]
    c = run(summary(), [issue("button:l1:bounce", "bad", source="buttons_test", log=log)])
    assert kind(c) == "attention"


def test_an_old_unseen_problem_that_could_affect_play_is_neither_alarm_nor_all_clear():
    c = run(summary(), [issue("stick:left:drift", "bad", days=20)])
    assert kind(c) == "unconfirmed" and c.level == "info"
    assert "not been seen lately" in c.text and "playable" not in c.text and "healthy" not in c.text


def test_only_old_mild_issues_say_nothing_new_lately():
    c = run(summary(), [issue("impact", "watch", days=30)])
    assert kind(c) == "quiet" and c.level == "info" and c.text.startswith("Nothing new lately")
    assert run(summary(), [issue("impact", "watch", days=30), issue("signal", "watch", days=20)]).text.startswith(
        "Nothing new lately. 2 small earlier issues")


def test_no_data_yet_and_nothing_noted_is_no_line_at_all():
    assert run(None) is None
    assert run(summary(empty=True)) is None
    assert run(summary(empty=True), [issue("impact", "watch", status="resolved")]) is None  # only fixed things


def test_too_little_data_is_not_called_healthy():
    for s in (summary(thin=True, minutes=12), summary(sticks=[stick("left", "info"), stick("right")]),
              summary(sticks=[])):
        c = run(s)
        assert kind(c) == "early" and c.level == "info" and "enough data" in c.text, s


def test_a_disconnected_controller_gets_no_verdict_either_way():
    away = "Controller not connected. This shows what was recorded."
    assert run(summary(), connected=False).text == away  # healthy data: still no all-clear while it is unplugged
    assert run(summary(), [issue("stick:left:drift", "bad")], connected=False).text == away  # and no alarm
    assert run(summary(), [issue("impact", "watch")], connected=False).kind == "away"
    assert run(None, connected=False) is None and run(summary(empty=True), connected=False) is None


def test_a_fixed_issue_that_came_back_says_so():
    log = [{"ts": NOW - 9 * DAY, "what": "noticed", "level": "watch", "source": "tracking"},
           {"ts": NOW - 6 * DAY, "what": "resolved", "level": "good", "source": "calibration"},
           {"ts": NOW - DAY, "what": "returned", "level": "watch", "source": "sticks_test"}]
    mild = run(summary(), [issue("stick:left:drift", "watch", source="sticks_test", log=log)])
    assert kind(mild) == "playable" and "come back" in mild.text and "doesn't affect normal play" in mild.text
    log[-1] = dict(log[-1], level="bad")
    bad = run(summary(), [issue("stick:left:drift", "bad", source="sticks_test", log=log)])
    assert kind(bad) == "attention" and "come back" in bad.text and "may affect play" in bad.text


def test_a_fixed_issue_that_stayed_fixed_changes_nothing():
    gone = issue("stick:left:drift", "watch", status="resolved")
    assert kind(run(summary(), [gone])) == "healthy"
    assert kind(run(summary(thin=True), [gone])) == "early"


def test_mixed_one_bad_with_mild_ones_speaks_of_the_one_that_matters():
    c = run(summary(), [issue("stick:left:drift", "bad"), issue("impact", "watch"), issue("signal", "watch")])
    assert kind(c) == "attention" and c.text == "1 issue may affect play. See Known issues."


def test_mixed_an_old_bad_one_blocks_the_playable_claim_for_the_fresh_mild_ones():
    c = run(summary(), [issue("stick:left:drift", "bad", days=25), issue("impact", "watch")])
    assert kind(c) == "unconfirmed"


# ---------------------------------------------------------------------------------------------- History's own verdicts
def test_a_current_bad_verdict_counts_even_before_the_hourly_record_has_it():
    s = summary(sticks=[stick("left", "bad", 6.0), stick("right")])
    c = run(s, [])
    assert kind(c) == "attention"


def test_a_current_mild_verdict_is_playable():
    s = summary(sticks=[stick("left", "watch", 3.4), stick("right")])
    assert kind(run(s, [])) == "playable"


def test_battery_ageing_and_cosmetic_findings_never_read_as_play_affecting():
    s = summary(findings=[an.Finding("battery", "bad", "Battery lasts 60% of what it did")])
    assert kind(run(s, [])) == "playable"
    s = summary()
    assert kind(run(s, [issue("lights:lightbar", "bad", source="lights_test")])) == "playable"
    assert kind(run(s, [issue("sound:mic", "bad", source="sound_test")])) == "playable"


def test_tracker_bounces_over_play_follow_the_trackers_own_level():
    bad = summary(buttons=[button("l1", 700, chatter=20, level="bad")])
    assert kind(run(bad, [])) == "attention"
    mild = summary(buttons=[button("l1", 700, chatter=4, level="watch")])
    assert kind(run(mild, [])) == "playable"


def test_a_current_verdict_makes_an_old_record_current_again():
    stale = issue("stick:left:drift", "bad", days=25)
    s = summary(sticks=[stick("left", "bad", 6.0), stick("right")])
    assert kind(run(s, [stale])) == "attention"  # seen again now: no longer "not seen lately"


def test_another_controllers_history_says_nothing_about_this_one():
    # History falls back to another known controller when the connected one has no data of its own
    theirs = summary(controller_id=OTHER, sticks=[stick("left", "bad", 8.0), stick("right")])
    assert run(theirs, [], cid=CID) is None
    healthy_theirs = summary(controller_id=OTHER)
    assert run(healthy_theirs, [], cid=CID) is None  # and no all-clear borrowed from it
    assert kind(run(healthy_theirs, [issue("impact", "watch")], cid=CID)) == "playable"  # only its own issues
    assert kind(run(summary(), [], cid=None)) == "healthy"  # nothing connected to compare with: the data is the data


def test_no_data_yet_but_a_test_found_something_is_still_said():
    assert kind(run(None, [issue("stick:left:drift", "bad", source="sticks_test")])) == "attention"
    assert kind(run(summary(empty=True), [issue("impact", "watch")])) == "playable"
    assert kind(run(None, [issue("impact", "watch", days=30)])) == "quiet"


# ------------------------------------------------------------------------------------- the traps, exhaustively
ISSUE_CHOICES = [
    None,
    ("stick:left:drift", "watch", "tracking", 2),
    ("stick:left:drift", "bad", "tracking", 2),
    ("stick:left:drift", "bad", "sticks_test", 40),  # old and bad: unconfirmed
    ("button:l1:bounce", "bad", "buttons_test", 1),  # the owner's case
    ("lights:lightbar", "bad", "lights_test", 3),
    ("impact", "watch", "tracking", 30),  # old and mild
]
SUMMARY_CHOICES = {
    "none": lambda: None,
    "empty": lambda: summary(empty=True),
    "thin": lambda: summary(thin=True, minutes=10),
    "healthy": lambda: summary(),
    "mild": lambda: summary(sticks=[stick("left", "watch", 3.4), stick("right")]),
    "bad": lambda: summary(sticks=[stick("left", "bad", 7.0), stick("right")]),
    "other": lambda: summary(controller_id=OTHER),
}


def scenarios():
    for connected, name, a, b in itertools.product((True, False), SUMMARY_CHOICES, ISSUE_CHOICES, ISSUE_CHOICES):
        items = [issue(*(c[:2]), source=c[2], days=c[3]) for c in (a, b) if c]
        yield connected, name, items


@pytest.mark.parametrize("connected", [True, False])
def test_no_false_all_clear_and_no_false_alarm_across_every_combination(connected):
    checked = 0
    for conn, name, items in scenarios():
        if conn != connected:
            continue
        summ = SUMMARY_CHOICES[name]()
        c = run(summ, items, connected=conn)
        have = hc.collect(None if (summ is not None and summ.controller_id != CID) else summ, items, NOW)
        bad_now = [v for v in have.values() if v.level == "bad" and not v.quiet]
        bad_old = [v for v in have.values() if v.level == "bad" and v.quiet]
        label = (conn, name, [(i.key, i.level, i.source) for i in items])
        if c is not None and c.kind in ("healthy", "playable"):
            assert conn, label  # never while unplugged
            assert not bad_now and not bad_old, label  # never over a problem, old or new
        if c is not None and c.kind == "healthy":
            assert not have and name in ("healthy",), label  # only on enough data and nothing at all open
        if c is not None and c.kind == "attention":
            assert bad_now, label  # never an alarm without a current play-affecting problem
        if c is not None and c.kind == "playable":
            assert all(v.level == "watch" and not v.quiet for v in have.values() if not v.quiet), label
        if c is None:
            assert not have and (summ is None or summ.empty or summ.controller_id != CID), label
        if bad_now and conn:
            assert c is not None and c.kind == "attention", label  # a current play-affecting problem is never hidden
        checked += 1
    assert checked == len(SUMMARY_CHOICES) * len(ISSUE_CHOICES) ** 2


def test_every_text_is_calm_and_none_claims_more_than_it_knows():
    seen = {}
    for conn, name, items in scenarios():
        c = run(SUMMARY_CHOICES[name](), items, connected=conn)
        if c:
            seen.setdefault(c.kind, c.text)
    assert set(seen) == {"away", "attention", "unconfirmed", "playable", "quiet", "early", "healthy"}  # all reachable
    for text in seen.values():
        assert "!" not in text and text == text.strip() and len(text) < 100, text
