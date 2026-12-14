"""Same-method bench: current WebEngine Overview vs the Qt Quick 3D prototype. Adapted (copied, not imported) from
tools/presented_bench.py; the parent logic (idle CPU / RSS of the whole process tree, 4 s scripted drag with a 60 fps screen
recording analysed for repeated frames) is identical for both targets.

    uv run python prototypes/qtquick3d/bench.py app   [label]      # the app: MainWindow(simulate="offset"), Overview
    uv run python prototypes/qtquick3d/bench.py proto [label] [extra viewer.py args...]
    uv run python prototypes/qtquick3d/bench.py app-shots <preset> <out.png>   (internal child modes: --child-app)
Window: 1280x820 at (40,60), on top, 60 fps capture. Output JSON: /tmp/dsq3d/<label>.json
"""
from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

WORK = Path("/tmp/dsq3d")
WIN = (40, 60, 1280, 820)
CMD = WORK / "cmd"
HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
T0 = time.perf_counter()


# ------------------------------------------------------------------------------------------ child: the current app
def child_app() -> None:
    os.environ["QT_QPA_PLATFORM"] = "cocoa"
    os.environ["DSH_SILENT"] = "1"
    os.environ.setdefault("DSH_DATA_DIR", tempfile.mkdtemp(prefix="dsh-q3d-"))
    from PySide6.QtCore import QEvent, QPointF, Qt, QTimer
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication

    import dualsense_health.ui.view3d.widget  # noqa: F401  (registers the scheme first)
    from dualsense_health.ui import theme
    from dualsense_health.ui.main_window import MainWindow

    app = QApplication([])
    theme.apply(app, "dark")
    win = MainWindow(simulate="offset")
    win.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
    win.resize(WIN[2], WIN[3])
    px, py = (int(x) for x in os.environ.get("Q3D_POS", f"{WIN[0]},{WIN[1]}").split(","))
    win.move(px, py)
    st: dict = {}

    def ready(payload) -> None:  # model loaded and first frame drawn (the widget's own signal)
        st["ready_ms"] = round((time.perf_counter() - T0) * 1000)
        (WORK / "startup.json").write_text(json.dumps({"first_frame_ms": st["ready_ms"], "page": {
            k: payload.get(k) for k in ("loadMs", "gpu", "triangles")}}))

    hook = QTimer()
    hook.setInterval(2)

    def try_hook() -> None:  # the view is created lazily; hook its ready signal as soon as it exists
        v = win.hero.view
        if v is not None and not st.get("hooked"):
            st["hooked"] = True
            v.ready.connect(ready)
            hook.stop()

    hook.timeout.connect(try_hook)
    hook.start()
    win.show()
    win.raise_()
    win.activateWindow()

    def start_drag(seconds: float) -> None:
        view = win.hero.view
        target = view.focusProxy() or view
        cx, cy = target.width() / 2, target.height() * 0.45
        t0 = time.perf_counter()
        tm = QTimer()
        tm.setInterval(8)

        def ev(kind, x, y, down):
            pos = QPointF(x, y)
            btn = Qt.MouseButton.LeftButton
            e = QMouseEvent(kind, pos, target.mapToGlobal(pos),
                            btn if kind != QEvent.Type.MouseMove else Qt.MouseButton.NoButton,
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
        if c.startswith("drag "):
            start_drag(float(c.split()[1]))
        elif c.startswith("preset "):
            win.hero.view.set_preset(c[7:], animate=True)
        elif c == "fstart":
            win.hero.view.page().runJavaScript("dsh.frameStats(true);")
        elif c == "fstop":
            win.hero.view.page().runJavaScript("JSON.stringify(dsh.frameStats())", 0,
                                               lambda j: (WORK / "frames.json").write_text(j or "{}"))
        elif c.startswith("run "):  # run <cmd> <json kwargs>  (any page command, e.g. camera / studioLight)
            _, name, kw = (c.split(None, 2) + ["{}"])[:3]
            win.hero.view.run(name, **json.loads(kw))
        elif c.startswith("push "):  # push <json payload>: live state for the page (player_leds, mute_led, lightbar ...)
            win.hero.view.push(json.loads(c[5:]))
        elif c.startswith("cw "):
            win.hero.view.set_colourway(c[3:], instant=True)
        elif c.startswith("preseti "):
            win.hero.view.set_preset(c[8:], animate=False)
        elif c.startswith("snap "):  # the page's own render of the 3D scene (WebGL), over the dark stage colour
            from PySide6.QtGui import QColor, QImage, QPainter

            path = c[5:]

            def done(img) -> None:
                out = QImage(img.size(), QImage.Format.Format_RGB32)
                out.fill(QColor("#0b0c10"))
                p = QPainter(out)
                p.drawImage(0, 0, img)
                p.end()
                out.save(path)

            sw, sh = WIN[2], WIN[3]
            if " " in path:  # snap <path> <w> <h>
                path, sw, sh = path.rsplit(None, 2)
                sw, sh = int(sw), int(sh)
            win.hero.view.snapshot(sw, sh, done)
        elif c.startswith("shot "):
            g = win.geometry()
            win.screen().grabWindow(0, g.x(), g.y(), g.width(), g.height()).save(c[5:])
        elif c == "quit":
            os._exit(0)

    p = QTimer()
    p.setInterval(40)
    p.timeout.connect(poll)
    p.start()
    (WORK / "child.pid").write_text(str(os.getpid()))
    app.exec()


# ------------------------------------------------------------------------------------------ parent
def tree_stats(pid: int):
    import psutil

    ps = [psutil.Process(pid)] + psutil.Process(pid).children(recursive=True)
    cpu = rss = 0
    for p in ps:
        try:
            cpu += sum(p.cpu_times()[:2])
            rss += p.memory_info().rss
        except psutil.Error:
            pass
    return cpu, rss, len(ps)


def record(path: Path, seconds: float) -> subprocess.Popen:
    x, y, w, h = WIN
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "avfoundation", "-framerate", "60",
           "-capture_cursor", "0", "-i", "0:none", "-t", str(seconds),
           "-vf", f"crop={w}:{h}:{x}:{y},scale=320:-2", "-c:v", "libx264", "-qp", "0", "-preset", "ultrafast",
           str(path)]
    return subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def analyse(path: Path, w: int = 320) -> dict:  # copied from tools/presented_bench.py
    import numpy as np

    h = int(round(WIN[3] * w / WIN[2] / 2) * 2)
    raw = np.frombuffer(subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path), "-vf", "format=gray", "-f",
                                        "rawvideo", "-"], capture_output=True).stdout, dtype=np.uint8)
    n = raw.size // (w * h)
    fr = raw[: n * w * h].reshape(n, h, w).astype(np.int16)
    cnt = (np.abs(np.diff(fr, axis=0)) > 3).reshape(n - 1, -1).sum(axis=1)
    big = np.where(cnt > 1500)[0]
    if big.size < 10:
        return {"frames": int(n), "drag_frames": 0, "cnt_max": int(cnt.max())}
    a, b = int(big[0]) + 4, int(big[-1]) - 4
    mv = cnt[a: b + 1].astype(float)
    med = np.array([np.median(mv[max(0, i - 4): i + 5]) for i in range(mv.size)])
    uneven = int(((mv > 1.7 * med) | (mv < 0.35 * med)).sum())
    seg = cnt[a: b + 1] > 150
    runs, cur = [], 0
    for ch in seg:
        if not ch:
            cur += 1
        elif cur:
            runs.append(cur)
            cur = 0
    return {"frames": int(n), "drag_frames": int(seg.size), "changed": int(seg.sum()), "dup": int((~seg).sum()),
            "dup_pct": round(100 * float((~seg).mean()), 1), "longest_dup_run": max(runs, default=0),
            "runs_ge2": sum(r >= 2 for r in runs), "effective_fps": round(60 * float(seg.mean()), 1),
            "cnt_median": int(np.median(cnt[a: b + 1])), "uneven_frames": uneven}


