"""Known issues: the part of History that remembers what went wrong with ONE controller, and when.

Fed by health/issues.py (`known(store, cid)`): open issues first (needs attention, then worth a look), a quiet one
dimmed ("not seen since …"), and everything a test showed fixed in a collapsed "Fixed (n)" group. Each issue is one
unboxed row like History's findings: a dot, the title, ONE line of when it was first noticed and where, one calm line
on whether it is fixable here or needs a physical fix (issue_advice.py), the latest change only when something
changed after that first sighting, and a short timeline of those changes that opens on request. How loudly a level
reads ("Worth a look" amber, "Needs attention" red) is issue_advice.display_level. All the wording lives in `words()`
/ `ago()` so it can be tested without a window.
"""

from __future__ import annotations

import time
from datetime import datetime

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ... import i18n
from ...health import issues as issue_log
from ...i18n import mark, tr, trn
from .. import issue_advice, theme
from ..design import focus_ring, note_focus, script_width
from .common import VerdictDot

# the word next to each level's dot, so the colour is never the only signal (the same words as History's findings)
LEVEL_WORDS = {"good": mark("Fixed"), "watch": mark("Worth a look"),  # labels: sentence case
               "bad": mark("Needs attention")}
QUIET_OPACITY = 0.55


# ---------------------------------------------------------------------------------------------- the words
def day(ts: float, now: float | None = None) -> str:
    """'13 Dec', with the year once it is more than ten months back. No %-d: not on Windows."""
    old = (now or time.time()) - ts > 300 * 86400
    return i18n.fmt_datetime(ts, "d MMM yyyy" if old else "d MMM")


def ago(ts: float, now: float | None = None) -> str:
    """'today', 'yesterday', '3 days ago', '2 weeks ago'; a date once it is more than about two months back."""
    now = now or time.time()
    today = datetime.fromtimestamp(now).date()
    days = (today - datetime.fromtimestamp(ts).date()).days
    if days <= 0:
        return tr("today")
    if days == 1:
        return tr("yesterday")
    if days < 14:
        return trn("{n} day ago", "{n} days ago", days)
    if days < 60:
        return trn("{n} week ago", "{n} weeks ago", days // 7)
    return day(ts, now)


def _source_words(source: str) -> str:
    """Where a result came from, in words that go after "by" / "in" ("the bounce test"); shown through tr()."""
    words = issue_log.SOURCES.get(source, "")
    return tr(words) if words else ""


def _say(source: str, play: str, by: str, bare: str) -> str:
    """One finished sentence, whichever way the source reads: "… during play", "… by the bounce test", or none."""
    if not _source_words(source):
        return bare
    return play if source == "tracking" else by


def words(entry: dict) -> str:
    """One log entry in plain words: 'Noticed during play', 'Confirmed by the bounce test', 'Got worse in Checkup'."""
    what, src = entry.get("what", ""), entry.get("source", "")
    where = _source_words(src)
    sentence = {
        "noticed": _say(src, tr("Noticed during play"), tr("Noticed by {source}", source=where), tr("Noticed")),
        "confirmed": _say(src, tr("Confirmed during play"), tr("Confirmed by {source}", source=where),
                          tr("Confirmed")),
        "worse": _say(src, tr("Got worse during play"), tr("Got worse in {source}", source=where), tr("Got worse")),
        "better": _say(src, tr("Looked better during play"), tr("Looked better in {source}", source=where),
                       tr("Looked better")),
        "resolved": _say(src, tr("Fixed: a clean result during play"),
                         tr("Fixed: a clean result in {source}", source=where), tr("Fixed: a clean result")),
        "returned": _say(src, tr("Came back during play"), tr("Came back in {source}", source=where),
                         tr("Came back")),
    }.get(what, what.capitalize())
    return sentence.strip()


def first_noticed(issue: issue_log.Issue, now: float | None = None) -> str:
    src, when = issue.first_source(), day(issue.first_seen, now)
    return _say(src, tr("First noticed {day} during play", day=when),
                tr("First noticed {day} by {source}", day=when, source=_source_words(src)),
                tr("First noticed {day}", day=when))


def changes(issue: issue_log.Issue) -> list[dict]:
    """The log after the first sighting: what changed since it was first noticed (oldest first). The first entry IS
    the first sighting, which the header already says once ("First noticed 13 Dec during play")."""
    return list(issue.log[1:])


def latest(issue: issue_log.Issue, now: float | None = None) -> str:
    """'Confirmed by the bounce test · 2 days ago' from the newest change; empty while nothing changed since the first
    sighting (a newly noticed issue shows just the one "First noticed" line)."""
    ch = changes(issue)
    if not ch:
        return ""
    last = ch[-1]
    return tr("{what} · {when}", what=words(last), when=ago(last["ts"], now))


def timeline(issue: issue_log.Issue, now: float | None = None) -> list[tuple[str, str]]:
    """(date, words) per change after the first sighting, oldest first."""
    return [(day(e["ts"], now), words(e)) for e in changes(issue)]


def shown_level(issue: issue_log.Issue) -> str:
    """The level the row wears: good once fixed, else the proportionate display level (issue_advice)."""
    return "good" if not issue.active else issue_advice.for_issue(issue)


# ---------------------------------------------------------------------------------------------- small widgets
class _Level(QWidget):
    """The level word in the dot's colour. Painted, so a light/dark switch needs no rebuild."""

    def __init__(self, level: str) -> None:
        super().__init__()
        self.level = level
        self.text = tr(LEVEL_WORDS.get(level, level))
        self._font = theme.ui_font(11, QFont.Weight.Medium, 0.4)
        self.setFixedHeight(16)
        self.setFixedWidth(round(QFontMetrics(self._font).horizontalAdvance(self.text) * script_width(self.text)) + 4)

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setFont(self._font)
        p.setPen(QColor(theme.VERDICT_COLOURS.get(self.level, theme.MUTED)))
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.text)


