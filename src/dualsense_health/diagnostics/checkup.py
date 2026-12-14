"""Checkup (§42): one guided minute that runs the important tests in a row and ends in a single grade.

This module is the pure part: the step list, the items each step yields and the grade. The UI runner
(ui/checkup.py) collects the data with the existing tests' own analysis (internals, sticks, actuators, trigger
motors, buttons, trigger range).

Grade: every item is good (100), watch (60) or bad (0); "info" (couldn't judge, e.g. moved or skipped) doesn't count.
Weighted mean → A ≥ 95, B ≥ 85, C ≥ 70, D ≥ 50, else F. Any "bad" item caps the grade at C: one broken part is never
hidden by many healthy ones.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from .. import i18n
from ..i18n import tr, trn

# (key, title, instruction, hands-on?)
STEPS = (
    ("internals", tr("Internals"), tr("Leave the controller flat on a table. Hands off."), False),
    ("vibration", tr("Vibration"), tr("Still hands off: checking both vibration motors."), False),
    ("motors", tr("Trigger motors"), tr("Still hands off: checking the trigger motors."), False),
    ("sticks", tr("Sticks"), tr("Pick it up. Circle both sticks slowly along the edge."), True),
    ("buttons", tr("Buttons"), tr("Press every button once."), True),
    ("triggers", tr("Triggers"), tr("Pull both triggers all the way, then let go."), True),
)
SCORE = {"good": 100, "watch": 60, "bad": 0}
WEIGHT = {"internals": 2.0, "drift": 1.5, "range": 1.0, "vibration": 1.0, "motor": 1.0, "buttons": 1.5,
          "triggers": 1.0}
# where each kind of problem is fixed or examined in depth
FIX_PAGE = {"internals": "Help", "drift": "Sticks", "range": "Sticks", "vibration": "Haptics", "motor": "Triggers",
            "buttons": "Buttons", "triggers": "Triggers"}
REQUIRED_BUTTONS = ("cross", "circle", "square", "triangle", "l1", "r1", "l2", "r2", "l3", "r3", "create", "options",
                    "touchpad", "mute", "dpad_up", "dpad_down", "dpad_left", "dpad_right")
BUTTON_NAMES = {"cross": tr("Cross"), "circle": tr("Circle"), "square": tr("Square"), "triangle": tr("Triangle"),
                "l1": "L1", "r1": "R1", "l2": "L2", "r2": "R2", "l3": tr("L3 (press the left stick)"),
                "r3": tr("R3 (press the right stick)"), "create": tr("Create"), "options": tr("Options"),
                "touchpad": tr("Touchpad click"),
                "mute": tr("Mute"), "dpad_up": tr("D-pad up"), "dpad_down": tr("D-pad down"),
                "dpad_left": tr("D-pad left"), "dpad_right": tr("D-pad right")}
SHORT_NAMES = {"l3": "L3", "r3": "R3"}  # BUTTON_NAMES without the hint in brackets


def short_name(button: str) -> str:
    return SHORT_NAMES.get(button) or BUTTON_NAMES[button]


@dataclass
class Item:
    kind: str  # a WEIGHT / FIX_PAGE key
    name: str
    verdict: str  # good | watch | bad | info
    result: str
    detail: str = ""
    cause: str = ""  # cause.Cause value: hardware | fixable | setup | unsure | none (§53)
    cause_note: str = ""  # "Hardware: why. next step"

    def with_diagnosis(self, d) -> Item:
        self.cause, self.cause_note = d.cause.value, d.line()
        return self

    @property
    def fix_page(self) -> str | None:
        return FIX_PAGE.get(self.kind) if self.verdict in ("watch", "bad") else None


@dataclass
class Result:
    items: list[Item]

    @property
    def score(self) -> int | None:
        judged = [(SCORE[i.verdict], WEIGHT.get(i.kind, 1.0)) for i in self.items if i.verdict in SCORE]
        if not judged:
            return None
        return round(sum(s * w for s, w in judged) / sum(w for _, w in judged))

    @property
    def grade(self) -> str:
        s = self.score
        if s is None:
            return "–"
        g = "A" if s >= 95 else "B" if s >= 85 else "C" if s >= 70 else "D" if s >= 50 else "F"
        if any(i.verdict == "bad" for i in self.items) and g in "AB":
            g = "C"  # a broken part is never averaged away
        return g

    @property
    def level(self) -> str:
        return {"A": "good", "B": "good", "C": "watch"}.get(self.grade, "bad" if self.score is not None else "info")

    @property
    def headline(self) -> str:
        skipped = [i for i in self.items if i.verdict == "info"]
        return self.lead + (" " + trn("{n} not checked.", "{n} not checked.", len(skipped)) if skipped else "")

    @property
    def lead(self) -> str:
        """The headline without the 'N not checked.' tail (the grade already says what was skipped)."""
        problems = [i for i in self.items if i.verdict in ("watch", "bad")]
        if self.score is None:
            return tr("Checkup couldn't judge anything. Try again with the controller on a table.")
        if not problems:
            base = tr("Everything checked is healthy.")
        else:
            names = ", ".join(i18n.lower(i.name) for i in problems[:2]) + (" …" if len(problems) > 2 else "")
            base = trn("{n} to look at: {names}.", "{n} to look at: {names}.", len(problems), names=names)
        return base

    @property
    def hardware_summary(self) -> str:
        """The closing 'Hardware or not?' line over every item (§53)."""
        from .cause import Cause, Diagnosis, summarise

        diags = []
        for i in self.items:
            cause = Cause(i.cause) if i.cause else (Cause.NONE if i.verdict == "good" else
                                                    Cause.UNSURE if i.verdict == "info" else Cause.UNSURE)
            diags.append(Diagnosis(i.name, cause))
        return summarise(diags)

    def to_dict(self) -> dict:
        return {"grade": self.grade, "score": self.score, "level": self.level, "headline": self.headline,
                "hardware": self.hardware_summary, "items": [asdict(i) for i in self.items]}


def missing_buttons(pressed: set[str]) -> list[str]:
    return [b for b in REQUIRED_BUTTONS if b not in pressed]


def buttons_item(pressed: set[str], skipped: bool) -> Item:
    from .cause import for_missing_buttons

    missing = missing_buttons(pressed)
    names_all = [short_name(b) for b in missing]
    return _buttons_item(missing, skipped).with_diagnosis(for_missing_buttons(names_all, skipped))


def _buttons_item(missing: list[str], skipped: bool) -> Item:
    n = len(REQUIRED_BUTTONS)
    if not missing:
        return Item("buttons", tr("Buttons"), "good", tr("all {n} respond", n=n))
    names = ", ".join(short_name(b) for b in missing[:4]) + (" …" if len(missing) > 4 else "")
    if skipped or len(missing) == n:
        return Item("buttons", tr("Buttons"), "info", tr("not finished ({done} of {total})",
                                                         done=n - len(missing), total=n),
                    tr("Not pressed: {names}.", names=names))
    if len(missing) <= 3:
        return Item("buttons", tr("Buttons"), "watch",
                    trn("{n} didn't respond", "{n} didn't respond", len(missing)),
                    tr("No signal from: {names}. Press firmly; if one never registers, it may be worn.",
                       names=names))
    return Item("buttons", tr("Buttons"), "info", tr("{done} of {total} pressed", done=n - len(missing), total=n),
                tr("Not pressed: {names}.", names=names))
