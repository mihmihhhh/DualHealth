"""The in-app health notice: one frosted line under the navigation when something got worse (health/notices.py has
the rules). Checked a few seconds after start and every 30 minutes, off the UI thread. Nothing leaves the window."""

from __future__ import annotations

import threading
import time

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter
from PySide6.QtWidgets import QWidget

from ..health import notices
from ..i18n import tr, trn
from ..sound import play
from . import theme
from .design import eased, focus_ring, glass, glow, note_focus, run

FIRST_CHECK_MS = 4000
EVERY_MS = 30 * 60 * 1000


COALESCE_S = 20.0


class NoticeWatcher(QObject):
    """Works out what (if anything) to say. `found` carries (controller id, pending notices) to the UI thread."""

    found = Signal(str, object)

    def __init__(self, hub, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.hub = hub
        self._busy = False
        self._last: tuple[str | None, float] = ("", -1e9)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.check)
        QTimer.singleShot(FIRST_CHECK_MS, self.check)
        self._timer.start(EVERY_MS)

    def check(self) -> None:
        from ..monitor import settings

        if self._busy or not settings.load().get("health_notices", True):
            return
        info = getattr(self.hub, "info", None)
        cid = info.mac if info else None
        now = time.monotonic()
        if cid == self._last[0] and now - self._last[1] < COALESCE_S:
            return  # the start-up check and the on-connect check land seconds apart: one analysis is enough
        self._last = (cid, now)
        self._busy = True
        threading.Thread(target=self._work, args=(cid,), daemon=True).start()

    def _work(self, preferred: str | None) -> None:
        try:
            cid, pending = self.compute(preferred)
        except Exception:  # noqa: BLE001 - a notice is never worth an error
            cid, pending = "", []
        self._busy = False
        self.found.emit(cid, pending)

    @staticmethod
    def compute(preferred: str | None, now: float | None = None) -> tuple[str, list[notices.Notice]]:
        from ..health.analysis import analyse, controllers
        from ..storage.history import HistoryStore
        from ..storage.paths import data_dir

        path = data_dir() / "history.sqlite"
        if not path.exists():
            return "", []
        store = HistoryStore(path)
        try:
            known = [c["id"] for c in controllers(store)]
            cid = preferred if preferred in known else (known[0] if known else None)
            if cid is None:
                return "", []
            summary = analyse(store, cid, "30d", now=now)
        finally:
            store.close()
        return cid, notices.pending(cid, notices.candidates(summary), now)


