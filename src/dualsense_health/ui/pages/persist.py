"""After 'Keep permanently': restart the controller (= unplug/replug) and prove the calibration survived."""

from __future__ import annotations

from PySide6.QtCore import QObject, QTimer, Signal

from ...diagnostics.sticks import analyse_circularity, analyse_rest
from ...i18n import tr
from ..hub import ControllerHub

CENTRE_OK_PCT = 1.6  # ~2 counts from 128
REACH_OK = 0.93


class PersistCheck(QObject):
    status = Signal(str)  # progress text for the card
    finished = Signal(bool, str, dict)  # ok, sentence, measurements

    def __init__(self, hub: ControllerHub, kind: str) -> None:
        super().__init__(hub)
        self.hub, self.kind = hub, kind
        self._timeout = QTimer(self)
        self._timeout.setSingleShot(True)
        self._timeout.timeout.connect(lambda: self._done(False, tr(
            "The controller didn't come back after the restart. Unplug and replug it, then run the drift check."), {}))
        self._step = QTimer(self)
        self._step.setSingleShot(True)
        self._wait_move: QTimer | None = None
        self._listening = False
        self._recording = False
        self._over = False

    def start(self) -> None:
        if self.hub.ds is None:
            self._done(False, tr("No controller connected."), {})
            return
        self.hub.connected.connect(self._on_reconnected)
        self._listening = True
        self.status.emit(tr("Restarting the controller to check it stuck…"))
        self._timeout.start(15000)
        self.hub.ds.reboot()

    def _on_reconnected(self, _info) -> None:
        self._unlisten()
        if self._over:
            return
        self._timeout.stop()
        if self.kind == "centre":
            self.status.emit(tr("Back. Thumbs off…"))
            self._step.timeout.connect(self._begin_measure)
            self._step.start(1500)
        else:
            self.status.emit(tr("Back. Circle both sticks along the edge to confirm."))
            self._wait_move = QTimer(self)
            self._waited = 0
            self._wait_move.timeout.connect(self._wait_for_movement)
            self._wait_move.start(100)

    def _wait_for_movement(self) -> None:
        self._waited += 1
        s = self.hub.latest()
        moving = s is not None and max(abs(s.left_x - 128), abs(s.left_y - 128), abs(s.right_x - 128),
                                       abs(s.right_y - 128)) > 60
        if moving:
            self._wait_move.stop()
            self.status.emit(tr("Keep circling…"))
            self.hub.begin_recording()
            self._recording = True
            self._step.timeout.connect(self._measured)
            self._step.start(6000)
        elif self._waited > 450:  # 45 s
            self._wait_move.stop()
            self._done(False, tr("Saved, but the range wasn't re-checked (the sticks weren't circled). Run the range "
                                 "check on this page to confirm."), {})

    def _begin_measure(self) -> None:
        self._step.timeout.disconnect(self._begin_measure)
        self.hub.begin_recording()
        self._recording = True
        self._step.timeout.connect(self._measured)
        self._step.start(3000 if self.kind == "centre" else 6000)

    def _measured(self) -> None:
        self._step.timeout.disconnect(self._measured)
        samples = self.hub.end_recording()
        self._recording = False
        if not samples:
            self._done(False, tr("No data after the restart."), {})
            return
        if self.kind == "centre":
            left = analyse_rest([(s.left_x, s.left_y) for s in samples])
            right = analyse_rest([(s.right_x, s.right_y) for s in samples])
            ok = left.offset_pct <= CENTRE_OK_PCT and right.offset_pct <= CENTRE_OK_PCT
            data = {"left": [round(left.mean_x, 1), round(left.mean_y, 1)],
                    "right": [round(right.mean_x, 1), round(right.mean_y, 1)]}
            msg = (tr("Still calibrated after a restart. It's the controller's default now.") if ok else
                   tr("After the restart the sticks are {left:.1f}% / {right:.1f}% off centre. "
                      "The save may not have stuck: calibrate and keep it again.",
                      left=left.offset_pct, right=right.offset_pct))
        else:
            reach = {sd: min((r for r in analyse_circularity([(getattr(s, f"{sd}_x"), getattr(s, f"{sd}_y"))
                                                              for s in samples]).sector_radius if r > 0), default=0)
                     for sd in ("left", "right")}
            ok = all(v >= REACH_OK for v in reach.values())
            data = {sd: round(v * 100) for sd, v in reach.items()}
            msg = (tr("Still calibrated after a restart: weakest reach left {left}%, right {right}%.",
                      left=data["left"], right=data["right"])
                   if ok else tr("After the restart the weakest reach is left {left}%, right {right}%. "
                                 "If you circled the full edge, the save may not have stuck: calibrate and keep it "
                                 "again.", left=data["left"], right=data["right"]))
        self._done(ok, msg, data)

    def _unlisten(self) -> None:
        if self._listening:
            self._listening = False
            self.hub.connected.disconnect(self._on_reconnected)

    def _done(self, ok: bool, msg: str, data: dict) -> None:
        """Exactly once: a late reconnect after the timeout never starts a second measurement."""
        if self._over:
            return
        self._over = True
        self._unlisten()
        self._timeout.stop()
        self._step.stop()
        if self._wait_move is not None:
            self._wait_move.stop()
        if self._recording:
            self._recording = False
            self.hub.end_recording()
        self.finished.emit(ok, msg, data)
        self.deleteLater()
