"""Help ▸ "Will games see it?" (§45): two plain checks.

  Check this computer   the layers games use, each checked from a separate process the way a game would
                        (diagnostics/system_detect.py), then "press any button" to prove inputs arrive
  Check a game…         pick a game's folder (or .exe / .app): will it work with a DualSense, and if not, what to do
                        (diagnostics/game_support.py). Read-only.
"""

from __future__ import annotations

import json
import sys
import threading

from PySide6.QtCore import QObject, QProcess, Qt, QTimer, Signal
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QVBoxLayout, QWidget

from ..design import Pill, fade_in
from .common import VerdictRow, label

LIVE_S = 12  # "press any button" window
LAYER_ORDER = ("usb", "hid", "sdl", "native")
STATUS_LEVEL = {"good": "good", "watch": "watch", "bad": "bad", "info": "info"}
VERDICT_LEVEL = {"native": "good", "steam": "good", "xinput": "watch", "dinput": "watch", "unknown": "info"}


class _ScanSignals(QObject):
    done = Signal(object)


class GamesCheck(QWidget):
    def __init__(self, hub) -> None:
        super().__init__()
        self.hub = hub
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(label("Plug it in with a cable, then check. Each line is one way games can see it.", "faint",
                            Qt.AlignmentFlag.AlignLeft))
        buttons = QHBoxLayout()
        self.check_btn = Pill("Check this computer")
        self.game_btn = Pill("Check a game…")
        self.game_btn.setObjectName("secondary")
        buttons.addWidget(self.check_btn)
        buttons.addWidget(self.game_btn)
        buttons.addStretch(1)
        lay.addLayout(buttons)
        self.rows = QVBoxLayout()
        self.rows.setSpacing(2)
        lay.addLayout(self.rows)
        self.status = label("", "muted", Qt.AlignmentFlag.AlignLeft)
        lay.addWidget(self.status)
        self.game_rows = QVBoxLayout()
        lay.addLayout(self.game_rows)

        self.check_btn.clicked.connect(self.check_computer)
        self.game_btn.clicked.connect(self.pick_game)
        self._proc: QProcess | None = None
        self._buf = b""
        self._layers: dict[str, dict] = {}
        self._presses: dict[str, str] = {}
        self._scan_sig = _ScanSignals()
        self._scan_sig.done.connect(self._show_game)

    # ------------------------------------------------------------------------------------------ computer
    def check_computer(self) -> None:
        if self._proc is not None:
            return
        self._clear(self.rows)
        self._layers, self._presses, self._buf = {}, {}, b""
        self.status.setText("Checking…")
        self.check_btn.setEnabled(False)
        p = QProcess(self)
        p.setProgram(sys.executable)
        p.setArguments(["-m", "dualsense_health.diagnostics.system_detect", "--live", str(LIVE_S)])
        p.readyReadStandardOutput.connect(self._read)
        p.finished.connect(self._finished)
        self._proc = p
        p.start()
        QTimer.singleShot((LIVE_S + 20) * 1000, self.stop)  # never left hanging

    def stop(self) -> None:
        if self._proc is not None:
            self._proc.kill()

    def _read(self) -> None:
        self._buf += bytes(self._proc.readAllStandardOutput())
        *lines, self._buf = self._buf.split(b"\n")
        for line in lines:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            self.handle(msg)

    def handle(self, msg: dict) -> None:
        """One line from the checker (public so tests can feed it)."""
        if "layer" in msg:
            self._layers[msg["layer"]] = msg
            self._render()
        elif "listening" in msg:
            seen = [m for m in self._layers.values() if m["layer"] in ("sdl", "native") and m["status"] == "good"]
            self.status.setText("Now press any button on the controller…" if seen else
                                "Games can't see it yet: try the tips above, then check again.")
        elif "press" in msg:
            first = msg["press"] not in self._presses
            self._presses[msg["press"]] = msg["button"]
            if first:
                self._render()
            names = {"sdl": "Games (SDL)", "native": "Mac games" if sys.platform == "darwin" else "Xbox games"}
            got = ", ".join(f"{names.get(k, k)} saw {v}" for k, v in self._presses.items())
            self.status.setText(f"Inputs arrive. {got}.")  # every press: the latest button each layer saw
        elif msg.get("done"):
            if not self._presses and any(m["status"] == "good" for k, m in self._layers.items() if k in ("sdl",
                                                                                                        "native")):
                self.status.setText("Seen, but no button press arrived. Press a button during the check, or try "
                                    "another cable.")

    def _render(self) -> None:
        self._clear(self.rows)
        for key in LAYER_ORDER:
            m = self._layers.get(key)
            if m is None:
                continue
            title = m["title"] + (f"  ·  {self._presses[key]} ✓" if key in self._presses else "")
            detail = m["detail"] + (f"\n{m['tip']}" if m.get("tip") else "")
            row = VerdictRow(STATUS_LEVEL.get(m["status"], "info"), title, detail if m["status"] != "good" else "")
            self.rows.addWidget(row)

    def _finished(self, *_a) -> None:
        if self._proc is not None:
            self._read()
            self._proc.deleteLater()
        self._proc = None
        self.check_btn.setEnabled(True)
        if not self._layers:
            self.status.setText("The check couldn't run on this computer.")
        # the checker opened the controller like a game would: put our own trigger/light state back
        if self.hub.ds is not None:
            self.hub.send(self.hub.output)

    # ------------------------------------------------------------------------------------------ game
    def pick_game(self) -> None:
        if sys.platform == "darwin":
            path, _ = QFileDialog.getOpenFileName(self, "Choose a game", "/Applications",
                                                  "Games (*.app *.exe);;All files (*)")
        else:
            path = QFileDialog.getExistingDirectory(self, "Choose the game's folder")
        if path:
            self.scan_game(path)

    def scan_game(self, path: str) -> None:
        self._clear(self.game_rows)
        self.game_rows.addWidget(label("Looking at the game's files…", "muted", Qt.AlignmentFlag.AlignLeft))

        def work() -> None:
            from ...diagnostics.game_support import scan

            try:
                result = scan(path)
            except Exception as exc:  # noqa: BLE001 - a strange folder is a message, not a crash
                result = exc
            self._scan_sig.done.emit(result)

        threading.Thread(target=work, daemon=True).start()

    def _show_game(self, rep) -> None:
        self._clear(self.game_rows)
        if isinstance(rep, Exception):
            self.game_rows.addWidget(label(f"Couldn't read it: {rep}", "muted", Qt.AlignmentFlag.AlignLeft))
            return
        from pathlib import Path

        name = Path(rep.path).name
        detail = rep.detail + (f"\n{rep.tip}" if rep.tip else "")
        row = VerdictRow(VERDICT_LEVEL.get(rep.verdict, "info"), f"{name}: {rep.title}", detail)
        row.setToolTip("\n".join(rep.evidence) or "No controller libraries found.")
        self.game_rows.addWidget(row)
        fade_in(row)
        if rep.evidence:
            self.game_rows.addWidget(label("Found: " + "; ".join(rep.evidence[:4]), "faint",
                                           Qt.AlignmentFlag.AlignLeft))

    # ------------------------------------------------------------------------------------------ util
    @staticmethod
    def _clear(lay) -> None:
        while lay.count():
            w = lay.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
