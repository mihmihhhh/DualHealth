"""Overview hero: the live 3D DualSense (view3d), with the 2D orbit only as the fallback, and one quiet row of colour
swatches underneath (owner, 2026-12-13: "minimal and clean, colour variants selectable").

The 3D view is NOT in the page's layout. It is a child of the AmbientStage covering the whole window, at the bottom of
the stack: the page, the chrome and the menus draw over it, and zooming in is never cropped by a cell. This widget keeps
the cell (an empty slot in the page that holds the swatches and chips in the same place as ever), tells the view where
the controller is meant to sit (the whole window; or the cell while check results need the room), and sequences the
opening: the controller fades in first (`entered` when it has), then the rest of the UI comes in.

The 2D orbit is a stand-in that shows ONLY if 3D genuinely fails (DSH_NO_3D=1, no WebGL, the model missing, the renderer
dying), never as a placeholder while the model loads.

The web engine is heavy (~600-800 MB), so it is created lazily: a moment after the Overview is first shown (or, with the
opening titles, as they near their end so the controller is ready when they leave), never at import.
"""

from __future__ import annotations

import json
import math
import os
import sys
import time
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QApplication, QGridLayout, QHBoxLayout, QLabel, QMenu, QSizePolicy, QVBoxLayout, QWidget

from ...i18n import mark, tr
from ...lights import palette
from .. import theme
from ..apptip import Hint, attach
from ..design import eased, fade_in, focus_ring, glass, mix, note_focus, run
from .glyphs import OrbitView
from .lightbar_row import LightBarRow
from .lightbar_row import bus as lightbar_bus

PLAYER_PATTERNS = palette.PLAYER_PATTERNS  # one list for every light picker (lights/palette.py)

COLOURWAY_DIR = Path(__file__).resolve().parents[1] / "view3d" / "web" / "colourways"
DEFAULT_COLOURWAY = "white"
CREATE_DELAY_MS = 450  # after the Overview first shows: the window has painted and the opening bloom has started
REVEAL_S = 2.0  # the controller's entrance: fades in, rises, turns up to the camera, settles (web/js/main.js ENTER)
ARRIVED_AT = 1.0  # ...and the rest of the UI starts to come in only once it has SETTLED (the page also says "entered")
GIVE_UP_MS = 7000  # a 3D view that has not drawn by now no longer holds the rest of the UI back
SWATCH = 26  # px, diameter (was 16: too small to aim at)
SWATCH_GAP = 14
PAD = 10  # room around the dots for the ring
# the camera presets the pill offers (= view3d.widget.VIEWS / VIEW_LABELS; a test holds them equal)
VIEW_ITEMS = (("front", mark("Front")), ("back", mark("Back")), ("top", mark("Top")), ("left_grip", mark("Left grip")),
              ("right_grip", mark("Right grip")), ("sticks", mark("Sticks")))  # shown through tr()
# the illumination presets the Light button offers (= view3d.state.STUDIO_LIGHT_PRESETS; a test holds them equal)
LIGHT_ITEMS = (("studio", mark("Studio")), ("top", mark("Top")), ("dramatic", mark("Rim")), ("soft", mark("Soft")),
              ("low", mark("Low side")))  # shown through tr()
LIGHT_VERSION = 3  # saved studio_light settings carry this: older ones (another azimuth / Rim look) are dropped
LIGHT_TIPS = {"studio": mark("Even light from the upper left."), "top": mark("From straight above."),
              "dramatic": mark("Edge light from behind. The front stays dark."), "soft": mark("Wide and gentle."),
              "low": mark("Low light from the side.")}  # shown through tr()
HINT_DELAY_MS = 1800  # the first-use light hint comes this long after the view pill has appeared
HINT_SECONDS = 9.0
COMPACT_FILL = 0.9  # while check results need the room, the controller fills this much of the (small) cell
FRAME_GAP = 22  # px between the controller's lowest edge and the swatches, and its top and the page menu
FRAME_MAX_W = 0.42  # the controller is at most this share of the window's width
FRONT_ASPECT = 0.112 / 0.168  # height / width seen from the front (= web/js/main.js FRONT_H / FRONT_W)
# = view3d.widget.COLOURWAY_ORDER (kept here so the swatches never import QtWebEngine; a test holds them equal)
COLOURWAY_ORDER = ("white", "midnight_black", "cosmic_red", "starlight_blue", "galactic_purple", "nova_pink",
                   "sterling_silver", "volcanic_red", "cobalt_blue", "anniversary_30th")  # fmt: skip
NAMES = {  # short, calm names for the caption (the JSON labels carry edition notes)
    "white": "Glacier White",
    "anniversary_30th": "30th Anniversary",
}


@lru_cache(maxsize=1)
def colourway_swatches() -> tuple[tuple[str, str, str, str], ...]:
    """(name, short label, shell colour, core colour) per shipped colourway, white first then release order.
    Read from the JSON presets directly, so the swatches never need the web engine."""
    rank = {n: i for i, n in enumerate(COLOURWAY_ORDER)}
    out = []
    for path in sorted(COLOURWAY_DIR.glob("*.json"), key=lambda p: (rank.get(p.stem, len(rank)), p.stem)):
        try:
            d = json.loads(path.read_text(encoding="utf-8"))
            g = d.get("groups", {})
            shell = (g.get("shell_front") or {}).get("color") or "#FFFFFF"
            core = (g.get("core") or {}).get("color") or shell
            label = NAMES.get(path.stem) or str(d.get("label", path.stem)).split(" (")[0]
        except (OSError, ValueError, AttributeError):
            continue
        out.append((path.stem, label, shell, core))
    return tuple(out)


def light_name(saved: dict | None) -> str:
    """The illumination preset a saved/reported light is (within half a degree), else "custom" (dragged elsewhere)."""
    from ..view3d.state import STUDIO_LIGHT_PRESETS

    if not saved:
        return "studio"
    p = STUDIO_LIGHT_PRESETS.get(saved.get("preset", ""))
    if p and all(abs(float(saved.get(k, p[k])) - p[k]) < 0.5 for k in ("azimuth", "elevation")):
        return saved["preset"]
    return "custom"


