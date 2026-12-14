"""Compatibility (Windows only, owner 2026-12-14): the controller translator as a feature of its own, out of Settings.
The page was called "PS to Xbox" until the PS4 mode (§98) made that name too small.

Built like Settings (same headings, rows, gaps and centring) so it reads as part of the same app. Two columns that fit
1280 × 820 without scrolling, in both modes (the scroll bar appearing in one mode only is what shifted the page 2–4 px
sideways when the person switched):
    left    TRANSLATOR      the switch and its live line, then what games see: Xbox or PS4 (§98)
            OPTIONAL        hiding the DualSense from games (HidHide): an extra the person installs themselves and
                            then confirms; until it's installed the row says so, offers the maker's page, and says
                            DualHealth finds it by itself once it is there (looked for again whenever the window is
                            brought back to the front)
            WILL MY GAME NEED IT?   the games check
    right   WHAT GAMES SEE  the Xbox or the PS4 controller lit from the very report the translator sends
                            (xusb.from_state / ds4.from_state), with a count of the inputs tried
            GOOD TO KNOW    Steam, Epic / EA / other launchers, anti-cheat

The notice still comes first: switching on the first time opens it (MainWindow.ask_translator). Nothing here installs
anything; the download button only opens the maker's page.
"""

from __future__ import annotations

import re

from PySide6.QtCore import QEvent, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QAbstractScrollArea,
    QApplication,
    QHBoxLayout,
    QSizePolicy,
    QSpacerItem,
    QStackedLayout,
    QVBoxLayout,
    QWidget,
)

from ...i18n import tr
from ...translator import ds4, notice, xusb
from ..design import Pill, ask
from ..translator_sheet import PS_HINT
from ..widgets import ps4_pad
from ..widgets.ps4_pad import Ps4PadView
from ..widgets.xbox_pad import INPUTS, XboxPadView
from .games_check import GamesCheck
from .settings_page import PlainRow, SettingRow, Switch, WrapLabel, _gap, _heading, _margin, _sub, line_html

XBOX_TITLE = tr("Xbox translator")
XBOX_SUB = tr("Lets games that only understand Xbox controllers use your DualSense. Keeps working after you close the "
              "window, until you turn it off.")
PS4_TITLE = tr("PS4 translator")
PS4_SUB = tr("Lets games that know the PS4 controller, but not the DualSense, use your DualSense. Keeps working after "
             "you close the window, until you turn it off.")
KIND_TITLE = tr("Games see")
KIND_SUB = {notice.XBOX: tr("An Xbox controller. For games made for Xbox controllers."),
            notice.PLAYSTATION: tr("A PS4 controller: the same buttons, touchpad, motion and light bar. Adaptive "
                                   "triggers stay off.")}
KIND_LABELS = ((notice.XBOX, "Xbox"), (notice.PLAYSTATION, "PS4"))
HIDE_TITLE = tr("Hide the DualSense from games")
HIDE_SUB = tr("Only for the few games that show two controllers. Needs HidHide, a free tool you install yourself. "
              "No adaptive triggers while it's on.")
HIDE_MISSING = tr("If a game shows two controllers, install HidHide, then turn on the switch above.")
HIDE_JOINS = tr("Once HidHide is installed, DualHealth finds it by itself. The first time, you may need to replug the "
                "controller or restart.")
HIDE_GET = tr("Get HidHide")
HIDE_ASK_TITLE = tr("Hide the DualSense from games?")
HIDE_ASK = tr("While the translator is on, games will see only the Xbox controller. Adaptive triggers stay off until "
              "you switch this off again. DualHealth keeps seeing the DualSense.")
HIDE_ASK_YES = tr("Hide it")
FACTS = (  # each starts with its lead-in in bold, so the three read as one short block instead of three rows
    tr("<b>Games from Steam don't need it.</b> Steam Input already does this. With both on, a Steam game sees two "
       "Xbox controllers."),
    tr("<b>Epic, the EA app and other launchers.</b> They have nothing like Steam Input, so a game that only "
       "understands Xbox controllers may need this. Not yet tried with a real game."),
    tr("<b>Anti-cheat: your own choice.</b> Not fully tested. Online games with strict anti-cheat may block a "
       "virtual controller or flag your account. Using it with them is up to you."),
)
PAD_HINT_OFF = tr("A preview: once the translator is on, games see exactly this.")
PAD_HINT_ON = tr("Live: exactly what games see right now.")
MAPPING = tr("Cross is A, Circle is B, Square is X, Triangle is Y. L1 / R1 are LB / RB, L2 / R2 are LT / RT. "
             "Create or a touchpad click is Back, Options is Start, PS is Guide.")
