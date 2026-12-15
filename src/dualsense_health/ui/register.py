"""Register your controller (§23 onboarding, §41): the first time a controller connects, a short optional sheet asks
for its model number (pre-filled when the firmware gives it away), a name and the purchase month. Skip is always
there; everything is editable later from Settings. Stored locally (storage/registry.py)."""

from __future__ import annotations

import time

from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from ..i18n import tr
from ..storage import registry
from . import theme
from .design import Pill, fade_in, fade_out
from .pages.common import label


class RegisterSheet(QWidget):
    done = Signal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.mac = ""
        self.detected = ""

        outer = QVBoxLayout(self)
        outer.addStretch(2)
        col_w = QWidget()
        col_w.setMaximumWidth(540)
        col = QVBoxLayout(col_w)
        col.setContentsMargins(24, 0, 24, 0)
        col.setSpacing(10)
        self.title = label(tr("Register your controller"), "instruction")
        col.addWidget(self.title)
        # one honest line: it fits at the smallest window (the longer text was cut there: final audit N-7), and it
        # promises nothing that isn't built yet (battery comparison and warranty reminder are still to do, §21.1)
        why = label(tr("Optional, about 30 seconds. Saved on this computer only."), "muted")
        why.setWordWrap(False)  # one line, never squeezed under the title or broken before its last word
        col.addWidget(why)
        col.addSpacing(14)

        col.addWidget(label(tr("Model number").upper(), "eyebrow", Qt.AlignmentFlag.AlignLeft))
        picks = QHBoxLayout()
        picks.setSpacing(8)
        self.picks: dict[str, Pill] = {}
        for code, text in (("CFI-ZCT1W", tr("CFI-ZCT1W · original")), ("CFI-ZCT2W", tr("CFI-ZCT2W · newer"))):
            b = Pill(text)
            b.setObjectName("secondary")
            b.clicked.connect(lambda _c=False, c=code: self._pick(c))
            self.picks[code] = b
            picks.addWidget(b)
        picks.addStretch(1)
        col.addLayout(picks)
        self.model = QLineEdit()
        self.model.setPlaceholderText(tr("Or type it, e.g. CFI-ZCT1W"))
        self.model.setAccessibleName(tr("Model number"))
        self.model.textEdited.connect(self._typed)
        col.addWidget(self.model)
        self.model_note = label(tr("It's printed on the back of the controller, under the barcode."), "faint",
                                Qt.AlignmentFlag.AlignLeft)
        col.addWidget(self.model_note)
        col.addSpacing(8)

        col.addWidget(label(tr("Name").upper(), "eyebrow", Qt.AlignmentFlag.AlignLeft))
        self.name = QLineEdit()
        self.name.setPlaceholderText(tr("e.g. Main controller"))
        self.name.setMaxLength(32)
        self.name.setAccessibleName(tr("Name"))
        col.addWidget(self.name)
        col.addSpacing(8)

        col.addWidget(label(tr("Bought in").upper(), "eyebrow", Qt.AlignmentFlag.AlignLeft))
        self.bought = QLineEdit()
        self.bought.setPlaceholderText(tr("Month and year, e.g. 03/2025"))
        self.bought.setAccessibleName(tr("Purchase month"))
        self.bought.textEdited.connect(lambda _t: self.bought_note.setText(""))
        col.addWidget(self.bought)
        self.bought_note = label("", "faint", Qt.AlignmentFlag.AlignLeft)
        col.addWidget(self.bought_note)
        col.addSpacing(14)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.skip_btn = Pill(tr("Skip"))
        self.skip_btn.setObjectName("secondary")
        self.skip_btn.clicked.connect(self.skip)
        self.save_btn = Pill(tr("Register"))
        self.save_btn.clicked.connect(self.save)
        buttons.addWidget(self.skip_btn)
        buttons.addWidget(self.save_btn)
        col.addLayout(buttons)

        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(col_w, 1)
        row.addStretch(1)
        outer.addLayout(row)
        outer.addStretch(3)
        self.hide()

    # ------------------------------------------------------------------------------------------ show / hide
    def open_for(self, mac: str, hw_info: int | None, rect: QRect) -> None:
        self.mac = mac
        self.detected = registry.detect_model(hw_info)
        reg = registry.get(mac) or registry.Registration()
        model = reg.model_code or self.detected
        self.model.setText(model)
        self._mark(model)
        self.name.setText(reg.nickname)
        self.bought.setText(_month_text(reg.purchase))
        self.bought_note.setText("")
        self.model_note.setText(
            tr("Detected: {model}. Change it if the label on the back differs.", model=self.detected)
            if self.detected else tr("It's printed on the back of the controller, under the barcode."))
        self.save_btn.setText(tr("Save") if reg.registered else tr("Register"))
        self.setGeometry(rect)
        self.show()
        self.raise_()
        fade_in(self, theme.DURATION_SLOW)
        (self.name if model else self.model).setFocus(Qt.FocusReason.OtherFocusReason)

    def close_sheet(self) -> None:
        parent = self.parentWidget()
        if parent is not None:  # hand focus back quietly, never as a keyboard ring on the nav
            parent.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
            parent.setFocus(Qt.FocusReason.OtherFocusReason)
        self.setEnabled(False)  # no second click while it leaves
        fade_out(self, theme.DURATION, then=self._closed)

    def _closed(self) -> None:
        self.setEnabled(True)
        self.done.emit()

    # ------------------------------------------------------------------------------------------ input
    def _pick(self, code: str) -> None:
        self.model.setText(code)
        self._mark(code)

    def _typed(self, text: str) -> None:
        self._mark(registry.normalise_model(text))

    def _mark(self, code: str) -> None:
        for c, b in self.picks.items():
            b.setObjectName("" if c == code else "secondary")  # the chosen one is the solid pill
            b.update()

    def keyPressEvent(self, e) -> None:  # noqa: N802
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.save()
        elif e.key() == Qt.Key.Key_Escape:
            self.skip()
        else:
            super().keyPressEvent(e)

    def skip(self) -> None:
        reg = registry.get(self.mac) or registry.Registration()
        if not reg.registered:
            reg.skipped = True
            reg.detected_model = self.detected
            if self.detected and not reg.model_code:
                reg.model_code, reg.model_source = self.detected, "detected"
            registry.save(self.mac, reg)
        self.close_sheet()

    def save(self) -> None:
        purchase = registry.parse_purchase(self.bought.text())
        if purchase is None:
            self.bought_note.setText(tr("Use month and year, e.g. 03/2025 (from 2020 on). Or leave it empty."))
            self.bought.setFocus()
            return
        model = registry.normalise_model(self.model.text())
        source = "unknown" if not model else "detected" if model == self.detected else "user"
        registry.save(self.mac, registry.Registration(
            model_code=model, model_source=source, detected_model=self.detected, nickname=self.name.text().strip(),
            purchase=purchase, registered=time.time()))
        self.close_sheet()

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        bg = QColor(theme.BG)
        bg.setAlphaF(1.0)  # the page behind (chips, pills) must not read through the form (N-7, UX explore #25)
        p.fillRect(self.rect(), bg)


def _month_text(purchase: str) -> str:
    if len(purchase) == 7 and purchase[4] == "-":
        return f"{purchase[5:]}/{purchase[:4]}"
    return ""
