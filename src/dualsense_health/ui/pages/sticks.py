"""Sticks: two dials on the stage. Check drift / range from the actions; fix from the 'Fix' menu (guided flows)."""

from __future__ import annotations

import math
import time

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from ...diagnostics import cause as cz
from ...diagnostics.sticks import analyse_circularity, analyse_rest
from ...protocol.input_report import ControllerState
from ..design import Pill, fade_in
from ..hub import ControllerHub
from ..widgets.stick_plot import StickPlot
from .calibrate_card import CalibrateCard
from .common import actions_bar, clear_badge, flat_menu, hint, label, menu_pill, verdict_badge
from .range_card import RangeCard

REST_SECONDS = 10  # PROJECT_NOTES §8
DRIFT_LABELS = {"good": "Drift · none", "watch": "Drift · slight", "bad": "Drift · noticeable"}
RANGE_LABELS = {"good": "Range · full circle", "watch": "Range · check again", "bad": "Range · weak spot"}


class SticksPage(QWidget):
    def controller_busy(self) -> bool:
        """The sticks are being measured: they must not also steer the app (circling them walked focus onto the
        section bar and switched pages mid-check)."""
        return getattr(self, "mode", None) is not None or self.calibrate.busy() or self.range_fix.busy()

    def __init__(self, hub: ControllerHub) -> None:
        super().__init__()
        self.hub = hub
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 8, 0, 0)
        lay.setSpacing(14)

        self.status = label("", "instruction")
        self.status.setMinimumHeight(28)
        lay.addWidget(self.status)
        lay.addStretch(1)

        plots = QHBoxLayout()
        plots.setSpacing(80)
        plots.addStretch(1)
        self.cards: dict[str, dict] = {}
        for side in ("left", "right"):
            col = QVBoxLayout()
            col.setSpacing(8)
            plot = StickPlot(side.capitalize())
            plot.setMinimumSize(230, 260)  # grows with the window (4K), shrinks on small screens; never clipped
            plot.setMaximumSize(560, 620)
            plot.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            rest, circ = QLabel(""), QLabel("")
            rest_d, circ_d = QLabel(""), QLabel("")  # long explanations: tooltips only (kept for tests/tools)
            rest_d.hide()
            circ_d.hide()
            col.addWidget(plot, 1)
            chips = QHBoxLayout()
            chips.setSpacing(8)
            chips.addStretch(1)
            chips.addWidget(rest)
            chips.addWidget(circ)
            chips.addStretch(1)
            col.addLayout(chips)
            holder = QWidget()  # a column no wider than its dial, so the pair stays together on wide windows
            holder.setLayout(col)
            holder.setMaximumWidth(600)
            holder.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            plots.addWidget(holder, 3)
            self.cards[side] = {"plot": plot, "rest": rest, "rest_d": rest_d, "circ": circ, "circ_d": circ_d}
        plots.addStretch(1)
        lay.addLayout(plots, 4)  # the dials take most of a tall window (up to their maximum size)

        # guided fixes appear here, one at a time
        self.calibrate = CalibrateCard(hub)
        self.range_fix = RangeCard(hub)
        for flow in (self.calibrate, self.range_fix):
            flow.hide()
            lay.addWidget(flow)
        lay.addStretch(1)

        self.rest_btn = Pill("Check drift")
        self.circ_btn = Pill("Check range")
        self.circ_btn.setObjectName("secondary")
        self.fix_btn = menu_pill("Fix", [
            ("Recalibrate centre · recommended", lambda: self._open_flow(self.calibrate, self.calibrate.advance)),
            ("Recalibrate range", lambda: self._open_flow(self.range_fix, self.range_fix.advance)),
            ("-", None),
            ("Quick fine-tune · hands off", lambda: self._open_flow(self.calibrate, self.calibrate.start_fine)),
            ("Centre from flicks · stick wanders after use",
             lambda: self._open_flow(self.calibrate, self.calibrate.start_landing)),
        ])
        self._restore_menu = flat_menu(self.fix_btn.menu_.addMenu("Restore an earlier calibration"))
        self._restore_menu.aboutToShow.connect(self._fill_restore_menu)
        self.actions = actions_bar(self.fix_btn, self.circ_btn, self.rest_btn)
        self.hint = hint("Thumbs off for the drift check.\nA ±1 flicker at rest is normal.")

        self.mode: str | None = None
        self.points: dict[str, list[tuple[int, int]]] = {"left": [], "right": []}
        self.rest_btn.clicked.connect(self.start_rest)
        self.circ_btn.clicked.connect(self.toggle_circ)
        hub.state.connect(self.on_state)
        hub.disconnected.connect(self._on_disconnected)
        self.countdown = QTimer(self)
        self.countdown.timeout.connect(self._count)
        self._left = 0

    def _on_disconnected(self, _reason: str) -> None:
        if self.mode is None and not self.countdown.isActive():
            return
        self.countdown.stop()
        self.hub.end_recording()
        self.mode = None
        self.rest_btn.setEnabled(True)
        self.circ_btn.setEnabled(True)
        self.circ_btn.setText("Check range")
        self.status.setText("Disconnected during the test, so there's no result. Reconnect and try again.")

    def hideEvent(self, e) -> None:  # noqa: N802
        """A drift or range check never finishes unseen: leaving the page stops it (UX audit P1-1)."""
        super().hideEvent(e)
        if self.mode is None and not self.countdown.isActive():
            return
        self.countdown.stop()
        self.hub.end_recording()
        self.mode = None
        self.rest_btn.setEnabled(True)
        self.circ_btn.setEnabled(True)
        self.circ_btn.setText("Check range")
        self.status.setText("Stopped because you left Sticks. Run it again when you're ready.")

    # ------------------------------------------------------------------------------------- flows
    def _open_flow(self, flow, start) -> None:
        busy = next((f for f in (self.calibrate, self.range_fix) if f is not flow and f.busy()), None)
        if busy is not None or self.mode is not None:
            self.status.setText("Finish or undo the one that's running first.")
            return
        for other in (self.calibrate, self.range_fix):
            if other is not flow:
                other.hide()
        if not flow.isVisible():
            flow.show()
            fade_in(flow)
        self.status.setText("")
        start()

    def _fill_restore_menu(self) -> None:
        """Snapshots of the controller's own calibration values (taken on every connect and before each change)."""
        from ...storage import calibration_values

        menu = self._restore_menu
        menu.clear()
        info = self.hub.info
        snaps = calibration_values.snapshots(info.mac)[::-1][:8] if info else []
        current = None
        if self.hub.ds is not None:
            try:
                current = self.hub.ds.read_calibration_values()
            except (OSError, ValueError, AttributeError):
                current = None
        if not snaps:
            menu.addAction("Nothing saved yet").setEnabled(False)
            return
        for snap in snaps:
            v = snap["values"]
            when = time.strftime("%d %b  %H:%M", time.localtime(snap["when"]))
            text = f"{when}   ·   centre L {v['LX']}/{v['LY']}  R {v['RX']}/{v['RY']}"
            if v == current:
                menu.addAction(f"{text}   ·   in use now").setEnabled(False)
            else:
                menu.addAction(text, lambda snap=snap: self._open_flow(
                    self.calibrate, lambda: self.calibrate.start_restore(snap)))

    # ------------------------------------------------------------------------------------- live
    def on_state(self, s: ControllerState) -> None:
        for side, x, y, pressed in (("left", s.left_x, s.left_y, s.buttons.l3),
                                    ("right", s.right_x, s.right_y, s.buttons.r3)):
            self.cards[side]["plot"].set_pos(x, y, pressed)
            if self.mode == "circ":
                self.points[side].append((x, y))
                self.cards[side]["plot"].sector_radius = analyse_circularity(self.points[side]).sector_radius

    # ------------------------------------------------------------------------------------- drift
    def start_rest(self) -> None:
        if self.mode is not None or self.hub.ds is None:
            return
        self.mode = "rest"
        self.hub.begin_recording()  # every report (250 Hz), so short jitter spikes are not missed
        self._left = REST_SECONDS
        self._anchor = None
        self.rest_btn.setEnabled(False)
        self.circ_btn.setEnabled(False)
        self.status.setText(f"Put it down. Thumbs off.   {self._left}")
        self.countdown.start(1000)

    def _moved_since_start(self) -> bool:
        s = self.hub.latest()
        if s is None:
            return False
        now = (s.left_x, s.left_y, s.right_x, s.right_y)
        if self._anchor is None:
            self._anchor = now
            return False
        return max(abs(a - b) for a, b in zip(now, self._anchor, strict=True)) > 6

    def _count(self) -> None:
        if self._moved_since_start():  # smart: a touched stick restarts the countdown instead of a bad result
            self.hub.end_recording()
            self.hub.begin_recording()
            self._left = REST_SECONDS
            self._anchor = None
            self.status.setText(f"Moved. Starting again… thumbs off.   {self._left}")
            return
        self._left -= 1
        if self._left > 0:
            self.status.setText(f"Put it down. Thumbs off.   {self._left}")
            return
        self.countdown.stop()
        self.mode = None
        samples = self.hub.end_recording()
        self.points = {"left": [(s.left_x, s.left_y) for s in samples],
                       "right": [(s.right_x, s.right_y) for s in samples]}
        cal = self.hub.info.calibration if self.hub.info else None
        gyro = [math.sqrt(sum(v * v for v in cal.gyro_dps(s.gyro_raw))) for s in samples] if cal else None
        moved = False
        for side in ("left", "right"):
            pts = self.points[side]
            c = self.cards[side]
            if not pts:
                continue
            r = analyse_rest(pts, gyro)
            moved |= r.touched
            if r.touched:
                verdict_badge(c["rest"], "watch", "Drift · retest")
            elif r.stuck:
                verdict_badge(c["rest"], "bad", "Sensor fault")
            else:
                verdict_badge(c["rest"], r.verdict.value, DRIFT_LABELS[r.verdict.value])
            diag = cz.for_rest(side.capitalize(), r)  # hardware or not (§53)
            detail = (f"{r.summary(side.capitalize() + ' stick')}\nOffset {r.offset_pct:.1f}% · jitter "
                      f"{r.jitter_pct:.1f}%" + ("" if r.stuck else f" · suggested deadzone {r.suggested_deadzone_pct}%")
                      + (f"\n{diag.line()}" if diag.cause not in (cz.Cause.NONE, cz.Cause.UNSURE) else ""))
            c["rest"].setToolTip(detail)
            c["rest_d"].setText(detail)
            c["plot"].trail = pts
        self.status.setText("The controller moved. Try again with it flat on a table." if moved else "")
        self.rest_btn.setEnabled(True)
        self.circ_btn.setEnabled(True)

    # ------------------------------------------------------------------------------------- range
    def toggle_circ(self) -> None:
        if self.mode != "circ":
            self.mode = "circ"
            self.points = {"left": [], "right": []}
            self.rest_btn.setEnabled(False)
            self.circ_btn.setText("Done")
            self.status.setText("Circle both sticks slowly along the edge.")
            return
        self.mode = None
        self.circ_btn.setText("Check range")
        self.rest_btn.setEnabled(True)
        self.status.setText("")
        for side in ("left", "right"):
            r = analyse_circularity(self.points[side])
            c = self.cards[side]
            c["plot"].sector_radius = r.sector_radius
            verdict_badge(c["circ"], r.verdict.value, RANGE_LABELS[r.verdict.value])
            weak = f", weakest near {r.weakest_angle_deg}°" if r.weakest_angle_deg is not None else ""
            diag = cz.for_range(side.capitalize(), r)
            detail = (f"Circularity error {r.error_pct:.1f}% · coverage {r.coverage_pct:.0f}% · "
                      f"min reach {r.min_radius:.2f}{weak}"
                      + (f"\n{diag.line()}" if diag.cause is not cz.Cause.NONE else ""))
            c["circ"].setToolTip(detail)
            c["circ_d"].setText(detail)

    def clear(self) -> None:
        for c in self.cards.values():
            c["plot"].sector_radius = None
            c["plot"].trail = []
            c["plot"].update()
            for k in ("rest", "circ"):
                clear_badge(c[k])
            c["rest_d"].setText("")
            c["circ_d"].setText("")
