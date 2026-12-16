"""Settings: two quiet groups of switches side by side, so nothing scrolls at 1280 × 820 and up.

Background tracking is off until you turn it on. The round theme button top right is the only light/dark
control (UX audit P3-8)."""

from __future__ import annotations

import sys

import psutil
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QSpacerItem,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ... import about, applog, edition, i18n, update_check
from ...diagnostics import light_cues
from ...i18n import mark, tr
from ...monitor import control, settings
from ...protocol.constants import Transport
from ...storage.paths import data_dir
from .. import theme
from ..design import FlowLayout, Pill, ask, eased, focus_ring, mix, note_focus, run
from ..keys import key_text
from ..page_menu import MenuPanel, PageMenu
from ..update_button import UpdateButton
from ..view3d import hdmodel
from .common import actions_bar, hint, label, prose_html

ROW_PAD = 4  # px above and below a row: airy, but 13 rows still fit at 1280 × 820 with room for Windows' taller fonts
# (UX audit N-10; 8 before the HD row, 6 until the Windows fit check found fr, ru and ar 23 px over)


def _row_pad() -> int:
    """The padding of a row. The same on every system since the Xbox translator moved to its own page (Compatibility,
    owner 2026-12-14): Settings is the Mac's again on Windows."""
    return ROW_PAD


def _gap() -> int:
    """The space between two groups of a column, and above and below the page."""
    return 16


def _margin() -> int:
    return 8
CUE_LEGEND = tr("White: get ready  ·  Blue: do it  ·  Red: stop, hands off  ·  Green: done")
STATUS_CLEAR_MS = 6000  # a one-off message fades away on its own (brief rule 4)
# "Turn off controller" (Your controller row): what people need when they change device, and what happened
SWITCH_NOTE = mark("It reconnects to the last device it was paired with. "
                   "To pair a new one, hold Create (the small button left of the touchpad) and PS until the light "
                   "flashes.")
USB_NOTE = mark("A cable keeps it on, so it can't be turned off from here. Unplug it, then hold PS for 10 seconds.")
TURN_OFF_LINES = {
    "done": mark("Turned off. Press PS to turn it on again."),
    "usb": USB_NOTE,
    "no_controller": mark("No controller is connected."),
    "not_found": mark("Couldn't find it in Bluetooth. Hold PS for 10 seconds to turn it off."),
    "timeout": mark("Bluetooth didn't answer. Allow this app to use Bluetooth in the system settings, "
                    "or hold PS for 10 seconds."),
    "unsupported": mark("This computer can't do it from here. Hold PS for 10 seconds to turn it off."),
    "failed": mark("Couldn't turn it off. Hold PS for 10 seconds."),
    "dry_run": mark("Found it. Nothing was turned off."),
}


def tone_colour(tone: str) -> str:
    """Tones of a row's live line, readable on both themes: watch = calm amber (a missing driver, nothing hidden);
    bad = a softened red mixed toward the text colour so it keeps its contrast on white; todo = the plain text colour,
    a step above the grey explanation (something for the person to do, not a fault)."""
    if tone == "bad":
        return mix(theme.BAD, theme.TEXT, 0.22 if theme.MODE == "light" else 0.0).name()
    return {"watch": theme.WATCH, "todo": theme.TEXT, "": ""}[tone]


def line_html(text: str, tone: str, tail: str = "", tail_tone: str = "", tail_lead: str = "") -> str:
    """A row's live line: `text` in `tone`, then optionally `tail` in its own tone (the HidHide sentence), with a
    small bold lead such as "To do" in front of it."""
    import html

    def span(words: str, colour: str, lead: str = "") -> str:
        head = f"<b>{html.escape(lead)}</b> " if lead else ""
        body = head + html.escape(words)
        return f'<span style="color:{colour};">{body}</span>' if colour else body

    parts = [span(text, tone_colour(tone))]
    if tail:
        parts.append(span(tail, tone_colour(tail_tone), tail_lead))
    return _html("@@", line=105).replace("@@", " ".join(parts))  # a touch tighter than the other rows


def _title(text: str) -> QLabel:
    t = label(text, "", Qt.AlignmentFlag.AlignLeft, QFont.Weight.Medium)
    t.setStyleSheet("font-size: 16px;")
    return t


class _ElidedTitle(QLabel):
    """A title that never wraps and never overlaps its neighbours: shown in full when it fits, else cut with an
    ellipsis (the full text stays in the tooltip and the accessible name). It asks for little width, so the pills
    beside it keep theirs."""

    def __init__(self, text: str) -> None:
        super().__init__(text)
        self._full = text
        self.setAccessibleName(text)
        # Ignored: the pills beside it take their own width first and the title gets what is left, so it is the title
        # that gives way in a narrow row, not a button squeezed below its hint
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(0, super().sizeHint().height())

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self.ensurePolished()
        shown = self.fontMetrics().elidedText(self._full, Qt.TextElideMode.ElideRight, max(self.width(), 1))
        if shown != self.text():
            super().setText(shown)
        self.setToolTip(self._full if shown != self._full else "")


def _html(text: str, line: int = 120) -> str:
    """Row text with a loose but not airy line height and no trailing paragraph gap. Qt measures the percentage
    against the font's full line box (about 1.45 × the size), so 150 % came out near double spacing at 12 px."""
    # font-size spelled out: the layout measures with the label's own font (13 px), not the 12 px the #faint style
    # paints, so every row came out about a line too tall
    return prose_html(text, line=line, gap_px=0).replace('<p style="', '<p style="font-size:12px; ')


