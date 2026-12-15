"""Overview: the controller is the only hero. Three quiet chips underneath say whether anything needs attention.
"Check internals" runs the internal health check (§39) and lists its results in place of the chips.

In the Lite edition (edition.py) there is no 3D controller and no Overview: the same page is "Checkup", the chips and
the two buttons without the hero above them (a stand-in object answers for the hero, ui/lite_hero.py)."""

from __future__ import annotations

import time
from collections import deque

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget

from ... import edition, i18n
from ...diagnostics import cause as cz
from ...diagnostics import checkup as cu
from ...diagnostics.sticks import analyse_rest
from ...i18n import fmt_datetime, tr
from ...protocol.input_report import ControllerState
from ...storage import calibration_log
from ..checkup import CheckupRunner
from ..design import Chip, Pill, StepDots, fade_in
from ..hub import ControllerHub, ControllerInfo
from ..internal_check import InternalCheckRunner
from .common import VerdictRow, actions_bar, label


def make_hero(hub):
    """The 3D controller (full edition) or its stand-in (Lite). hero3d is imported only when it is used, so a Lite build
    never loads it, nor the 3D viewer behind it."""
    if edition.lite():
        from ..lite_hero import NoHero

        return NoHero(hub)
    from ..widgets.hero3d import ControllerHero

    return ControllerHero(hub)


FAIL_NOTE_MS = 6000  # a one-off message fades back to the chips (brief rule 4)
STATUS_H = 84  # the chips and the check's words share this slot under the hero


def with_cause(detail: str, cause: str, note: str, verdict: str) -> str:
    """A problem's explanation, led by what kind of problem it is (§53): 'Hardware: <explanation>'. When the test
    has no explanation of its own, the cause's (why + what to do) stands in. Healthy rows stay as they are."""
    if verdict not in ("watch", "bad") or not cause or cause == "none":
        return detail
    if not detail:
        return note
    label = cz.LABEL[cz.Cause(cause)]
    if detail[:2] != detail[:2].upper() and i18n.current() == i18n.DEFAULT:
        detail = detail[0].lower() + detail[1:]  # English only: the explanation runs on from the label (not for German)
    return tr("{label}: {detail}", label=label, detail=detail)


class ResultRow(QWidget):
    """One checkup result; problems carry a quiet 'Open <page>' that leads straight to the fix."""

    def __init__(self, item, go) -> None:
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        detail = with_cause(item.detail, getattr(item, "cause", ""), getattr(item, "cause_note", ""),
                            item.verdict)
        title = tr("{name}  ·  {result}", name=item.name, result=item.result)
        lay.addWidget(VerdictRow(item.verdict, title, detail), 1)
        if item.fix_page:
            b = Pill(tr("Open {page}", page=tr(item.fix_page)))
            b.setObjectName("secondary")
            b.clicked.connect(lambda _c=False, p=item.fix_page: go(p))
            lay.addWidget(b, 0, Qt.AlignmentFlag.AlignTop)


