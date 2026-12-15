"""How serious an issue SHOWS, and whether it can be fixed here: one table for Known issues and History's summary.

No Qt, no database: a key (health/issues.py: "button:l1:bounce", "stick:left:drift", ...), a level (watch | bad) and
the evidence the log holds go in; a display level and one calm line come out. The stored level and the thresholds
that produce it (health/analysis.py, the page tests) are not touched: they are shared with the Windows build and
every test result still says what it measured. This only decides how loudly the screen says it.

Display levels
    watch   "Worth a look" (amber): noticed, worth knowing, and not in the way of playing.
    bad     "Needs attention" (red): may genuinely affect play.

Proportion (owner, 2026-12-14: 6 bounces in 1,511 presses "is fine, still playable"; red is too strong for that):
    - a bounce found only by the bounce test shows as "Worth a look". The tap test calls ANY bounce bad (a short
      test cannot tell one stray re-press from a failing switch); only the background tracker's rate over real play
      (5 or more re-presses and at least 2 % of presses) proves a switch that hurts play, so only that reads red;
    - lights, sound and battery ageing never get in the way of play: at most "Worth a look".
    Everything else keeps the level it was recorded with.

Each issue also says, in one calm line, whether it is fixable here (a recentre, a calibration, a setting), needs a
physical fix (a dirty or worn part, the battery), or should be tested first. The line is a pointer, not a promise:
it is chosen from what the key names, never from a number.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..i18n import mark

HERE, PHYSICAL, TEST = "here", "physical", "test"
KINDS = (HERE, PHYSICAL, TEST)


@dataclass(frozen=True)
class Advice:
    kind: str  # here | physical | test
    line: str  # English, shown through tr()


# family -> advice. The line starts with the answer, so it reads as one sentence: "Fixable here: ..."
ADVICE: dict[str, Advice] = {
    "stick_drift": Advice(HERE, mark("Fixable here: a recentre in Sticks ▸ Fix usually clears it.")),
    "stick_range": Advice(HERE, mark("Fixable here: recalibrate the range in Sticks ▸ Fix. If it still stops short, "
                                     "the stick is worn.")),
    "stick_sensor": Advice(PHYSICAL, mark("Needs a physical repair: the stick's sensor is not answering.")),
    "bounce": Advice(PHYSICAL, mark("Needs a physical fix: a dirty or worn switch. Contact cleaner can help; "
                                    "a repair if it keeps coming back.")),
    "stuck": Advice(PHYSICAL, mark("Needs a physical fix: usually dust or a sticky part. A careful clean, "
                                   "else a repair.")),
    "phantom": Advice(TEST, mark("Test first: the stick and button checks tell a drift a recentre can fix "
                                 "from a worn part.")),
    "spike": Advice(TEST, mark("Test first: run the stick check. Sudden spikes are usually a worn sensor.")),
    "impact": Advice(TEST, mark("Test first: run the stick and button checks after a knock.")),
    "signal": Advice(HERE, mark("Fixable here, most likely: try another cable or USB port, or sit closer over "
                                "Bluetooth.")),
    "battery": Advice(PHYSICAL, mark("Needs a physical fix: the battery is ageing. A new battery restores it.")),
    "trigger_range": Advice(TEST, mark("Test first: run the range check. A trigger that stops short needs a clean "
                                       "or a repair.")),
    "trigger_motor": Advice(PHYSICAL, mark("Needs a physical repair: the trigger's motor.")),
    "haptics_hd": Advice(HERE, mark("Fixable here: use the cable. HD haptics need USB.")),
    "haptics": Advice(TEST, mark("Test first: run the haptics check on the cable, flat on a table. A motor that "
                                 "stays weak needs a repair.")),
    "sound": Advice(HERE, mark("Fixable here: check your computer's sound settings first.")),
    "lights": Advice(PHYSICAL, mark("Needs a physical repair, but it does not affect play.")),
    "touch": Advice(TEST, mark("Test first: run the touch check again, with a clean, dry finger.")),
    "motion": Advice(TEST, mark("Test first: run the motion check again with the controller flat on a table.")),
    "internal": Advice(TEST, mark("Test first: run Check internals again. It says what to do.")),
    "checkup": Advice(TEST, mark("Test first: run Checkup again. It says what to do.")),
    "other": Advice(TEST, mark("Test first: run the matching check again to see where it stands.")),
}

# a recorded "bad" shows as "Worth a look" for these: they cannot get in the way of playing
NEVER_RED = {"lights", "sound", "battery"}


def family(key: str) -> str:
    """The kind of problem a key names (unknown keys: "other")."""
    k = (key or "").strip().lower()
    parts = k.split(":")
    head = parts[0]
    if head == "stick":
        return {"drift": "stick_drift", "range": "stick_range", "sensor": "stick_sensor"}.get(
            parts[-1] if len(parts) > 2 else "", "stick_drift")
    if head in ("left", "right"):  # History's own stick finding (key = the side)
        return "stick_drift"
    if head == "button":
        return "bounce"
    if head == "buttons":  # History's own buttons finding
        return "bounce"
    if head == "trigger":
        return "trigger_motor" if parts[-1] == "motor" else "trigger_range"
    if head == "haptics":
        return "haptics_hd" if parts[-1] == "hd" else "haptics"
    if head in ("sound", "lights", "touch", "motion", "internal", "checkup"):
        return head
    if head in ("phantom", "stuck", "spike", "signal", "battery", "impact"):
        return head
    return "other"


def advice(key: str) -> Advice:
    return ADVICE[family(key)]


def play_proves_bounce(log) -> bool:
    """True when the background tracker itself saw this switch bad over real play (the only evidence that a bounce
    hurts play): some log entry from play at level bad."""
    return any(e.get("source") == "tracking" and e.get("level") == "bad" for e in (log or ()))


def display_level(key: str, level: str, *, source: str = "", log=()) -> str:
    """How loudly to say a recorded `level` (watch | bad): "watch" or "bad". Anything else comes back as "watch"."""
    if level != "bad":
        return "watch"
    fam = family(key)
    if fam in NEVER_RED:
        return "watch"
    if fam == "bounce":
        if source == "tracking" or play_proves_bounce(log):
            return "bad"
        return "watch"  # found only by a tap test: any bounce reads bad there, which is too loud on its own
    return "bad"


def for_issue(issue) -> str:
    """display_level for a health.issues.Issue."""
    return display_level(issue.key, issue.level, source=issue.source, log=issue.log)


__all__ = ["ADVICE", "HERE", "KINDS", "NEVER_RED", "PHYSICAL", "TEST", "Advice", "advice", "display_level", "family",
           "for_issue", "play_proves_bounce"]
