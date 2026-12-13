"""Help ▸ Questions ▸ "USB or Bluetooth?" (§47, §50): what works on Mac and Windows, over USB and Bluetooth, with the
column for this computer and connection highlighted, plus a live line for the controller in use.

Mac values measured on the owner's controller (2026-12-12): USB 250 reports/s, ~11 ms command response; Bluetooth
~65 reports/s, ~30 ms; Bluetooth output link ~5 KB/s, so HD haptics play slightly patchy;
speaker audio in report 0x39 plays clearly since the encoder fix (§54).
Windows columns hold only what has been measured on Windows (PROJECT_NOTES §70 onwards); the rest says "to be
measured". Windows 10, owner's PC (2026-12-13): USB 262 reports/s (tools/platform_check.py).
"""

from __future__ import annotations

import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QLabel, QVBoxLayout, QWidget

from ...protocol.constants import Transport
from .common import label
from .games_check import help_prose, set_help_prose

YES, NO, TODO = "✓", "—", "to be measured"
COLUMNS = ("Mac · USB", "Mac · Bluetooth", "Windows · USB", "Windows · Bluetooth")
ROWS = (  # what, then one value per column
    ("Buttons, sticks, triggers, motion", YES, YES, TODO, TODO),
    ("Vibration and adaptive triggers", YES, YES, TODO, TODO),
    ("Light bar, player lights, mute light", YES, YES, TODO, TODO),
    ("Health check and Checkup", YES, YES, TODO, TODO),
    ("Calibrate (fine-tune, from flicks)", YES, YES, TODO, TODO),
    ("Keep a calibration permanently", YES, "cable", TODO, "cable"),
    ("HD haptics", YES, "✓ patchy", TODO, TODO),
    ("Speaker, headphones, microphone", YES, "speaker: tested once", TODO, TODO),
    ("Charges while you play", YES, NO, YES, NO),
    ("Updates a second (measured)", "250", "~65", "~260", TODO),  # Windows 10 USB: 262/s (§70)
)
QUIET = (NO, TODO, "cable", "experimental", "✓ patchy")


def notes_text(platform: str = sys.platform) -> str:
    """The notes under the table, true for the computer it's read on (the Mac's wording stays on the Mac)."""
    usb = ("USB is the best connection: more updates a second, faster answers, full HD haptics and sound. It is also "
           "the one to use for keeping a calibration. Bluetooth is fine for everything else.\n\n")
    if platform == "darwin":
        return usb + ("Over Bluetooth this Mac sends the controller only a little data a second, so HD haptics are "
                      "slightly patchy. The speaker plays, but the app's sound tests use the cable.\n\n"
                      "Windows is tested next.")
    if platform == "win32":
        return usb + ("On Windows, a column fills in as each part is measured; \"to be measured\" means not yet. "
                      "On a Mac, Bluetooth carries only a little data a second, so HD haptics are slightly patchy "
                      "there.")
    return usb + "This table covers Mac and Windows; other systems haven't been measured."


class ConnectionCompare(QWidget):
    def __init__(self, hub) -> None:
        super().__init__()
        self.hub = hub
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        self.live = help_prose("", "muted", 560)
        lay.addWidget(self.live)
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(6)
        self.heads: list[QLabel] = []
        grid.addWidget(label("", "faint"), 0, 0)
        for col, text in enumerate(COLUMNS, start=1):
            h = label(text, "faint", Qt.AlignmentFlag.AlignCenter)
            h.setWordWrap(True)
            grid.addWidget(h, 0, col)
            self.heads.append(h)
        self.cells: list[list[QLabel]] = []
        for row, (what, *values) in enumerate(ROWS, start=1):
            grid.addWidget(label(what, "", Qt.AlignmentFlag.AlignLeft), row, 0)
            line = []
            for col, v in enumerate(values, start=1):
                cell = QLabel(v)
                cell.setAlignment(Qt.AlignmentFlag.AlignCenter)
                cell.setObjectName("muted" if v in QUIET else "")
                grid.addWidget(cell, row, col)
                line.append(cell)
            self.cells.append(line)
        grid.setColumnStretch(0, 1)
        lay.addLayout(grid)
        lay.addWidget(help_prose(notes_text(), "faint", 560))
        self._rate = 0.0
        hub.stats.connect(self._on_stats)
        hub.connected.connect(lambda _i: self._reset_rate())
        hub.disconnected.connect(lambda _r: self._reset_rate())
        self.refresh()

    def _reset_rate(self) -> None:
        """A new connection measures afresh: never show the old link's rate (250 from USB on a Bluetooth link)."""
        self._rate = 0.0
        self.refresh()

    def _on_stats(self, st) -> None:
        self._rate = getattr(st, "rate_hz", 0.0)
        if self.isVisible():
            self.refresh()

    def active_column(self) -> int | None:
        """0..3 for the column matching this computer and the controller's connection, or None."""
        ds = self.hub.ds
        if ds is None:
            return None
        system = 0 if sys.platform == "darwin" else 2 if sys.platform == "win32" else None
        if system is None:
            return None
        return system + (1 if ds.transport is Transport.BLUETOOTH else 0)

    def refresh(self) -> None:
        ds = self.hub.ds
        if ds is None:
            set_help_prose(self.live, "No controller connected.")
        else:
            bt = ds.transport is Transport.BLUETOOTH
            rate = f"{self._rate:.0f} updates a second" if self._rate else "measuring…"
            where = "Mac" if sys.platform == "darwin" else "Windows" if sys.platform == "win32" else "this computer"
            set_help_prose(self.live, f"Now: {where} · {'Bluetooth' if bt else 'USB'} · {rate}")
        active = self.active_column()
        for i, h in enumerate(self.heads):
            name = "" if i == active else "faint"
            if h.objectName() != name:
                h.setObjectName(name)
                h.style().unpolish(h)
                h.style().polish(h)
