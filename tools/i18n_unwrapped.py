"""List user-visible literals in ui/ that bypass tr():  uv run python tools/i18n_unwrapped.py [path ...] | tail -40"""

import sys
from pathlib import Path

from dualsense_health.i18n import scan

root = scan.PKG
paths = [Path(a).resolve() for a in sys.argv[1:]] or sorted((root / "ui").rglob("*.py")) + [root / "about.py"]
allow = scan.load_allow(Path(__file__).resolve().parents[1] / "tests" / "i18n_allow.txt")
bad = scan.unwrapped(paths, allow)
print("\n".join(bad))
print(f"{len(bad)} unwrapped")
