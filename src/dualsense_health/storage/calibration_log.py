"""Calibration history per controller (keyed by MAC): what was calibrated, when, before/after, and whether it was
kept permanently and survived a restart. Lets the app check on every connect that the saved calibration still holds."""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .jsonfile import read_dict, write_dict
from .paths import data_dir


@dataclass
class CalibrationEntry:
    kind: str  # "centre" | "range"
    when: float = field(default_factory=time.time)
    before: dict = field(default_factory=dict)  # e.g. {"left": 4.8, "right": 3.3} (% offset) or reach %
    after: dict = field(default_factory=dict)
    permanent: bool = False
    verified_after_restart: bool | None = None
    rest_after: dict = field(default_factory=dict)  # {"left": [x, y], "right": [x, y]} measured after saving


def _file() -> Path:
    return data_dir() / "calibration_history.json"


def _entry(e) -> CalibrationEntry | None:
    if not isinstance(e, dict):
        return None
    try:
        return CalibrationEntry(**{k: v for k, v in e.items() if k in CalibrationEntry.__dataclass_fields__})
    except TypeError:
        return None


def load(mac: str) -> list[CalibrationEntry]:
    entries = read_dict(_file()).get(mac, [])
    return [x for x in map(_entry, entries) if x is not None] if isinstance(entries, list) else []


def append(mac: str, entry: CalibrationEntry) -> None:
    data = read_dict(_file())
    if not isinstance(data.get(mac), list):
        data[mac] = []
    data[mac].append(asdict(entry))
    write_dict(_file(), data)


def append_quietly(mac: str, entry: CalibrationEntry) -> bool:
    """append(), but a full disk or a read-only folder never interrupts the flow that's recording it."""
    try:
        append(mac, entry)
        return True
    except OSError:
        return False


def update_last(mac: str, **changes) -> None:
    data = read_dict(_file())
    entries = data.get(mac)
    if isinstance(entries, list) and entries and isinstance(entries[-1], dict):
        entries[-1].update(changes)
        write_dict(_file(), data)


def last_permanent(mac: str) -> CalibrationEntry | None:
    entries = [e for e in load(mac) if e.permanent]
    return entries[-1] if entries else None
