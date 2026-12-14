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

from ..i18n import tr, trn


class Cause(StrEnum):
    NONE = "none"
    FIXABLE = "fixable"
    SETUP = "setup"
    UNSURE = "unsure"
    HARDWARE = "hardware"


LABEL = {Cause.NONE: tr("Healthy"), Cause.FIXABLE: tr("Fixable here"), Cause.SETUP: tr("Not the controller"),
         Cause.UNSURE: tr("Not sure yet"), Cause.HARDWARE: tr("Hardware")}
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
        text = tr("{label}: {why}", label=self.label, why=self.why) if self.why else self.label
        if not self.next_step:
            return text
        return tr("{text}. {step}", text=text.rstrip("."), step=self.next_step).strip()

    def to_dict(self) -> dict:
        return {"part": self.part, "cause": self.cause.value, "why": self.why, "next": self.next_step}


HEALTHY = Cause.NONE
REPAIR = tr("It needs a repair or a replacement part.")


# ---------------------------------------------------------------------------------------------- internal check
def for_check(c) -> Diagnosis:
    """internals.Check -> Diagnosis."""
    part = c.name
    m = c.metrics or {}
    if c.verdict == "good":
        return Diagnosis(part, HEALTHY)
    if c.verdict == "info":
        if c.result == tr("moved during the check"):
            return Diagnosis(part, Cause.UNSURE, tr("the controller moved during the check"),
                             tr("Put it flat on a table, hands off, and run the check again."))
        return Diagnosis(part, Cause.UNSURE, c.result)
    from .internals import TRIGGER_REST_MAX

    key = c.key
    if key == "link":
        return Diagnosis(part, Cause.SETUP, tr("reports go missing or arrive unevenly"),
                         tr("Try another cable and USB port (or move closer on Bluetooth). If it follows the "
                            "controller to every cable and computer, its USB port or radio is faulty."))
    if key == "response":
        if c.result == tr("no answer"):
            return Diagnosis(part, Cause.UNSURE, tr("the controller didn't answer commands"),
                             tr("Restart it (hold PS 10 s) and check again."))
        return Diagnosis(part, Cause.SETUP, tr("commands are answered slowly"),
                         tr("Usually a busy computer or Bluetooth. Close heavy apps or use the cable and check "
                            "again."))
    if key == "memory":
        if c.result == tr("not readable"):
            return Diagnosis(part, Cause.UNSURE, tr("the calibration memory didn't answer"),
                             tr("Try again with the cable. Some clones never answer this."))
        return Diagnosis(part, Cause.HARDWARE, tr("its calibration memory doesn't hold values reliably"),
                         tr("Calibrations won't stick.") + " " + REPAIR)
    if key == "storage":
        return Diagnosis(part, Cause.FIXABLE, tr("a save to permanent memory was left unfinished"),
                         tr("Restart the controller (Help), then check again."))
    if key == "motion":
        if m.get("stuck_axes") or m.get("pinned") or abs(m.get("g", 1.0) - 1.0) > 0.15:
            return Diagnosis(part, Cause.HARDWARE, tr("the motion sensor is frozen, pinned or misreads gravity"),
                             tr("Motion controls won't work right.") + " " + REPAIR)
        return Diagnosis(part, Cause.UNSURE, tr("the gyro drifts or is noisy at rest"),
                         tr("Check again on a solid table; games can re-centre motion. If it gets worse, it's the "
                            "sensor."))
    if key == "inputs":
        # which finding it was: read from the numbers inputs_check keeps, never from the (translated) result text
        if m.get("stick_stuck"):
            return Diagnosis(part, Cause.HARDWARE, tr("a stick axis isn't reporting its position"),
                             tr("Calibration can't fix this. The stick module needs repair or replacement."))
        if m.get("buttons_held"):
            return Diagnosis(part, Cause.HARDWARE, tr("a button is stuck down with nobody pressing it"),
                             tr("It may be jammed or dirty: press it a few times. If it stays held, the contact is "
                                "faulty."))
        if m.get("trigger_rest", 0) > TRIGGER_REST_MAX:
            return Diagnosis(part, Cause.HARDWARE, tr("a trigger doesn't return to rest"),
                             tr("Its spring or sensor may be worn. Check it on the Triggers page."))
        return Diagnosis(part, Cause.UNSURE, tr("a stick jitters at rest"),
                         tr("Check hands off on the Sticks page. Steady jitter means a worn stick."))
    if key == "identity":
        if c.result == tr("firmware reads differ"):
            return Diagnosis(part, Cause.HARDWARE, tr("the same data read twice came back different"), REPAIR)
        return Diagnosis(part, Cause.HARDWARE, tr("its factory data is missing or wrong"),
                         tr("Common on clones or after a bad repair; motion readings may be off."))
    return Diagnosis(part, Cause.UNSURE, c.result)


