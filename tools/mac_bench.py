"""macOS optimising bench (§95): CPU, wake-ups and memory of the WHOLE process tree (app + QtWebEngineProcess) in each
activity state, on the simulator, with a real (cocoa) window and the real event loop. Also counts what fires.

Usage:  uv run python tools/mac_bench.py [--secs 20] [--out FILE.json] [--engage 600|5]
        --engage N sets DSH_WAVE_ENGAGE_S: 600 = the wave lines keep moving (someone was just there), 5 = they have settled
        child mode (internal): --child
The parent starts the app as a child process, drives it by line commands on stdin (front / min / page N / status /
clear / quit), and samples the tree from outside: CPU and context switches from psutil and, when `sudo -n
powermetrics` works, wake-ups per second from powermetrics (Intr + Pkg idle). It brings the window to the front for a
few seconds at a time and activates Finder to put it BEHIND, so don't run it while you work.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time


# ------------------------------------------------------------------------------------------------ child
def child() -> None:
    import gc

    os.environ.setdefault("DSH_DATA_DIR", tempfile.mkdtemp(prefix="dsh-macbench-"))
    os.environ["DSH_SILENT"] = "1"
    os.environ["DSH_REDUCED_MOTION"] = "0"
    from PySide6.QtCore import QAbstractAnimation, QSocketNotifier, QTimer
    from PySide6.QtWidgets import QApplication

    from dualsense_health.monitor import settings
    from dualsense_health.ui import theme
    from dualsense_health.ui.activity import activity
    from dualsense_health.ui.main_window import PAGES, MainWindow

    settings.save("intro", False)
    app = QApplication.instance() or QApplication([])
    theme.apply(app, "dark")
    w = MainWindow(simulate="healthy")
    w.resize(1100, 760)
    w.move(40, 60)
    w.show()
    counts: dict[str, int] = {}
    wired: set[int] = set()

    def instrument() -> str:
        """Attach a fire counter to every QTimer alive; list the active ones and running animations."""
        out = []
        for o in gc.get_objects():
            try:
                if isinstance(o, QTimer):
                    par = o.parent()
                    key = f"{type(par).__name__ if par is not None else '-'}#{id(o) % 9973}"
                    if id(o) not in wired:
                        wired.add(id(o))
                        o.timeout.connect(lambda k=key: counts.__setitem__(k, counts.get(k, 0) + 1))
                    if o.isActive():
                        out.append(f"{key}@{o.interval()}ms/{o.timerType().name[:4]}")
                elif isinstance(o, QAbstractAnimation) and o.state() == QAbstractAnimation.State.Running:
                    out.append(f"anim:{type(o).__name__}")
            except RuntimeError:
                pass
        return ", ".join(sorted(out))

    vstats: dict = {}

    def view_state() -> str:
        v = getattr(w.hero, "view", None)
        if v is None or not hasattr(v, "is_ready"):
            return "none"
        return f"{type(v).__name__} ready={v.is_ready} paused={v._paused} discarded={getattr(v, '_discarded', '-')} " \
               f"throttled={getattr(v, '_throttled', '-')}"

    def status() -> dict:
        s = w.hub.reader.stats() if w.hub.reader else None
        return {"level": activity().level, "state": app.applicationState().name, "min": w.isMinimized(),
                "exposed": bool(w.windowHandle() and w.windowHandle().isExposed()),
                "reports": s.reports if s else 0, "dropped": s.dropped if s else 0,
                "hub_hz": round(1000 / max(1, w.hub._timer.interval())) if w.hub._timer.isActive() else 0,
                "timers": instrument(), "fires": dict(counts), "view": view_state(), "vstats": vstats.get("v")}

    def handle(line: str) -> None:
        cmd, *arg = line.split()
        if cmd == "front":
            w.showNormal()
            w.raise_()
            w.activateWindow()
            try:
                from AppKit import NSApplication

                NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
            except Exception:  # noqa: BLE001
                pass
        elif cmd == "min":
            w.showMinimized()
        elif cmd == "hide":
            w.hide()
        elif cmd == "page":
            name = " ".join(arg)  # page names may hold spaces
            w.nav.select(PAGES.index(name) if name in PAGES else int(name))
        elif cmd == "clear":
            counts.clear()
        elif cmd == "fastdiscard":  # experiment: release the 3D page after N ms away instead of 5 minutes
            w.hero.view._discard_timer.setInterval(int(arg[0]))
        elif cmd == "shot":  # the window as a PNG (downscaled)
            w.grab().scaledToWidth(560).save(arg[0])
        elif cmd == "vread":  # the page's own counters since the last vread (frames, fps, render ms)
            w.hero.view.stats(lambda d: vstats.__setitem__("v", {k: d.get(k) for k in ("frames", "fps", "avgRenderMs", "idle", "paused")}),
                              reset=True)
        elif cmd == "life":  # experiment: the 3D page's lifecycle state (active / frozen / discarded)
            from PySide6.QtWebEngineCore import QWebEnginePage

            w.hero.view.page().setLifecycleState(getattr(QWebEnginePage.LifecycleState, arg[0].capitalize()))
        print("ACK " + json.dumps({"cmd": line, **(status() if cmd in ("status", "clear") else {})}), flush=True)
        if cmd == "quit":
            app.quit()

    import fcntl

    fcntl.fcntl(0, fcntl.F_SETFL, fcntl.fcntl(0, fcntl.F_GETFL) | os.O_NONBLOCK)
    buf = {"s": ""}
    sn = QSocketNotifier(0, QSocketNotifier.Type.Read)

    def readable() -> None:
        try:
            data = os.read(0, 4096).decode()
        except BlockingIOError:
            return
        if not data:
            app.quit()
            return
        buf["s"] += data
        while "\n" in buf["s"]:
            line, buf["s"] = buf["s"].split("\n", 1)
            if line.strip():
                handle(line.strip())

    sn.activated.connect(readable)
    print("READY", flush=True)
    app.exec()  # the app's own, real event loop
    w.close()


# ------------------------------------------------------------------------------------------------ parent
class Bench:
    def __init__(self) -> None:
        import psutil

        self.psutil = psutil
        self.p = subprocess.Popen([sys.executable, os.path.abspath(__file__), "--child"], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=dict(os.environ))
        assert self.p.stdout.readline().strip() == "READY"
        self.root = psutil.Process(self.p.pid)

    def tell(self, cmd: str) -> dict:
        self.p.stdin.write(cmd + "\n")
        self.p.stdin.flush()
        while True:
            line = self.p.stdout.readline()
            if line.startswith("ACK "):
                return json.loads(line[4:])
            if not line:
                raise RuntimeError("child ended")

    def tree(self) -> list:
        return [self.root] + self.root.children(recursive=True)

    def rss(self) -> int:
        return round(sum(p.memory_info().rss for p in self.tree() if p.is_running()) / 1e6)

    def sample(self, secs: float, with_pm: bool) -> dict:
        ps = self.psutil
        procs = self.tree()
        pids = {p.pid for p in procs}
        t0 = time.monotonic()
        c0 = {p.pid: sum(p.cpu_times()[:2]) for p in procs}

        def sw(p):
            n = p.num_ctx_switches()
            return n.voluntary + n.involuntary

        sw0 = {p.pid: sw(p) for p in procs}
        pm = None
        if with_pm:
            pm = subprocess.Popen(["sudo", "-n", "powermetrics", "--samplers", "tasks", "-n", "1", "-i",
                                   str(int(secs * 1000))], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        time.sleep(secs)
        dt = time.monotonic() - t0
        cpu = wake = 0.0
        for p in procs:
            try:
                cpu += sum(p.cpu_times()[:2]) - c0[p.pid]
                wake += sw(p) - sw0[p.pid]
            except (ps.NoSuchProcess, KeyError):
                pass
        out = {"cpu_pct": round(100 * cpu / dt, 2), "ctxsw_per_s": round(wake / dt), "rss_mb": self.rss()}
        if pm is not None:
            txt = pm.communicate(timeout=secs + 30)[0]
            tot = tot_cpu = 0.0
            for ln in txt.splitlines():
                parts = ln.split()
                for i, tok in enumerate(parts):
                    if tok.isdigit() and int(tok) in pids and len(parts) - i >= 7:
                        try:
                            tot_cpu += float(parts[i + 1])
                            tot += float(parts[i + 5]) + float(parts[i + 6])
                        except ValueError:
                            pass
                        break
            out["pm_cpu_ms_s"] = round(tot_cpu, 1)
            out["pm_wakeups_s"] = round(tot, 1)
        return out


def activate_finder() -> None:
    subprocess.run(["osascript", "-e", 'tell application "Finder" to activate'], capture_output=True, timeout=10)


def main() -> None:
    a = sys.argv
    secs = float(a[a.index("--secs") + 1]) if "--secs" in a else 20
    out_path = a[a.index("--out") + 1] if "--out" in a else None
    if "--engage" in a:
        os.environ["DSH_WAVE_ENGAGE_S"] = a[a.index("--engage") + 1]
    pm_ok = subprocess.run(["sudo", "-n", "true"], capture_output=True).returncode == 0
    b = Bench()
    res: dict = {}
    try:
        b.tell("front")
        time.sleep(8)  # connect, bloom, page and 3D load
        b.tell("page Overview")
        time.sleep(5)
        for label in ("front_idle", "behind", "away_min"):
            if label == "front_idle":
                b.tell("front")
                time.sleep(3)
            elif label == "behind":
                b.tell("front")
                time.sleep(1)
                activate_finder()
                time.sleep(3)
            else:
                b.tell("min")
                time.sleep(3)
            b.tell("clear")
            s0 = b.tell("status")
            m = b.sample(secs, pm_ok)
            s1 = b.tell("status")
            m.update(level=s1["level"], app_state=s1["state"], hub_hz=s1["hub_hz"],
                     reports_per_s=round((s1["reports"] - s0["reports"]) / secs, 1),
                     dropped=s1["dropped"] - s0["dropped"],
                     fires_per_s={k: round(v / secs, 1) for k, v in sorted(s1["fires"].items()) if v},
                     active=s1["timers"])
            res[label] = m
            print(label, json.dumps({k: v for k, v in m.items() if k != "active"})[:600], flush=True)
            print("  active:", m["active"][:500], flush=True)
        b.tell("front")
    finally:
        try:
            b.tell("quit")
        except Exception:  # noqa: BLE001
            pass
        try:
            b.p.wait(10)
        except subprocess.TimeoutExpired:
            b.p.kill()
    if out_path:
        with open(out_path, "w") as f:
            json.dump(res, f, indent=1)


if __name__ == "__main__":
    child() if "--child" in sys.argv else main()
