"""Qt Quick 3D prototype of the DualSense Overview viewer (QUICK FEASIBILITY, not a port).

    uv run python prototypes/qtquick3d/viewer.py [--host widget|window] [--size 1280x820] [--msaa 4] [--no-shadow]
Mouse: drag = orbit (damped), wheel = zoom, Option/Alt+drag = move the key light, double-click = home.
Keys:  1..6 camera presets (front, 3/4, back, top, left grip, sticks); C / V = next / previous colourway;
       L = toggle shadow; Q = quit.
Bench: --bench polls /tmp/dsq3d/cmd (start | drag 4.0 | shot <path> | preset <n> | cw <name> | quit), the same protocol
       as tools/presented_bench.py, driven by prototypes/qtquick3d/bench.py.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time

T0 = time.perf_counter()
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
GLB = os.path.join(REPO, "src/dualsense_health/ui/assets/model/dualsense.glb")
CW_DIR = os.path.join(REPO, "src/dualsense_health/ui/view3d/web/colourways")
WORK = "/tmp/dsq3d"
PRESETS = ["front", "right_grip", "back", "top", "three_q", "sticks"]

os.environ.setdefault("QT_QPA_PLATFORM", "cocoa")

from PySide6.QtCore import QEvent, QMetaObject, QPointF, Qt, QTimer, QUrl, Q_ARG  # noqa: E402
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter, QRadialGradient  # noqa: E402
from PySide6.QtQuick import QQuickView, QQuickWindow  # noqa: E402
from PySide6.QtQuickWidgets import QQuickWidget  # noqa: E402
from PySide6.QtWidgets import QApplication, QMainWindow  # noqa: E402


def ensure_assets() -> None:
    if not os.path.exists(os.path.join(HERE, "studio_env.hdr")):
        import subprocess
        subprocess.run([sys.executable, os.path.join(HERE, "gen_env.py")], check=True)
    pool = os.path.join(HERE, "pool.png")
    if not os.path.exists(pool):  # one wide neutral radial pool, alpha falls to 0 at the rim
        n = 256
        img = QImage(n, n, QImage.Format.Format_ARGB32)
        img.fill(0)
        g = QRadialGradient(n / 2, n / 2, n / 2)
        g.setColorAt(0.0, QColor(255, 255, 255, 255))
        g.setColorAt(0.45, QColor(255, 255, 255, 140))
        g.setColorAt(1.0, QColor(255, 255, 255, 0))
        p = QPainter(img)
        p.fillRect(0, 0, n, n, g)
        p.end()
        img.save(pool)


def load_colourways() -> dict:
    out = {}
    for f in sorted(os.listdir(CW_DIR)):
        if f.endswith(".json"):
            d = json.load(open(os.path.join(CW_DIR, f)))
            out[d["name"]] = {"groups": d["groups"], "label": d.get("label", d["name"])}
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="widget", choices=["widget", "window"])
    ap.add_argument("--size", default="1280x820")
    ap.add_argument("--msaa", type=int, default=4)
    ap.add_argument("--no-shadow", action="store_true")
    ap.add_argument("--colourway", default="white")
    ap.add_argument("--preset", default="front")
    ap.add_argument("--bench", action="store_true")
    ap.add_argument("--prop", action="append", default=[], help="QML root property k=v (tuning)")
    ap.add_argument("--pos", default="40,60")
    a = ap.parse_args()
    w, h = (int(x) for x in a.size.split("x"))
    px, py = (int(x) for x in a.pos.split(","))
    ensure_assets()
    cws = load_colourways()
    names = list(cws)

    app = QApplication([])
    st = {"loaded": False, "first_frame_ms": None, "load_ms": None, "log": []}

    def log(s: str) -> None:
        st["log"].append(s)
        if len(st["log"]) < 400:
            print("[qml]", s[:3000], flush=True)

    if a.host == "widget":
        win = QMainWindow()
        qw = QQuickWidget()
        qw.setResizeMode(QQuickWidget.ResizeMode.SizeRootObjectToView)
        qw.setClearColor(QColor("#0b0c10"))
        win.setCentralWidget(qw)
        view_obj, qwin = qw, None
    else:
        qv = QQuickView()
        qv.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
        qv.setColor(QColor("#0b0c10"))
        win = qv
        view_obj, qwin = qv, qv

    view_obj.setInitialProperties({
        "modelUrl": QUrl.fromLocalFile(GLB), "envUrl": QUrl.fromLocalFile(os.path.join(HERE, "studio_env.hdr")),
        "colourways": cws, "colourway": a.colourway, "shadowOn": not a.no_shadow, "msaa": a.msaa,
        **{k: (x == "true" if x in ("true", "false") else float(x) if x.replace(".", "", 1).replace("-", "", 1).isdigit() else x)
           for k, x in (p.split("=", 1) for p in a.prop)}})
    view_obj.setSource(QUrl.fromLocalFile(os.path.join(HERE, "viewer.qml")))
    root = view_obj.rootObject()
    if root is None:
        print("QML failed:", [e.toString() for e in view_obj.errors()])
        sys.exit(2)
    root.info.connect(log)
    root.leakDone.connect(lambda j: open(os.path.join(WORK, "leak_out.json"), "w").write(j))
    root.auditDone.connect(lambda j: open(os.path.join(WORK, "audit.json"), "w").write(j))
    st["t_loaded"] = None

    def on_loaded(_ms) -> None:
        st["load_ms"] = round((time.perf_counter() - T0) * 1000)
        st["loaded"] = True
        root.setProperty("preset", a.preset)
        QMetaObject.invokeMethod(root, "setPreset", Q_ARG("QVariant", a.preset), Q_ARG("QVariant", True))

    root.loaded.connect(on_loaded)
    if root.property("loadDone"):  # RuntimeLoader finished synchronously inside setSource
        log(root.property("infoText"))
        on_loaded(0)

    def attach_frame_probe() -> None:
        quick = qwin or qw.quickWindow()

        def swapped() -> None:
            if st.get("rec") is not None:
                st["rec"].append(time.perf_counter())
            if st["loaded"] and st["first_frame_ms"] is None:
                st["first_frame_ms"] = round((time.perf_counter() - T0) * 1000)
                print(f"[startup] model loaded at {st['load_ms']} ms, first frame after load at "
                      f"{st['first_frame_ms']} ms", flush=True)
            st["frames"] = st.get("frames", 0) + 1

        quick.afterFrameEnd.connect(swapped)
        print("[gfx]", quick.rendererInterface().graphicsApi(), flush=True)

    attach_frame_probe()
    win.resize(w, h)
    win.setGeometry(px, py, w, h)
    if a.host == "widget":
        win.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
    else:
        win.setFlag(Qt.WindowType.WindowStaysOnTopHint)
    win.show()
    win.raise_()
    if a.host == "widget":
        win.activateWindow()

    def call(name: str, *args) -> None:
        QMetaObject.invokeMethod(root, name, *[Q_ARG("QVariant", x) for x in args])

    # ----------------------------------------------------------------- keys
    cur = {"cw": names.index(a.colourway) if a.colourway in names else 0, "shadow": not a.no_shadow}

    from PySide6.QtCore import QObject

    class KeyFilter(QObject):
        def eventFilter(self, o, e):  # noqa: N802
            if e.type() == QEvent.Type.KeyPress:
                k = e.key()
                if Qt.Key.Key_1 <= k <= Qt.Key.Key_6:
                    call("setPreset", PRESETS[k - Qt.Key.Key_1], False)
                elif k in (Qt.Key.Key_C, Qt.Key.Key_V):
                    cur["cw"] = (cur["cw"] + (1 if k == Qt.Key.Key_C else -1)) % len(names)
                    call("applyColourway", names[cur["cw"]])
                elif k == Qt.Key.Key_L:
                    cur["shadow"] = not cur["shadow"]
                    root.setProperty("shadowOn", cur["shadow"])
                elif k == Qt.Key.Key_Q:
                    app.quit()
            return False

    kf = KeyFilter()
    app.installEventFilter(kf)

    # ----------------------------------------------------------------- bench protocol
    if a.bench:
        os.makedirs(WORK, exist_ok=True)
        cmd = os.path.join(WORK, "cmd")
        timers: dict = {}

        def grab(path: str) -> None:
            if a.host == "window":  # in-process render of the scene graph (no screen involved)
                qv.grabWindow().save(path)
            else:
                g = win.geometry()
                win.screen().grabWindow(0, g.x(), g.y(), g.width(), g.height()).save(path)

        def start_drag(seconds: float, mods=Qt.KeyboardModifier.NoModifier) -> None:
            target = qw if a.host == "widget" else qv
            cx, cy = w / 2, h * 0.45
            t0 = time.perf_counter()
            tm = QTimer()
            tm.setInterval(8)

            def ev(kind, x, y, down):
                pos = QPointF(x, y)
                btn = Qt.MouseButton.LeftButton
                g = target.mapToGlobal(pos) if a.host == "widget" else target.mapToGlobal(pos.toPoint())
                e = QMouseEvent(kind, pos, g, btn if kind != QEvent.Type.MouseMove else Qt.MouseButton.NoButton,
                                btn if down else Qt.MouseButton.NoButton, mods)
                QApplication.sendEvent(target, e)

            ev(QEvent.Type.MouseButtonPress, cx, cy, True)
            st["rec"] = []

            def step() -> None:
                t = time.perf_counter() - t0
                if t >= seconds:
                    tm.stop()
                    ev(QEvent.Type.MouseButtonRelease, cx, cy, False)
                    ts, st["rec"] = st["rec"], None
                    iv = sorted((b - a) * 1000 for a, b in zip(ts, ts[1:]))
                    if iv:
                        q = lambda p: round(iv[min(len(iv) - 1, int(p * len(iv)))], 2)  # noqa: E731
                        json.dump({"frames": len(ts), "fps": round(len(ts) / seconds, 1), "p50_ms": q(.5), "p95_ms": q(.95),
                                   "p99_ms": q(.99), "max_ms": round(iv[-1], 1),
                                   "over25ms": sum(x > 25 for x in iv)}, open(os.path.join(WORK, "frames.json"), "w"))
                    return
                ev(QEvent.Type.MouseMove, cx + 260 * math.sin(t / 0.7), cy + 40 * math.sin(t / 0.9), True)

            tm.timeout.connect(step)
            tm.start()
            timers["drag"] = tm

        def poll() -> None:
            if not os.path.exists(cmd):
                return
            c = open(cmd).read().strip()
            os.unlink(cmd)
            if c.startswith("drag "):
                start_drag(float(c.split()[1]))
            elif c.startswith("ldrag "):  # Option+drag: moves the key light (shadow map + lighting recomputed per frame)
                start_drag(float(c.split()[1]), Qt.KeyboardModifier.AltModifier)
            elif c.startswith("shot "):
                grab(c[5:])
            elif c.startswith("preset "):
                call("setPreset", c[7:], False)
            elif c.startswith("preseti "):
                call("setPreset", c[8:], True)
            elif c.startswith("cw "):
                call("applyColourway", c[3:])
            elif c.startswith("leakpick "):
                call("leakPick", json.load(open(c[9:])))
            elif c == "audit":
                call("audit")
            elif c.startswith("cam "):  # cam yaw pitch dist fx fy fz  (exact pose, degrees / cm)
                call("setCam", *[float(x) for x in c[4:].split()])
            elif c.startswith("look "):  # look px py pz tx ty tz ux uy uz  (viewer frame, cm)
                call("setLook", *[float(x) for x in c[5:].split()])
            elif c.startswith("light "):
                az, el = (float(x) for x in c[6:].split(","))
                root.setProperty("lightAz", az)
                root.setProperty("lightEl", el)
            elif c.startswith("prop "):
                _, k, val = c.split(None, 2)
                try:
                    root.setProperty(k, (val == "true") if val in ("true", "false") else float(val))
                except ValueError:
                    root.setProperty(k, val)
            elif c.startswith("shadow "):
                root.setProperty("shadowOn", c[7:] == "1")
            elif c == "quit":
                os._exit(0)

        pt = QTimer()
        pt.setInterval(40)
        pt.timeout.connect(poll)
        pt.start()
        with open(os.path.join(WORK, "child.pid"), "w") as f:
            f.write(str(os.getpid()))
        with open(os.path.join(WORK, "startup.json"), "w"):
            pass

        def write_startup() -> None:
            if st["first_frame_ms"] is not None:
                json.dump({"load_ms": st["load_ms"], "first_frame_ms": st["first_frame_ms"]},
                          open(os.path.join(WORK, "startup.json"), "w"))
            else:
                QTimer.singleShot(200, write_startup)

        write_startup()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
