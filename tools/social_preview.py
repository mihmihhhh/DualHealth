"""The repo's social preview (docs/assets/social-preview.png, 1280×640): the card GitHub shows when the link is shared.
A macro product shot of the controller on pure black (no icon, no waves, no box), the name, one line, and a pill.

    uv run python tools/social_preview.py                  # the chosen angle (DEFAULT_ANGLE), with the pill
    uv run python tools/social_preview.py --no-pill        # the same without the "Windows · macOS · Free" pill
    uv run python tools/social_preview.py --angle 2        # another macro angle (1..3, see ANGLES)
    uv run python tools/social_preview.py --angle 3 --out /some/folder/x.png    # write somewhere else

How the picture is made: the app's own 3D viewer (ui/view3d/web, the GLB it loads) is opened in an on-screen window
(QtWebEngine needs a real screen; ~15 s, nothing is clicked), the light bar at the firmware's default blue, and
the page's `dsh.snapshot(w, h, pose)` renders ONE frame at 2560×1280 from a custom camera on a TRANSPARENT canvas.
The wave lines and the page background are CSS layers behind the canvas, so they are not in the picture at all.
The card is composed at 2× over #000000 and downscaled, so the macro view stays sharp. The `pose` argument of
snapshot() exists only for this tool: the app itself never passes one.

The 4K-texture model (assets/model-hd/dualsense_4k.glb, the file behind Settings ▸ "High-detail textures") is served
instead of the bundled 2K one, for this run only (the two lookups in ui/view3d/hdmodel.py are patched in this process;
nothing is installed, no setting is saved). A scratch data folder is used, never the real one.

Upload the result in the repo's Settings ▸ General ▸ Social preview (GitHub has no file convention for it).
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from PySide6.QtGui import QImage

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "docs" / "assets"
HD_MODEL = ROOT / "assets" / "model-hd" / "dualsense_4k.glb"
W, H = 1280, 640  # the card (GitHub's recommended size); everything is drawn at SCALE× and downscaled
SCALE = 2

os.environ["DSH_DATA_DIR"] = tempfile.mkdtemp(prefix="dsh-social-")  # scratch: never the real data folder
os.environ["DSH_SILENT"] = "1"
os.environ.setdefault("QT_QPA_PLATFORM", "windows" if sys.platform == "win32" else "cocoa")

# Camera poses, model metres (+Y = the face, -Z = the trigger edge, +X = the player's right). `shift` moves the picture
# inside the card (fractions of its size; + = right / down), `fade` = (x0, x1) as fractions of the card width: fully
# black up to x0, fully the picture from x1 (the soft fade that keeps the text clear).
ANGLES = {
    # 1: high three-quarter from the player's side: the touchpad edge with its blue light, both sticks, the face buttons
    1: {"pos": (0.12, 0.10, 0.10), "target": (0.02, 0.0, -0.02), "fov": 30, "shift": (0.22, 0.0), "fade": (0.32, 0.55)},
    # 2: low, from the player's side, looking along the grip: the underside of the left grip and the sticks' bases
    2: {"pos": (0.07, 0.04, 0.17), "target": (0.0, 0.01, 0.0), "fov": 30, "shift": (0.20, 0.0), "fade": (0.34, 0.58)},
    # 3: low, from the left: the left grip fills the frame, the D-pad and both sticks behind it
    3: {
        "pos": (-0.13, 0.04, 0.09),
        "target": (-0.02, 0.005, -0.01),
        "fov": 30,
        "shift": (0.20, 0.0),
        "fade": (0.34, 0.58),
    },
}
DEFAULT_ANGLE = 2  # owner's pick, 2026-12-15: low shot along the grip
TITLE, SUBTITLE, PILL = "DualHealth", "A health check for your\nPS5 DualSense controller.", "Windows · macOS · Free"


def render_controller(angle: int) -> QImage:
    """One frame of the app's 3D viewer from ANGLES[angle]: RGBA, SCALE×(W, H), transparent around the controller."""
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QApplication

    import dualsense_health.ui.view3d.widget as widget
    from dualsense_health.ui.view3d import hdmodel
    from dualsense_health.ui.view3d.state import rest_payload

    if HD_MODEL.is_file():  # the 4K textures, for this process only
        hdmodel.hd_wanted = lambda: True
        hdmodel.hd_path = lambda: HD_MODEL
    app = QApplication.instance() or QApplication([])

    def pump(seconds: float) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            app.processEvents()
            time.sleep(0.005)

    view = widget.DualSenseView3D(theme="dark", reduced_motion=True, idle=False, tilt=False)
    view.resize(800, 500)
    view.move(80, 60)
    view.show()
    view.raise_()
    for _ in range(300):  # the model + textures load
        pump(0.1)
        if view.is_ready:
            break
    else:
        raise SystemExit("the 3D viewer did not become ready (WebGL / a real screen is needed)")
    view.set_credit("hidden")
    live = rest_payload("dark")
    live.update(live=True, lightbar=[0, 0, 255])  # the firmware's default blue
    view.push(live)
    pump(4.0)  # textures decode, the light bar fades in

    pose = {k: ANGLES[angle][k] for k in ("pos", "target", "fov", "shift")}  # tuples become JSON arrays
    out: list[str | None] = []
    view.page().runJavaScript(f"dsh.snapshot({W * SCALE}, {H * SCALE}, {json.dumps(pose)})", 0, out.append)
    for _ in range(300):
        pump(0.1)
        if out:
            break
    view.close()
    if not out or not out[0]:
        raise SystemExit("the viewer returned no picture")
    img = QImage()
    img.loadFromData(base64.b64decode(out[0].split(",", 1)[1]), "PNG")
    return img


