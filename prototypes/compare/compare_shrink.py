"""Side-by-side: STABLE as shipped vs STABLE with the shrunk textures (prototypes/compare/shrink_glb.py).

    uv run python prototypes/compare/compare_shrink.py [--colourway white]

Both sides are the app's own three.js viewer; only the model file differs. Drag = rotate, scroll = zoom (each side has
its own camera); the bar drives both; S / Screenshot saves to <local media folder>/dualsense-compare/.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
SHRUNK = Path(HERE) / "dualsense_shrink.glb"
OUT = os.path.expanduser("<local media folder>/dualsense-compare")
VIEWS = ["front", "back", "top", "left_grip", "right_grip", "sticks"]

os.environ.setdefault("QT_QPA_PLATFORM", "cocoa")
sys.path.insert(0, os.path.join(REPO, "src"))

from PySide6.QtCore import Qt, QTimer, QUrl  # noqa: E402
from PySide6.QtGui import QImage, QKeySequence, QShortcut  # noqa: E402
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget  # noqa: E402

from dualsense_health.ui.view3d import widget as view3d  # noqa: E402

_resolve = view3d.resolve


def _resolve_with_shrunk(path: str):
    if path == "/model/dualsense_shrink.glb":
        return SHRUNK if SHRUNK.is_file() else None
    return _resolve(path)


view3d.resolve = _resolve_with_shrunk  # the scheme handler looks the name up at call time

class ShrinkView(view3d.DualSenseView3D):
    """The same viewer, pointed at the shrunk model (viewer.html reads ?model=)."""

    def load(self, url) -> None:  # noqa: D102
        u = url.toString()
        if "model=" not in u:
            url = QUrl(u + "&model=model/dualsense_shrink.glb")
        super().load(url)


sys.path.insert(0, HERE)
from compare import STYLE  # noqa: E402

COLOURWAYS = ["white", "midnight_black", "cosmic_red", "volcanic_red", "cobalt_blue", "starlight_blue", "nova_pink",
              "galactic_purple", "sterling_silver", "anniversary_30th"]


class Compare(QWidget):
    def __init__(self, colourway: str) -> None:
        super().__init__()
        self.setObjectName("root")
        self.setWindowTitle("DualSense: STABLE vs STABLE + shrunk textures")
        self.setStyleSheet(STYLE)
        self.colourway = colourway
        self.left = view3d.DualSenseView3D(self, theme="dark", idle=False, tilt=False)
        self.right = ShrinkView(self, theme="dark", idle=False, tilt=False)
        for v in (self.left, self.right):
            v.ready.connect(lambda *_, v=v: (v.set_colourway(self.colourway, instant=True),
                                             v.set_preset("front", animate=False)))
        top = QHBoxLayout()
        for title, sub, oid in (("STABLE", "as shipped · textures 219 MB", "stable"),
                                ("STABLE + SHRINK", "same viewer · textures 106 MB", "latest")):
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
        panes.addWidget(self.left, 1)
        panes.addWidget(self.right, 1)
        bar = QHBoxLayout()
        self.cw_buttons = {}
        for n in COLOURWAYS:
            b = QPushButton(n.replace("_", " ").title().replace("Anniversary 30Th", "30th Anniversary"))
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, n=n: self.set_colourway(n))
            self.cw_buttons[n] = b
            bar.addWidget(b)
        bar.addStretch(1)
        views = QHBoxLayout()
        for v in VIEWS:
            b = QPushButton(v.replace("_", " ").capitalize())
            b.clicked.connect(lambda _=False, v=v: [w.set_preset(v, animate=True) for w in (self.left, self.right)])
            views.addWidget(b)
        views.addStretch(1)
        self.status = QLabel("Zoom right in on the touchpad, grips and back label: that's where a difference would show")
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
        self._mark()

    def _mark(self) -> None:
        for k, b in self.cw_buttons.items():
            b.setChecked(k == self.colourway)

    def set_colourway(self, n: str) -> None:
        self.colourway = n
        self._mark()
        for v in (self.left, self.right):
            v.set_colourway(n)

    def screenshot(self) -> None:
        os.makedirs(OUT, exist_ok=True)
        base = os.path.join(OUT, f"{time.strftime('%H%M%S')}-shrink-{self.colourway}")
        g = self.geometry()
        full = base + "-both.png"
        r = subprocess.run(["screencapture", "-x", "-R", f"{g.x()},{g.y()},{g.width()},{g.height()}", full],
                           capture_output=True)
        if r.returncode != 0 or not os.path.exists(full):
            self.status.setText("Screenshot failed")
            return
        img = QImage(full)
        sx = img.width() / max(1, g.width())
        for name, w in (("stable", self.left), ("shrink", self.right)):
            p = w.mapTo(self, w.rect().topLeft())
            img.copy(int(p.x() * sx), int(p.y() * sx), int(w.width() * sx), int(w.height() * sx)).save(
                f"{base}-{name}.png")
        self.status.setText(f"Saved {os.path.basename(base)}-both / -stable / -shrink.png · see the notes")
        QTimer.singleShot(6000, lambda: self.status.setText("Zoom right in: that's where a difference would show"))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--colourway", default="white")
    a = ap.parse_args()
    if not SHRUNK.is_file():
        sys.exit("run prototypes/compare/shrink_glb.py first")
    QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    app = QApplication(sys.argv)
    w = Compare(a.colourway)
    scr = app.primaryScreen().availableGeometry()
    w.setGeometry(scr.x() + 20, scr.y() + 20, scr.width() - 40, scr.height() - 40)
    w.show()
    w.raise_()
    try:
        import AppKit

        AppKit.NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
    except Exception:  # noqa: BLE001
        pass
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
