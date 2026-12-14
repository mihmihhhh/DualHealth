"""PS to Xbox (Windows only, owner 2026-12-14): the Xbox translator as a feature of its own, out of Settings.

Left: the translator switch and its live line, hiding the DualSense from games (HidHide, optional and rarely needed),
the plain facts from the notice, and the games check ("will my game need it?"). Right: the Xbox controller as games
see it, lit from the very report the translator sends (translator/xusb.from_state), so every Xbox input can be
tried: inputs that worked stay bright, and the count says how many are left.

The notice still comes first: switching on the first time opens it (MainWindow.ask_translator), as from Settings
before. Nothing here installs anything; the download button only opens the maker's page.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from ...translator import notice, xusb
from ..design import Pill
from ..translator_sheet import PS_HINT
from ..widgets.xbox_pad import INPUTS, XboxPadView
from .common import label
from .games_check import GamesCheck
from .settings_page import PlainRow, SettingRow, Switch, _heading, _sub, line_html

XBOX_SUB = "For games that only understand Xbox controllers. Only while this app is open."
HIDE_TITLE = "Hide the DualSense from games"
HIDE_SUB = ("Optional, rarely needed: only for games that show two controllers. Uses HidHide. No adaptive triggers "
            "while it's on.")
HIDE_GET = "HidHide download page"
PAD_HINT_OFF = "A preview: once the translator is on, games see exactly this."
PAD_HINT_ON = "Live: exactly what games see right now."
MAPPING = ("Cross is A, Circle is B, Square is X, Triangle is Y. L1 / R1 are LB / RB, L2 / R2 are LT / RT. "
           "Create or a touchpad click is Back, Options is Start, PS is Guide.")
NO_CONTROLLER = "Connect the DualSense to try the Xbox buttons."


def count_text(done: int, total: int = len(INPUTS)) -> str:
    if done >= total:
        return f"All {total} Xbox inputs work."
    if done == 0:
        return f"Try every button, both triggers and both sticks: 0 of {total} so far."
    return f"{done} of {total} Xbox inputs work. The dim ones are still to try."


class XboxPage(QWidget):
    def __init__(self, hub) -> None:
        super().__init__()
        self.hub = hub
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addStretch(1)
        self.wrap = wrap = QWidget()
        wrap.setFixedWidth(900)
        outer.addWidget(wrap, 0, Qt.AlignmentFlag.AlignTop)
        outer.addStretch(1)
        cols = QHBoxLayout(wrap)
        cols.setContentsMargins(0, 12, 0, 12)
        cols.setSpacing(64)
        left, right = QVBoxLayout(), QVBoxLayout()
        for c in (left, right):
            c.setSpacing(0)
            cols.addLayout(c, 1)

        # --- left: the switches, the facts, the games check
        self.xbox = Switch(False)
        self.xbox_row = SettingRow("Xbox translator", XBOX_SUB, self.xbox)
        self.xbox_sub = self.xbox_row.sub
        self.xbox_row.setToolTip(PS_HINT)
        self.xbox.setToolTip(PS_HINT)
        self.xbox.toggled.connect(self._on_xbox)

        self.hide = Switch(True)
        self.hide_row = SettingRow(HIDE_TITLE, HIDE_SUB, self.hide)
        self.hide_sub = self.hide_row.sub
        self.hide.toggled.connect(self._on_hide)
        self.get_hidhide = Pill(HIDE_GET)
        self.get_hidhide.setObjectName("secondary")
        url = dict((k, u) for k, _n, _w, u in notice.NEEDS)["hidhide"]
        self.get_hidhide.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(url)))  # the maker's page, nothing else
        holder = QWidget()
        hl = QHBoxLayout(holder)
        hl.setContentsMargins(0, 6, 0, 0)
        hl.addWidget(self.get_hidhide)
        hl.addStretch(1)
        self.get_holder = holder
        self.hide_row.add_below(holder)

        left.addWidget(_heading("Translator"))
        left.addWidget(self.xbox_row)
        left.addWidget(self.hide_row)
        left.addSpacing(20)
        left.addWidget(_heading("Good to know"))
        self.facts = []
        for title, text in notice.POINTS[1:]:  # the first point is about installing: the rows above cover it
            row = PlainRow(title, text)
            self.facts.append(row)
            left.addWidget(row)
        steam = PlainRow("Steam games don't need it", "Steam Input already turns the DualSense into what the game "
                                                      "expects. With both on, a Steam game sees two Xbox controllers.")
        self.facts.append(steam)
        left.addWidget(steam)
        left.addStretch(1)

        # --- right: the Xbox controller as games see it
        right.addWidget(_heading("What games see"))
        self.pad = XboxPadView()
        self.pad.setMinimumHeight(260)
        right.addWidget(self.pad)
        self.count = label(count_text(0), "", Qt.AlignmentFlag.AlignLeft)
        self.count.setWordWrap(True)
        right.addWidget(self.count)
        self.pad_hint = _sub(PAD_HINT_OFF)
        right.addWidget(self.pad_hint)
        self.mapping = _sub(MAPPING)
        right.addWidget(self.mapping)
        again = QHBoxLayout()
        again.setContentsMargins(0, 8, 0, 0)
        self.again = Pill("Start again")
        self.again.setObjectName("secondary")
        self.again.clicked.connect(self.reset)
        again.addWidget(self.again)
        again.addStretch(1)
        right.addLayout(again)
        right.addSpacing(14)
        right.addWidget(_heading("Will my game need it?"))
        self.games = GamesCheck(hub)
        right.addWidget(self.games)
        right.addStretch(1)

        self.rows = [self.xbox_row, self.hide_row, *self.facts]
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

    # ------------------------------------------------------------------------------------------ the switches
    def _translator(self):
        return getattr(self.window(), "translator", None)

    def _on_xbox(self, on: bool) -> None:
        tr = self._translator()
        if tr is None:
            self.xbox.set_on(False)
            return
        if on and (not notice.accepted() or not notice.ready()):
            self.xbox.set_on(False)  # stays off until the notice is agreed to and the driver is there (its list)
            ask = getattr(self.window(), "ask_translator", None)
            if callable(ask):
                ask()
            return
        tr.set_enabled(on)
        self.refresh()

    def _on_hide(self, on: bool) -> None:
        tr = self._translator()
        if tr is not None:
            tr.set_hide(on)
        self.refresh()

    def refresh(self) -> None:
        """Both rows from the translator's own words (translator/notice.py): what is on, what is missing, and
        whether the DualSense is hidden. A missing driver is calm amber, a fault red, a to-do plain text."""
        from ...monitor import settings

        tr = self._translator()
        if tr is None:
            return
        running = tr.engine.running
        if self.xbox.on != running:
            self.xbox.set_on(running)
        state, words = tr.status()
        line = words if running or state in ("no_driver", "error") else ""
        tone = "bad" if state == "error" else "watch" if state == "no_driver" else ""
        self.xbox_sub.setAccessibleDescription(line or XBOX_SUB)
        self.xbox_sub.set_html(line_html(line or XBOX_SUB, tone if line else ""))

        hstate, hwords = tr.hide_status()
        installed = hstate != "not_installed"
        self.hide.setEnabled(installed)
        self.get_holder.setVisible(not installed)
        want = bool(settings.load().get(notice.HIDE_SETTING, True))
        if self.hide.on != (want and installed):
            self.hide.set_on(want and installed)
        if not installed:
            hline, htone = notice.HIDE_NOT_INSTALLED, ""
        elif running and hstate in ("hidden", "replug", "error", "off"):
            htone = ("todo" if hstate == "replug" else
                     "watch" if hstate == "error" and hwords == notice.HIDE_BLOCKED_US else
                     "bad" if hstate == "error" else "")
            hline = hwords
        else:
            hline, htone = HIDE_SUB, ""
        self.hide_sub.setAccessibleDescription(hline)
        self.hide_sub.set_html(line_html(hline, htone, tail_lead="") if htone != "todo" else
                               line_html("", "", hline, "todo", "To do:"))
        self.pad_hint.set_html(line_html(PAD_HINT_ON if running else PAD_HINT_OFF, ""))
        self._fit()

    # ------------------------------------------------------------------------------------------ Qt
    def _fit(self) -> None:
        col = (self.wrap.width() - 64) // 2
        for row in self.rows:
            row.fit(col)
        for lab in (self.pad_hint, self.mapping):
            lab.setFixedWidth(max(200, col))

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self.wrap.setFixedWidth(max(560, min(1040, self.width() - 80)))
        self._fit()

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        tr = self._translator()
        if tr is not None and not self._hooked:
            tr.changed.connect(self.refresh)  # the window wasn't there yet when the page was built
            self._hooked = True
        self.refresh()
        self._show_count()

    def changeEvent(self, e) -> None:  # noqa: N802
        super().changeEvent(e)
        if e.type() in (QEvent.Type.StyleChange, QEvent.Type.PaletteChange, QEvent.Type.ApplicationPaletteChange):
            QTimer.singleShot(0, self.refresh)  # the lines' colours follow a light/dark switch


__all__ = ["XboxPage", "count_text"]
