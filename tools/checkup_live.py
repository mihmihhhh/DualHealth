"""Run the Checkup on the real controller, headless. --hands-off skips the three hands-on steps (no person needed):
internals, drift, vibration and trigger motors are measured for real.

Usage: uv run python tools/checkup_live.py [--hands-off] [runs]
"""

from __future__ import annotations

import os
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("DSH_SILENT", "1")
os.environ.setdefault("DSH_DATA_DIR", tempfile.mkdtemp(prefix="dsh-checkup-"))

from PySide6.QtWidgets import QApplication  # noqa: E402

from dualsense_health.diagnostics import checkup as cu  # noqa: E402
from dualsense_health.monitor import lease  # noqa: E402
from dualsense_health.ui.checkup import CheckupRunner  # noqa: E402
from dualsense_health.ui.hub import ControllerHub  # noqa: E402


def pump(app, seconds: float, until=None) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end and not (until and until()):
        app.processEvents()
        time.sleep(0.005)


def main() -> None:
    hands_off = "--hands-off" in sys.argv
    nums = [a for a in sys.argv[1:] if a.isdigit()]
    runs = int(nums[0]) if nums else 1
    app = QApplication([])
    lease.app_claims()
    hub = ControllerHub()
    hub.start()
    pump(app, 5, lambda: hub.info is not None)
    if hub.info is None:
        print("no controller")
        return
    runner = CheckupRunner(hub)
    if hands_off:
        runner.step.connect(lambda i, _t, _x: runner.skip() if cu.STEPS[i][3] else None)
    try:
        for k in range(runs):
            got = {}
            runner.finished.connect(lambda r, got=got: got.setdefault("r", r))
            runner.failed.connect(lambda t, got=got: got.setdefault("f", t))
            t0 = time.monotonic()
            runner.start()
            pump(app, 120, lambda got=got: bool(got))
            r = got.get("r")
            head = r.headline if r else got.get("f")
            print(f"run {k + 1}: {time.monotonic() - t0:.1f} s  grade {r.grade if r else '-'}  {head}")
            for it in r.items if r else []:
                print(f"   {it.verdict:5s} {it.name}: {it.result}" + (f"  — {it.detail}" if it.detail else ""))
            print("   outputs after:", hub.output.rumble_left, hub.output.rumble_right,
                  "mic muted:", hub.latest().mic_muted if hub.latest() else "?")
            runner.finished.disconnect()
            runner.failed.disconnect()
            pump(app, 1.0)
    finally:
        hub.shutdown()
        lease.app_releases()


if __name__ == "__main__":
    main()
