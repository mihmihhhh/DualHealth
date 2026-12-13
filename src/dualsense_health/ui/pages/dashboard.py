"""Overview: the controller is the only hero. Three quiet chips underneath say whether anything needs attention.
"Check internals" runs the internal health check (§39) and lists its results in place of the chips."""

from __future__ import annotations

import time
from collections import deque

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from ...diagnostics import cause as cz
from ...diagnostics import checkup as cu
from ...diagnostics.sticks import analyse_rest
from ...protocol.input_report import ControllerState
from ...storage import calibration_log
from ..checkup import CheckupRunner
from ..design import Chip, Pill, StepDots, fade_in
from ..hub import ControllerHub, ControllerInfo
from ..internal_check import InternalCheckRunner
from ..widgets.glyphs import OrbitView
from .common import VerdictRow, actions_bar, hint, label


def with_cause(detail: str, cause: str, note: str, verdict: str) -> str:
    """A problem's explanation, led by what kind of problem it is (§53): 'Hardware: <explanation>'. When the test
    has no explanation of its own, the cause's (why + what to do) stands in. Healthy rows stay as they are."""
    if verdict not in ("watch", "bad") or not cause or cause == "none":
        return detail
    if not detail:
        return note
    label = cz.LABEL[cz.Cause(cause)]
    return f"{label}: {detail[0].lower()}{detail[1:]}" if detail[:2] != detail[:2].upper() else f"{label}: {detail}"


class ResultRow(QWidget):
    """One checkup result; problems carry a quiet 'Open <page>' that leads straight to the fix."""

    def __init__(self, item, go) -> None:
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        detail = with_cause(item.detail, getattr(item, "cause", ""), getattr(item, "cause_note", ""),
                            item.verdict)
        lay.addWidget(VerdictRow(item.verdict, f"{item.name}  ·  {item.result}", detail), 1)
        if item.fix_page:
            b = Pill(f"Open {item.fix_page}")
            b.setObjectName("secondary")
            b.clicked.connect(lambda _c=False, p=item.fix_page: go(p))
            lay.addWidget(b, 0, Qt.AlignmentFlag.AlignTop)