class WrapLabel(QLabel):
    """A wrapping label with a width set from outside and the height that wrapping needs. A plain wrapping QLabel
    inside columns of rows reports the height of its narrowest possible wrap, so the page thought it needed ~130 px
    more than it does and scrolled at every size (UX audit N-10)."""

    def __init__(self, text: str = "", min_h: int = 0) -> None:
        super().__init__(text)
        self._min_h = min_h
        self._w = 0

    def fit(self, width: int) -> None:
        self._w = max(80, width)
        self.setMinimumSize(0, 0)  # an earlier fixed size would clamp heightForWidth to itself
        self.setMaximumSize(16777215, 16777215)
        self.setFixedWidth(self._w)
        self.setFixedHeight(max(self._min_h, self.heightForWidth(self._w)))

    def set_html(self, html: str) -> None:
        self.setText(html)
        if self._w:
            self.fit(self._w)

    def set_plain(self, text: str) -> None:
        """For a short one-off message: the text is stored as given (tests and screen readers read it as is)."""
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.set_html(text)


def _sub(text: str, name: str = "faint", min_h: int = 0) -> WrapLabel:
    """A row's explanation: wraps to the column, readable line height (UX audit P2-12)."""
    lab = WrapLabel(_html(text), min_h)
    lab.setTextFormat(Qt.TextFormat.RichText)
    lab.setObjectName(name)
    lab.setWordWrap(True)
    lab.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
    lab.setAccessibleDescription(text)
    lab.fit(300)
    return lab


def BACKUP_HINT() -> str:  # noqa: N802 - the line under Your data's buttons, while nothing else is being said
    """The honest addition (v0.1.4): an optional copy to the person's OWN iCloud Drive / OneDrive, off by default. It
    sits in the line that was already reserved under the buttons, so the page gains no height; a one-off message
    (page.status) takes its place for a few seconds."""
    return tr("An optional backup copy can go to your own iCloud Drive or OneDrive (off by default).")


def _heading(text: str) -> QLabel:
    h = QLabel(text.upper())
    h.setObjectName("faint")
    h.setFont(theme.label_font(10))
    return h


class Switch(QWidget):
    """On/off switch: outlined when off, solid when on; the knob glides."""

    toggled = Signal(bool)

    def __init__(self, on: bool = False) -> None:
        super().__init__()
        self.on = on
        self._pos = 1.0 if on else 0.0
        self._anim = eased(self, lambda v: (setattr(self, "_pos", v), self.update()), theme.DURATION)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setFixedSize(QSize(46, 40))  # a 40 px target; the track drawn is 26 px (UX audit P2-18)

    def set_on(self, on: bool, emit: bool = False) -> None:
        self.on = on
        run(self._anim, self._pos, 1.0 if on else 0.0)
        if emit:
            self.toggled.emit(on)

    def mousePressEvent(self, _e) -> None:  # noqa: N802
        self.set_on(not self.on, emit=True)

    def keyPressEvent(self, e) -> None:  # noqa: N802
        if e.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.set_on(not self.on, emit=True)
            return
        super().keyPressEvent(e)

    def focusInEvent(self, e) -> None:  # noqa: N802
        super().focusInEvent(e)
        note_focus(self, e)

    def focusOutEvent(self, e) -> None:  # noqa: N802
        super().focusOutEvent(e)
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(0.35)  # greyed out: it can't be used now (its tooltip says why)
        r = QRectF(0, (self.height() - 26) / 2, self.width(), 26).adjusted(1, 1, -1, -1)
        p.setPen(QPen(mix(theme.OUTLINE, theme.INK, self._pos), 1))
        fill = QColor(theme.INK)
        fill.setAlphaF(self._pos)
        p.setBrush(fill)
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        focus_ring(p, r, r.height() / 2, self)
        pos = 1.0 - self._pos if self.isRightToLeft() else self._pos  # mirrored: on is the knob at the left
        x = r.left() + r.height() / 2 + pos * (r.width() - r.height())
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(mix(theme.INK, theme.BG, self._pos))
        p.drawEllipse(QPointF(x, r.center().y()), r.height() / 2 - 4, r.height() / 2 - 4)


class SettingRow(QWidget):
    """Title, one explanation, the switch on the right. The whole row is the target, not just the switch."""

    def __init__(self, title: str, subtitle: str, switch: Switch) -> None:
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, _row_pad(), 0, _row_pad())
        lay.setSpacing(16)
        self.text = QVBoxLayout()
        self.text.setSpacing(2)
        self.text.addWidget(_title(title))
        self.sub = _sub(subtitle)
        self.text.addWidget(self.sub)
        lay.addLayout(self.text, 1)
        lay.addWidget(switch, 0, Qt.AlignmentFlag.AlignVCenter)
        self.beside = 46 + 16  # the switch and its gap; the text gets the rest of the column
        self.extra: list[WrapLabel] = []  # more wrapped lines in the same text column (a live status)
        self.switch = switch
        switch.setAccessibleName(title)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

    def add_below(self, widget: QWidget) -> None:
        """A control under the explanation (the volume slider); clicks on it are its own, not the row's."""
        self.text.addWidget(widget)
        self._below = widget
        self.layout().setAlignment(self.switch, Qt.AlignmentFlag.AlignTop)  # the switch stays beside the title
        self.layout().setAlignment(self.text, Qt.AlignmentFlag.AlignTop)

    def fit(self, col: int) -> None:
        for lab in (self.sub, *self.extra):
            lab.fit(col - self.beside)

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if not self.switch.isEnabled():
            return  # a greyed-out switch is not flipped by clicking its row either
        below = getattr(self, "_below", None)
        if below is not None and below.geometry().contains(e.position().toPoint()):
            return  # a slider click must not flip the switch
        if not self.switch.isEnabled():
            return  # a switch that can't be used (its line says why)
        self.switch.set_on(not self.switch.on, emit=True)