class SwatchRow(QWidget):
    """Ten dots in each pad's shell colour (a two-tone dot read as a row of flags), big enough to aim at: a soft light
    from the top left on each, a fine edge. The chosen one wears a ring that grows around it as it is picked; the others
    sit a touch smaller and come up under the pointer. Hovering or focusing a dot names it in the faint caption below.
    Keyboard / D-pad: left and right move, Enter/Space or ✕ chooses."""

    chosen = Signal(str)
    hoverChanged = Signal()  # noqa: N815 (Qt signal naming): the caption follows hover / keyboard focus

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.items = list(colourway_swatches())
        self.current = DEFAULT_COLOURWAY
        self._hover = -1
        self._cursor = 0  # keyboard position
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(tr("Controller colour"))
        n = len(self.items)
        self._ring = 1.0  # 0 -> 1 as a newly chosen dot's ring grows in
        self._ra = eased(self, self._set_ring, theme.DURATION)
        self.setFixedSize(max(1, n) * SWATCH + max(0, n - 1) * SWATCH_GAP + 2 * PAD, SWATCH + 2 * PAD)

    # ------------------------------------------------------------------------------------ model
    def names(self) -> list[str]:
        return [i[0] for i in self.items]

    def label_of(self, name: str) -> str:
        return next((i[1] for i in self.items if i[0] == name), name)

    def _set_ring(self, v: float) -> None:
        self._ring = v
        self.update()

    def set_current(self, name: str) -> None:
        if name in self.names():
            self.current = name
            self._cursor = self.names().index(name)
            self._ring = 1.0
            self.update()

    def shown_name(self) -> str:
        """What the caption should say: the hovered dot, else the focused one, else nothing."""
        if 0 <= self._hover < len(self.items):
            return self.items[self._hover][1]
        if self.hasFocus() and 0 <= self._cursor < len(self.items):
            return self.items[self._cursor][1]
        return ""

    def _centre(self, i: int) -> tuple[float, float]:
        return PAD + SWATCH / 2 + i * (SWATCH + SWATCH_GAP), self.height() / 2

    def _index_at(self, x: float, y: float) -> int:
        for i in range(len(self.items)):
            cx, cy = self._centre(i)
            if (x - cx) ** 2 + (y - cy) ** 2 <= (SWATCH / 2 + SWATCH_GAP / 2) ** 2:
                return i
        return -1

    def _choose(self, i: int) -> None:
        if 0 <= i < len(self.items):
            name = self.items[i][0]
            self._cursor = i
            if name != self.current:
                self.current = name
                self._ring = 0.0
                run(self._ra, 0.0, 1.0)
                self.chosen.emit(name)
            self.update()

    # ------------------------------------------------------------------------------------ input
    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        i = self._index_at(e.position().x(), e.position().y())
        if i != self._hover:
            self._hover = i
            self.update()
            self.hoverChanged.emit()

    def leaveEvent(self, e) -> None:  # noqa: N802
        self._hover = -1
        self.update()
        self.hoverChanged.emit()
        super().leaveEvent(e)

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton:
            self._choose(self._index_at(e.position().x(), e.position().y()))

    def keyPressEvent(self, e) -> None:  # noqa: N802
        k = e.key()
        if k in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            step = -1 if k == Qt.Key.Key_Left else 1
            self._cursor = (self._cursor + step) % len(self.items)
            self.update()
            self.hoverChanged.emit()
            return
        if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self._choose(self._cursor)
            return
        super().keyPressEvent(e)

    def focusInEvent(self, e) -> None:  # noqa: N802
        self._cursor = self.names().index(self.current) if self.current in self.names() else 0
        self.update()
        self.hoverChanged.emit()
        super().focusInEvent(e)

    def focusOutEvent(self, e) -> None:  # noqa: N802
        self.update()
        self.hoverChanged.emit()
        super().focusOutEvent(e)

    # ------------------------------------------------------------------------------------ paint
    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        dark = theme.MODE == "dark"
        edge = QColor(255, 255, 255, 40) if dark else QColor(0, 0, 0, 46)
        ring = QColor(theme.TEXT or ("#FFFFFF" if dark else "#000000"))
        for i, (name, _label, shell, _core) in enumerate(self.items):
            cx, cy = self._centre(i)
            chosen = name == self.current
            hot = i == self._hover or (self.hasFocus() and i == self._cursor)
            r = SWATCH / 2 * (1.0 if chosen else 0.98 if hot else 0.84)  # the others sit smaller: the row reads quiet
            base = QColor(shell)
            # one soft light from the top left: a flat dot is a sticker, this one is a small bead
            g = QRadialGradient(QPointF(cx - r * 0.35, cy - r * 0.4), r * 1.45)
            g.setColorAt(0.0, base.lighter(118 if dark else 108))
            g.setColorAt(0.55, base)
            g.setColorAt(1.0, base.darker(112 if dark else 106))
            disc = QRectF(cx - r, cy - r, 2 * r, 2 * r)
            p.setPen(QPen(edge, 1.0))
            p.setBrush(g)
            p.drawEllipse(disc)
            if chosen:
                c = QColor(ring)
                c.setAlphaF(0.9 * self._ring)
                rr = r + 3.5 + 2.0 * self._ring
                p.setPen(QPen(c, 1.5))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(QRectF(cx - rr, cy - rr, 2 * rr, 2 * rr))
            elif self.hasFocus() and i == self._cursor:
                c = QColor(ring)
                c.setAlphaF(0.45)
                rr = r + 5
                p.setPen(QPen(c, 1.0, Qt.PenStyle.DotLine))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(QRectF(cx - rr, cy - rr, 2 * rr, 2 * rr))


class _Slot(QWidget):
    """The hero's empty cell: where the pointer is when it is over "nothing" and the controller is behind the page. A
    wheel over it zooms the controller (Qt does not carry a wheel up from a page to the stage: the scroll areas
    between swallow it), so it hands the wheel to the stage itself. (Mouse presses and drags do come up, and the
    stage takes them from there.)"""

    def wheelEvent(self, e) -> None:  # noqa: N802
        w = self.parentWidget()
        while w is not None:
            forward = getattr(w, "_forward", None)
            if forward is not None and forward(e):
                return
            w = w.parentWidget()
        super().wheelEvent(e)


