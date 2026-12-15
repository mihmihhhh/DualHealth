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

from PySide6.QtCore import QObject, QProcess, QPropertyAnimation, Qt, QTimer, Signal
from PySide6.QtWidgets import QFileDialog, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ... import launch
from ...i18n import tr
from ..design import EASE, FlowLayout, Pill, fade_in
from .common import VerdictDot, prose, prose_html

LIVE_S = 12  # "press any button" window
LAYER_ORDER = ("usb", "hid", "sdl", "native")
STATUS_LEVEL = {"good": "good", "watch": "watch", "bad": "bad", "info": "info"}
VERDICT_LEVEL = {"native": "good", "steam": "good", "xinput": "watch", "dinput": "watch", "unknown": "info"}
# The state is said in words as well as colour (UX audit P2-14): same four words on every page.
STATE_WORD = {"good": tr("Good"), "watch": tr("Worth a look"), "bad": tr("Needs attention"),
              "info": tr("Info")}  # sentence case
# Help text. The app font (Hind) already carries generous leading: at common.PROSE_LINE's 150 % a wrapped line sits
# ~2.4 em from the last, so a paragraph gap no longer reads as a gap. 105 % is a calm ~1.7 em, and the paragraph gap
# is clearly larger than the line gap (owner readability request, 2026-12-13).
HELP_LINE = 105
HELP_GAP = 14
FLASH_MS = 6000  # a one-off message stays this long, then fades (brief rule 4)


def set_help_prose(lab: QLabel, text: str) -> None:
    """common.set_prose with Help's line height and paragraph gap."""
    lab.setText(prose_html(text, HELP_LINE, HELP_GAP) if text else "")
    lab.setAccessibleDescription(text)


def help_prose(text: str = "", name: str = "muted", width: int = 560) -> QLabel:
    """common.prose with Help's spacing: running text in the reading measure, steps and paragraphs set apart."""
    lab = prose("", name, width)
    set_help_prose(lab, text)
    return lab


def flash(lab: QLabel, text: str, ms: int = FLASH_MS) -> None:
    """Show a one-off message in a prose label and let it fade away, so an error never stays as a permanent line.
    Only the opacity animates: the label keeps its place, so nothing around it jumps."""
    stop_flash(lab)
    set_help_prose(lab, text)
    timer = QTimer(lab)
    timer.setSingleShot(True)
    timer.timeout.connect(lambda: _fade_text(lab))
    lab._flash_timer = timer  # type: ignore[attr-defined]
    timer.start(ms)


def stop_flash(lab: QLabel) -> None:
    timer = getattr(lab, "_flash_timer", None)
    if timer is not None:
        timer.stop()
        lab._flash_timer = None  # type: ignore[attr-defined]
    anim = getattr(lab, "_flash_anim", None)
    if anim is not None:
        anim.stop()
        lab._flash_anim = None  # type: ignore[attr-defined]
    lab.setGraphicsEffect(None)


def _fade_text(lab: QLabel) -> None:
    eff = QGraphicsOpacityEffect(lab)
    lab.setGraphicsEffect(eff)
    anim = QPropertyAnimation(eff, b"opacity", lab, duration=400, startValue=1.0, endValue=0.0, easingCurve=EASE)

    def done() -> None:
        set_help_prose(lab, "")
        lab.setGraphicsEffect(None)

    anim.finished.connect(done)
    lab._flash_anim = anim  # type: ignore[attr-defined]
    anim.start()


