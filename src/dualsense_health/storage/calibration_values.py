"""Snapshots of the controller's raw calibration values, so any calibration (even a permanent one) can be restored."""

from __future__ import annotations

import time
from pathlib import Path

from .jsonfile import read_dict, write_dict
from .paths import data_dir


def _file() -> Path:
    return data_dir() / "calibration_values.json"


def _load() -> dict:
    return read_dict(_file())


def _valid(e) -> bool:
    return isinstance(e, dict) and isinstance(e.get("values"), dict)


def snapshots(mac: str) -> list[dict]:
    entries = _load().get(mac, [])
    return [e for e in entries if _valid(e)] if isinstance(entries, list) else []


def remember(mac: str, values: dict[str, int], note: str) -> bool:
    """Store a snapshot if it differs from the last one. Returns True when stored."""
    data = _load()
    entries = [e for e in data.get(mac, []) if _valid(e)] if isinstance(data.get(mac), list) else []
    if entries and entries[-1]["values"] == values:
        return False
    entries.append({"when": time.time(), "note": note, "values": values})
    data[mac] = entries
    write_dict(_file(), data)
    return True
