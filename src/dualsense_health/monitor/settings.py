"""Tiny JSON settings shared by the app and the background tracker (no Qt needed)."""

from __future__ import annotations

from pathlib import Path

from ..storage.jsonfile import read_dict, write_dict
from ..storage.paths import data_dir

DEFAULTS = {"background_tracking": False, "reduced_motion": False, "health_notices": True, "sounds": True,
            "music": True, "intro": True,
            "sound_volume": 0.5, "music_volume": 0.5,
            "controller_nav": True}  # 50 % = the levels the sounds were designed at (§46)


def _file() -> Path:
    return data_dir() / "settings.json"


def load() -> dict:
    return {**DEFAULTS, **read_dict(_file())}  # a corrupt file is kept aside; the defaults carry on


def save(key: str, value) -> None:
    data = load()
    data[key] = value
    write_dict(_file(), data)  # atomic: the tracker reads this every second