def others() -> list[str]:
    """other workers' processes that may put a window on the same screen region (never mine: bench/viewer/shots)"""
    import psutil

    out = []
    for p in psutil.process_iter(["pid", "cmdline"]):
        try:
            cl = " ".join(p.info["cmdline"] or [])
        except psutil.Error:
            continue
        if "dualsense" not in cl and "presented_bench" not in cl and "overview_shots" not in cl:
            continue
        if any(k in cl for k in ("qtquick3d", "dualsense_health.monitor", "psutil")):
            continue
        if "python" in cl and ("tools/" in cl or "-m dualsense_health" in cl):
            out.append(f"{p.info['pid']}:{cl[-70:]}")
    return out


def wait_clear(max_s: float = 600) -> None:
    t0 = time.monotonic()
    while others() and time.monotonic() - t0 < max_s:
        time.sleep(3)
    # a quiet screen for 4 s in a row (workers start their runs back to back)
    t1 = time.monotonic()
    while time.monotonic() - t1 < 15 and time.monotonic() - t0 < max_s:
        if others():
            t1 = time.monotonic()
        time.sleep(0.5)


def start_child(kind: str, extra: list[str]) -> subprocess.Popen:
    WORK.mkdir(exist_ok=True)
    CMD.unlink(missing_ok=True)
    (WORK / "startup.json").unlink(missing_ok=True)
    if kind == "app":
        argv = [sys.executable, str(HERE / "bench.py"), "--child-app"]
    else:
        pos = os.environ.get("Q3D_POS", f"{WIN[0]},{WIN[1]}")
        argv = [sys.executable, str(HERE / "viewer.py"), "--bench", "--size", f"{WIN[2]}x{WIN[3]}", "--pos", pos, *extra]
    return subprocess.Popen(argv, env=dict(os.environ), stdout=subprocess.DEVNULL,
                            stderr=open(WORK / f"{kind}.err", "w"))