def compose(angle: int, pill: bool) -> QImage:
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPainterPath

    s = SCALE
    ctrl = render_controller(angle).convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    x0, x1 = ANGLES[angle]["fade"]
    m = QPainter(ctrl)  # the soft fade into black on the text side
    fade = QLinearGradient(QPointF(x0 * ctrl.width(), 0), QPointF(x1 * ctrl.width(), 0))
    fade.setColorAt(0.0, QColor(0, 0, 0, 0))
    fade.setColorAt(1.0, QColor(0, 0, 0, 255))
    m.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
    m.fillRect(ctrl.rect(), fade)
    m.end()

    img = QImage(W * s, H * s, QImage.Format.Format_RGB32)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.fillRect(0, 0, W * s, H * s, QColor(0, 0, 0))  # pure black: the whole background
    p.drawImage(0, 0, ctrl)

    family = "Segoe UI" if sys.platform == "win32" else ".AppleSystemUIFont"  # SF on a Mac

    def font(px: int, weight: QFont.Weight) -> QFont:
        f = QFont(family)
        f.setPixelSize(px * s)
        f.setWeight(weight)
        return f

    # the text block (title, subtitle, pill), centred vertically as one group
    title_h, gap1, sub_h, gap2, pill_h = 84, 18, 72, 40, 42
    block = title_h + gap1 + sub_h + (gap2 + pill_h if pill else 0)
    y = (H - block) / 2
    left = 80

    def text(x: float, y: float, px: int, weight: QFont.Weight, colour: str, string: str, w: float, h: float) -> None:
        p.setFont(font(px, weight))
        p.setPen(QColor(colour))
        flags = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap)
        p.drawText(QRectF(x * s, y * s, w * s, h * s), flags, string)

    text(left, y, 72, QFont.Weight.DemiBold, "#FFFFFF", TITLE, 640, title_h)
    text(left + 2, y + title_h + gap1, 26, QFont.Weight.Normal, "#C9C9CF", SUBTITLE, 560, sub_h)
    if pill:
        py = y + title_h + gap1 + sub_h + gap2
        box = QRectF(left * s + 2 * s, py * s, 250 * s, pill_h * s)
        path = QPainterPath()
        path.addRoundedRect(box, pill_h * s / 2, pill_h * s / 2)
        p.fillPath(path, QColor("#FFFFFF"))
        p.setFont(font(17, QFont.Weight.DemiBold))
        p.setPen(QColor("#0E0E10"))
        p.drawText(box, int(Qt.AlignmentFlag.AlignCenter), PILL)
    p.end()
    return img.scaled(W, H, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--angle", type=int, choices=sorted(ANGLES), default=DEFAULT_ANGLE, help="macro camera angle")
    ap.add_argument("--no-pill", action="store_true", help='leave out the "Windows · macOS · Free" pill')
    ap.add_argument("--out", type=Path, default=ASSETS / "social-preview.png", help="output file")
    a = ap.parse_args()
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    img = compose(a.angle, pill=not a.no_pill)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(a.out))
    print("saved", a.out)


if __name__ == "__main__":
    main()
