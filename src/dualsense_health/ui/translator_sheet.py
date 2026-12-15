"""The Xbox translator's notice (§85, §87): what it does and its risks, read once before it is first switched on.
Same calm full-page sheet as the controller registration (register.py). The words live in translator/notice.py.

"Not now" is the default answer: Esc, ○ on the controller, and Enter all decline. Only a click (or Tab to the button
and Space) agrees, so nothing turns the translator on by accident.

Look: the four points sit in quiet glass panels (a hairline edge, a faint tint), the anti-cheat one with a soft amber
edge and light (the app's WATCH tone, never red: it is a heads-up, not an alarm). What the translator needs is one
panel of two rows with fixed columns (name · why · state · download page), so the states line up whichever are
installed. The sheet tightens its spacing on a short window so it fits the smallest one (900 × 600) whole.
"""

from __future__ import annotations

from PySide6.QtCore import QRect, QRectF, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QPainter, QPen
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from ..i18n import tr
from ..translator import notice
from . import theme
from .design import Chip, Pill, fade_in, fade_out
from .pages.common import VerdictDot, label

# Not part of the notice (translator/notice.py is the Windows side's words): a heads-up about the virtual
# controller's PS button, shown beside the answer buttons and as the Compatibility switch's tooltip.
PS_HINT = tr("On the virtual controller, PS is the Xbox Guide button. Windows may open the Game Bar.")

COMPACT_BELOW = 640  # px of sheet height: tighter spacing under this
MAX_WIDTH = 860
NAME_W, STATE_W, PILL_W = 92, 132, 136  # the needs list's columns: name · why (the rest) · state · download page
RADIUS = 14
ANTI_CHEAT_POINT = 1  # which of translator/notice.POINTS is "Not tested with anti-cheat" (the amber one)


class _Panel(QWidget):
    """A quiet glass panel: a faint tint and a hairline edge. `warn` turns both to the app's amber (WATCH), softly."""

    def __init__(self, warn: bool = False) -> None:
        super().__init__()
        self.warn = warn
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        dark = theme.MODE == "dark"
        if self.warn:
            fill = QColor(theme.WATCH)
            fill.setAlphaF(0.09 if dark else 0.08)
            edge = QColor(theme.WATCH)
            edge.setAlphaF(0.42)
        else:
            fill = QColor(255, 255, 255, 9) if dark else QColor(0, 0, 0, 6)
            edge = QColor(theme.OUTLINE)
            edge.setAlphaF(0.75)
        p.setBrush(fill)
        p.setPen(QPen(edge, 1))
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.drawRoundedRect(r, RADIUS, RADIUS)


class _Rule(QWidget):
    """A hairline between the rows of a list."""

    def __init__(self) -> None:
        super().__init__()
        self.setFixedHeight(1)

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        c = QColor(theme.OUTLINE)
        c.setAlphaF(0.45)
        p.fillRect(self.rect(), c)


