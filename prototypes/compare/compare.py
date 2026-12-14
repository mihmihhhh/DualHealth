"""Side-by-side compare: STABLE (the app's three.js viewer) vs LATEST (the Qt Quick 3D prototype).

    uv run python prototypes/compare/compare.py [--colourway white]

Each side: drag = rotate, scroll = zoom (each side has its own camera).
Bar: colourway, camera-preset and Player LED / Mute LED buttons drive BOTH sides; "Screenshot" (or the S key) saves what you see,
the whole window plus each side, to <local media folder>/dualsense-compare/.
"""
from __future__ import annotations

import argparse
import importlib.util
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
PROTO = os.path.join(REPO, "prototypes", "qtquick3d")
OUT = os.path.expanduser("<local media folder>/dualsense-compare")
VIEWS = ["front", "back", "top", "left_grip", "right_grip", "sticks"]
VIEW_LABELS = {"front": "Front", "back": "Back", "top": "Top", "left_grip": "Left grip", "right_grip": "Right grip",
               "sticks": "Sticks"}

os.environ.setdefault("QT_QPA_PLATFORM", "cocoa")
sys.path.insert(0, os.path.join(REPO, "src"))

from PySide6.QtCore import QMetaObject, Qt, QTimer, QUrl, Q_ARG  # noqa: E402
from PySide6.QtGui import QColor, QImage, QKeySequence, QShortcut  # noqa: E402
from PySide6.QtQuickWidgets import QQuickWidget  # noqa: E402
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QLabel, QPushButton, QVBoxLayout,  # noqa: E402
                               QWidget)

from dualsense_health.ui.view3d import widget as view3d  # noqa: E402  (registers the scheme before the app)