class NoticeBar(QWidget):
    """[● text   View  ×] on glass. 'View' opens History; both acknowledge what was showing."""

    view = Signal()
    download = Signal(str)  # the update line's action: the version it named (the window opens the release page)
    HEIGHT = 36
    UPDATE = "update"  # `kind` while the line is the update notice (update_notice.py) instead of a health note

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setMouseTracking(True)
        self.text, self.more, self.level = "", "", "watch"
        self.kind, self.version, self._action_w = "health", "", 56
        self.cid, self.shown = "", []
        self._alpha = 0.0
        self._fade = eased(self, self._set_alpha, theme.DURATION)
        self._hover = ""
        self._font = theme.ui_font(13)
        self._link = theme.ui_font(13, QFont.Weight.Medium)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAccessibleName(tr("Health note. Enter opens History, Escape puts it away."))
        self.hide()

    def _set_alpha(self, v: float) -> None:
        self._alpha = v
        if v <= 0.001 and self.isVisible() and self._fade.endValue() == 0.0:
            self.hide()
        self.update()

    # ---------------------------------------------------------------------------------------- content
    def show_notices(self, cid: str, pending: list) -> None:
        line = notices.headline(pending)
        if line is None:
            if self.isVisible() and self.kind != self.UPDATE:  # the update line is not a health note: it stays
                self.dismiss(acknowledge=False)
            return
        self.cid, self.shown = cid, list(pending)
        self.kind, self.version, self._action_w = "health", "", 56
        self.setAccessibleName(tr("Health note. Enter opens History, Escape puts it away."))
        self.level = line[1]
        self.text = pending[0].title
        self.more = trn("{n} more", "{n} more", len(pending) - 1) if len(pending) > 1 else ""
        self.setFont(self._font)
        fm = self.fontMetrics()
        text_w = fm.horizontalAdvance(self.text) + (fm.horizontalAdvance(self.more) + 22 if self.more else 0)
        self._show_line(text_w)

    def show_update(self, version: str) -> bool:
        """"Version X is out." with Download: the optional update notice. Never replaces a health note that is up
        (returns False then; the window tries again later). It is mine to dismiss, with nothing to acknowledge."""
        if self.isVisible() and self.kind != self.UPDATE:
            return False
        self.cid, self.shown = "", []
        self.kind, self.version, self.level = self.UPDATE, version, "good"
        self.text, self.more = tr("Version {version} is out.", version=version), ""
        self.setAccessibleName(tr("New version. Enter opens the download page, Escape puts it away."))
        self.setFont(self._font)
        self._action_w = max(56, QFontMetrics(self._link).horizontalAdvance(tr("Download")) + 24)
        self._show_line(self.fontMetrics().horizontalAdvance(self.text))
        return True

    def _show_line(self, text_w: int) -> None:
        self.setFixedSize(round(32 + text_w + 22 + self._action_w + 42), self.HEIGHT)
        self._reposition()
        if not self.isVisible():
            play("notice")
        self.show()
        self.raise_()
        run(self._fade, self._alpha, 1.0)

    def activate(self) -> None:
        """The action: History for a health note, the release page for the update line. Both put the line away."""
        play("select")
        if self.kind == self.UPDATE:
            self.download.emit(self.version)
        else:
            self.view.emit()
        self.dismiss()

    def acknowledge(self) -> None:
        if self.shown:
            notices.acknowledge(self.cid, self.shown, time.time())
        self.shown = []

    def dismiss(self, acknowledge: bool = True) -> None:
        if acknowledge:
            self.acknowledge()
        run(self._fade, self._alpha, 0.0)

    def close_by_user(self) -> None:
        """× or Esc: seen, put away, with the soft falling chime."""
        if self.isVisible():
            play("back")
            self.dismiss()

    def _reposition(self) -> None:
        anchor = getattr(self.parent(), "notice_anchor", None)
        if callable(anchor):
            x, y = anchor()
            self.move(round(x - self.width() / 2), round(y))

    # ---------------------------------------------------------------------------------------- input
    def _m(self, r: QRectF) -> QRectF:
        """A rectangle laid out for left-to-right, mirrored across the bar in a right-to-left language (the dot and the
        message start at the right, View and × sit at the left)."""
        if not self.isRightToLeft():
            return r
        return QRectF(self.width() - r.right(), r.top(), r.width(), r.height())

    def _zones_ltr(self) -> tuple[QRectF, QRectF]:
        w, h = self.width(), self.height()
        close = QRectF(w - 42, 0, 40, h)  # 40 px wide targets
        view = QRectF(w - 42 - self._action_w, 0, self._action_w, h)
        return view, close

    def _zones(self) -> tuple[QRectF, QRectF]:
        view, close = self._zones_ltr()
        return self._m(view), self._m(close)

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        view, close = self._zones()
        pos = e.position()
        hover = "view" if view.contains(pos) else "close" if close.contains(pos) else ""
        if hover != self._hover:
            self._hover = hover
            self.setCursor(Qt.CursorShape.PointingHandCursor if hover else Qt.CursorShape.ArrowCursor)
            self.update()

    def leaveEvent(self, _e) -> None:  # noqa: N802
        self._hover = ""
        self.update()

    def keyPressEvent(self, e) -> None:  # noqa: N802
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.activate()
        elif e.key() in (Qt.Key.Key_Escape, Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.close_by_user()
        else:
            super().keyPressEvent(e)

    def focusInEvent(self, e) -> None:  # noqa: N802
        super().focusInEvent(e)
        note_focus(self, e)

    def focusOutEvent(self, e) -> None:  # noqa: N802
        super().focusOutEvent(e)
        self.update()

    def mousePressEvent(self, e) -> None:  # noqa: N802
        view, close = self._zones()
        if view.contains(e.position()):
            self.activate()
        elif close.contains(e.position()):
            self.close_by_user()

    # ---------------------------------------------------------------------------------------- paint
    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setOpacity(self._alpha)
        r = QRectF(self.rect())
        glass(p, r)
        focus_ring(p, r, r.height() / 2, self)
        cy = r.center().y()
        col = QColor(theme.VERDICT_COLOURS.get(self.level, theme.MUTED))
        dot = self._m(QRectF(18, cy, 0, 0)).topLeft()
        glow(p, QPointF(dot.x(), cy), 8, col, 0.35)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(col)
        p.drawEllipse(QPointF(dot.x(), cy), 3, 3)
        p.setFont(self._font)
        p.setPen(QColor(theme.TEXT))
        view_ltr, _close_ltr = self._zones_ltr()
        view, close = self._zones()
        # laid out left to right, then mirrored; Qt itself flips the text's Left alignment in a mirrored window
        p.drawText(self._m(QRectF(32, 0, view_ltr.left() - 40, r.height())), Qt.AlignmentFlag.AlignVCenter, self.text)
        if self.more:  # quieter: the count is a pointer to History, not a second message
            x = 32 + p.fontMetrics().horizontalAdvance(self.text) + 10
            p.setPen(QColor(theme.SUBTLE))
            p.drawText(self._m(QRectF(x, 0, 12, r.height())), Qt.AlignmentFlag.AlignCenter, "·")
            p.setPen(QColor(theme.MUTED))
            p.drawText(self._m(QRectF(x + 12, 0, view_ltr.left() - x - 12, r.height())),
                       Qt.AlignmentFlag.AlignVCenter, self.more)
        p.setFont(self._link)
        p.setPen(QColor(theme.TEXT if self._hover == "view" else theme.MUTED))
        p.drawText(view, Qt.AlignmentFlag.AlignCenter, tr("Download") if self.kind == self.UPDATE else tr("View"))
        p.setPen(QColor(theme.TEXT if self._hover == "close" else theme.SUBTLE))
        c = close.center()
        for dx, dy in ((-4, -4), (4, -4)):  # a small drawn ×
            p.drawLine(QPointF(c.x() + dx, c.y() + dy), QPointF(c.x() - dx, c.y() - dy))
