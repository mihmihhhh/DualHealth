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

# (key, title, instruction, hands-on?)
STEPS = (
    ("internals", "Internals", "Leave the controller flat on a table. Hands off.", False),
    ("vibration", "Vibration", "Still hands off: checking both vibration motors.", False),
    ("motors", "Trigger motors", "Still hands off: checking the trigger motors.", False),
    ("sticks", "Sticks", "Pick it up. Circle both sticks slowly along the edge.", True),
    ("buttons", "Buttons", "Press every button once.", True),
    ("triggers", "Triggers", "Pull both triggers all the way, then let go.", True),
)
SCORE = {"good": 100, "watch": 60, "bad": 0}
WEIGHT = {"internals": 2.0, "drift": 1.5, "range": 1.0, "vibration": 1.0, "motor": 1.0, "buttons": 1.5,
          "triggers": 1.0}
# where each kind of problem is fixed or examined in depth
FIX_PAGE = {"internals": "Help", "drift": "Sticks", "range": "Sticks", "vibration": "Haptics", "motor": "Triggers",
            "buttons": "Buttons", "triggers": "Triggers"}
REQUIRED_BUTTONS = ("cross", "circle", "square", "triangle", "l1", "r1", "l2", "r2", "l3", "r3", "create", "options",
                    "touchpad", "mute", "dpad_up", "dpad_down", "dpad_left", "dpad_right")
BUTTON_NAMES = {"cross": "Cross", "circle": "Circle", "square": "Square", "triangle": "Triangle", "l1": "L1",
                "r1": "R1", "l2": "L2", "r2": "R2", "l3": "L3 (press the left stick)",
                "r3": "R3 (press the right stick)", "create": "Create", "options": "Options",
                "touchpad": "Touchpad click",
                "mute": "Mute", "dpad_up": "D-pad up", "dpad_down": "D-pad down", "dpad_left": "D-pad left",
                "dpad_right": "D-pad right"}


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
        problems = [i for i in self.items if i.verdict in ("watch", "bad")]
        skipped = [i for i in self.items if i.verdict == "info"]
        if self.score is None:
            return "Checkup couldn't judge anything. Try again with the controller on a table."
        if not problems:
            base = "Everything checked is healthy."
        else:
            names = ", ".join(i.name.lower() for i in problems[:2]) + (" …" if len(problems) > 2 else "")
            base = f"{len(problems)} to look at: {names}."
        return base + (f" {len(skipped)} not checked." if skipped else "")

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
    names_all = [BUTTON_NAMES[b].split(" (")[0] for b in missing]
    return _buttons_item(missing, skipped).with_diagnosis(for_missing_buttons(names_all, skipped))


def _buttons_item(missing: list[str], skipped: bool) -> Item:
    n = len(REQUIRED_BUTTONS)
    if not missing:
        return Item("buttons", "Buttons", "good", f"all {n} respond")
    names = ", ".join(BUTTON_NAMES[b].split(" (")[0] for b in missing[:4]) + (" …" if len(missing) > 4 else "")
    if skipped or len(missing) == n:
        return Item("buttons", "Buttons", "info", f"not finished ({n - len(missing)} of {n})",
                    f"Not pressed: {names}.")
    return Item("buttons", "Buttons", "watch" if len(missing) <= 3 else "info",
                f"{len(missing)} didn't respond" if len(missing) <= 3 else f"{n - len(missing)} of {n} pressed",
                f"No signal from: {names}. Press firmly; if one never registers, it may be worn."
                if len(missing) <= 3 else f"Not pressed: {names}.")