# ---------------------------------------------------------------------------------------------- sticks
def for_rest(side: str, r) -> Diagnosis:
    """sticks.RestResult (hands off)."""
    part = tr("{side} stick", side=tr(side))
    if r.touched:
        return Diagnosis(part, Cause.UNSURE, tr("the controller moved during the test"),
                         tr("Run it again hands off."))
    if r.stuck:
        return Diagnosis(part, Cause.HARDWARE,
                         tr("it rests {pct:.0f}% off centre: the sensor isn't reading", pct=r.offset_pct),
                         tr("Calibration can't fix this. The stick module needs repair or replacement."))
    if r.verdict.value == "good":
        return Diagnosis(part, HEALTHY)
    from .sticks import JITTER_WARN

    if r.jitter_pct >= JITTER_WARN * 2:
        return Diagnosis(part, Cause.HARDWARE, tr("it jitters at rest: the sensor track is worn or dirty"),
                         tr("A deadzone hides it for now; cleaning or replacing the stick fixes it."))
    return Diagnosis(part, Cause.FIXABLE,
                     tr("it rests {pct:.1f}% off centre but holds still", pct=r.offset_pct),
                     tr("That's calibration: Sticks ▸ Fix ▸ fine-tune the centre."))


def for_returns(side: str, r) -> Diagnosis:
    """sticks.ReturnResult (flick and let go)."""
    from .sticks import RETURN_OK

    part = tr("{side} stick spring", side=tr(side))
    if r.releases < 3:
        return Diagnosis(part, Cause.UNSURE, tr("not enough flicks to judge"),
                         tr("Flick it out and let go at least 3 times."))
    if r.verdict.value == "good":
        return Diagnosis(part, HEALTHY)
    if r.spread_pct >= RETURN_OK:
        return Diagnosis(part, Cause.HARDWARE,
                         tr("it comes back to a different spot each time: a slack or worn spring"),
                         tr("A {pct}% deadzone hides it; replacing the stick fixes it.",
                            pct=r.suggested_deadzone_pct))
    return Diagnosis(part, Cause.FIXABLE, tr("it comes back to the same off-centre spot each time"),
                     tr("That's calibration: Sticks ▸ Fix ▸ centre from flicks."))


def for_range(side: str, r, recalibrated: bool = False) -> Diagnosis:
    """sticks.CircularityResult (circling the edge). Short reach is usually calibration; if it stays after a range
    calibration, the stick itself is worn."""
    part = tr("{side} stick range", side=tr(side))
    if r.coverage_pct < 90:
        return Diagnosis(part, Cause.UNSURE, tr("the circle wasn't finished"),
                         tr("Circle the stick slowly along the edge."))
    if r.verdict.value == "good":
        return Diagnosis(part, HEALTHY)
    if recalibrated:
        return Diagnosis(part, Cause.HARDWARE, tr("it still falls short after a range calibration"),
                         tr("The stick is worn. Replacing it fixes this."))
    return Diagnosis(part, Cause.FIXABLE, tr("it doesn't reach its full edge everywhere"),
                     tr("Sticks ▸ Fix ▸ recalibrate range. If it stays short afterwards, the stick is worn."))


# ---------------------------------------------------------------------------------------------- the rest
def for_actuator(r) -> Diagnosis:
    """actuators.ActuatorResult (vibration motor / HD actuator)."""
    part = tr("{side} vibration", side=tr(r.side))
    v = r.verdict.value
    if v == "good":
        return Diagnosis(part, HEALTHY)
    if v == "watch":
        return Diagnosis(part, Cause.UNSURE, tr("it felt weak"),
                         tr("Test again with the controller flat on a table."))
    return Diagnosis(part, Cause.HARDWARE, tr("the actuator didn't move"),
                     tr("It's faulty or unplugged inside.") + " " + REPAIR)


def for_motor(r) -> Diagnosis:
    """trigger_motor.MotorResult."""
    part = tr("{name} trigger motor", name=r.name)
    v = r.verdict.value
    if v == "good":
        return Diagnosis(part, HEALTHY)
    if r.reached == 0:
        return Diagnosis(part, Cause.UNSURE, tr("the motor didn't move at all"),
                         tr("Close games, Steam and other controller apps (they can take the triggers over) and "
                            "test again. If it still doesn't move, the motor is dead or disconnected: "
                            "It needs a repair or a replacement part."))
    if v == "watch":
        return Diagnosis(part, Cause.UNSURE, tr("it's slow to reach positions"),
                         tr("Test again; slow every time means wear."))
    return Diagnosis(part, Cause.HARDWARE, tr("it misses positions: weak motor or slipping gear"), REPAIR)


