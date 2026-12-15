from __future__ import annotations

import re

from PySide6.QtCore import QPoint, QPointF, QSize, Qt, Signal
from PySide6.QtGui import QActionGroup, QColor, QFont, QPainter
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QSizePolicy,
    QStackedLayout,
    QVBoxLayout,
    QWidget,
)

from .. import theme
from ..design import Pill, fade_in, glassify, glow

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


def why(summaries: list[str]) -> str:
    """The reason behind a non-good result, said on the page instead of only in a tooltip (UX audit P2-5): the first
    sentence of each summary, joined. Empty when everything is fine."""
    out = []
    for s in summaries:
        s = s.strip()
        if s:
            out.append(s.split(". ")[0].rstrip(".") + ".")
    return "  ".join(out)


PROSE_WIDTH = 600  # px: ~70–80 characters at 13–14 px, the comfortable reading measure
PROSE_LINE = 118  # % of Qt's line box: Hind's own box is already ~1.6 em, so 150 % read as double spacing


def prose_html(text: str, line: int = PROSE_LINE, gap_px: int = 10) -> str:
    """Plain text → rich text with room to breathe: line height `line` %, blank-line paragraphs spaced `gap_px`.
    Escapes &, <, > so any text is safe."""
    import html

    line = round(line * theme.line_scale())  # CJK/Arabic fallback fonts have a taller line box (ui/theme.py)
    paras = [html.escape(p.strip()).replace("\n", "<br>") for p in text.split("\n\n") if p.strip()]
    return "".join(f'<p style="line-height:{line}%; margin:0 0 {gap_px}px 0;">{p}</p>' for p in paras)


def prose(text: str = "", name: str = "muted", width: int = PROSE_WIDTH,
          align=Qt.AlignmentFlag.AlignLeft) -> QLabel:
    """Running text (answers, explanations, help): readable measure, generous line height, paragraph spacing.
    Use it for anything longer than one line, especially Help and the FAQ (owner, 2026-12-13: text needs room and
    symmetry). Update it with `set_prose(label, text)` so the formatting stays."""
    lab = QLabel()
    lab.setObjectName(name)
    lab.setTextFormat(Qt.TextFormat.RichText)
    lab.setWordWrap(True)
    lab.setMaximumWidth(width)
    lab.setAlignment(align | Qt.AlignmentFlag.AlignTop)
    lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    set_prose(lab, text)
    return lab


def set_prose(lab: QLabel, text: str) -> None:
    lab.setText(prose_html(text) if text else "")
    lab.setAccessibleDescription(text)


