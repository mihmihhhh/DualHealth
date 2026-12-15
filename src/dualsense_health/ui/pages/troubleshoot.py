"""Help: a short list of real problems. Open one, get one check and one fix (PROJECT_NOTES §26)."""

from __future__ import annotations

import math
import time
from collections.abc import Callable

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from ... import edition
from ...i18n import mark, tr
from ...protocol.constants import Transport
from ...protocol.input_report import ControllerState
from ...protocol.output_report import OutputState
from ...troubleshoot.battery import charging_verdict
from ...troubleshoot.connection import LiveInfo, diagnose, pairing_steps, reset_steps
from .. import theme
from ..design import Pill, ask, fade_in, fit_text, focus_ring, mix, note_focus
from ..hub import ControllerHub
from ..keys import key_text
from .common import hint, label, verdict_badge
from .faq import Faq, reveal_in_scroll
from .games_check import FLASH_MS, GamesCheck, StateRow, flash, help_prose, set_help_prose, stop_flash

CHARGE_TEST_S = 15
RESTART_WAIT_MS = 20000  # after this long without the controller coming back, say what to try
NEEDS_CONTROLLER = tr("Connect a controller to use this.")
ROW_H, ROW_GAP, COL_PAD = 64, 10, 18  # a row's height, the gap between rows, the column's top/bottom margin
GUIDE_H = 46  # the guide's entry above the list: one line, so the list still fits 1280 x 820 without scrolling