def _load_proto():
    spec = importlib.util.spec_from_file_location("proto_viewer", os.path.join(PROTO, "viewer.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


STYLE = """
QWidget#root { background: #0b0c10; }
QLabel.tag { color: #e9ecf2; font-size: 13px; font-weight: 600; letter-spacing: 1.5px; padding: 6px 12px;
             border-radius: 12px; background: rgba(255,255,255,0.07); border: 1px solid rgba(255,255,255,0.12); }
QLabel#latest { color: #ffffff; background: rgba(120,140,255,0.22); border: 1px solid rgba(150,165,255,0.45); }
QLabel.sub { color: #8a90a0; font-size: 11px; }
QPushButton { color: #dfe3ea; background: rgba(255,255,255,0.06); border: 1px solid rgba(255,255,255,0.12);
              border-radius: 13px; padding: 5px 12px; font-size: 12px; }
QPushButton:hover { background: rgba(255,255,255,0.12); }
QPushButton:checked { background: rgba(255,255,255,0.88); color: #0b0c10; }
QPushButton#shot { background: #ffffff; color: #0b0c10; font-weight: 600; padding: 6px 16px; }
QLabel#status { color: #9aa1af; font-size: 11px; }
"""


class Compare(QWidget):
    def __init__(self, colourway: str) -> None:
        super().__init__()
        self.setObjectName("root")
        self.setWindowTitle("DualSense compare: STABLE vs LATEST")
        self.setStyleSheet(STYLE)
        proto = _load_proto()
        proto.ensure_assets()
        self.cws = proto.load_colourways()
        self.names = list(self.cws)
        self.colourway = colourway if colourway in self.names else self.names[0]

        # -------- STABLE: the app's viewer
        self.stable = view3d.DualSenseView3D(self, theme="dark", idle=False, tilt=False,
                                             log=lambda m: None)
        self.stable.ready.connect(lambda *_: self._stable_ready())
        # -------- LATEST: the Qt Quick 3D prototype
        self.latest = QQuickWidget(self)
        self.latest.setResizeMode(QQuickWidget.ResizeMode.SizeRootObjectToView)
        self.latest.setClearColor(QColor("#0b0c10"))
        self.latest.setInitialProperties({
            "modelUrl": QUrl.fromLocalFile(proto.GLB),
            "envUrl": QUrl.fromLocalFile(os.path.join(PROTO, "studio_env.hdr")),
            "colourways": self.cws, "colourway": self.colourway, "shadowOn": True, "msaa": 4})
        self.latest.setSource(QUrl.fromLocalFile(os.path.join(PROTO, "viewer.qml")))
        self.root = self.latest.rootObject()

        # -------- layout: labels over each side, controls at the bottom
        top = QHBoxLayout()
        for title, sub, oid in (("STABLE", "current app · three.js", "stable"),
                                ("LATEST", "native · Qt Quick 3D", "latest")):
            col = QHBoxLayout()
            col.addStretch(1)
            t = QLabel(title)
            t.setProperty("class", "tag")
            t.setObjectName(oid)
            s = QLabel(sub)
            s.setProperty("class", "sub")
            col.addWidget(t)
            col.addSpacing(8)
            col.addWidget(s)
            col.addStretch(1)
            top.addLayout(col, 1)
        panes = QHBoxLayout()
        panes.setSpacing(6)
        panes.addWidget(self.stable, 1)
        panes.addWidget(self.latest, 1)

        bar = QHBoxLayout()
        self.cw_buttons: dict[str, QPushButton] = {}
        for n in self.names:
            b = QPushButton(self.cws[n]["label"].split(" (")[0].replace("PlayStation ", ""))
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, n=n: self.set_colourway(n))
            self.cw_buttons[n] = b
            bar.addWidget(b)
        bar.addStretch(1)
        views = QHBoxLayout()
        for v in VIEWS:
            b = QPushButton(VIEW_LABELS[v])
            b.clicked.connect(lambda _=False, v=v: self.set_view(v))
            views.addWidget(b)
        views.addSpacing(14)
        # live-state toggles drive BOTH sides (STABLE gets the payload the app would push; LATEST its ledMask / muteLed props)
        self.led_btn = QPushButton("Player LED")
        self.led_btn.setCheckable(True)
        self.led_btn.setChecked(True)
        self.led_btn.clicked.connect(self._push_state)
        self.mute_btn = QPushButton("Mute LED")
        self.mute_btn.setCheckable(True)
        self.mute_btn.clicked.connect(self._push_state)
        views.addWidget(self.led_btn)
        views.addWidget(self.mute_btn)
        views.addStretch(1)
        self.status = QLabel("Drag to rotate · scroll to zoom · each side has its own camera")
        self.status.setObjectName("status")
        views.addWidget(self.status)
        views.addSpacing(10)
        shot = QPushButton("Screenshot  (S)")
        shot.setObjectName("shot")
        shot.clicked.connect(self.screenshot)
        views.addWidget(shot)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)
        lay.addLayout(top)
        lay.addLayout(panes, 1)
        lay.addLayout(bar)
        lay.addLayout(views)
        QShortcut(QKeySequence("S"), self, activated=self.screenshot)
        self._mark(self.colourway)

    # ------------------------------------------------------------------ actions
    def _stable_ready(self) -> None:
        self.stable.set_colourway(self.colourway, instant=True)
        self.stable.set_preset("front", animate=False)
        self._push_state()

    def _push_state(self) -> None:
        """The same live state on both sides: blue light bar, player 1 LED (middle) on/off, mute LED on/off (STABLE shows no light at all
        until the app pushes a payload, LATEST shows its defaults: without this the two sides would not light the same)."""
        led, mute = self.led_btn.isChecked(), self.mute_btn.isChecked()
        self.stable.push({"live": True, "lightbar": [0, 0, 255], "player_leds": 4 if led else 0, "player_brightness": 2,
                          "mute_led": 1 if mute else 0})
        if self.root is not None:
            self.root.setProperty("ledMask", 4 if led else 0)
            self.root.setProperty("muteLed", 1 if mute else 0)

    def _call(self, name: str, *args) -> None:
        if self.root is not None:
            QMetaObject.invokeMethod(self.root, name, *[Q_ARG("QVariant", a) for a in args])

    def _mark(self, n: str) -> None:
        for k, b in self.cw_buttons.items():
            b.setChecked(k == n)

    def set_colourway(self, n: str) -> None:
        self.colourway = n
        self._mark(n)
        self.stable.set_colourway(n)
        self._call("applyColourway", n)

    def set_view(self, v: str) -> None:
        self.stable.set_preset(v, animate=True)
        self._call("setPreset", v, False)

    def screenshot(self) -> None:
        os.makedirs(OUT, exist_ok=True)
        stamp = time.strftime("%H%M%S")
        base = os.path.join(OUT, f"{stamp}-{self.colourway}")
        self.activateWindow()
        g = self.geometry()  # client area, global points
        full = base + "-both.png"
        # what is on screen (both renderers composite natively; grabbing widgets misses the GPU layers)
        r = subprocess.run(["screencapture", "-x", "-R", f"{g.x()},{g.y()},{g.width()},{g.height()}", full],
                           capture_output=True)
        if r.returncode != 0 or not os.path.exists(full):
            self.status.setText("Screenshot failed (screen-recording permission?)")
            return
        img = QImage(full)
        sx = img.width() / max(1, g.width())
        for name, w in (("stable", self.stable), ("latest", self.latest)):
            p = w.mapTo(self, w.rect().topLeft())
            img.copy(int(p.x() * sx), int(p.y() * sx), int(w.width() * sx), int(w.height() * sx)).save(
                f"{base}-{name}.png")
        self.status.setText(f"Saved {os.path.basename(base)}-both / -stable / -latest.png  ·  see the notes")
        QTimer.singleShot(6000, lambda: self.status.setText(
            "Drag to rotate · scroll to zoom · each side has its own camera"))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--colourway", default="white")
    a = ap.parse_args()
    QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    app = QApplication(sys.argv)
    w = Compare(a.colourway)
    scr = app.primaryScreen().availableGeometry()
    w.setGeometry(scr.x() + 20, scr.y() + 20, scr.width() - 40, scr.height() - 40)
    w.show()
    w.raise_()
    w.activateWindow()
    try:  # bring the window to the front even when launched from a background shell
        import AppKit

        AppKit.NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
    except Exception:  # noqa: BLE001
        pass
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