class PlainRow(QWidget):
    """A row with a title, an explanation and optional extras: buttons on the right, or a block underneath."""

    def __init__(self, title: str, subtitle: str = "") -> None:
        super().__init__()
        self.outer = QVBoxLayout(self)
        self.outer.setContentsMargins(0, _row_pad(), 0, _row_pad())
        self.outer.setSpacing(6)
        self.top = QHBoxLayout()
        self.top.setSpacing(16)
        self.text = QVBoxLayout()
        self.text.setSpacing(2)
        self.text.addWidget(_title(title))
        self.sub = _sub(subtitle)
        self.text.addWidget(self.sub)
        self.top.addLayout(self.text, 1)
        self.outer.addLayout(self.top)
        self.beside = 0  # width taken beside the text (a button); set by the row that has one
        self.pills: list[QWidget] = []  # the buttons on the title line (add_pill): their real widths count too
        self.extra: list[WrapLabel] = []
        self.extra_beside = 0  # the same for the extra lines (a message beside the buttons)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

    def add_pill(self, pill: QWidget) -> None:
        """A button on the title line, right of the text. The text under the title is wrapped to what is left of the
        row, so the room is the button's real width (its hint, which follows the script and the font), never a number
        picked for English: a wider label in another language used to run under the text."""
        self.top.addWidget(pill, 0, Qt.AlignmentFlag.AlignVCenter)
        self.pills.append(pill)

    def _beside(self) -> int:
        real = sum(p.minimumSizeHint().width() for p in self.pills if not p.isHidden()) + 16 * len(self.pills)
        return max(self.beside, real)

    def fit(self, col: int) -> None:
        self.sub.fit(col - self._beside())
        for lab in self.extra:
            lab.fit(col - self.extra_beside)


