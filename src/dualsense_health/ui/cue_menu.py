"""The light-cue choice, where a test is started: inside the list of a test page's menu button (Fix, More, Feel).

Light cues (the controller's own light guides a test) used to be a quiet line in the bottom corner of the test pages.
Owner (2026-12-14): not in a corner; "in a hover on the Fix button". Now the button's list ends with one row:

    Light-cue help: on            a click switches them off (hover: what the colours mean)
    Light-cue help: off           a click switches them on
    Light-cue help: needs setup   the lights were never confirmed: a click goes to Sound & light; the hover says how
                                  to unlock it (the same text the Settings switch gives)

and hovering the button itself names the state, so it is found without opening anything. It reuses the rules of
diagnostics/light_cues.py (`available`, SETTING) and the setting Settings' switch writes; it changes none of them
(Settings reads the setting each time it is shown, so the two never disagree). Pages that have no such button (Buttons,
Touch & motion) get a quiet "More" button with this one row.
"""

from __future__ import annotations

from PySide6.QtCore import QObject
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenu, QWidget

from ..diagnostics import light_cues
from ..i18n import mark, tr
from ..monitor import settings
from .apptip import attach

# the pages that follow a test with the light (diagnostics/light_cues.TESTS), by their menu name; never Sound & light
PAGES = ("Sticks", "Buttons", "Triggers", "Haptics", "Touch & motion")  # menu ids, English
LINES = {"on": mark("Light-cue help: on"), "off": mark("Light-cue help: off"),
         "locked": mark("Light-cue help: needs setup")}
LEGEND = mark("White: get ready · Blue: do it · Red: hands off · Green: done")


class CueMenu(QObject):
    """One row at the end of a menu button's list, kept in step with the setting and the controller's lights."""

    def __init__(self, hub, menu: QMenu, pill: QWidget) -> None:
        super().__init__(menu)
        self.hub = hub
        self.pill = pill
        self.state = "off"  # "on" | "off" | "locked"
        self.why = ""
        if [a for a in menu.actions() if not a.isSeparator()]:
            menu.addSeparator()
        self.action = QAction(menu)
        self.action.triggered.connect(self.activate)
        menu.addAction(self.action)
        menu.setToolTipsVisible(True)
        menu.aboutToShow.connect(self.refresh)
        pill.tip_at = self.pill_tip  # hover on the button itself: the state, without opening the list
        attach(pill)
        self.refresh()

    # ---------------------------------------------------------------------------------------- what it says
    def refresh(self) -> None:
        """Read the setting and the controller's lights again (cheap: one settings read and one small query)."""
        ok, why = light_cues.available(self.hub, "")
        self.why = why
        if not ok:
            self.state = "locked"
        else:
            self.state = "on" if light_cues.setting_on() else "off"
        self.action.setText(self.line())
        self.action.setToolTip(self._tip())

    def line(self) -> str:
        return tr(LINES[self.state])

    def _tip(self) -> str:
        if self.state == "on":
            return tr("The controller's light guides each test. {legend}", legend=tr(LEGEND))
        if self.state == "off":
            return tr("Follow a test by the controller's own light instead of the screen.")
        return self.why

    def pill_tip(self, _pos) -> str:
        self.refresh()
        return tr("{line}. Open the list to change it.", line=self.line())

    # ---------------------------------------------------------------------------------------- acting
    def activate(self) -> None:
        self.refresh()
        if self.state == "locked":
            go = getattr(self.pill.window(), "go", None)  # MainWindow.go(page): where the side lights are checked
            if callable(go):
                go("Sound & light")
            return
        try:
            settings.save(light_cues.SETTING, self.state == "off")
        except OSError:
            return
        self.refresh()


__all__ = ["CueMenu", "LEGEND", "LINES", "PAGES"]
