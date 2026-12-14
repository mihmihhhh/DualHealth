"""ui/issue_advice.py: how loudly an issue reads, and whether it is fixable here or needs a physical fix (owner notes 6,
2026-12-14). One table, no Qt. The recorded level and the thresholds behind it are untouched: only the display moves."""

from __future__ import annotations

import pytest

from dualsense_health.ui import issue_advice as ia

# every key the app can write (health/issues.py KEYS and the page tests), with its family and the kind of advice
KEYS = {
    "stick:left:drift": ("stick_drift", ia.HERE),
    "stick:right:drift": ("stick_drift", ia.HERE),
    "stick:left:range": ("stick_range", ia.HERE),
    "stick:right:range": ("stick_range", ia.HERE),
    "stick:left:sensor": ("stick_sensor", ia.PHYSICAL),
    "button:l1:bounce": ("bounce", ia.PHYSICAL),
    "button:cross:bounce": ("bounce", ia.PHYSICAL),
    "trigger:left:range": ("trigger_range", ia.TEST),
    "trigger:right:motor": ("trigger_motor", ia.PHYSICAL),
    "haptics:left": ("haptics", ia.TEST),
    "haptics:right": ("haptics", ia.TEST),
    "haptics:hd": ("haptics_hd", ia.HERE),
    "sound:speaker": ("sound", ia.HERE),
    "sound:headphones": ("sound", ia.HERE),
    "sound:mic": ("sound", ia.HERE),
    "sound:loopback": ("sound", ia.HERE),
    "lights:lightbar": ("lights", ia.PHYSICAL),
    "lights:players": ("lights", ia.PHYSICAL),
    "lights:mute": ("lights", ia.PHYSICAL),
    "touch:steadiness": ("touch", ia.TEST),
    "motion:sensors": ("motion", ia.TEST),
    "internal:memory": ("internal", ia.TEST),
    "checkup:sticks": ("checkup", ia.TEST),
    "phantom": ("phantom", ia.TEST),
    "stuck": ("stuck", ia.PHYSICAL),
    "spike": ("spike", ia.TEST),
    "signal": ("signal", ia.HERE),
    "battery": ("battery", ia.PHYSICAL),
    "impact": ("impact", ia.TEST),
    # History's own finding keys (a stick's side, the buttons finding)
    "left": ("stick_drift", ia.HERE),
    "right": ("stick_drift", ia.HERE),
    "buttons": ("bounce", ia.PHYSICAL),
}


@pytest.mark.parametrize("key,expected", KEYS.items())
def test_every_key_the_app_writes_has_a_family_and_a_calm_line(key, expected):
    fam, kind = expected
    assert ia.family(key) == fam and fam != "other"
    a = ia.advice(key)
    assert a.kind == kind and a.kind in ia.KINDS
    assert a.line.startswith(("Fixable here", "Needs a physical", "Test first"))  # the answer comes first
    assert len(a.line) < 130 and "!" not in a.line  # one short calm line, no alarm


def test_the_line_matches_its_kind():
    for fam, a in ia.ADVICE.items():
        lead = {ia.HERE: "Fixable here", ia.PHYSICAL: "Needs a physical", ia.TEST: "Test first"}[a.kind]
        assert a.line.startswith(lead), fam


def test_unknown_and_odd_keys_fall_back_to_test_first_and_never_raise():
    for key in ("", "   ", "weird:thing", "stick", "stick:left", "STICK:LEFT:DRIFT", None):
        a = ia.advice(key)
        assert a.kind in ia.KINDS
    assert ia.family("weird:thing") == "other" and ia.advice("weird:thing").kind == ia.TEST
    assert ia.family("STICK:LEFT:DRIFT") == "stick_drift"  # case does not matter


# ------------------------------------------------------------------------------------------------ how loudly it reads
def test_a_watch_is_always_worth_a_look():
    for key in KEYS:
        assert ia.display_level(key, "watch") == "watch"


def test_a_bounce_only_a_tap_test_saw_is_never_red():
    # the owner's case: 6 bounces in 1,511 presses
    assert ia.display_level("button:l1:bounce", "bad", source="buttons_test") == "watch"
    log = [{"source": "buttons_test", "level": "bad"}]
    assert ia.display_level("button:l1:bounce", "bad", source="buttons_test", log=log) == "watch"
    log = [{"source": "tracking", "level": "watch"}, {"source": "buttons_test", "level": "bad"}]
    assert ia.display_level("button:l1:bounce", "bad", source="buttons_test", log=log) == "watch"  # play said mild


def test_a_bounce_the_tracker_saw_bad_over_real_play_stays_red():
    assert ia.display_level("button:l1:bounce", "bad", source="tracking") == "bad"
    # a test confirmed it later (the latest source is the test), but play had already proved it
    log = [{"source": "tracking", "level": "bad"}, {"source": "buttons_test", "level": "bad"}]
    assert ia.display_level("button:l1:bounce", "bad", source="buttons_test", log=log) == "bad"
    assert ia.play_proves_bounce(log) and not ia.play_proves_bounce([]) and not ia.play_proves_bounce(None)
    assert ia.display_level("buttons", "bad", source="tracking") == "bad"  # History's own buttons finding


def test_things_that_never_get_in_the_way_of_playing_are_never_red():
    for key in ("lights:lightbar", "lights:mute", "sound:speaker", "sound:mic", "battery"):
        assert ia.display_level(key, "bad", source="lights_test") == "watch", key
    assert ia.NEVER_RED == {"lights", "sound", "battery"}


def test_what_can_affect_play_keeps_its_red():
    for key in ("stick:left:drift", "stick:right:range", "stick:left:sensor", "trigger:left:motor", "haptics:left",
                "phantom", "stuck", "spike", "signal", "impact", "internal:memory", "checkup:sticks", "left", "right"):
        assert ia.display_level(key, "bad", source="sticks_test") == "bad", key


def test_odd_levels_read_calmly():
    for level in ("", "good", "info", "worst", None):
        assert ia.display_level("stick:left:drift", level) == "watch"


def test_the_issue_helper_reads_the_log():
    from dualsense_health.health.issues import Issue

    base = dict(title="L1 is bouncing", level="bad", status="active", first_seen=1.0, last_seen=2.0)
    test_only = Issue(key="button:l1:bounce", source="buttons_test", log=[{"source": "buttons_test", "level": "bad"}],
                      **base)
    play = Issue(key="button:l1:bounce", source="buttons_test",
                 log=[{"source": "tracking", "level": "bad"}, {"source": "buttons_test", "level": "bad"}], **base)
    assert ia.for_issue(test_only) == "watch" and ia.for_issue(play) == "bad"
