"""PRESENTED-frame bench: what is actually on the screen while the controller is rotated, plus idle CPU / RSS.

    uv run python tools/presented_bench.py [label] [theme]        # prints one JSON summary, writes /tmp/dsr3/<label>.json

Parent (this process) starts the app as a child process, then:
  1. idle: CPU % and RSS of the whole process tree (app + QtWebEngine helpers) over 6 s of nothing happening;
  2. drag: records the screen with ffmpeg/avfoundation at 60 fps (cropped to the window) while a separate process posts REAL
     OS mouse events (CoreGraphics) that rotate the controller for 4 s; counts how many captured frames repeat the previous
     one (a frame the user did not get) and the longest run of repeats;
  3. the child measures event-loop lateness (a 2 ms QTimer) and samples the main thread's stack during the drag.
Needs screen-recording permission for ffmpeg. The numbers are only comparable run to run on the same machine/display.
"""

from __future__ import annotations

import collections
import json
import math
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

WORK = Path("/tmp/dsr3")
WIN = (40, 60, 1280, 820)  # x, y, w, h in screen points
CMD = WORK / "cmd"
CHILD_OUT = WORK / "child.json"


# ----------------------------------------------------------------------------------------------- child (the app)
def child() -> None:
    os.environ["QT_QPA_PLATFORM"] = "cocoa"
    os.environ["DSH_SILENT"] = "1"
    os.environ.setdefault("DSH_DATA_DIR", tempfile.mkdtemp(prefix="dsh-pbench-"))
    theme_mode = sys.argv[sys.argv.index("--child") + 1] if len(sys.argv) > sys.argv.index("--child") + 1 else "dark"
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtWidgets import QApplication

    import dualsense_health.ui.view3d.widget  # noqa: F401  (registers the scheme first)
    from dualsense_health.ui import theme
    from dualsense_health.ui.main_window import MainWindow

    app = QApplication([])
    theme.apply(app, theme_mode)
    win = MainWindow(simulate="offset")
    win.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)  # above whatever else is on the desktop
    win.resize(WIN[2], WIN[3])
    win.move(WIN[0], WIN[1])
    win.show()
    win.raise_()
    win.activateWindow()
    try:  # make the process the active application (else macOS reports "inactive": the app slows its animations to 8 fps)
        import ctypes
        import ctypes.util

        objc = ctypes.cdll.LoadLibrary(ctypes.util.find_library("objc"))
        objc.objc_getClass.restype = objc.sel_registerName.restype = ctypes.c_void_p
        objc.objc_getClass.argtypes = objc.sel_registerName.argtypes = [ctypes.c_char_p]
        send = objc.objc_msgSend
        send.restype, send.argtypes = ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_void_p]
        ns_app = send(objc.objc_getClass(b"NSApplication"), objc.sel_registerName(b"sharedApplication"))
        send.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_bool]
        send(ns_app, objc.sel_registerName(b"activateIgnoringOtherApps:"), True)
    except Exception:  # noqa: BLE001
        pass
    from dualsense_health.ui.activity import activity

    if os.environ.get("BENCH_FRONT") == "1":  # the window counts as the front one whatever has the focus (else 8 fps)
        activity().compute = lambda: "front"  # (instance override)
        activity().force("front")

    page = os.environ.get("BENCH_PAGE")
    if page:  # measure a testing page instead of the Overview (waves only: no 3D drag there)
        QTimer.singleShot(2500, lambda: win.go(page))
    pre = os.environ.get("BENCH_PRE")  # experiments: Python run in the child 6 s after the start (win, app in scope)
    if pre:
        QTimer.singleShot(6000, lambda: exec(pre, {"win": win, "app": app}))  # noqa: S102

    st = {"on": False, "lag": [], "stacks": collections.Counter(), "last": time.perf_counter(), "n": 0}
    main_id = threading.get_ident()

    def tick() -> None:
        now = time.perf_counter()
        if st["on"]:
            st["lag"].append((now - st["last"]) * 1000 - 2.0)
        st["last"] = now

    lag = QTimer()
    lag.setInterval(2)
    lag.timeout.connect(tick)  # started only while measuring: a 2 ms timer is itself a big idle cost

    def sampler() -> None:
        while True:
            if not st["on"]:
                time.sleep(0.05)
                continue
            time.sleep(0.002)
            f = sys._current_frames().get(main_id)
            if f is None:
                continue
            key = []
            while f is not None and len(key) < 4:
                key.append(f"{Path(f.f_code.co_filename).name}:{f.f_code.co_name}:{f.f_lineno}")
                f = f.f_back
            st["stacks"][" < ".join(key)] += 1
            st["n"] += 1

    threading.Thread(target=sampler, daemon=True).start()

    page_stats: dict = {}

    def finish() -> None:
        lg = sorted(st["lag"])
        q = lambda p: lg[min(len(lg) - 1, int(p * len(lg)))] if lg else 0  # noqa: E731
        top = [[k, v] for k, v in st["stacks"].most_common(8)]
        ps = page_stats.get('s') or {}
        CHILD_OUT.write_text(json.dumps({
            "lag_n": len(lg), "lag_p50": round(q(.5), 2), "lag_p95": round(q(.95), 2), "lag_p99": round(q(.99), 2),
            "lag_max": round(lg[-1], 1) if lg else 0, "lag_over8": sum(x > 8 for x in lg), "samples": st["n"],
            "top": top, "pointer_events": page_stats.get("pm"),
            "page_frames": {k: json.loads(page_stats["f"]).get(k) for k in ("fpsWhileAnimating", "p50", "p95", "p99", "max", "dropped", "droppedPct")} if page_stats.get("f") else None,
            "page": {k: ps.get(k) for k in ("fps", "avgRenderMs", "pixelRatio", "fastFrames", "slowFrames")}}))

    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QMouseEvent

    def start_drag(seconds: float) -> None:
        """Rotate the controller with Qt mouse events sent to the web view's own input widget (the route the stage uses
        to hand a drag to the view): press, sweep left/right with a wobble at ~125 Hz, release."""
        view = win.hero.view
        target = view.focusProxy() or view
        cx, cy = target.width() / 2, target.height() * 0.45
        t0 = time.perf_counter()
        tm = QTimer()
        tm.setInterval(8)

        def ev(kind, x, y, down):
            pos = QPointF(x, y)
            g = target.mapToGlobal(pos)
            btn = Qt.MouseButton.LeftButton
            e = QMouseEvent(kind, pos, g, btn if kind != QEvent.Type.MouseMove else Qt.MouseButton.NoButton,
                            btn if down else Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
            QApplication.sendEvent(target, e)

        ev(QEvent.Type.MouseButtonPress, cx, cy, True)

        def step() -> None:
            t = time.perf_counter() - t0
            if t >= seconds:
                tm.stop()
                ev(QEvent.Type.MouseButtonRelease, cx, cy, False)
                return
            ev(QEvent.Type.MouseMove, cx + 260 * math.sin(t / 0.7), cy + 40 * math.sin(t / 0.9), True)

        tm.timeout.connect(step)
        tm.start()
        st["drag_timer"] = tm

    def poll() -> None:
        if not CMD.exists():
            return
        c = CMD.read_text().strip()
        CMD.unlink()
        if c == "start":
            st.update(on=True, lag=[], stacks=collections.Counter(), n=0, last=time.perf_counter())
            lag.start()
            page_stats.clear()
            win.hero.view.stats(lambda s: None, reset=True)
            win.hero.view.page().runJavaScript("window.__pm=0;addEventListener('pointermove',()=>window.__pm++,true);"
                                               "dsh.frameStats(true);")
        elif c == "stop":
            st["on"] = False
            lag.stop()
            win.hero.view.stats(lambda s: page_stats.__setitem__('s', s))
            win.hero.view.page().runJavaScript("window.__pm", 0, lambda n: page_stats.__setitem__("pm", n))
            win.hero.view.page().runJavaScript("JSON.stringify(dsh.frameStats())", 0,
                                               lambda j: page_stats.__setitem__("f", j))
            QTimer.singleShot(500, finish)
        elif c == "quit":
            os._exit(0)
        elif c.startswith("drag "):
            start_drag(float(c.split()[1]))
        elif c.startswith("js "):  # experiments: run JS in the 3D page
            win.hero.view.page().runJavaScript(c[3:])
        elif c.startswith("py "):  # experiments: exec Python in the child (win, app in scope)
            ns = {"win": win, "app": app, "st": st, "QTimer": QTimer}
            exec(c[3:], ns)  # noqa: S102
            if "out" in ns:
                (WORK / "py.out").write_text(str(ns["out"]))

    p = QTimer()
    p.setInterval(40)
    p.timeout.connect(poll)
    p.start()
    (WORK / "child.pid").write_text(str(os.getpid()))
    app.exec()


# ----------------------------------------------------------------------------------------------- parent
def tree_stats(pid: int) -> tuple[float, int]:
    import psutil

    ps = [psutil.Process(pid)] + psutil.Process(pid).children(recursive=True)
    cpu = rss = 0
    for p in ps:
        try:
            cpu += sum(p.cpu_times()[:2])
            rss += p.memory_info().rss
        except psutil.Error:
            pass
    return cpu, rss


def record(path: Path, seconds: float, crop: tuple | None = None) -> subprocess.Popen:
    x, y, w, h = WIN
    vf = f"crop={w}:{h}:{x}:{y},scale=320:-2" if crop is None else "crop=%d:%d:%d:%d" % (crop[2], crop[3], x + crop[0], y + crop[1])
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "avfoundation", "-framerate", "60",
           "-capture_cursor", "0", "-i", "0:none", "-t", str(seconds),
           "-vf", vf, "-c:v", "libx264", "-qp", "0", "-preset", "ultrafast",
           str(path)]
    return subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def analyse(path: Path, w: int = 320) -> dict:
    import numpy as np

    h = int(round(WIN[3] * w / WIN[2] / 2) * 2)
    raw = np.frombuffer(subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path), "-vf", "format=gray", "-f",
                                        "rawvideo", "-"], capture_output=True).stdout, dtype=np.uint8)
    n = raw.size // (w * h)
    fr = raw[: n * w * h].reshape(n, h, w).astype(np.int16)
    cnt = (np.abs(np.diff(fr, axis=0)) > 3).reshape(n - 1, -1).sum(axis=1)  # changed pixels between captures
    # the drag: the span where big changes happen (the quiet lead-in has only the small sim/lights motion)
    big = np.where(cnt > 1500)[0]
    if big.size < 10:
        return {"frames": int(n), "drag_frames": 0, "cnt_max": int(cnt.max())}
    a, b = int(big[0]) + 4, int(big[-1]) - 4  # trim the press / release ramps
    mv = cnt[a : b + 1].astype(float)
    med = np.array([np.median(mv[max(0, i - 4) : i + 5]) for i in range(mv.size)])
    uneven = int(((mv > 1.7 * med) | (mv < 0.35 * med)).sum())  # a frame that moved far too much / too little
    seg = cnt[a : b + 1] > 150
    runs, cur = [], 0
    for ch in seg:  # a run of unchanged captures between two changed ones = frames that were not presented
        if not ch:
            cur += 1
        elif cur:
            runs.append(cur)
            cur = 0
    return {"frames": int(n), "drag_frames": int(seg.size), "changed": int(seg.sum()), "dup": int((~seg).sum()),
            "dup_pct": round(100 * float((~seg).mean()), 1), "longest_dup_run": max(runs, default=0),
            "runs_ge2": sum(r >= 2 for r in runs), "effective_fps": round(60 * float(seg.mean()), 1),
            "cnt_median": int(np.median(cnt[a : b + 1])), "uneven_frames": uneven}


