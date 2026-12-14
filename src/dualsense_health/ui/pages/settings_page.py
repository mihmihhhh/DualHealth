"""Settings: two quiet groups of switches side by side, so nothing scrolls at 1280 × 820 and up.

Background tracking is off until you turn it on. The round theme button top right is the only light/dark
control (UX audit P3-8)."""

from __future__ import annotations

import sys
import time

import psutil
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from ...monitor import control, settings
from ...storage.paths import data_dir
from .. import theme
from ..design import Pill, ask, eased, focus_ring, mix, note_focus, run
from ..keys import key_text
from .common import hint, label, prose_html

ROW_PAD = 8  # px above and below a row: airy, but 12 rows still fit at 1280 × 820 (UX audit N-10)
STATUS_CLEAR_MS = 6000  # a one-off message fades away on its own (brief rule 4)


def _title(text: str) -> QLabel:
    t = label(text, "", Qt.AlignmentFlag.AlignLeft, QFont.Weight.Medium)
    t.setStyleSheet("font-size: 16px;")
    return t


def _html(text: str) -> str:
    """Row text with a loose but not airy line height and no trailing paragraph gap. Qt measures the percentage
    against the font's full line box (about 1.45 × the size), so 150 % came out near double spacing at 12 px."""
    # font-size spelled out: the layout measures with the label's own font (13 px), not the 12 px the #faint style
    # paints, so every row came out about a line too tall
    return prose_html(text, line=120, gap_px=0).replace('<p style="', '<p style="font-size:12px; ')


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
        r = QRectF(0, (self.height() - 26) / 2, self.width(), 26).adjusted(1, 1, -1, -1)
        p.setPen(QPen(mix(theme.OUTLINE, theme.INK, self._pos), 1))
        fill = QColor(theme.INK)
        fill.setAlphaF(self._pos)
        p.setBrush(fill)
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        focus_ring(p, r, r.height() / 2, self)
        x = r.left() + r.height() / 2 + self._pos * (r.width() - r.height())
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(mix(theme.INK, theme.BG, self._pos))
        p.drawEllipse(QPointF(x, r.center().y()), r.height() / 2 - 4, r.height() / 2 - 4)


