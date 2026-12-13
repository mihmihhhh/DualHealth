"""How light is the app when nobody's looking (§44)? CPU of the whole process in front vs minimised/covered, on the
real controller (default) or the simulator, plus the background tracker on its own.

Usage: uv run python tools/background_bench.py [--sim] [--tracker] [seconds]
Silent, offscreen, scratch data folder. Numbers are % of one core for the whole process.
"""

from __future__ import annotations

import dualsense_health  # noqa: F401  (UTF-8 output on Windows, §70)

import os
import subprocess
import sys
import tempfile
import time

import psutil

os.environ.setdefault("DSH_DATA_DIR", tempfile.mkdtemp(prefix="dsh-bench-"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["DSH_SILENT"] = "1"
os.environ["DSH_REDUCED_MOTION"] = "0"

SIM = "--sim" in sys.argv
SECS = float(next((a for a in sys.argv[1:] if a[0].isdigit()), 8))


ME = psutil.Process()  # psutil, not `resource`: the same numbers on Windows (§70)


def cpu() -> float:
    c = ME.cpu_times()
    return c.user + c.system


def wakeups() -> int:
    s = ME.num_ctx_switches()
    return s.voluntary + s.involuntary


def measure(app, seconds: float) -> tuple[float, float]:
    """Run the real event loop (not a busy pump) for `seconds`; returns (% CPU, context switches per second)."""
    from PySide6.QtCore import QEventLoop, QTimer

    loop = QEventLoop()
    QTimer.singleShot(int(seconds * 1000), loop.quit)
    c0, w0, t0 = cpu(), wakeups(), time.monotonic()
    loop.exec()
    dt = time.monotonic() - t0
    return 100 * (cpu() - c0) / dt, (wakeups() - w0) / dt


def app_bench() -> None:
    from PySide6.QtWidgets import QApplication

    from dualsense_health.monitor import settings
    from dualsense_health.ui import theme
    from dualsense_health.ui.activity import AWAY, BEHIND, FRONT, activity
    from dualsense_health.ui.main_window import PAGES, MainWindow

    settings.save("intro", False)  # scratch data folder: measure the app, not its opening titles
    app = QApplication.instance() or QApplication([])
    theme.apply(app, "dark")
    w = MainWindow(simulate="healthy" if SIM else None)
    w.resize(1440, 900)
    w.show()
    measure(app, 4)  # connect, bloom, music cache
    if w.hub.ds is None:
        print("no controller connected: plug it in, or use --sim")
        return
    print(f"controller: {'simulator' if SIM else w.hub.info.transport_name}, {SECS:g} s per state")
    w.nav.select(PAGES.index("Overview"))
    for label, level in (("front (Overview)", FRONT), ("behind another app", BEHIND), ("minimised / covered", AWAY)):
        activity().force(level)
        measure(app, 0.5)
        c, s = measure(app, SECS)
        print(f"  {label:22s} CPU {c:5.1f} %   wake-ups {s:6.0f}/s")
    activity().force(FRONT)
    w.showMinimized()  # the real path: does the window state alone get us there?
    measure(app, 1.0)
    print(f"  showMinimized() → level {activity().level!r}, hub UI rate {1000 // w.hub._timer.interval()} Hz, "
          f"ambient timer {'on' if w.stage._timer.isActive() else 'off'}")
    w.close()


def tracker_bench() -> None:
    import psutil

    from dualsense_health.monitor import settings

    settings.save("background_tracking", True)  # the scratch data folder only
    env = dict(os.environ)
    p = subprocess.Popen([sys.executable, "-c", "from dualsense_health.monitor.tracker import main; main()"], env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        proc = psutil.Process(p.pid)
        time.sleep(4)
        proc.cpu_percent(None)
        time.sleep(SECS)
        c = proc.cpu_percent(None)
        mem = proc.memory_info().rss / 1e6
        print(f"  background tracker (app closed)   CPU {c:5.1f} %   memory {mem:.0f} MB")
    finally:
        p.terminate()
        p.wait(5)


if __name__ == "__main__":
    if "--tracker" in sys.argv:
        tracker_bench()
    else:
        app_bench()
