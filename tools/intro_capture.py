"""Record the opening titles for real: the app in a window on screen, ffmpeg/avfoundation screen capture, CPU of the tree.

    uv run python tools/intro_capture.py <dark|light> <outdir>

Writes <outdir>/raw.mkv (the whole run, window crop, lossless-ish), <outdir>/summary.json (intro start/end as seen by the
app, CPU % of the whole process tree during the intro and during the settled idle afterwards). Frame extraction is left
to the caller (ffmpeg -ss/-t/-vf fps=3,tile). Output is one JSON line; never prints more.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

WIN = (40, 60, 1280, 820)


def child(mode: str, log: Path) -> None:
    os.environ["QT_QPA_PLATFORM"] = "cocoa"
    os.environ["DSH_SILENT"] = "1"
    os.environ["DSH_INTRO"] = "1"
    os.environ.setdefault("DSH_DATA_DIR", tempfile.mkdtemp(prefix="dsh-intro-"))
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtWidgets import QApplication

    import dualsense_health.ui.view3d.widget  # noqa: F401  (registers the scheme first)
    from dualsense_health.ui import theme
    from dualsense_health.ui.activity import activity
    from dualsense_health.ui.main_window import MainWindow

    app = QApplication([])
    theme.apply(app, mode)
    win = MainWindow(simulate="offset")
    win.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
    win.resize(WIN[2], WIN[3])
    win.move(WIN[0], WIN[1])
    activity().compute = lambda: "front"
    activity().force("front")
    if os.environ.get("DSH_CAP_NO_ENTRANCE") == "1":  # diagnostics: the controller never enters (only the lines are filmed)
        win.hero._start_entrance = lambda: None
    events: dict = {}

    def poll() -> None:
        intro = getattr(win, "intro", None)
        if intro is not None and "start" not in events:
            events["start"] = time.time()
        if intro is not None and getattr(intro, "_handoff_at", None) is not None and "handoff" not in events:
            events["handoff"] = time.time()  # the page's lines fade in under the titles
        if intro is not None and getattr(intro, "_revealed", False) and "revealing" not in events:
            events["revealing"] = time.time()  # the controller's entrance is released
        if intro is None and "start" in events and "end" not in events:
            events["end"] = time.time()
        if "end" in events and "entered" not in events and win.hero.has_entered:
            events["entered"] = time.time()
        log.write_text(json.dumps(events))

    t = QTimer()
    t.setInterval(20)
    t.timeout.connect(poll)
    t.start()
    win.show()
    win.raise_()
    win.activateWindow()
    QTimer.singleShot(30000, app.quit)
    app.exec()


def tree_cpu(pid: int) -> float:
    import psutil

    cpu = 0.0
    for p in [psutil.Process(pid), *psutil.Process(pid).children(recursive=True)]:
        try:
            cpu += sum(p.cpu_times()[:2])
        except psutil.Error:
            pass
    return cpu


def main() -> None:
    mode, out = sys.argv[1], Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    log = out / "events.json"
    log.write_text("{}")
    x, y, w, h = WIN
    raw = out / "raw.mkv"
    ff = subprocess.Popen(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "avfoundation", "-framerate", "60",
                           "-capture_cursor", "0", "-i", "0:none", "-t", "20", "-vf", f"crop={w}:{h}:{x}:{y}",
                           "-c:v", "libx264", "-crf", "12", "-preset", "ultrafast", str(raw)],
                          stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    ff_t0 = time.time() + 0.6  # avfoundation takes a moment to deliver its first frame
    env = dict(os.environ, DSH_SILENT="1")
    proc = subprocess.Popen([sys.executable, __file__, "--child", mode, str(log)], env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    samples: list[tuple[float, float]] = []  # (wall time, cumulative cpu seconds of the tree)
    t_end = time.time() + 19
    while time.time() < t_end and proc.poll() is None:
        try:
            samples.append((time.time(), tree_cpu(proc.pid)))
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.25)
    ev = json.loads(log.read_text() or "{}")
    ff.wait(timeout=30)
    proc.terminate()
    try:
        proc.wait(timeout=8)
    except subprocess.TimeoutExpired:
        proc.kill()

    def cpu_between(a: float, b: float) -> float | None:
        pts = [s for s in samples if a <= s[0] <= b]
        if len(pts) < 2:
            return None
        return round(100 * (pts[-1][1] - pts[0][1]) / (pts[-1][0] - pts[0][0]), 1)

    s, e = ev.get("start"), ev.get("end")
    entered = ev.get("entered")
    summary = {"mode": mode, "video_t0": ff_t0, "intro_start_in_video": round(s - ff_t0, 2) if s else None,
               "intro_s": round(e - s, 2) if s and e else None,
               "handoff_in_video": round(ev["handoff"] - ff_t0, 2) if ev.get("handoff") else None,
               "revealing_in_video": round(ev["revealing"] - ff_t0, 2) if ev.get("revealing") else None,
               "entered_in_video": round(entered - ff_t0, 2) if entered else None,
               "cpu_intro_pct": cpu_between(s, e) if s and e else None,
               "cpu_entrance_pct": cpu_between(e, entered) if e and entered else None,
               "cpu_settled_pct": cpu_between(entered + 3, entered + 9) if entered else None,
               "cpu_per_s_from_intro_start": [cpu_between(s + i, s + i + 1) for i in range(-1, 11)] if s else None,
               "samples": len(samples), "ffmpeg_err": (ff.stderr.read().decode()[-200:] if ff.stderr else "")}
    (out / "summary.json").write_text(json.dumps(summary))
    print(json.dumps(summary))


if __name__ == "__main__":
    if "--child" in sys.argv:
        i = sys.argv.index("--child")
        child(sys.argv[i + 1], Path(sys.argv[i + 2]))
    else:
        main()