class ViewControls(QWidget):
    """Bottom right of the Overview: a small glass pill with the camera preset ("FRONT ⌃", like the page menu's own
    pill) that opens the six views in the app's frosted glass; beside it a round switch for "tilt follows my
    controller" (off until turned on), the light button, the light-bar colour button and, once the camera has left the
    front view, a round reset that flies back to it. A normal widget of the window, drawn over the 3D view, so it is
    never hidden by the controller however close it is zoomed (and it answers the pointer and the keyboard like the
    rest of the app)."""

    picked = Signal(str)
    reset_clicked = Signal()
    light_picked = Signal(str)  # an illumination preset
    light_edit = Signal(bool)  # "Move light": the 3D view shows the light handle and a plain drag moves the light
    light_opened = Signal()  # the light list opened (the first-use hint has done its job)
    tilt_toggled = Signal(bool)  # the tilt switch: the 3D controller leans with the real one (off by default)
    bar_picked = Signal(str)  # a light-bar choice (lights.palette key)
    leds_picked = Signal(int)  # the five player lights (a 5-bit mask, Sony's player patterns)
    mute_picked = Signal(int)  # the mute light: 0 off, 1 on
    HEIGHT = 36
    GAP = 8
    CHEVRON_W = 30
    SLOTS = 4  # round buttons left of the pill: reset, light bar, light, tilt

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.current = "front"
        self.names = dict(VIEW_ITEMS)
        self.names["free"] = mark("Free view")
        self._hover = 0.0  # the pill
        self._rhover = 0.0  # the reset
        self._reset_a = 0.0  # 0 at home .. 1 away from it: the reset steps in
        self._open = False
        self._open_light = False
        self.light = "studio"  # the current illumination preset ("custom": the user dragged it somewhere else)
        self._editing = False  # Move light is on
        self.tilt_on = False  # the tilt switch
        self.bar = palette.DEFAULT  # the light bar's choice (lights.palette key)
        self._open_bar = False
        self._thover = 0.0  # the tilt switch
        self._bhover = 0.0  # the light-bar button
        self._lhover = 0.0  # the light button
        self._th = eased(self, lambda v: (setattr(self, "_thover", v), self.update()), theme.DURATION)
        self._bh = eased(self, lambda v: (setattr(self, "_bhover", v), self.update()), theme.DURATION)
        self._lh = eased(self, lambda v: (setattr(self, "_lhover", v), self.update()), theme.DURATION)
        self._ha = eased(self, lambda v: (setattr(self, "_hover", v), self.update()), theme.DURATION)
        self._rh = eased(self, lambda v: (setattr(self, "_rhover", v), self.update()), theme.DURATION)
        self._ra = eased(self, lambda v: (setattr(self, "_reset_a", v), self.update()), theme.DURATION)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        attach(self)  # hover text by place: tip_at()
        self._seg = "pill"  # which control the keyboard / controller is on: reset, bar, light, tilt or pill
        self.setAccessibleName(tr("Camera view and light"))
        self.font_ = theme.label_font(10)
        fm = QFontMetrics(self.font_)
        self._pill_w = max(fm.horizontalAdvance(tr(t).upper()) for t in self.names.values()) + 2 * self.CHEVRON_W
        self.setFixedSize(self.SLOTS * (self.HEIGHT + self.GAP) + self._pill_w, self.HEIGHT)

    # ------------------------------------------------------------------------------------ model
    def set_current(self, name: str) -> None:
        name = name if name in self.names else "free"
        if name != self.current:
            self.current = name
            run(self._ra, self._reset_a, 0.0 if name == "front" else 1.0)
            self.update()

    def _pill_rect(self) -> QRectF:
        return QRectF(self.width() - self._pill_w, 0, self._pill_w, self.HEIGHT)

    def _reset_rect(self) -> QRectF:
        return QRectF(0, 0, self.HEIGHT, self.HEIGHT)

    def _bar_rect(self) -> QRectF:
        return QRectF(self.HEIGHT + self.GAP, 0, self.HEIGHT, self.HEIGHT)

    def _light_rect(self) -> QRectF:
        return QRectF(2 * (self.HEIGHT + self.GAP), 0, self.HEIGHT, self.HEIGHT)

    def _tilt_rect(self) -> QRectF:
        return QRectF(3 * (self.HEIGHT + self.GAP), 0, self.HEIGHT, self.HEIGHT)

    def set_bar(self, key: str) -> None:
        key = key if key in palette.KEYS else palette.DEFAULT
        if key != self.bar:
            self.bar = key
            self.update()

    def set_tilt(self, on: bool) -> None:
        if on != self.tilt_on:
            self.tilt_on = on
            self.update()

    def set_light(self, name: str) -> None:
        name = name if name in dict(LIGHT_ITEMS) else "custom"
        if name != self.light:
            self.light = name
            self.update()

    def set_editing(self, on: bool) -> None:
        if on != self._editing:
            self._editing = on
            self.update()

    def _over_reset(self, pos) -> bool:
        return self._reset_a > 0.5 and self._reset_rect().contains(QPointF(pos))

    # ------------------------------------------------------------------------------------ input
    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        over = self._over_reset(e.position())
        run(self._rh, self._rhover, 1.0 if over else 0.0)
        run(self._ha, self._hover, 1.0 if self._pill_rect().contains(e.position()) else 0.0)
        run(self._lh, self._lhover, 1.0 if self._light_rect().contains(e.position()) else 0.0)
        run(self._bh, self._bhover, 1.0 if self._bar_rect().contains(e.position()) else 0.0)
        run(self._th, self._thover, 1.0 if self._tilt_rect().contains(e.position()) else 0.0)

    def leaveEvent(self, e) -> None:  # noqa: N802
        run(self._rh, self._rhover, 0.0)
        run(self._ha, self._hover, 0.0)
        run(self._lh, self._lhover, 0.0)
        run(self._bh, self._bhover, 0.0)
        run(self._th, self._thover, 0.0)

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if e.button() != Qt.MouseButton.LeftButton:
            return
        if self._over_reset(e.position()):
            self._seg = "reset"
            self.reset_clicked.emit()
        elif self._bar_rect().contains(e.position()):
            self._seg = "bar"
            self.open_bar_menu()
        elif self._light_rect().contains(e.position()):
            self._seg = "light"
            self.open_light_menu()
        elif self._tilt_rect().contains(e.position()):
            self._seg = "tilt"
            self.tilt_toggled.emit(not self.tilt_on)
        elif self._pill_rect().contains(e.position()):
            self._seg = "pill"
            self.open_menu()

    def _segments(self) -> list[str]:
        return (["reset"] if self._reset_a > 0.5 else []) + ["bar", "light", "tilt", "pill"]

    def _seg_rect(self, seg: str) -> QRectF:
        return {"reset": self._reset_rect(), "bar": self._bar_rect(), "light": self._light_rect(),
                "tilt": self._tilt_rect(), "pill": self._pill_rect()}[seg]

    def _activate(self, seg: str) -> None:
        {"reset": self.reset_clicked.emit, "bar": self.open_bar_menu, "light": self.open_light_menu,
         "tilt": lambda: self.tilt_toggled.emit(not self.tilt_on), "pill": self.open_menu}[seg]()

    def keyPressEvent(self, e) -> None:  # noqa: N802
        """The keyboard (and the controller's d-pad / ✕, which are sent as keys): ← → move between the reset, the light
        and the view; Enter, Space, ↑ and ↓ open the one in focus; L opens the light list from anywhere; Esc ends
        "Move light", else flies back to the front. ← → at either end are passed on: focus walks on."""
        k = e.key()
        segs = self._segments()
        if self._seg not in segs:
            self._seg = "light"
        if k == Qt.Key.Key_L:
            self.open_light_menu()
        elif k in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            i = segs.index(self._seg) + (-1 if k == Qt.Key.Key_Left else 1)
            if 0 <= i < len(segs):
                self._seg = segs[i]
                self.update()
            else:
                e.ignore()
                return
        elif k in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space, Qt.Key.Key_Up, Qt.Key.Key_Down):
            self._activate("pill" if self._seg == "reset" and k in (Qt.Key.Key_Up, Qt.Key.Key_Down) else self._seg)
        elif k == Qt.Key.Key_Escape and self._editing:
            self.light_edit.emit(False)
        elif k == Qt.Key.Key_Escape and self.current != "front":
            self.reset_clicked.emit()
        else:
            super().keyPressEvent(e)
            return
        e.accept()

    def focusInEvent(self, e) -> None:  # noqa: N802
        super().focusInEvent(e)
        note_focus(self, e)

    def focusOutEvent(self, e) -> None:  # noqa: N802
        super().focusOutEvent(e)
        self.update()

    def tip_at(self, pos) -> str:
        """Hover text (apptip): what the control under the pointer does, in the app's plain words."""
        if self._over_reset(pos):
            return tr("Back to the front view")
        if self._bar_rect().contains(QPointF(pos)):
            return tr("Light bar: {now}. Turn it off or pick a colour.", now=tr(palette.label_of(self.bar)))
        if self._tilt_rect().contains(QPointF(pos)):
            if self.tilt_on:
                return tr("Tilt is on: the 3D controller leans with your real one. Click to turn off.")
            return tr("Tilt is off. Click to let the 3D controller lean with your real one.")
        if self._light_rect().contains(QPointF(pos)):
            now = tr(dict(LIGHT_ITEMS).get(self.light, mark("Custom")))
            return tr("Light: {now}. Pick a style, or move the light yourself.", now=now)
        if self._pill_rect().contains(QPointF(pos)):
            return tr("Change the view")
        return ""

    def open_menu(self) -> None:
        from ..pages.common import flat_menu

        menu = flat_menu(QMenu(self))  # the app's glass, like every other list
        menu.setFont(theme.ui_font(13))
        for name, label in VIEW_ITEMS:
            act = menu.addAction(tr(label) + ("   ✓" if name == self.current else ""))
            act.triggered.connect(lambda _c=False, n=name: self.picked.emit(n))
        self._open = True
        self.update()
        menu.aboutToHide.connect(self._closed)
        size = menu.sizeHint()
        top_right = self.mapToGlobal(self._pill_rect().topRight().toPoint())
        menu.popup(QPoint(top_right.x() - size.width(), top_right.y() - size.height() - 10))

    def open_bar_menu(self) -> None:
        """The light bar's colours, a compact row in the same frosted glass: off, colours, the two whites."""
        from PySide6.QtWidgets import QWidgetAction

        from ..pages.common import flat_menu

        self.light_opened.emit()  # the first-use "Tap the sun…" note never sits on top of the colour row
        menu = flat_menu(QMenu(self))
        row = LightBarRow(menu)
        row.set_current(self.bar)
        action = QWidgetAction(menu)
        action.setDefaultWidget(row)
        menu.addAction(action)
        # the controller's other lights, in the same menu (owner, 2026-12-14): the player lights and the mute light
        menu.addSeparator()
        leds_now, mute_now = self.led_state() if callable(getattr(self, "led_state", None)) else (None, None)
        players = flat_menu(menu.addMenu(tr("Player lights")))
        for text, mask in PLAYER_PATTERNS:
            act = players.addAction(tr(text))
            act.setCheckable(True)
            act.setChecked(leds_now == mask)
            act.triggered.connect(lambda _=False, m=mask: (self.leds_picked.emit(m), menu.close()))
        mute = flat_menu(menu.addMenu(tr("Mute light")))
        for text, value in ((mark("Off"), 0), (mark("On"), 1)):
            act = mute.addAction(tr(text))
            act.setCheckable(True)
            act.setChecked(mute_now == value)
            act.triggered.connect(lambda _=False, v=value: (self.mute_picked.emit(v), menu.close()))

        def chosen(key: str) -> None:
            self.bar = key
            self.bar_picked.emit(key)
            menu.close()

        row.picked.connect(chosen)
        self._open_bar = True
        self.light_opened.emit()  # (the first-use light hint has done its job)
        self.update()
        menu.aboutToHide.connect(self._closed)
        size = menu.sizeHint()
        r = self._bar_rect().toRect()
        top_left = self.mapToGlobal(r.topLeft())
        menu.popup(QPoint(top_left.x() + r.width() // 2 - size.width() // 2, top_left.y() - size.height() - 10))
        row.setFocus()

    def open_light_menu(self) -> None:
        """The illumination presets and "Move light", in the same frosted glass as the view list."""
        from ..pages.common import flat_menu

        menu = flat_menu(QMenu(self))
        menu.setFont(theme.ui_font(13))
        for name, label in LIGHT_ITEMS:
            act = menu.addAction(tr(label) + ("   ✓" if name == self.light else ""))
            act.setToolTip(tr(LIGHT_TIPS[name]))
            act.triggered.connect(lambda _c=False, n=name: self.light_picked.emit(n))
        menu.addSeparator()
        move = menu.addAction(tr("Move light") + ("   ✓" if self._editing else ""))
        move.setToolTip(tr("Drag the light round the controller.\nPress Esc when you are done."))
        move.triggered.connect(lambda _c=False: self.light_edit.emit(not self._editing))
        menu.setToolTipsVisible(True)
        menu.aboutToHide.connect(self._closed)
        self._open_light = True
        self.light_opened.emit()
        self.update()
        size = menu.sizeHint()
        r = self._light_rect().toRect()
        top_left = self.mapToGlobal(r.topLeft())
        menu.popup(QPoint(top_left.x() + r.width() // 2 - size.width() // 2, top_left.y() - size.height() - 10))

    def _closed(self) -> None:
        self._open = False
        self._open_light = False
        self._open_bar = False
        self.update()

    # ------------------------------------------------------------------------------------ paint
    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pr = self._pill_rect()
        glass(p, pr, 1.0 + 0.6 * self._hover + (0.6 if self._open else 0.0))
        sr = self._seg_rect(self._seg if self._seg in self._segments() else "pill")
        focus_ring(p, sr, sr.height() / 2, self)
        p.setPen(QColor(theme.TEXT))
        p.setFont(self.font_)
        nudge = self.font_.letterSpacing() / 2
        p.drawText(pr.adjusted(self.CHEVRON_W * 0.6 + nudge, 0, nudge - self.CHEVRON_W * 0.6, 0),
                   Qt.AlignmentFlag.AlignCenter, tr(self.names[self.current]).upper())
        cx, cy = pr.right() - self.CHEVRON_W / 2 - 2, pr.center().y()
        d = -1 if self._open else 1
        p.setPen(QPen(mix(theme.MUTED, theme.TEXT, self._hover), 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        path = QPainterPath()
        path.moveTo(cx - 4, cy + 2 * d)
        path.lineTo(cx, cy - 2.5 * d)
        path.lineTo(cx + 4, cy + 2 * d)
        p.drawPath(path)
        lr = self._light_rect()  # the light: a round glass button with a small sun; lit while "Move light" is on
        glass(p, lr, 1.0 + 0.7 * self._lhover + (0.6 if self._editing or self._open_light else 0.0))
        c = lr.center()
        ink = mix(theme.MUTED, theme.TEXT, max(self._lhover, 1.0 if self._editing else 0.0))
        p.setPen(QPen(ink, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(c, 3.6, 3.6)
        for k in range(8):
            a = k * math.pi / 4
            p.drawLine(QPointF(c.x() + 6.4 * math.cos(a), c.y() + 6.4 * math.sin(a)),
                       QPointF(c.x() + 8.2 * math.cos(a), c.y() + 8.2 * math.sin(a)))
        self._paint_bar(p)
        self._paint_tilt(p)
        if self._reset_a > 0.01:  # the reset: a round glass button, "bring the controller back to the middle"
            rr = self._reset_rect()
            p.save()
            p.setOpacity(self._reset_a)
            glass(p, rr, 1.0 + 0.7 * self._rhover)
            c = rr.center()
            ink = mix(theme.MUTED, theme.TEXT, self._rhover)
            p.setPen(QPen(ink, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.setBrush(Qt.BrushStyle.NoBrush)
            # four corner brackets (a frame) round a dot at the centre: the view returns to the middle of the frame
            half, arm = 7.0, 3.6
            for sx in (-1, 1):
                for sy in (-1, 1):
                    x, y = c.x() + sx * half, c.y() + sy * half
                    corner = QPainterPath(QPointF(x - sx * arm, y))
                    corner.lineTo(x, y)
                    corner.lineTo(x, y - sy * arm)
                    p.drawPath(corner)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(ink)
            p.drawEllipse(c, 1.9, 1.9)
            p.restore()

    def _paint_bar(self, p: QPainter) -> None:
        """The light-bar button: the two side strips either side of the touchpad, in the colour they now show."""
        r = self._bar_rect()
        glass(p, r, 1.0 + 0.7 * self._bhover + (0.6 if self._open_bar else 0.0))
        c = r.center()
        rgb = palette.rgb_for(self.bar)
        lit = any(rgb)
        ink = mix(theme.MUTED, theme.TEXT, self._bhover)
        for side in (-1, 1):
            strip = QPainterPath(QPointF(c.x() + side * 8.0, c.y() - 6.4))
            strip.cubicTo(QPointF(c.x() + side * 9.2, c.y() - 2.0), QPointF(c.x() + side * 9.2, c.y() + 2.0),
                          QPointF(c.x() + side * 6.8, c.y() + 6.4))
            p.setPen(QPen(QColor(*rgb) if lit else ink, 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(strip)
        p.setPen(QPen(ink, 1.3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))  # the touchpad between them
        p.drawRoundedRect(QRectF(c.x() - 2.8, c.y() - 4.2, 5.6, 8.4), 1.6, 1.6)

    def _paint_tilt(self, p: QPainter) -> None:
        """The tilt switch: a small pad that leans, with a swing arc either side, while it is on; flat and slashed
        while it is off."""
        r = self._tilt_rect()
        glass(p, r, 1.0 + 0.7 * self._thover + (1.1 if self.tilt_on else 0.0))
        c = r.center()
        ink = mix(theme.MUTED, theme.TEXT, max(self._thover, 1.0 if self.tilt_on else 0.0))
        p.setPen(QPen(ink, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.save()
        p.translate(c)
        p.rotate(-22 if self.tilt_on else 0)
        p.drawRoundedRect(QRectF(-5.2, -3.0, 10.4, 6.0), 3.0, 3.0)
        p.restore()
        if self.tilt_on:
            rect = QRectF(c.x() - 11.0, c.y() - 11.0, 22.0, 22.0)
            p.drawArc(rect, -30 * 16, 60 * 16)
            p.drawArc(rect, 150 * 16, 60 * 16)
        else:
            p.drawLine(QPointF(c.x() - 7.0, c.y() + 6.4), QPointF(c.x() + 7.0, c.y() - 6.4))


class ControllerHero(QWidget):
    """The Overview's hero slot. `orbit` is the 2D fallback (hidden unless 3D genuinely fails); `view` is the
    DualSenseView3D once created (or None); it lives on the stage, not in this widget's layout (see the module note)."""

    wavesStarted = Signal()  # the page's own wave lines have begun to fade in (the opening titles thin out with them)
    entered = Signal()  # the controller has arrived (or never will): the rest of the UI can come in now
    entering = Signal()  # the controller's entrance has begun (the UI may start a little into it: MainWindow)
    zoomChanged = Signal(float)  # noqa: N815 (Qt signal naming): 0 = home framing .. 1 = zoomed right in

    def __init__(self, hub, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setLayoutDirection(Qt.LayoutDirection.LeftToRight)  # physical: never mirrored (RTL)
        self.hub = hub
        self.view = None
        self.is_3d = False  # True once the 3D view has drawn and taken over
        self.failure = ""
        self.has_entered = False
        self.entrance_started_at: float | None = None  # time.monotonic() when the entrance began
        self._created = False
        self._hold = False  # the opening titles are playing: the entrance waits (hold_reveal)
        self._ready_pending = False
        self._go = False  # allowed to create the view even while the opening titles are up (MainWindow, near their end)
        self._compact = False
        self._chrome = False  # the corner pill (camera presets) has been asked for
        self.controls: ViewControls | None = None
        self._covered = False  # an opaque sheet (welcome, About, registration, translator notice) covers the page
        self._hide_timer = QTimer(self)  # hides the view once its fade-away is done (see _sync_view)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._hide_view_now)
        self._zoom = 0.0
        self._theme = theme.MODE

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        # the cell is an empty slot (the 3D view is behind the whole page): it keeps the swatches and chips where they
        # have always been, and is the 2D fallback's home
        self.cell = _Slot()
        self.grid = QGridLayout(self.cell)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.orbit = OrbitView()
        self.grid.addWidget(self.orbit, 0, 0)
        lay.addWidget(self.cell, 1)
        if os.environ.get("DSH_NO_3D") == "1":
            self.failure = "3D view turned off (DSH_NO_3D=1)"
        else:
            self.orbit.hide()  # no placeholder while the model loads: the field stays empty until it fades in

        # the swatches + their caption: hidden until the 3D view is the hero (the orbit has no colours to show)
        self.swatches = SwatchRow()
        self.swatches.chosen.connect(self._on_chosen)
        self.swatches.hoverChanged.connect(self._caption)
        self.caption = QLabel("")
        self.caption.setObjectName("faint")
        self.caption.setFont(theme.ui_font(11))
        self.caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.caption.setFixedHeight(16)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.addStretch(1)
        row.addWidget(self.swatches)
        row.addStretch(1)
        self.picker = QWidget()
        pl = QVBoxLayout(self.picker)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(0)
        pl.addLayout(row)
        pl.addWidget(self.caption)
        keep = self.picker.sizePolicy()
        keep.setRetainSizeWhenHidden(True)  # the hero never re-flows when the picker comes or goes
        keep.setVerticalPolicy(QSizePolicy.Policy.Fixed)
        self.picker.setSizePolicy(keep)
        self.picker.hide()
        lay.addWidget(self.picker)

        from ...monitor import settings

        hub.state.connect(self._feed)  # a no-op until (and unless) the 3D view exists
        hub.disconnected.connect(self._on_disconnected)
        cfg = settings.load()
        name = cfg.get("controller_colour") or DEFAULT_COLOURWAY
        self.swatches.set_current(name if name in self.swatches.names() else DEFAULT_COLOURWAY)
        saved = cfg.get("studio_light")  # the light and the camera view the user left it on: kept across restarts
        self._studio = saved if isinstance(saved, dict) and saved.get("v") == LIGHT_VERSION else None
        cam = cfg.get("camera_view")
        self._camera = cam if cam in dict(VIEW_ITEMS) else "front"
        self._editing = False  # "Move light" is on
        self._hint = Hint()  # the glass note over the light button: first use, and while "Move light" is on
        self._hint_armed = not cfg.get("light_hint_seen")
        self._tilt = bool(cfg.get("overview_tilt", False))  # the 3D controller leans with the real one: off until asked
        hub.connected.connect(self._on_connected)
        lightbar_bus().changed.connect(self._on_bar_changed)

    # ------------------------------------------------------------------------------------ lifecycle
    def expects_3d(self) -> bool:
        """True while a 3D controller is on its way (or here): the rest of the UI waits for it before coming in."""
        return not self.failure

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        if not self._created:
            self._created = True
            QTimer.singleShot(CREATE_DELAY_MS, self._create_view)
            if self.expects_3d():
                QTimer.singleShot(GIVE_UP_MS, self._give_up)  # a failsafe: never hold the UI back for ever
            else:
                QTimer.singleShot(0, self._arrived)
        self._sync_view()

    def hideEvent(self, e) -> None:  # noqa: N802
        super().hideEvent(e)
        self._sync_view()

    def _sync_view(self) -> None:
        """The view is on the stage, not in this page: it is shown exactly while the Overview is. Leaving: the
        controller fades out first (the page paints its own background, the same as the stage's, so it simply thins
        out), then the view is hidden (a hidden view is paused); entering: shown, and the controller fades back in."""
        v = self.view
        want = self.isVisible()
        if v is not None:
            if want:
                self._hide_timer.stop()
                if not v.isVisible():
                    v.setVisible(True)
                    v.fade_away(False, 0.5)
            elif v.isVisible() and not self._hide_timer.isActive():
                v.fade_away(True, 0.3)
                self._hide_timer.start(360)
        if not want and self._zoom:
            self._set_zoom(0.0)
        if not want and self._editing:
            self._on_light_edit(False)
        self._sync_controls()
        stage = self._stage()
        if stage is not None and hasattr(stage, "refresh_rate"):
            stage.refresh_rate()

    def _hide_view_now(self) -> None:
        v = self.view
        if v is not None and not self.isVisible():
            v.hide()
            stage = self._stage()
            if stage is not None and hasattr(stage, "refresh_rate"):
                stage.refresh_rate()

    def _sync_controls(self) -> None:
        c = self.controls
        if c is not None:
            c.setVisible(self.is_3d and self.isVisible() and self._chrome and not self._compact and not self._covered)
            self._place_controls()
            if not c.isVisible():
                self._hint.hide()
            elif self._hint_armed:
                self._hint_armed = False  # once per run; remembered below once it has really been shown
                QTimer.singleShot(HINT_DELAY_MS, self._show_light_hint)

    def set_covered(self, covered: bool) -> None:
        """A sheet covers the page: the corner controls (light, camera) leave with the rest of the page's actions."""
        if covered != self._covered:
            self._covered = covered
            if covered and self._editing:
                self.stop_light_edit()
            self._sync_controls()

    def _light_anchor(self) -> QRect:
        c = self.controls
        r = c._light_rect().toRect()
        return QRect(c.mapToGlobal(r.topLeft()), r.size())

    def _show_light_hint(self) -> None:
        """First use only: one short note over the light button (the tooltips' glass), then never again. Nobody asked
        for it, so it waits its turn in the window's pop-up queue (after the intro, a calm moment, the health note)."""
        queue = getattr(self.window(), "popups", None)
        if queue is None:
            self._show_light_hint_now()
            return
        from ..popups import LIGHT_HINT

        queue.offer("light-hint", self._show_light_hint_now, self._hint.visible, LIGHT_HINT)

    def _hint_bounds(self) -> QRect | None:
        """The page's own margins (the ones the corner controls keep), in global coordinates: a note over the light
        button never reaches past them, in any language or text direction."""
        stage = self._stage()
        if stage is None:
            return None
        m = stage.layout().contentsMargins() if stage.layout() is not None else None
        side = 0 if m is None else min(m.left(), m.right())
        r = stage.rect().adjusted(side, 0, -side, 0)
        return QRect(stage.mapToGlobal(r.topLeft()), r.size())

    def _show_light_hint_now(self) -> bool:
        c = self.controls
        if (c is None or not c.isVisible() or self._editing or not self.window().isActiveWindow()
                or QApplication.activePopupWidget() is not None):  # a menu is open: never over it
            self._hint_armed = not self._editing and c is not None  # not now: try again at the next show
            return False
        from ...monitor import settings

        settings.save("light_hint_seen", True)
        key = "Option" if sys.platform == "darwin" else "Alt"
        self._hint.show(tr("Tap the sun to change the light.\nOr hold {key} and drag.", key=key),
                        self.window(), self._light_anchor(), HINT_SECONDS, owner=c, bounds=self._hint_bounds())
        return True

    def _place_controls(self) -> None:
        c, stage = self.controls, self._stage()
        if c is None or stage is None:
            return
        m = stage.layout().contentsMargins() if stage.layout() is not None else None
        right, bottom = (m.right(), m.bottom()) if m is not None else (44, 28)
        c.move(stage.width() - right - c.width(), stage.height() - bottom - c.height())
        c.raise_()

    def changeEvent(self, e) -> None:  # noqa: N802
        """A theme switch restyles the whole app (StyleChange): the 3D stage follows the mode."""
        if e.type() in (QEvent.Type.StyleChange, QEvent.Type.PaletteChange) and theme.MODE != self._theme:
            self._theme = theme.MODE
            if self.view is not None:
                self.view.set_theme(theme.MODE)
            self.swatches.update()
        super().changeEvent(e)

    def preload(self) -> None:
        """The opening titles are nearly over: make the 3D view now, so the controller is ready as they leave."""
        self._go = True
        if self._created:
            self._create_view()

    def _to_orbit(self, why: str) -> None:
        self.failure = why
        self.is_3d = False
        self.orbit.show()
        self.picker.hide()
        QTimer.singleShot(0, self._arrived)  # nothing to wait for: the rest of the UI comes in

    def _create_view(self) -> None:
        if self.view is not None or self.failure:
            return
        intro = getattr(self.window(), "intro", None)
        if intro is not None and intro.isVisible() and not self._go:  # never start the web engine under the titles...
            QTimer.singleShot(500, self._create_view)  # ...unless MainWindow said they are nearly over (preload)
            return
        try:
            from ..view3d.widget import DualSenseView3D, available
        except Exception as exc:  # noqa: BLE001 - QtWebEngine not installed / not loadable
            self._to_orbit(f"3D view unavailable: {exc}")
            return
        ok, why = available()
        if not ok:
            self._to_orbit(why)
            return
        stage = self._stage()
        parent = stage if stage is not None and hasattr(stage, "set_backdrop") else self.cell
        started = getattr(stage, "_t0", None)  # the page's wave lines run off the app's own clock
        view = DualSenseView3D(parent, theme=theme.MODE, reduced_motion=bool(theme.REDUCED_MOTION),
                               idle=False, tilt=self._tilt,  # idle=False: rest = no frames
                               reveal=not theme.REDUCED_MOTION,
                               clock_offset=time.monotonic() - started if started is not None else 0.0,
                               # wall-clock moment of the ribbon's t = 0: the page keeps the phase however long it loads
                               wave_epoch=time.time() - (time.monotonic() - started) if started is not None else 0.0)
        view.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        view.setMinimumSize(1, 1)
        view.ready.connect(self._on_ready)
        view.failed.connect(self._on_failed)
        view.studioLightChanged.connect(self._on_studio)
        view.jsEvent.connect(self._on_view_event)
        view.zoomChanged.connect(self._set_zoom)
        from ..activity import FRONT, activity

        if activity().level != FRONT:  # created while nobody is looking (a hidden start): born quiet
            view.set_activity(activity().level)
        if stage is not None and hasattr(stage, "engagedChanged"):  # the ribbon holds still while nobody is there
            stage.engagedChanged.connect(lambda on: view.run("waves", on=bool(on)))
            if not stage.engaged:
                view.run("waves", on=False)
        view.set_colourway(self.swatches.current, instant=True)
        if self._studio:
            try:
                view.set_studio_light(**{k: v for k, v in self._studio.items()
                                         if k in ("azimuth", "elevation", "intensity", "warmth", "preset")},
                                      instant=True)
            except (TypeError, ValueError):
                self._studio = None
        if self._camera != "front":
            view.set_preset(self._camera, animate=False)  # the view it was left on (the pill and its reset say so)
        self.view = view
        if parent is stage:
            stage.set_backdrop(view)  # the whole window, at the bottom of the stack
            self.controls = ViewControls(stage)  # over it: a normal widget, so never hidden by a close-up
            self.controls.picked.connect(view.set_preset)
            self.controls.reset_clicked.connect(view.reset_view)
            self.controls.light_picked.connect(self._on_light_pick)
            self.controls.light_edit.connect(self._on_light_edit)
            self.controls.light_opened.connect(self._hint.hide)
            self.controls.tilt_toggled.connect(self._on_tilt)
            self.controls.bar_picked.connect(self._on_bar)
            self.controls.leds_picked.connect(self._on_leds)
            self.controls.mute_picked.connect(self._on_mute)
            self.controls.led_state = self._led_state
            self.controls.set_tilt(self._tilt)
            self.controls.set_bar(palette.current(self.hub))
            self.controls.set_light(light_name(self._studio))
            self.controls.set_current(self._camera)
            view.viewChanged.connect(self.controls.set_current)
            view.viewChanged.connect(self._on_view_name)
            stage.resized.connect(self._place_controls)
            self.controls.hide()
        else:
            self.grid.addWidget(view, 0, 0)  # no stage to sit on (a bare hero in a test)
        view.setVisible(self.isVisible())
        latest = self.hub.latest() if hasattr(self.hub, "latest") else None
        if latest is None:
            view.set_live(False)
        self._sync_view()

    def _feed(self, s) -> None:
        v = self.view
        if v is None:
            return
        info = getattr(self.hub, "info", None)
        v.update_from(s, self.hub.output, info.calibration if info is not None else None)

    def _on_disconnected(self, _reason: str) -> None:
        if self.view is not None:
            self.view.set_live(False)

    # ------------------------------------------------------------------------------------ framing
    def _update_frame(self, instant: bool = False) -> None:
        """Where the controller sits: centred in the whole window, which is the whole view. Only while the check
        results need the room does it step back into the cell (the empty slot above the chips)."""
        v = self.view
        if v is None or not self.is_3d:
            return
        stage = self._stage()
        if self._compact and self.cell.width() > 1:
            stage = self._stage()
            at = self.cell.mapTo(stage, self.cell.rect().topLeft()) if stage is not None else self.cell.pos()
            v.set_frame(at.x(), at.y(), self.cell.width(), self.cell.height(), fill=COMPACT_FILL, instant=instant)
        else:
            # Always centred sideways. Vertically it is centred in the window when it fits between the page menu and the
            # swatches, else it slides just far enough up/down and shrinks to the free band (a small window must not
            # make it tiny: the controller used to be capped to a symmetric gap around the window's centre).
            if stage is None or not self.picker.isVisible() or stage.width() < 50:
                v.set_frame_full(instant=instant)
                return
            W, H = float(stage.width()), float(stage.height())
            nav = getattr(self.window(), "nav", None)
            top = (nav.mapTo(stage, QPoint(0, nav.height())).y() + FRAME_GAP) if nav is not None else 70.0
            bottom = self.picker.mapTo(stage, QPoint(0, 0)).y() - FRAME_GAP
            band = max(60.0, bottom - top)
            h = min(band, FRAME_MAX_W * W * FRONT_ASPECT)  # as tall as the band / the width allow
            cy = min(max(H / 2, top + h / 2), bottom - h / 2) if bottom - top >= h else top + band / 2
            w = h / FRONT_ASPECT
            v.set_frame((W - w) / 2, cy - h / 2, w, h, fill=1.0, instant=instant)

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        QTimer.singleShot(0, self._update_frame)

    def hold_reveal(self, on: bool = True) -> None:
        """The opening titles are playing: the controller waits for them (MainWindow releases it as they leave)."""
        self._hold = on
        if not on and self._ready_pending:
            self._ready_pending = False
            self._start_entrance()

    def handoff_ready(self) -> bool:
        """The opening titles ask: can the page under them take over the wave lines? (3D up, or never coming)"""
        return bool(self.failure) or self._created is False or (self.view is not None and self.is_3d)

    def show_waves(self, seconds: float) -> None:
        """The opening titles hand their lines over: the page's own ribbon (same lines, same phase) fades in."""
        if self.view is not None and self.is_3d:
            self.view.run("lines", seconds=float(seconds))
        else:
            QTimer.singleShot(0, self.wavesStarted.emit)  # no page: nothing to hand over to

    def _give_up(self) -> None:
        if self._hold:  # the titles are still on (a slow start): wait for them, then give the entrance its own time
            QTimer.singleShot(GIVE_UP_MS, self._give_up)
            return
        self._arrived()

    def _start_entrance(self) -> None:
        if self.view is None:
            return
        self.view.reveal(REVEAL_S)  # the controller comes in, ALONE...
        if self.entrance_started_at is None:
            self.entrance_started_at = time.monotonic()
            self.entering.emit()
        # (the ribbon comes in behind it with the same reveal: web/js/bg.js)
        # ...and only when it has settled does the rest of the UI follow (the page's "entered" event; this is the net)
        QTimer.singleShot(int(REVEAL_S * 1000 * ARRIVED_AT) + 500, self._arrived)

    def _on_view_event(self, ev: dict) -> None:
        if ev.get("kind") == "linesStart":
            self.wavesStarted.emit()
        elif ev.get("kind") == "entered":
            self._arrived()

    def _on_ready(self, info: dict) -> None:
        self.is_3d = True
        self._update_frame(instant=True)
        self.orbit.hide()
        self.picker.setVisible(not self._compact)
        self._caption()
        self._sync_controls()
        self._update_frame(instant=True)  # again, now that the picker (which limits the height) is showing
        if self._hold:
            self._ready_pending = True  # ready under the titles: it waits for them to leave
        else:
            self._start_entrance()

    def _arrived(self) -> None:
        if not self.has_entered:
            self.has_entered = True
            self.entered.emit()

    def _on_failed(self, why: str) -> None:
        """WebGL missing, the model failed or the renderer died: back to the orbit, for good this run."""
        self.failure = why
        self.is_3d = False
        v, self.view = self.view, None
        stage = self._stage()
        if v is not None:
            v.hide()
            if stage is not None and hasattr(stage, "set_backdrop"):
                stage.set_backdrop(None)
            v.deleteLater()
        if self.controls is not None:
            self.controls.hide()
        self._set_zoom(0.0)
        self.picker.hide()
        self.orbit.show()
        self._arrived()
        self._sync_view()

    def _on_studio(self, s: dict) -> None:
        """The light moved (a preset, the Move-light handle, Option-drag): remember where, and tell the Light button."""
        from ...monitor import settings

        keep = {k: s[k] for k in ("preset", "azimuth", "elevation", "intensity", "warmth") if k in s}
        keep["v"] = LIGHT_VERSION
        self._studio = keep
        settings.save("studio_light", keep)
        if self.controls is not None:
            self.controls.set_light(light_name(keep))

    def _on_tilt(self, on: bool) -> None:
        """The tilt switch: the 3D controller leans with the real one (remembered; off by default)."""
        from ...monitor import settings

        self._tilt = on
        settings.save("overview_tilt", on)
        if self.controls is not None:
            self.controls.set_tilt(on)
        if self.view is not None:
            self.view.set_tilt_enabled(on)

    def _on_bar(self, key: str) -> None:
        """A light-bar colour was picked on the Overview: remembered, sent to the controller (the 3D model shows what
        the controller shows), and the other picker (Sound & light) follows."""
        palette.remember(key)
        palette.apply(self.hub, key)
        lightbar_bus().changed.emit(key)

    def _led_state(self) -> tuple[int | None, int | None]:
        out = getattr(self.hub, "output", None)
        return (getattr(out, "player_leds", None), getattr(out, "mute_led", None)) if out is not None else (None, None)

    def _on_leds(self, mask: int) -> None:
        """Player lights picked on the Overview: sent to the controller now (not remembered: nothing is written to the
        controller on connect but the light bar's own pick)."""
        out = getattr(self.hub, "output", None)
        if out is not None:
            self.hub.send(out.with_(player_leds=mask & 0x1F))

    def _on_mute(self, value: int) -> None:
        out = getattr(self.hub, "output", None)
        if out is not None:
            self.hub.send(out.with_(mute_led=1 if value else 0))

    def _on_bar_changed(self, key: str) -> None:
        if self.controls is not None:
            self.controls.set_bar(key)

    def _on_connected(self, *_a) -> None:
        """A controller (re)connected: the remembered light-bar colour goes back on (only if one was ever picked)."""
        palette.reapply(self.hub)
        if self.controls is not None:
            self.controls.set_bar(palette.current(self.hub))

    def _on_light_pick(self, name: str) -> None:
        if self.view is not None:
            self._on_light_edit(False)
            self.view.set_studio_light(preset=name)

    def _on_light_edit(self, on: bool) -> None:
        """Move light: the 3D view shows the light handle and a plain drag moves the light instead of the camera."""
        if self.view is None or on == self._editing:
            return
        self._editing = on
        self.view.run("lightEdit", on=on)
        if self.controls is not None:
            self.controls.set_editing(on)
            if on and self.controls.isVisible():
                self._hint.show(tr("Drag on the controller to move the light.\nPress Esc when you are done."),
                                self.window(), self._light_anchor(), owner=self.controls, bounds=self._hint_bounds())
            else:
                self._hint.hide()

    def stop_light_edit(self) -> bool:
        """Esc from anywhere in the window ends "Move light" (True when it was on)."""
        if not self._editing:
            return False
        self._on_light_edit(False)
        return True

    def _on_view_name(self, name: str) -> None:
        if name in dict(VIEW_ITEMS) and name != self._camera:
            self._camera = name
            from ...monitor import settings

            settings.save("camera_view", name)

    def _set_zoom(self, level: float) -> None:
        if abs(level - self._zoom) > 1e-4:
            self._zoom = level
            self.zoomChanged.emit(level)

    # ------------------------------------------------------------------------------------ colour
    def _on_chosen(self, name: str) -> None:
        if self.view is not None:
            self.view.set_colourway(name)
        self._caption()
        from ...monitor import settings

        settings.save("controller_colour", name)

    def set_colourway(self, name: str) -> None:
        """Programmatic choice (tests, Settings): same path as a click."""
        if name in self.swatches.names():
            self.swatches._choose(self.swatches.names().index(name))

    def _caption(self) -> None:
        text = self.swatches.shown_name()
        if self.caption.text() != text:
            self.caption.setText(text)

    # ------------------------------------------------------------------------------------ page hooks
    def show_chrome(self, on: bool = True) -> None:
        """The view pill (camera presets + reset) enters: MainWindow calls this as the rest of the UI arrives."""
        self._chrome = on
        c = self.controls
        if c is not None and on and self.is_3d and not self._compact and not c.isVisible():
            self._sync_controls()
            if not theme.REDUCED_MOTION:
                fade_in(c, theme.DURATION_SLOW)
        else:
            self._sync_controls()

    def set_compact(self, on: bool) -> None:
        """While check results show, the hero steps back (DashboardPage._compact): the controller moves up into the
        small cell, the picker and the view pill step out with it."""
        self._compact = on
        for w in (self.cell, self.orbit):
            w.setMinimumHeight(96 if on else 240)
        self.cell.setMaximumHeight(170 if on else 16777215)
        self.picker.setVisible(self.is_3d and not on)
        self._sync_controls()
        QTimer.singleShot(0, self._update_frame)

    def set_reduced_motion(self, on: bool) -> None:
        if self.view is not None:
            self.view.set_reduced_motion(on)

    def set_accel(self, ax: float, ay: float, az: float) -> None:
        if not self.is_3d:
            self.orbit.set_accel(ax, ay, az)

    def _stage(self):
        w = self.parentWidget()
        while w is not None:
            if hasattr(w, "hold") and hasattr(w, "set_reduced_motion") and hasattr(w, "pulse"):
                return w
            w = w.parentWidget()
        return None

    def sizeHint(self) -> QSize:  # noqa: D401
        return QSize(560, 420)


__all__ = ["ControllerHero", "SwatchRow", "colourway_swatches"]
