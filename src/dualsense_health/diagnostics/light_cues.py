"""Light-bar guidance for tests (owner's idea, 2026-12-13): an OPTIONAL way to follow a test by the controller's own
light instead of the screen, as in the L1/R1 bounce stress test: white = get ready, blue = do it, red = stop / hands
off, green = done.

Rules:
- Off by default (setting "light_cues"). The screens and the setting switch are the Mac UI session's.
- Only on a controller whose light bar is CONFIRMED working: the person answered "Yes" in Sound & light's side-light
  colour test on that controller. Nothing on the controller can tell us whether its LEDs light up, so a person has
  to; a later "No" locks it again. Per controller, like everything in History.
- Never during the internal check (owner) nor Sound & light's own light tests (they use the lights themselves).
- Put back afterwards: whatever the light bar showed before a test comes back when it ends, is cancelled, or the
  controller disconnects (`LightCue.end`, never raises).
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from ..i18n import tr

SETTING = "light_cues"
EVENT = "lights_confirmed"  # History event per controller: {"ok": bool, "source": ...}


@dataclass(frozen=True)
class Phase:
    name: str
    colour: tuple[int, int, int]
    meaning: str


READY = Phase("ready", (255, 255, 255), tr("Get ready"))
GO = Phase("go", (0, 70, 255), tr("Do it now"))
STOP = Phase("stop", (255, 0, 0), tr("Stop: hands off"))
DONE = Phase("done", (0, 255, 60), tr("Done"))
PHASES = {p.name: p for p in (READY, GO, STOP, DONE)}

# Where the cues apply (the Mac UI session decides how each page shows its phases); never "internal", nor the light
# tests themselves.
TESTS = ("buttons_bounce", "sticks_drift", "sticks_range", "triggers_range", "triggers_motor", "haptics_check",
         "touch_motion", "checkup", "calibration")
NEVER = ("internal_check", "sound_light")


# ------------------------------------------------------------------------------------------ is it allowed?
def setting_on() -> bool:
    try:
        from ..monitor import settings

        return bool(settings.load().get(SETTING, False))
    except Exception:  # noqa: BLE001 - an unreadable setting means off
        return False


def confirm(hub, ok: bool, source: str = "lights_test") -> None:
    """Record, for the connected controller, whether its light bar was seen working. Never raises."""
    cid = getattr(getattr(hub, "info", None), "mac", None)
    if not cid:
        return
    try:
        from ..storage.history import HistoryStore

        store = HistoryStore()
        try:
            store.add_event(cid, time.time(), EVENT, {"ok": bool(ok), "source": source})
        finally:
            store.close()
    except Exception:  # noqa: BLE001
        pass


def confirmed(store, cid: str) -> bool:
    """The latest answer about this controller's light bar was "it works"."""
    try:
        answers = store.events(cid, kinds=(EVENT,))
    except Exception:  # noqa: BLE001
        return False
    return bool(answers) and bool(answers[-1].get("ok"))


def available(hub, test: str = "") -> tuple[bool, str]:
    """(allowed, why not) for the connected controller. The reason is plain words for the setting's tooltip."""
    if test in NEVER:
        return False, tr("Not used in this test.")
    if hub is None or getattr(hub, "ds", None) is None:
        return False, tr("Connect the controller first.")
    cid = getattr(getattr(hub, "info", None), "mac", None)
    if not cid:
        return False, tr("Connect the controller first.")
    try:
        from ..storage.history import HistoryStore

        store = HistoryStore()
        try:
            ok = confirmed(store, cid)
        finally:
            store.close()
    except Exception:  # noqa: BLE001
        ok = False
    if not ok:
        return False, tr("Check the side lights first: Sound & light ▸ Lights ▸ Side light colours, then answer Yes.")
    return True, ""


# ------------------------------------------------------------------------------------------ during a test
class LightCue:
    """Show test phases on the light bar of the connected controller, then put it back. Does nothing at all unless
    the setting is on and the light bar is confirmed (checked once, at start)."""

    def __init__(self, hub, test: str) -> None:
        self.hub = hub
        self.test = test
        self.on = setting_on() and available(hub, test)[0]
        self._before = getattr(getattr(hub, "output", None), "lightbar", None) if self.on else None
        self._shown: Phase | None = None

    def show(self, phase: Phase | str) -> bool:
        """Light the phase's colour. Returns True if it was shown. Never raises."""
        if not self.on:
            return False
        p = PHASES[phase] if isinstance(phase, str) else phase
        try:
            if self.hub.send(self.hub.output.with_(lightbar=p.colour)):
                self._shown = p
                return True
        except Exception:  # noqa: BLE001 - a light must never break the test it guides
            pass
        return False

    @property
    def shown(self) -> Phase | None:
        return self._shown

    def end(self) -> None:
        """Put the light bar back as it was before the test. Safe to call twice, or after a disconnect."""
        if not self.on or self._shown is None:
            return
        self._shown = None
        try:
            if getattr(self.hub, "ds", None) is None:
                return  # gone: its light bar is the firmware's again anyway
            from .lights import DEFAULT_LIGHTBAR

            # the same way the light tests put it back (lights.LightSequence.restore): the colour it had, then hand
            # the light bar back to the firmware if the app had not set one
            if self.hub.send(self.hub.output.with_(lightbar=self._before or DEFAULT_LIGHTBAR)) and self._before is None:
                self.hub.send(self.hub.output.with_(lightbar=None))
        except Exception:  # noqa: BLE001
            pass
