"""Main window: one empty stage, chrome at the edges, pages fade in the middle. Everything on the centre line.

┌───────────────────────────────────────────────────────────┐
│ DualHealth              [ STICKS  ⌄ ]               (◐)   │
│ 90–100% · USB                                             │
│                                                           │
│                  [ page hero, centred ]                   │
│                                                           │
│                 ( toast / hold cue pill )                 │
│                  [ page actions, centred ]                │
└───────────────────────────────────────────────────────────┘
"""

from __future__ import annotations

import os
import sys
import time

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import edition, i18n, update_check
from ..i18n import mark, tr
from ..storage import registry
from . import theme
from .about_sheet import AboutSheet
from .ambient import AmbientStage
from .backup_flow import BackupFlow
from .backup_sheet import BackupSheet
from .brand import APP_NAME, BrandMark
from .chrome_fade import ChromeFader
from .design import FadeStack, RoundButton, ask_choice, fade_in
from .guide import GuideSheet
from .hub import OTHER_PAD_TEXT, ControllerHub
from .notice import NoticeBar, NoticeWatcher
from .offline import OFFLINE_GRACE_MS, VEIL_WAIT_MS, OfflineVeil
from .page_menu import MenuPanel, PageMenu
from .pages.audio_lights import AudioLightsPage
from .pages.buttons import ButtonsPage
from .pages.dashboard import DashboardPage
from .pages.haptics import HapticsPage
from .pages.history import HistoryPage
from .pages.sensors import SensorsPage
from .pages.settings_page import SettingsPage
from .pages.sticks import SticksPage
from .pages.triggers import TriggersPage
from .pages.troubleshoot import TroubleshootPage
from .popups import LIGHT_HINT, NOTICE, NOTICE_HOLD_S, TOAST, PopupQueue
from .register import RegisterSheet
from .welcome import WelcomeSheet

# the page ids (English, used in code and by the tests); the nav and the list paint them through tr()
XBOX = mark("Compatibility")  # Windows only (Mac games already understand the DualSense, §85): its own page
# The first page. The full app opens on the Overview (the 3D controller). DualHealth Lite has no 3D controller and so no
# Overview: it opens on Sticks (the most used test, calm and useful at once), and the Overview's other half, the status
# chips with the Checkup and Internals-only buttons, becomes its own page, "Checkup", beside the test pages.
OVERVIEW = mark("Overview")
CHECKUP = mark("Checkup")  # Lite only: the Overview page without the 3D controller
if edition.lite():
    PAGES = (mark("Sticks"), mark("Buttons"), mark("Triggers"), mark("Haptics"), mark("Sound & light"),
             mark("Touch & motion"), CHECKUP, mark("History"), *((XBOX,) if sys.platform == "win32" else ()),
             mark("Help"), mark("Settings"))
else:
    PAGES = (OVERVIEW, mark("Sticks"), mark("Buttons"), mark("Triggers"), mark("Haptics"), mark("Sound & light"),
             mark("Touch & motion"), mark("History"), *((XBOX,) if sys.platform == "win32" else ()), mark("Help"),
             mark("Settings"))
DASHBOARD = CHECKUP if edition.lite() else OVERVIEW  # the page DashboardPage is
CORNER = ("Help", "Settings")  # listed after the hairline in the page menu; L1/R1 skip them
NOTICE_ROW = 46  # the health note's own row under the navigation
MIN_HEIGHT = 600
# window chrome per density (§40): 0 = roomy (≥ 1240 px wide), 1 = tighter, 2 = narrow (shorter nav names)
DENSITY = ({"margin": 44, "top": 34, "bottom": 28, "side": 180},
           {"margin": 32, "top": 26, "bottom": 22, "side": 150},
           {"margin": 20, "top": 20, "bottom": 16, "side": 140})
SIDE_W = 180  # brand (left) and the theme button (right) frame the centred menu pill; never squeezed below them
# the opening, after the controller has faded in: the rest of the UI comes in slowly, one piece after another
CHROME_STAGGER_MS = 120  # (200 until 2026-12-15: the owner found the opening too slow)
CHROME_FADE_MS = 1100
CHROME_GIVE_UP_MS = 9000  # the UI never waits longer than this for a 3D controller
# the UI starts to come in this far into the controller's entrance (hero3d.REVEAL_S = 2 s), not after it has settled:
# owner, 2026-12-15, "a 2 second thing instead of 4 seconds without UI" (a skipped intro waited ~3.5 s, measured)
CHROME_INTO_ENTRANCE_MS = 400


