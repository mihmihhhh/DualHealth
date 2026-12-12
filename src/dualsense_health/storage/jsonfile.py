"""Small JSON files in the data folder (settings, controllers, calibration snapshots and log), done safely:

- writes are atomic (temp file + os.replace), so a crash or a full disk never leaves half a file;
- a file that isn't a JSON object (torn by another tool, edited by hand) is moved aside as `<name>.corrupt-<time>`
  instead of being silently overwritten by the next save, so nothing is lost and the app still starts.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path


def read_dict(path: Path) -> dict:
    """The file's object, or {} when it's missing or unusable (an unusable one is kept aside, never overwritten)."""
    try:
        text = path.read_text()
    except OSError:
        return {}
    try:
        data = json.loads(text)
    except ValueError:
        data = None
    if isinstance(data, dict):
        return data
    try:
        os.replace(path, path.with_name(f"{path.name}.corrupt-{int(time.time())}"))
    except OSError:
        pass
    return {}


def write_dict(path: Path, data: dict) -> None:
    """Atomic write. Raises OSError (full disk, read-only folder): callers decide whether that matters."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2))
    os.replace(tmp, path)
