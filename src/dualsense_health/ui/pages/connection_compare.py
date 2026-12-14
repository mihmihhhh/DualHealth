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

from ...i18n import mark, tr
from ...protocol.constants import Transport
from .common import label
from .games_check import help_prose, set_help_prose

YES, NO, TODO = "✓", "—", mark("to be measured")
COLUMNS = ("Mac · USB", "Mac · Bluetooth", "Windows · USB", "Windows · Bluetooth")  # product names only: no tr()
ROWS = (  # what, then one value per column; row names and words are English ids, shown through tr()
    (mark("Buttons, sticks, motion"), YES, YES, TODO, TODO),
    (mark("Vibration and triggers"), YES, YES, TODO, TODO),
    (mark("Lights"), YES, YES, TODO, TODO),
    (mark("Health check, Checkup"), YES, YES, TODO, TODO),
    (mark("Calibrate"), YES, YES, TODO, TODO),
    (mark("Keep a calibration"), YES, mark("cable"), TODO, mark("cable")),
    (mark("HD haptics"), YES, mark("✓ patchy"), TODO, TODO),
    (mark("Speaker and mic"), YES, mark("speaker: tested once"), TODO, TODO),
    (mark("Charges while you play"), YES, NO, YES, NO),
    (mark("Updates a second"), "250", "~65", "250", "~690"),  # measured (§78, §81): Windows BT link is faster
)
QUIET = (NO, TODO, "cable", "experimental", "✓ patchy")


def notes_text(platform: str = sys.platform) -> str:
    """The notes under the table, true for the computer it's read on (the Mac's wording stays on the Mac)."""
    usb = tr("USB is the best connection: more updates a second, faster answers, full HD haptics and sound. It is also "
             "the one to use for keeping a calibration. Bluetooth is fine for everything else.") + "\n\n"
    if platform == "darwin":
        return usb + tr("Over Bluetooth this Mac sends the controller only a little data a second, so HD haptics are "
                        "slightly patchy. The speaker plays, but the app's sound tests use the cable.") + (
            "\n\n" + tr("Windows is tested next."))
    if platform == "win32":
        return usb + tr("On Windows, a column fills in as each part is measured; \"{todo}\" means not yet. "
                        "On a Mac, Bluetooth carries only a little data a second, so HD haptics are slightly patchy "
                        "there.", todo=tr(TODO))
    return usb + tr("This table covers Mac and Windows; other systems haven't been measured.")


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
        grid.setVerticalSpacing(4)
        self.heads: list[QLabel] = []
        grid.addWidget(label("", "faint"), 0, 0)
        for col, text in enumerate(COLUMNS, start=1):
            h = label(text, "faint", Qt.AlignmentFlag.AlignCenter)
            h.setWordWrap(True)
            grid.addWidget(h, 0, col)
            self.heads.append(h)
        self.cells: list[list[QLabel]] = []
        for row, (what, *values) in enumerate(ROWS, start=1):
            grid.addWidget(label(tr(what), "", Qt.AlignmentFlag.AlignLeft), row, 0)
            line = []
            for col, v in enumerate(values, start=1):
                cell = QLabel(tr(v))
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
            set_help_prose(self.live, tr("No controller connected."))
        else:
            bt = ds.transport is Transport.BLUETOOTH
            rate = tr("{rate:.0f} updates a second", rate=self._rate) if self._rate else tr("measuring…")
            where = "Mac" if sys.platform == "darwin" else "Windows" if sys.platform == "win32" else tr("this computer")
            set_help_prose(self.live, tr("Now: {where} · {link} · {rate}", where=where,
                                         link="Bluetooth" if bt else "USB", rate=rate))
        active = self.active_column()
        for i, h in enumerate(self.heads):
            name = "" if i == active else "faint"
            if h.objectName() != name:
                h.setObjectName(name)
                h.style().unpolish(h)
                h.style().polish(h)
