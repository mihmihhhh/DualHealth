"""Design components v3 (spatial suite): black stage, outline/solid pills, text navigation, crossfades, status text.

Custom-painted so every state change can ease (Qt stylesheets can't animate).
Rule: clickable = solid or outlined pill; information = plain text with a dot. Nothing else gets a box.
"""

from __future__ import annotations

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QEvent,
    QObject,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRect,
    QRectF,
    QSize,
    Qt,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import (
    QGraphicsOpacityEffect,
    QLabel,
    QLayout,
    QLayoutItem,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QWidget,
    QWidgetItem,
)

from ..i18n import mark, tr
from . import theme

# Gentle in, gentle out: OutCubic snapped to 70 % in the first third and crawled the rest, which read as a jolt plus
# a long tail (UX audit P3-1). InOutSine keeps the soft settle the sounds have (§38) without the jolt.
EASE = QEasingCurve.Type.InOutSine


def mix(a: str | QColor, b: str | QColor, t: float) -> QColor:
    ca, cb = QColor(a), QColor(b)
    t = max(0.0, min(1.0, t))
    return QColor.fromRgbF(ca.redF() + (cb.redF() - ca.redF()) * t, ca.greenF() + (cb.greenF() - ca.greenF()) * t,
                           ca.blueF() + (cb.blueF() - ca.blueF()) * t, ca.alphaF() + (cb.alphaF() - ca.alphaF()) * t)


def eased(owner: QWidget, setter, duration: int = theme.DURATION_FAST) -> QVariantAnimation:
    a = QVariantAnimation(owner, duration=duration, easingCurve=EASE)
    a.valueChanged.connect(lambda v: setter(float(v)))
    return a


def run(anim: QVariantAnimation, start: float, end: float) -> None:
    anim.stop()
    anim.setStartValue(start)
    anim.setEndValue(end)
    anim.start()


class _Echo:
    """The visual reverb tail (§38): a press leaves a soft afterglow that decays over theme.ECHO ms."""

    def __init__(self, owner: QWidget) -> None:
        self.value = 0.0
        self._owner = owner
        self._anim = QVariantAnimation(owner, duration=theme.ECHO, easingCurve=QEasingCurve.Type.OutCubic,
                                       startValue=1.0, endValue=0.0)
        self._anim.valueChanged.connect(self._set)

    def _set(self, v) -> None:
        self.value = float(v)
        self._owner.update()

    def ring(self) -> None:
        self._anim.stop()
        if theme.REDUCED_MOTION:  # no afterglow with Reduce motion (UX audit P2-15)
            self.value = 0.0
            return
        self._anim.start()


KEYBOARD_REASONS = (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason,
                    Qt.FocusReason.ShortcutFocusReason)


def note_focus(widget: QWidget, e) -> None:
    """Remember whether focus arrived from the keyboard; only then is the ring drawn."""
    widget._kbd_focus = e.reason() in KEYBOARD_REASONS
    widget.update()


def focus_ring(p: QPainter, rect: QRectF, radius: float, widget: QWidget, solid: bool = False) -> None:
    """Keyboard focus, drawn flat: a 1.6 px ink outline (no blue: UX explore #8). On a solid ink pill the same ring
    would vanish into the fill, so `solid` draws it inside the pill in the pill's own text colour instead. Only when
    focus came from the keyboard, so mouse use and the window's initial focus stay calm."""
    if widget.hasFocus() and getattr(widget, "_kbd_focus", False):
        inset = 3.4 if solid else 0.8
        p.setPen(QPen(QColor(theme.PRIMARY_FG if solid else theme.TEXT), 1.6))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(rect.adjusted(inset, inset, -inset, -inset), max(0.0, radius - inset + 0.8),
                          max(0.0, radius - inset + 0.8))


class Stage(QWidget):
    """Pitch black (or pure white): the empty space the 3D controller will float in."""

    def paintEvent(self, _e) -> None:  # noqa: N802
        QPainter(self).fillRect(self.rect(), QColor(theme.BG))


def glow(p: QPainter, centre: QPointF, radius: float, colour: str | QColor, strength: float = 0.35) -> None:
    """Soft light point (used for live dots and the orbit core)."""
    c = QColor(colour)
    g = QRadialGradient(centre, radius)
    c.setAlphaF(strength)
    g.setColorAt(0.0, c)
    c2 = QColor(c)
    c2.setAlphaF(0.0)
    g.setColorAt(1.0, c2)
    p.save()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(g)
    p.drawEllipse(centre, radius, radius)
    p.restore()


def _sound(name: str) -> None:
    from ..sound import play

    play(name)


def glass(p: QPainter, rect: QRectF, strength: float = 1.0) -> None:
    """A flat, see-through pill: one even translucent tint, no sheen, no edge, no shadow (the flat PS5 language).
    The stage's light and dust show through it."""
    dark = theme.MODE == "dark"
    radius = rect.height() / 2
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(255, 255, 255, round(16 * strength)) if dark else QColor(0, 0, 0, round(10 * strength)))
    p.drawRoundedRect(rect, radius, radius)