class SettingRow(QWidget):
    """Title, one explanation, the switch on the right. The whole row is the target, not just the switch."""

    def __init__(self, title: str, subtitle: str, switch: Switch) -> None:
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, ROW_PAD, 0, ROW_PAD)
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
        self.outer.setContentsMargins(0, ROW_PAD, 0, ROW_PAD)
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
        self.extra: list[WrapLabel] = []
        self.extra_beside = 0  # the same for the extra lines (a message beside the buttons)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

    def fit(self, col: int) -> None:
        self.sub.fit(col - self.beside)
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
        for key, name, value in (("sound_volume", "Sounds", sounds), ("music_volume", "Music", music)):
            s = QSlider(Qt.Orientation.Horizontal)
            s.setRange(0, 100)
            s.setSingleStep(5)
            s.setPageStep(10)
            s.setMaximumWidth(260)
            s.setMinimumHeight(28)
            s.setValue(round(value * 100))
            s.setAccessibleName(f"{name} volume")
            s.setToolTip("50 % is the level they were made for.")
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
        cols.setContentsMargins(0, 12, 0, 12)
        cols.setSpacing(64)
        left, right = QVBoxLayout(), QVBoxLayout()
        for c in (left, right):
            c.setSpacing(0)
            cols.addLayout(c, 1)

        self.track = Switch(bool(control.running_pid()) or cfg["background_tracking"])
        self.track_row = SettingRow(
            "Track in the background",
            "Watches stick drift, button wear and battery while you play, even when the app is closed. "
            "Starts at login.", self.track)
        self.track_status = _sub("", min_h=20)  # the tracker's state lives in its own row, not at the bottom
        self.track_row.text.addWidget(self.track_status)
        self.track_row.extra.append(self.track_status)
        self.notes = Switch(cfg["health_notices"])
        self.notes_row = SettingRow("Health notes", "One quiet line at the top when something gets worse. "
                                    "Nothing else.", self.notes)
        self.intro = Switch(cfg.get("intro", True))
        self.pad = Switch(cfg.get("controller_nav", True))
        self.motion = Switch(cfg["reduced_motion"])
        self.sounds = Switch(cfg["sounds"])
        self.music = Switch(cfg["music"])
        self.volume = VolumeControl(cfg.get("sound_volume", 0.5), cfg.get("music_volume", 0.5))

        left.addWidget(_heading("Tracking"))
        left.addWidget(self.track_row)
        left.addWidget(self.notes_row)
        left.addSpacing(20)
        left.addWidget(_heading("This app"))
        left.addWidget(SettingRow("Intro", "The short opening titles and music when the app starts.", self.intro))
        left.addWidget(SettingRow("Use the controller here", "L1 / R1 change page, Options opens the page list, "
                                  "D-pad moves, Cross selects, Circle goes back. Works only in this window.", self.pad))
        left.addWidget(SettingRow("Reduce motion", "Stops the moving background and idle animations.", self.motion))
        self.xbox = None
        if sys.platform == "win32":  # Windows only: Mac games already understand the DualSense (§85). No heading of
            left.addWidget(self._xbox_row())  # its own: Settings must fit 1280 × 820 without scrolling (N-10)
        left.addStretch(1)

        right.addWidget(_heading("Sound"))
        self.sounds_row = SettingRow("Sounds", "Soft ticks and chimes. Ctrl+M (⌘M on a Mac) mutes all sound.",
                                     self.sounds)
        self.music_row = SettingRow("Music", "A slow ambient background. It fades out when the app isn't in front.",
                                    self.music)
        for row, key, switch in ((self.sounds_row, "sound_volume", self.sounds),
                                 (self.music_row, "music_volume", self.music)):
            row.add_below(self.volume.boxes[key])  # the level lives with its switch (UX explore #26)
            self.volume.dim_with(key, switch)
        right.addWidget(self.sounds_row)
        right.addWidget(self.music_row)
        right.addSpacing(20)
        right.addWidget(_heading("You"))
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
        self.motion.toggled.connect(lambda on: (settings.save("reduced_motion", on), on_motion(on)))
        self.hint = hint("Changes apply straight away.\n" + key_text("Ctrl+M turns all sound off or on."))
        self.actions = None
        self._note_gen = 0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._refresh)  # the tracker's CPU/memory line: only while this page is shown
        self._refresh()

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self.wrap.setFixedWidth(max(560, min(1040, self.width() - 80)))
        self._fit_rows((self.wrap.width() - 64) // 2)

    def _fit_rows(self, col: int) -> None:
        for row in self.rows:
            row.fit(col)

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

    # ------------------------------------------------------------------------------------------ Xbox translator
    def _xbox_row(self) -> QWidget:
        """Xbox translator (§85). Its live line says what's on and what's missing in plain words, including whether
        the DualSense is hidden from games (HidHide, §87: automatic when installed, so games see one controller)."""
        self.xbox = Switch(False)
        self.xbox_row = SettingRow("Xbox translator", "For games that only understand Xbox controllers. Only while "
                                   "this app is open.", self.xbox)
        self.xbox_status = _sub("")  # no reserved line: it only takes room when it has something to say
        self.xbox_row.text.addWidget(self.xbox_status)
        self.xbox_row.extra.append(self.xbox_status)
        self.xbox.toggled.connect(self._on_xbox)
        return self.xbox_row  # follows the translator from the first showEvent (the window isn't there yet)

    def _translator(self):
        return getattr(self.window(), "translator", None)

    def _on_xbox(self, on: bool) -> None:
        from ...translator import notice

        tr = self._translator()
        if tr is None:
            self.xbox.set_on(False)
            return
        if on and (not notice.accepted() or not notice.ready()):
            self.xbox.set_on(False)  # stays off until the notice is agreed to and the driver is there (its list)
            ask = getattr(self.window(), "ask_translator", None)
            if callable(ask):
                ask()
            return
        tr.set_enabled(on)
        self._refresh_xbox()

    def _refresh_xbox(self) -> None:
        tr = self._translator()
        if self.xbox is None or tr is None:
            return
        running = tr.engine.running
        if self.xbox.on != running:
            self.xbox.set_on(running)
        state, words = tr.status()
        hstate, hwords = tr.hide_status()
        if running or state in ("no_driver", "error"):
            told = running and hstate in ("hidden", "replug", "not_installed", "error")
            line = words + (" " + hwords if told else "")
        else:
            line = ""
        self.xbox_status.set_html(_html(line))
        self._fit_rows((self.wrap.width() - 64) // 2)

    def _controller_row(self) -> QWidget:
        """The registered controller (§23): model, name, purchase month; Edit reopens the registration sheet."""
        row = PlainRow("Your controller", "Connect a controller to register it.")
        self.controller_sub = row.sub
        self.edit_controller = Pill("Edit")
        self.edit_controller.setObjectName("secondary")
        self.edit_controller.clicked.connect(lambda: self.window().ask_registration(force=True))
        row.top.addWidget(self.edit_controller, 0, Qt.AlignmentFlag.AlignVCenter)
        row.beside = 72 + 16
        return row

    def _update_controller_row(self) -> None:
        from ...storage import registry

        info = getattr(self.hub, "info", None)
        self.edit_controller.setEnabled(info is not None)
        if info is None:
            self.controller_sub.set_html(_html("Connect a controller to register it."))
            return
        reg = registry.get(info.mac)
        if reg is None or not (reg.model_code or reg.nickname or reg.purchase):
            self.controller_sub.set_html(_html("Not registered yet. Model, name and purchase month are all optional."))
            return
        bits = [reg.nickname, reg.model_code, f"bought {reg.purchase[5:]}/{reg.purchase[:4]}" if reg.purchase else ""]
        self.controller_sub.set_html(_html("  ·  ".join(b for b in bits if b)))

    def _data_row(self) -> QWidget:
        """Everything stays on this computer; show where, and let the owner wipe it."""
        row = PlainRow("Your data", "History and calibrations stay on this computer. Nothing is sent anywhere.")
        show = Pill("Show data folder")
        show.setObjectName("secondary")
        show.setToolTip(str(data_dir()))
        show.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(data_dir()))))
        wipe = Pill("Delete history")
        wipe.setObjectName("secondary")
        wipe.clicked.connect(self._delete_history)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addWidget(show)
        buttons.addWidget(wipe)
        buttons.addStretch(1)
        row.outer.addLayout(buttons)
        # one-off result of Delete history, under the buttons (beside them it squeezed the two pills in a narrow
        # window); its line is reserved, so the message appearing moves nothing; clears itself (brief rule 4)
        self.status = _sub("", min_h=20)
        row.outer.addWidget(self.status)
        row.extra.append(self.status)
        row.extra_beside = 0
        return row

    def _delete_history(self) -> None:
        if not ask(self, "Delete all history?",
                   "Every recorded minute, event and battery run, for all controllers, including the backups.\n"
                   "Calibration snapshots stay, so an earlier calibration can still be restored. "
                   "This can't be undone.",
                   "Delete history", "Keep it"):  # Enter/Esc keep it: the safe answer is the default
            return
        from ...storage.history import HistoryStore

        try:
            store = HistoryStore()
            store.delete_all()
            store.close()
        except Exception as exc:  # noqa: BLE001 - a locked/corrupt file must not crash the app
            self._note(f"Couldn't delete the history: {exc}")
            return
        self._note("History deleted.")

    def _note(self, text: str) -> None:
        """A one-off message under Your data; it clears itself after a few seconds (brief rule 4)."""
        self._note_gen += 1
        gen = self._note_gen
        self.status.set_plain(text)
        QTimer.singleShot(STATUS_CLEAR_MS, lambda: self._clear_note(gen))

    def _clear_note(self, gen: int | None = None) -> None:
        if gen is None or gen == self._note_gen:
            self.status.set_plain("")

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        self._clear_note()
        self._update_controller_row()
        if self.xbox is not None:
            tr = self._translator()
            if tr is not None and not getattr(self, "_xbox_hooked", False):
                tr.changed.connect(self._refresh_xbox)  # the window wasn't there yet when the page was built
                self._xbox_hooked = True
            self._refresh_xbox()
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
        self.track_status.set_html(_html(text))
        self.track_status.setToolTip(tip)

    def _refresh(self) -> None:
        if not self.isVisible():
            return
        pid = control.running_pid()
        if not pid:
            # the switch already says "off": no second sentence for it (UX explore #26)
            self._set_track_status("" if not self.track.on else "Starting…")
            return
        try:
            p = psutil.Process(pid)
            cpu = p.cpu_percent(interval=None)
            mem = p.memory_info().rss / 1e6
        except psutil.Error:
            return
        files = [p for p in (data_dir() / "history.sqlite-wal", data_dir() / "history.sqlite") if p.exists()]
        last = ""
        if files:  # WAL mode: recent writes land in the -wal file first
            last = " · last saved " + time.strftime("%H:%M", time.localtime(max(f.stat().st_mtime for f in files)))
        # raw figures in the tooltip, plain words on the line (UX audit P2-12)
        self._set_track_status(f"Running{last}", f"{cpu:.1f}% CPU, {mem:.0f} MB. It pauses while this window is open.")
