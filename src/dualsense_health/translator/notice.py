"""What a person reads, and agrees to, before the Xbox translator is first switched on (§85). Words and state only;
the screens are ui/translator_sheet.py and the PS to Xbox page's switch (ui/pages/xbox.py), which opens this notice
first.

Every sentence must stay true (tests/test_translator.py checks the ones code can check).
"""

from __future__ import annotations

import sys

from ..i18n import tr

SETTING = "xbox_translator"  # on/off, off by default
HIDE_SETTING = "xbox_translator_hide"  # hide the DualSense from games while translating (HidHide)
HIDE_DEFAULT = False  # opt-in (owner, 2026-12-14): HidHide is an extra you install and then confirm
ACCEPTED = "xbox_translator_accepted"  # the NOTICE_VERSION last agreed to (0 = never)
NOTICE_VERSION = 3  # 2: Steam games don't need it; HidHide is rarely needed (§90). 3: anti-cheat is your
# own choice; HidHide is turned on from the PS to Xbox page (owner, 2026-12-14)

TITLE = tr("Xbox translator")
LEAD = tr("Some games only understand Xbox controllers. While this is on, they see your DualSense as an Xbox "
          "controller, and their rumble comes back to the DualSense. Games started from Steam don't need it: Steam "
          "Input already does this.")
POINTS = (
    (tr("You choose what to install"),
     tr("DualHealth never installs drivers. The list below shows what's already on this PC and where to get the "
        "rest, from the makers' own pages.")),
    (tr("Anti-cheat: your own choice"),
     tr("Not fully tested. Online games with strict anti-cheat may block a virtual controller or flag your account. "
        "Using it with them is up to you.")),
    (tr("If a game shows two controllers"),
     tr("Most games see only the Xbox one. If one shows both, install HidHide, then turn on \"Hide the DualSense from "
        "games\" on the PS to Xbox page.")),
    (tr("Stays on this computer"),
     tr("Nothing is sent anywhere. It runs only while DualHealth is open.")),
)
AGREE = tr("Turn it on")
CANCEL = tr("Not now")

# Status lines for the switch (plain words; `status()` picks one).
UNSUPPORTED = tr("Windows only: Mac games already understand the DualSense.")
NO_DRIVER = tr("Needs the ViGEmBus driver, which isn't on this PC. Switch on to see where to get it; DualHealth "
               "doesn't install drivers.")
READY = tr("Off. Games that only understand Xbox controllers won't see the DualSense.")
RUNNING = tr("On: games see an Xbox controller")  # status() says "(player N)." with a sentence of its own

# HidHide is rarely needed (§89–90): only a game that also reads the DualSense shows two controllers. Calm words.
HIDE_NOT_INSTALLED = tr("If a game shows two controllers, the optional HidHide fixes that.")
HIDE_OFF = tr("Hiding is off: a game that also reads the DualSense may show two controllers.")
HIDE_WAITING = tr("Hides the DualSense from games while the translator is on.")
HIDE_ON = tr("Games see one controller: the DualSense is hidden from them until you switch off.")
HIDE_REPLUG = tr("To finish setting up HidHide, unplug and replug the controller (or restart the PC).")
HIDE_BLOCKED_US = tr("HidHide didn't work with DualHealth here, so nothing is hidden. Most games don't need it.")


# What the translator needs, shown on the notice with what's already on this PC. DualHealth installs neither: the
# button only opens the project's official download page in the browser (owner, 2026-12-14: nobody gets drivers they
# didn't ask for; a person who never uses the translator never needs either).
NEEDS_TITLE = tr("What it needs on this PC")
NEEDS = (
    ("vigembus", "ViGEmBus", tr("Required: makes the Xbox controller."),
     "https://github.com/nefarius/ViGEmBus/releases"),
    ("hidhide", "HidHide", tr("Optional, rarely needed: for games that show two controllers."),
     "https://github.com/nefarius/HidHide/releases"),
)
INSTALLED = tr("Installed")
MISSING = tr("Not installed")
GET = tr("Download page")
NEED_VIGEM_FIRST = tr("Install ViGEmBus first (then restart the PC if its installer asks), and come back.")


def requirements() -> list[dict]:
    """[{key, name, why, url, installed, required}] for the notice. Detection only: nothing is installed."""
    from . import hidhide
    from .vigem import driver_installed

    found = {"vigembus": driver_installed(), "hidhide": hidhide.installed()}
    return [{"key": k, "name": n, "why": w, "url": u, "installed": found[k], "required": k == "vigembus"}
            for k, n, w, u in NEEDS]


def ready(reqs: list[dict] | None = None) -> bool:
    """Everything required is there (HidHide is optional)."""
    return all(r["installed"] for r in (reqs if reqs is not None else requirements()) if r["required"])


def accepted(cfg: dict | None = None) -> bool:
    if cfg is None:
        from ..monitor import settings

        cfg = settings.load()
    try:
        return int(cfg.get(ACCEPTED, 0)) >= NOTICE_VERSION
    except (TypeError, ValueError):
        return False


def hide_wanted(cfg: dict | None = None) -> bool:
    """Whether the person turned on hiding the DualSense from games (off until they do)."""
    from ..monitor import settings

    return bool((cfg if cfg is not None else settings.load()).get(HIDE_SETTING, HIDE_DEFAULT))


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
        return "running", (tr("On: games see an Xbox controller (player {n}).", n=player) if player
                           else tr("On: games see an Xbox controller."))
    return "ready", READY


__all__ = ["ACCEPTED", "NEEDS", "NOTICE_VERSION", "POINTS", "SETTING", "accept", "accepted", "ready",
           "requirements", "status"]