MAPPING_PS4 = tr("Your own buttons, as they are. Create is Share. A finger on the touchpad shows where it is, and a "
                 "click lights the whole pad.")
NO_CONTROLLER = tr("Connect the DualSense to try the Xbox buttons.")
NO_CONTROLLER_PS4 = tr("Connect the DualSense to try the PS4 buttons.")
WRAP_MAX = 1120  # wider than Settings (1040): this page has more to say, and wider columns wrap fewer lines
GAP = 56  # between the two columns
PAD_H = 240  # px: the drawing's height; both pads share it
PAD_AIR = 26  # px between the drawing and the words under it (the test pages' gap)
# Snug: the same page with a lower drawing and shorter gaps, used only when the roomy one would scroll (a language
# whose text runs long, such as Japanese, on a short window). Chosen by the room the window gives, never by language.
PAD_H_SNUG = 196
PAD_AIR_SNUG = 14
GAP_SNUG = 8
MARGIN_SNUG = 3


def facts_html() -> str:
    """The facts as one block: a bold lead-in in the text colour, then the sentence in the explanation grey."""
    from .. import theme

    paras = []
    for fact in FACTS:
        body = fact.replace("<b>", f'<b style="color:{theme.TEXT};">')
        paras.append(f'<p style="font-size:12px; line-height:108%; margin:0 0 9px 0;">{body}</p>')
    return "".join(paras)


def count_text(done: int, total: int | None = None, kind: str = notice.XBOX) -> str:
    ps4 = kind == notice.PLAYSTATION
    total = total if total is not None else len(ps4_pad.INPUTS if ps4 else INPUTS)
    if done >= total:
        return tr("All {total} PS4 inputs work.", total=total) if ps4 else tr("All {total} Xbox inputs work.",
                                                                              total=total)
    if done == 0:
        return tr("Try every input: 0 of {total} so far.", total=total)
    return (tr("{done} of {total} PS4 inputs work.", done=done, total=total) if ps4 else
            tr("{done} of {total} Xbox inputs work.", done=done, total=total))