class _MoreBelow(QWidget):
    """A soft fade at the bottom edge of a page that scrolls: there is more below (no hard cut-off)."""

    def __init__(self, area: QScrollArea) -> None:
        super().__init__(area)
        self.area = area
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        bar = area.verticalScrollBar()
        bar.valueChanged.connect(lambda _v: self.sync())
        bar.rangeChanged.connect(lambda _a, _b: self.sync())

    def sync(self) -> None:
        bar = self.area.verticalScrollBar()
        vp = self.area.viewport().geometry()
        self.setGeometry(vp.left(), vp.bottom() - 28, vp.width(), 29)
        # only when there is really more below: a few pixels of scroll range painted a "ghost" row (UX audit N-10)
        self.setVisible(bar.maximum() > 24 and bar.value() < bar.maximum())
        self.raise_()

    def paintEvent(self, _e) -> None:  # noqa: N802
        from PySide6.QtGui import QImage, QLinearGradient, QPainter

        # Drawn into an image and masked at the sides: a solid band reaching the edges read as a grey box over the
        # ambient background (final visual audit, 2026-12-12). Now it melts in from the top AND the sides.
        img = QImage(self.size(), QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(Qt.GlobalColor.transparent)
        q = QPainter(img)
        g = QLinearGradient(0, 0, 0, self.height())
        edge = QColor(theme.BG)
        edge.setAlphaF(0.0)
        full = QColor(theme.BG)
        full.setAlphaF(0.88)
        g.setColorAt(0.0, edge)
        g.setColorAt(0.75, full)
        g.setColorAt(1.0, full)
        q.fillRect(img.rect(), g)
        q.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        w = max(1, self.width())
        side = min(160 / w, 0.25)
        h = QLinearGradient(0, 0, w, 0)
        h.setColorAt(0.0, QColor(0, 0, 0, 0))
        h.setColorAt(side, QColor(0, 0, 0, 255))
        h.setColorAt(1 - side, QColor(0, 0, 0, 255))
        h.setColorAt(1.0, QColor(0, 0, 0, 0))
        q.fillRect(img.rect(), h)
        q.end()
        p = QPainter(self)
        p.drawImage(0, 0, img)


class _FitArea(QScrollArea):
    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self.more.sync()


class _WheelRelay(QObject):
    """A page that fits has nothing to scroll, and a scroll area still swallows the wheel then (it never reaches the
    stage behind it). On the Overview the wheel belongs to the 3D controller behind the page (zoom): this filter on the
    area's viewport hands it to the stage, which owns that view. Pages that do scroll keep their wheel."""

    def __init__(self, area: QScrollArea) -> None:
        super().__init__(area)
        self.area = area

    def eventFilter(self, obj, ev) -> bool:  # noqa: N802
        if ev.type() != QEvent.Type.Wheel:
            return False
        bar = self.area.verticalScrollBar()
        if bar.maximum() > bar.minimum():
            return False
        w = self.area.parentWidget()
        while w is not None:
            forward = getattr(w, "_forward", None)
            if forward is not None and forward(ev):
                return True
            w = w.parentWidget()
        return False


def _centred(bar: QWidget) -> QWidget:
    """A page's action row, centred: `actions_bar` puts its stretch first (right-aligned), so one is added after the
    pills too. Done here, once, so every page's row centres the same way (UX explore #3)."""
    lay = bar.layout()
    if isinstance(lay, QHBoxLayout) and lay.count() and lay.itemAt(lay.count() - 1).spacerItem() is None:
        lay.addStretch(1)
    return bar


def fit(page: QWidget) -> QScrollArea:
    """A page in a frameless, transparent scroll area: it fills the space normally and scrolls only when the window
    is too short for it (never squashed or clipped), with a soft fade where more is below."""
    area = _FitArea()
    area.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # not a stop for Tab or the controller's D-pad (§48)
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    area.setWidget(page)
    area.viewport().setAutoFillBackground(False)
    area.viewport().installEventFilter(_WheelRelay(area))
    area.setStyleSheet("QScrollArea { background: transparent; }")
    area.more = _MoreBelow(area)
    return area


UPDATE_FIRST_CHECK_MS = 20000  # the optional update notice: first look, well after the opening (update_notice.py)
UPDATE_RECHECK_MS = 3 * 60 * 60 * 1000  # a long-running app asks again only when a day has passed (due())
UPDATE_RETRY_MS = 30000  # the update line waits for a health note to leave
RESTORE_LOOK_MS = 12000  # a new computer: look for a backup once the window has settled
SOUND_DEFAULTS_DELAY_MS = 15000  # Windows sets the controller's sound up 8–12 s after it connects (§80)


class MainWindow(QMainWindow):
    def __init__(self, simulate: str | None = None) -> None:
        super().__init__()
        self.setWindowTitle(tr("{app}  ·  simulated: {name}", app=APP_NAME, name=simulate) if simulate else APP_NAME)
        if simulate is None:
            from ..monitor import lease

            lease.app_claims()  # the background tracker (if on) releases the controller for us
            from ..monitor import control, settings

            if settings.load()["background_tracking"] and not control.running_pid():
                control.start()  # waits quietly while this window is open, takes over when it closes
        self.hub = ControllerHub(self, simulate=simulate)
        from ..translator.app import AppTranslator

        self.translator = AppTranslator(self.hub)  # Xbox translator (§85): off unless switched on and agreed to
        QTimer.singleShot(0, self.translator.resume)

        stage = AmbientStage()
        self.stage = stage
        self.styler = theme.ScopedStyle(stage, self._style_roots)
        theme.REDUCED_MOTION = stage.reduced_motion
        self._os_motion = theme.os_reduce_motion()  # re-read when the window is activated again (refresh_os_motion)
        root = QVBoxLayout(stage)
        root.setContentsMargins(44, 34, 44, 28)
        root.setSpacing(0)
        self.root = root

        # top-left: name + live status line; top centre: the page menu; top-right: light/dark
        top = QHBoxLayout()
        brand_w = QWidget()
        brand_w.setFixedWidth(SIDE_W)
        brand = QVBoxLayout(brand_w)
        brand.setContentsMargins(0, 0, 0, 0)
        brand.setSpacing(4)
        self.title = BrandMark()  # the DualSense outline + "DualHealth" (§41)
        self.subtitle = QLabel(tr("Looking for a controller…"))
        self.subtitle.setObjectName("subtitle")
        brand.addWidget(self.title)
        brand.addWidget(self.subtitle)
        self.brand_w = brand_w
        top.addWidget(brand_w, 0, Qt.AlignmentFlag.AlignTop)
        top.addStretch(1)
        # one dropdown instead of the section bar (owner, 2026-12-13: "more minimal initial screen"); Help and
        # Settings live in it too, so the top right keeps only light/dark
        self.nav = PageMenu([p for p in PAGES if p not in CORNER], list(CORNER))
        self.nav.changed.connect(self.show_page)
        top.addWidget(self.nav, 0, Qt.AlignmentFlag.AlignTop)
        top.addStretch(1)
        self.theme_btn = RoundButton("theme", tr("Light / dark"))
        self.theme_btn.clicked.connect(self.toggle_theme)
        self.corner_btns = {}
        right = QHBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)  # the theme button lines up with the page menu pill
        right.setSpacing(10)
        right.addStretch(1)
        right.addWidget(self.theme_btn, 0, Qt.AlignmentFlag.AlignTop)
        right_w = QWidget()
        right_w.setLayout(right)
        right_w.setFixedWidth(SIDE_W)
        self.right_w = right_w
        top.addWidget(right_w, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(top)
        # the health note has its own row under the navigation (never on top of a page's text; the page doesn't
        # move when a note appears)
        self.notice_slot = QWidget()
        self.notice_slot.setFixedHeight(NOTICE_ROW)
        root.addWidget(self.notice_slot)

        # pages
        self.stack = FadeStack()
        self.pages = [SticksPage(self.hub), ButtonsPage(self.hub), TriggersPage(self.hub),
                      HapticsPage(self.hub), AudioLightsPage(self.hub), SensorsPage(self.hub), HistoryPage(self.hub),
                      *(self._xbox_page() if XBOX in PAGES else ()),
                      TroubleshootPage(self.hub, self.go),
                      SettingsPage(self.hub, self.set_theme, self.set_reduced_motion)]
        self.dashboard = DashboardPage(self.hub)  # the Overview (3D controller + chips) or Lite's Checkup page
        self.pages.insert(PAGES.index(DASHBOARD), self.dashboard)  # in the order of PAGES
        assert len(self.pages) == len(PAGES)
        for page in self.pages:
            self.stack.addWidget(fit(page))  # a page that can't fit a short window scrolls instead of squashing
        root.addWidget(self.stack, 1)
        self.bottom_gap = QWidget()
        self.bottom_gap.setFixedHeight(14)
        root.addWidget(self.bottom_gap)

        # bottom: the page's action pills, CENTRED (UX explore #3). Each page's bar is right-aligned by its own
        # `actions_bar`, so a stretch is added after it here: the row is then centred whatever the page puts in it, and
        # its anchor (centre line, bottom edge) is the same on every page
        bottom = QHBoxLayout()
        self.hints = QStackedWidget()
        self.actions = QStackedWidget()
        for page in self.pages:
            hint = getattr(page, "hint", None) or QLabel("")
            hint.setObjectName("faint")
            hint.setWordWrap(True)
            self.hints.addWidget(hint)
            acts = getattr(page, "actions", None)  # QWidget.actions is also a method: only a widget counts
            self.actions.addWidget(_centred(acts) if isinstance(acts, QWidget) else QWidget())
        # the actions always get the room their widest row needs; hiding them (veil, sheet) keeps the row's height,
        # so nothing above it ever moves
        self.actions.setMinimumWidth(max(self.actions.widget(i).sizeHint().width()
                                         for i in range(self.actions.count())))
        keep = self.actions.sizePolicy()
        keep.setRetainSizeWhenHidden(True)
        self.actions.setSizePolicy(keep)
        # (light cues are found where a test starts: the last row of the test pages' menu button, ui/cue_menu.py)
        bottom.addWidget(self.hints, 0, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignLeft)
        bottom.addStretch(1)
        bottom.addWidget(self.actions, 0, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignHCenter)
        bottom.addStretch(1)
        root.addLayout(bottom)
        # no hint text any more (owner, 2026-12-13: "it reads too AI"): what it said now lives where it is needed
        # (tooltips on the actions, the test's own instruction, Help ▸ Questions); passing messages use the soft pill
        # above the actions (self.toast)
        self.hints.hide()
        self.setCentralWidget(stage)
        self.menu_panel = MenuPanel(self.nav, stage)

        # Ctrl+1 … Ctrl+9 = Overview … Help (the nine pages before Settings), Ctrl+, = Settings (UX explore #20: the
        # FAQ now says exactly this); nothing happens while the registration sheet is open (#25). Compatibility
        # (Windows) takes no number, so Help stays Ctrl+9 on both systems.
        numbered = [i for i, name in enumerate(PAGES) if name not in (XBOX, "Settings")][:9]
        for n, i in enumerate(numbered, start=1):
            QShortcut(f"Ctrl+{n}", self, activated=lambda i=i: self._shortcut_page(i))
        QShortcut("Ctrl+,", self, activated=lambda: self._shortcut_page(PAGES.index("Settings")))
        QShortcut("Ctrl+M", self, activated=self.toggle_all_sound)
        QShortcut("Esc", self, activated=self._escape)

        # one quiet line under the navigation when the health history shows something new (health/notices.py)
        stage.notice_anchor = self._notice_anchor
        self.notice = NoticeBar(stage)
        self.notice.view.connect(lambda: self.go("History"))
        self.popups = PopupQueue(self._popups_blocked, self)  # every unprompted pop-up waits here for its turn
        self.notices = NoticeWatcher(self.hub, self)
        self.notices.found.connect(self._offer_notice)
        self.pages[PAGES.index("Settings")].notes.toggled.connect(
            lambda on: None if on or self.notice.kind != "health" else self.notice.dismiss(acknowledge=False))
        self.hub.connected.connect(lambda _info: QTimer.singleShot(3000, self.notices.check))

        history = self.pages[PAGES.index("History")]
        history.issues_open.connect(lambda n: self.nav.set_badge("History", n))  # a small number, no badge shape
        self.hub.connected.connect(self._on_connected)
        self.hub.disconnected.connect(
            lambda r: (self.subtitle.setText(tr("Not connected")), self._colour_status(False)))
        self.offline = OfflineVeil(stage, lambda: self.go("Help"), lambda: self.hub.other_pad,
                                   on_demo=None if simulate else self.open_demo)
        from .hold_hint import HoldHint

        self.hold_hint = HoldHint(stage)  # "hold R1 to go to …" on the Buttons page (owner, 2026-12-13)
        self.toast_pill = self.hold_hint  # ONE pill for the cue and the toast, queued (UX explore #15)
        self.register = RegisterSheet(stage)  # first connection of a controller: optional registration (§23, §41)
        self.register.done.connect(self._after_register)
        self.welcome = WelcomeSheet(stage)  # first launch: what the app promises (§84); before the registration
        self.welcome.done.connect(self._after_welcome)
        self.about_sheet = AboutSheet(stage)  # Settings ▸ About
        self.about_sheet.done.connect(self._update_veil)
        self.about_sheet.welcome_again.connect(self._welcome_again)
        # the optional update notice (update_notice.py): off unless switched on in About; one request a day at most
        from ..update_notice import UpdateNotice

        self.update_notice = UpdateNotice(self)
        self.update_notice.found.connect(self._offer_update_notice)
        self.notice.download.connect(lambda _v: update_check.open_download())
        self.about_sheet.update_notice_changed.connect(
            lambda on: QTimer.singleShot(1500, self.update_notice.check_if_due) if on else None)
        self._update_timer = QTimer(self)
        self._update_timer.timeout.connect(self.update_notice.check_if_due)  # at most one request a day (due())
        self._update_timer.start(UPDATE_RECHECK_MS)
        self.backup_flow = BackupFlow(self)  # back up, restore, export, import: off the UI thread (ui/backup_flow.py)
        self.backup_flow.restored.connect(self.after_restore)
        self.backup_sheet = BackupSheet(stage, self.backup_flow)  # Settings ▸ Your data ▸ Backup & sync…
        self.backup_sheet.done.connect(self._update_veil)
        self.guide_sheet = GuideSheet(stage)  # Settings ▸ Guide, Help ▸ How to use DualHealth
        self.guide_sheet.done.connect(self._update_veil)
        from .translator_sheet import TranslatorSheet

        self.translator_sheet = TranslatorSheet(stage)  # the Xbox translator's notice, before it's first switched on
        self.translator_sheet.answered.connect(self._after_translator_sheet)
        from .other_edition_sheet import OtherEditionSheet

        self.other_sheet = OtherEditionSheet(stage)  # Mac: the other edition's .app is also installed (item 19)
        self.other_sheet.finished.connect(self._after_other_sheet)
        self.hub.connected.connect(lambda _i: self._set_offline(False))
        self.hub.disconnected.connect(lambda _r: self._set_offline(True))
        QTimer.singleShot(OFFLINE_GRACE_MS, lambda: self._set_offline(self.hub.ds is None, wait=False))
        self.hub.error.connect(self._say)  # elided like the live line, full text in the tooltip
        self.hub.error.connect(lambda _t: self.offline.update())  # the veil names a PS4/PS3 pad when there is one
        self.hub.state.connect(self._on_state)
        self._transport = ""
        self.setMinimumSize(*self.minimum_for())
        self.resize(*initial_size(self.minimumSize().toTuple()))
        self.hub.start()

        from ..monitor import settings as app_settings
        from ..sound import player

        cfg = app_settings.load()
        self.sound = player()
        self._bloom_targets = [brand_w, self.nav, right_w, self.stack, self.hints, self.actions]
        self.hero = self.dashboard.hero  # the 3D controller (Lite: its stand-in): it arrives first, the UI follows
        self._chrome_in = False
        self._arrived = False  # the UI has bloomed in (popups.py waits for it)
        self._intro_over = False  # the opening titles are gone
        # the 3D view fills the window behind everything: while it is zoomed in on, the chrome steps back (fades, and
        # lets the mouse through), and returns as the camera comes out
        self.fader = ChromeFader([brand_w, self.nav, right_w, self.stack, self.actions], self)
        self.hero.zoomChanged.connect(self.fader.set_level)
        from .. import about

        # due once per WELCOME_VERSION; the simulator (tests, tools) skips it unless asked, like the registration
        self._welcome_pending = about.welcome_due(cfg) and (simulate is None or os.environ.get("DSH_WELCOME") == "1")
        self._intro_due = (cfg.get("intro", True) and not self.stage.reduced_motion
                           and (simulate is None or os.environ.get("DSH_INTRO") == "1"))
        # the opening titles bring their own music; without them, a soft bloom as the app opens
        self.sound.set_volume(cfg.get("sound_volume", 0.5), cfg.get("music_volume", 0.5))
        self.sound.start(cfg["sounds"], cfg["music"], intro="intro" if self._intro_due else True)
        from .activity import activity
        from .gamepad_nav import GamepadNav

        activity().watch(self)  # §44: one answer to "is anyone looking?" for everything that animates or plays
        self.gamepad = GamepadNav(self)  # §48: move around the app with the controller itself
        self.gamepad.enabled = cfg.get("controller_nav", True)
        self.pages[PAGES.index("Settings")].pad.toggled.connect(lambda on: setattr(self.gamepad, "enabled", on))
        activity().changed.connect(self._on_activity)
        from . import session_end

        app = QApplication.instance()
        self._session_filter = session_end.install(app, self.shutdown_once)  # Windows log off: close tidily first
        self._quit_hooked = self.hook_quit(app)

    def hook_quit(self, app, platform: str = sys.platform) -> bool:
        """Windows: app.quit() skips closeEvent, so aboutToQuit runs the same tidy close (§71). Windows only, as the
        owner decided: the Mac's quit path stays exactly as it was (§80)."""
        if app is None or platform != "win32":
            return False
        app.aboutToQuit.connect(self._quitting)
        return True

    def _quitting(self) -> None:
        try:
            self.shutdown_once()
        except RuntimeError:  # the window is already gone (shiboken)
            pass

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        if not getattr(self, "_bloomed", False):
            self._bloomed = True
            if self._intro_due:
                from .intro import PAGE_LINES_S, IntroOverlay

                self.intro = IntroOverlay(self.stage)
                self._hide_chrome()  # under the titles; it blooms in as they leave
                self.intro.preload.connect(self.hero.preload)  # the 3D controller is made as the titles end
                self.hero.hold_reveal(True)  # the controller's entrance waits for the titles to dissolve...
                self.intro.set_ready_check(self.hero.handoff_ready)  # ...which waits for the 3D page under them
                self.intro.handoff.connect(lambda: self.hero.show_waves(PAGE_LINES_S))  # its lines come on (covered)...
                self.hero.wavesStarted.connect(self.intro.begin_dissolve)  # ...and then the titles thin out
                self.stage.cover(True)  # the stage's own waves are covered: don't repaint them 60x a second
                self.intro.handoff.connect(lambda: self.stage.cover(False))  # (they carry on, same clock, as it thins)
                self.intro.finished.connect(lambda: self.stage.cover(False))
                self.intro.revealing.connect(lambda: self.hero.hold_reveal(False))
                self.intro.revealing.connect(lambda: self._bloom(delay_ms=0))  # ...and the UI for the entrance
                self.intro.finished.connect(lambda: setattr(self, "intro", None))
                self.intro.finished.connect(lambda: setattr(self, "_intro_over", True))
                self.intro.finished.connect(self._update_veil)  # "No controller found" waited for the titles
                self.intro.start()
            else:
                self.stage.settle_waves()  # no titles, no whip: the slow background motion from the first frame
                self._bloom()

    # ------------------------------------------------------------------------------------------ controller nav
    def current_page_name(self) -> str:
        return PAGES[self.stack.currentIndex()]

    def toast(self, text: str, seconds: float = 4.0) -> None:
        """A passing message, bottom centre above the actions, fades by itself (waits while a hold cue is on)."""
        self.toast_pill.show_text(text, int(seconds * 1000))

    def neighbour(self, delta: int) -> str:
        """The section name L1 (-1) / R1 (+1) would open from here, for the hold cue on Buttons."""
        return PAGES[self._stepped(delta)]

    def _stepped(self, delta: int) -> int:
        """Where L1 (-1) / R1 (+1) lead. Help and Settings are outside the cycle: from them L1 goes to the last
        section (History) and R1 to the first (Overview), instead of both landing on Overview (UX explore #21)."""
        count = len(self.nav.items)
        i = self.stack.currentIndex()
        if i >= count:
            return count - 1 if delta < 0 else 0
        return (i + delta) % count

    def step_page(self, delta: int) -> None:
        """L1/R1: the previous/next section name (Help and Settings are in the page menu, not in this cycle)."""
        self.nav.select(self._stepped(delta))

    def _shortcut_page(self, i: int) -> None:
        if not any(s.isVisible() for s in self._sheets()):
            self.nav.select(i)

    def _escape(self) -> None:
        """Esc: cancel a running calibration on the page in front (UX audit P2-8), otherwise close the health note."""
        page = self.pages[self.stack.currentIndex()] if self.stack.currentIndex() < len(self.pages) else None
        if self.translator_sheet.isVisible():
            self.translator_sheet.close_sheet(False)  # Esc declines the Xbox translator's notice
            return
        if self.guide_sheet.isVisible():  # the window's Esc shortcut gets the key before the sheet does
            self.guide_sheet.close_sheet()
            return
        if self.backup_sheet.isVisible():
            self.backup_sheet.close_sheet()
            return
        if self.other_sheet.isVisible():
            self.other_sheet.not_now()  # Esc is "Not now"
            return
        if self.nav.is_open():
            self.menu_panel.close_menu()
            return
        if self.hero.stop_light_edit():  # "Move light" is on: Esc puts the drag back to the camera
            return
        for card in (getattr(page, "calibrate", None), getattr(page, "range_fix", None)):
            if card is not None and card.isVisible() and card.cancellable():
                card.cancel()
                return
        self.notice.close_by_user()

    def on_back(self) -> None:
        """○ on the controller: skip the intro, close the registration sheet or the health note."""
        if getattr(self, "intro", None) is not None and self.intro.isVisible():
            self.intro.skip()
        elif self.welcome.isVisible() and self.welcome.isEnabled():
            self.welcome.dismiss()
        elif self.about_sheet.isVisible():
            self.about_sheet.close_sheet()
        elif self.guide_sheet.isVisible():
            self.guide_sheet.close_sheet()
        elif self.backup_sheet.isVisible():
            self.backup_sheet.close_sheet()
        elif self.register.isVisible() and self.register.isEnabled():
            self.register.skip()
        elif self.translator_sheet.isVisible():
            self.translator_sheet.close_sheet(False)  # ○ declines, never agrees
        elif self.other_sheet.isVisible():
            self.other_sheet.not_now()  # ○ is "Not now"
        elif self.notice.isVisible():
            self.notice.close_by_user()

    def _on_activity(self, level: str) -> None:
        from .activity import FRONT

        self.sound.set_active(level == FRONT)
        # §95: the 3D view follows too: a lower frame cap behind another app; nothing drawn or pushed when away
        view = getattr(getattr(self, "hero", None), "view", None)
        if view is not None and hasattr(view, "set_activity"):
            view.set_activity(level)
        elif view is not None and view.isVisible():
            view.set_paused(level != FRONT)

    def _hide_chrome(self) -> None:
        from PySide6.QtWidgets import QGraphicsOpacityEffect

        for w in self._bloom_targets:
            eff = QGraphicsOpacityEffect(w)
            eff.setOpacity(0.0)
            w.setGraphicsEffect(eff)

    def _bloom(self, delay_ms: int = 350) -> None:
        """The app opening. The 3D controller comes first (it fades in on its own, see ControllerHero); 0.4 s into its
        entrance the rest starts to arrive, slowly and one piece after another: brand, navigation, the theme button,
        the page and its actions, then the view pill. Nothing moves with reduced motion on. If 3D is not coming (off,
        unavailable, failed), the UI does not wait."""
        if self._chrome_in:
            return
        if self.stage.reduced_motion:
            self._chrome_in = True
            for w in self._bloom_targets:
                w.setGraphicsEffect(None)
            self._chrome_arrived()
            return
        hero = self.hero
        if hero.expects_3d() and not hero.has_entered:
            self._hide_chrome()  # still hidden: the controller is on its way
            hero.entered.connect(lambda: self._bloom_chrome(250), Qt.ConnectionType.SingleShotConnection)
            if hero.entrance_started_at is not None:  # it has begun already (the titles released it just now)
                self._chrome_into_entrance(hero.entrance_started_at)
            else:
                hero.entering.connect(lambda: self._chrome_into_entrance(hero.entrance_started_at),
                                      Qt.ConnectionType.SingleShotConnection)
            QTimer.singleShot(CHROME_GIVE_UP_MS, lambda: self._bloom_chrome(0))
            return
        self._bloom_chrome(delay_ms)

    def _chrome_into_entrance(self, started: float | None) -> None:
        """The UI comes in CHROME_INTO_ENTRANCE_MS after the controller's entrance began, while it settles."""
        gone_ms = 0 if started is None else int((time.monotonic() - started) * 1000)
        QTimer.singleShot(max(0, CHROME_INTO_ENTRANCE_MS - gone_ms), lambda: self._bloom_chrome(0))

    def _bloom_chrome(self, delay_ms: int) -> None:
        if self._chrome_in:
            return
        self._chrome_in = True
        from PySide6.QtCore import QEasingCurve, QPropertyAnimation
        from PySide6.QtWidgets import QGraphicsOpacityEffect

        last = 0
        for k, w in enumerate(self._bloom_targets):
            eff = QGraphicsOpacityEffect(w)
            eff.setOpacity(0.0)
            w.setGraphicsEffect(eff)
            anim = QPropertyAnimation(eff, b"opacity", w, duration=CHROME_FADE_MS, startValue=0.0, endValue=1.0,
                                      easingCurve=QEasingCurve.Type.OutCubic)
            anim.finished.connect(lambda w=w: w.setGraphicsEffect(None))
            QTimer.singleShot(delay_ms + CHROME_STAGGER_MS * k, anim.start)
            last = delay_ms + CHROME_STAGGER_MS * k + CHROME_FADE_MS
        QTimer.singleShot(delay_ms + CHROME_STAGGER_MS * len(self._bloom_targets), self.hero.show_chrome)
        QTimer.singleShot(last + 50, self._chrome_arrived)

    def _chrome_arrived(self) -> None:
        """The opening is over: the chrome may now step back for a close-up."""
        self.hero.show_chrome(True)
        self.fader.enabled = True
        self._arrived = True
        self._maybe_welcome()
        self._maybe_other_edition()
        QTimer.singleShot(UPDATE_FIRST_CHECK_MS, self.update_notice.check_if_due)  # quietly, after the opening
        QTimer.singleShot(RESTORE_LOOK_MS, self._look_for_backup)

    def toggle_all_sound(self) -> None:
        """Ctrl+M: everything quiet in one go (or back on); the Settings switches follow."""
        page = self.pages[PAGES.index("Settings")]
        on = not (page.sounds.on or page.music.on)
        for switch in (page.sounds, page.music):
            if switch.on != on:
                switch.set_on(on, emit=True)

    def _settle_notice(self) -> None:
        if self.notice.isVisible():
            self.notice._reposition()

    def _offer_notice(self, cid: str, pending: list) -> None:
        """The health note never shows straight away: it waits for the intro to be over and a calm moment, and goes
        before any other unprompted pop-up (ui/popups.py). Nothing to say (or it was switched off) is not a pop-up."""
        if not pending:
            self.popups.cancel("notice")
            self.notice.show_notices(cid, pending)
            return
        self.popups.offer("notice", lambda: self.notice.show_notices(cid, pending), self.notice.isVisible,
                          NOTICE, hold_s=NOTICE_HOLD_S)

    def _offer_update_notice(self, version: str) -> None:
        """The optional update line waits its turn like every unprompted pop-up, and never covers a health note."""
        def show() -> bool:
            if self.notice.isVisible() and self.notice.kind != self.notice.UPDATE:  # a health note is up: later
                QTimer.singleShot(UPDATE_RETRY_MS, lambda: self._offer_update_notice(version))
                return False
            from .. import update_notice

            update_notice.mark_shown(version)  # once per version, however it ends
            return self.notice.show_update(version)

        self.popups.offer("update-notice", show, self.notice.isVisible, LIGHT_HINT, hold_s=NOTICE_HOLD_S)

    def _look_for_backup(self) -> None:
        """A computer with no history yet, and a backup from another computer in its cloud folder: offered once. Like
        the registration, the simulator skips it unless asked (tests never look in a cloud folder)."""
        if self.hub.simulate is not None and os.environ.get("DSH_RESTORE_OFFER") != "1":
            return
        self.backup_flow.look_for_offer(self.popups)

    def _popups_blocked(self) -> bool:
        """True while the app has not arrived or something is in the way: the opening titles, the UI still blooming
        in, the window hidden, any sheet (welcome, registration, other edition, About, guide, translator), a menu."""
        if not self.isVisible() or self.isMinimized():
            return True
        if (self._intro_due and not self._intro_over) or not self._arrived or self._welcome_pending:
            return True
        if any(s.isVisible() for s in self._sheets()) or (hasattr(self, "nav") and self.nav.is_open()):
            return True
        return QApplication.activePopupWidget() is not None

    def _notice_anchor(self) -> tuple[float, float]:
        slot = self.notice_slot.mapTo(self.stage, self.notice_slot.rect().topLeft())
        row = self.notice_slot.height()  # the note is centred in its own row (short windows have a shorter one)
        return self.stage.width() / 2, slot.y() + (row - self.notice.height()) / 2

    # ------------------------------------------------------------------------------------------ sizing
    def _needs(self, level: int) -> int:
        """Width the top row needs at a density: brand · gap · nav · gap · round buttons, plus the margins."""
        m = DENSITY[level]
        return self.nav.width_for(level) + 2 * m["side"] + 2 * m["margin"] + 2 * 16

    def minimum_for(self) -> tuple[int, int]:
        """The smallest window where nothing overlaps: the narrow layout's chrome, and a page area that still shows
        a whole hero (pages scroll below that)."""
        return self._needs(len(DENSITY) - 1), MIN_HEIGHT

    def apply_density(self, width: int, height: int) -> None:
        """Roomy on big windows, tighter on small ones (§40). Chosen by width; short windows also trim vertical
        margins."""
        level = next((k for k in range(len(DENSITY)) if self._needs(k) <= width), len(DENSITY) - 1)
        m = DENSITY[level]
        short = height < 720
        top, bottom = (16, 14) if short else (m["top"], m["bottom"])
        self.root.setContentsMargins(m["margin"], top, m["margin"], bottom)
        self.brand_w.setFixedWidth(m["side"])
        self.right_w.setFixedWidth(m["side"])
        self.notice_slot.setFixedHeight(NOTICE_ROW - 8 if short else NOTICE_ROW)
        self.bottom_gap.setFixedHeight(8 if short else 14)
        self.nav.set_density(level)
        self.density = level

    def resizeEvent(self, e) -> None:  # noqa: N802
        self.apply_density(e.size().width(), e.size().height())
        super().resizeEvent(e)
        if self.notice.isVisible():
            self.notice._reposition()
            QTimer.singleShot(0, self._settle_notice)  # the layout has its new rows only after this event
        self._update_veil()

    def open_demo(self) -> None:
        """"No DualSense? Try a demo": the app on a simulated healthy controller, in its own window and data folder."""
        from .. import launch

        if not launch.open_demo():
            self.toast(tr("The demo couldn't start."))

    def go(self, name: str) -> None:
        i = PAGES.index(name)
        if self.nav.index == i:
            self.show_page(i)  # already there: just undo the button's own check toggle
        else:
            self.nav.select(i, quiet=True)  # the button that sent us here already made its sound

    def _set_offline(self, offline: bool, wait: bool = True) -> None:
        """No controller: live pages are veiled with one calm sentence, instead of showing a perfectly 'healthy'
        controller at rest (UX audit P1-2). Help, History and Settings stay fully usable. A drop waits VEIL_WAIT_MS
        before veiling, so a quick reconnect (a cable wiggle, the app restarting the controller) never flashes
        "No controller found"; coming back lifts it at once."""
        self._offline = offline
        # perf_counter: time.monotonic() ticks every ~15.6 ms on Windows (Python < 3.13), so the check below, run by
        # a timer at VEIL_WAIT_MS + 20, could read "not yet" and never run again: the veil never came (2026-12-14)
        self._offline_since = time.perf_counter() - (0 if wait else VEIL_WAIT_MS / 1000)
        if offline and wait:
            QTimer.singleShot(VEIL_WAIT_MS + 20, self._update_veil)
        self._update_veil()

    def _update_veil(self) -> None:
        if not hasattr(self, "offline"):
            return
        if hasattr(self, "register") and self.register.isVisible():
            self.register.setGeometry(self._veil_rect())
        for sheet in ((self.welcome, self.about_sheet, self.guide_sheet, self.backup_sheet)
                      if hasattr(self, "backup_sheet") else ()):
            if sheet.isVisible():
                sheet.setGeometry(self._veil_rect())
        if hasattr(self, "translator_sheet") and self.translator_sheet.isVisible():
            self.translator_sheet.setGeometry(self._veil_rect())
        if hasattr(self, "other_sheet") and self.other_sheet.isVisible():
            self.other_sheet.setGeometry(self._veil_rect())
        live = PAGES[self.stack.currentIndex()] not in ("History", XBOX, "Help", "Settings")
        settled = time.perf_counter() - getattr(self, "_offline_since", 0.0) >= VEIL_WAIT_MS / 1000
        # the titles first: "No controller found" came up over the intro 2.5 s in and covered it, so someone without
        # a controller sat on that sentence until the intro was over (owner, 2026-12-15). It comes with the UI instead.
        titles = getattr(self, "_intro_due", False) and not getattr(self, "_intro_over", False)
        veiled = getattr(self, "_offline", False) and live and settled and not titles
        self.offline.set_shown(veiled, self._veil_rect())
        self._cover_actions(veiled, "veil")
        self._cover_actions(any(s.isVisible() for s in self._sheets()), "sheet")

    def _sheets(self) -> list:
        """The opaque sheets that can cover the page: registration, welcome, About, the Xbox translator's notice."""
        return [getattr(self, n) for n in ("register", "welcome", "about_sheet", "guide_sheet", "translator_sheet",
                                           "other_sheet", "backup_sheet")
                if hasattr(self, n)]

    def _cover_actions(self, covered: bool, who: str) -> None:
        """The page's action pills are hidden (not just dimmed) while a veil or the registration sheet covers the
        page, and can't be tabbed to either (UX explore #24, #25). The row keeps its size: nothing moves."""
        owners = getattr(self, "_covering", set())
        owners.add(who) if covered else owners.discard(who)
        self._covering = owners
        self.actions.setVisible(not owners)
        if hasattr(self, "nav"):
            self.nav.setEnabled(not owners & {"sheet", "translator"})  # the menu pill can't be reached under a sheet
        if hasattr(self, "hero"):
            self.hero.set_covered(bool(owners & {"sheet", "translator"}))  # the 3D corner controls leave too

    def _veil_rect(self):
        top = self.notice_slot.geometry().bottom() + 1
        return self.stage.rect().adjusted(0, top, 0, 0)

    def show_page(self, i: int) -> None:
        for name, b in self.corner_btns.items():
            b.setChecked(PAGES.index(name) == i)
        if PAGES[i] == "History" and self.notice.isVisible() and self.notice.kind == "health":
            self.notice.dismiss()  # seen: the History screen has the detail
        changed = self.stack.currentIndex() != i
        if PAGES[i] != "Buttons" and hasattr(self, "hold_hint"):
            self.hold_hint.dismiss()  # the hold cue belongs to Buttons only
        self.stack.setCurrentIndex(i)
        self.hints.setCurrentIndex(i)
        QTimer.singleShot(0, self._update_veil)
        self.actions.setCurrentIndex(i)
        if changed and not self.stage.reduced_motion and self.actions.graphicsEffect() is None:
            for w in (self.hints.currentWidget(), self.actions.currentWidget()):  # they arrive with the page
                fade_in(w, theme.DURATION_SLOW)

    def _on_connected(self, info) -> None:
        self._transport = info.transport_name
        self._controller_name = registry.display_name(info.mac, "")
        if registry.needs_asking(info.mac) and (self.hub.simulate is None or os.environ.get("DSH_REGISTER") == "1"):
            QTimer.singleShot(400, self.ask_registration)
        if sys.platform == "win32" and self.hub.simulate is None and info.transport_name == "USB":
            QTimer.singleShot(SOUND_DEFAULTS_DELAY_MS, self.check_sound_defaults)

    def check_sound_defaults(self, read=None) -> str:
        """Windows: say once if Windows made the controller the PC's speaker or microphone (it does after a plug-in
        on a new port, §81). Only read, never changed; said again only if what Windows chose changes."""
        from ..diagnostics import windows_audio

        roles = windows_audio.switched_to_controller(*(() if read is None else (read,)))
        if tuple(roles) == getattr(self, "_sound_defaults_told", ()):
            return ""
        self._sound_defaults_told = tuple(roles)
        text = windows_audio.switched_text(roles)
        if text:  # nobody asked for it: it waits its turn like every other unprompted pop-up
            self.popups.offer("sound-defaults", lambda: self.toast(text, 9.0), self.toast_pill.isVisible, TOAST,
                              hold_s=9.0)
        return text

    def ask_registration(self, force: bool = False) -> None:
        """Show the sheet once the intro is over; never on top of another flow."""
        info = self.hub.info
        if info is None:
            return
        if getattr(self, "intro", None) is not None and self.intro.isVisible():
            if not getattr(self, "_ask_after_intro", False):  # several reconnects during the intro: one ask
                self._ask_after_intro = True
                self.intro.finished.connect(lambda: QTimer.singleShot(900, self.ask_registration))
            return
        if getattr(self, "_welcome_pending", False) or self.welcome.isVisible():
            return  # the welcome comes first; _after_welcome asks again
        if self.other_sheet.isVisible():
            return  # the other-edition question comes first; _after_other_sheet asks again
        if self.register.isVisible() and self.register.mac == info.mac:
            return  # already open (a reconnect): keep what's been typed
        if force or registry.needs_asking(info.mac):
            if self.nav.is_open():
                self.menu_panel.close_menu(back_to_pill=False)
            self.register.open_for(info.mac, info.firmware.hw_info if info.firmware else None, self._veil_rect())
            self._cover_actions(True, "sheet")  # the page behind is hidden whole, and the menu pill is off (#25)

    # ------------------------------------------------------------------------------------------ welcome (§84)
    def _maybe_welcome(self) -> None:
        """First launch: the notice comes once the app has fully arrived (the intro, the controller's entrance alone,
        then the UI), over the settled window, and before the controller is registered. Never over another flow."""
        if not getattr(self, "_welcome_pending", False) or getattr(self, "_welcome_queued", False):
            return
        self._welcome_queued = True
        intro = getattr(self, "intro", None)
        if intro is not None and intro.isVisible():  # still dissolving: wait for the titles to be gone
            intro.finished.connect(lambda: QTimer.singleShot(600, self.show_welcome))
        else:
            QTimer.singleShot(900, self.show_welcome)

    def show_welcome(self, force: bool = False) -> None:
        """Open the notice (force: Settings ▸ About ▸ Read the welcome again)."""
        if self.welcome.isVisible():
            return
        if not force and not getattr(self, "_welcome_pending", False):
            return
        if self.register.isVisible():  # (a re-read from Settings while the registration is open: not now)
            return
        if self.nav.is_open():
            self.menu_panel.close_menu(back_to_pill=False)
        self.welcome.open_at(self._veil_rect())
        self._cover_actions(True, "sheet")

    def _after_welcome(self, acknowledged: bool) -> None:
        first = getattr(self, "_welcome_pending", False)
        self._welcome_pending = False
        self._update_veil()
        if first and self.hub.info is not None:  # the controller was waiting for its turn
            QTimer.singleShot(400, self.ask_registration)

    # ------------------------------------------------------------------------------------------ other edition (item 19)
    OTHER_TRIES, OTHER_RETRY_MS = 90, 2000  # waits for the welcome, the registration, any sheet: up to three minutes

    def _maybe_other_edition(self) -> None:
        """Mac, packaged app: once the app has arrived, if the OTHER edition's .app is also installed, ask whether to
        move it to the Bin (only one edition should be installed). Once per launch; "Not now" asks again next launch.
        Never over another sheet: it waits its turn."""
        from .. import other_edition

        if getattr(self, "_other_checked", False) or not other_edition.eligible():
            return
        self._other_checked = True
        self._other_tries = 0
        QTimer.singleShot(1200, self._show_other_edition)

    def _show_other_edition(self) -> None:
        from .. import other_edition

        if not self.isVisible():
            return
        busy = (any(s.isVisible() for s in self._sheets()) or getattr(self, "_welcome_pending", False)
                or (getattr(self, "intro", None) is not None and self.intro.isVisible()))
        if busy:  # the welcome, then the registration, come first
            self._other_tries += 1
            if self._other_tries < self.OTHER_TRIES:
                QTimer.singleShot(self.OTHER_RETRY_MS, self._show_other_edition)
            return
        other = other_edition.find_other()
        if other is None:
            return
        if self.nav.is_open():
            self.menu_panel.close_menu(back_to_pill=False)
        self.other_sheet.open_for(other, self._veil_rect(), running=other_edition.is_running())
        self._cover_actions(True, "sheet")

    def _after_other_sheet(self) -> None:
        self._update_veil()
        if self.hub.info is not None:  # the controller connected while this was open: its registration was waiting
            QTimer.singleShot(400, self.ask_registration)

    def show_about(self) -> None:
        """Settings ▸ About."""
        if any(s.isVisible() for s in self._sheets()):
            return
        if self.nav.is_open():
            self.menu_panel.close_menu(back_to_pill=False)
        self.about_sheet.open_at(self._veil_rect())
        self._cover_actions(True, "sheet")

    def show_backup(self) -> None:
        """Settings ▸ Your data ▸ Backup & sync…"""
        if any(s.isVisible() for s in self._sheets()):
            return
        if self.nav.is_open():
            self.menu_panel.close_menu(back_to_pill=False)
        self.backup_sheet.open_at(self._veil_rect())
        self._cover_actions(True, "sheet")

    def after_restore(self) -> None:
        """A backup was restored: what the window shows from the old data is reloaded (the history, the switches)."""
        self._controller_name = registry.display_name(self.hub.info.mac, "") if self.hub.info is not None else ""
        self.pages[PAGES.index("History")].refresh(force=True)
        settings_page = self.pages[PAGES.index("Settings")]
        settings_page._reset_after_wipe()  # it re-reads the settings and shows (and applies) them
        from ..monitor import settings as app_settings

        settings_page.track.set_on(bool(app_settings.load().get("background_tracking")))  # the wipe turns it off; a
        self.backup_sheet.sync()  # restore starts the tracker again if it was on

    def show_guide(self, topic: str | None = None) -> None:
        """Settings ▸ Guide, or the first row of Help: the illustrated guide, on its list of topics (or on one)."""
        if any(s.isVisible() for s in self._sheets()):
            return
        if self.nav.is_open():
            self.menu_panel.close_menu(back_to_pill=False)
        self.guide_sheet.open_at(self._veil_rect(), topic)
        self._cover_actions(True, "sheet")

    def _welcome_again(self) -> None:
        """About ▸ Read the welcome again: the About sheet leaves, then the notice opens."""
        self.about_sheet.hide()
        self.show_welcome(force=True)

    def after_wipe(self) -> None:
        """Settings ▸ Your data ▸ Delete everything has run: what the window shows from the old data is cleared. The
        welcome is due again (its flag went with the settings) and shows the next time the app starts; the controller
        is asked about again when it next connects."""
        self._controller_name = ""
        self.subtitle.setText(self.hub.info.transport_name if self.hub.info is not None else tr("Not connected"))
        self.pages[PAGES.index("History")].refresh(force=True)

    def _xbox_page(self) -> tuple:
        from .pages.xbox import XboxPage

        return (XboxPage(self.hub),)

    def ask_translator(self) -> None:
        """Compatibility ▸ Xbox translator, first time on: the notice. Agreeing accepts it and switches on (§85)."""
        if any(s.isVisible() for s in self._sheets()):
            return
        if self.nav.is_open():
            self.menu_panel.close_menu(back_to_pill=False)
        self.translator_sheet.open_at(self._veil_rect())
        self._cover_actions(True, "translator")

    def _after_translator_sheet(self, agreed: bool) -> None:
        self._cover_actions(False, "translator")
        self._update_veil()
        if agreed:
            from ..translator import notice

            notice.accept()
            self.translator.set_enabled(True)
        else:
            self.translator.changed.emit()  # the switch goes back to off

    def _after_register(self) -> None:
        self._update_veil()  # the sheet is gone: the pills and the menu pill come back
        info = self.hub.info
        if info is not None:
            self._controller_name = registry.display_name(info.mac, "")
        self.subtitle.setText(f"{info.transport_name}")

    def _on_state(self, s) -> None:
        cal = self.hub.info.calibration if self.hub.info else None
        if cal is not None:
            ax, _ay, az = cal.accel_g(s.accel_raw)
            self.stage.set_tilt(ax, az)
        pressed = bool(s.buttons.pressed())
        if pressed and not getattr(self, "_was_pressed", False):
            self.stage.pulse()
        self._was_pressed = pressed
        if self._transport:
            self._status_line(s)

    def _status_line(self, s) -> None:
        """Battery first (the part that matters), then the name or the link: "80–90% · charging · Bluetooth". When the
        150 px line is too short the link shortens to "BT" before anything is elided (audit N-5). Low and not
        charging (under 20 %): the word "low" and the watch colour, so an empty pad never looks like a full one
        (N-6)."""
        charging = s.charging.name in ("CHARGING", "FULL")
        charge_word = {"CHARGING": tr("charging"), "FULL": tr("full")}.get(s.charging.name, "")
        charge = f"  ·  {charge_word}" if charge_word else ""
        low = s.battery_range[1] <= 20 and not charging
        battery = tr("{battery} low", battery=s.battery_label) if low else s.battery_label
        name = getattr(self, "_controller_name", "")
        short = "BT" if self._transport == "Bluetooth" else self._transport
        room = max(60, self.brand_w.width() - 4)
        key = (battery, charge, name, self._transport, room, low)
        if key == getattr(self, "_status_key", None):  # nothing the line says has changed: skip the text measuring
            return
        self._status_key = key
        fm = self.subtitle.fontMetrics()
        text = ""
        # a named controller keeps its name (the link is in the tooltip); only the name is shortened if it must be
        first = name.split()[0] if name else ""  # "Main controller" → "Main": a whole word, never "Mai…"
        for who in ((name, first) if name else (self._transport, short)):
            candidate = f"{battery}{charge}  ·  {who}"
            if fm.horizontalAdvance(candidate) <= room:
                text = candidate
                break
        if not text:
            text = fm.elidedText(f"{battery}{charge}  ·  {name or short}", Qt.TextElideMode.ElideRight, room)
        text = i18n.bidi(text)  # Arabic: "80–90%" and "USB" keep their own order inside the line
        if self.subtitle.text() != text:
            self.subtitle.setText(text)
            parts = [name] if name else []
            parts += [self._transport, s.battery_label]
            parts += [charge_word] if charge_word else []
            parts += [tr("charge soon")] if low else []
            self.subtitle.setToolTip("  ·  ".join(parts))
        self._colour_status(low)

    def _colour_status(self, low: bool) -> None:
        key = (low, theme.MODE)  # the watch colour differs per theme
        if key != getattr(self, "_low_shown", None):
            self._low_shown = key
            self.subtitle.setStyleSheet(f"color: {theme.WATCH};" if low else "")

    def _say(self, text: str) -> None:
        """A status from the hub (errors, "PS4 pad: not supported"): never clipped mid-word in the 140–150 px line.
        An older pad is just "DualShock 4 found": the veil in the middle says the rest, once (UX explore #24)."""
        other = getattr(self.hub, "other_pad", None)
        name, _sep, family = other.partition(" (") if other else ("", "", "")
        if other and text == tr(OTHER_PAD_TEXT, family=family.rstrip(")")):
            text = tr("{pad} found", pad=name)
        fm = self.subtitle.fontMetrics()
        self.subtitle.setText(fm.elidedText(text, Qt.TextElideMode.ElideRight, max(60, self.brand_w.width() - 4)))
        self.subtitle.setToolTip(text)
        self._colour_status(False)

    def set_reduced_motion(self, on: bool) -> None:
        on = bool(on) or theme.os_reduce_motion()  # the computer's own Reduce motion always wins over the switch
        self.stage.set_reduced_motion(on)
        theme.REDUCED_MOTION = on
        for page in self.pages:  # the 3D controller on the Overview: no idle float, no camera glides
            hook = getattr(page, "set_reduced_motion", None)
            if callable(hook):
                hook(on)

    def refresh_os_motion(self) -> None:
        """The computer's Reduce motion may have changed while the app was in the background: read it again and, if it
        did, apply it at once (no restart). It always wins; when it goes off the app's own saved choice is back in
        charge. Nothing happens while it is unchanged, so an explicit change from Settings is never overridden."""
        from ..monitor import settings

        if not hasattr(self, "_os_motion") or not getattr(self, "pages", None):
            return  # still being built
        now = theme.os_reduce_motion()
        if now == self._os_motion:
            return
        self._os_motion = now
        for page in self.pages:
            sync = getattr(page, "sync_os_motion", None)
            if callable(sync):
                sync()
        self.set_reduced_motion(theme.motion_reduced(settings.load().get("reduced_motion")))

    def changeEvent(self, e) -> None:  # noqa: N802
        super().changeEvent(e)
        if e.type() == QEvent.Type.ActivationChange and self.isActiveWindow():
            self.refresh_os_motion()

    def set_theme(self, mode: str) -> None:
        if mode != theme.MODE:
            self.toggle_theme()

    def toggle_theme(self) -> None:
        """The restyle runs one event-loop turn after the click, so the click's own sound has already started
        cleanly in the audio buffer before every widget is repolished (the stall that made it crackle)."""
        mode = "dark" if theme.MODE == "light" else "light"
        QTimer.singleShot(30, lambda: self._apply_theme(mode))

    def _style_roots(self) -> list[QWidget]:
        """The widgets that carry the theme's style sheet (theme.ScopedStyle): everything on the stage, with the pages
        of the stack one by one (a page is restyled when it is shown, not with its hidden siblings)."""
        roots: list[QWidget] = []
        for child in self.stage.children():
            if not isinstance(child, QWidget) or child.isWindow():
                continue
            if child is self.stack:
                roots.extend(self.stack.widget(i) for i in range(self.stack.count()))
            else:
                roots.append(child)
        return roots

    def _apply_theme(self, mode: str) -> None:
        self._status_key = None  # the status line is re-coloured for the new theme on the next state
        if mode == theme.MODE:
            return
        self.styler.switch(mode)  # the visible widgets now, the hidden pages when they are next shown
        for w in self.findChildren(QWidget):
            if w.isVisible():
                w.update()
        self.update()
        theme.save_mode(mode)  # the settings write (fsync) after the visible change, not before it

    def closeEvent(self, event) -> None:  # noqa: N802
        if not self._close_allowed():
            event.ignore()  # "Keep the window open" (or Esc): nothing is closed, nothing is lost
            return
        self.shutdown_once()
        super().closeEvent(event)

    def _close_allowed(self) -> bool:
        """The translator on means a game may be using the virtual controller: closing the window would take it
        away, so ask first (item 18). Only for a person closing the window: quitting the app, Windows logging off
        and the like go through shutdown_once() and never ask (nobody could answer)."""
        from ..translator import notice

        tr_ = getattr(self, "translator", None)
        if getattr(self, "_shut_down", False) or tr_ is None or not tr_.close_needs_asking():
            return True
        choices = [notice.CLOSE_ANYWAY]
        keep = tr_.can_keep_running()
        if keep:
            choices.insert(0, notice.CLOSE_KEEP)
        answer = ask_choice(self, notice.CLOSE_TITLE, notice.CLOSE_TEXT_BACKGROUND if keep else notice.CLOSE_TEXT,
                            choices, notice.CLOSE_STAY)
        if answer is None:
            return False
        if keep and answer == 0:
            return tr_.keep_running_after_close()
        tr_.close_anyway()
        return True

    def shutdown_once(self) -> None:
        """The app's tidy close, run once by whichever comes first: the window closing, app.quit() (aboutToQuit) or
        Windows logging off (ui/session_end.py, before Windows ends the process)."""
        if getattr(self, "_shut_down", False):
            return
        self._shut_down = True
        fader = getattr(self, "fader", None)
        if fader is not None:
            fader.enabled = False
            fader.reset()  # no opacity effects left on the chrome while the window comes down (it crashed Qt)
        app = QApplication.instance()
        if app is not None:
            if getattr(self, "_session_filter", None) is not None:
                app.removeNativeEventFilter(self._session_filter)
            if getattr(self, "_quit_hooked", False):
                self._quit_hooked = False
                try:
                    app.aboutToQuit.disconnect(self._quitting)
                except (RuntimeError, TypeError):
                    pass
        self.sound.shutdown()
        for page in self.pages:  # a test still running (tone, lights) puts the controller back first
            stop = getattr(page, "shutdown", None)
            if callable(stop):
                try:
                    stop()
                except Exception:  # noqa: BLE001 - closing must never raise
                    pass
        self.translator.shutdown()  # unplug the virtual Xbox pad, stop a game's rumble
        self.hub.shutdown()
        if self.hub.simulate is None:
            from ..monitor import lease

            lease.app_releases()  # background tracking (if on) takes over again


def parse_simulate(argv: list[str]) -> str | None:
    """`--simulate SCENARIO` (or env DSH_SIMULATE) runs the app on a simulated controller."""
    import os

    if "--simulate" in argv:
        i = argv.index("--simulate")
        return argv[i + 1] if i + 1 < len(argv) else "healthy"
    return os.environ.get("DSH_SIMULATE") or None


def initial_size(minimum: tuple[int, int]) -> tuple[int, int]:
    """Open at a comfortable size for the screen: about three quarters of it, never smaller than the minimum and
    never larger than the screen (a 1366×768 laptop gets nearly all of it, a 4K screen a calm 1600×1000)."""
    screen = QApplication.primaryScreen()
    if screen is None:
        return 1280, 820
    g = screen.availableGeometry()
    w = min(g.width(), max(minimum[0], min(1600, round(g.width() * 0.78))))
    h = min(g.height(), max(minimum[1], min(1000, round(g.height() * 0.85))))
    return w, h


def auto_scale_factor(app: QApplication) -> float:
    """A 4K screen at 100 % OS scaling gives 3840 logical pixels: everything would be tiny. Scale the whole UI up
    so it looks like the 1440p layout (§40). A plain 1440p screen (2560 × 1440 at 100 %) gets a gentle 1.25, so
    captions are not 10–12 px (UX explore #32). The OS scale is never doubled: when the screen already reports a
    device pixel ratio above 1 (Windows 125–200 %, any Retina Mac), Qt has scaled the layout and the factor is 1.
    Normal screens (≤ 1920 wide) stay at 1."""
    screen = app.primaryScreen()
    if screen is None:
        return 1.0
    if getattr(screen, "devicePixelRatio", lambda: 1.0)() > 1.05:
        return 1.0  # the operating system is already scaling this screen
    g = screen.availableGeometry()
    ratio = min(g.width() / 1920, g.height() / 1080)
    return 1.0 if ratio < 1.25 else 1.25 if ratio < 1.6 else 1.5 if ratio < 2.4 else 2.0


def restart_with_scale(factor: float) -> None:
    """Start this app again with QT_SCALE_FACTOR set, then leave. On Windows os.execv doesn't replace the process (it
    starts a new one and returns to the shell at once) and splits arguments with spaces, such as C:\\Program Files:
    there the new process is a child and this one waits and passes its exit code on (§70)."""
    import os

    os.environ["QT_SCALE_FACTOR"] = f"{factor:g}"
    argv = [sys.executable, *sys.orig_argv[1:]]
    if sys.platform == "win32":
        import subprocess

        sys.exit(subprocess.call(argv))
    os.execv(sys.executable, argv)


def prepare_3d_surface(window: QWidget) -> QWidget | None:
    """Windows and macOS: the window starts out ready for the 3D view's kind of drawing, so it is not torn down and
    built again the moment the view arrives (owner, 2026-12-15: skipping the intro "closes the window and reopens it in
    the same place"; without a skip the same rebuild happened under the titles). Qt rebuilds a shown window the first
    time a child needs GPU composition; a hidden 1x1 QQuickWidget made before the first show gives it that from the
    start. The Mac rebuilds the same way (measured 2026-12-15: the window's id changes 0.04 s after a click on the
    intro, or at ~4 s without one; with the anchor it stays the same and the 3D view loads as before).
    Only where the 3D view will be made: not Lite, not DSH_NO_3D, not without Qt Quick. None when nothing was done."""
    import os

    if sys.platform not in ("win32", "darwin") or os.environ.get("DSH_NO_3D") == "1" or edition.lite():
        return None
    try:  # Lite leaves this module (and QtQuickWidgets) out: never reached there; no QtWebEngine: no 3D view either
        from .view3d.widget import gpu_surface_anchor

        return gpu_surface_anchor(window)
    except Exception:  # noqa: BLE001
        return None


def main() -> None:
    import os

    from .. import applog

    applog.setup("app")  # a local error log: the packaged app has no console (§84)
    if os.environ.get("DSH_NO_3D") != "1" and not edition.lite():  # Lite never loads the viewer (nor QtWebEngine)
        try:  # registers the dsh3d:// scheme the 3D view is served from: Qt wants it before the QApplication
            from .view3d import widget as _view3d  # noqa: F401
        except Exception:  # noqa: BLE001 - no QtWebEngine: the Overview keeps its 2D orbit
            pass
    app = QApplication(sys.argv)
    applog.install_qt_messages()
    if "QT_SCALE_FACTOR" not in os.environ and os.environ.get("DSH_NO_AUTOSCALE") != "1":
        factor = auto_scale_factor(app)
        if factor > 1.0:  # Qt reads the factor once at start: restart ourselves with it (no window shown yet)
            restart_with_scale(factor)
    app.setApplicationName(APP_NAME)
    from .. import __version__

    app.setApplicationVersion(__version__)
    simulate = parse_simulate(sys.argv)
    guard = None
    if not simulate:  # one window per controller owner: a second launch brings the first forward (§84)
        from . import single_instance

        guard = single_instance.claim()
        if guard is None:
            applog.log.info("already open: asked the running window to come forward")
            sys.exit(0)
        from ..monitor import autostart

        if autostart.repair():  # moved or updated: the login entry pointed at the old program
            applog.log.info("start-at-login entry pointed elsewhere: repaired")
    from . import windows_icon

    windows_icon.apply(app)  # Windows only: our icon on the window and taskbar, not Python's
    i18n.apply_direction(app)
    theme.apply(app)
    app.setFont(theme.ui_font(13, QFont.Weight.Normal))
    w = MainWindow(simulate=simulate)
    if guard is not None:
        guard.on_show(lambda: single_instance.bring_to_front(w))
    # dying from an error: rumble and trigger effects off at once (not ~5 s of buzzing, not stiff triggers)
    applog.on_fatal(lambda: w.hub.ds.reset_outputs() if w.hub.ds else None)
    prepare_3d_surface(w)  # before the first show: the 3D view's arrival must not rebuild the window
    w.show()
    applog.loop_started()
    code = app.exec()
    applog.loop_started(False)
    if guard is not None:
        guard.release()
    sys.exit(code)