def run_once(kind: str, label: str, extra: list[str]) -> dict:
    wait_clear()
    proc = start_child(kind, extra)
    out: dict = {"label": label, "target": kind, "args": extra}
    seen: set = set()
    import threading

    stop = threading.Event()

    def watch() -> None:
        while not stop.is_set():
            seen.update(others())
            stop.wait(1)

    threading.Thread(target=watch, daemon=True).start()
    try:
        time.sleep(float(os.environ.get("BENCH_WARM", "22" if kind == "app" else "14")))
        su = WORK / "startup.json"
        if su.exists() and su.read_text().strip():
            out["startup"] = json.loads(su.read_text())
        pid = proc.pid
        c0, _, _ = tree_stats(pid)
        t0 = time.monotonic()
        time.sleep(6)
        c1, rss, nproc = tree_stats(pid)
        out["idle_cpu_pct"] = round(100 * (c1 - c0) / (time.monotonic() - t0), 1)
        out["idle_rss_mb"] = round(rss / 1e6)
        out["processes"] = nproc
        time.sleep(1.0)
        raw = WORK / f"{label}.mp4"
        norec = bool(os.environ.get("BENCH_NOREC"))
        rec = None if norec else record(raw, 6.5)
        time.sleep(1.2)
        c0, _, _ = tree_stats(pid)
        t0 = time.monotonic()
        (WORK / "frames.json").unlink(missing_ok=True)
        if kind == "app":
            CMD.write_text("fstart")
            time.sleep(0.3)
        CMD.write_text(os.environ.get("BENCH_DRAG", "drag") + " 4.0")
        time.sleep(4.0)
        out["drag_cpu_pct"] = round(100 * (tree_stats(pid)[0] - c0) / (time.monotonic() - t0), 1)
        out["drag_rss_mb"] = round(tree_stats(pid)[1] / 1e6)
        if kind == "app":
            CMD.write_text("fstop")
            time.sleep(0.8)
        if (WORK / "frames.json").exists():
            try:
                fj = json.loads((WORK / "frames.json").read_text())
                out["frames_inproc"] = {k: fj.get(k) for k in ("frames", "fps", "fpsWhileAnimating", "p50", "p95", "p99", "max",
                                                              "dropped", "droppedPct", "p50_ms", "p95_ms", "p99_ms", "max_ms", "over25ms")
                                        if fj.get(k) is not None}
            except ValueError:
                pass
        if rec is not None:
            rec.wait(timeout=30)
            err = rec.stderr.read().decode()[:200] if rec.stderr else ""
            out.update(analyse(raw))
            if err:
                out["ffmpeg_err"] = err
        time.sleep(2)
        c0, _, _ = tree_stats(pid)
        t0 = time.monotonic()
        time.sleep(5)
        out["post_idle_cpu_pct"] = round(100 * (tree_stats(pid)[0] - c0) / (time.monotonic() - t0), 1)
    finally:
        CMD.write_text("quit")
        time.sleep(0.6)
        proc.kill()
    stop.set()
    out["contaminated_by"] = sorted(seen)  # another worker's window/process was live during the run -> rerun
    return out


def parent() -> None:
    kind = sys.argv[1]
    label = sys.argv[2] if len(sys.argv) > 2 else kind
    extra = sys.argv[3:]
    best = None
    for attempt in range(int(os.environ.get("BENCH_TRIES", "4"))):
        out = run_once(kind, label, extra)
        out["attempt"] = attempt + 1
        if best is None or len(out["contaminated_by"]) < len(best["contaminated_by"]):
            best = out
        if not out["contaminated_by"]:
            break
    (WORK / f"{label}.json").write_text(json.dumps(best, indent=1))
    print(json.dumps(best))


if __name__ == "__main__":
    child_app() if "--child-app" in sys.argv else parent()
