"""Settings: a short list of switches. Background tracking is off until you turn it on."""

from __future__ import annotations

import time

import psutil
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QMessageBox, QVBoxLayout, QWidget

from ...monitor import control, settings
from ...storage.paths import data_dir
from .. import theme
from ..design import Pill, eased, focus_ring, mix, note_focus, run
from .common import hint, label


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
        self.setFixedSize(QSize(46, 26))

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
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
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
    def __init__(self, title: str, subtitle: str, switch: Switch) -> None:
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 10, 0, 10)
        text = QVBoxLayout()
        text.setSpacing(2)
        t = label(title, "", Qt.AlignmentFlag.AlignLeft, QFont.Weight.Medium)
        t.setStyleSheet("font-size: 16px;")
        self.sub = label(subtitle, "faint", Qt.AlignmentFlag.AlignLeft)
        text.addWidget(t)
        text.addWidget(self.sub)
        lay.addLayout(text, 1)
        lay.addWidget(switch, 0, Qt.AlignmentFlag.AlignVCenter)
        self.switch = switch
        switch.setAccessibleName(title)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mousePressEvent(self, _e) -> None:  # noqa: N802
        """The whole row is the target, not just the 46 × 26 switch."""
        self.switch.set_on(not self.switch.on, emit=True)


class VolumeRow(QWidget):
    """Two quiet sliders, Sounds and Music, 0–100 %. 50 % is the designed level and the default (§46)."""

    def __init__(self, sounds: float, music: float) -> None:
        super().__init__()
        from PySide6.QtWidgets import QGridLayout, QSlider

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 10, 0, 10)
        text = QVBoxLayout()
        text.setSpacing(2)
        t = label("Volume", "", Qt.AlignmentFlag.AlignLeft, QFont.Weight.Medium)
        t.setStyleSheet("font-size: 16px;")
        text.addWidget(t)
        text.addWidget(label("50 % is how they were made to sound.", "faint", Qt.AlignmentFlag.AlignLeft))
        lay.addLayout(text, 1)
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(4)
        self.sliders = {}
        self.values = {}
        for row, (key, name, value) in enumerate((("sound_volume", "Sounds", sounds), ("music_volume", "Music",
                                                                                         music))):
            s = QSlider(Qt.Orientation.Horizontal)
            s.setRange(0, 100)
            s.setSingleStep(5)
            s.setPageStep(10)
            s.setFixedWidth(160)
            s.setValue(round(value * 100))
            s.setAccessibleName(f"{name} volume")
            v = label(f"{s.value()} %", "faint", Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            v.setFixedWidth(44)
            grid.addWidget(label(name, "muted", Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), row, 0)
            grid.addWidget(s, row, 1)
            grid.addWidget(v, row, 2)
            s.valueChanged.connect(lambda val, k=key: self._changed(k, val))
            s.sliderReleased.connect(lambda k=key: self._released(k))
            self.sliders[key], self.values[key] = s, v
        lay.addLayout(grid)
        from PySide6.QtCore import QTimer

        self._pending: dict[str, float] = {}
        self._save_timer = QTimer(self, singleShot=True, interval=300)
        self._save_timer.timeout.connect(self._save)

    def _save(self) -> None:
        for key, value in self._pending.items():
            settings.save(key, value)
        self._pending.clear()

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
        cfg = settings.load()
        outer = QHBoxLayout(self)
        outer.addStretch(1)
        col_w = QWidget()
        col_w.setFixedWidth(620)
        col = QVBoxLayout(col_w)
        col.setContentsMargins(0, 30, 0, 0)
        col.setSpacing(6)
        outer.addWidget(col_w)
        outer.addStretch(1)

        self.track = Switch(bool(control.running_pid()) or cfg["background_tracking"])
        self.track_row = SettingRow(
            "Track in the background",
            "Watches stick drift, button wear and battery while you play, even with the app closed. "
            "Starts at login.", self.track)
        col.addWidget(self.track_row)
        self.notes = Switch(cfg["health_notices"])
        col.addWidget(SettingRow("Health notes", "One quiet line at the top when something gets worse. Nothing else.",
                                 self.notes))
        self.sounds = Switch(cfg["sounds"])
        col.addWidget(SettingRow("Sounds", "Soft ticks and chimes as you move around. Quiet by design.", self.sounds))
        self.music = Switch(cfg["music"])
        col.addWidget(SettingRow("Music", "A slow ambient background. It fades out when the app isn't in front.",
                                 self.music))
        self.volume = VolumeRow(cfg.get("sound_volume", 0.5), cfg.get("music_volume", 0.5))
        col.addWidget(self.volume)
        self.dark = Switch(theme.MODE == "dark")
        col.addWidget(SettingRow("Dark", "Pitch black, like space. Off is pure white.", self.dark))
        self.intro = Switch(cfg.get("intro", True))
        col.addWidget(SettingRow("Intro", "The short opening titles and music when the app starts.", self.intro))
        self.pad = Switch(cfg.get("controller_nav", True))
        col.addWidget(SettingRow("Use the controller here", "L1 / R1 change page, D-pad moves, ✕ selects, ○ goes "
                                 "back. Only while this app is in front.", self.pad))
        self.pad.toggled.connect(lambda on: settings.save("controller_nav", on))
        self.motion = Switch(cfg["reduced_motion"])
        col.addWidget(SettingRow("Reduce motion", "Stops the moving background and idle animations.",
                                 self.motion))
        col.addWidget(self._controller_row())
        col.addWidget(self._data_row())
        col.addStretch(1)
        self.status = label("", "faint", Qt.AlignmentFlag.AlignLeft)
        col.addWidget(self.status)

        self.track.toggled.connect(self._on_track)
        self.notes.toggled.connect(lambda on: settings.save("health_notices", on))
        self.sounds.toggled.connect(self._on_sounds)
        self.intro.toggled.connect(lambda on: settings.save("intro", on))
        self.music.toggled.connect(self._on_music)
        self.dark.toggled.connect(lambda on: on_theme("dark" if on else "light"))
        self.motion.toggled.connect(lambda on: (settings.save("reduced_motion", on), on_motion(on)))
        self.hint = hint("Changes apply straight away.\nCtrl+M turns all sound off or on.")
        self.actions = None
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._refresh)  # the tracker's CPU/memory line: only while this page is shown
        self._refresh()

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

    def _controller_row(self) -> QWidget:
        """The registered controller (§23): model, name, purchase month; Edit reopens the registration sheet."""
        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 10, 0, 10)
        text = QVBoxLayout()
        text.setSpacing(2)
        t = label("Your controller", "", Qt.AlignmentFlag.AlignLeft, QFont.Weight.Medium)
        t.setStyleSheet("font-size: 16px;")
        text.addWidget(t)
        self.controller_sub = label("Connect a controller to register it.", "faint", Qt.AlignmentFlag.AlignLeft)
        text.addWidget(self.controller_sub)
        lay.addLayout(text, 1)
        self.edit_controller = Pill("Edit")
        self.edit_controller.setObjectName("secondary")
        self.edit_controller.clicked.connect(lambda: self.window().ask_registration(force=True))
        lay.addWidget(self.edit_controller, 0, Qt.AlignmentFlag.AlignVCenter)
        return row

    def _update_controller_row(self) -> None:
        from ...storage import registry

        info = getattr(self.hub, "info", None)
        self.edit_controller.setEnabled(info is not None)
        if info is None:
            self.controller_sub.setText("Connect a controller to register it.")
            return
        reg = registry.get(info.mac)
        if reg is None or not (reg.model_code or reg.nickname or reg.purchase):
            self.controller_sub.setText("Not registered yet. Model, name and purchase month are all optional.")
            return
        bits = [reg.nickname, reg.model_code, f"bought {reg.purchase[5:]}/{reg.purchase[:4]}" if reg.purchase else ""]
        self.controller_sub.setText("  ·  ".join(b for b in bits if b))

    def _data_row(self) -> QWidget:
        """Everything stays on this computer; show where, and let the owner wipe it."""
        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 10, 0, 10)
        text = QVBoxLayout()
        text.setSpacing(2)
        t = label("Your data", "", Qt.AlignmentFlag.AlignLeft, QFont.Weight.Medium)
        t.setStyleSheet("font-size: 16px;")
        text.addWidget(t)
        text.addWidget(label("History and calibrations stay on this computer. Nothing is sent anywhere.", "faint",
                             Qt.AlignmentFlag.AlignLeft))
        lay.addLayout(text, 1)
        show = Pill("Show")
        show.setObjectName("secondary")
        show.setToolTip(str(data_dir()))
        show.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(data_dir()))))
        wipe = Pill("Delete history")
        wipe.setObjectName("secondary")
        wipe.clicked.connect(self._delete_history)
        lay.addWidget(show, 0, Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(wipe, 0, Qt.AlignmentFlag.AlignVCenter)
        return row

    def _delete_history(self) -> None:
        answer = QMessageBox.question(
            self, "Delete all history?",
            "This removes every recorded minute, event and battery run for all controllers.\n\n"
            "Calibration snapshots are kept, so an earlier calibration can still be restored. This can't be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)  # Enter must never delete: the safe answer is the default
        if answer != QMessageBox.StandardButton.Yes:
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
        """A one-off message that the live tracker status doesn't overwrite for a few seconds."""
        self._note_until = time.monotonic() + 5
        self.status.setText(text)

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        self._update_controller_row()
        if self.dark.on != (theme.MODE == "dark"):  # the round theme button may have changed it
            self.dark.set_on(theme.MODE == "dark")
        self._refresh()
        self._timer.start(2000)

    def hideEvent(self, e) -> None:  # noqa: N802
        self._timer.stop()
        super().hideEvent(e)

    def _on_track(self, on: bool) -> None:
        if on:
            control.start()
        else:
            control.stop()
        QTimer.singleShot(800, self._refresh)

    def _refresh(self) -> None:
        if not self.isVisible() or time.monotonic() < getattr(self, "_note_until", 0):
            return
        pid = control.running_pid()
        if not pid:
            self.status.setText("Background tracking is off." if not self.track.on else "Starting…")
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
        self.status.setText(f"Background tracking is running: {cpu:.1f}% CPU, {mem:.0f} MB{last}. "
                            "It pauses while this window is open.")