def analyse_idle(path: Path, w: int, h: int) -> dict:
    """The idle waves: a strip of the window beside the controller where only the waves are. Per consecutive capture, how
    many pixels changed at all (any gray level): a wave that moves EVERY presented frame has no capture with 0."""
    import numpy as np

    raw = np.frombuffer(subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path), "-vf", "format=gray", "-f",
                                        "rawvideo", "-"], capture_output=True).stdout, dtype=np.uint8)
    n = raw.size // (w * h)
    if n < 3:
        return {"idle_error": "no capture (screen-recording permission, or the screen was asleep)"}
    fr = raw[: n * w * h].reshape(n, h, w).astype(np.int16)
    cnt = (np.abs(np.diff(fr, axis=0)) > 0).reshape(n - 1, -1).sum(axis=1)
    moved = cnt > 0
    runs, cur = [], 0
    for ch in moved:
        if not ch:
            cur += 1
        elif cur:
            runs.append(cur)
            cur = 0
    return {"idle_captures": int(n), "idle_changed": int(moved.sum()), "idle_dup": int((~moved).sum()),
            "idle_dup_pct": round(100 * float((~moved).mean()), 1), "idle_longest_dup_run": max(runs, default=0),
            "idle_px_median": int(np.median(cnt)), "idle_effective_fps": round(60 * float(moved.mean()), 1)}


