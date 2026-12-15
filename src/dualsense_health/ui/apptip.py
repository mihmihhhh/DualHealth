"""Hover text in the app's own glass (one place for every tooltip in the window).

Qt's native tooltip is a plain rectangle in the system's colours (a yellow box on some Macs, a grey one on others)
and the 3D web view's `title` tooltips are Chromium's own. Both are replaced here: an app-level filter takes every Qt
tooltip request (QEvent.ToolTip, for ordinary widgets, QMenu rows and anything that answers `tip_at(pos)`) and shows
it on the same frosted glass as the menus (design.paint_glass_sheet: the window behind it, blurred, a veil, a fine
edge), in the app's font, text colour and radius, in both themes. The web view has no `title` attributes (the one
control that had one, the credit "i", is named for screen readers only); its hover text is drawn here, over the view.

    apptip.install(app)                done once by theme.apply() (widgets given hover text are picked up)
    widget.setToolTip("Plain text.")   works as it always did
    widget.tip_at = lambda pos: "..."  optional, then apptip.attach(widget): text depends on the pointer's place
    apptip.Hint()                      the same glass, shown on purpose (a first-use hint), above or below an anchor

Copy rules for the text: short, plain, calm, sentence case, no jargon, one thought per tip (two short sentences at
most).
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPoint, QPropertyAnimation, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QAbstractTextDocumentLayout, QColor, QGuiApplication, QPainter, QPainterPath, QTextDocument
from PySide6.QtWidgets import QApplication, QMenu, QWidget

from . import theme
from .design import frosted, paint_glass_sheet

PAD_X, PAD_Y, RADIUS, MAX_W = 12, 8, 12, 300
SHOW_FADE_MS = 120
_instance: AppTipManager | None = None


class TipWindow(QWidget):
    """The glass itself: a frameless, translucent, click-through window that never takes focus."""

    def __init__(self) -> None:
        super().__init__(None, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.NoDropShadowWindowHint | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._doc = QTextDocument(self)
        self._frost = None
        self._origin = QPoint(0, 0)
        self._fade = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade.setDuration(SHOW_FADE_MS)

    def _lay_out(self, text: str) -> None:
        self._doc.setDefaultFont(theme.ui_font(12))
        self._doc.setDocumentMargin(0)
        opt = self._doc.defaultTextOption()  # the tip reads in the window's direction (Arabic: right to left)
        opt.setTextDirection(QGuiApplication.layoutDirection())
        self._doc.setDefaultTextOption(opt)
        if text.lstrip().startswith("<"):  # rich text only when it says so
            self._doc.setHtml(text)
        else:
            self._doc.setPlainText(text)
        self._doc.setTextWidth(-1)
        ideal = self._doc.idealWidth()
        self._doc.setTextWidth(MAX_W if ideal > MAX_W else ideal + 1)
        size = self._doc.size()
        self.resize(int(size.width()) + 2 * PAD_X, int(size.height()) + 2 * PAD_Y)

    def present(self, text: str, window: QWidget | None, at: QPoint | None = None, near: QRect | None = None) -> None:
        """Show `text` at a global point (a hover: below-right of it), or above (else below) a global rect."""
        self._lay_out(text)
        ref = at if at is not None else (near.center() if near is not None else QPoint(0, 0))
        screen = QGuiApplication.screenAt(ref) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        w, h = self.width(), self.height()
        if near is not None:  # centred over the anchor (under it if there is no room above)
            x = near.center().x() - w // 2
            y = near.top() - h - 10
            if y < area.top() + 4:
                y = near.bottom() + 10
        else:
            x, y = ref.x() + 14, ref.y() + 20
            if y + h > area.bottom() - 4:
                y = ref.y() - h - 10
        x = max(area.left() + 4, min(x, area.right() - w - 4))
        y = max(area.top() + 4, min(y, area.bottom() - h - 4))
        self.move(x, y)
        self._frost = None
        if window is not None and window.isVisible():
            self._origin = window.mapFromGlobal(QPoint(x, y))
            self._frost = frosted(window, QRect(self._origin, self.size()), 0)
        self._fade.stop()
        if theme.REDUCED_MOTION or self.isVisible():
            self.setWindowOpacity(1.0)
        else:
            self.setWindowOpacity(0.0)
            self._fade.setStartValue(0.0)
            self._fade.setEndValue(1.0)
            self._fade.start()
        self.show()
        self.raise_()
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        shape = QPainterPath()
        shape.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), RADIUS, RADIUS)
        paint_glass_sheet(p, shape, self._frost, self._origin)
        ctx = QAbstractTextDocumentLayout.PaintContext()
        ctx.palette.setColor(ctx.palette.ColorRole.Text, QColor(theme.TEXT))
        p.translate(PAD_X, PAD_Y)
        self._doc.documentLayout().draw(p, ctx)
        p.end()


class Hint:
    """The glass shown on purpose (first-use hints, the Move-light note): over (else under) a global rect."""

    def __init__(self, parent: QObject | None = None) -> None:
        self.win = TipWindow()
        self._timer = QTimer(self.win)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        app = QApplication.instance()
        if app is not None:  # a tooltip-level window floats over every app: it goes when this one is put away
            app.applicationStateChanged.connect(
                lambda st: self.hide() if st != Qt.ApplicationState.ApplicationActive else None)

    def show(self, text: str, window: QWidget, rect: QRect, seconds: float = 0.0) -> None:
        self.win.present(text, window, near=rect)
        if seconds > 0:
            self._timer.start(int(seconds * 1000))

    def hide(self) -> None:
        self._timer.stop()
        self.win.hide()

    def visible(self) -> bool:
        return self.win.isVisible()


class AppTipManager(QObject):
    """Takes the tooltip requests of every widget that has hover text and shows them on the glass.

    There is deliberately no application-wide event filter (a Python filter on every object of the process crashed
    PySide while Qt objects were being built): instead `QWidget.setToolTip` and `QMenu.setToolTipsVisible` are wrapped
    once so that a widget given hover text also gets this one shared filter, and drawn controls that answer
    `tip_at(pos)` call `attach(widget)`. A widget without hover text costs nothing."""

    HIDE_ON = (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick, QEvent.Type.Wheel, QEvent.Type.KeyPress,
               QEvent.Type.Hide, QEvent.Type.Leave)

    def __init__(self, app: QApplication) -> None:
        super().__init__(app)
        self.win = TipWindow()
        self._src: QObject | None = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        # a tooltip-level window floats over every app: it goes when this one is put away
        app.applicationStateChanged.connect(
            lambda st: self.hide() if st != Qt.ApplicationState.ApplicationActive else None)

    def attach(self, widget: QWidget) -> None:
        if not widget.property("_apptip"):
            widget.setProperty("_apptip", True)
            widget.installEventFilter(self)

    def hide(self) -> None:
        self._timer.stop()
        self._src = None
        if self.win.isVisible():
            self.win.hide()

    @staticmethod
    def text_for(obj: QWidget, pos: QPoint) -> str:
        if isinstance(obj, QMenu):
            act = obj.actionAt(pos)
            tip = act.toolTip() if act is not None else ""
            return tip if obj.toolTipsVisible() and act is not None and tip and tip != act.text() else ""
        at = getattr(obj, "tip_at", None)
        if callable(at):
            return at(pos) or ""
        return obj.toolTip()

    def eventFilter(self, obj, ev) -> bool:  # noqa: N802
        try:
            t = ev.type()
        except RuntimeError:  # the process is shutting down and the event is already gone
            return False
        if t == QEvent.Type.ToolTip:
            text = self.text_for(obj, ev.pos())
            if not text:
                self.hide()
                return True  # nothing to say here: and no native box either
            self._src = obj
            self.win.present(text, obj.window(), at=ev.globalPos())
            self._timer.start(min(15000, 3500 + 55 * len(text)))
            return True
        if obj is self._src and t in self.HIDE_ON:
            self.hide()
        return False


def _wrap_qt() -> None:
    """Every widget that is given hover text, and every menu that shows its rows' hover text, gets the filter."""
    if getattr(QWidget, "_apptip_wrapped", False):
        return
    plain_tip, plain_menu = QWidget.setToolTip, QMenu.setToolTipsVisible

    def set_tool_tip(self, text):
        plain_tip(self, text)
        if text and _instance is not None:
            _instance.attach(self)

    def set_tips_visible(self, on):
        plain_menu(self, on)
        if on and _instance is not None:
            _instance.attach(self)

    QWidget.setToolTip = set_tool_tip
    QMenu.setToolTipsVisible = set_tips_visible
    QWidget._apptip_wrapped = True


def install(app: QApplication | None = None) -> AppTipManager | None:
    """Once per process; later calls return the same manager."""
    global _instance
    app = app or QApplication.instance()
    if app is None:
        return None
    if _instance is None or _instance.parent() is not app:
        _instance = AppTipManager(app)
    _wrap_qt()
    return _instance


def attach(widget: QWidget) -> None:
    """For a drawn control that answers `tip_at(pos)` (it has no setToolTip text of its own)."""
    if _instance is not None:
        _instance.attach(widget)


def manager() -> AppTipManager | None:
    return _instance
