"""Run the internal health check on the real controller N times, headless, and print each result plus the spread.

Usage: uv run python tools/check_internals.py [runs]      (uses a scratch data folder unless DSH_DATA_DIR is set)
"""

from __future__ import annotations

import os
import statistics
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("DSH_SILENT", "1")
os.environ.setdefault("DSH_DATA_DIR", tempfile.mkdtemp(prefix="dsh-internals-"))

from PySide6.QtWidgets import QApplication  # noqa: E402

from dualsense_health.monitor import lease  # noqa: E402
from dualsense_health.ui.hub import ControllerHub  # noqa: E402
from dualsense_health.ui.internal_check import InternalCheckRunner  # noqa: E402


def pump(app, seconds: float, until=None) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end and not (until and until()):
        app.processEvents()
        time.sleep(0.005)


def main() -> None:
    runs = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    app = QApplication([])
    lease.app_claims()
    hub = ControllerHub()
    hub.start()
    pump(app, 5, lambda: hub.info is not None)
    if hub.info is None:
        print("no controller")
        return
    runner = InternalCheckRunner(hub)
    results = []
    try:
        for k in range(runs):
            got = {}
            runner.finished.connect(lambda r, got=got: got.setdefault("r", r))
            runner.failed.connect(lambda t, got=got: got.setdefault("f", t))
            t0 = time.monotonic()
            runner.start()
            pump(app, 30, lambda got=got: bool(got))
            r = got.get("r")
            print(f"run {k + 1}: {time.monotonic() - t0:.1f} s  {r.headline if r else got.get('f')}")
            if r:
                results.append(r)
                for c in r.checks:
                    print(f"   {c.verdict:5s} {c.name}: {c.result}" + (f"  — {c.detail}" if c.detail else ""))
                print("   " + r.hardware_summary)
            runner.finished.disconnect()
            runner.failed.disconnect()
            pump(app, 0.5)
        med = [r.checks[1].metrics.get("median_ms") for r in results if r.checks[1].metrics]
        if med:
            print(f"command response medians over {len(med)} runs: {min(med):.2f}–{max(med):.2f} ms "
                  f"(spread {statistics.pstdev(med):.2f})")
    finally:
        hub.shutdown()
        lease.app_releases()


if __name__ == "__main__":
    main()
