from __future__ import annotations

import os
import sys
from pathlib import Path


def data_dir() -> Path:
    if override := os.environ.get("DSH_DATA_DIR"):
        base = Path(override)
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / "DualSenseHealth"
    elif sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home())) / "DualSenseHealth"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "DualSenseHealth"
    base.mkdir(parents=True, exist_ok=True)
    return base