def hint(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("faint")
    lab.setWordWrap(True)
    return lab


SLOT_H = 36  # one 22 px line: text appearing or changing in the slot moves nothing


def status_slot(status: QLabel, idle_text: str = "") -> tuple[QWidget, QLabel]:
    """The page's ONE instruction line, under the hero, the same place on every page (UX explore #5/#9). `status` is
    the live line (progress, results, one-off messages); `idle_text` is the quiet line shown only while `status` is
    empty, so an idle page still says what to do. Both share one slot of fixed height, so nothing ever moves."""
    slot = QWidget()
    slot.setFixedHeight(SLOT_H)
    lay = QStackedLayout(slot)
    lay.setStackingMode(QStackedLayout.StackingMode.StackAll)
    lay.setContentsMargins(0, 0, 0, 0)
    idle = label(idle_text, "muted")
    idle.setWordWrap(False)
    if not idle_text or status.text():  # hide only: on Windows a shown, unplaced label flashes up as its own window
        idle.hide()
    status.setMinimumHeight(0)
    lay.addWidget(idle)
    lay.addWidget(status)
    return slot, idle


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
    # the same frosted glass as the page menu (owner, 2026-12-13: not a dark blue tint): the list's own fill goes, the
    # glass is painted under its items
    menu.setStyleSheet("QMenu { background: transparent; border: none; }")
    glassify(menu)
    return menu


class ChoicePill(Pill):
    """A one-of-N choice that looks and behaves like every other menu in the app: a pill showing the current choice
    and a chevron, opening a flat, glassified QMenu of exclusive checkable items. It replaces QComboBox, whose private
    popup window (frameless + translucent) painted wrongly over the main window on Windows. The small combo-compatible
    API (currentIndex, currentData, addItem, ...) keeps callers and tests simple. Width is fixed to the longest item,
    so the pill never jumps when the choice changes."""

    currentIndexChanged = Signal(int)  # noqa: N815
    currentTextChanged = Signal(str)  # noqa: N815

    def __init__(self, parent: QWidget | None = None, kind: str = "secondary") -> None:
        super().__init__("", parent)
        self.setObjectName(kind)
        self._items: list[tuple[str, object]] = []
        self._index = -1
        self._menu = QMenu(self)
        flat_menu(self._menu)
        self._menu.setFont(theme.ui_font(13))
        self._group = QActionGroup(self._menu)
        self._group.setExclusive(True)
        self._min_w = 0
        self.clicked.connect(self._open)

    # --- combo-compatible API -------------------------------------------------------------------------------
    def count(self) -> int:
        return len(self._items)

    def addItem(self, text: str, data: object = None) -> None:  # noqa: N802
        i = len(self._items)
        self._items.append((text, data))
        act = self._menu.addAction(text)
        act.setCheckable(True)
        self._group.addAction(act)
        act.triggered.connect(lambda _c=False, n=i: self.setCurrentIndex(n))
        if self._index < 0:
            self.setCurrentIndex(0)
        else:
            self._refresh()

    def clear(self) -> None:
        for act in list(self._group.actions()):
            self._group.removeAction(act)
            self._menu.removeAction(act)
        self._items.clear()
        self._index = -1
        self._refresh()

    def itemText(self, i: int) -> str:  # noqa: N802
        return self._items[i][0]

    def itemData(self, i: int) -> object:  # noqa: N802
        return self._items[i][1]

    def currentIndex(self) -> int:  # noqa: N802
        return self._index

    def currentText(self) -> str:  # noqa: N802
        return self._items[self._index][0] if self._index >= 0 else ""

    def currentData(self) -> object:  # noqa: N802
        return self._items[self._index][1] if self._index >= 0 else None

    def findData(self, data: object) -> int:  # noqa: N802
        return next((i for i, (_t, d) in enumerate(self._items) if d == data), -1)

    def findText(self, text: str) -> int:  # noqa: N802
        return next((i for i, (t, _d) in enumerate(self._items) if t == text), -1)

    def setCurrentText(self, text: str) -> None:  # noqa: N802
        i = self.findText(text)
        if i >= 0:
            self.setCurrentIndex(i)

    def setCurrentIndex(self, i: int) -> None:  # noqa: N802
        if not -1 <= i < len(self._items) or i == self._index:
            return
        self._index = i
        self._refresh()
        if not self.signalsBlocked():
            self.currentIndexChanged.emit(i)
            self.currentTextChanged.emit(self.currentText())

    # --- look + behaviour -----------------------------------------------------------------------------------
    def _shown(self, text: str) -> str:
        return f"{text}  \u2304"  # the closed-menu chevron (⌃ opens upward in menu_pill; this one opens downward)

    def _refresh(self) -> None:
        acts = self._group.actions()
        for n, act in enumerate(acts):
            act.setChecked(n == self._index)
        self.setText(self._shown(self.currentText()))
        self.ensurePolished()  # measure with the style sheet's font, not the one it had before it was shown
        fm = self.fontMetrics()
        self._min_w = max((fm.horizontalAdvance(self._shown(t)) for t, _d in self._items), default=0) + 48
        self.updateGeometry()
        self.update()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(max(self._min_w, 96), 40)

    def _open(self) -> None:
        if not self._items:
            return
        menu = self._menu
        size = menu.sizeHint()
        below = self.mapToGlobal(QPoint(0, self.height() + 6))
        above = self.mapToGlobal(QPoint(0, -size.height() - 6))
        screen = self.screen().availableGeometry() if self.screen() else None
        pos = below
        if screen is not None:
            if below.y() + size.height() > screen.bottom() and above.y() >= screen.top():
                pos = above
            x = min(max(pos.x(), screen.left() + 4), screen.right() - size.width() - 4)
            y = min(max(pos.y(), screen.top() + 4), screen.bottom() - size.height() - 4)
            pos = QPoint(x, y)
        acts = self._group.actions()
        menu.popup(pos, acts[self._index] if 0 <= self._index < len(acts) else None)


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
