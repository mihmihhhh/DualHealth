"""What the app is, and what it promises: the first-launch welcome notice and the About facts (§84). Logic and words
only; how they look is the Mac UI session's (an opaque sheet like ui/register.py, after the intro, before the
controller registration).

Every sentence here must stay TRUE. Checked 2026-12-14 against the code (network wording updated 2026-12-16):
- no network code in src/ except two optional actions, each only when the person presses or switches it on, and
  neither sends anything about them: the High-detail textures download (ui/view3d/hdmodel.py: one file from GitHub,
  once) and Check for updates (update_check.py: one request for the latest release; "Download" just opens the release
  page in the browser). v0.1.4: Check for updates can also run by itself, at most once a day, but only if the person
  switched on "Tell me when a new version is out" (update_notice.py, off by default). The only links open the browser
  on a click: the 3D model's credits and that release page;
- v0.1.4: a backup copy can be written to the person's OWN iCloud Drive / OneDrive folder (Backup & sync, off by
  default): files only, written to a folder on this computer that the cloud client syncs; no network code of ours;
- data lives in the data folder (storage/paths.py) and the logs in its logs/ folder;
- the controller is changed permanently only by "Keep permanently", asked first, over the USB cable;
- tracking at login only through the Settings switch (off by default); the tracker opens the controller shared and
  only reads it, and the open app writes only during a test or calibration the person starts, or while the translator
  is on (off by default): hence "DualHealth only reads your controller" (item 12, owner 2026-12-14);
- no drivers installed and Windows settings never changed (the translator, Xbox or PS4, uses ViGEmBus only if it's
  already there, after its own notice: translator/notice.py).
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

from . import __version__, edition
from .i18n import mark, tr

APP_NAME = edition.app_name()  # "DualHealth Lite" in the Lite edition
COPYRIGHT = "Copyright (c) 2026 M"
LICENCE = "MIT License"
NOT_AFFILIATED = tr("DualSense and PlayStation are trademarks of Sony Interactive Entertainment. DualHealth is an "
                    "independent project, not affiliated with or endorsed by Sony.")

# Raise when the promises change: everyone sees the notice again once.
WELCOME_VERSION = 4  # 3: the translator can also be a PS4 controller (§98). 4: DualHealth only reads your controller
SETTING = "welcome_seen"  # the WELCOME_VERSION last acknowledged (0 = never)


@dataclass(frozen=True)
class Point:
    title: str
    text: str


WELCOME_TITLE = tr("Welcome to DualHealth Lite") if edition.lite() else tr("Welcome to DualHealth")
WELCOME_LEAD = tr("All-in-one for your DualSense: a health check that tests every part and keeps a history, and a "
                  "calibrator for stick drift and range.")
if sys.platform == "win32":
    WELCOME_LEAD = tr("All-in-one for your DualSense: a health check that tests every part and keeps a history, a "
                      "calibrator for stick drift and range, and Compatibility for games that don't know the "
                      "DualSense.")
ABOUT_LEAD = WELCOME_LEAD  # About says the same thing, in the same words
WELCOME_POINTS = (
    Point(tr("Stays on this computer"),
          tr("Your history, calibrations and settings are saved here only: no account, no analytics, no ads. Check "
             "for updates goes online only when you press it, and sends nothing about you. You can also switch on a "
             "daily update check and a backup copy in your own iCloud Drive or OneDrive; both are off until you "
             "do.") if edition.lite() else
          tr("Your history, calibrations and settings are saved here only: no account, no analytics, no ads. Two "
             "optional actions go online, only when you press them (High-detail textures, Check for updates), and "
             "send nothing about you. You can also switch on a daily update check and a backup copy in your own "
             "iCloud Drive or OneDrive; both are off until you do.")),
    Point(tr("Changes only what you ask for"),
          tr("Tests and calibrations are temporary until you choose Keep, and a permanent save only happens over the "
             "USB cable. Background tracking and the translator are off until you switch them on. The translator is "
             "optional and needs drivers you install yourself.") if sys.platform == "win32" else
          tr("Tests and calibrations are temporary until you choose Keep, and a permanent save only happens over the "
             "USB cable. Background tracking is off until you switch it on.")),  # the translator is Windows only
    Point(tr("Not made by Sony"),
          tr("An independent app that talks to the controller over the same connection games use.")),
)
READS_ONLY = tr("DualHealth only reads your controller. Your games, Steam Input and other tools keep working as "
                "usual.")
# Windows has the translator, which writes to nothing but a virtual controller and only when the person turns it on
READS_ONLY_WINDOWS = tr("Unless you turn on Compatibility, DualHealth only reads your controller. Your games, Steam "
                        "Input and other tools keep working as usual.")
WELCOME_POINTS = (
    *WELCOME_POINTS[:2],
    Point(tr("Plays well with your other tools"), READS_ONLY_WINDOWS if sys.platform == "win32" else READS_ONLY),
    *WELCOME_POINTS[2:],
)
WELCOME_BUTTON = tr("Got it")
WELCOME_FOOT = tr("You can read this again in Settings ▸ About.")


def welcome_due(cfg: dict | None = None) -> bool:
    """Show the notice: never acknowledged, or acknowledged before the promises changed."""
    if cfg is None:
        from .monitor import settings

        cfg = settings.load()
    try:
        return int(cfg.get(SETTING, 0)) < WELCOME_VERSION
    except (TypeError, ValueError):
        return True


def welcome_seen() -> None:
    """The person pressed "Got it". Never raises: worst case, they see it once more."""
    try:
        from .monitor import settings

        settings.save(SETTING, WELCOME_VERSION)
    except Exception:  # noqa: BLE001
        pass


def welcome_text() -> str:
    """The notice as plain text (screen readers, tests, a fallback dialog)."""
    lines = [WELCOME_TITLE, "", WELCOME_LEAD, ""]
    for p in WELCOME_POINTS:
        lines += [p.title, p.text, ""]
    return "\n".join(lines + [WELCOME_FOOT])


# ------------------------------------------------------------------------------------------ About
def licences_dir() -> Path | None:
    """The folder with every licence text: in the packaged app `licenses/` beside the code, from source the repo."""
    here = Path(__file__).resolve().parent
    for d in (here.parent / "licenses", here.parents[1] / "licenses" if len(here.parents) > 1 else None):
        if d is not None and d.is_dir():
            return d
    return None


def facts() -> list[tuple[str, str]]:
    """(label, value) rows for Settings ▸ About, and for a support message."""
    from . import applog
    from .storage.paths import data_dir

    try:
        import PySide6

        qt = PySide6.__version__
    except Exception:  # noqa: BLE001
        qt = "?"
    edition_row = [(mark("Edition"), tr("Lite: the same app, without the 3D controller."))] if edition.lite() else []
    return [
        (mark("Version"), __version__),
        *edition_row,
        (mark("System"), f"{_os_name()}, Python {sys.version.split()[0]}, Qt {qt}"),
        (mark("Data folder"), str(data_dir())),
        (mark("Logs"), str(applog.log_dir())),
        (mark("Licence"), f"{LICENCE}. {COPYRIGHT}."),
        (mark("Trademarks"), NOT_AFFILIATED),
    ]


def support_text() -> str:
    """Copy-paste block for a bug report: versions and paths only, nothing about the person or their controller."""
    return "\n".join(f"{k}: {v}" for k, v in facts() if k in ("Version", "Edition", "System"))


def _os_name() -> str:
    import platform

    if sys.platform == "win32":
        build = sys.getwindowsversion().build
        return f"Windows {'11' if build >= 22000 else '10'} (build {build})"
    if sys.platform == "darwin":
        return f"macOS {platform.mac_ver()[0]}"
    return platform.platform()


__all__ = ["APP_NAME", "NOT_AFFILIATED", "WELCOME_POINTS", "facts", "licences_dir", "support_text", "welcome_due",
           "welcome_seen", "welcome_text"]
