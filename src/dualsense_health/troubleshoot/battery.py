"""Charging test: plug the cable in and confirm the controller starts charging (or is full) within a few seconds."""

from __future__ import annotations

from dataclasses import dataclass

from ..protocol.constants import ChargingState


@dataclass(frozen=True, slots=True)
class ChargeResult:
    status: str
    detail: str


def charging_verdict(states: list[ChargingState], seconds: float) -> ChargeResult:
    """states = charging states seen during the test, in order."""
    if not states:
        return ChargeResult("bad", "The controller sent nothing during the test.\n\nCheck that it is still connected, "
                                   "then run the test again.")
    errors = [s for s in states if s.is_error]
    if errors:
        return ChargeResult("bad", f"The controller reported '{errors[-1].name.lower().replace('_', ' ')}'.\n\n"
                                   "Try another cable and USB port, and let it cool down if it's warm. If the error "
                                   "keeps coming back, the battery or charging port may be failing.")
    if ChargingState.FULL in states:
        return ChargeResult("good", "The battery is full and the controller accepts power.")
    if ChargingState.CHARGING in states:
        return ChargeResult("good", "Charging works: the controller switched to charging.")
    return ChargeResult("watch", f"No charging seen in {seconds:.0f} seconds.\n\n"
                                 "Make sure the cable is plugged into the controller and the computer is awake. "
                                 "Then try another cable or a wall charger.")
