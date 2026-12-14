"""The window's chrome steps back while the 3D controller is looked at closely (Overview, zoomed in).

The 3D view fills the whole window behind the page, so a close-up runs under the brand, the page menu, the theme button,
the swatches and the actions. They fade out as the camera comes in (level 0 -> 1) and come back as it goes out, and
while they are (nearly) invisible they let the mouse through to the view, so a click or a drag never lands on something
you can no longer see. The one control that stays is the preset pill inside the view itself.

Opacity effects are installed only while the level is above zero (an effect makes a widget render through an offscreen
pixmap); at rest the widgets are exactly as they were.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, Qt
from PySide6.QtWidgets import QGraphicsOpacityEffect, QWidget

PASS_THROUGH_AT = 0.55  # above this level the faded widgets no longer take the mouse


class ChromeFader(QObject):
    def __init__(self, widgets: list[QWidget], parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.widgets = list(widgets)
        self.level = 0.0
        self._effects: dict[QWidget, QGraphicsOpacityEffect] = {}
        self.enabled = False  # off until the opening has finished: the bloom owns the widgets' effects until then

    def set_level(self, level: float) -> None:
        level = max(0.0, min(1.0, float(level)))
        if not self.enabled:
            level = 0.0
        if abs(level - self.level) < 1e-4:
            return
        self.level = level
        through = level >= PASS_THROUGH_AT
        for w in self.widgets:
            if level <= 0.0:
                eff = self._effects.pop(w, None)
                if eff is not None and w.graphicsEffect() is eff:
                    w.setGraphicsEffect(None)
                w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
                continue
            eff = self._effects.get(w)
            if eff is None:
                if w.graphicsEffect() is not None:  # someone else's effect (a page fade in flight): leave it alone
                    continue
                eff = QGraphicsOpacityEffect(w)
                w.setGraphicsEffect(eff)
                self._effects[w] = eff
            eff.setOpacity(1.0 - level)
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, through)

    def reset(self) -> None:
        self.set_level(0.0)