class Row(QWidget):
    """One problem: title + one quiet line; click to open."""

    clicked = Signal()

    def __init__(self, title: str, subtitle: str = "", height: int = ROW_H) -> None:
        super().__init__()
        self.title, self.subtitle, self.open = title, subtitle, False
        self._hover = 0.0
        self.setFixedHeight(height)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)  # every problem can be opened from the keyboard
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
        r = QRectF(self.rect()).adjusted(0, 4, 0, -4)
        p.setPen(Qt.PenStyle.NoPen)
        # clickable rows are outlined, like every other control (information is never boxed)
        fill = QColor(theme.HOVER_FILL)
        fill.setAlphaF(1.0 if (self._hover or self.open) else 0.0)
        p.setPen(QPen(mix(theme.OUTLINE, theme.OUTLINE_HOVER, self._hover), 1))
        p.setBrush(fill)
        p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), 16, 16)
        focus_ring(p, r, 16, self)
        p.setPen(QColor(theme.TEXT))
        room = r.width() - 80  # between the left inset and the chevron
        font, title = fit_text(theme.ui_font(14, QFont.Weight.Medium), self.title, room)  # never wider than the row
        p.setFont(font)
        if not self.subtitle:  # a one-line entry: the title in the middle
            p.drawText(QRectF(22, r.top(), room, r.height()), Qt.AlignmentFlag.AlignVCenter, title)
        else:
            p.drawText(QRectF(22, r.top() + 9, room, 22), Qt.AlignmentFlag.AlignVCenter, title)
            p.setPen(QColor(theme.MUTED))
            font, sub = fit_text(theme.ui_font(12), self.subtitle, room)
            p.setFont(font)
            p.drawText(QRectF(22, r.top() + 29, room, 18), Qt.AlignmentFlag.AlignVCenter, sub)
        # chevron
        p.setPen(QPen(QColor(theme.MUTED), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        cx, cy = r.right() - 26, r.center().y()
        if self.open:
            p.drawLine(int(cx - 5), int(cy - 2), int(cx), int(cy + 3))
            p.drawLine(int(cx), int(cy + 3), int(cx + 5), int(cy - 2))
        else:
            p.drawLine(int(cx - 2), int(cy - 5), int(cx + 3), int(cy))
            p.drawLine(int(cx + 3), int(cy), int(cx - 2), int(cy + 5))


class TroubleshootPage(QWidget):
    def __init__(self, hub: ControllerHub, navigate: Callable[[str], None]) -> None:
        super().__init__()
        self.hub = hub
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # not a stop for Tab / the D-pad
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        body = QWidget()
        scroll.setWidget(body)
        outer.addWidget(scroll)
        self.scroll = scroll
        # the column sits in the vertical middle when it fits, and the page scrolls only when it doesn't (UX explore
        # #12). The space above is worked out from the CLOSED list, so opening a row never shifts the rows above it.
        body_lay = QVBoxLayout(body)
        body_lay.setContentsMargins(0, 0, 0, 0)
        body_lay.setSpacing(0)
        self.pad = QWidget()
        self.pad.setFixedHeight(0)
        body_lay.addWidget(self.pad)
        centre = QHBoxLayout()
        body_lay.addLayout(centre)
        body_lay.addStretch(1)
        centre.addStretch(1)
        col_w = QWidget()
        col_w.setFixedWidth(640)
        col = QVBoxLayout(col_w)
        col.setContentsMargins(0, COL_PAD, 0, COL_PAD)
        col.setSpacing(ROW_GAP)
        centre.addWidget(col_w)
        centre.addStretch(1)
        self._rows: list[tuple[Row, QWidget]] = []
        # the illustrated guide opens its own sheet (it is not one of the rows that fold open): the first entry
        self.guide_row = Row(tr("How to use {app}", app=edition.app_name()), height=GUIDE_H)
        self.guide_row.setToolTip(tr("An illustrated guide, one topic at a time"))
        self.guide_row.clicked.connect(lambda: self.window().show_guide())
        col.addWidget(self.guide_row)

        def section(title: str, subtitle: str) -> QVBoxLayout:
            row = Row(title, subtitle)
            content = QWidget()
            lay = QVBoxLayout(content)
            lay.setContentsMargins(22, 6, 22, 22)  # the open part has the same inset left and right
            lay.setSpacing(14)
            content.hide()
            row.clicked.connect(lambda r=row, c=content: self._toggle(r, c))
            col.addWidget(row)
            col.addWidget(content)
            self._rows.append((row, content))
            return lay

        def action(text: str, tip: str = "") -> Pill:
            """One row's own action: the single primary of its open row, named verb-first (UX audit P3-7)."""
            b = Pill(text)
            if tip:
                b.setToolTip(tip)
            return b

        # 0 — the simplest test of all: does this computer, and do its games, see it? (§45)
        # Order = how often people need it (UX explore #28): Won't connect, Questions, Reset, Restart, Battery, then the
        # niche "Will games see it?"
        # 1 — connection: the check lives in its row, not in the page corner (UX audit P3-7)
        c1 = section(tr("Won't connect"), tr("Not detected, blocked by another app, or no data"))
        self.conn_btn = action(tr("Check connection"))
        c1.addWidget(self.conn_btn, 0, Qt.AlignmentFlag.AlignLeft)
        self.conn_rows = QVBoxLayout()
        self.conn_rows.setSpacing(6)
        c1.addLayout(self.conn_rows)
        # each set of steps is shown once, here, never inside a check's detail as well (UX audit N-13)
        self.conn_steps = help_prose(f"{pairing_steps()}\n\n{reset_steps()}", "muted", 560)
        c1.addWidget(self.conn_steps)
        self._conn_row = self._rows[-1][0]
        self._conn_content = self._rows[-1][1]

        # 1b — questions people ask (§48); the USB/Bluetooth comparison lives inside one answer
        cq = section(tr("Questions"), tr("Calibration, drift, triggers, haptics, Bluetooth, games, and more"))
        self.faq = Faq(hub)
        cq.addWidget(self.faq)

        # 2 — stuck outputs
        c2 = section(tr("Triggers stay stiff, or it keeps vibrating"),
                     tr("A game or app crashed and left an effect on"))
        self.reset_out = action(tr("Reset triggers and vibration"))
        c2.addWidget(self.reset_out, 0, Qt.AlignmentFlag.AlignLeft)
        self.reset_note = help_prose("", "faint", 560)
        c2.addWidget(self.reset_note)
        self.reset_result = self._result_line()
        c2.addWidget(self.reset_result)

        # 3 — frozen
        c3 = section(tr("Frozen, or not responding"), tr("Restart it without unplugging"))
        self.restart = action(tr("Restart controller"))
        c3.addWidget(self.restart, 0, Qt.AlignmentFlag.AlignLeft)
        self.restart_note = help_prose("", "faint", 560)
        c3.addWidget(self.restart_note)
        self.restart_result = self._result_line()
        c3.addWidget(self.restart_result)
        c3.addWidget(help_prose(reset_steps(), "muted", 560))

        # 4 — battery
        c4 = section(tr("Battery or charging"), tr("Check that it charges"))
        self.batt_now = label(tr("Not connected"), "value", Qt.AlignmentFlag.AlignLeft)
        c4.addWidget(self.batt_now)
        brow = QHBoxLayout()
        brow.setSpacing(14)
        self.charge_btn = action(tr("Check charging"))
        # the button shows the countdown while it runs: fix its width so nothing moves (UX audit P3-12)
        self.charge_btn.setFixedWidth(max(self.charge_btn.sizeHint().width(),
                                          Pill(tr("Checking… {s} s", s=CHARGE_TEST_S)).sizeHint().width()))
        self.charge_result = QLabel("")
        brow.addWidget(self.charge_btn)
        brow.addWidget(self.charge_result)
        brow.addStretch(1)
        c4.addLayout(brow)
        self.charge_detail = help_prose("", "muted", 560)
        c4.addWidget(self.charge_detail)

        # 4b — the simplest test of all, but needed least: does this computer, and do its games, see it? (§45)
        c0 = section(tr("Will games see it?"), tr("Check this computer and your games recognise the controller"))
        self.games = GamesCheck(hub)
        c0.addWidget(self.games)

        # 5 — everything else lives on its own page
        c5 = section(tr("Drift, buttons, triggers, vibration or touchpad"), tr("Go to the right test"))
        links = QHBoxLayout()
        for text in (mark("Sticks"), mark("Buttons"), mark("Triggers"), mark("Haptics"), mark("Touch & motion")):
            b = Pill(tr(text))
            b.setObjectName("secondary")  # navigation, not an action of this row: no primary here
            b.clicked.connect(lambda _c=False, p=text: navigate(p))
            links.addWidget(b)
        links.addStretch(1)
        c5.addLayout(links)

        # no page-corner action any more: each row has its own (UX audit P3-7). main_window reads `page.actions`, and
        # QWidget has a method of that name, so an empty widget has to stand in for "none".
        self.actions = QWidget()
        # the shortcut reference lives here, where people look for help (UX audit P2-16, N-14)
        self.hint = hint(key_text(tr("Ctrl+1–9 pages · Ctrl+, Settings · Esc cancels")) +
                         "\n" + tr("Controller: L1/R1 pages · Cross selects · Circle goes back"))

        self.conn_btn.clicked.connect(self.run_connection_check)
        self.reset_out.clicked.connect(self.reset_outputs)
        self.restart.clicked.connect(self.restart_controller)
        self.charge_btn.clicked.connect(self.start_charge_test)
        hub.state.connect(self.on_state)
        hub.connected.connect(self._on_connected)
        hub.disconnected.connect(lambda _r: self._sync_controls())
        self._charge_states: list = []
        self._charge_note_default = True
        self._charge_started = 0.0
        self._charge_timer = QTimer(self)
        self._charge_timer.setSingleShot(True)
        self._charge_timer.timeout.connect(self.finish_charge_test)
        self._charge_tick = QTimer(self)  # drives the visible countdown
        self._charge_tick.setInterval(250)
        self._charge_tick.timeout.connect(self._tick_charge)
        self._restarting = False
        self._restart_timer = QTimer(self)
        self._restart_timer.setSingleShot(True)
        self._restart_timer.timeout.connect(self._restart_late)
        self._last_stats = None
        hub.stats.connect(lambda st: setattr(self, "_last_stats", st))
        self._sync_controls()

    @staticmethod
    def _result_line() -> QLabel:
        """A one-off result under a button. Its height is reserved, so it fading away moves nothing."""
        lab = help_prose("", "muted", 560)
        lab.setMinimumHeight(24)
        return lab

    def _toggle(self, row: Row, content: QWidget) -> None:
        opening = not content.isVisible()
        for r, c in self._rows:
            r.open = False
            c.hide()
            r.update()
        if opening:
            row.open = True
            content.show()
            fade_in(content)
            if row is self._conn_row:
                self.run_connection_check()
            QTimer.singleShot(0, lambda: reveal_in_scroll(self, row, content))  # never opens below the fold

    def shutdown(self) -> None:
        self.games.stop()

    def _fit_pad(self) -> None:
        """Half of what the closed list leaves free; none when it doesn't fit (then the page scrolls)."""
        closed = ROW_H * len(self._rows) + GUIDE_H + ROW_GAP * len(self._rows) + 2 * COL_PAD  # + the guide's entry
        pad = max(0, (self.scroll.viewport().height() - closed) // 2)
        if self.pad.height() != pad:
            self.pad.setFixedHeight(pad)

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self._fit_pad()

    def showEvent(self, e) -> None:  # noqa: N802
        """A one-off message belongs to the visit that made it (brief rule 4)."""
        super().showEvent(e)
        self._fit_pad()
        if not self._restarting:
            for lab in (self.reset_result, self.restart_result):
                stop_flash(lab)
                set_help_prose(lab, "")
        self._sync_controls()

    # ---------------------------------------------------------------- live
    def _sync_controls(self) -> None:
        """Say before the click what can't work now: disabled, with the reason beside it (brief rule 5)."""
        on = self.hub.ds is not None
        busy = self._charge_timer.isActive()
        self.reset_out.setEnabled(on)
        self.restart.setEnabled(on and not self._restarting)
        self.charge_btn.setEnabled(on and not busy)
        for b in (self.reset_out, self.restart, self.charge_btn):
            b.setToolTip("" if on else NEEDS_CONTROLLER)
        set_help_prose(self.reset_note,
                       tr("Turns off any effect a game or app left switched on.") if on else NEEDS_CONTROLLER)
        set_help_prose(self.restart_note,
                       tr("Restarts the controller, without unplugging it.") if on else NEEDS_CONTROLLER)
        if not busy and self._charge_note_default:  # a finished test's result is not overwritten
            set_help_prose(self.charge_detail, tr("Takes 15 seconds: start it, then plug the USB cable in.")
                           if on else NEEDS_CONTROLLER)

    def _on_connected(self, _info) -> None:
        for lab in (self.reset_result, self.restart_result):
            stop_flash(lab)
            set_help_prose(lab, "")
        if self._restarting:
            self._restarting = False
            self._restart_timer.stop()
            flash(self.restart_result, tr("The controller is back."))
        self._sync_controls()

    def on_state(self, s: ControllerState) -> None:
        state = {"CHARGING": tr("charging"), "FULL": tr("full"), "DISCHARGING": tr("on battery")}.get(
            s.charging.name, s.charging.name.lower().replace("_", " "))
        text = tr("{battery} · {state}", battery=s.battery_label, state=state)
        if self.batt_now.text() != text:
            self.batt_now.setText(text)
        if self._charge_timer.isActive() and (not self._charge_states or self._charge_states[-1] is not s.charging):
            self._charge_states.append(s.charging)

    # ---------------------------------------------------------------- connection
    def run_connection_check(self) -> None:
        while self.conn_rows.count():
            w = self.conn_rows.takeAt(0).widget()
            if w:
                w.hide()  # gone at once, not when the event loop gets to deleteLater
                w.deleteLater()
        live = None
        if self.hub.ds is not None and self.hub.info is not None:
            rate = self._last_stats.rate_hz if self._last_stats else 0.0
            live = LiveInfo(rate, self.hub.latest(), self.hub.info.firmware)
        for check in diagnose(live):
            # state word + short paragraphs, not a colour dot and a wall of text (UX audit P2-14, owner readability)
            self.conn_rows.addWidget(StateRow(check.status, check.name, check.detail))

    # ---------------------------------------------------------------- fixes
    def reset_outputs(self) -> None:
        ok = self.hub.send(OutputState())
        flash(self.reset_result,
              tr("Triggers released, vibration off.") if ok else tr("No controller connected."))

    def restart_controller(self) -> None:
        ds = self.hub.ds
        if ds is None:
            flash(self.restart_result, tr("No controller connected."))
            return
        bt = ds.transport is Transport.BLUETOOTH
        back = (tr("Press PS on the controller to bring it back.") if bt
                else tr("It reconnects by itself in a few seconds."))
        # it used to reboot at once, with no word of warning (UX audit P2-10)
        if not ask(self, tr("Restart the controller?"),
                   tr("The controller switches off and on again. Anything you are doing with it stops for a "
                      "moment.\n\n"
                      "A calibration you haven't kept yet is lost. Calibrations you kept stay.") + "\n\n" + back,
                   tr("Restart controller")):
            return
        self._restarting = True
        self._restart_timer.start(RESTART_WAIT_MS)
        stop_flash(self.restart_result)
        # stays until it is back: it tells you what to do
        set_help_prose(self.restart_result, tr("Restarting…") + " " + back)
        self.restart.setEnabled(False)
        ds.reboot()

    def _restart_late(self) -> None:
        if not self._restarting:
            return
        self._restarting = False
        flash(self.restart_result, tr("It hasn't come back yet. Press PS, or plug in the USB cable."), FLASH_MS * 2)
        self._sync_controls()

    # ---------------------------------------------------------------- charging
    def start_charge_test(self) -> None:
        if self.hub.ds is None:
            set_help_prose(self.charge_detail, NEEDS_CONTROLLER)
            return
        latest = self.hub.latest()
        self._charge_states = [latest.charging] if latest else []
        self._charge_started = time.monotonic()
        self.charge_result.setStyleSheet("")
        self.charge_result.setText("")
        self._charge_note_default = False
        set_help_prose(self.charge_detail, tr("Plug the USB cable into the controller now."))
        self._charge_timer.start(CHARGE_TEST_S * 1000)
        self._charge_tick.start()
        self._tick_charge()
        self._sync_controls()

    def _tick_charge(self) -> None:
        """The remaining time, on the button itself, so a test that takes 15 seconds never looks stuck (P3-12)."""
        left = max(0, math.ceil(CHARGE_TEST_S - (time.monotonic() - self._charge_started)))
        self.charge_btn.setText(tr("Checking… {s} s", s=left))

    def finish_charge_test(self) -> None:
        self._charge_tick.stop()
        self.charge_btn.setText(tr("Check charging"))
        r = charging_verdict(self._charge_states, CHARGE_TEST_S)
        verdict_badge(self.charge_result, r.status, {"good": tr("Charging · OK"), "watch": tr("Not charging"),
                                                     "bad": tr("Charging problem")}[r.status])
        set_help_prose(self.charge_detail, r.detail)
        self._sync_controls()
