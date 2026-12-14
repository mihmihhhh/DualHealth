"""A quiet line where a test is started: is the controller's own light guiding the test? (Settings ▸ Light cues)

Without it the switch is only found in Settings. It sits at the bottom-left of the pages that have light cues
(Sticks, Buttons, Triggers, Haptics, Touch & motion), level with the action pills, and says one of:

    ● Light cues on · Turn off        a click switches them off (the calm option: no trip to Settings)
      Light cues off · Turn on        a click switches them on
      Light cues off · Set up lights  the lights were never confirmed: a click goes to Sound & light, where "Side
                                      light colours" is answered (the tooltip says so)

It reuses the rules of diagnostics/light_cues.py (`available`, SETTING) and the same saved setting as Settings; it
changes none of them. Settings reads the setting each time it is shown, so the two never disagree.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ..diagnostics import light_cues
from ..i18n import mark, tr
from ..monitor import settings
from . import theme
from .design import focus_ring, note_focus

# the pages that follow a test with the light (diagnostics/light_cues.TESTS), by their menu name; never Sound & light
PAGES = ("Sticks", "Buttons", "Triggers", "Haptics", "Touch & motion")  # menu ids, English
WIDTH = 236  # reserved on both sides of the action pills, so the pills stay centred (more when a language needs it)
MAX_WIDTH = 300
LINES = (mark("Light cues on · Turn off"), mark("Light cues off · Turn on"), mark("Light cues off · Set up lights"))


def hint_width() -> int:
    """Room for the longest of the three lines in the language in use (never less than the English width)."""
    fm = QFontMetrics(theme.ui_font(12))
    need = max(fm.horizontalAdvance(tr(t)) for t in LINES) + 20 + 10  # status light + padding
    return max(WIDTH, min(MAX_WIDTH, need))

LEGEND = mark("White: get ready · Blue: do it · Red: hands off · Green: done")


class CueHint(QWidget):
    go_to = Signal(str)  # a page of the app to open ("Sound & light")
    changed = Signal(bool)  # the person switched the cues (True = on)

    def __init__(self, hub) -> None:
        super().__init__()
        self.hub = hub
        self.state = "off"  # "on" | "off" | "locked" | "hidden"
        self.why = ""
        self._hover = False
        self._font = theme.ui_font(12)
        self.setFixedSize(hint_width(), 26)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        sp = self.sizePolicy()
        sp.setRetainSizeWhenHidden(True)  # off the cue pages the row keeps its width: the pills stay centred
        self.setSizePolicy(sp)
        self._page_ok = False  # is the page on screen one that has light cues?
        self.refresh()

    # ---------------------------------------------------------------------------------------- what it says
    def refresh(self) -> None:
        """Read the setting and the controller's lights again (cheap: one settings read and one small query)."""
        ok, why = light_cues.available(self.hub, "")
        self.why = why
        if getattr(self.hub, "ds", None) is None:
            self.state = "hidden"  # no controller: the page is veiled anyway
        elif not ok:
            self.state = "locked"
        else:
            self.state = "on" if light_cues.setting_on() else "off"
        self.setVisible(self._page_ok and self.state != "hidden")
        self.setToolTip(self._tip())
        self.setAccessibleName(self.line())
        self.update()

    def set_page(self, name: str) -> None:
        """The window shows another page: the line is for the test pages only."""
        self._page_ok = name in PAGES
        self.refresh()

    def line(self) -> str:
        # the " · " between the words and the action is kept in every translation: paintEvent draws the two parts apart
        return {"on": tr(LINES[0]), "off": tr(LINES[1]), "locked": tr(LINES[2])}.get(self.state, "")

    def _tip(self) -> str:
        if self.state == "on":
            return tr("The controller's light guides each test. {legend}", legend=tr(LEGEND))
        if self.state == "off":
            return tr("Follow a test by the controller's own light instead of the screen.")
        if self.state == "locked":
            return self.why
        return ""

    # ---------------------------------------------------------------------------------------- acting
    def activate(self) -> None:
        if self.state == "locked":
            self.go_to.emit("Sound & light")
            return
        if self.state not in ("on", "off"):
            return
        on = self.state == "off"
        try:
            settings.save(light_cues.SETTING, on)
        except OSError:
            return
        self.refresh()
        self.changed.emit(on)

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton:
            self.activate()

    def keyPressEvent(self, e) -> None:  # noqa: N802
        if e.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.activate()
            return
        super().keyPressEvent(e)

    def enterEvent(self, e) -> None:  # noqa: N802
        self._hover = True
        self.update()

    def leaveEvent(self, e) -> None:  # noqa: N802
        self._hover = False
        self.update()

    def focusInEvent(self, e) -> None:  # noqa: N802
        super().focusInEvent(e)
        note_focus(self, e)

    def focusOutEvent(self, e) -> None:  # noqa: N802
        super().focusOutEvent(e)
        self.update()

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        self.refresh()

    # ---------------------------------------------------------------------------------------- drawing
    def paintEvent(self, _e) -> None:  # noqa: N802
        text = self.line()
        if not text:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        focus_ring(p, QRectF(self.rect()).adjusted(1, 1, -1, -1), 8, self)
        p.setFont(self._font)
        on = self.state == "on"
        col = QColor(theme.TEXT if (self._hover or on) else theme.MUTED)
        # a small light: lit (the verdict green) when the cues are on, an empty ring when they are not
        rtl = self.isRightToLeft()
        w = float(self.width())
        cy = self.height() / 2
        dot_x = w - 12.0 if rtl else 6.0
        if on:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.GOOD))
            p.drawEllipse(QRectF(dot_x, cy - 3.0, 6.0, 6.0))
        else:
            p.setPen(QPen(QColor(theme.MUTED), 1.2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QRectF(dot_x + 0.5, cy - 2.5, 5.0, 5.0))
        head, _sep, tail = text.partition(" · ")
        p.setPen(col)
        fm = QFontMetrics(self._font)
        hw = fm.horizontalAdvance(head)
        al = Qt.AlignmentFlag.AlignVCenter | (Qt.AlignmentFlag.AlignRight if rtl else Qt.AlignmentFlag.AlignLeft)
        # the action in the quieter colour, underlined on hover: it reads as a link
        f = QFont(self._font)
        f.setUnderline(self._hover)
        action = " · " + tail
        aw = QFontMetrics(f).horizontalAdvance(action)
        if rtl:  # starts at the right edge, the action follows to its left
            hx = w - 20.0 - hw - 4
            p.drawText(QRectF(hx, 0, hw + 4, self.height()), al, head)
            p.setFont(f)
            p.setPen(QColor(theme.TEXT if self._hover else theme.SUBTLE))
            p.drawText(QRectF(max(0.0, hx - aw - 4), 0, min(aw + 4, hx), self.height()), al, action)
        else:
            x = 20.0
            p.drawText(QRectF(x, 0, hw + 4, self.height()), al, head)
            p.setFont(f)
            p.setPen(QColor(theme.TEXT if self._hover else theme.SUBTLE))
            p.drawText(QRectF(x + hw, 0, max(0.0, w - x - hw), self.height()), al, action)