class DashboardPage(QWidget):
    def controller_busy(self) -> bool:
        """The Checkup's button and stick steps read every press: controller navigation pauses (§48)."""
        return bool(self.checkup.running or self.runner.running)

    def __init__(self, hub: ControllerHub) -> None:
        super().__init__()
        self.hub = hub  # the transport decides what a healthy report rate is (_on_stats)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 10, 0, 10)
        lay.setSpacing(12)
        # the live 3D DualSense with its colour swatches; the 2D orbit stands in until it has drawn (or for good if
        # 3D is unavailable)
        self.hero = make_hero(hub)
        self.orbit = self.hero.orbit
        if isinstance(self.hero, QWidget):
            lay.addWidget(self.hero, 1)
        else:  # Lite: the chips and the check sit in the middle of a quiet page, with one line saying what it is for
            lay.addStretch(2)
            lead = label(tr("A health summary of your controller. Checkup runs everything in one guided minute; "
                            "Internals only takes about 5 seconds."), "muted")
            lead.setWordWrap(True)
            lead.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
            lead.setMaximumWidth(560)
            lead_row = QHBoxLayout()
            lead_row.addStretch(1)
            lead_row.addWidget(lead)
            lead_row.addStretch(1)
            lay.addLayout(lead_row)

        chips = QHBoxLayout()
        chips.setSpacing(36)
        chips.addStretch(1)
        self.chip_sticks = Chip(tr("Sticks"), "", target="Sticks")
        self.chip_calib = Chip("", "", target="Sticks")
        self.chip_link = Chip("", "", target="Help")
        for c in (self.chip_sticks, self.chip_calib, self.chip_link):
            chips.addWidget(c)
            c.clicked.connect(lambda c=c: self.window().go(c.target))  # a finding has a path (UX audit P2-20)
        chips.addStretch(1)
        self.chips_w = QWidget()
        self.chips_w.setLayout(chips)

        # checkup / internal check: the step, a live line, progress dots, then the grade and one row per result.
        # The chips and this block share ONE slot of fixed height under the hero, so starting a Checkup swaps the
        # words in place and the hero does not re-flow (UX explore #18).
        self.step_title = label("", "instruction")
        self.step_title.hide()
        self.check_status = label("", "muted")
        self.check_status.setWordWrap(True)
        self.check_status.hide()
        for w in (self.step_title, self.check_status):  # text lines take their height
            w.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        dots_row = QHBoxLayout()
        dots_row.addStretch(1)
        self.dots = StepDots(len(cu.STEPS))
        self.dots.hide()
        dots_row.addWidget(self.dots)
        dots_row.addStretch(1)
        check_block = QWidget()
        cb = QVBoxLayout(check_block)
        cb.setContentsMargins(0, 0, 0, 0)
        cb.setSpacing(6)
        cb.addWidget(self.step_title)
        cb.addWidget(self.check_status)
        cb.addLayout(dots_row)
        cb.addStretch(1)
        chips_top = QWidget()
        ct = QVBoxLayout(chips_top)
        ct.setContentsMargins(0, 0, 0, 0)
        ct.addWidget(self.chips_w)
        ct.addStretch(1)
        self.status_stack = QStackedWidget()
        self.status_stack.setFixedHeight(STATUS_H)
        self.status_stack.addWidget(chips_top)
        self.status_stack.addWidget(check_block)
        lay.addWidget(self.status_stack)
        self.results = QWidget()
        self.results.setFixedWidth(620)  # a centred block: a result row and its "Open …" button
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
        if not isinstance(self.hero, QWidget):
            lay.addStretch(3)

        self.check_btn = Pill(tr("Internals only"))
        self.check_btn.setObjectName("secondary")
        self.check_btn.setToolTip(tr("About 5 seconds. Leave the controller still on a table. Nothing is saved to it."))
        self.skip_btn = Pill(tr("Skip step"))
        self.skip_btn.setObjectName("secondary")
        self.skip_btn.hide()
        self.checkup_btn = Pill(tr("Checkup"))
        self.checkup_btn.setToolTip(tr("Internals, drift, vibration, trigger motors, sticks, buttons and triggers in "
                                       "one guided minute, ending in a single grade."))
        self.done_btn = Pill(tr("Done"))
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

    def set_reduced_motion(self, on: bool) -> None:
        self.hero.set_reduced_motion(on)

    # compatibility for older tests: the old dashboard had a "Saved calibration" label
    @property
    def calib(self):
        return self.chip_calib

    def on_connected(self, info: ControllerInfo) -> None:
        self._calib_entry = calibration_log.last_permanent(info.mac)
        self._cal = info.calibration
        self._rest_now = {}
        self.chip_calib.set(tr("No saved calibration") if self._calib_entry is None else tr("Calibration checking"), "")

    def on_disconnected(self, _reason: str) -> None:
        for c in (self.chip_sticks, self.chip_calib, self.chip_link):
            c.set("", "")

    # ------------------------------------------------------------------------------------- checkup
    def _compact(self, on: bool) -> None:
        """While a check runs or its results show, the orbit steps back so the results have the room."""
        self.hero.set_compact(on)

    def _show_status(self, checking: bool) -> None:
        """Chips (idle) or the check's words, in the same fixed slot."""
        self.status_stack.setCurrentIndex(1 if checking else 0)

    def close_results(self) -> None:
        self._clear_results()
        self.step_title.hide()
        self.check_status.hide()
        self.done_btn.hide()
        self._show_status(False)
        self._compact(False)

    def hideEvent(self, e) -> None:  # noqa: N802
        self.checkup.end_cue()  # leaving Overview puts the light back (the Checkup's optional light cues)
        super().hideEvent(e)

    def _checkup_clicked(self) -> None:
        if self.checkup.running:
            self.checkup.stop()
            return
        self._clear_results()
        self.done_btn.hide()  # the hero keeps its size while the steps run; it only gives way for the results
        self.step_title.setStyleSheet("")
        self._show_status(True)
        self.check_btn.setEnabled(False)
        self.checkup_btn.setText(tr("Stop"))
        self.checkup_btn.setObjectName("secondary")
        self.step_title.show()
        self.check_status.show()
        self.dots.show()
        self.checkup.start()

    def _on_step(self, index: int, title: str, text: str) -> None:
        from ...diagnostics import checkup as cu

        self.dots.set(index, len(cu.STEPS))
        self.step_title.setText(text)
        self.check_status.setText(tr("{step} of {total}  ·  {title}", step=index + 1, total=len(cu.STEPS), title=title))
        self.skip_btn.setVisible(cu.STEPS[index][3])  # hands-on steps can be skipped
        fade_in(self.step_title)

    def _end_checkup_ui(self) -> None:
        self.check_btn.setEnabled(True)
        self.checkup_btn.setText(tr("Checkup"))
        self.checkup_btn.setObjectName("")
        self.checkup_btn.update()
        self.skip_btn.hide()
        self.dots.hide()

    def _note_failure(self, text: str) -> None:
        """A one-off message ("Stopped: …") takes the chips' slot, then the chips come back by themselves."""
        self.step_title.hide()
        self.dots.hide()
        self.check_status.show()
        self.check_status.setText(text)
        self._show_status(True)
        self._compact(False)
        QTimer.singleShot(FAIL_NOTE_MS, self._restore_chips)

    def _restore_chips(self) -> None:
        busy = self.checkup.running or self.runner.running
        if not busy and not self.results.isVisible() and not self.done_btn.isVisible():
            self._show_status(False)

    def _on_checkup_failed(self, text: str) -> None:
        self._end_checkup_ui()
        self._note_failure(text)

    def _on_checkup(self, result) -> None:
        self._end_checkup_ui()
        skipped = sum(1 for i in result.items if i.verdict == "info")
        self.step_title.setText(tr("Grade {grade} · {n} skipped", grade=result.grade, n=skipped) if skipped
                                else tr("Grade {grade}", grade=result.grade))
        self.step_title.setStyleSheet("font-size: 34px; font-weight: 300;")
        self._compact(True)  # the results need room: the hero steps back now, once
        self.done_btn.show()
        self._show_status(True)
        self.step_title.show()
        self.check_status.show()
        self.check_status.setText(result.lead)  # "skipped" is in the grade
        self._clear_results()
        # problems first (each with its way to the fix); everything fine on one quiet line; then what wasn't checked
        order = {"bad": 0, "watch": 1}
        for item in sorted((i for i in result.items if i.verdict in order), key=lambda i: order[i.verdict]):
            self.results_lay.addWidget(ResultRow(item, self._go))
        # one short line per group; the names are in the tooltip (a run-on list of nine names wrapped raggedly)
        fine = [i.name for i in result.items if i.verdict == "good"]
        if fine:
            row = VerdictRow("good", tr("{n} fine", n=len(fine)), quiet=True)
            row.setToolTip(", ".join(fine))
            self.results_lay.addWidget(row)
        unchecked = [i.name for i in result.items if i.verdict == "info"]
        if unchecked:
            row = VerdictRow("info", tr("{n} skipped", n=len(unchecked)), quiet=True)
            row.setToolTip(tr("Not checked: {names}", names=", ".join(unchecked)))
            self.results_lay.addWidget(row)
        causes = [cz.Cause(i.cause) if i.cause else (cz.Cause.NONE if i.verdict == "good" else cz.Cause.UNSURE)
                  for i in result.items]  # the same reading as Checkup.hardware_summary
        self.results_lay.addWidget(self._hardware_row(result.hardware_summary, causes))
        self.results.show()
        fade_in(self.results)

    @staticmethod
    def _hardware_row(summary: str, causes: list) -> QWidget:
        """The closing 'Hardware or not?' answer (§53): red when a part needs a repair, otherwise calm. The level
        comes from the causes, never from the words (they are translated)."""
        flagged = (cz.Cause.HARDWARE, cz.Cause.FIXABLE, cz.Cause.SETUP, cz.Cause.UNSURE)
        level = ("bad" if cz.Cause.HARDWARE in causes else "good" if not any(c in flagged for c in causes)
                 else "info")
        head = tr("Hardware or not?")
        if summary.startswith(head):
            rest = summary[len(head):].strip()
        else:
            head, _, rest = summary.partition("? ")
            head += "?"
        return VerdictRow(level, head, rest)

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
        self.check_btn.setEnabled(False)
        self.checkup_btn.setEnabled(False)
        self._show_status(True)
        self.check_status.show()
        self.runner.start()

    def _on_progress(self, text: str) -> None:
        self.check_status.setText(text)

    def _on_failed(self, text: str) -> None:
        self.check_btn.setEnabled(True)
        self.checkup_btn.setEnabled(True)
        self._note_failure(text)

    def _on_report(self, report) -> None:
        self.check_btn.setEnabled(True)
        self.checkup_btn.setEnabled(True)
        self.done_btn.show()
        self._compact(True)  # the results need room: the hero steps back now, once (not while the check runs)
        self.check_status.setText(report.headline)
        while self.results_lay.count():
            item = self.results_lay.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        for c, d in zip(report.checks, report.diagnoses, strict=False):  # problems keep their explanation + cause
            detail = with_cause(c.detail, d.cause.value, d.line(), c.verdict)
            self.results_lay.addWidget(VerdictRow(c.verdict, tr("{name}  ·  {result}", name=c.name, result=c.result),
                                                  detail))
        self.results_lay.addWidget(self._hardware_row(report.hardware_summary, [d.cause for d in report.diagnoses]))
        self.results.show()
        fade_in(self.results)

    def _on_stats(self, st) -> None:
        """A calm number (owner, 2026-12-13: "values like Hz keep blinking"): the report rate is smoothed over a few
        seconds, rounded to a step (10 Hz from 100 up, 5 below), and the chip only changes when that rounded value
        moves, at most every 2 s. A state change (lost reports appear) shows at once."""
        now = time.monotonic()
        prev = getattr(self, "_rate_ema", None)
        self._rate_ema = st.rate_hz if prev is None or st.rate_hz <= 0 else prev + (st.rate_hz - prev) * 0.08
        rate = self._rate_ema
        step = 10 if rate >= 100 else 5
        shown = int(round(rate / step) * step)
        info = getattr(self.hub, "info", None)
        bluetooth = info is not None and info.transport_name == "Bluetooth"
        good = rate > (40 if bluetooth else 200) and st.dropped == 0
        last_shown, last_at = getattr(self, "_rate_shown", (None, 0.0))
        changed_state = self.chip_link.verdict != ("good" if good else "watch")
        if shown != last_shown and (now - last_at >= 2.0 or last_shown is None) or changed_state:
            self._rate_shown = (shown, now)
            text = (tr("Signal {hz} Hz", hz=shown) if good
                    else tr("Signal {hz} Hz · {dropped} lost", hz=shown, dropped=st.dropped))
            if self.chip_link.text() != text:
                self.chip_link.set(text, "good" if good else "watch")

    def on_state(self, s: ControllerState) -> None:
        self._frame = getattr(self, "_frame", 0) + 1
        cal = self._cal
        if cal is not None:
            self.hero.set_accel(*cal.accel_g(s.accel_raw))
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
            text = tr("Sticks centred") if worst <= 2.5 else tr("Sticks {pct:.0f}% off centre", pct=worst)
            verdict = "good" if worst <= 2.5 else "watch" if worst < 8 else "bad"
            if self.chip_sticks.text() != text:
                self.chip_sticks.set(text, verdict)
            entry = self._calib_entry
            if entry is not None:
                day = fmt_datetime(entry.when, "d MMM")  # month name in the language; no %-d (not on Windows)
                if entry.kind == "range" or worst <= 2.5:
                    t, v = tr("Calibration saved {day}, still holding", day=day), "good"
                else:
                    t, v = tr("Calibration saved {day}, slipped", day=day), "watch"
                if self.chip_calib.text() != t:
                    self.chip_calib.set(t, v)


__all__ = ["DashboardPage", "Qt"]