def for_trigger(r) -> Diagnosis:
    """triggers.TriggerResult (pull all the way, let go)."""
    part = tr("{name} trigger", name=r.name)
    if r.presses == 0 and r.max_value < 30:
        return Diagnosis(part, Cause.UNSURE, tr("it wasn't pressed"),
                         tr("Start the test and squeeze it all the way."))
    if r.verdict.value == "good":
        return Diagnosis(part, HEALTHY)
    if not r.release_clean:
        return Diagnosis(part, Cause.HARDWARE, tr("it doesn't return to 0: a sticking trigger or weak spring"),
                         tr("Cleaning around it can help; otherwise it needs a repair or a replacement part."))
    if not r.full_press_reached:
        return Diagnosis(part, Cause.UNSURE, tr("it only reached {value} of 255", value=r.max_value),
                         tr("Press it all the way and retest; short every time means a worn sensor."))
    return Diagnosis(part, Cause.HARDWARE, tr("its sensor skips values (a dead spot)"),
                     tr("Retest slowly to confirm; if it repeats, the trigger sensor is worn."))


def for_button(name: str, verdict: str, sentence: str, pressed: bool | None = None) -> Diagnosis:
    """buttons.chatter_summary result."""
    if verdict == "good":
        return Diagnosis(name, HEALTHY)
    if "bounce" in sentence or "impossibly short" in sentence:
        return Diagnosis(name, Cause.HARDWARE, tr("its contact bounces (one press counts as several)"),
                         tr("Cleaning the contact can help; a worn one needs replacing."))
    if (not pressed) if pressed is not None else "wasn't pressed" in sentence:  # `pressed`: the test saw a press
        return Diagnosis(name, Cause.UNSURE, tr("it wasn't pressed"), tr("Start the test and tap it."))
    return Diagnosis(name, Cause.UNSURE, tr("some presses were missed"),
                     tr("Retest pressing firmly; missed every time means a worn contact."))


def for_missing_buttons(names: list[str], skipped: bool) -> Diagnosis:
    """Checkup: buttons that never registered."""
    if not names:
        return Diagnosis(tr("Buttons"), HEALTHY)
    if skipped or len(names) > 3:
        return Diagnosis(tr("Buttons"), Cause.UNSURE, tr("the button test wasn't finished"),
                         tr("Press every button once."))
    return Diagnosis(tr("Buttons"), Cause.HARDWARE, tr("no signal from {names}", names=", ".join(names)),
                     tr("Press firmly once more; if it never registers, the contact is worn or broken."))


# ---------------------------------------------------------------------------------------------- summary
def worst(diags: list[Diagnosis]) -> Cause:
    return max((d.cause for d in diags), key=lambda c: _RANK[c], default=Cause.NONE)


def summarise(diags: list[Diagnosis]) -> str:
    """The closing 'Hardware or not?' sentence for a whole check."""
    by = {c: [d for d in diags if d.cause is c] for c in Cause}

    def parts(c: Cause) -> str:
        names = [d.part for d in by[c]]
        shown = ", ".join(names[:3])
        return tr("{names} and {n} more", names=shown, n=len(names) - 3) if len(names) > 3 else shown

    if not any(by[c] for c in (Cause.HARDWARE, Cause.FIXABLE, Cause.SETUP, Cause.UNSURE)):
        return tr("Hardware or not? Nothing wrong found: every part checked is healthy.")
    out = []
    if by[Cause.HARDWARE]:  # the reason says which part, plainer than a check's name
        whys = [tr("{part}: {why}", part=d.part, why=d.why) if d.why else d.part for d in by[Cause.HARDWARE]]
        out.append(trn("Hardware: {whys}. This needs a repair; no setting fixes it.",
                       "Hardware: {whys}. These need a repair; no setting fixes them.",
                       len(whys), whys="; ".join(whys[:3])))
    if by[Cause.FIXABLE]:
        out.append(tr("Fixable here: {parts}.", parts=parts(Cause.FIXABLE)))
    if by[Cause.SETUP]:
        out.append(tr("Not the controller: {parts} (cable, Bluetooth or computer).", parts=parts(Cause.SETUP)))
    if by[Cause.UNSURE]:
        out.append(tr("Test again to be sure: {parts}.", parts=parts(Cause.UNSURE)))
    if not by[Cause.HARDWARE]:
        out.insert(0, tr("No hardware fault found."))
    return tr("Hardware or not?") + " " + " ".join(out)


__all__ = ["Cause", "Diagnosis", "for_actuator", "for_button", "for_check", "for_missing_buttons", "for_motor",
           "for_range", "for_rest", "for_returns", "for_trigger", "summarise", "worst"]
