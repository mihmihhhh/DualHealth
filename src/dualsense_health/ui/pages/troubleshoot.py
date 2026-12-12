"""Help: a short list of real problems. Open one, get one check and one fix (PROJECT_NOTES §26)."""

from __future__ import annotations

import time
from collections.abc import Callable

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from ...protocol.input_report import ControllerState
from ...protocol.output_report import OutputState
from ...troubleshoot.battery import charging_verdict
from ...troubleshoot.connection import LiveInfo, diagnose, pairing_steps, reset_steps
from .. import theme
from ..design import Pill, fade_in, focus_ring, mix, note_focus
from ..hub import ControllerHub
from .common import actions_bar, hint, label, verdict_badge
from .faq import Faq
from .games_check import GamesCheck

CHARGE_TEST_S = 15


def _dot_colour(status: str) -> str:
    """Looked up when drawn, so the colours follow the light/dark theme."""
    return theme.VERDICT_COLOURS.get(status, theme.ACCENT)


class Row(QWidget):
    """One problem: title + one quiet line; click to open."""

    clicked = Signal()

    def __init__(self, title: str, subtitle: str) -> None:
        super().__init__()
        self.title, self.subtitle, self.open = title, subtitle, False
        self._hover = 0.0
        self.setFixedHeight(64)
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
        p.setFont(theme.ui_font(14, QFont.Weight.Medium))
        p.drawText(QRectF(22, r.top() + 9, r.width() - 80, 22), Qt.AlignmentFlag.AlignVCenter, self.title)
        p.setPen(QColor(theme.MUTED))
        p.setFont(theme.ui_font(12))
        p.drawText(QRectF(22, r.top() + 29, r.width() - 80, 18), Qt.AlignmentFlag.AlignVCenter, self.subtitle)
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
        centre = QHBoxLayout(body)
        centre.addStretch(1)
        col_w = QWidget()
        col_w.setFixedWidth(640)
        col = QVBoxLayout(col_w)
        col.setContentsMargins(0, 18, 0, 18)
        col.setSpacing(8)
        centre.addWidget(col_w)
        centre.addStretch(1)
        self._rows: list[tuple[Row, QWidget]] = []

        def section(title: str, subtitle: str) -> QVBoxLayout:
            row = Row(title, subtitle)
            content = QWidget()
            lay = QVBoxLayout(content)
            lay.setContentsMargins(22, 4, 22, 18)
            lay.setSpacing(10)
            content.hide()
            row.clicked.connect(lambda r=row, c=content: self._toggle(r, c))
            col.addWidget(row)
            col.addWidget(content)
            self._rows.append((row, content))
            return lay

        # 0 — the simplest test of all: does this computer, and do its games, see it? (§45)
        c0 = section("Will games see it?", "Check this computer and your games recognise the controller")
        self.games = GamesCheck(hub)
        c0.addWidget(self.games)

        # 0b — questions people ask (§48); the USB/Bluetooth comparison lives inside one answer
        cq = section("Questions", "Calibration, drift, triggers, haptics, Bluetooth, games, and more")
        self.faq = Faq(hub)
        cq.addWidget(self.faq)

        # 1 — connection
        c1 = section("Won't connect", "Not detected, blocked by another app, or no data")
        self.conn_grid = QGridLayout()
        self.conn_grid.setHorizontalSpacing(12)
        self.conn_grid.setVerticalSpacing(8)
        c1.addLayout(self.conn_grid)
        steps = label(f"{pairing_steps()}\n\n{reset_steps()}", "faint", Qt.AlignmentFlag.AlignLeft)
        c1.addWidget(steps)
        self._conn_row = self._rows[-1][0]
        self._conn_content = self._rows[-1][1]

        # 2 — stuck outputs
        c2 = section("Triggers stay stiff, or it keeps vibrating", "A game or app crashed and left an effect on")
        self.reset_out = Pill("Reset triggers and vibration")
        self.reset_out.setObjectName("secondary")
        c2.addWidget(self.reset_out, 0, Qt.AlignmentFlag.AlignLeft)

        # 3 — frozen
        c3 = section("Frozen, or not responding", "Restart it without unplugging")
        self.restart = Pill("Restart controller")
        self.restart.setObjectName("secondary")
        c3.addWidget(self.restart, 0, Qt.AlignmentFlag.AlignLeft)
        c3.addWidget(label(reset_steps(), "faint", Qt.AlignmentFlag.AlignLeft))
        self.fix_result = label("", "muted", Qt.AlignmentFlag.AlignLeft)

        # 4 — battery
        c4 = section("Battery or charging", "Check that it charges")
        self.batt_now = label("Not connected", "value", Qt.AlignmentFlag.AlignLeft)
        c4.addWidget(self.batt_now)
        brow = QHBoxLayout()
        self.charge_btn = Pill(f"Charging test · {CHARGE_TEST_S} s")
        self.charge_btn.setObjectName("secondary")
        self.charge_result = QLabel("")
        brow.addWidget(self.charge_btn)
        brow.addWidget(self.charge_result)
        brow.addStretch(1)
        c4.addLayout(brow)
        self.charge_detail = label("", "faint", Qt.AlignmentFlag.AlignLeft)
        c4.addWidget(self.charge_detail)

        # 5 — everything else lives on its own page
        c5 = section("Drift, buttons, triggers, vibration or touchpad", "Go to the right test")
        links = QHBoxLayout()
        for text in ("Sticks", "Buttons", "Triggers", "Haptics", "Touch & motion"):
            b = Pill(text)
            b.setObjectName("secondary")
            b.clicked.connect(lambda _c=False, p=text: navigate(p))
            links.addWidget(b)
        links.addStretch(1)
        c5.addLayout(links)
        col.addSpacing(8)
        col.addWidget(self.fix_result)
        col.addStretch(1)

        self.conn_btn = Pill("Run check")
        self.actions = actions_bar(self.conn_btn)
        self.hint = hint("Works alongside Steam, DSX and DS4Windows.\nIt never replaces them.")

        self.conn_btn.clicked.connect(self._run_from_action)
        self.reset_out.clicked.connect(self.reset_outputs)
        self.restart.clicked.connect(self.restart_controller)
        self.charge_btn.clicked.connect(self.start_charge_test)
        hub.state.connect(self.on_state)
        self._charge_states: list = []
        self._charge_timer = QTimer(self)
        self._charge_timer.setSingleShot(True)
        self._charge_timer.timeout.connect(self.finish_charge_test)
        self._last_stats = None
        hub.stats.connect(lambda st: setattr(self, "_last_stats", st))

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

    def shutdown(self) -> None:
        self.games.stop()

    def _run_from_action(self) -> None:
        row, content = self._conn_row, self._conn_content
        if not content.isVisible():
            self._toggle(row, content)
        else:
            self.run_connection_check()

    # ---------------------------------------------------------------- live
    def on_state(self, s: ControllerState) -> None:
        state = {"CHARGING": "charging", "FULL": "full", "DISCHARGING": "on battery"}.get(
            s.charging.name, s.charging.name.lower().replace("_", " "))
        text = f"{s.battery_label} · {state}"
        if self.batt_now.text() != text:
            self.batt_now.setText(text)
        if self._charge_timer.isActive() and (not self._charge_states or self._charge_states[-1] is not s.charging):
            self._charge_states.append(s.charging)

    # ---------------------------------------------------------------- connection
    def run_connection_check(self) -> None:
        while self.conn_grid.count():
            w = self.conn_grid.takeAt(0).widget()
            if w:
                w.deleteLater()
        live = None
        if self.hub.ds is not None and self.hub.info is not None:
            rate = self._last_stats.rate_hz if self._last_stats else 0.0
            live = LiveInfo(rate, self.hub.latest(), self.hub.info.firmware)
        for row, check in enumerate(diagnose(live)):
            dot = QLabel("●")
            dot.setStyleSheet(f"color: {_dot_colour(check.status)}; font-size: 10px;")
            name = QLabel(check.name)
            name.setStyleSheet("font-weight: 500;")
            detail = label(check.detail, "muted", Qt.AlignmentFlag.AlignLeft)
            self.conn_grid.addWidget(dot, row, 0, Qt.AlignmentFlag.AlignTop)
            self.conn_grid.addWidget(name, row, 1, Qt.AlignmentFlag.AlignTop)
            self.conn_grid.addWidget(detail, row, 2)
        self.conn_grid.setColumnStretch(2, 1)

    # ---------------------------------------------------------------- fixes
    def reset_outputs(self) -> None:
        ok = self.hub.send(OutputState())
        self.fix_result.setText("Triggers released, vibration off." if ok else "No controller connected.")

    def restart_controller(self) -> None:
        if self.hub.ds is None:
            self.fix_result.setText("No controller connected.")
            return
        self.hub.ds.reboot()
        self.fix_result.setText("Restarting… it reconnects by itself (over Bluetooth, press PS).")

    # ---------------------------------------------------------------- charging
    def start_charge_test(self) -> None:
        if self.hub.ds is None:
            self.charge_detail.setText("Connect over Bluetooth, start the test, then plug in the cable.")
            return
        latest = self.hub.latest()
        self._charge_states = [latest.charging] if latest else []
        self._charge_started = time.monotonic()
        self.charge_result.setStyleSheet("")
        self.charge_result.setText("")
        self.charge_detail.setText("Plug the USB cable into the controller now.")
        self._charge_timer.start(CHARGE_TEST_S * 1000)

    def finish_charge_test(self) -> None:
        r = charging_verdict(self._charge_states, CHARGE_TEST_S)
        verdict_badge(self.charge_result, r.status, {"good": "Charging · OK", "watch": "Not charging",
                                                     "bad": "Charging problem"}[r.status])
        self.charge_detail.setText(r.detail)