class XboxPage(QWidget):
    def __init__(self, hub) -> None:
        super().__init__()
        self.hub = hub
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addStretch(1)
        self.wrap = wrap = QWidget()
        wrap.setFixedWidth(WRAP_MAX)  # follows the window in resizeEvent, as Settings
        outer.addWidget(wrap, 0, Qt.AlignmentFlag.AlignVCenter)
        outer.addStretch(1)
        cols = QHBoxLayout(wrap)
        self.cols = cols
        self.spacers: list[tuple[QSpacerItem, int, int, QVBoxLayout]] = []  # (spacer, roomy, snug, its column)
        self.snug = False
        cols.setContentsMargins(0, _margin(), 0, _margin())
        cols.setSpacing(GAP)
        left, right = QVBoxLayout(), QVBoxLayout()
        for c in (left, right):
            c.setSpacing(0)
            cols.addLayout(c, 1)

        # --- left: translator, the optional extra, the facts
        self.xbox = Switch(False)
        self.xbox_row = SettingRow(XBOX_TITLE, XBOX_SUB, self.xbox)
        self.xbox_sub = self.xbox_row.sub
        self.xbox_row.setToolTip(PS_HINT)
        self.xbox.setToolTip(PS_HINT)
        self.xbox.toggled.connect(self._on_xbox)
        self.kind_row = PlainRow(KIND_TITLE, KIND_SUB[notice.XBOX])
        self.kind_sub = self.kind_row.sub
        self.kind_pills: dict[str, Pill] = {}
        for key, label in KIND_LABELS:
            pill = Pill(label)
            pill.clicked.connect(lambda _=False, k=key: self._on_kind(k))
            self.kind_pills[key] = pill
            self.kind_row.top.addWidget(pill, 0, Qt.AlignmentFlag.AlignVCenter)
        self.kind_row.beside = 2 * (72 + 8) + 16

        self.hide = Switch(False)
        self.hide_row = SettingRow(HIDE_TITLE, HIDE_SUB, self.hide)
        self.hide_sub = self.hide_row.sub
        self.hide.toggled.connect(self._on_hide)
        self.get_row = PlainRow("HidHide", HIDE_MISSING)
        self.get_row.sub.set_html(line_html(HIDE_MISSING, "", HIDE_JOINS))
        self.get_hidhide = Pill(HIDE_GET)
        self.get_hidhide.setObjectName("secondary")
        url = {k: u for k, _n, _w, u in notice.NEEDS}["hidhide"]
        self.get_hidhide.setToolTip(tr("Opens the maker's page in your browser. DualHealth installs nothing."))
        self.get_hidhide.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(url)))
        self.get_row.top.addWidget(self.get_hidhide, 0, Qt.AlignmentFlag.AlignVCenter)
        self.get_row.beside = 120 + 16

        left.addWidget(_heading(tr("Translator")))
        left.addWidget(self.xbox_row)
        left.addWidget(self.kind_row)
        self._space(left, _gap(), GAP_SNUG)
        left.addWidget(_heading(tr("Optional")))
        left.addWidget(self.hide_row)
        left.addWidget(self.get_row)
        self._space(left, _gap(), GAP_SNUG)
        left.addWidget(_heading(tr("Will my game need it?")))
        self.games = GamesCheck(hub)
        left.addWidget(self.games)
        left.addStretch(1)

        # --- right: the controller as games see it (Xbox or PS4, one slot of the same size), then the facts
        right.addWidget(_heading(tr("What games see")))
        right.addSpacing(8)
        self.pad = XboxPadView()
        self.pad.setToolTip(MAPPING)
        self.ps4_pad = Ps4PadView()
        self.ps4_pad.setToolTip(MAPPING_PS4)
        self.pads = QWidget()
        self.pad_stack = QStackedLayout(self.pads)  # one slot: both pads are the same size, so the page never moves
        self.pad_stack.setContentsMargins(0, 0, 0, 0)
        for pad in (self.pad, self.ps4_pad):
            pad.setMinimumHeight(PAD_H)
            self.pad_stack.addWidget(pad)
        right.addWidget(self.pads)
        self._space(right, PAD_AIR, PAD_AIR_SNUG)  # real air between the drawing and the words under it (test pages)
        self.count_row = PlainRow(count_text(0), PAD_HINT_OFF)
        self.count = self.count_row.text.itemAt(0).widget()  # the row's title: the count
        self.pad_hint = self.count_row.sub
        self.again = Pill(tr("Start again"))
        self.again.setObjectName("secondary")
        self.again.clicked.connect(self.reset)
        self.count_row.top.addWidget(self.again, 0, Qt.AlignmentFlag.AlignVCenter)
        self.count_row.beside = 120 + 16
        right.addWidget(self.count_row)
        self._space(right, _gap(), GAP_SNUG)
        right.addWidget(_heading(tr("Good to know")))
        self.facts = WrapLabel("")
        self.facts.setTextFormat(Qt.TextFormat.RichText)
        self.facts.setObjectName("faint")
        self.facts.setWordWrap(True)
        self.facts.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        right.addWidget(self.facts)
        right.addStretch(1)

        self.rows = [self.xbox_row, self.kind_row, self.hide_row, self.get_row, self.facts, self.count_row]
        self._hooked = False
        self._focus_hooked = False
        if hasattr(hub, "state"):
            hub.state.connect(self.on_state)
        for sig in ("connected", "disconnected"):
            if hasattr(hub, sig):
                getattr(hub, sig).connect(lambda *_: self.reset())

    # ------------------------------------------------------------------------------------------ the pad
    def _ps4(self) -> bool:
        return notice.kind() == notice.PLAYSTATION

    def on_state(self, s) -> None:
        if not self.isVisible():
            return  # a page nobody sees does no work (the translator itself runs on the reader thread regardless)
        if self._ps4():
            new = self.ps4_pad.set_report(ds4.from_state(s))  # the very 63 bytes a game gets
        else:
            new = self.pad.set_report(xusb.from_state(s))
        if new:
            self._show_count()

    def reset(self) -> None:
        self.pad.reset()
        self.ps4_pad.reset()
        self._show_count()

    def _show_count(self) -> None:
        connected = getattr(self.hub, "ds", None) is not None
        ps4 = self._ps4()
        pad = self.ps4_pad if ps4 else self.pad
        gone = NO_CONTROLLER_PS4 if ps4 else NO_CONTROLLER
        self.count.setText(count_text(len(pad.tested), kind=notice.kind()) if connected else gone)
        self._fit()

    # ------------------------------------------------------------------------------------------ the switches
    def _translator(self):
        return getattr(self.window(), "translator", None)

    def _on_xbox(self, on: bool) -> None:
        trans = self._translator()
        if trans is None:
            self.xbox.set_on(False)
            return
        if on and (not notice.accepted() or not notice.ready()):
            self.xbox.set_on(False)  # stays off until the notice is agreed to and the driver is there (its list)
            open_notice = getattr(self.window(), "ask_translator", None)
            if callable(open_notice):
                open_notice()
            return
        trans.set_enabled(on)
        self.refresh()

    def _on_kind(self, kind: str) -> None:
        trans = self._translator()
        if trans is None or notice.kind() == kind:
            self.refresh()
            return
        trans.set_kind(kind)
        self.reset()
        self.refresh()

    def _show_kind(self, kind: str) -> None:
        ps4 = kind == notice.PLAYSTATION
        for key, pill in self.kind_pills.items():
            name = "" if key == kind else "secondary"  # the chosen one is the filled pill
            if pill.objectName() != name:
                pill.setObjectName(name)
                pill.style().unpolish(pill)
                pill.style().polish(pill)
            pill.setAccessibleDescription(tr("Chosen") if key == kind else "")
        self.kind_sub.set_html(line_html(KIND_SUB[kind], ""))
        self.xbox_row.text.itemAt(0).widget().setText(PS4_TITLE if ps4 else XBOX_TITLE)
        self.xbox.setAccessibleName(PS4_TITLE if ps4 else XBOX_TITLE)
        hint = "" if ps4 else PS_HINT  # the Game Bar note is about the Xbox Guide button
        self.xbox.setToolTip(hint)
        self.xbox_row.setToolTip(hint)
        self.pad_stack.setCurrentWidget(self.ps4_pad if ps4 else self.pad)
        self._show_count()  # the count speaks of the pad that is showing

    def _confirm_hide(self) -> bool:
        return ask(self, HIDE_ASK_TITLE, HIDE_ASK, HIDE_ASK_YES)

    def _on_hide(self, on: bool) -> None:
        """Turning hiding on asks first (owner: the person accepts it before it's on); off never asks."""
        trans = self._translator()
        if trans is None:
            self.hide.set_on(False)
            return
        if on and not self._confirm_hide():
            self.hide.set_on(False)
            return
        trans.set_hide(on)
        self.refresh()

    def refresh(self) -> None:
        """Both rows from the translator's own words (translator/notice.py): what is on, what is missing, and
        whether the DualSense is hidden. A missing driver is calm amber, a fault red, a to-do plain text."""
        trans = self._translator()
        if trans is None:
            return
        running = trans.running if hasattr(trans, "running") else trans.engine.running
        kind = notice.kind()
        self._show_kind(kind)
        idle = PS4_SUB if kind == notice.PLAYSTATION else XBOX_SUB
        if self.xbox.on != running:
            self.xbox.set_on(running)
        state, words = trans.status()
        line = words if running or state in ("no_driver", "error") else ""
        tone = "bad" if state == "error" else "watch" if state == "no_driver" else ""
        self.xbox_sub.setAccessibleDescription(line or idle)
        self.xbox_sub.set_html(line_html(line or idle, tone if line else ""))

        hstate, hwords = trans.hide_status()
        installed = hstate != "not_installed"
        self.hide.setEnabled(installed)
        self.hide_row.setEnabled(installed)
        self.get_row.setVisible(not installed)
        want = notice.hide_wanted() and installed
        if self.hide.on != want:
            self.hide.set_on(want)
        if installed and running and want and hstate in ("hidden", "replug", "error"):
            htone = ("todo" if hstate == "replug" else
                     "watch" if hstate == "error" and hwords == notice.HIDE_BLOCKED_US else
                     "bad" if hstate == "error" else "")
            html = line_html("", "", hwords, "todo", tr("To do:")) if htone == "todo" else line_html(hwords, htone)
            self.hide_sub.setAccessibleDescription(hwords)
        else:
            html = line_html(HIDE_SUB, "")
            self.hide_sub.setAccessibleDescription(HIDE_SUB)
        self.hide_sub.set_html(html)
        self.pad_hint.set_html(line_html(PAD_HINT_ON if running else PAD_HINT_OFF, ""))
        self.facts.set_html(facts_html())
        self.facts.setAccessibleDescription(" ".join(re.sub(r"<[^>]+>", "", f) for f in FACTS))
        self._fit()

    # ------------------------------------------------------------------------------------------ Qt
    def _height(self, text: str, width: int) -> int:
        """How tall a row's explanation is for this text at this width (a scratch label in the same style)."""
        probe = getattr(self, "_probe", None)
        if probe is None:
            probe = self._probe = _sub("", "faint")
            probe.setParent(self)
            probe.hide()
        probe.set_html(line_html(text, ""))
        probe.fit(width)
        return probe.height()

    def _space(self, col: QVBoxLayout, roomy: int, snug: int) -> None:
        item = QSpacerItem(0, roomy, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        col.addItem(item)
        self.spacers.append((item, roomy, snug, col))

    def _set_snug(self, snug: bool) -> None:
        if snug == self.snug:
            return
        self.snug = snug
        for item, roomy, tight, _col in self.spacers:
            item.changeSize(0, tight if snug else roomy, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        m = MARGIN_SNUG if snug else _margin()
        self.cols.setContentsMargins(0, m, 0, m)
        for pad in (self.pad, self.ps4_pad):
            pad.setMinimumHeight(PAD_H_SNUG if snug else PAD_H)
        self.cols.invalidate()

    def _roomy_height(self) -> int:
        """How tall the page is with the roomy spacing, whichever spacing it has now (worked out, not tried: switching
        the spacing back and forth to measure leaves the scroll area with a stale height)."""
        for row in self.rows:
            row.updateGeometry()
            if row.layout() is not None:
                row.layout().invalidate()  # the sizes were just set: don't read the hints from before
        self.cols.invalidate()
        tallest = 0
        for col in (self.cols.itemAt(0).layout(), self.cols.itemAt(1).layout()):
            h = col.sizeHint().height()
            if self.snug:
                h += sum(roomy - tight for _i, roomy, tight, c in self.spacers if c is col)
                if col is self.cols.itemAt(1).layout():
                    h += PAD_H - PAD_H_SNUG
            tallest = max(tallest, h)
        return tallest + 2 * _margin()

    def _room(self) -> int:
        """The height the window gives the page: its scroll area's viewport (the page itself grows to what it needs).
        0 when the page is not in a scroll area (then it stays roomy: its own height says nothing about the room)."""
        parent = self.parentWidget()
        grand = parent.parentWidget() if parent is not None else None
        return parent.height() if isinstance(grand, QAbstractScrollArea) and grand.viewport() is parent else 0

    def _fit(self) -> None:
        col = (self.wrap.maximumWidth() - GAP) // 2  # the width just set: the widget follows later
        # The two modes hold the same room, so the page is as tall in one as in the other and the scroll bar never
        # appears in one only (that is what shifted the page sideways, 2–4 px, when the mode changed).
        self.kind_sub._min_h = max(self._height(t, col - self.kind_row.beside) for t in KIND_SUB.values())
        self.xbox_sub._min_h = max(self._height(t, col - self.xbox_row.beside) for t in (XBOX_SUB, PS4_SUB))
        for row in self.rows:
            row.fit(col)
        room = self._room()
        if room > 0:
            self._set_snug(self._roomy_height() > room)

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self.wrap.setFixedWidth(max(560, min(WRAP_MAX, self.width() - 80)))
        self._fit()

    def eventFilter(self, obj, e) -> bool:  # noqa: N802
        if e.type() == QEvent.Type.Resize and obj is self.parentWidget():
            QTimer.singleShot(0, self._fit)  # the room changed while the page kept its size: choose the spacing again
        return super().eventFilter(obj, e)

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        if self.parentWidget() is not None and not getattr(self, "_room_hooked", False):
            self.parentWidget().installEventFilter(self)
            self._room_hooked = True
        trans = self._translator()
        if trans is not None and not self._hooked:
            trans.changed.connect(self.refresh)  # the window wasn't there yet when the page was built
            self._hooked = True
        app = QApplication.instance()
        if app is not None and not self._focus_hooked:
            app.applicationStateChanged.connect(self._app_state)
            self._focus_hooked = True
        self.refresh()
        self._show_count()

    def _app_state(self, state) -> None:
        """The window came back to the front: look for HidHide again. A person installs it from the maker's page in
        the browser and comes back; the switch must be there by itself, without leaving the page and returning."""
        if state == Qt.ApplicationState.ApplicationActive and self.isVisible():
            self.refresh()

    def changeEvent(self, e) -> None:  # noqa: N802
        super().changeEvent(e)
        if e.type() in (QEvent.Type.StyleChange, QEvent.Type.PaletteChange, QEvent.Type.ApplicationPaletteChange):
            QTimer.singleShot(0, self.refresh)  # the lines' colours follow a light/dark switch
        elif e.type() == QEvent.Type.ActivationChange and self.isVisible() and self.window().isActiveWindow():
            QTimer.singleShot(0, self.refresh)  # the window itself was brought back (another app had the front)


__all__ = ["XboxPage", "count_text"]