class DashboardPage(QWidget):
    def controller_busy(self) -> bool:
        """The Checkup's button and stick steps read every press: controller navigation pauses (§48)."""
        return bool(self.checkup.running or self.runner.running)

    def __init__(self, hub: ControllerHub) -> None:
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 10, 0, 10)
        lay.setSpacing(18)
        self.orbit = OrbitView()  # space reserved for the 3D DualSense; tilts with the real controller
        lay.addWidget(self.orbit, 1)

        chips = QHBoxLayout()
        chips.setSpacing(36)
        chips.addStretch(1)
        self.chip_sticks = Chip("Sticks", "", target="Sticks")
        self.chip_calib = Chip("", "", target="Sticks")
        self.chip_link = Chip("", "", target="Help")
        for c in (self.chip_sticks, self.chip_calib, self.chip_link):
            chips.addWidget(c)
            c.clicked.connect(lambda c=c: self.window().go(c.target))  # a finding has a path (UX audit P2-20)
        chips.addStretch(1)
        self.chips_w = QWidget()
        self.chips_w.setLayout(chips)
        lay.addWidget(self.chips_w)

        # checkup / internal check: the step, a live line, progress dots, then the grade and one row per result
        self.step_title = label("", "instruction")
        self.step_title.hide()
        lay.addWidget(self.step_title)
        self.check_status = label("", "muted")
        self.check_status.setWordWrap(True)
        self.check_status.hide()
        for w in (self.step_title, self.check_status):  # text lines take their height, the orbit keeps the rest
            w.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        lay.addWidget(self.check_status)
        dots_row = QHBoxLayout()
        dots_row.addStretch(1)
        self.dots = StepDots(len(cu.STEPS))
        self.dots.hide()
        dots_row.addWidget(self.dots)
        dots_row.addStretch(1)
        lay.addLayout(dots_row)
        self.results = QWidget()
        self.results.setFixedWidth(700)  # room for a result row and its "Open …" button
        self.results_lay = QVBoxLayout(self.results)
        self.results_lay.setContentsMargins(0, 0, 0, 0)
        self.results_lay.setSpacing(0)
        self.results_lay.setAlignment(Qt.AlignmentFlag.AlignTop)  # spare height goes below, never between rows
        self.results.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Maximum)
        self.results.hide()
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.results)
        row.addStretch(1)
        lay.addLayout(row)

        self.hint = hint("Checkup: about a minute, it guides you.\nTilt the controller to see it move.")
        self.check_btn = Pill("Internals only")
        self.check_btn.setObjectName("secondary")
        self.check_btn.setToolTip("About 5 seconds. Leave the controller still on a table. Nothing is saved to it.")
        self.skip_btn = Pill("Skip step")
        self.skip_btn.setObjectName("secondary")
        self.skip_btn.hide()
        self.checkup_btn = Pill("Checkup")
        self.checkup_btn.setToolTip("Internals, drift, vibration, trigger motors, sticks, buttons and triggers in one "
                                    "guided minute, ending in a single grade.")
        self.done_btn = Pill("Done")
        self.done_btn.setObjectName("secondary")
        self.done_btn.hide()
        self.done_btn.clicked.connect(self.close_results)
        self.actions = actions_bar(self.skip_btn, self.done_btn, self.check_btn, self.checkup_btn)
        self.runner = InternalCheckRunner(hub)
        self.check_btn.clicked.connect(self.start_check)
        self.runner.progress.connect(self._on_progress)
        self.runner.finished.connect(self._on_report)
        self.runner.failed.connect(self._on_failed)
        self.checkup = CheckupRunner(hub)
        self.checkup_btn.clicked.connect(self._checkup_clicked)
        self.skip_btn.clicked.connect(self.checkup.skip)
        self.checkup.step.connect(self._on_step)
        self.checkup.progress.connect(lambda t: self.check_status.setText(t) if t else None)
        self.checkup.finished.connect(self._on_checkup)
        self.checkup.failed.connect(self._on_checkup_failed)

        self._rest_l: deque[tuple[int, int]] = deque(maxlen=120)
        self._rest_r: deque[tuple[int, int]] = deque(maxlen=120)
        self._rest_now: dict[str, float] = {}
        self._calib_entry = None
        self._cal = None
        hub.connected.connect(self.on_connected)
        hub.disconnected.connect(self.on_disconnected)
        hub.state.connect(self.on_state)
        hub.stats.connect(self._on_stats)

    # compatibility for older tests: the old dashboard had a "Saved calibration" label
    @property
    def calib(self):
        return self.chip_calib

    def on_connected(self, info: ControllerInfo) -> None:
        self._calib_entry = calibration_log.last_permanent(info.mac)
        self._cal = info.calibration
        self._rest_now = {}
        self.chip_calib.set("No saved calibration" if self._calib_entry is None else "Calibration checking", "")

    def on_disconnected(self, _reason: str) -> None:
        for c in (self.chip_sticks, self.chip_calib, self.chip_link):
            c.set("", "")

    # ------------------------------------------------------------------------------------- checkup
    def _compact(self, on: bool) -> None:
        """While a check runs or its results show, the orbit steps back so the results have the room."""
        self.orbit.setMinimumHeight(120 if on else 240)
        self.orbit.setMaximumHeight(170 if on else 16777215)

    def close_results(self) -> None:
        self._clear_results()
        self.step_title.hide()
        self.check_status.hide()
        self.done_btn.hide()
        self.chips_w.show()
        self._compact(False)

    def _checkup_clicked(self) -> None:
        if self.checkup.running:
            self.checkup.stop()
            return
        self._clear_results()
        self._compact(True)
        self.done_btn.hide()
        self.step_title.setStyleSheet("")
        self.chips_w.hide()
        self.check_btn.setEnabled(False)
        self.checkup_btn.setText("Stop")
        self.checkup_btn.setObjectName("secondary")
        self.step_title.show()
        self.check_status.show()
        self.dots.show()
        self.checkup.start()

    def _on_step(self, index: int, title: str, text: str) -> None:
        from ...diagnostics import checkup as cu

        self.dots.set(index, len(cu.STEPS))
        self.step_title.setText(text)
        self.check_status.setText(f"{index + 1} of {len(cu.STEPS)}  ·  {title}")
        self.skip_btn.setVisible(cu.STEPS[index][3])  # hands-on steps can be skipped
        fade_in(self.step_title)

    def _end_checkup_ui(self) -> None:
        self.check_btn.setEnabled(True)
        self.checkup_btn.setText("Checkup")
        self.checkup_btn.setObjectName("")
        self.checkup_btn.update()
        self.skip_btn.hide()
        self.dots.hide()

    def _on_checkup_failed(self, text: str) -> None:
        self._end_checkup_ui()
        self.step_title.hide()
        self.check_status.setText(text)
        self.chips_w.show()
        self._compact(False)

    def _on_checkup(self, result) -> None:
        self._end_checkup_ui()
        self.step_title.setText(f"Grade  {result.grade}")
        self.step_title.setStyleSheet("font-size: 34px; font-weight: 300;")
        self.done_btn.show()
        self.chips_w.hide()
        self.step_title.show()
        self.check_status.show()
        self.check_status.setText(result.headline)
        self._clear_results()
        # problems first (each with its way to the fix); everything fine on one quiet line; then what wasn't checked
        order = {"bad": 0, "watch": 1}
        for item in sorted((i for i in result.items if i.verdict in order), key=lambda i: order[i.verdict]):
            self.results_lay.addWidget(ResultRow(item, self._go))
        fine = [i.name for i in result.items if i.verdict == "good"]
        if fine:
            self.results_lay.addWidget(VerdictRow("good", "Fine: " + ", ".join(fine), quiet=True))
        unchecked = [i.name for i in result.items if i.verdict == "info"]
        if unchecked:
            self.results_lay.addWidget(VerdictRow("info", "Not checked: " + ", ".join(unchecked), quiet=True))
        self.results_lay.addWidget(self._hardware_row(result.hardware_summary))
        self.results.show()
        fade_in(self.results)

    @staticmethod
    def _hardware_row(summary: str) -> QWidget:
        """The closing 'Hardware or not?' answer (§53): red when a part needs a repair, otherwise calm."""
        level = "bad" if "Hardware:" in summary else "good" if "Nothing wrong" in summary else "info"
        head, _, rest = summary.partition("? ")
        return VerdictRow(level, head + "?", rest)

    def _go(self, page: str) -> None:
        win = self.window()
        if hasattr(win, "go"):
            win.go(page)

    def _clear_results(self) -> None:
        while self.results_lay.count():
            item = self.results_lay.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        self.results.hide()

    # ------------------------------------------------------------------------------------- internal check
    def start_check(self) -> None:
        self.results.hide()
        self.step_title.hide()
        self._compact(True)
        self.check_btn.setEnabled(False)
        self.checkup_btn.setEnabled(False)
        self.chips_w.hide()
        self.check_status.show()
        self.runner.start()

    def _on_progress(self, text: str) -> None:
        self.check_status.setText(text)

    def _on_failed(self, text: str) -> None:
        self.check_btn.setEnabled(True)
        self.checkup_btn.setEnabled(True)
        self.check_status.setText(text)
        self.chips_w.show()
        self._compact(False)

    def _on_report(self, report) -> None:
        self.check_btn.setEnabled(True)
        self.checkup_btn.setEnabled(True)
        self.done_btn.show()
        self.check_status.setText(report.headline)
        while self.results_lay.count():
            item = self.results_lay.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        for c, d in zip(report.checks, report.diagnoses, strict=False):  # problems keep their explanation + cause
            detail = with_cause(c.detail, d.cause.value, d.line(), c.verdict)
            self.results_lay.addWidget(VerdictRow(c.verdict, f"{c.name}  ·  {c.result}", detail))
        self.results_lay.addWidget(self._hardware_row(report.hardware_summary))
        self.results.show()
        fade_in(self.results)

    def _on_stats(self, st) -> None:
        good = st.rate_hz > 200 and st.dropped == 0
        text = f"Signal {st.rate_hz:.0f} Hz" if good else f"Signal {st.rate_hz:.0f} Hz · {st.dropped} lost"
        if self.chip_link.text() != text:
            self.chip_link.set(text, "good" if good else "watch")

    def on_state(self, s: ControllerState) -> None:
        self._frame = getattr(self, "_frame", 0) + 1
        cal = self._cal
        if cal is not None:
            self.orbit.set_accel(*cal.accel_g(s.accel_raw))
        for side, buf, x, y, pressed in (("left", self._rest_l, s.left_x, s.left_y, s.buttons.l3),
                                         ("right", self._rest_r, s.right_x, s.right_y, s.buttons.r3)):
            if abs(x - 128) < 20 and abs(y - 128) < 20 and not pressed:
                buf.append((x, y))
            else:
                buf.clear()
            if len(buf) >= 60 and self._frame % 15 == 0:
                self._rest_now[side] = analyse_rest(list(buf)).offset_pct
        if len(self._rest_now) == 2:
            worst = max(self._rest_now.values())
            text = "Sticks centred" if worst <= 2.5 else f"Sticks {worst:.0f}% off centre"
            verdict = "good" if worst <= 2.5 else "watch" if worst < 8 else "bad"
            if self.chip_sticks.text() != text:
                self.chip_sticks.set(text, verdict)
            entry = self._calib_entry
            if entry is not None:
                tm = time.localtime(entry.when)
                day = f"{tm.tm_mday} {time.strftime('%b', tm)}"  # no %-d: not supported on Windows
                if entry.kind == "range" or worst <= 2.5:
                    t, v = f"Calibration saved {day}, still holding", "good"
                else:
                    t, v = f"Calibration saved {day}, slipped", "watch"
                if self.chip_calib.text() != t:
                    self.chip_calib.set(t, v)


__all__ = ["DashboardPage", "Qt"]
