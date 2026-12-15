"""The in-app guide: "How to use DualHealth", an illustrated walk through the app, one topic per screen.

An opaque sheet like About, the welcome and the registration (it covers the page; Settings itself has no spare
height for it), opened from Settings (the Guide pill next to About) and from the top of the Help list. It
opens on the list of topics; each topic is one screen: a real screenshot of that page with rings, an arrow and
numbers drawn on it (art.ShotView) beside the steps that carry the same numbers, then Back and Next. Left and
Right arrows go back and on (mirrored in a right-to-left language), Esc closes. The layout mirrors with the
language; the screenshots do not (they are pictures).
"""

from __future__ import annotations

from PySide6.QtCore import QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ... import edition
from ...i18n import tr
from .. import theme
from ..design import Pill, StepDots, fade_in, fade_out, focus_ring, mix, note_focus
from ..pages.common import label
from . import art
from .topics import Topic, topics

COLUMN_MAX = 1040  # px: the widest the sheet's content gets on a big window
STEPS_W = 340  # px: the steps beside the picture
GAP = 28
ROW_H = 60
TOP = 34  # px above the title


def title_text() -> str:
    return tr("How to use {app}", app=edition.app_name())


class _Badge(QWidget):
    """The number in front of a step: the same disc as on the picture."""

    D = art.BADGE_D + 2

    def __init__(self, n: int | None) -> None:
        super().__init__()
        self.n = n
        self.setFixedSize(self.D, self.D)

    def paintEvent(self, _e) -> None:  # noqa: N802
        if self.n is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.ACCENT))
        p.drawEllipse(QRectF(1, 1, art.BADGE_D, art.BADGE_D))
        p.setPen(QColor(theme.BG))
        p.setFont(theme.ui_font(12, QFont.Weight.Bold))
        p.drawText(QRectF(1, 1, art.BADGE_D, art.BADGE_D), int(Qt.AlignmentFlag.AlignCenter), str(self.n))


class StepRow(QWidget):
    def __init__(self, n: int | None, text: str) -> None:
        super().__init__()
        self.n, self.text = n, text
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        lay.addWidget(_Badge(n), 0, Qt.AlignmentFlag.AlignTop)
        self.body = label(text, "", Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.body.setWordWrap(True)
        self.body.setStyleSheet("font-size: 14px;")
        lay.addWidget(self.body, 1)


class TopicRow(QWidget):
    """One line of the contents: a number, the topic, what it covers. Outlined like Help's rows (it is clickable)."""

    clicked = Signal()

    def __init__(self, n: int, title: str, summary: str) -> None:
        super().__init__()
        self.n, self.title, self.summary = n, title, summary
        self._hover = 0.0
        self.setFixedHeight(ROW_H)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAccessibleName(title)

    def keyPressEvent(self, e) -> None:  # noqa: N802
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit()
            return
        super().keyPressEvent(e)

    def focusInEvent(self, e) -> None:  # noqa: N802
        super().focusInEvent(e)
        note_focus(self, e)

    def focusOutEvent(self, e) -> None:  # noqa: N802
        super().focusOutEvent(e)
        self.update()

    def enterEvent(self, e) -> None:  # noqa: N802
        self._hover = 1.0
        self.update()

    def leaveEvent(self, e) -> None:  # noqa: N802
        self._hover = 0.0
        self.update()

    def mousePressEvent(self, e) -> None:  # noqa: N802
        self.clicked.emit()

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0, 3, 0, -3)
        fill = QColor(theme.HOVER_FILL)
        fill.setAlphaF(1.0 if self._hover else 0.0)
        p.setPen(QPen(mix(theme.OUTLINE, theme.OUTLINE_HOVER, self._hover), 1))
        p.setBrush(fill)
        p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), 16, 16)
        focus_ring(p, r, 16, self)
        rtl = self.isRightToLeft()
        text_w = r.width() - 22 - 22 - 26  # padding either side; the number's column is 26 wide
        text_l = r.left() + 22 if rtl else r.left() + 22 + 26
        align = Qt.AlignmentFlag.AlignRight if rtl else Qt.AlignmentFlag.AlignLeft
        p.setPen(QColor(theme.MUTED))
        p.setFont(theme.ui_font(12, QFont.Weight.Medium))
        nx = r.right() - 22 - 20 if rtl else r.left() + 22
        p.drawText(QRectF(nx, r.top(), 20, r.height()), int(Qt.AlignmentFlag.AlignCenter), str(self.n))
        p.setPen(QColor(theme.TEXT))
        p.setFont(theme.ui_font(14, QFont.Weight.Medium))
        fm = p.fontMetrics()
        p.drawText(QRectF(text_l, r.top() + 8, text_w, 22), int(align | Qt.AlignmentFlag.AlignVCenter),
                   fm.elidedText(self.title, Qt.TextElideMode.ElideRight, int(text_w)))
        p.setPen(QColor(theme.MUTED))
        p.setFont(theme.ui_font(12))
        fm = p.fontMetrics()
        p.drawText(QRectF(text_l, r.top() + 29, text_w, 18), int(align | Qt.AlignmentFlag.AlignVCenter),
                   fm.elidedText(self.summary, Qt.TextElideMode.ElideRight, int(text_w)))


