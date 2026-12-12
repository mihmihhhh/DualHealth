from __future__ import annotations

import re

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QMenu, QSizePolicy, QVBoxLayout, QWidget

from .. import theme
from ..design import Pill, fade_in, glow

_EMOJI = re.compile(r"^[\s✅⚠️❌ℹ️️]+")


class Card(QFrame):
    """A quiet group: no border, no fill. Space does the separating (PlayStation 'empty' look)."""

    def __init__(self, title: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(10)
        if title:
            t = QLabel(title.upper())
            t.setObjectName("eyebrow")
            self.lay.addWidget(t)


def verdict_badge(label: QLabel, verdict: str, text: str) -> None:
    """Status, not a control: coloured dot + text on the stage. No fill, no pill shape, so it never looks clickable.
    (Only things you can click get a filled pill.)"""
    colour = theme.VERDICT_COLOURS.get(verdict, theme.MUTED)
    clean = _EMOJI.sub("", text).strip()
    label.setTextFormat(Qt.TextFormat.RichText)
    label.setText(f'<span style="color:{colour}; font-size:9px">●</span>&nbsp;&nbsp;{clean}')
    label.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
    label.setStyleSheet(f"background: transparent; color: {theme.TEXT}; padding: 4px 2px;")
    label.setCursor(Qt.CursorShape.ArrowCursor)
    fade_in(label, theme.DURATION_FAST)


def clear_badge(label: QLabel, text: str = "") -> None:
    label.setStyleSheet("")
    label.setText(text)


def hint(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("faint")
    lab.setWordWrap(True)
    return lab


def actions_bar(*widgets: QWidget) -> QWidget:
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(8)
    lay.addStretch(1)
    for x in widgets:
        lay.addWidget(x)
    return w


def flat_menu(menu: QMenu) -> QMenu:
    """Rounded, flat menus: no native window frame or drop shadow (the app is flat everywhere, §38)."""
    menu.setWindowFlags(menu.windowFlags() | Qt.WindowType.FramelessWindowHint
                        | Qt.WindowType.NoDropShadowWindowHint)
    menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    return menu


def flat_combo(combo):
    """Same flat, rounded popup for drop-downs."""
    popup = combo.view().window()
    popup.setWindowFlags(popup.windowFlags() | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.NoDropShadowWindowHint)
    popup.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    combo.setFocusPolicy(Qt.FocusPolicy.TabFocus)
    return combo


def menu_pill(text: str, items: list[tuple[str, object]], kind: str = "secondary") -> Pill:
    """A pill that opens a rounded menu (like the video's 'Free view ⌃' dropdown)."""
    pill = Pill(f"{text}  ⌃")
    pill.setObjectName(kind)
    menu = QMenu(pill)
    flat_menu(menu)
    menu.setFont(theme.ui_font(13))
    for label, fn in items:
        if label == "-":
            menu.addSeparator()
        else:
            menu.addAction(label, fn)

    def show() -> None:
        size = menu.sizeHint()
        menu.popup(pill.mapToGlobal(QPoint(pill.width() - size.width(), -size.height() - 8)))

    pill.clicked.connect(show)
    pill.menu_ = menu
    return pill


def label(text: str = "", name: str = "", align=Qt.AlignmentFlag.AlignCenter, weight: QFont.Weight | None = None
          ) -> QLabel:
    lab = QLabel(text)
    if name:
        lab.setObjectName(name)
    lab.setAlignment(align)
    lab.setWordWrap(True)
    if weight is not None:
        f = lab.font()
        f.setWeight(weight)
        lab.setFont(f)
    return lab


class VerdictDot(QWidget):
    def __init__(self, level: str = "info", top: int = 10) -> None:
        super().__init__()
        self.level, self._top = level, top
        self.setFixedSize(14, 20)

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        col = QColor(theme.VERDICT_COLOURS.get(self.level, theme.MUTED))
        c = QPointF(6, self._top)
        glow(p, c, 8, col, 0.35 if self.level in theme.VERDICT_COLOURS else 0.0)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(col)
        p.drawEllipse(c, 2.8, 2.8)


class VerdictRow(QWidget):
    """Dot + one sentence (+ a quieter detail line when something needs a look). Information on the stage, unboxed."""

    def __init__(self, level: str, text: str, detail: str = "", when: str = "", quiet: bool = False) -> None:
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 4)
        lay.setSpacing(8)
        lay.addWidget(VerdictDot(level), 0, Qt.AlignmentFlag.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(1)
        t = QLabel(text)
        t.setWordWrap(True)
        t.setFont(theme.ui_font(13 if quiet else 14))
        if quiet:
            t.setObjectName("muted")  # the all-clear line under the problems: present, not competing
        col.addWidget(t)
        if detail and level != "good":
            d = label(detail, "faint", Qt.AlignmentFlag.AlignLeft)
            col.addWidget(d)
        elif detail:
            t.setToolTip(detail)
        lay.addLayout(col, 1)
        if when:
            w = label(when, "faint", Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
            w.setWordWrap(False)
            lay.addWidget(w, 0, Qt.AlignmentFlag.AlignTop)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
