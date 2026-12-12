"""Help ▸ "USB or Bluetooth?" (§47): what changes with the connection, live for the one in use.

Rates and response times measured on the owner's controller (2026-12-12, Mac): USB 250 reports/s, commands answered in
~11 ms; Bluetooth ~67 reports/s on this Mac (Windows usually gets more), ~30 ms. The live line shows this controller.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QLabel, QVBoxLayout, QWidget

from ...protocol.constants import Transport
from .common import label

YES, NO, LATER = "✓", "—", "not yet"
ROWS = (  # what, USB, Bluetooth
    ("Buttons, sticks, triggers, motion", YES, YES),
    ("Vibration and adaptive triggers", YES, YES),
    ("Light bar, player lights, mute light", YES, YES),
    ("Health check and Checkup", YES, YES),
    ("Calibrate (fine-tune, from flicks)", YES, YES),
    ("Keep a calibration permanently", YES, "cable"),
    ("Speaker, headphones, microphone", YES, "experimental"),
    ("HD haptics (audio-driven rumble)", YES, YES),
    ("Charges while you play", YES, NO),
)


class ConnectionCompare(QWidget):
    def __init__(self, hub) -> None:
        super().__init__()
        self.hub = hub
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.live = label("", "muted", Qt.AlignmentFlag.AlignLeft)
        lay.addWidget(self.live)
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(4)
        self.heads = []
        for col, text in enumerate(("", "USB", "Bluetooth")):
            h = label(text, "faint", Qt.AlignmentFlag.AlignLeft if col == 0 else Qt.AlignmentFlag.AlignCenter)
            grid.addWidget(h, 0, col)
            self.heads.append(h)
        for row, (what, usb, bt) in enumerate(ROWS, start=1):
            grid.addWidget(label(what, "", Qt.AlignmentFlag.AlignLeft), row, 0)
            for col, v in ((1, usb), (2, bt)):
                cell = QLabel(v)
                cell.setAlignment(Qt.AlignmentFlag.AlignCenter)
                cell.setObjectName("muted" if v in (NO, LATER, "cable", "experimental") else "")
                grid.addWidget(cell, row, col)
        grid.setColumnStretch(0, 1)
        lay.addLayout(grid)
        lay.addWidget(label("Bluetooth adds a little delay and sends fewer updates; you won't feel it in most games. "
                            "Over Bluetooth the controller sends its updates less often to save battery.",
                            "faint", Qt.AlignmentFlag.AlignLeft))
        self._rate = 0.0
        hub.stats.connect(self._on_stats)
        hub.connected.connect(lambda _i: self.refresh())
        hub.disconnected.connect(lambda _r: self.refresh())
        self.refresh()

    def _on_stats(self, st) -> None:
        self._rate = getattr(st, "rate_hz", 0.0)
        if self.isVisible():
            self.refresh()

    def refresh(self) -> None:
        ds = self.hub.ds
        if ds is None:
            self.live.setText("No controller connected.")
            active = None
        else:
            bt = ds.transport is Transport.BLUETOOTH
            active = 2 if bt else 1
            rate = f"{self._rate:.0f} updates a second" if self._rate else "measuring…"
            self.live.setText(f"Now: {'Bluetooth' if bt else 'USB'} · {rate}")
        for col, h in enumerate(self.heads):
            if col:
                h.setObjectName("" if col == active else "faint")
                h.style().unpolish(h)
                h.style().polish(h)
