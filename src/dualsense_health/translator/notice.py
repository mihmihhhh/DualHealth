"""What a person reads, and agrees to, before the Xbox translator is first switched on (§85). Words and state only;
the screens are the Mac UI session's (Settings ▸ Xbox translator: a switch that opens this notice the first time).

Every sentence must stay true (tests/test_translator.py checks the ones code can check).
"""

from __future__ import annotations

import sys

SETTING = "xbox_translator"  # on/off, off by default
ACCEPTED = "xbox_translator_accepted"  # the NOTICE_VERSION last agreed to (0 = never)
NOTICE_VERSION = 1

TITLE = "Xbox translator"
LEAD = ("Some games only understand Xbox controllers. While this is on, those games see your DualSense as an Xbox "
        "controller, and their rumble comes back to the DualSense.")
POINTS = (
    ("It needs a driver DualHealth doesn't install",
     "It uses ViGEmBus, the driver DSX and DS4Windows use. If it isn't on this PC, DualHealth says so; it never "
     "installs or changes drivers itself."),
    ("Not for games with anti-cheat",
     "Online games with strict anti-cheat (many shooters) may block a virtual controller or flag your account. "
     "Switch the translator off before playing them."),
    ("Some games may see two controllers",
     "Games that already understand the DualSense (and Steam) see it and the Xbox one. Use the translator for "
     "Xbox-only games; for Steam games, Steam Input is the simplest choice."),
    ("Stays on this computer",
     "Nothing is sent anywhere. It only runs while DualHealth is open, and switches off with one click."),
)
AGREE = "Turn it on"
CANCEL = "Not now"

# Status lines for the switch (plain words; `status()` picks one).
UNSUPPORTED = "Windows only: Mac games already understand the DualSense."
NO_DRIVER = ("Needs the ViGEmBus driver, which isn't on this PC. DSX and DS4Windows install it; DualHealth doesn't "
             "install drivers.")
READY = "Off. Games that only understand Xbox controllers won't see the DualSense."
RUNNING = "On: games see an Xbox controller"


def accepted(cfg: dict | None = None) -> bool:
    if cfg is None:
        from ..monitor import settings

        cfg = settings.load()
    try:
        return int(cfg.get(ACCEPTED, 0)) >= NOTICE_VERSION
    except (TypeError, ValueError):
        return False


def accept() -> None:
    from ..monitor import settings

    settings.save(ACCEPTED, NOTICE_VERSION)


def status(running: bool = False, player: int | None = None) -> tuple[str, str]:
    """(state, words): state is unsupported | no_driver | ready | running."""
    if sys.platform != "win32":
        return "unsupported", UNSUPPORTED
    from .vigem import driver_installed

    if not driver_installed():
        return "no_driver", NO_DRIVER
    if running:
        return "running", RUNNING + (f" (player {player})." if player else ".")
    return "ready", READY


__all__ = ["ACCEPTED", "NOTICE_VERSION", "POINTS", "SETTING", "accept", "accepted", "status"]