class GuideSheet(QWidget):
    done = Signal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.topics: list[Topic] = []
        self.index = -1  # -1: the list of topics
        self.page: QWidget | None = None
        self.fig_col: QWidget | None = None
        self.steps_col: QWidget | None = None
        self.figures: list[art._Figure] = []
        self.rows: list[TopicRow] = []
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addSpacing(TOP)  # top-aligned: the title stays where it is from one topic to the next
        self.col_w = QWidget()
        self.col_w.setMaximumWidth(COLUMN_MAX)
        self.col = QVBoxLayout(self.col_w)
        self.col.setContentsMargins(24, 0, 24, 0)
        self.col.setSpacing(0)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.col_w, 100)
        row.addStretch(1)
        outer.addLayout(row)
        outer.addStretch(1)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.hide()

    # ------------------------------------------------------------------------------------------ show / hide
    def open_at(self, rect: QRect, topic: str | None = None) -> None:
        """Open on the list of topics, or straight on one (by key)."""
        self.topics = topics()
        keys = [t.key for t in self.topics]
        self.setGeometry(rect)
        self._go(keys.index(topic) if topic in keys else -1, animate=False)
        self.show()
        self.raise_()
        fade_in(self, theme.DURATION_SLOW)
        self._reveal_marks()
        self.setFocus(Qt.FocusReason.OtherFocusReason)

    def close_sheet(self) -> None:
        if not self.isEnabled():
            return
        parent = self.parentWidget()
        if parent is not None:  # hand focus back quietly, never as a keyboard ring on the nav
            parent.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
            parent.setFocus(Qt.FocusReason.OtherFocusReason)
        self.setEnabled(False)
        fade_out(self, theme.DURATION, then=self._closed)

    def _closed(self) -> None:
        self.setEnabled(True)
        self.done.emit()

    # ------------------------------------------------------------------------------------------ navigation
    def current(self) -> Topic | None:
        return self.topics[self.index] if 0 <= self.index < len(self.topics) else None

    def next(self) -> None:
        if self.index + 1 < len(self.topics):
            self._go(self.index + 1)
        else:
            self.close_sheet()

    def back(self) -> None:
        if self.index >= 0:
            self._go(self.index - 1)  # from the first topic: the list

    def open_help(self) -> None:
        """The guide keeps to the essentials: for the details it leaves and opens Help."""
        win = self.window()
        self.close_sheet()
        from ..main_window import PAGES

        win.nav.select(PAGES.index("Help"))

    def show_list(self) -> None:
        self._go(-1)

    def goto(self, key: str) -> None:
        self._go([t.key for t in self.topics].index(key))

    def _go(self, index: int, animate: bool = True) -> None:
        self.index = index
        self._clear()
        self.page = self._list_page() if index < 0 else self._topic_page(self.topics[index])
        self.col.addWidget(self.page)
        self.page.show()
        self._fit()
        if animate and self.isVisible():
            fade_in(self.page, theme.DURATION_FAST)
            self._reveal_marks()
        if self.isVisible():
            self.setFocus(Qt.FocusReason.OtherFocusReason)

    def _clear(self) -> None:
        if self.page is not None:
            self.col.removeWidget(self.page)
            self.page.hide()
            self.page.deleteLater()
        self.page = None
        self.figures, self.rows = [], []
        self.fig_col = self.steps_col = None

    def _reveal_marks(self) -> None:
        for f in self.figures:
            f.start_reveal()

    # ------------------------------------------------------------------------------------------ the list
    def _list_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.title = label(title_text(), "instruction", Qt.AlignmentFlag.AlignLeft)
        lay.addWidget(self.title)
        lay.addSpacing(6)
        lay.addWidget(label(tr("Pick a topic, or start at the beginning."), "muted", Qt.AlignmentFlag.AlignLeft))
        lay.addSpacing(22)
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(2)
        half = (len(self.topics) + 1) // 2  # read down the first column, then the second
        for i, t in enumerate(self.topics):
            r = TopicRow(i + 1, t.title, t.summary)
            r.clicked.connect(lambda i=i: self._go(i))
            self.rows.append(r)
            grid.addWidget(r, i % half, i // half)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        lay.addLayout(grid)
        lay.addSpacing(22)
        foot = QHBoxLayout()
        foot.addStretch(1)
        self.done_btn = Pill(tr("Done"))
        self.done_btn.setObjectName("secondary")
        self.done_btn.clicked.connect(self.close_sheet)
        self.start_btn = Pill(tr("Start"))
        self.start_btn.clicked.connect(lambda: self._go(0))
        foot.addWidget(self.done_btn)
        foot.addSpacing(8)
        foot.addWidget(self.start_btn)
        lay.addLayout(foot)
        return page

    # ------------------------------------------------------------------------------------------ one topic
    def _topic_page(self, t: Topic) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        eyebrow = QLabel(tr("{n} of {total}", n=self.index + 1, total=len(self.topics)).upper())
        eyebrow.setObjectName("eyebrow")
        eyebrow.setAlignment(Qt.AlignmentFlag.AlignLeft)
        lay.addWidget(eyebrow)
        lay.addSpacing(4)
        self.title = label(t.title, "instruction", Qt.AlignmentFlag.AlignLeft)
        lay.addWidget(self.title)
        lay.addSpacing(4)
        self.lead = label(t.lead, "muted", Qt.AlignmentFlag.AlignLeft)
        lay.addWidget(self.lead)
        lay.addSpacing(18)

        body = QHBoxLayout()
        body.setSpacing(GAP)
        self.fig_col = QWidget()
        fl = QVBoxLayout(self.fig_col)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.setSpacing(14)
        for key in t.shots:
            fig = art.ControllerArt() if key == "controller" else art.ShotView(key)
            self.figures.append(fig)
            fl.addWidget(fig)
        fl.addStretch(1)
        body.addWidget(self.fig_col, 0, Qt.AlignmentFlag.AlignTop)

        self.steps_col = QWidget()
        sl = QVBoxLayout(self.steps_col)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(16)
        self.step_rows = [StepRow(n, text) for n, text in t.steps]
        for s in self.step_rows:
            sl.addWidget(s)
        self.note = None
        if t.note:
            self.note = label(t.note, "faint", Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
            self.note.setWordWrap(True)
            sl.addSpacing(2)
            sl.addWidget(self.note)
        sl.addStretch(1)
        body.addWidget(self.steps_col, 1, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(body)
        lay.addSpacing(22)

        foot = QHBoxLayout()
        foot.setSpacing(8)
        self.topics_btn = Pill(tr("Topics"))
        self.topics_btn.setObjectName("ghost")
        self.topics_btn.clicked.connect(self.show_list)
        foot.addWidget(self.topics_btn)
        self.help_btn = Pill(tr("More in Help"))  # the details live in Help ▸ Questions
        self.help_btn.setObjectName("ghost")
        self.help_btn.clicked.connect(self.open_help)
        foot.addWidget(self.help_btn)
        foot.addStretch(1)
        self.dots = StepDots(len(self.topics))
        self.dots.set(self.index)
        foot.addWidget(self.dots)
        foot.addStretch(1)
        self.back_btn = Pill(tr("Back"))
        self.back_btn.setObjectName("secondary")
        self.back_btn.clicked.connect(self.back)
        last = self.index + 1 >= len(self.topics)
        self.next_btn = Pill(tr("Done") if last else tr("Next"))
        self.next_btn.clicked.connect(self.next)
        foot.addWidget(self.back_btn)
        foot.addWidget(self.next_btn)
        lay.addLayout(foot)
        return page

    # ------------------------------------------------------------------------------------------ sizing
    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self._fit()

    def _fit(self) -> None:
        """The pictures take what is left beside the steps, and no more height than the sheet has (they keep their
        proportions): a short window gets smaller pictures, never a scrolling guide."""
        if self.fig_col is None or self.steps_col is None:
            return
        avail_w = min(self.width(), COLUMN_MAX) - 48
        avail_h = self.height() - TOP - 24 - 150  # the title block, the footer and some air
        ratios = [f.ratio for f in self.figures]
        h_ratio = sum(ratios) + 0.075 * max(0, len(ratios) - 1)  # (the 14 px between figures, in widths)
        w = min(avail_w - STEPS_W - GAP, avail_h / h_ratio if h_ratio else 600)
        w = int(max(300, min(w, 700)))
        self.fig_col.setFixedWidth(w)
        self.steps_col.setMinimumWidth(min(STEPS_W, max(240, avail_w - w - GAP)))

    # ------------------------------------------------------------------------------------------ keys, paint
    def keyPressEvent(self, e) -> None:  # noqa: N802
        key = e.key()
        rtl = self.isRightToLeft()
        if key == Qt.Key.Key_Escape:
            self.close_sheet()
        elif key in (Qt.Key.Key_Right, Qt.Key.Key_Left):
            forward = (key == Qt.Key.Key_Right) != rtl
            if forward:
                self.next() if self.index >= 0 else self._go(0)
            else:
                self.back()
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.index >= 0 and not isinstance(
                self.focusWidget(), (Pill, TopicRow)):
            self.next()
        else:
            super().keyPressEvent(e)

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        bg = QColor(theme.BG)
        bg.setAlphaF(1.0)  # opaque
        p.fillRect(self.rect(), bg)
