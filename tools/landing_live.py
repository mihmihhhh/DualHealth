"""Run the app's "Centre from flicks" calibration on the real controller, without the window (§46).

The result is TEMPORARY (lost when the controller restarts) unless --keep is given afterwards. Scratch data folder.
Usage:  uv run python tools/landing_live.py            # calibrate (follow the prompts printed)
        uv run python tools/landing_live.py --keep     # make the current calibration permanent and verify it
"""

from __future__ import annotations

import dualsense_health  # noqa: F401  (UTF-8 output on Windows, §70)

import os
import sys
import tempfile
import time

os.environ.setdefault("DSH_DATA_DIR", tempfile.mkdtemp(prefix="dsh-landing-"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["DSH_SILENT"] = "1"
os.environ["DSH_REDUCED_MOTION"] = "1"


def say(text: str) -> None:
    print(time.strftime("%H:%M:%S"), text, flush=True)


def calibrate() -> None:
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import QApplication

    from dualsense_health.ui.hub import ControllerHub
    from dualsense_health.ui.pages.landing_centre import LandingCentreRunner

    app = QApplication.instance() or QApplication([])
    hub = ControllerHub(simulate=None)
    hub.start()
    loop = QEventLoop()
    end = time.monotonic() + 5
    while hub.ds is None and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.02)
    if hub.ds is None:
        say("No controller found.")
        return
    runner = LandingCentreRunner(hub)
    result = {}
    runner.status.connect(say)
    last = [None]

    def progress(nl, nr, need):
        if (nl, nr) != last[0]:
            last[0] = (nl, nr)
            say(f"  left {min(nl, need)}/{need}   right {min(nr, need)}/{need}")

    runner.progress.connect(progress)
    runner.finished.connect(lambda ok, b, a, o: (result.update(ok=ok, before=b, after=a, original=o), loop.quit()))
    runner.start()
    QTimer.singleShot(240_000, loop.quit)
    loop.exec()
    if not result.get("before"):
        say("No result. Nothing was changed.")
    else:
        b, a = result["before"], result["after"]
        say(f"RESULT ok={result['ok']}")
        for k in ("LX", "LY", "RX", "RY"):
            say(f"  {k}: average landing {b[k]:6.1f} → {a[k]:6.1f}   (128 = centre)")
        say(f"  values before {result['original']}")
        say(f"  values now    {hub.ds.read_calibration_values()}")
        say("TEMPORARY until the controller restarts. Run with --keep to make it permanent.")
    hub.reader.stop() if hub.reader else None
    # close without touching the calibration (DualSense.close only resets rumble/triggers/speaker)
    hub.ds.close()


def keep() -> None:
    from dualsense_health.device import DualSense
    from dualsense_health.diagnostics.sticks import analyse_rest

    ds = DualSense.open_first()
    values = ds.read_calibration_values()
    say(f"saving {values} permanently…")
    ds.save_calibration_permanently()
    say(f"memory: {ds.nvs_status().value}; restarting the controller to verify…")
    ds.reboot()
    ds.close()
    time.sleep(4)
    for _ in range(20):
        try:
            ds = DualSense.open_first()
            break
        except Exception:  # noqa: BLE001
            time.sleep(0.5)
    after = ds.read_calibration_values()
    say(f"after restart: {after}  ({'kept' if after == values else 'DIFFERENT'})")
    pts = []
    end = time.monotonic() + 3
    while time.monotonic() < end:
        s = ds.read_state(timeout_ms=100)
        if s:
            pts.append(((s.left_x, s.left_y), (s.right_x, s.right_y)))
    for i, side in enumerate(("left", "right")):
        r = analyse_rest([p[i] for p in pts])
        say(f"  {side} rests at {r.mean_x:.1f}, {r.mean_y:.1f} ({r.offset_pct:.1f}% off centre)")
    ds.close()


if __name__ == "__main__":
    keep() if "--keep" in sys.argv else calibrate()
