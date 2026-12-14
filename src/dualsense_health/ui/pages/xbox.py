"""PS to Xbox (Windows only, owner 2026-12-14): the Xbox translator as a feature of its own, out of Settings.

Built like Settings (same headings, rows, gaps and centring) so it reads as part of the same app:
    left    TRANSLATOR      the switch and its live line
            OPTIONAL        hiding the DualSense from games (HidHide): an extra the person installs themselves and
                            then confirms; until it's installed the row says so and offers the maker's page
            GOOD TO KNOW    Steam, Epic / EA / other launchers, anti-cheat, two controllers, privacy
    right   WHAT GAMES SEE  the Xbox controller lit from the very report the translator sends (xusb.from_state),
                            with a count of the 19 inputs tried
            WILL MY GAME NEED IT?   the games check

The notice still comes first: switching on the first time opens it (MainWindow.ask_translator). Nothing here installs
anything; the download button only opens the maker's page.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from ...i18n import tr
from ...translator import notice, xusb
from ..design import Pill, ask
from ..translator_sheet import PS_HINT
from ..widgets.xbox_pad import INPUTS, XboxPadView
from .games_check import GamesCheck
from .settings_page import PlainRow, SettingRow, Switch, _gap, _heading, _margin, line_html

XBOX_TITLE = tr("Xbox translator")
XBOX_SUB = tr("Lets games that only understand Xbox controllers use your DualSense. Only while this app is open.")
HIDE_TITLE = tr("Hide the DualSense from games")
HIDE_SUB = tr("Only for the few games that show two controllers. Needs HidHide, a free tool you install yourself. "
              "No adaptive triggers while it's on.")
HIDE_MISSING = tr("HidHide isn't installed. You only need it if a game shows two controllers.")
HIDE_GET = tr("Get HidHide")
HIDE_ASK_TITLE = tr("Hide the DualSense from games?")
HIDE_ASK = tr("While the translator is on, games will see only the Xbox controller. Adaptive triggers stay off until "
              "you switch this off again. DualHealth keeps seeing the DualSense.")
HIDE_ASK_YES = tr("Hide it")
FACTS = (
    (tr("Games from Steam don't need it"),
     tr("Steam Input already does this. With both on, a Steam game sees two Xbox controllers.")),
    (tr("Epic, EA and other launchers"),
     tr("They have nothing like Steam Input. If one of their games only understands Xbox controllers, this is the "
        "fix.")),
    notice.POINTS[1],  # anti-cheat
    (tr("If a game shows two controllers"),
     tr("Most games see only the Xbox one. If one shows both, install HidHide, then turn on \"Hide the DualSense from "
        "games\" above.")),
    notice.POINTS[3],  # stays on this computer
)
PAD_HINT_OFF = tr("A preview: once the translator is on, games see exactly this.")
PAD_HINT_ON = tr("Live: exactly what games see right now.")
MAPPING = tr("Cross is A, Circle is B, Square is X, Triangle is Y. L1 / R1 are LB / RB, L2 / R2 are LT / RT. "
             "Create or a touchpad click is Back, Options is Start, PS is Guide.")
NO_CONTROLLER = tr("Connect the DualSense to try the Xbox buttons.")


def count_text(done: int, total: int = len(INPUTS)) -> str:
    if done >= total:
        return tr("All {total} Xbox inputs work.", total=total)
    if done == 0:
        return tr("Try every input: 0 of {total} so far.", total=total)
    return tr("{done} of {total} Xbox inputs work.", done=done, total=total)


class XboxPage(QWidget):
    def __init__(self, hub) -> None:
        super().__init__()
        self.hub = hub
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addStretch(1)
        self.wrap = wrap = QWidget()
        wrap.setFixedWidth(900)  # follows the window in resizeEvent, as Settings
        outer.addWidget(wrap, 0, Qt.AlignmentFlag.AlignVCenter)
        outer.addStretch(1)
        cols = QHBoxLayout(wrap)
        cols.setContentsMargins(0, _margin(), 0, _margin())
        cols.setSpacing(64)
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

        self.hide = Switch(False)
        self.hide_row = SettingRow(HIDE_TITLE, HIDE_SUB, self.hide)
        self.hide_sub = self.hide_row.sub
        self.hide.toggled.connect(self._on_hide)
        self.get_row = PlainRow("HidHide", HIDE_MISSING)
        self.get_hidhide = Pill(HIDE_GET)
        self.get_hidhide.setObjectName("secondary")
        url = {k: u for k, _n, _w, u in notice.NEEDS}["hidhide"]
        self.get_hidhide.setToolTip(tr("Opens the maker's page in your browser. DualHealth installs nothing."))
        self.get_hidhide.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(url)))
        self.get_row.top.addWidget(self.get_hidhide, 0, Qt.AlignmentFlag.AlignVCenter)
        self.get_row.beside = 120 + 16

        left.addWidget(_heading(tr("Translator")))
        left.addWidget(self.xbox_row)
        left.addSpacing(_gap())
        left.addWidget(_heading(tr("Optional")))
        left.addWidget(self.hide_row)
        left.addWidget(self.get_row)
        left.addSpacing(_gap())
        left.addWidget(_heading(tr("Good to know")))
        self.facts = [PlainRow(title, text) for title, text in FACTS]
        for row in self.facts:
            left.addWidget(row)
        left.addStretch(1)

        # --- right: the Xbox controller as games see it, then the games check
        right.addWidget(_heading(tr("What games see")))
        right.addSpacing(8)
        self.pad = XboxPadView()
        self.pad.setMinimumHeight(250)
        self.pad.setToolTip(MAPPING)
        right.addWidget(self.pad)
        right.addSpacing(18)  # air between the drawing and the words under it
        self.count_row = PlainRow(count_text(0), PAD_HINT_OFF)
        self.count = self.count_row.text.itemAt(0).widget()  # the row's title: the count
        self.pad_hint = self.count_row.sub
        self.again = Pill(tr("Start again"))
        self.again.setObjectName("secondary")
        self.again.clicked.connect(self.reset)
        self.count_row.top.addWidget(self.again, 0, Qt.AlignmentFlag.AlignVCenter)
        self.count_row.beside = 120 + 16
        right.addWidget(self.count_row)
        right.addSpacing(_gap())
        right.addWidget(_heading(tr("Will my game need it?")))
        self.games = GamesCheck(hub)
        right.addWidget(self.games)
        right.addStretch(1)

        self.rows = [self.xbox_row, self.hide_row, self.get_row, *self.facts, self.count_row]
        self._hooked = False
        if hasattr(hub, "state"):
            hub.state.connect(self.on_state)
        for sig in ("connected", "disconnected"):
            if hasattr(hub, sig):
                getattr(hub, sig).connect(lambda *_: self.reset())

    # ------------------------------------------------------------------------------------------ the pad
    def on_state(self, s) -> None:
        if not self.isVisible():
            return  # a page nobody sees does no work (the translator itself runs on the reader thread regardless)
        if self.pad.set_report(xusb.from_state(s)):
            self._show_count()

    def reset(self) -> None:
        self.pad.reset()
        self._show_count()

    def _show_count(self) -> None:
        connected = getattr(self.hub, "ds", None) is not None
        self.count.setText(count_text(len(self.pad.tested)) if connected else NO_CONTROLLER)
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
        running = trans.engine.running
        if self.xbox.on != running:
            self.xbox.set_on(running)
        state, words = trans.status()
        line = words if running or state in ("no_driver", "error") else ""
        tone = "bad" if state == "error" else "watch" if state == "no_driver" else ""
        self.xbox_sub.setAccessibleDescription(line or XBOX_SUB)
        self.xbox_sub.set_html(line_html(line or XBOX_SUB, tone if line else ""))

        hstate, hwords = trans.hide_status()
        installed = hstate != "not_installed"
        self.hide.setEnabled(installed)
        self.hide_row.setEnabled(installed)
        self.get_row.setVisible(not installed)
        want = notice.hide_wanted() and installed
        if self.hide.on != want:
            self.hide.set_on(want)
        if installed and running and want and hstate in ("hidden", "replug", "error"):
            kind = ("todo" if hstate == "replug" else
                    "watch" if hstate == "error" and hwords == notice.HIDE_BLOCKED_US else
                    "bad" if hstate == "error" else "")
            html = line_html("", "", hwords, "todo", tr("To do:")) if kind == "todo" else line_html(hwords, kind)
            self.hide_sub.setAccessibleDescription(hwords)
        else:
            html = line_html(HIDE_SUB, "")
            self.hide_sub.setAccessibleDescription(HIDE_SUB)
        self.hide_sub.set_html(html)
        self.pad_hint.set_html(line_html(PAD_HINT_ON if running else PAD_HINT_OFF, ""))
        self._fit()

    # ------------------------------------------------------------------------------------------ Qt
    def _fit(self) -> None:
        col = (self.wrap.width() - 64) // 2
        for row in self.rows:
            row.fit(col)

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self.wrap.setFixedWidth(max(560, min(1040, self.width() - 80)))
        self._fit()

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        trans = self._translator()
        if trans is not None and not self._hooked:
            trans.changed.connect(self.refresh)  # the window wasn't there yet when the page was built
            self._hooked = True
        self.refresh()
        self._show_count()

    def changeEvent(self, e) -> None:  # noqa: N802
        super().changeEvent(e)
        if e.type() in (QEvent.Type.StyleChange, QEvent.Type.PaletteChange, QEvent.Type.ApplicationPaletteChange):
            QTimer.singleShot(0, self.refresh)  # the lines' colours follow a light/dark switch


__all__ = ["XboxPage", "count_text"]