class _Skip(Exception):
    pass


def parent() -> None:
    import psutil  # noqa: F401

    label = sys.argv[1] if len(sys.argv) > 1 else "run"
    theme_mode = sys.argv[2] if len(sys.argv) > 2 else "dark"
    WORK.mkdir(exist_ok=True)
    CMD.unlink(missing_ok=True)
    CHILD_OUT.unlink(missing_ok=True)
    env = dict(os.environ)
    here = Path(__file__).resolve().parent
    proc = subprocess.Popen([sys.executable, str(here / "presented_bench.py"), "--child", theme_mode], env=env,
                            stdout=subprocess.DEVNULL, stderr=open(WORK / "child.err", "w"))
    out: dict = {"label": label, "theme": theme_mode}
    try:
        time.sleep(float(os.environ.get("BENCH_WARM", "22")))
        pid = proc.pid
        c0, _ = tree_stats(pid)
        t0 = time.monotonic()
        time.sleep(6)
        c1, rss = tree_stats(pid)
        out["idle_cpu_pct"] = round(100 * (c1 - c0) / (time.monotonic() - t0), 1)
        out["idle_rss_mb"] = round(rss / 1e6)
        # the idle waves, presented: a strip beside the controller (x 0..110, y 25..75 %), 5 s at 60 fps
        sw, sh = 110, int(WIN[3] * 0.5)
        iraw = WORK / f"{label}-idle.mp4"
        irec = record(iraw, 5.5, crop=(0, int(WIN[3] * 0.25), sw, sh))
        irec.wait(timeout=40)
        out.update(analyse_idle(iraw, sw, sh))
        if "idle_error" in out and irec.stderr:
            out["idle_error"] += ": " + irec.stderr.read().decode()[-160:]
        if os.environ.get("BENCH_PAGE"):
            out["page"] = os.environ["BENCH_PAGE"]
            raise _Skip
        CMD.write_text("start")
        time.sleep(0.2)
        raw = WORK / f"{label}.mp4"
        rec = record(raw, 6.5)
        time.sleep(1.2)
        c0, _ = tree_stats(pid)
        t0 = time.monotonic()
        CMD.write_text('drag 4.0')
        time.sleep(4.0)
        out["drag_cpu_pct"] = round(100 * (tree_stats(pid)[0] - c0) / (time.monotonic() - t0), 1)
        rec.wait(timeout=30)
        err = rec.stderr.read().decode()[:200] if rec.stderr else ""
        CMD.write_text("stop")
        time.sleep(0.6)
        out.update(analyse(raw))
        if err:
            out["ffmpeg_err"] = err
        if CHILD_OUT.exists():
            out["child"] = json.loads(CHILD_OUT.read_text())
        # idle again after the drag (does it settle back to ~0?)
        time.sleep(2)
        c0, _ = tree_stats(pid)
        t0 = time.monotonic()
        time.sleep(5)
        out["post_idle_cpu_pct"] = round(100 * (tree_stats(pid)[0] - c0) / (time.monotonic() - t0), 1)
    except _Skip:
        pass
    finally:
        CMD.write_text("quit")
        time.sleep(0.5)
        proc.kill()
    (WORK / f"{label}.json").write_text(json.dumps(out, indent=1))
    ch = out.pop("child", {})
    print(json.dumps(out))
    print("child", json.dumps({k: v for k, v in ch.items() if k != "top"}))
    for k, v in ch.get("top", [])[:6]:
        print("  ", v, k[:200])


if __name__ == "__main__":
    child() if "--child" in sys.argv else parent()
