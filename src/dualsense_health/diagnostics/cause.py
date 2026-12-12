"""Hardware or not? (§53) Every test already says good / watch / bad. This adds the question people actually have
after a bad result: can I fix it here, is it my cable/computer/setup, or does the controller need a repair?

  FIXABLE   the app can fix it (calibration, a restart, a setting)
  SETUP     the controller is fine; the cable, Bluetooth, the computer or another app is the problem
  HARDWARE  a part is worn, broken or disconnected: no setting or calibration can fix it
  UNSURE    the test can't tell yet (moved, not finished, a first weak result): repeat it the way it says
  NONE      healthy

Pure functions: one per kind of result, plus `summarise()` for the end of a check. The rules are the ones learnt on
real controllers: a stick axis resting > 35 % out is a dead sensor (the owner's black controller, §52), a centre
offset that holds still is calibration, a spring that lands somewhere different every time is wear (§46), and so on.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class Cause(StrEnum):
    NONE = "none"
    FIXABLE = "fixable"
    SETUP = "setup"
    UNSURE = "unsure"
    HARDWARE = "hardware"


LABEL = {Cause.NONE: "Healthy", Cause.FIXABLE: "Fixable here", Cause.SETUP: "Not the controller",
         Cause.UNSURE: "Not sure yet", Cause.HARDWARE: "Hardware"}
LEVEL = {Cause.NONE: "good", Cause.FIXABLE: "watch", Cause.SETUP: "watch", Cause.UNSURE: "info",
         Cause.HARDWARE: "bad"}
_RANK = {Cause.NONE: 0, Cause.UNSURE: 1, Cause.SETUP: 2, Cause.FIXABLE: 3, Cause.HARDWARE: 4}


@dataclass(frozen=True, slots=True)
class Diagnosis:
    part: str  # "Right stick", "Memory", …
    cause: Cause
    why: str = ""  # one short reason
    next_step: str = ""  # what to do about it

    @property
    def label(self) -> str:
        return LABEL[self.cause]

    @property
    def level(self) -> str:
        return LEVEL[self.cause]

    def line(self) -> str:
        """'Hardware: why. next step' (empty for healthy parts)."""
        if self.cause is Cause.NONE:
            return ""
        text = f"{self.label}: {self.why}" if self.why else self.label
        return f"{text.rstrip('.')}. {self.next_step}".strip() if self.next_step else text

    def to_dict(self) -> dict:
        return {"part": self.part, "cause": self.cause.value, "why": self.why, "next": self.next_step}


HEALTHY = Cause.NONE
REPAIR = "It needs a repair or a replacement part."


# ---------------------------------------------------------------------------------------------- internal check
def for_check(c) -> Diagnosis:
    """internals.Check -> Diagnosis."""
    part = c.name
    m = c.metrics or {}
    if c.verdict == "good":
        return Diagnosis(part, HEALTHY)
    if c.verdict == "info":
        if "moved" in c.result:
            return Diagnosis(part, Cause.UNSURE, "the controller moved during the check",
                             "Put it flat on a table, hands off, and run the check again.")
        return Diagnosis(part, Cause.UNSURE, c.result)
    key = c.key
    if key == "link":
        return Diagnosis(part, Cause.SETUP, "reports go missing or arrive unevenly",
                         "Try another cable and USB port (or move closer on Bluetooth). If it follows the controller "
                         "to every cable and computer, its USB port or radio is faulty.")
    if key == "response":
        if c.result == "no answer":
            return Diagnosis(part, Cause.UNSURE, "the controller didn't answer commands",
                             "Restart it (hold PS 10 s) and check again.")
        return Diagnosis(part, Cause.SETUP, "commands are answered slowly",
                         "Usually a busy computer or Bluetooth. Close heavy apps or use the cable and check again.")
    if key == "memory":
        if c.result == "not readable":
            return Diagnosis(part, Cause.UNSURE, "the calibration memory didn't answer",
                             "Try again with the cable. Some clones never answer this.")
        return Diagnosis(part, Cause.HARDWARE, "its calibration memory doesn't hold values reliably",
                         "Calibrations won't stick. " + REPAIR)
    if key == "storage":
        return Diagnosis(part, Cause.FIXABLE, "a save to permanent memory was left unfinished",
                         "Restart the controller (Help), then check again.")
    if key == "motion":
        if m.get("stuck_axes") or m.get("pinned") or abs(m.get("g", 1.0) - 1.0) > 0.15:
            return Diagnosis(part, Cause.HARDWARE, "the motion sensor is frozen, pinned or misreads gravity",
                             "Motion controls won't work right. " + REPAIR)
        return Diagnosis(part, Cause.UNSURE, "the gyro drifts or is noisy at rest",
                         "Check again on a solid table; games can re-centre motion. If it gets worse, it's the sensor.")
    if key == "inputs":
        if "far off centre" in c.result:
            return Diagnosis(part, Cause.HARDWARE, "a stick axis isn't reporting its position",
                             "Calibration can't fix this. The stick module needs repair or replacement.")
        if "button reads as held" in c.result:
            return Diagnosis(part, Cause.HARDWARE, "a button is stuck down with nobody pressing it",
                             "It may be jammed or dirty: press it a few times. If it stays held, the contact is "
                             "faulty.")
        if "trigger" in c.result:
            return Diagnosis(part, Cause.HARDWARE, "a trigger doesn't return to rest",
                             "Its spring or sensor may be worn. Check it on the Triggers page.")
        return Diagnosis(part, Cause.UNSURE, "a stick jitters at rest",
                         "Check hands off on the Sticks page. Steady jitter means a worn stick.")
    if key == "identity":
        if "differ" in c.result:
            return Diagnosis(part, Cause.HARDWARE, "the same data read twice came back different", REPAIR)
        return Diagnosis(part, Cause.HARDWARE, "its factory data is missing or wrong",
                         "Common on clones or after a bad repair; motion readings may be off.")
    return Diagnosis(part, Cause.UNSURE, c.result)


# ---------------------------------------------------------------------------------------------- sticks
def for_rest(side: str, r) -> Diagnosis:
    """sticks.RestResult (hands off)."""
    part = f"{side} stick"
    if r.touched:
        return Diagnosis(part, Cause.UNSURE, "the controller moved during the test", "Run it again hands off.")
    if r.stuck:
        return Diagnosis(part, Cause.HARDWARE, f"it rests {r.offset_pct:.0f}% off centre: the sensor isn't reading",
                         "Calibration can't fix this. The stick module needs repair or replacement.")
    if r.verdict.value == "good":
        return Diagnosis(part, HEALTHY)
    from .sticks import JITTER_WARN

    if r.jitter_pct >= JITTER_WARN * 2:
        return Diagnosis(part, Cause.HARDWARE, "it jitters at rest: the sensor track is worn or dirty",
                         "A deadzone hides it for now; cleaning or replacing the stick fixes it.")
    return Diagnosis(part, Cause.FIXABLE, f"it rests {r.offset_pct:.1f}% off centre but holds still",
                     "That's calibration: Sticks ▸ Fix ▸ fine-tune the centre.")


def for_returns(side: str, r) -> Diagnosis:
    """sticks.ReturnResult (flick and let go)."""
    from .sticks import RETURN_OK

    part = f"{side} stick spring"
    if r.releases < 3:
        return Diagnosis(part, Cause.UNSURE, "not enough flicks to judge", "Flick it out and let go at least 3 times.")
    if r.verdict.value == "good":
        return Diagnosis(part, HEALTHY)
    if r.spread_pct >= RETURN_OK:
        return Diagnosis(part, Cause.HARDWARE, "it comes back to a different spot each time: a slack or worn spring",
                         f"A {r.suggested_deadzone_pct}% deadzone hides it; replacing the stick fixes it.")
    return Diagnosis(part, Cause.FIXABLE, "it comes back to the same off-centre spot each time",
                     "That's calibration: Sticks ▸ Fix ▸ centre from flicks.")


def for_range(side: str, r, recalibrated: bool = False) -> Diagnosis:
    """sticks.CircularityResult (circling the edge). Short reach is usually calibration; if it stays after a range
    calibration, the stick itself is worn."""
    part = f"{side} stick range"
    if r.coverage_pct < 90:
        return Diagnosis(part, Cause.UNSURE, "the circle wasn't finished", "Circle the stick slowly along the edge.")
    if r.verdict.value == "good":
        return Diagnosis(part, HEALTHY)
    if recalibrated:
        return Diagnosis(part, Cause.HARDWARE, "it still falls short after a range calibration",
                         "The stick is worn. Replacing it fixes this.")
    return Diagnosis(part, Cause.FIXABLE, "it doesn't reach its full edge everywhere",
                     "Sticks ▸ Fix ▸ recalibrate range. If it stays short afterwards, the stick is worn.")


# ---------------------------------------------------------------------------------------------- the rest
def for_actuator(r) -> Diagnosis:
    """actuators.ActuatorResult (vibration motor / HD actuator)."""
    part = f"{r.side} vibration"
    v = r.verdict.value
    if v == "good":
        return Diagnosis(part, HEALTHY)
    if v == "watch":
        return Diagnosis(part, Cause.UNSURE, "it felt weak", "Test again with the controller flat on a table.")
    return Diagnosis(part, Cause.HARDWARE, "the actuator didn't move", "It's faulty or unplugged inside. " + REPAIR)


def for_motor(r) -> Diagnosis:
    """trigger_motor.MotorResult."""
    part = f"{r.name} trigger motor"
    v = r.verdict.value
    if v == "good":
        return Diagnosis(part, HEALTHY)
    if r.reached == 0:
        return Diagnosis(part, Cause.UNSURE, "the motor didn't move at all",
                         "Close games, Steam and other controller apps (they can take the triggers over) and test "
                         "again. If it still doesn't move, the motor is dead or disconnected: " + REPAIR)
    if v == "watch":
        return Diagnosis(part, Cause.UNSURE, "it's slow to reach positions", "Test again; slow every time means wear.")
    return Diagnosis(part, Cause.HARDWARE, "it misses positions: weak motor or slipping gear", REPAIR)


def for_trigger(r) -> Diagnosis:
    """triggers.TriggerResult (pull all the way, let go)."""
    part = f"{r.name} trigger"
    if r.presses == 0 and r.max_value < 30:
        return Diagnosis(part, Cause.UNSURE, "it wasn't pressed", "Start the test and squeeze it all the way.")
    if r.verdict.value == "good":
        return Diagnosis(part, HEALTHY)
    if not r.release_clean:
        return Diagnosis(part, Cause.HARDWARE, "it doesn't return to 0: a sticking trigger or weak spring",
                         "Cleaning around it can help; otherwise " + REPAIR.lower())
    if not r.full_press_reached:
        return Diagnosis(part, Cause.UNSURE, f"it only reached {r.max_value} of 255",
                         "Press it all the way and retest; short every time means a worn sensor.")
    return Diagnosis(part, Cause.HARDWARE, "its sensor skips values (a dead spot)", "Retest slowly to confirm; "
                     "if it repeats, the trigger sensor is worn.")


def for_button(name: str, verdict: str, sentence: str) -> Diagnosis:
    """buttons.chatter_summary result."""
    if verdict == "good":
        return Diagnosis(name, HEALTHY)
    if "bounce" in sentence or "impossibly short" in sentence:
        return Diagnosis(name, Cause.HARDWARE, "its contact bounces (one press counts as several)",
                         "Cleaning the contact can help; a worn one needs replacing.")
    if "wasn't pressed" in sentence:
        return Diagnosis(name, Cause.UNSURE, "it wasn't pressed", "Start the test and tap it.")
    return Diagnosis(name, Cause.UNSURE, "some presses were missed",
                     "Retest pressing firmly; missed every time means a worn contact.")


def for_missing_buttons(names: list[str], skipped: bool) -> Diagnosis:
    """Checkup: buttons that never registered."""
    if not names:
        return Diagnosis("Buttons", HEALTHY)
    if skipped or len(names) > 3:
        return Diagnosis("Buttons", Cause.UNSURE, "the button test wasn't finished", "Press every button once.")
    return Diagnosis("Buttons", Cause.HARDWARE, f"no signal from {', '.join(names)}",
                     "Press firmly once more; if it never registers, the contact is worn or broken.")


# ---------------------------------------------------------------------------------------------- summary
def worst(diags: list[Diagnosis]) -> Cause:
    return max((d.cause for d in diags), key=lambda c: _RANK[c], default=Cause.NONE)


def summarise(diags: list[Diagnosis]) -> str:
    """The closing 'Hardware or not?' sentence for a whole check."""
    by = {c: [d for d in diags if d.cause is c] for c in Cause}

    def parts(c: Cause) -> str:
        names = [d.part for d in by[c]]
        return ", ".join(names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")

    if not any(by[c] for c in (Cause.HARDWARE, Cause.FIXABLE, Cause.SETUP, Cause.UNSURE)):
        return "Hardware or not? Nothing wrong found: every part checked is healthy."
    out = []
    if by[Cause.HARDWARE]:  # the reason says which part, plainer than a check's name
        whys = [f"{d.part}: {d.why}" if d.why else d.part for d in by[Cause.HARDWARE]]
        out.append(f"Hardware: {'; '.join(whys[:3])}. "
                   f"{'This needs' if len(whys) == 1 else 'These need'} a repair; no setting fixes "
                   f"{'it' if len(whys) == 1 else 'them'}.")
    if by[Cause.FIXABLE]:
        out.append(f"Fixable here: {parts(Cause.FIXABLE)}.")
    if by[Cause.SETUP]:
        out.append(f"Not the controller: {parts(Cause.SETUP)} (cable, Bluetooth or computer).")
    if by[Cause.UNSURE]:
        out.append(f"Test again to be sure: {parts(Cause.UNSURE)}.")
    if not by[Cause.HARDWARE]:
        out.insert(0, "No hardware fault found.")
    return "Hardware or not? " + " ".join(out)


__all__ = ["Cause", "Diagnosis", "for_actuator", "for_button", "for_check", "for_missing_buttons", "for_motor",
           "for_range", "for_rest", "for_returns", "for_trigger", "summarise", "worst"]