class _Point(_Panel):
    """One point of the notice: its title (with a soft amber light when it is the warning) and its text."""

    def __init__(self, title: str, text: str, warn: bool = False) -> None:
        super().__init__(warn)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 16)
        lay.setSpacing(6)
        head = QHBoxLayout()
        head.setSpacing(6)
        if warn:
            head.addWidget(VerdictDot("watch", top=10))
        self.title = label(title, "", Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                           QFont.Weight.Medium)
        self.title.setStyleSheet("font-size: 15px;")
        head.addWidget(self.title, 1)
        lay.addLayout(head)
        self.body = label(text, "muted", Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.body.setStyleSheet("font-size: 13px;")
        lay.addWidget(self.body)
        lay.addStretch(1)
        self.lay = lay


class TranslatorSheet(QWidget):
    answered = Signal(bool)  # True: agreed (the caller accepts and switches on)

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._answer = False
        self._compact: bool | None = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addStretch(2)
        col_w = QWidget()
        col_w.setMaximumWidth(MAX_WIDTH)
        self.col = col = QVBoxLayout(col_w)
        col.setContentsMargins(24, 0, 24, 0)
        col.setSpacing(8)
        col.addWidget(label(notice.TITLE.upper(), "eyebrow", Qt.AlignmentFlag.AlignLeft))
        self.lead = label(notice.LEAD, "instruction", Qt.AlignmentFlag.AlignLeft)
        col.addWidget(self.lead)
        col.addSpacing(8)  # replaced in _tighten (indexes below)
        self.spacers = [col.count() - 1]

        self.grid = grid = QGridLayout()  # two by two: the whole notice fits a 900 × 600 window without scrolling
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(14)
        self.points = []
        self.panels: list[_Point] = []
        for i, (title, text) in enumerate(notice.POINTS):
            pt = _Point(title, text, warn=i == ANTI_CHEAT_POINT)  # the title is translated: found by place
            grid.addWidget(pt, i // 2, i % 2)
            self.points.append((pt.title, pt.body))
            self.panels.append(pt)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        grid.setRowStretch(0, 1)
        grid.setRowStretch(1, 1)
        col.addLayout(grid)
        col.addSpacing(10)
        self.spacers.append(col.count() - 1)

        # what it needs, with what's already here: fixed columns, so the states line up; a download page button when
        # missing (it only opens the maker's official page in the browser)
        col.addWidget(label(notice.NEEDS_TITLE.upper(), "eyebrow", Qt.AlignmentFlag.AlignLeft))
        needs_panel = _Panel()
        nl = QVBoxLayout(needs_panel)
        nl.setContentsMargins(18, 4, 14, 4)
        nl.setSpacing(0)
        self.needs: dict[str, tuple] = {}
        self.need_rows: list[QWidget] = []
        for n_i, (key, name, why, url) in enumerate(notice.NEEDS):
            if n_i:
                nl.addWidget(_Rule())
            line = QHBoxLayout()
            line.setSpacing(12)
            line.setContentsMargins(0, 0, 0, 0)
            n = label(name, "", Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, QFont.Weight.Medium)
            n.setStyleSheet("font-size: 15px;")
            n.setFixedWidth(NAME_W)
            w = label(why, "muted", Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            w.setStyleSheet("font-size: 13px;")
            state = Chip()
            state.setFixedHeight(22)
            slot = QWidget()
            slot.setFixedWidth(STATE_W)
            sl = QHBoxLayout(slot)
            sl.setContentsMargins(0, 0, 0, 0)
            sl.addWidget(state, 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            get = Pill(notice.GET)
            get.setObjectName("secondary")
            get.setFixedWidth(max(PILL_W, get.sizeHint().width()))  # a longer word in another language
            get.setToolTip(url)
            sp = get.sizePolicy()
            sp.setRetainSizeWhenHidden(True)  # the columns stay put when it hides
            get.setSizePolicy(sp)
            get.clicked.connect(lambda _c=False, u=url: QDesktopServices.openUrl(QUrl(u)))
            line.addWidget(n)
            line.addWidget(w, 1)
            line.addWidget(slot)
            line.addWidget(get, 0, Qt.AlignmentFlag.AlignVCenter)
            row_w = QWidget()
            row_w.setLayout(line)
            row_w.setMinimumHeight(52)
            nl.addWidget(row_w)
            self.need_rows.append(row_w)
            self.needs[key] = (state, get)
        col.addWidget(needs_panel)
        self.need_note = label("", "faint", Qt.AlignmentFlag.AlignLeft)
        self.need_note.setMinimumHeight(20)  # reserved: the note appearing moves nothing
        col.addWidget(self.need_note)
        col.addSpacing(6)
        self.spacers.append(col.count() - 1)

        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        self.hint = label(PS_HINT, "faint", Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        buttons.addWidget(self.hint, 1)
        self.no_btn = Pill(notice.CANCEL)
        self.no_btn.setObjectName("secondary")
        self.no_btn.clicked.connect(lambda: self.close_sheet(False))
        self.yes_btn = Pill(notice.AGREE)
        self.yes_btn.clicked.connect(lambda: self.close_sheet(True))
        self.yes_btn.setAutoDefault(False)
        buttons.addWidget(self.no_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        buttons.addWidget(self.yes_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        col.addLayout(buttons)

        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(col_w, 100)  # the column takes the width up to its maximum; the margins share what's left
        row.addStretch(1)
        outer.addLayout(row)
        outer.addStretch(3)
        self.hide()

    def refresh_needs(self, reqs: list[dict] | None = None) -> None:
        """Show what's installed; without the required driver, agreeing is not possible (and the note says why)."""
        reqs = reqs if reqs is not None else notice.requirements()
        for r in reqs:
            state, get = self.needs[r["key"]]
            if r["installed"]:
                state.set(notice.INSTALLED, "good")
            else:  # missing: amber when it is required, a hollow point when it is only a nice-to-have
                state.set(notice.MISSING, "watch" if r["required"] else "todo")
            get.setVisible(not r["installed"])
        ok = notice.ready(reqs)
        self.yes_btn.setEnabled(ok)
        self.yes_btn.setToolTip("" if ok else notice.NEED_VIGEM_FIRST)  # in the app's own glass, never native
        self.need_note.setText("" if ok else notice.NEED_VIGEM_FIRST)
        self.need_note.setStyleSheet("" if ok else f"color: {theme.WATCH};")

    # ------------------------------------------------------------------------------------------ fit
    def _tighten(self, compact: bool) -> None:
        """Roomy on a big window, tight on a short one: spacing and the lead's size only; the words don't change."""
        if compact == self._compact:
            return
        self._compact = compact
        self.col.setSpacing(5 if compact else 8)
        for idx, big, small in zip(self.spacers, (18, 14, 10), (4, 6, 2), strict=True):
            self.col.itemAt(idx).changeSize(0, small if compact else big, QSizePolicy.Policy.Minimum,
                                            QSizePolicy.Policy.Fixed)
        self.grid.setVerticalSpacing(10 if compact else 14)
        self.grid.setHorizontalSpacing(10 if compact else 14)
        for pt in self.panels:
            pt.lay.setContentsMargins(16, 9 if compact else 14, 16, 10 if compact else 16)
            pt.lay.setSpacing(2 if compact else 6)
            pt.title.setStyleSheet(f"font-size: {14 if compact else 15}px;")
            pt.body.setStyleSheet(f"font-size: {12 if compact else 13}px;")
        for row_w in self.need_rows:
            row_w.setMinimumHeight(44 if compact else 52)
        self.need_note.setMinimumHeight(16 if compact else 20)
        self.lead.setStyleSheet(f"font-size: {15 if compact else 18}px;")
        self.col.invalidate()

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self._tighten(self.height() < COMPACT_BELOW)

    def open_at(self, rect: QRect) -> None:
        self.refresh_needs()  # checked each time: someone may have installed a driver in the meantime
        self._tighten(rect.height() < COMPACT_BELOW)
        self.setGeometry(rect)
        self.setEnabled(True)
        self.show()
        self.raise_()
        fade_in(self, theme.DURATION_SLOW)
        self.no_btn.setFocus(Qt.FocusReason.OtherFocusReason)  # the safe answer has the focus

    def close_sheet(self, agreed: bool) -> None:
        if not self.isVisible() or not self.isEnabled():
            return
        if agreed and not self.yes_btn.isEnabled():
            return
        self._answer = agreed
        parent = self.parentWidget()
        if parent is not None:
            parent.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
            parent.setFocus(Qt.FocusReason.OtherFocusReason)
        self.setEnabled(False)  # no second click while it leaves
        fade_out(self, theme.DURATION, then=lambda: self.answered.emit(self._answer))

    def keyPressEvent(self, e) -> None:  # noqa: N802
        if e.key() in (Qt.Key.Key_Escape, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.close_sheet(False)  # Enter never agrees: the safe answer is the default
        else:
            super().keyPressEvent(e)

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        bg = QColor(theme.BG)
        bg.setAlphaF(1.0)  # the page behind must not read through (as the registration sheet)
        p.fillRect(self.rect(), bg)


__all__ = ["PS_HINT", "TranslatorSheet"]
