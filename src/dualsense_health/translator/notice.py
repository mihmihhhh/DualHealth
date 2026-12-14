"""What a person reads, and agrees to, before the Xbox translator is first switched on (§85). Words and state only;
the screens are ui/translator_sheet.py and the PS to Xbox page's switch (ui/pages/xbox.py), which opens this notice
first.

Every sentence must stay true (tests/test_translator.py checks the ones code can check).
"""

from __future__ import annotations

import sys

SETTING = "xbox_translator"  # on/off, off by default
HIDE_SETTING = "xbox_translator_hide"  # hide the DualSense from games while translating (HidHide), on by default
ACCEPTED = "xbox_translator_accepted"  # the NOTICE_VERSION last agreed to (0 = never)
NOTICE_VERSION = 2  # 2: Steam games don't need it; HidHide is rarely needed (§90)

TITLE = "Xbox translator"
LEAD = ("Some games only understand Xbox controllers. While this is on, they see your DualSense as an Xbox "
        "controller, and their rumble comes back to the DualSense. Games started from Steam don't need it: Steam "
        "Input already does this.")
POINTS = (
    ("You choose what to install",
     "DualHealth never installs drivers. The list below shows what's already on this PC and where to get the "
     "rest, from the makers' own pages."),
    ("Not tested with anti-cheat",
     "Not tested yet. Online games with strict anti-cheat may block a virtual controller or flag your "
     "account. Switch it off before playing them."),
    ("If a game shows two controllers",
     "Most games see only the Xbox one. For the few that also see the DualSense, the optional HidHide hides it. "
     "No adaptive triggers while it's on."),
    ("Stays on this computer",
     "Nothing is sent anywhere. It runs only while DualHealth is open."),
)
AGREE = "Turn it on"
CANCEL = "Not now"

# Status lines for the switch (plain words; `status()` picks one).
UNSUPPORTED = "Windows only: Mac games already understand the DualSense."
NO_DRIVER = ("Needs the ViGEmBus driver, which isn't on this PC. Switch on to see where to get it; DualHealth "
             "doesn't install drivers.")
READY = "Off. Games that only understand Xbox controllers won't see the DualSense."
RUNNING = "On: games see an Xbox controller"  # status() adds " (player N)."

# HidHide is rarely needed (§89–90): only a game that also reads the DualSense shows two controllers. Calm words.
HIDE_NOT_INSTALLED = "If a game shows two controllers, the optional HidHide fixes that."
HIDE_OFF = "Hiding is off: a game that also reads the DualSense may show two controllers."
HIDE_WAITING = "Hides the DualSense from games while the translator is on."
HIDE_ON = "Games see one controller: the DualSense is hidden from them until you switch off."
HIDE_REPLUG = "To finish setting up HidHide, unplug and replug the controller (or restart the PC)."
HIDE_BLOCKED_US = "HidHide didn't work with DualHealth here, so nothing is hidden. Most games don't need it."


# What the translator needs, shown on the notice with what's already on this PC. DualHealth installs neither: the
# button only opens the project's official download page in the browser (owner, 2026-12-14: nobody gets drivers they
# didn't ask for; a person who never uses the translator never needs either).
NEEDS_TITLE = "What it needs on this PC"
NEEDS = (
    ("vigembus", "ViGEmBus", "Required: makes the Xbox controller.", "https://github.com/nefarius/ViGEmBus/releases"),
    ("hidhide", "HidHide", "Optional, rarely needed: for games that show two controllers.",
     "https://github.com/nefarius/HidHide/releases"),
)
INSTALLED = "Installed"
MISSING = "Not installed"
GET = "Download page"
NEED_VIGEM_FIRST = "Install ViGEmBus first (then restart the PC if its installer asks), and come back."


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


__all__ = ["ACCEPTED", "NEEDS", "NOTICE_VERSION", "POINTS", "SETTING", "accept", "accepted", "ready",
           "requirements", "status"]