class VolumeControl:
    """The Sounds and Music sliders, 0-100 %, each inside its own row under its switch and dimmed while the switch is
    off (UX explore #26). 50 % is the designed level and the default (§46)."""

    def __init__(self, sounds: float, music: float) -> None:
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QSlider

        self.sliders: dict[str, QSlider] = {}
        self.values: dict[str, QLabel] = {}
        self.boxes: dict[str, QWidget] = {}
        for key, name, value in (("sound_volume", mark("Sounds"), sounds), ("music_volume", mark("Music"), music)):
            s = QSlider(Qt.Orientation.Horizontal)
            s.setRange(0, 100)
            s.setSingleStep(5)
            s.setPageStep(10)
            s.setMaximumWidth(260)
            s.setMinimumHeight(28)
            s.setValue(round(value * 100))
            s.setAccessibleName(tr("{name} volume", name=tr(name)))
            s.setToolTip(tr("50 % is the level they were made for."))
            v = label(f"{s.value()} %", "faint", Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            v.setFixedWidth(44)
            box = QWidget()
            box.setMaximumWidth(330)  # the level sits right after the slider, not at the far end of the column
            h = QHBoxLayout(box)
            h.setContentsMargins(0, 2, 0, 0)
            h.setSpacing(10)
            h.addWidget(s, 1)
            h.addWidget(v)
            h.addStretch(0)
            s.valueChanged.connect(lambda val, k=key: self._changed(k, val))
            s.sliderReleased.connect(lambda k=key: self._released(k))
            self.sliders[key], self.values[key], self.boxes[key] = s, v, box
        self._pending: dict[str, float] = {}
        self._save_timer = QTimer(singleShot=True, interval=300)
        self._save_timer.timeout.connect(self._save)

    def dim_with(self, key: str, switch: Switch) -> None:
        """The slider follows its switch: faint and not draggable while the sound is off."""
        from PySide6.QtWidgets import QGraphicsOpacityEffect

        box = self.boxes[key]
        effect = QGraphicsOpacityEffect(box)
        box.setGraphicsEffect(effect)

        def follow(on: bool) -> None:
            box.setEnabled(on)
            effect.setOpacity(1.0 if on else 0.35)

        switch.toggled.connect(follow)
        follow(switch.on)

    def _save(self) -> None:
        for key, value in self._pending.items():
            settings.save(key, value)
        self._pending.clear()

    def flush(self) -> None:
        self._save_timer.stop()
        if self._pending:
            self._save()

    def _changed(self, key: str, value: int) -> None:
        from ...sound import player

        self.values[key].setText(f"{value} %")
        self._pending[key] = value / 100
        self._save_timer.start()  # one write when the dragging pauses, not one per pixel
        if key == "music_volume":
            player().set_volume(music=value / 100)
        else:
            player().set_volume(sounds=value / 100)
            if not self.sliders[key].isSliderDown():
                player().play("select")  # keyboard or click: hear the new level at once

    def _released(self, key: str) -> None:
        if key == "sound_volume":
            from ...sound import player

            player().play("select")  # hear the level you landed on


class SettingsPage(QWidget):
    def __init__(self, hub, on_theme, on_motion) -> None:
        super().__init__()
        self.hub = hub
        self._on_theme = on_theme  # the round button top right is the one light/dark control (UX audit P3-8)
        cfg = settings.load()
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addStretch(1)
        self.wrap = wrap = QWidget()
        wrap.setFixedWidth(900)  # follows the window in resizeEvent: wide but never wider than a comfortable page
        # centred between the top and the bottom when it fits; when it doesn't, the page scrolls (UX explore #12)
        outer.addWidget(wrap, 0, Qt.AlignmentFlag.AlignVCenter)
        outer.addStretch(1)
        # two groups side by side: the single list of 12 rows scrolled at every size (UX audit N-10)
        cols = QHBoxLayout(wrap)
        cols.setContentsMargins(0, _margin(), 0, _margin())
        cols.setSpacing(64)
        left, right = QVBoxLayout(), QVBoxLayout()
        for c in (left, right):
            c.setSpacing(0)
            cols.addLayout(c, 1)

        self.track = Switch(bool(cfg["background_tracking"]))  # (a tracker kept only for the translator isn't tracking)
        self.track_row = SettingRow(
            tr("Track in the background"),
            tr("Watches stick drift, button wear and battery while you play, even when the app is closed. "
               "Starts at login."), self.track)
        self.track_note = _sub(about.READS_ONLY_WINDOWS if sys.platform == "win32" else about.READS_ONLY)
        self.track_status = _sub("", min_h=20)  # the tracker's state lives in its own row, not at the bottom
        for line in (self.track_note, self.track_status):
            self.track_row.text.addWidget(line)
            self.track_row.extra.append(line)
        self.notes = Switch(cfg["health_notices"])
        self.notes_row = SettingRow(tr("Health notes"), tr("One quiet line at the top when something gets worse. "
                                                         "Nothing else."), self.notes)
        self.intro = Switch(cfg.get("intro", True))
        self.pad = Switch(cfg.get("controller_nav", True))
        self.motion = Switch(cfg["reduced_motion"])
        self.sounds = Switch(cfg["sounds"])
        self.music = Switch(cfg["music"])
        self.cues = Switch(False)  # set from the setting and the controller in _update_cues
        self.cues_row = SettingRow(tr("Light cues"), tr("Follow a test by the controller's own light."), self.cues)
        self.hd = Switch(hdmodel.hd_wanted())  # the optional 4K model, fetched only when this is switched on
        self.hd_row = SettingRow(tr("High-detail textures"), hdmodel.ROW_TEXT, self.hd)
        self.hd_row.setToolTip(hdmodel.ROW_TIP)
        if edition.lite():  # kept so the page's attributes stay the same, but never shown
            self.hd_row.setParent(self)
            self.hd_row.hide()
        self.volume = VolumeControl(cfg.get("sound_volume", 0.5), cfg.get("music_volume", 0.5))

        left.addWidget(_heading(tr("Tracking")))
        left.addWidget(self.track_row)
        left.addWidget(self.notes_row)
        self._gap_in(left)
        left.addWidget(_heading(tr("This app")))
        left.addWidget(SettingRow(tr("Intro"), tr("The short opening titles and music when the app starts."),
                                  self.intro))
        left.addWidget(SettingRow(tr("Use the controller here"),
                                  tr("L1 / R1 change page, Options opens the page list, D-pad moves, Cross selects, "
                                     "Circle goes back. Works only in this window."), self.pad))
        self.motion_row = SettingRow(tr("Reduce motion"), self.MOTION_TEXT, self.motion)
        left.addWidget(self.motion_row)
        left.addWidget(self.cues_row)  # an app preference; its columns stay level (a one-line explanation)
        if not edition.lite():  # the 4K model is for the 3D controller: Lite has none, so no row
            left.addWidget(self.hd_row)
        left.addStretch(1)

        right.addWidget(_heading(tr("Sound")))
        self.sounds_row = SettingRow(tr("Sounds"),
                                     tr("Soft ticks and chimes.") + " " + key_text(tr("Ctrl+M mutes all sound.")),
                                     self.sounds)
        self.music_row = SettingRow(tr("Music"),
                                    tr("A slow ambient background. It fades out when the app isn't in front."),
                                    self.music)
        for row, key, switch in ((self.sounds_row, "sound_volume", self.sounds),
                                 (self.music_row, "music_volume", self.music)):
            row.add_below(self.volume.boxes[key])  # the level lives with its switch (UX explore #26)
            self.volume.dim_with(key, switch)
        right.addWidget(self.sounds_row)
        right.addWidget(self.music_row)
        self._gap_in(right)
        right.addWidget(_heading(tr("You")))
        right.addWidget(self._language_row())
        right.addWidget(self._controller_row())
        right.addWidget(self._data_row())
        right.addStretch(1)

        self.rows = [w for lay in (left, right) for i in range(lay.count())
                     if isinstance(w := lay.itemAt(i).widget(), (SettingRow, PlainRow))]
        self._fit_rows(500)
        self.pad.toggled.connect(lambda on: settings.save("controller_nav", on))
        self.track.toggled.connect(self._on_track)
        self.notes.toggled.connect(lambda on: settings.save("health_notices", on))
        self.sounds.toggled.connect(self._on_sounds)
        self.intro.toggled.connect(lambda on: settings.save("intro", on))
        self.music.toggled.connect(self._on_music)
        self.cues.toggled.connect(lambda on: settings.save(light_cues.SETTING, on))
        if not edition.lite():
            self.hd.toggled.connect(self._on_hd)
            hdmodel.HdTextures.instance().stateChanged.connect(self._sync_hd)
        for sig in ("connected", "disconnected"):  # a bare test hub may have neither: the switch then stays as built
            if hasattr(hub, sig):
                getattr(hub, sig).connect(lambda *_: self._update_cues())
        self.motion.toggled.connect(lambda on: (settings.save("reduced_motion", on), on_motion(on)))
        self.sync_os_motion()
        self.hint = hint(tr("Changes apply straight away.") + "\n" + key_text(tr("Ctrl+M turns all sound off or on.")))
        # About lives in the bottom row (Settings has no spare height for it: it must not scroll at 1280 × 820)
        self.about_btn = Pill(tr("About"))
        self.about_btn.setObjectName("secondary")
        self.about_btn.clicked.connect(lambda: self.window().show_about())
        self.guide_btn = Pill(tr("Guide"))  # the illustrated "How to use DualHealth", next to About
        self.guide_btn.setObjectName("secondary")
        self.guide_btn.clicked.connect(lambda: self.window().show_guide())
        self.update_btn = UpdateButton()  # pressed only by the person: the one place the app looks for a new version
        self.actions = actions_bar(self.update_btn, self.guide_btn, self.about_btn)
        update_check.UpdateCheck.instance().changed.connect(self._on_update)
        self._note_gen = 0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._refresh)  # the tracker's CPU/memory line: only while this page is shown
        self._update_cues()
        self._refresh()

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self.wrap.setFixedWidth(max(560, min(1040, self.width() - 80)))
        self._fit_rows((self.wrap.width() - 64) // 2)
        self._squeeze()

    def _gap_in(self, col) -> None:
        """A gap between two groups; _squeeze takes some of it back when a tall script would make the page scroll."""
        if not hasattr(self, "gaps"):
            self.gaps = []
        item = QSpacerItem(0, _gap(), QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        col.addItem(item)
        self.gaps.append(item)

    def _squeeze(self) -> None:
        """A language whose letters are taller (Japanese, Chinese, Devanagari) can need a few pixels more than the page
        has: the margins above and below give them up before the page would scroll (Settings must not scroll)."""
        sa = self.parentWidget()
        while sa is not None and not isinstance(sa, QScrollArea):
            sa = sa.parentWidget()
        lay = self.wrap.layout()
        if sa is None or lay is None:
            return
        full = _margin()
        now = lay.contentsMargins().top()
        for row in self.rows:
            row.updateGeometry()
            if row.layout() is not None:
                row.layout().invalidate()  # rows were just resized: read fresh hints, not the ones from before
        if getattr(self, "_gaps_squeezed", False):
            # the gaps were given up in an earlier pass: measure with them whole again (the tight case only; the
            # squeeze below lands on the same sizes, so nothing moves)
            for gap in self.gaps:
                gap.changeSize(0, _gap(), QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
            self._gaps_squeezed = False
        self._invalidate_cols(lay)
        # the height the page needs with the full margins, measured from the current ones (no trial relayout: applying
        # the full margins first and then taking them back every 2 s made the middle of the page jump, owner 2026-12-14)
        need = lay.sizeHint().height() - 2 * now + 2 * full
        over = need - sa.viewport().height()
        m = full if over <= 0 else max(0, full - (over + 1) // 2)
        if m != now or lay.contentsMargins().bottom() != m:
            lay.setContentsMargins(0, m, 0, m)
        over -= 2 * (full - m)  # what is still missing once the margins have given up what they can
        if 0 < over <= _gap() - 8:  # margins gone: the gaps give up the rest, only when that is enough (not below 8 px)
            for gap in self.gaps:
                gap.changeSize(0, max(8, _gap() - over), QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
            self._gaps_squeezed = True
            self._invalidate_cols(lay)

    @staticmethod
    def _invalidate_cols(lay) -> None:
        """A spacer resized in place does not tell its column: invalidate the columns too, or the hints stay stale."""
        for i in range(lay.count()):
            col = lay.itemAt(i).layout()
            if col is not None:
                col.invalidate()
        lay.invalidate()

    def _fit_rows(self, col: int) -> None:
        for row in self.rows:
            row.fit(col)

    def _update_cues(self) -> None:
        """The light-cues switch is usable only when the connected controller's lights were confirmed in Sound & light
        (diagnostics/light_cues.available); otherwise it is greyed out and its tooltip says what to do first. The
        saved choice is kept either way: it shows as off while locked and comes back when the lights are confirmed.
        """
        ok, why_not = light_cues.available(self.hub, "")  # "" = no particular test: the global switch
        wanted = bool(settings.load().get(light_cues.SETTING, False))
        self.cues.setEnabled(ok)
        self.cues.set_on(wanted and ok)
        tip = CUE_LEGEND if ok else why_not  # usable: the tooltip says what the colours mean; locked: what to do first
        for w in (self.cues_row, self.cues):
            w.setToolTip(tip)
            w.setCursor(Qt.CursorShape.PointingHandCursor if ok else Qt.CursorShape.ArrowCursor)

    @staticmethod
    def _on_sounds(on: bool) -> None:
        from ...sound import player

        settings.save("sounds", on)
        player().set_sounds(on)
        if on:
            player().play("select")  # hear what was just switched on

    @staticmethod
    def _on_music(on: bool) -> None:
        from ...sound import player

        settings.save("music", on)
        player().set_music(on)

    MOTION_TEXT = tr("Stops the moving background and idle animations.")

    def sync_os_motion(self) -> None:
        """When the computer itself asks for reduced motion (macOS Accessibility ▸ Display, Windows "Show animations"
        off) the app always holds still: the switch shows On, can't be changed, and says why. Otherwise it is the app's
        own switch again, showing the saved choice. Nothing is saved here: the person's own choice is kept for when the
        computer stops asking. (Called at the start and whenever the window becomes active again.)"""
        note = theme.os_motion_note()
        if bool(note) != getattr(self, "_motion_locked", None):  # None: the first call always sets it up
            self._motion_locked = bool(note)
            self.motion.setEnabled(not note)
            self.motion.set_on(True if note else bool(settings.load()["reduced_motion"]))
            self.motion_row.setCursor(Qt.CursorShape.ArrowCursor if note else Qt.CursorShape.PointingHandCursor)
            self.motion_row.setToolTip(note)
            self.motion.setToolTip(note)
            self.motion_row.sub.setAccessibleDescription(note or self.MOTION_TEXT)
            self.motion_row.sub.set_html(_html(note or self.MOTION_TEXT))
            if hasattr(self, "wrap"):
                self._fit_rows((self.wrap.width() - 64) // 2)

    def _on_update(self) -> None:
        """The answer to "Check for updates" is a quiet line over the buttons (the page has no spare height)."""
        checker = update_check.UpdateCheck.instance()
        if checker.state() in (update_check.LATEST, update_check.NEWER, update_check.FAILED) and self.isVisible():
            sheet = getattr(self.window(), "about_sheet", None)
            if sheet is not None and sheet.isVisible():
                return  # About shows the answer beside its own button
            toast = getattr(self.window(), "toast", None)
            if callable(toast):
                toast(checker.message(), 9.0 if checker.state() == update_check.NEWER else 5.0)

    def _on_hd(self, on: bool) -> None:
        """High-detail textures: on downloads the file (progress in the row's line), checks it, then the 3D view reloads
        with it; off removes it and the view goes back to the bundled model (hdmodel.py)."""
        hd = hdmodel.HdTextures.instance()
        hd.enable() if on else hd.disable()
        self._sync_hd()

    def _sync_hd(self) -> None:
        if edition.lite():
            return
        hd = hdmodel.HdTextures.instance()
        state = hd.state()
        want = state in ("downloading", "on")
        if self.hd.on != want:
            self.hd.set_on(want)  # a failed download puts the switch back off
        line = hd.message() or hdmodel.ROW_TEXT
        self.hd_row.sub.setAccessibleDescription(line)
        self.hd_row.sub.set_html(line_html(line, "bad" if state == "error" else ""))
        self._fit_rows((self.wrap.width() - 64) // 2)

    def _controller_row(self) -> QWidget:
        """The registered controller (§23): model, name, purchase month; Edit reopens the registration sheet. Under it
        "Turn off controller" (over Bluetooth the app drops the link, as the PS5 does; PS turns it back on) and the one
        note people need when they switch devices. Settings is in both editions, so this is the one place for it."""
        row = PlainRow(tr("Your controller"), tr("Connect a controller to register it."))
        self.controller_sub = row.sub
        self.turn_off_btn = Pill(tr("Turn off controller"))
        self.turn_off_btn.setObjectName("secondary")
        self.turn_off_btn.clicked.connect(self._turn_off_controller)
        self.edit_controller = Pill(tr("Edit"))
        self.edit_controller.setObjectName("secondary")
        self.edit_controller.clicked.connect(lambda: self.window().ask_registration(force=True))
        # both pills sit on the title's line, and the registration line and the note use the row's whole width under it:
        # the note says where Create is, which is long, and Settings must not scroll at 1280 x 820. The note is about
        # switching devices; the button's answer takes its place for a while and then the note comes back.
        # The title line must cost no height in any language: the title is one line that
        # keeps its width (it never wraps into a taller line) and the pills are the ones that give way: they shrink
        # and their label steps down or is cut (Pill._fitted), so neither can overlap the other.
        for pill in (self.turn_off_btn, self.edit_controller):
            pill.set_pill_height(40, min_width=72, pad=40)
        old = row.text.itemAt(0).widget()
        title = _ElidedTitle(old.text())  # one line that gives way (an ellipsis) instead of overlapping the pills
        title.setStyleSheet(old.styleSheet())
        title.setFont(old.font())
        title.setAlignment(old.alignment())
        row.text.replaceWidget(old, title)
        old.hide()  # replaceWidget leaves the old one visible in its parent
        old.deleteLater()
        row.top.setSpacing(8)
        row.top.addWidget(self.turn_off_btn, 0, Qt.AlignmentFlag.AlignVCenter)  # (not add_pill: the sub under the
        row.top.addWidget(self.edit_controller, 0, Qt.AlignmentFlag.AlignVCenter)  # line uses the row's full width)
        row.text.removeWidget(row.sub)
        row.outer.setSpacing(0)
        row.outer.setContentsMargins(0, 0, 0, 0)  # the pills are 40 px tall: they are the row's own air
        row.outer.addWidget(row.sub)
        self.switch_note = _sub("", min_h=20)
        self.switch_note.set_html(_html(tr(SWITCH_NOTE)))
        row.outer.addWidget(self.switch_note)
        row.extra.append(self.switch_note)
        self._say_gen = 0
        return row

    def _say_turn_off(self, text: str, seconds: float = 12.0) -> None:
        """The answer under the button, in place of the note; the note returns by itself (brief rule 4)."""
        self._say_gen += 1
        gen = self._say_gen
        self.switch_note.set_plain(text)

        def back() -> None:
            if self._say_gen == gen:
                self.switch_note.setTextFormat(Qt.TextFormat.AutoText)  # set_plain made it plain text
                self.switch_note.set_html(_html(tr(SWITCH_NOTE)))

        QTimer.singleShot(int(seconds * 1000), back)

    def _turn_off_controller(self) -> None:
        """Confirm, then drop the Bluetooth link (hub.turn_off). Over a cable it says plainly that it can't."""
        info = getattr(self.hub, "info", None)
        if info is None:
            self._say_turn_off(tr("No controller is connected."))
            return
        if info.transport is Transport.USB:
            self._say_turn_off(tr(USB_NOTE))
            return
        if not ask(self, tr("Turn off the controller?"), tr("Press PS to turn it back on."),
                   tr("Turn off"), tr("Keep it on")):  # Enter/Esc keep it on
            return
        self.turn_off_btn.setEnabled(False)  # until the system has answered
        self.hub.turn_off(self._turned_off)

    def _turned_off(self, result) -> None:
        self._update_controller_row()
        self._say_turn_off(tr(TURN_OFF_LINES.get(result.outcome.value, TURN_OFF_LINES["failed"])))

    def _update_controller_row(self) -> None:
        from ...storage import registry

        info = getattr(self.hub, "info", None)
        self.edit_controller.setEnabled(info is not None)
        self.turn_off_btn.setEnabled(info is not None)
        self.turn_off_btn.setToolTip(
            tr("A cable keeps it on. Unplug it first.") if info is not None and info.transport is Transport.USB
            else tr("Switch the controller off from here. Press PS to turn it on again."))
        if info is None:
            self.controller_sub.set_html(_html(tr("Connect a controller to register it.")))
            return
        reg = registry.get(info.mac)
        if reg is None or not (reg.model_code or reg.nickname or reg.purchase):
            self.controller_sub.set_html(
                _html(tr("Not registered yet. Model, name and purchase month are all optional.")))
            return
        bits = [reg.nickname, reg.model_code,
                tr("bought {month}/{year}", month=reg.purchase[5:], year=reg.purchase[:4]) if reg.purchase else ""]
        self.controller_sub.set_html(_html("  ·  ".join(b for b in bits if b)))

    def _language_row(self) -> QWidget:
        """The app's language: a glass list of the 12, each in its own name, plus "System default". One line high
        (Settings must fit 1280 × 820). The choice is saved at once and takes over after a restart: every page's text
        is built once, when the app starts, so a calm line says so."""
        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, _row_pad(), 0, _row_pad())
        lay.setSpacing(16)
        lay.addWidget(_title(i18n.tr("Language")), 1, Qt.AlignmentFlag.AlignVCenter)
        self._lang_codes = ["system", *i18n.LANGUAGES]
        names = [i18n.tr("System default"), *(v[0] for v in i18n.LANGUAGES.values())]
        self.lang_menu = PageMenu(names, [])
        self.lang_menu.caps = False
        self.lang_menu.setFixedSize(self.lang_menu.width_for(0), 36)
        self.lang_menu.setAccessibleName(i18n.tr("Language"))
        self.lang_menu.setToolTip(i18n.tr("Applies after a restart."))
        want = str(settings.load().get("language", "system"))
        self.lang_menu.select(self._lang_codes.index(want) if want in self._lang_codes else 0, emit=False)
        self.lang_menu.changed.connect(self._on_language)
        lay.addWidget(self.lang_menu, 0, Qt.AlignmentFlag.AlignVCenter)
        self._lang_shown = i18n.current()
        row.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        return row

    def _on_language(self, i: int) -> None:
        code = self._lang_codes[i]
        settings.save("language", code)
        win = self.window()
        if i18n.resolve(code) != self._lang_shown and hasattr(win, "toast"):
            win.toast(i18n.tr("Saved. Restart to apply."))

    def _data_row(self) -> QWidget:
        """Everything stays on this computer; show where, and let the owner wipe it."""
        row = PlainRow(tr("Your data"),
                       tr("History and calibrations stay on this computer. Nothing about you is sent anywhere."))
        show = Pill(tr("Show data folder"))
        show.setObjectName("secondary")
        show.setToolTip(str(data_dir()))
        show.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(data_dir()))))
        logs = Pill(tr("Open logs"))
        logs.setObjectName("secondary")
        logs.setToolTip(str(applog.log_dir()))
        logs.clicked.connect(self._open_logs)
        wipe = Pill(tr("Delete history"))
        wipe.setObjectName("secondary")
        wipe.clicked.connect(self._delete_history)
        everything = Pill(tr("Delete everything"))
        everything.setObjectName("secondary")
        everything.clicked.connect(self._delete_everything)
        backup = Pill(tr("Backup & sync…"))
        backup.setObjectName("secondary")
        backup.clicked.connect(lambda: self.window().show_backup())
        self.backup_btn = backup
        self.open_logs_btn, self.delete_history_btn, self.delete_everything_btn = logs, wipe, everything
        # looking (and keeping a copy) on one line, deleting on the next. The first line wraps its last pill under the
        # others when the column is too narrow for three (a fixed row squeezed them in a 900 px window; a line of its
        # own made Settings scroll at 1280 x 820)
        for pair in ((show, logs, backup), (wipe, everything)):
            buttons = FlowLayout(spacing=8) if len(pair) > 2 else QHBoxLayout()
            buttons.setSpacing(8)
            for b in pair:
                buttons.addWidget(b)
            if isinstance(buttons, QHBoxLayout):
                buttons.addStretch(1)
            row.outer.addLayout(buttons)
        # one-off result of Delete history, under the buttons (beside them it squeezed the two pills in a narrow
        # window); its line is reserved, so the message appearing moves nothing; clears itself (brief rule 4)
        self.status = _sub("", min_h=20)
        self.backup_hint = _sub(BACKUP_HINT(), min_h=20)  # the same reserved line, while no message is showing
        self._status_stack = QStackedWidget()
        self._status_stack.addWidget(self.backup_hint)
        self._status_stack.addWidget(self.status)
        row.outer.addWidget(self._status_stack)
        row.extra += [self.backup_hint, self.status]
        row.extra_beside = 0
        return row

    def _delete_history(self) -> None:
        if not ask(self, tr("Delete all history?"),
                   tr("Every recorded minute, event and battery run, for all controllers, including the backups.\n"
                      "Calibration snapshots stay, so an earlier calibration can still be restored. "
                      "This can't be undone."),
                   tr("Delete history"), tr("Keep it")):  # Enter/Esc keep it: the safe answer is the default
            return
        from ...storage.history import HistoryStore

        try:
            store = HistoryStore()
            store.delete_all()
            store.close()
        except Exception as exc:  # noqa: BLE001 - a locked/corrupt file must not crash the app
            self._note(tr("Couldn't delete the history: {error}", error=exc))
            return
        self._note(tr("History deleted."))

    @staticmethod
    def _open_logs() -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(applog.log_dir())))

    def _delete_everything(self) -> None:
        if not ask(self, tr("Delete everything?"),
                   tr("This removes everything DualHealth has saved on this computer: the history, your "
                      "controllers' names and purchase dates, the saved calibrations that Restore uses, your "
                      "settings, the logs and all backups. It can't be undone.\n\n"
                      "Calibrations saved on a controller itself stay on the controller."),
                   tr("Delete everything"), tr("Keep")):  # Enter/Esc keep it: the safe answer is the default
            return
        from ...storage import wipe

        result = wipe.everything(getattr(self.hub, "_store", None))  # the app's own open history, if there is one
        self._reset_after_wipe()
        window = self.window()
        if hasattr(window, "after_wipe"):
            window.after_wipe()
        if result.complete:
            self._note(tr("Everything deleted. The app starts fresh next time."))
        else:
            left = ", ".join(result.failed[:2]) + ("…" if len(result.failed) > 2 else "")
            self._note(tr("Almost everything deleted; couldn't remove {left}.", left=left))

    def _reset_after_wipe(self) -> None:
        """The settings went with the data: the switches and sliders show (and apply) the defaults again. Tracking was
        already stopped by the wipe, so its switch is only shown off."""
        cfg = settings.load()
        self.track.set_on(False)
        for key, sw in (("health_notices", self.notes), ("intro", self.intro), ("controller_nav", self.pad),
                        ("reduced_motion", self.motion), ("sounds", self.sounds), ("music", self.music)):
            if key == "reduced_motion" and getattr(self, "_motion_locked", False):
                continue  # the computer asks for reduced motion: the switch stays On and locked (sync_os_motion)
            if sw.on != bool(cfg[key]):
                sw.set_on(bool(cfg[key]), emit=True)  # the same path as the person flipping it: applies and saves
        for key, slider in self.volume.sliders.items():
            slider.blockSignals(True)
            slider.setValue(round(cfg[key] * 100))
            slider.blockSignals(False)
            self.volume.values[key].setText(f"{slider.value()} %")
        self.volume._pending.clear()
        from ...sound import player

        player().set_volume(cfg["sound_volume"], cfg["music_volume"])
        self._update_cues()
        self._update_controller_row()
        if not edition.lite():
            hdmodel.HdTextures.instance().refresh()  # the wipe took the downloaded file with it
        self._sync_hd()

    def _note(self, text: str) -> None:
        """A one-off message under Your data; it clears itself after a few seconds (brief rule 4)."""
        self._note_gen += 1
        gen = self._note_gen
        self.status.set_plain(text)
        self._status_stack.setCurrentWidget(self.status)
        QTimer.singleShot(STATUS_CLEAR_MS, lambda: self._clear_note(gen))

    def _clear_note(self, gen: int | None = None) -> None:
        if gen is None or gen == self._note_gen:
            self.status.set_plain("")
            self._status_stack.setCurrentWidget(self.backup_hint)

    def showEvent(self, e) -> None:  # noqa: N802
        stage = getattr(self.window(), "stage", None)
        if stage is not None and self.lang_menu.panel is None:  # the glass list lives on the stage, above the pages
            MenuPanel(self.lang_menu, stage)
        super().showEvent(e)
        self._clear_note()
        self._update_controller_row()
        self._update_cues()
        self._refresh()
        self._timer.start(2000)

    def hideEvent(self, e) -> None:  # noqa: N802
        self._timer.stop()
        self.volume.flush()  # leaving the page right after a slider move still keeps it
        super().hideEvent(e)

    def shutdown(self) -> None:
        """The app is closing: a volume change still waiting for its 0.3 s pause is saved now, not lost."""
        self.volume.flush()

    def _on_track(self, on: bool) -> None:
        if on:
            control.start()
        else:
            control.stop()
        QTimer.singleShot(800, self._refresh)

    def _set_track_status(self, text: str, tip: str = "") -> None:
        if text == getattr(self, "_track_shown", None):
            self.track_status.setToolTip(tip)  # only the figures moved: no re-layout (the page must not twitch)
            return
        self._track_shown = text
        self.track_status.set_html(_html(text))
        self.track_status.setToolTip(tip)
        self.track_status.setVisible(bool(text))  # an empty line takes no room (Settings must not scroll)
        QTimer.singleShot(0, self._squeeze)  # the line coming or going changes the height the margins may give up

    def _refresh(self) -> None:
        if not self.isVisible():
            return
        pid = control.running_pid()
        if not pid:
            # the switch already says "off": no second sentence for it (UX explore #26)
            self._set_track_status("" if not self.track.on else tr("Starting…"))
            return
        if not self.track.on:  # a tracker that is only keeping the translator going: say so, show no history figures
            self._set_track_status(tr("Only the translator is running in the background."))
            return
        try:
            p = psutil.Process(pid)
            cpu = p.cpu_percent(interval=None)
            mem = p.memory_info().rss / 1e6
        except psutil.Error:
            return
        files = [p for p in (data_dir() / "history.sqlite-wal", data_dir() / "history.sqlite") if p.exists()]
        line = tr("Running")
        if files:  # WAL mode: recent writes land in the -wal file first
            at = i18n.fmt_datetime(max(f.stat().st_mtime for f in files), "HH:mm")
            line = tr("Running · last saved {at}", at=at)
        # raw figures in the tooltip, plain words on the line (UX audit P2-12)
        self._set_track_status(line, tr("{cpu:.1f}% CPU, {mem:.0f} MB. It pauses while this window is open.",
                                        cpu=float(cpu), mem=float(mem)))