class Caption(QWidget):
    """A small tracked-caps heading, drawn exactly like a chart's title (the global label stylesheet would override a
    QLabel's own font, so the page's headings are painted)."""

    def __init__(self, text: str) -> None:
        super().__init__()
        self._font = theme.label_font(10)
        self._text = text
        self.setFixedHeight(16)
        self.setFixedWidth(QFontMetrics(self._font).horizontalAdvance(text) + 6)

    def text(self) -> str:
        return self._text

    def font(self) -> QFont:  # noqa: D102 - the painted font, for tests
        return self._font

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setFont(self._font)
        p.setPen(QColor(theme.MUTED))
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self._text)


class Toggle(QWidget):
    """A quiet text link with a chevron ("Timeline", "Fixed (2)"), not a button. Keyboard: Enter or Space."""

    toggled = Signal(bool)

    def __init__(self, text: str, size: int = 12) -> None:
        super().__init__()
        self.text, self.open = text, False
        self._font = theme.ui_font(size, QFont.Weight.Medium if size >= 13 else QFont.Weight.Normal)
        self._hover = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAccessibleName(text)
        self.setFixedHeight(26)
        self.set_text(text)

    def set_text(self, text: str) -> None:
        self.text = text
        self.setAccessibleName(text)
        self.setFixedWidth(QFontMetrics(self._font).horizontalAdvance(text) + 8 + 18)
        self.update()

    def set_open(self, on: bool, emit: bool = False) -> None:
        if on == self.open:
            return
        self.open = on
        self.update()
        if emit:
            self.toggled.emit(on)

    def mousePressEvent(self, _e) -> None:  # noqa: N802
        self.set_open(not self.open, emit=True)

    def keyPressEvent(self, e) -> None:  # noqa: N802
        if e.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.set_open(not self.open, emit=True)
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

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        focus_ring(p, QRectF(self.rect()).adjusted(1, 1, -1, -1), 8, self)
        col = QColor(theme.TEXT if self._hover else theme.MUTED)
        p.setPen(col)
        p.setFont(self._font)
        p.drawText(QRectF(0, 0, self.width() - 18, self.height()),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.text)
        cx, cy = self.width() - 9, self.height() / 2
        d = -1 if self.open else 1
        p.setPen(QPen(col, 1.3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        path = QPainterPath()
        path.moveTo(cx - 3.5, cy - 1.5 * d)
        path.lineTo(cx, cy + 2 * d)
        path.lineTo(cx + 3.5, cy - 1.5 * d)
        p.drawPath(path)


class _Timeline(QWidget):
    """The log as dated lines, oldest first: '13 Dec   Noticed during play'."""

    DATE_W = 62

    def __init__(self, issue: issue_log.Issue, now: float | None) -> None:
        super().__init__()
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 2, 0, 4)
        col.setSpacing(3)
        self.lines: list[tuple[QLabel, QLabel]] = []
        self.detail: QLabel | None = None
        if issue.detail:
            self.detail = QLabel(i18n.tr_stored(issue.detail))
            self.detail.setObjectName("faint")
            self.detail.setWordWrap(True)
            col.addWidget(self.detail)
        for when, what in timeline(issue, now):
            row = QHBoxLayout()
            row.setSpacing(10)
            d = QLabel(when)
            d.setObjectName("faint")
            d.setFixedWidth(self.DATE_W)
            t = QLabel(i18n.tr_stored(what))
            t.setObjectName("faint")
            t.setWordWrap(True)
            row.addWidget(d, 0, Qt.AlignmentFlag.AlignTop)
            row.addWidget(t, 1)
            col.addLayout(row)
            self.lines.append((d, t))

    def fit(self, width: int) -> None:
        w = max(120, width)
        for lab in ([self.detail] if self.detail else []) + [t for _d, t in self.lines]:
            lab_w = w - (0 if lab is self.detail else self.DATE_W + 10)
            lab.setMinimumSize(0, 0)
            lab.setMaximumSize(16777215, 16777215)
            lab.setFixedWidth(lab_w)
            lab.setFixedHeight(lab.heightForWidth(lab_w))


class IssueRow(QWidget):
    """One issue: dot, title, level and when it began, the latest change, and the timeline on request."""

    def __init__(self, issue: issue_log.Issue, now: float | None = None, open_: bool = False) -> None:
        super().__init__()
        self.issue = issue
        self.quiet = issue.quiet(now)
        self.resolved = not issue.active
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 7, 0, 7)
        lay.setSpacing(10)
        self.shown = shown_level(issue)
        lay.addWidget(VerdictDot(self.shown, top=9), 0, Qt.AlignmentFlag.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(3)
        self.title = QLabel(i18n.tr_stored(issue.title))
        self.title.setWordWrap(True)
        self.title.setFont(theme.ui_font(14))
        if self.resolved:
            self.title.setObjectName("muted")  # fixed: present, not competing
        col.addWidget(self.title, 0, Qt.AlignmentFlag.AlignLeft)
        meta = QHBoxLayout()
        meta.setSpacing(8)
        self.level = _Level(self.shown)
        meta.addWidget(self.level)
        began = first_noticed(issue, now)
        # fixed: the level word already says it, so the date follows it ("Fixed  8 Dec · First noticed …")
        self.began = QLabel(tr("{day} · {began}", day=day(issue.resolved or issue.last_seen, now), began=began)
                            if self.resolved else began)
        self.began.setObjectName("faint")
        self.began.setWordWrap(True)  # a long "First noticed …" (Bengali) wraps under its level, not past the row
        meta.addWidget(self.began, 0, Qt.AlignmentFlag.AlignTop)
        meta.addStretch(1)
        col.addLayout(meta)
        self.advice_kind = issue_advice.advice(issue.key).kind
        self.advice = QLabel(tr(issue_advice.advice(issue.key).line))  # fixable here, or needs a physical fix
        self.advice.setObjectName("muted")
        self.advice.setFont(theme.ui_font(12))
        self.advice.setWordWrap(True)
        if self.resolved:  # fixed: nothing left to advise (hide only: a not-yet-placed widget would open a window)
            self.advice.hide()
        col.addWidget(self.advice, 0, Qt.AlignmentFlag.AlignLeft)
        self.latest = QLabel(latest(issue, now))
        self.latest.setObjectName("muted")
        self.latest.setFont(theme.ui_font(12))
        self.latest.setWordWrap(True)
        if not self.latest.text() or self.resolved:  # hide only: showing a not-yet-placed widget opens a window
            self.latest.hide()
        col.addWidget(self.latest, 0, Qt.AlignmentFlag.AlignLeft)
        self.quiet_note = QLabel(tr("Not seen since {day}", day=day(issue.last_seen, now)))
        self.quiet_note.setObjectName("faint")
        self.quiet_note.setWordWrap(True)
        if not self.quiet:
            self.quiet_note.hide()
        col.addWidget(self.quiet_note, 0, Qt.AlignmentFlag.AlignLeft)
        self.toggle = Toggle(tr("Timeline"))
        if not (changes(issue) or issue.detail):
            self.toggle.hide()
        col.addWidget(self.toggle, 0, Qt.AlignmentFlag.AlignLeft)
        self.timeline = _Timeline(issue, now)
        self.timeline.setVisible(False)
        col.addWidget(self.timeline)
        self.toggle.toggled.connect(self._show_timeline)
        lay.addLayout(col, 0)
        lay.addStretch(1)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self._labels = [self.title, self.advice, self.latest]
        if self.quiet:  # an old, unconfirmed worry: still there, but not as loud as a current one
            fx = QGraphicsOpacityEffect(self)
            fx.setOpacity(QUIET_OPACITY)
            self.setGraphicsEffect(fx)
        self.setAccessibleName(
            tr("{title}, {level}", title=self.title.text(), level=tr(LEVEL_WORDS.get(self.shown, self.shown)))
            if not self.resolved else tr("{title}, fixed", title=self.title.text()))
        if open_:
            self.toggle.set_open(True)
            self._show_timeline(True)

    def _show_timeline(self, on: bool) -> None:
        self.timeline.setVisible(on)
        self.toggle.set_text(tr("Hide timeline") if on else tr("Timeline"))
        self.toggle.set_open(on)

    def fit(self, width: int) -> None:
        """Give the wrapping text its real width (the same trick as History's findings: a wrapping QLabel in a column
        otherwise reports its narrowest wrap, and the page scrolls although everything fits)."""
        w = max(120, min(480, width - 24))  # 24 = the dot and its gap
        for lab in self._labels:
            if lab.isHidden():  # hidden for good (fixed: no advice; nothing changed: no latest line)
                continue
            lab.setMinimumSize(0, 0)
            lab.setMaximumSize(16777215, 16777215)
            lab.setFixedWidth(w)
            lab.setFixedHeight(lab.heightForWidth(w))
        # the dated line beside its level word: it wraps in what is left of the row (heights are fixed like the others)
        bw = max(80, w - self.level.sizeHint().width() - 8)
        self.began.setFixedWidth(bw)
        self.began.setFixedHeight(self.began.heightForWidth(bw))
        self.quiet_note.setFixedWidth(w)
        self.quiet_note.setFixedHeight(self.quiet_note.heightForWidth(w))
        self.timeline.fit(w)


# ---------------------------------------------------------------------------------------------- the section
class KnownIssues(QWidget):
    """'Known issues' for one controller. `set_issues(list)` shows them; nothing here reads the database."""

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[IssueRow] = []
        self._sig: object = None
        self._open_keys: set[str] = set()  # timelines the person opened: kept through a refresh
        self._fixed_open = False
        self._width = 480
        self._now: float | None = None
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(2)
        head = QHBoxLayout()
        head.setSpacing(10)
        self.heading = Caption(tr("Known issues").upper())  # the same small caps as the History headings, chart titles
        self.count = QLabel("")
        self.count.setObjectName("faint")
        head.addWidget(self.heading)
        head.addWidget(self.count)
        head.addStretch(1)
        col.addLayout(head)
        self.empty = QLabel(tr("Nothing has been noticed on this controller."))
        self.empty.setObjectName("muted")
        self.empty.setFont(theme.ui_font(13))
        self.empty.setContentsMargins(0, 6, 0, 6)
        col.addWidget(self.empty)
        self.open_box = QVBoxLayout()
        self.open_box.setSpacing(2)
        col.addLayout(self.open_box)
        self.fixed_toggle = Toggle(tr("Fixed"), 13)
        self.fixed_toggle.toggled.connect(self._show_fixed)
        col.addWidget(self.fixed_toggle, 0, Qt.AlignmentFlag.AlignLeft)
        self.fixed_box = QVBoxLayout()
        self.fixed_box.setSpacing(2)
        self.fixed_wrap = QWidget()
        self.fixed_wrap.setLayout(self.fixed_box)
        self.fixed_wrap.setVisible(False)
        col.addWidget(self.fixed_wrap)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.set_issues([])

    # ----------------------------------------------------------------------------------- content
    def set_issues(self, items: list[issue_log.Issue], now: float | None = None) -> None:
        sig = tuple((i.key, i.level, i.status, i.last_seen, len(i.log)) for i in items)
        if sig == self._sig:
            return
        self._sig, self._now = sig, now
        for r in self.rows:
            if r.toggle.open:  # the toggle's own state: the timeline widget is never "visible" while the page is hidden
                self._open_keys.add(r.issue.key)
            else:
                self._open_keys.discard(r.issue.key)
        self.rows = []
        for box in (self.open_box, self.fixed_box):
            while box.count():
                w = box.takeAt(0).widget()
                if w is not None:
                    w.deleteLater()
        open_ = sorted((i for i in items if i.active),  # the loudest first, by how loudly each one reads
                       key=lambda i: (-issue_log.RANK.get(shown_level(i), 0), -i.last_seen))
        fixed = [i for i in items if not i.active]
        for i in open_:
            self._add(self.open_box, i)
        for i in fixed:
            self._add(self.fixed_box, i)
        self.count.setText(tr("{n} open", n=len(open_)) if open_ else "")
        self.empty.setVisible(not open_)
        self.empty.setText(tr("Nothing has been noticed on this controller.") if not items
                           else tr("Nothing open right now. Everything noticed so far has been fixed."))
        self.fixed_toggle.setVisible(bool(fixed))
        self.fixed_toggle.set_text(tr("Fixed ({n})", n=len(fixed)))
        self.fixed_wrap.setVisible(bool(fixed) and self._fixed_open)
        self.fixed_toggle.set_open(bool(fixed) and self._fixed_open)
        self.fit(self._width)

    def _add(self, box: QVBoxLayout, issue: issue_log.Issue) -> None:
        row = IssueRow(issue, self._now, open_=issue.key in self._open_keys)
        self.rows.append(row)
        box.addWidget(row)

    def _show_fixed(self, on: bool) -> None:
        self._fixed_open = on
        self.fixed_wrap.setVisible(on)

    # ----------------------------------------------------------------------------------- shape
    def fit(self, width: int) -> None:
        self._width = width
        for r in self.rows:
            r.fit(width)

    def open_rows(self) -> list[IssueRow]:
        return [r for r in self.rows if not r.resolved]

    def fixed_rows(self) -> list[IssueRow]:
        return [r for r in self.rows if r.resolved]
