"""Tiny JSON settings shared by the app and the background tracker (no Qt needed)."""

from __future__ import annotations

from pathlib import Path

from ..storage.jsonfile import read_dict, write_dict
from ..storage.paths import data_dir

DEFAULTS = {"background_tracking": False, "reduced_motion": False, "health_notices": True, "sounds": True,
            "music": True, "intro": True,
            "sound_volume": 0.5, "music_volume": 0.5,  # volumes: 50 % = the design level (§46)
            "controller_nav": True, "light_cues": False,
            "controller_colour": "white", "studio_light": None, "light_hint_seen": False,
            "welcome_seen": 0,  # about.WELCOME_VERSION last seen
            "hd_textures": False,  # the 4K model downloaded on purpose (ui/view3d/hdmodel.py); off = the bundled 2K
            "xbox_translator": False, "xbox_translator_accepted": 0,
            "xbox_translator_hide": False,  # hide the DualSense from games (HidHide): opt-in, asked first (owner 12-14)
            "xbox_translator_kind": "xbox",  # what games see: "xbox" or "playstation" (a PS4 controller, §98)
            "cloud_backup": False,  # a snapshot zip in the person's own iCloud Drive / OneDrive (storage/snapshot.py)
            "cloud_backup_folder": "",  # "" = the folder found on this computer; else the one the person chose
            "cloud_backup_last": 0.0,  # when this computer last wrote one
            "restore_offered": False,  # the one unprompted "bring back your history?" on a new computer was asked
            "update_notice": False,  # a quiet line when a new version is out, at most once a day (update_notice.py)
            "update_notice_last": 0.0, "update_notice_seen": "",
            "language": "system"}  # "system" = the OS language if it is one of the 12 (i18n/languages.py), else English
# controller_colour / studio_light: the Overview's 3D controller (ui/widgets/hero3d.py)


def is_scratch() -> bool:
    """A scratch data folder (tests, tools, DSH_DATA_DIR): nothing from the real user's preferences leaks in."""
    import os

    return bool(os.environ.get("DSH_DATA_DIR"))


def _file() -> Path:
    return data_dir() / "settings.json"


def load() -> dict:
    return {**DEFAULTS, **read_dict(_file())}  # a corrupt file is kept aside; the defaults carry on


def save(key: str, value) -> None:
    data = load()
    data[key] = value
    write_dict(_file(), data)  # atomic: the tracker reads this every second
