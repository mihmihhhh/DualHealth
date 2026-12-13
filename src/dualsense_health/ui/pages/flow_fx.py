"""Small helpers for the Sticks flow cards: space that stays reserved, and soft appear/vanish.

Why a separate file: the calibration cards, the range card and the page share them, and `common.py` is not ours.
(UX audit P2-2 no layout jumps, P3-3 Keep/Undo fade, P2-4 one-off messages fade away.)
"""

from __future__ import annotations

from PySide6.QtCore import QObject, QPropertyAnimation, Qt, QTimer
from PySide6.QtWidgets import QGraphicsOpacityEffect, QGridLayout, QHBoxLayout, QLabel, QWidget

from .. import theme
from ..design import EASE, fade_in, fade_out

# the instruction text on a card, one step down from the page's 22 px so a sentence fits one line (UX explore #22)
STEP_CSS = "font-size: 19px; font-weight: 300;"
ONE_OFF_MS = 6000  # a one-off status message stays this long, then fades (UX audit P2-4)


def reserve(*widgets: QWidget) -> None:
    """Keep the widget's space in the layout while it is hidden: showing it later moves nothing (UX audit P2-2)."""
    for w in widgets:
        sp = w.sizePolicy()
        sp.setRetainSizeWhenHidden(True)
        w.setSizePolicy(sp)


def show_fade(widget: QWidget) -> None:
    """Show with a short fade instead of popping in (UX audit P3-3)."""
    if widget.isHidden():
        widget.show()
        fade_in(widget, theme.DURATION_FAST)


def hide_fade(widget: QWidget) -> None:
    """Hide NOW (the flow's own checks read isHidden() and must see the truth at once) but let a picture of the
    widget fade away where it stood, so it doesn't vanish in one frame (UX audit P3-3). Needs `reserve(widget)`
    so the space stays."""
    parent = widget.parentWidget()
    was_visible = widget.isVisible()
    widget.hide()
    if not was_visible or parent is None:
        return
    ghost = QLabel(parent)
    ghost.setPixmap(widget.grab())
    ghost.setGeometry(widget.geometry())
    ghost.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    ghost.show()
    fade_out(ghost, theme.DURATION_FAST, then=ghost.deleteLater)


class OneOff(QObject):
    """Makes a QLabel a status line whose one-off messages fade out after ~6 s (UX audit P2-4).

    `say(text)` is a message that clears itself; `keep(text)` is an instruction or result that stays until replaced.
    `clear()` drops a one-off at once (page shown again, controller reconnected). It fades by opacity only; the
    label itself sits in the page's fixed-height slot, so nothing around the dials moves."""

    def __init__(self, lab: QLabel, ms: int = ONE_OFF_MS) -> None:
        super().__init__(lab)
        self.lab = lab
        self._oneoff = False
        self._effect = QGraphicsOpacityEffect(lab)
        self._effect.setOpacity(1.0)
        lab.setGraphicsEffect(self._effect)
        self._fade = QPropertyAnimation(self._effect, b"opacity", self, duration=theme.DURATION_SLOW,
                                        startValue=1.0, endValue=0.0, easingCurve=EASE)
        self._fade.finished.connect(self._faded)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(ms)
        self._timer.timeout.connect(self._fade.start)

    def _stop(self) -> None:
        self._timer.stop()
        self._fade.stop()
        self._effect.setOpacity(1.0)

    def _faded(self) -> None:
        if self._oneoff:
            self.clear()

    def keep(self, text: str) -> None:
        self._stop()
        self._oneoff = False
        self.lab.setText(text)
        self.lab.setVisible(bool(text))

    def say(self, text: str) -> None:
        self._stop()
        self._oneoff = bool(text)
        self.lab.setText(text)
        self.lab.setVisible(bool(text))
        if text:
            self._timer.start()

    def clear(self) -> None:
        """Drop a one-off message; leave an instruction or a result alone."""
        if not self._oneoff:
            return
        self._stop()
        self._oneoff = False
        self.lab.setText("")
        self.lab.setVisible(False)

    def is_oneoff(self) -> bool:
        return self._oneoff


def button_row(*buttons: QWidget) -> QWidget:
    """The card's buttons as ONE group, centred (Cancel + Start, or Undo / Again / Keep). A hidden button takes no
    room, so whatever is visible is what gets centred; the row keeps its height, so the card never grows or shrinks
    when a button appears (UX explore #7, P2-2). Buttons fade in (show_fade), they don't pop."""
    row = QWidget()
    row.setMinimumHeight(max(b.sizeHint().height() for b in buttons))
    lay = QHBoxLayout(row)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(10)
    lay.addStretch(1)
    for b in buttons:
        lay.addWidget(b)
    lay.addStretch(1)
    return row


def footer(note: QLabel, badge: QLabel) -> QWidget:
    """The card's footnote and its saved/verified badge in ONE cell: the note ("Temporary until you press Keep…") says
    it until the change is saved, then the badge says "Saved + verified" in the same place. A real gap above, so the
    note never touches the instruction (UX explore #6)."""
    cell = QWidget()
    grid = QGridLayout(cell)
    grid.setContentsMargins(0, 0, 0, 0)
    note.setContentsMargins(0, 7, 0, 0)
    badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
    badge.setContentsMargins(0, 2, 0, 0)
    grid.addWidget(note, 0, 0, Qt.AlignmentFlag.AlignCenter)
    grid.addWidget(badge, 0, 0, Qt.AlignmentFlag.AlignCenter)
    return cell