# ---------------------------------------------------------------------------------------------- frosted glass
# One look for every list that opens over the page (the page menu, the Fix / Audio / Lights / Feel menus, drop-downs):
# the window behind the list, grabbed once as it opens and blurred (a still picture is enough for a list that is open
# for a moment, and costs nothing per frame), a veil so the words always read, a faint sheen, a fine edge. No colour
# tint: the veil is the stage's own black / white.
def frosted(window: QWidget, rect: QRect, margin: int = 24) -> tuple[QRect, QImage] | None:
    """The part of `window` (its coordinates) under `rect`, blurred by shrinking it a lot and scaling it back up
    smoothly (no blur filter). Returns (where it was taken, the image). Includes the 3D view: it is a widget of the
    window, so a grab sees it."""
    area = rect.adjusted(-margin, -margin, margin, margin).intersected(QRect(0, 0, window.width(), window.height()))
    if area.isEmpty():
        return None
    img = window.grab(area).toImage()
    small = img.scaled(QSize(max(1, img.width() // 14), max(1, img.height() // 14)),
                       Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    for _ in range(2):  # twice through a tiny size: a soft, even blur
        small = small.scaled(QSize(max(1, small.width() // 2), max(1, small.height() // 2)),
                             Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    blurred = small.scaled(img.size(), Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    blurred.setDevicePixelRatio(img.devicePixelRatio())
    return area, blurred


def paint_glass_sheet(p: QPainter, shape: QPainterPath, frost: tuple[QRect, QImage] | None,
                      origin: QPoint | None = None) -> None:
    """The glass: `frost` (taken by frosted(); `origin` = where the painter's (0, 0) is in the window's coordinates),
    the veil, the sheen and the edge, inside `shape`."""
    dark = theme.MODE == "dark"
    if frost is not None:
        at, img = frost
        p.save()
        p.setClipPath(shape)
        p.drawImage(at.topLeft() - (origin or QPoint(0, 0)), img)
        p.restore()
    veil = QColor(theme.BG)
    veil.setAlphaF(0.55 if dark else 0.62)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(veil)
    p.drawPath(shape)
    p.setBrush(QColor(255, 255, 255, 14) if dark else QColor(255, 255, 255, 60))
    p.drawPath(shape)
    edge = QColor(theme.TEXT)
    edge.setAlphaF(0.16 if dark else 0.14)
    p.setPen(QPen(edge, 1.0))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(shape)


class _GlassFilter(QObject):
    """Paints the glass under a popup's own content (a QMenu's items, a combo box's list), which are transparent. Takes
    the frost the moment the popup is shown (its place is known then), from the window it belongs to."""

    popup: QWidget | None = None  # class defaults: an event can reach the filter while it is still being built
    source: QWidget | None = None
    radius = 16.0
    frost: tuple[QRect, QImage] | None = None

    def __init__(self, popup: QWidget, source: QWidget | None, radius: float) -> None:
        super().__init__(popup)
        self.popup, self.source, self.radius = popup, source, radius

    def _window(self) -> QWidget | None:
        if self.popup is None:
            return None
        w = self.source or self.popup.parentWidget()
        while w is not None and (w.windowFlags() & Qt.WindowType.Popup) == Qt.WindowType.Popup:
            w = w.parentWidget()  # a sub-menu belongs to the window its menu does
        return w.window() if w is not None else None

    def eventFilter(self, obj, ev) -> bool:  # noqa: N802
        if self.popup is None or obj is not self.popup:
            return False
        t = ev.type()
        if t == QEvent.Type.Show:
            win = self._window()
            self.frost = None
            if win is not None:
                top_left = win.mapFromGlobal(self.popup.mapToGlobal(QPoint(0, 0)))
                self.frost = frosted(win, QRect(top_left, self.popup.size()), 0)
        elif t == QEvent.Type.Paint:
            p = QPainter(self.popup)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            shape = QPainterPath()
            shape.addRoundedRect(QRectF(self.popup.rect()).adjusted(0.5, 0.5, -0.5, -0.5), self.radius, self.radius)
            win = self._window()
            origin = win.mapFromGlobal(self.popup.mapToGlobal(QPoint(0, 0))) if win is not None else QPoint(0, 0)
            paint_glass_sheet(p, shape, self.frost, origin)
            p.end()
        return False


def glassify(popup: QWidget, source: QWidget | None = None, radius: float = 16) -> QWidget:
    """Make a popup (QMenu, a combo box's list container) the app's frosted glass. The popup needs a translucent
    background (flat_menu / flat_combo set it) and transparent own fill (set here)."""
    popup.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    popup.setAutoFillBackground(False)
    popup.installEventFilter(_GlassFilter(popup, source, radius))
    return popup


def contact_shadow(p: QPainter, centre: QPointF, width: float, height: float, strength: float = 1.0) -> None:
    """Kept for older widgets; in the black stage a 'shadow' is a faint floor line of light."""
    c = QColor(theme.HAIRLINE)
    p.save()
    p.setPen(QPen(c, 1))
    p.drawLine(QPointF(centre.x() - width * 0.35, centre.y()), QPointF(centre.x() + width * 0.35, centre.y()))
    p.restore()


# ---------------------------------------------------------------------------------------------- pill
# Hebrew up to the punctuation block: Arabic, Devanagari, Bengali, Thai (Latin and Cyrillic sit below it)
_COMPLEX_SCRIPT = (0x0590, 0x2000)


class FlowLayout(QLayout):
    """Widgets side by side, wrapping onto the next line when the row is too narrow: a row of buttons that cannot
    overflow whatever their labels need (Bengali's Check this computer + Check a game… are wider than the column).
    right_last: when everything fits on one line the last widget sits at the far end (Export beside the chips)."""

    def __init__(self, parent: QWidget | None = None, spacing: int = 8, right_last: bool = False) -> None:
        super().__init__(parent)
        self._items: list[QLayoutItem] = []
        self._gap = spacing
        self._right_last = right_last
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item: QLayoutItem) -> None:  # noqa: N802
        self._items.append(item)
        self.invalidate()

    def insertWidget(self, index: int, w: QWidget) -> None:  # noqa: N802
        self.addChildWidget(w)
        self._items.insert(index, QWidgetItem(w))
        self.invalidate()

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, i: int) -> QLayoutItem | None:  # noqa: N802
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i: int) -> QLayoutItem | None:  # noqa: N802
        if 0 <= i < len(self._items):
            item = self._items.pop(i)
            self.invalidate()
            return item
        return None

    def expandingDirections(self) -> Qt.Orientation:  # noqa: N802
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, w: int) -> int:  # noqa: N802
        return self._place(QRect(0, 0, w, 0), apply=False)

    def minimumHeightForWidth(self, w: int) -> int:  # noqa: N802
        return self.heightForWidth(w)

    def setGeometry(self, rect: QRect) -> None:  # noqa: N802
        super().setGeometry(rect)
        self._place(rect, apply=True)

    def sizeHint(self) -> QSize:  # noqa: N802
        return self.minimumSize()

    def minimumSize(self) -> QSize:  # noqa: N802
        w = h = 0
        for it in self._items:
            if not it.isEmpty():
                m = it.minimumSize()
                w, h = max(w, m.width()), max(h, m.height())
        mg = self.contentsMargins()
        return QSize(w + mg.left() + mg.right(), h + mg.top() + mg.bottom())

    def _place(self, rect: QRect, apply: bool) -> int:
        mg = self.contentsMargins()
        box = rect.adjusted(mg.left(), mg.top(), -mg.right(), -mg.bottom())
        items = [it for it in self._items if not it.isEmpty()]
        lines: list[list[QLayoutItem]] = [[]]
        x = 0
        for it in items:
            w = it.sizeHint().width()
            if lines[-1] and x + w > box.width():
                lines.append([])
                x = 0
            lines[-1].append(it)
            x += w + self._gap
        rtl = self.parentWidget() is not None and self.parentWidget().isRightToLeft()
        y = box.y()
        for n, line in enumerate(lines):
            lh = max((it.sizeHint().height() for it in line), default=0)
            widths = [it.sizeHint().width() for it in line]
            x = 0
            for k, it in enumerate(line):
                w = widths[k]
                if apply:
                    px = x
                    if self._right_last and len(lines) == 1 and k == len(line) - 1 and k > 0:
                        px = max(x, box.width() - w)  # the last one at the far end of a single line
                    px = box.right() + 1 - px - w if rtl else box.x() + px
                    it.setGeometry(QRect(px, y + (lh - it.sizeHint().height()) // 2, w, it.sizeHint().height()))
                x += w + self._gap
            y += lh + (self._gap if n < len(lines) - 1 else 0)
        return y - rect.y() + mg.bottom()


def fit_text(font: QFont, text: str, room: float, floor: float = 0.75) -> tuple[QFont, str]:
    """`text` as it can be drawn in `room` px whatever the system's font does to it: the layout's hint is a measure, the
    paint is the truth. Too wide: the type steps down (to `floor` of its size), then the end is cut with an ellipsis.
    A custom-painted label (pill, row, chip) never reaches its neighbour, in any language or font."""
    font = QFont(font)
    adv = QFontMetrics(font).horizontalAdvance(text)
    if adv <= room or room <= 0:
        return font, text
    px = font.pixelSize()
    if px > 0:
        font.setPixelSize(max(round(px * max(room / adv, floor)), 8))
    fm = QFontMetrics(font)
    if fm.horizontalAdvance(text) <= room:
        return font, text
    return font, fm.elidedText(text, Qt.TextElideMode.ElideRight, int(room))


def script_width(text: str) -> float:
    """How much wider than Qt measures a system draws this text. Bengali and Arabic are much wider in Windows' fonts
    (the PC measured 1.5-1.9 x the Mac's figure for the same label); the other complex scripts a little."""
    f = 1.0
    for c in text:
        o = ord(c)
        if 0x0980 <= o <= 0x09FF:
            return 1.6  # Bengali
        if 0x0600 <= o <= 0x077F or 0xFB50 <= o <= 0xFEFF:
            f = max(f, 1.3)  # Arabic
        elif _COMPLEX_SCRIPT[0] <= o < _COMPLEX_SCRIPT[1]:
            f = max(f, 1.08)  # Devanagari, Hebrew, Thai...
    return f


class Pill(QPushButton):
    """objectName '' → primary (solid ink); 'secondary' / 'ghost' → hairline outline. Hover and press ease."""

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        # only the main action makes a sound: a tick on every Reset, Cancel or menu pill was noise (UX audit P3-14)
        self.clicked.connect(lambda: _sound('select') if self.objectName() == "" else None)
        self._hover = 0.0
        self._press = 0.0
        self._height = 40
        self._pad = 48
        self._min_width = 0
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFont(theme.ui_font(13, QFont.Weight.Medium))
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self._ha = eased(self, self._set_hover, theme.DURATION)
        self._pa = eased(self, self._set_press, 140)
        self._echo = _Echo(self)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)

    def _set_hover(self, v: float) -> None:
        self._hover = v
        self.update()

    def _set_press(self, v: float) -> None:
        self._press = v
        self.update()

    def enterEvent(self, e) -> None:  # noqa: N802
        run(self._ha, self._hover, 1.0)
        super().enterEvent(e)

    def leaveEvent(self, e) -> None:  # noqa: N802
        run(self._ha, self._hover, 0.0)
        super().leaveEvent(e)

    def mousePressEvent(self, e) -> None:  # noqa: N802
        run(self._pa, self._press, 1.0)
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        run(self._pa, self._press, 0.0)
        if self.rect().contains(e.position().toPoint()):
            self._echo.ring()
        super().mouseReleaseEvent(e)

    def keyPressEvent(self, e) -> None:  # noqa: N802
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.isEnabled():
            self._echo.ring()
            self.click()  # Enter works like Space for keyboard users
            return
        if e.key() == Qt.Key.Key_Space:
            self._echo.ring()
        super().keyPressEvent(e)

    def focusInEvent(self, e) -> None:  # noqa: N802
        super().focusInEvent(e)
        note_focus(self, e)

    def focusOutEvent(self, e) -> None:  # noqa: N802
        super().focusOutEvent(e)
        self.update()

    def sizeHint(self) -> QSize:  # noqa: N802
        # Measure with the font the pill will really be drawn in: the style sheet sets the size at polish time, and a
        # hint taken earlier (a layout built before the window is shown) was a size too small, so the label overran.
        self.ensurePolished()
        adv = self.fontMetrics().horizontalAdvance(self.text())
        adv = round(adv * script_width(self.text()))  # Arabic, Bengali...: Windows draws them wider than it measures
        return QSize(max(adv, 0) + self._pad, self._height)  # 40 px: a comfortable target

    def set_pill_height(self, h: int, min_width: int = 0, pad: int = 48) -> None:
        """A pill for a line that is short of room (Settings' "Your controller" row). min_width: it may shrink to
        this when its row is short of room (the label then steps down or is cut), instead of pushing its neighbour;
        pad: the room left and right of the label."""
        self._height = h
        self._pad = pad
        self._min_width = min_width
        self.setFixedHeight(h)
        self.updateGeometry()

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        hint = self.sizeHint()
        return QSize(min(self._min_width, hint.width()), hint.height()) if self._min_width else hint

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        s = 1.0 - 0.03 * self._press  # 0.97 at the bottom of a press: felt, not seen
        p.translate(r.center())
        p.scale(s, s)
        p.translate(-r.center())
        alpha = 1.0 if self.isEnabled() else 0.35
        echo = self._echo.value
        # Hover must be SEEN (owner, 2026-12-13: "the fix buttons don't show you can select them"): a secondary pill
        # fills with a soft tint and its outline turns to ink; a primary pill gets a soft halo around it.
        dark = theme.MODE == "dark"
        hov = max(self._hover, echo) if self.isEnabled() else 0.0
        if self.objectName() in ("secondary", "ghost"):
            fill = QColor(theme.TEXT)
            fill.setAlphaF((0.12 if dark else 0.07) * hov * alpha)
            pen = mix(theme.OUTLINE, theme.TEXT, 0.65 * hov)
            pen.setAlphaF(alpha)
            p.setPen(QPen(pen, 1))
            p.setBrush(fill)
            fg = QColor(theme.TEXT)
        else:
            if hov > 0.01:
                halo = QColor(theme.PRIMARY_BG)
                halo.setAlphaF(0.22 * hov)
                p.setPen(QPen(halo, 3.0))
                p.setBrush(Qt.BrushStyle.NoBrush)
                hr = r.adjusted(-2.5, -2.5, 2.5, 2.5)
                p.drawRoundedRect(hr, hr.height() / 2, hr.height() / 2)
            bg = mix(theme.PRIMARY_BG, theme.PRIMARY_HOVER, hov)
            bg.setAlphaF(alpha)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(bg)
            fg = QColor(theme.PRIMARY_FG)
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        focus_ring(p, r, r.height() / 2, self, solid=self.objectName() not in ("secondary", "ghost"))
        fg.setAlphaF(alpha)
        p.setPen(fg)
        font, text = self._fitted(max(r.width() - 16, 1.0))
        p.setFont(font)
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, text)

    def _fitted(self, room: float) -> tuple[QFont, str]:
        """The label that fits the pill (fit_text); the Turn off pill drew over its neighbour in Arabic on Windows."""
        return fit_text(self.font(), self.text(), room)


class RoundButton(QPushButton):
    """Hairline circle with a small drawn icon (top-right controls)."""

    def __init__(self, icon: str, tooltip: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.clicked.connect(lambda: _sound('select'))
        self.icon_name = icon
        self.setToolTip(tooltip)
        self.setAccessibleName(tooltip)
        self.setFixedSize(40, 40)  # a comfortable target, same height as the navigation beside it
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._hover = 0.0
        self._ha = eased(self, lambda v: (setattr(self, "_hover", v), self.update()), theme.DURATION)
        self._echo = _Echo(self)
        self.clicked.connect(self._echo.ring)

    def focusInEvent(self, e) -> None:  # noqa: N802
        super().focusInEvent(e)
        note_focus(self, e)

    def enterEvent(self, e) -> None:  # noqa: N802
        run(self._ha, self._hover, 1.0)

    def leaveEvent(self, e) -> None:  # noqa: N802
        run(self._ha, self._hover, 0.0)

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        on = self.isChecked()  # the page this button opens is showing: outline in ink, like the lit nav item
        p.setPen(QPen(QColor(theme.TEXT) if on else mix(theme.OUTLINE, theme.OUTLINE_HOVER, self._hover), 1))
        fill = mix(theme.HOVER_FILL, theme.OUTLINE, 0.6 * self._echo.value)
        fill.setAlphaF(max(self._hover, self._echo.value, 0.6 if on else 0.0))
        p.setBrush(fill)
        p.drawEllipse(r)
        if self.hasFocus() and getattr(self, "_kbd_focus", False):
            p.setPen(QPen(QColor(theme.TEXT), 1.6))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(r.adjusted(0.8, 0.8, -0.8, -0.8))
        c = r.center()
        p.setPen(QPen(QColor(theme.TEXT), 1.2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        if self.icon_name == "theme":  # half moon: dark/light
            p.drawEllipse(c, 6.5, 6.5)
            path = QPainterPath()
            path.moveTo(c.x(), c.y() - 6.5)
            path.arcTo(QRectF(c.x() - 6.5, c.y() - 6.5, 13, 13), 90, 180)
            path.closeSubpath()
            p.setBrush(QColor(theme.TEXT))
            p.drawPath(path)
        elif self.icon_name == "help":  # question mark
            f = theme.ui_font(15, QFont.Weight.Medium)
            p.setFont(f)
            p.setPen(QColor(theme.TEXT))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, "?")
        elif self.icon_name == "settings":  # two sliders
            for dy, kx in ((-3.5, -2.5), (3.5, 2.5)):
                y = c.y() + dy
                p.drawLine(QPointF(c.x() - 7, y), QPointF(c.x() + 7, y))
                p.setBrush(QColor(theme.BG))
                p.drawEllipse(QPointF(c.x() + kx, y), 2.4, 2.4)
                p.setBrush(Qt.BrushStyle.NoBrush)


# ------------------------------------------------------------------------------------- text nav
class TextNav(QWidget):
    """Section names on a flat see-through pill. The active one sits in a slightly stronger flat tint that glides
    between names; a name is lit by how much of the tint is under it, so the ink travels with the pill instead of
    jumping ahead of it. An index past the items (a corner-button page) lights nothing."""

    changed = Signal(int)
    GAP = 8  # between the inner pills
    PAD = 4  # glass edge → inner pill
    INNER_X = 14  # inner pill padding around a name
    HEIGHT = 40  # same as the round buttons beside it; a comfortable target

    def __init__(self, items: list[str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.items = items
        self.index = 0
        self._hover = -1
        self.full_items = list(items)
        self.density = -1
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)  # arrows move between sections once focused
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.set_density(0)
        self._x = self._left(0)
        self._w = float(self._widths[0])
        self._ind = 1.0  # inner pill visibility
        self._ind_from = 1.0
        self._from = (self._x, self._w)
        self._to = (self._x, self._w)
        self._anim = QPropertyAnimation(self, b"marker", self, duration=theme.DURATION_SLOW, easingCurve=EASE)
        self._fade = QVariantAnimation(self, duration=theme.DURATION, easingCurve=EASE, startValue=0.0, endValue=1.0)
        self._fade.valueChanged.connect(self._fade_step)

    # density: 0 roomy, 1 tighter, 2 narrow window (shorter names). The window picks it from its width.
    DENSITY = ((11, 14, 8), (10.5, 11, 4), (10, 9, 2))  # label size, inner padding, gap
    SHORT = {"Sound & light": mark("Sound"), "Touch & motion": mark("Motion")}  # ids -> short names, via tr()

    def width_for(self, level: int) -> int:
        size, inner, gap = self.DENSITY[level]
        fm = QFontMetrics(theme.label_font(size))
        names = [tr(self.SHORT.get(t, t) if level >= 2 else t) for t in self.full_items]
        return sum(fm.horizontalAdvance(t.upper()) + 2 * inner for t in names) + gap * (len(names) - 1) + 2 * self.PAD

    def set_density(self, level: int) -> None:
        if level == self.density:
            return
        self.density = level
        size, self.INNER_X, self.GAP = self.DENSITY[level]
        self.items = [self.SHORT.get(t, t) if level >= 2 else t for t in self.full_items]
        self.font_ = theme.label_font(size)
        self.setFont(self.font_)
        fm = QFontMetrics(self.font_)
        self._widths = [fm.horizontalAdvance(tr(t).upper()) + 2 * self.INNER_X for t in self.items]
        self.setFixedSize(sum(self._widths) + self.GAP * (len(self.items) - 1) + 2 * self.PAD, self.HEIGHT)
        if hasattr(self, "_anim") and self.index < len(self.items):  # snap the lit pill to its new slot
            self._anim.stop()
            self._x, self._w = self._left(self.index), float(self._widths[self.index])
            self._from = self._to = (self._x, self._w)
        self.update()

    def _left(self, i: int) -> float:
        return self.PAD + sum(self._widths[:i]) + self.GAP * i

    # marker = 0..1 progress of the inner pill from its old slot to the new one (position AND width)
    def get_marker(self) -> float:
        return 0.0

    def set_marker(self, t: float) -> None:
        (x0, w0), (x1, w1) = self._from, self._to
        self._x, self._w = x0 + (x1 - x0) * t, w0 + (w1 - w0) * t
        self.update()

    marker = Property(float, get_marker, set_marker)

    def _fade_step(self, v) -> None:
        target = 1.0 if self.index < len(self.items) else 0.0
        self._ind = self._ind_from + (target - self._ind_from) * float(v)
        self.update()

    def _lit(self, i: int) -> float:
        """0..1: how much of name i the active tint covers (times the tint's own visibility)."""
        left, width = self._left(i), self._widths[i]
        overlap = min(left + width, self._x + self._w) - max(left, self._x)
        return max(0.0, min(1.0, overlap / width)) * self._ind

    def select(self, i: int, emit: bool = True, quiet: bool = False) -> None:
        """quiet: no move sound (the caller already made one, e.g. a button that navigates)."""
        if i == self.index and emit:
            return
        self.index = i
        if i < len(self.items):
            self._anim.stop()
            if self._ind < 0.05:  # coming back from a corner page: appear in place, don't glide from the old slot
                self._x, self._w = self._left(i), float(self._widths[i])
            self._from = (self._x, self._w)
            self._to = (self._left(i), float(self._widths[i]))
            if theme.REDUCED_MOTION:  # no glide: the tint fades out here and in there
                self._x, self._w = self._to
                self._from = self._to
            self._anim.setStartValue(0.0)
            self._anim.setEndValue(1.0)
            self._anim.start()
        self._fade.stop()
        self._ind_from = self._ind
        self._fade.start()
        if emit:
            if not quiet:
                _sound("move")
            self.changed.emit(i)

    def _hit(self, x: float) -> int:
        for i in range(len(self.items)):
            if self._left(i) - self.GAP / 2 <= x <= self._left(i) + self._widths[i] + self.GAP / 2:
                return i
        return -1

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        h = self._hit(e.position().x())
        if h != self._hover:
            self._hover = h
            self.update()

    def leaveEvent(self, e) -> None:  # noqa: N802
        self._hover = -1
        self.update()

    def mousePressEvent(self, e) -> None:  # noqa: N802
        h = self._hit(e.position().x())
        if h >= 0:
            self.select(h)

    def focusInEvent(self, e) -> None:  # noqa: N802
        super().focusInEvent(e)
        note_focus(self, e)

    def focusOutEvent(self, e) -> None:  # noqa: N802
        super().focusOutEvent(e)
        self.update()

    def keyPressEvent(self, e) -> None:  # noqa: N802
        last = len(self.items) - 1
        if e.key() == Qt.Key.Key_Right:
            self.select(min(self.index + 1, last))
        elif e.key() == Qt.Key.Key_Left:
            self.select(max(min(self.index, last + 1) - 1, 0))

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())
        glass(p, r)
        focus_ring(p, r, r.height() / 2, self)
        dark = theme.MODE == "dark"
        inner_h = r.height() - 2 * self.PAD
        if self._ind > 0.01:  # the active section: the same flat tint, a step stronger; no edge, no lift
            pill = QRectF(self._x, self.PAD, self._w, inner_h)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, round(24 * self._ind)) if dark else QColor(0, 0, 0, round(14 * self._ind)))
            p.drawRoundedRect(pill, inner_h / 2, inner_h / 2)
        p.setFont(self.font_)
        for i, t in enumerate(self.items):
            lit = max(self._lit(i), 0.45 if i == self._hover else 0.0)
            # inactive names: MUTED, not SUBTLE: on the light nav's tinted glass SUBTLE fell to 4.3:1 (UX audit P2-17)
            p.setPen(mix(theme.MUTED, theme.TEXT, lit))
            p.drawText(QRectF(self._left(i), 0, self._widths[i], r.height()), Qt.AlignmentFlag.AlignCenter,
                       tr(t).upper())


# ---------------------------------------------------------------------------------------- crossfade
class FadeStack(QStackedWidget):
    """Pages crossfade: the old page's snapshot fades out while the new one fades in and settles 10 px upward.
    A new change while one is still running first lands the running one (fast arrow-key presses never grab a
    half-faded, half-moved page or stack snapshots)."""

    _settle = None  # lands the transition in flight

    def setCurrentIndex(self, index: int) -> None:  # noqa: N802
        if index == self.currentIndex():
            return
        if self._settle is not None:
            self._settle()
        old = self.currentWidget()
        if old is None or not self.isVisible():
            super().setCurrentIndex(index)
            return
        snap = QLabel(self)
        snap.setPixmap(old.grab())
        snap.setGeometry(old.geometry())
        snap.show()
        super().setCurrentIndex(index)
        new = self.currentWidget()
        snap.raise_()
        eff_old = QGraphicsOpacityEffect(snap)
        snap.setGraphicsEffect(eff_old)
        eff_new = QGraphicsOpacityEffect(new)
        eff_new.setOpacity(0.0)  # an effect starts at 1: without this the new page flashes in for one frame
        new.setGraphicsEffect(eff_new)
        geo = new.geometry()
        rise = 0 if theme.REDUCED_MOTION else 10  # reduced motion: a plain dissolve
        a = QVariantAnimation(self, duration=theme.DURATION_SLOW, easingCurve=EASE, startValue=0.0, endValue=1.0)

        def step(v) -> None:
            v = float(v)
            eff_new.setOpacity(v)
            eff_old.setOpacity(1.0 - min(1.0, v * 1.25))  # out nearly as slowly as the new one comes in (P3-2)
            new.move(geo.x(), geo.y() + int(rise * (1 - v)))

        def settle() -> None:
            self._settle = None
            a.stop()
            new.setGraphicsEffect(None)
            new.move(geo.topLeft())
            snap.deleteLater()
            a.deleteLater()

        self._settle = settle
        a.valueChanged.connect(step)
        a.finished.connect(settle)
        a.start()


def fade_in(widget: QWidget, duration: int = theme.DURATION) -> None:
    from .activity import AWAY, activity

    if activity().level == AWAY:
        # Nobody looking (minimised, covered): show it as it ends up. Every animation runs Qt's precise clock, which
        # makes Windows hold a 1 ms system timer and keeps the CPU out of deep sleep (powercfg /energy, notes §94);
        # the Overview's signal chip re-fades every few seconds, so this mattered while gaming.
        widget.setGraphicsEffect(None)
        return
    eff = QGraphicsOpacityEffect(widget)
    eff.setOpacity(0.0)  # never one full-opacity frame before the animation's first tick
    widget.setGraphicsEffect(eff)
    anim = QPropertyAnimation(eff, b"opacity", widget, duration=duration, startValue=0.0, endValue=1.0,
                              easingCurve=EASE)
    anim.finished.connect(lambda: widget.setGraphicsEffect(None))
    anim.start()


def fade_out(widget: QWidget, duration: int = theme.DURATION, then=None) -> None:
    """The mirror of fade_in: fade to nothing, hide, then call `then` (if given)."""
    eff = QGraphicsOpacityEffect(widget)
    widget.setGraphicsEffect(eff)
    anim = QPropertyAnimation(eff, b"opacity", widget, duration=duration, startValue=1.0, endValue=0.0,
                              easingCurve=EASE)

    def done() -> None:
        widget.hide()
        widget.setGraphicsEffect(None)
        if then is not None:
            then()

    anim.finished.connect(done)
    anim.start()


# ------------------------------------------------------------------------------------------- status
class Chip(QLabel):
    """Status: a small light point + text, straight on the stage. With `target` set, a chip that isn't "good" becomes
    a quiet link to where it can be looked at or fixed ("Sticks 5% off centre ›" opens Sticks: UX audit P2-20)."""

    clicked = Signal()

    def __init__(self, text: str = "", verdict: str = "", parent: QWidget | None = None, target: str = "") -> None:
        super().__init__(parent)
        self.verdict = verdict
        self.target = target  # the page a non-good chip opens ("" = plain status)
        self._hover = False
        self.setFont(theme.ui_font(12))
        self.set(text, verdict)

    def linked(self) -> bool:
        return bool(self.target) and self.verdict in ("watch", "bad", "todo")

    def set(self, text: str, verdict: str = "") -> None:
        self.verdict = verdict
        self.setText(text)
        # Never show() a chip that has no parent yet: Qt would make it a tiny top-level window for a moment
        # (Windows logged "Unable to set geometry … ChipClassWindow" at start-up). A parentless chip only hides;
        # adding it to a visible layout shows it.
        if self.parentWidget() is not None or not text:
            self.setVisible(bool(text))
        link = self.linked()
        extra = self.fontMetrics().horizontalAdvance("  ›") if link else 0
        self.setFixedSize(self.fontMetrics().horizontalAdvance(text) + (20 if verdict else 4) + extra, 22)
        self.setCursor(Qt.CursorShape.PointingHandCursor if link else Qt.CursorShape.ArrowCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus if link else Qt.FocusPolicy.NoFocus)
        self.setToolTip(tr("Open {page}", page=tr(self.target)) if link else "")
        if self.parentWidget() is not None:
            fade_in(self, theme.DURATION)
        self.update()

    def enterEvent(self, e) -> None:  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e) -> None:  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(e)

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        if self.linked() and e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(e)

    def keyPressEvent(self, e) -> None:  # noqa: N802
        if self.linked() and e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit()
            return
        super().keyPressEvent(e)

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())
        rtl = self.isRightToLeft()  # the light comes first: at the right edge in a mirrored window
        dot_x = r.width() - 6 if rtl else 6.0
        x = 2.0
        if self.verdict == "todo":  # a check not done yet: hollow point, so it reads as a to-do, not a result
            p.setPen(QPen(QColor(theme.MUTED), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(dot_x, r.center().y()), 2.8, 2.8)
            x = 17.0
        elif self.verdict:
            col = theme.VERDICT_COLOURS.get(self.verdict, theme.MUTED)
            glow(p, QPointF(dot_x, r.center().y()), 7, col, 0.35)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(col))
            p.drawEllipse(QPointF(dot_x, r.center().y()), 2.6, 2.6)
            x = 17.0
        p.setPen(QColor(theme.TEXT if self.verdict not in ("", "todo") else theme.MUTED))
        f = self.font()
        f.setUnderline(self.linked() and (self._hover or self.hasFocus()))
        p.setFont(f)
        text_r = QRectF(0, 0, r.width() - x, r.height()) if rtl else QRectF(x, 0, r.width() - x, r.height())
        p.drawText(text_r, Qt.AlignmentFlag.AlignVCenter, self.text() + ("  ›" if self.linked() else ""))


class StepDots(QWidget):
    def __init__(self, count: int = 4, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.count, self.current = count, 0
        self.setFixedSize(count * 14, 8)

    def set(self, current: int, count: int | None = None) -> None:
        if count is not None:
            self.count = count
            self.setFixedSize(count * 14, 8)
        self.current = current
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(self.count):
            p.setBrush(QColor(theme.INK if i <= self.current else theme.FAINT))
            p.drawEllipse(QPointF(4 + i * 14, 4), 2.5, 2.5)


__all__ = ["Chip", "FadeStack", "Pill", "QPoint", "RoundButton", "Stage", "StepDots", "TextNav", "glass",
           "contact_shadow", "eased", "fade_in", "glow", "mix", "run"]


_PLAIN_QUESTION = QMessageBox.question  # tests and tools patch this to answer for the user; ask() honours that


def _pointing_buttons(box: QMessageBox) -> None:
    """The answers show the pointing hand, like every other button in the app: a system box's buttons keep the
    arrow, so on Windows they didn't look clickable (owner, 2026-12-15, the Turn off controller question)."""
    for b in box.buttons():
        b.setCursor(Qt.CursorShape.PointingHandCursor)


def ask(parent: QWidget | None, title: str, text: str, yes: str, no: str | None = None,
        yes_is_safe: bool = False) -> bool:
    """A calm confirmation (UX audit P2-9): the app's own colours, no "?" icon, buttons named for what they do, short
    text. The safe answer is the default, so Enter or Esc never confirms something permanent by accident."""
    if QMessageBox.question is not _PLAIN_QUESTION:  # patched by a test or a tool: let it answer
        yes_no = QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        return QMessageBox.question(parent, title, text, yes_no, QMessageBox.StandardButton.No) == \
            QMessageBox.StandardButton.Yes
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.NoIcon)
    box.setWindowTitle(title)
    box.setText(title)
    box.setInformativeText(text)
    yes_b = box.addButton(yes, QMessageBox.ButtonRole.AcceptRole)
    no_b = box.addButton(no or tr("Not now"), QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(yes_b if yes_is_safe else no_b)  # yes_is_safe: "yes" is the recommended, harmless answer
    box.setEscapeButton(no_b)
    _pointing_buttons(box)
    box.exec()
    return box.clickedButton() is yes_b


def ask_choice(parent: QWidget, title: str, text: str, choices: list[str], cancel: str) -> int | None:
    """A calm question with several answers: the index of the one chosen, or None for `cancel` (also Esc and the
    window's close button). Same look as ask(); the safe answer, `cancel`, is the default."""
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.NoIcon)
    box.setWindowTitle(title)
    box.setText(title)
    box.setInformativeText(text)
    buttons = [box.addButton(c, QMessageBox.ButtonRole.ActionRole) for c in choices]
    cancel_b = box.addButton(cancel, QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(cancel_b)
    box.setEscapeButton(cancel_b)
    _pointing_buttons(box)
    box.exec()
    clicked = box.clickedButton()
    return buttons.index(clicked) if clicked in buttons else None