class StateRow(QWidget):
    """One check: dot, name, the state in words, and (when something needs a look) the detail as short paragraphs and
    numbered steps. The state is never colour alone (UX audit P2-14); a long detail is never a wall of text."""

    def __init__(self, level: str, title: str, detail: str = "", tooltip: str = "") -> None:
        super().__init__()
        self.level = level
        word = STATE_WORD.get(level, STATE_WORD["info"])
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 6, 0, 6)
        lay.setSpacing(10)
        lay.addWidget(VerdictDot(level), 0, Qt.AlignmentFlag.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(6)
        head = QHBoxLayout()
        head.setSpacing(10)
        self.title = QLabel(title)  # names are short: they stay on one line, the detail below wraps
        f = self.title.font()
        f.setPixelSize(14)
        f.setWeight(f.Weight.Medium)
        self.title.setFont(f)
        self.word = QLabel(word)
        self.word.setObjectName("faint")
        head.addWidget(self.title, 0, Qt.AlignmentFlag.AlignTop)
        head.addWidget(self.word, 0, Qt.AlignmentFlag.AlignTop)
        head.addStretch(1)
        col.addLayout(head)
        self.detail = None
        if detail:
            self.detail = help_prose(detail, "muted", 560)
            col.addWidget(self.detail)
        lay.addLayout(col, 1)
        self.setAccessibleName(tr("{title}, {word}", title=title, word=word))
        if tooltip:
            self.setToolTip(tooltip)


class _ScanSignals(QObject):
    done = Signal(object)


class GamesCheck(QWidget):
    def __init__(self, hub) -> None:
        super().__init__()
        self.hub = hub
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        lay.addWidget(help_prose(tr("Plug the controller in with a cable, then check. Each line below is one way "
                                    "games can see it."), "faint", 560))
        buttons = FlowLayout(spacing=8)  # wraps under the first when a language's labels are wider than the column
        self.check_btn = Pill(tr("Check this computer"))
        self.game_btn = Pill(tr("Check a game…"))
        self.game_btn.setObjectName("secondary")
        buttons.addWidget(self.check_btn)
        buttons.addWidget(self.game_btn)
        lay.addLayout(buttons)
        self.rows = QVBoxLayout()
        self.rows.setSpacing(4)
        lay.addLayout(self.rows)
        self.status = help_prose("", "muted", 560)
        lay.addWidget(self.status)
        self.game_rows = QVBoxLayout()
        self.game_rows.setSpacing(6)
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
        stop_flash(self.status)
        set_help_prose(self.status, tr("Checking…"))
        self.check_btn.setEnabled(False)
        p = QProcess(self)
        cmd = launch.child_command(launch.GAMES_CHECK, "--live", str(LIVE_S))  # `-m …` from source, a switch frozen
        p.setProgram(cmd[0])
        p.setArguments(cmd[1:])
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
            set_help_prose(self.status, tr("Now press any button on the controller…") if seen else
                           tr("Games can't see it yet.") + "\n\n" + tr("Try the tips above, then check again."))
        elif "press" in msg:
            first = msg["press"] not in self._presses
            self._presses[msg["press"]] = msg["button"]
            if first:
                self._render()
            names = {"sdl": tr("Games (SDL)"),
                     "native": tr("Mac games") if sys.platform == "darwin" else tr("Xbox games")}
            got = ", ".join(tr("{layer} saw {button}", layer=names.get(k, k), button=v)
                            for k, v in self._presses.items())
            set_help_prose(self.status, tr("Inputs arrive. {got}.", got=got))  # every press: latest button per layer
        elif msg.get("done"):
            if not self._presses and any(m["status"] == "good" for k, m in self._layers.items() if k in ("sdl",
                                                                                                        "native")):
                set_help_prose(self.status, tr("Games can see it, but no button press arrived.") + "\n\n"
                               + tr("Press a button during the check, or try another cable."))

    def _render(self) -> None:
        self._clear(self.rows)
        for key in LAYER_ORDER:
            m = self._layers.get(key)
            if m is None:
                continue
            title = (tr("{title}  ·  {button} ✓", title=m["title"], button=self._presses[key]) if key in self._presses
                     else m["title"])
            detail = m["detail"] + (f"\n\n{m['tip']}" if m.get("tip") else "")  # the tip is its own paragraph
            self.rows.addWidget(StateRow(STATUS_LEVEL.get(m["status"], "info"), title,
                                         detail if m["status"] != "good" else ""))

    def _finished(self, *_a) -> None:
        if self._proc is not None:
            self._read()
            self._proc.deleteLater()
        self._proc = None
        self.check_btn.setEnabled(True)
        if not self._layers:
            flash(self.status, tr("The check couldn't run on this computer."))
        # the checker opened the controller like a game would: put our own trigger/light state back
        if self.hub.ds is not None:
            self.hub.send(self.hub.output)

    # ------------------------------------------------------------------------------------------ game
    def pick_game(self) -> None:
        if sys.platform == "darwin":
            path, _ = QFileDialog.getOpenFileName(self, tr("Choose a game"), "/Applications",
                                                  f"{tr('Games')} (*.app *.exe);;{tr('All files')} (*)")
        else:
            path = QFileDialog.getExistingDirectory(self, tr("Choose the game's folder"))
        if path:
            self.scan_game(path)

    def scan_game(self, path: str) -> None:
        self._clear(self.game_rows)
        self.game_rows.addWidget(help_prose(tr("Looking at the game's files…"), "muted", 560))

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
            note = help_prose("", "muted", 560)
            self.game_rows.addWidget(note)
            flash(note, tr("Couldn't read that game: {error}", error=str(rep)))
            return
        from pathlib import Path

        name = Path(rep.path).name
        detail = rep.detail + (f"\n\n{rep.tip}" if rep.tip else "")
        if getattr(rep, "advice", ""):  # Windows: the Xbox translator and HidHide for this game (§90)
            detail += f"\n\n{rep.advice}"
        row = StateRow(VERDICT_LEVEL.get(rep.verdict, "info"), tr("{name}: {title}", name=name, title=rep.title),
                       detail, "\n".join(rep.evidence) or tr("No controller libraries found."))
        self.game_rows.addWidget(row)
        fade_in(row)
        if rep.evidence:
            self.game_rows.addWidget(help_prose(tr("Found: {list}", list="; ".join(rep.evidence[:4])), "faint", 560))

    # ------------------------------------------------------------------------------------------ util
    @staticmethod
    def _clear(lay) -> None:
        while lay.count():
            w = lay.takeAt(0).widget()
            if w is not None:
                w.hide()
                w.deleteLater()
