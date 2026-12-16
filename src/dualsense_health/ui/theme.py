"""Design tokens v3 — "spatial suite" (PROJECT_NOTES §28.2).

Dark (default) = pitch black, like space: the future 3D DualSense floats in it. Light = pure white, same restraint.
Type: the PlayStation site's font is Sony's proprietary SST. If SST is installed on this computer the app uses it
automatically; otherwise **Hind** (OFL, bundled), the closest open match in a side-by-side comparison
(PROJECT_NOTES §28.5). Labels: Hind Medium, uppercase, tracked — like the PlayStation site's navigation.
Controls: primary = solid ink pill; secondary = hairline outline pill. Information is never boxed.
"""

from __future__ import annotations

import contextlib
import gc
import sys
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QSettings
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QWidget

from .. import i18n

# One "key" (§38): pitch black / pure white, cool greys, and verdict colours softened to sit at the same gentle
# intensity (nothing shouts). ACCENT is NEUTRAL (= ink; owner, 2026-12-13: no blue; UX explore #8): the only colours in
# the UI are the status ones (GOOD / WATCH / BAD). Contrast (WCAG):
# TEXT/MUTED/SUBTLE are ≥ 4.5:1 for text; FAINT is decoration only (lines, unlit dots), never text.
PALETTES = {
    "dark": {
        "BG": "#000000", "INK": "#F3F4F6", "TEXT": "#F3F4F6", "MUTED": "#8D94A1", "SUBTLE": "#7A818E",
        "FAINT": "#3B404A", "HAIRLINE": "#23272E", "OUTLINE": "#363B44", "OUTLINE_HOVER": "#646B77",
        "HOVER_FILL": "#101216", "PRIMARY_BG": "#F3F4F6", "PRIMARY_FG": "#000000", "PRIMARY_HOVER": "#FFFFFF",
        "GLYPH": "#7E8693", "GLYPH_LIT": "#FFFFFF", "MENU_BG": "#111318",
        "ACCENT": "#F3F4F6", "GOOD": "#6CD4A1", "WATCH": "#F2C46D", "BAD": "#FF8286",
    },
    "light": {
        "BG": "#FFFFFF", "INK": "#0B0B0C", "TEXT": "#0B0B0C", "MUTED": "#5F6672", "SUBTLE": "#6B7280",
        "FAINT": "#C3C8D0", "HAIRLINE": "#E6E8EC", "OUTLINE": "#D2D6DC", "OUTLINE_HOVER": "#8C929C",
        "HOVER_FILL": "#F4F5F7", "PRIMARY_BG": "#0B0B0C", "PRIMARY_FG": "#FFFFFF", "PRIMARY_HOVER": "#2A2C30",
        "GLYPH": "#868C96", "GLYPH_LIT": "#0B0B0C", "MENU_BG": "#FFFFFF",
        "ACCENT": "#0B0B0C", "GOOD": "#1E9E68", "WATCH": "#9A6512", "BAD": "#D9474F",  # WATCH 3.6 → 4.9:1 (P2-17)
    },
}

ACCENT = GOOD = WATCH = BAD = SUBTLE = ""  # set per mode below
VERDICT_COLOURS: dict[str, str] = {}

SANS = "Hind"
MONO = "Hind"  # no monospace voice any more (the PlayStation look has none); kept as a name for older call sites
FAMILIES = ["SST", "Playstation SST", "SST Pro", "Hind"]  # SST only if the user has it installed

# Languages the primary fonts do not cover. Hind has Latin (with Polish/German/French/Spanish accents) and Devanagari;
# the bundled IBM Plex Sans adds Cyrillic; CJK, Bengali and Arabic come from the system, named per platform so each
# language gets its own regional cut (a Japanese line must not render with Chinese Han glyph shapes). Qt falls
# back one glyph at a time along this list, so a mixed line (Latin product name inside Arabic) still works.
SYSTEM_FONTS = {
    "darwin": {"zh_CN": ["PingFang SC", "Hiragino Sans GB"], "ja": ["Hiragino Sans", "Hiragino Kaku Gothic ProN"],
               "hi": ["Kohinoor Devanagari", "Devanagari Sangam MN"], "bn": ["Kohinoor Bangla", "Bangla Sangam MN"],
               "ar": ["Geeza Pro", "SF Arabic", "Arial"], "ru": ["Helvetica Neue"]},
    "win32": {"zh_CN": ["Microsoft YaHei UI", "Microsoft YaHei"], "ja": ["Yu Gothic UI", "Meiryo UI"],
              "hi": ["Nirmala UI"], "bn": ["Nirmala UI"], "ar": ["Segoe UI", "Tahoma"], "ru": ["Segoe UI"]},
    "linux": {"zh_CN": ["Noto Sans CJK SC"], "ja": ["Noto Sans CJK JP"], "hi": ["Noto Sans Devanagari"],
              "bn": ["Noto Sans Bengali"], "ar": ["Noto Sans Arabic"], "ru": ["Noto Sans"]},
}
# scripts whose letters join or stack: letter-spacing would pull them apart (Arabic) or break matras (Devanagari,
# Bengali), so the tracked capitals of the labels are never tracked in these
JOINED_SCRIPTS = ("ar", "hi", "bn")


def families_for(lang: str, platform: str = sys.platform) -> list[str]:
    """The font list for a language: the app's fonts first, then what the language needs."""
    base = ["SST", "Playstation SST", "SST Pro", "Hind"]
    if lang == "ru":
        base.append("IBM Plex Sans")
    table = SYSTEM_FONTS["darwin" if platform == "darwin" else "win32" if platform == "win32" else "linux"]
    return base + table.get(lang, [])


# Qt's line box for CJK and Arabic fallback fonts is taller than Hind's at the same pixel size (a 12 px Japanese line
# measured 32 px against 24 px for Latin at 120 %), so running text scales its line-height percentage down to keep the
# same rhythm (and Settings inside 1280 x 820)
LINE_SCALE = {"ja": 0.78, "ar": 0.93}


def line_scale() -> float:
    return LINE_SCALE.get(i18n.current(), 1.0)


def tracking_ok() -> bool:
    return i18n.current() not in JOINED_SCRIPTS


FAMILIES = families_for(i18n.current())

MODE = "dark"
BG = INK = TEXT = MUTED = FAINT = HAIRLINE = OUTLINE = OUTLINE_HOVER = HOVER_FILL = ""
PRIMARY_BG = PRIMARY_FG = PRIMARY_HOVER = GLYPH = GLYPH_LIT = MENU_BG = ""
# legacy names some widgets still read
SURFACE = SURFACE_HOVER = SURFACE_ALT = SHADOW = STAGE_CENTRE = STAGE_EDGE = CARD = BORDER = PLOT_BG = ""
GRID = TRACK = SIDEBAR = HOVER = SHELL = SHELL_EDGE = CORE = CORE_PART = PLOT_RING = ""

# Motion, tuned to the sounds (§38): soft attack (OutCubic, never a snap), unhurried settle, and an "echo": a gentle
# afterglow that decays like the reverb tail after a press.
DURATION_FAST = 180
DURATION = 320
DURATION_SLOW = 520
ECHO = 700  # afterglow of a press
BLOOM = 1400  # the app opening
REDUCED_MOTION = False  # Settings ▸ Reduce motion: nothing slides or glides; fades stay (MainWindow keeps it)

_ASSETS = Path(__file__).parent / "assets"
_FONTS_LOADED = False


def _set_constants(mode: str) -> None:
    global MODE, SURFACE, SURFACE_HOVER, SURFACE_ALT, SHADOW, STAGE_CENTRE, STAGE_EDGE, CARD, BORDER, PLOT_BG
    global GRID, TRACK, SIDEBAR, HOVER, SHELL, SHELL_EDGE, CORE, CORE_PART, PLOT_RING
    MODE = mode
    p = PALETTES[mode]
    globals().update(p)
    VERDICT_COLOURS.clear()
    VERDICT_COLOURS.update({"good": p["GOOD"], "watch": p["WATCH"], "bad": p["BAD"]})
    SURFACE = SURFACE_ALT = p["HOVER_FILL"]
    SURFACE_HOVER = p["HOVER_FILL"]
    SHADOW = STAGE_CENTRE = STAGE_EDGE = CARD = p["BG"]
    BORDER = GRID = TRACK = PLOT_RING = p["HAIRLINE"]
    PLOT_BG = "transparent"
    SIDEBAR = HOVER = p["HOVER_FILL"]
    SHELL, SHELL_EDGE, CORE, CORE_PART = p["INK"], p["OUTLINE"], p["BG"], p["FAINT"]


_set_constants("dark")


def load_fonts() -> None:
    global _FONTS_LOADED
    if _FONTS_LOADED:
        return
    for ttf in sorted((_ASSETS / "fonts").glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(ttf))
    # keep only families that exist: asking Qt for a missing one ("SST") costs a slow alias scan
    installed = set(QFontDatabase.families())
    FAMILIES[:] = [f for f in FAMILIES if f in installed] or [SANS]
    _FONTS_LOADED = True


def saved_mode() -> str:
    """Light or dark, from settings.json with every other setting (one file, one backup, the data folder).
    Older versions kept it in macOS/Windows preferences (QSettings): that value is carried over once."""
    from ..monitor import settings

    mode = settings.load().get("theme")
    if mode in ("light", "dark"):
        return mode
    if settings.is_scratch():  # tests and tools: never read the real user's preference into a scratch folder
        return "dark"
    old = str(QSettings("DualSenseHealth", "DualSenseHealth").value("theme_v3", "dark"))
    mode = old if old in ("light", "dark") else "dark"
    try:
        settings.save("theme", mode)
    except OSError:
        pass
    return mode


def save_mode(mode: str) -> None:
    from ..monitor import settings

    settings.save("theme", mode)


SPI_GETCLIENTAREAANIMATION = 0x1042


def windows_reduce_motion(user32=None) -> bool:
    """Windows' "Show animations in Windows" switch (Settings ▸ Ease of Access / Accessibility ▸ Display), the same
    on Windows 10 and 11. Off means reduce motion. False when unknown."""
    import ctypes

    try:
        if user32 is None:
            user32 = ctypes.WinDLL("user32", use_last_error=True)
        animate = ctypes.c_int(1)
        if not user32.SystemParametersInfoW(SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(animate), 0):
            return False
        return not animate.value
    except Exception:  # noqa: BLE001 - no answer: animate as usual
        return False


def os_reduce_motion() -> bool:
    """The operating system's own Reduce motion setting (macOS Accessibility ▸ Display, Windows "Show animations").
    False when unknown."""
    import sys

    if sys.platform == "win32":
        return windows_reduce_motion()
    if sys.platform != "darwin":
        return False
    try:
        from AppKit import NSWorkspace

        return bool(NSWorkspace.sharedWorkspace().accessibilityDisplayShouldReduceMotion())
    except Exception:  # noqa: BLE001 - no pyobjc, no answer: animate as usual
        return False


def motion_reduced(chosen: bool | None = False) -> bool:
    """Whether the app holds still. The computer's own Reduce motion (macOS Accessibility ▸ Display, Windows "Show
    animations" off) ALWAYS wins: the app's switch cannot turn motion back on against it. When the computer doesn't ask,
    the app's own choice (Settings ▸ Reduce motion) decides. DSH_REDUCED_MOTION=1 forces it for tests and tools."""
    import os

    return os.environ.get("DSH_REDUCED_MOTION") == "1" or bool(chosen) or os_reduce_motion()


def os_motion_note() -> str:
    """Why Settings ▸ Reduce motion is locked on, in the person's own system's words ("" when it isn't)."""
    import sys

    from ..i18n import tr

    if not os_reduce_motion():
        return ""
    if sys.platform == "win32":
        return tr("Windows asks for less animation (Settings ▸ Accessibility ▸ Visual effects).")
    return tr("Your Mac asks for reduced motion (System Settings ▸ Accessibility ▸ Display).")


def ui_font(size: float = 13, weight: QFont.Weight = QFont.Weight.Normal, tracking: float = 0.0) -> QFont:
    """Pixel-sized fonts (same on macOS 72 dpi and Windows 96 dpi). tracking = extra letter spacing in px."""
    f = QFont()
    f.setFamilies(FAMILIES)
    f.setPixelSize(round(size))
    if weight in (QFont.Weight.Thin, QFont.Weight.ExtraLight):
        weight = QFont.Weight.Light  # Hind's lightest cut
    f.setWeight(weight)
    try:  # tabular figures: live numbers don't jiggle sideways as digits change
        f.setFeature(QFont.Tag("tnum"), 1)
    except (AttributeError, TypeError):
        pass
    if tracking and tracking_ok():
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, tracking)
    f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return f


def label_font(size: float = 11) -> QFont:
    """Tracked uppercase label, like the PlayStation site's navigation."""
    return ui_font(size + 1, QFont.Weight.Medium, tracking=1.4)


def stylesheet() -> str:
    chevron = (_ASSETS / f"chevron_{'dark' if MODE == 'dark' else 'light'}.svg").as_posix()
    families = ", ".join(f"'{f}'" for f in FAMILIES)

    def spacing(px: int) -> str:
        return f"letter-spacing: {px}px;" if tracking_ok() else ""

    # a menu row under the pointer: a clear tint, not the near-black HOVER_FILL (owner: hover must be visible)
    menu_hover = "rgba(255, 255, 255, 0.11)" if MODE == "dark" else "rgba(0, 0, 0, 0.07)"
    return f"""
* {{ outline: none; }}
QWidget {{ color: {TEXT}; font-family: {families}; font-size: 14px; background: transparent; }}
QMainWindow {{ background: {BG}; }}
QToolTip {{ background: {MENU_BG}; color: {TEXT}; border: 1px solid {HAIRLINE}; border-radius: 8px; padding: 6px 10px;
    font-family: '{SANS}'; }}
QScrollArea, QScrollArea > QWidget, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QScrollBar:vertical {{ width: 4px; background: transparent; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {FAINT}; border-radius: 2px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
#card {{ background: transparent; border: none; }}
#title {{ font-size: 13px; font-weight: 500; {spacing(3)} }}
#subtitle {{ color: {MUTED}; font-size: 12px; }}
#muted {{ color: {MUTED}; }}
#faint {{ color: {SUBTLE}; font-size: 12px; }}
#big {{ font-size: 56px; font-weight: 300; }}
#value {{ font-size: 15px; }}
#eyebrow {{ color: {MUTED}; font-size: 12px; font-weight: 500; {spacing(2)} }}
#instruction {{ font-size: 22px; font-weight: 300; }}
QLineEdit {{ background: transparent; border: 1px solid {OUTLINE}; border-radius: 20px; padding: 9px 18px;
    min-height: 20px; selection-background-color: {ACCENT}; selection-color: {PRIMARY_FG}; }}
QLineEdit:hover {{ border-color: {OUTLINE_HOVER}; }}
QLineEdit:focus {{ border-color: {ACCENT}; }}
QComboBox {{ background: transparent; border: 1px solid {OUTLINE}; border-radius: 17px; padding: 7px 16px;
    min-height: 18px; }}
QComboBox:hover {{ border-color: {OUTLINE_HOVER}; }}
QComboBox:focus {{ border-color: {ACCENT}; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox::down-arrow {{ image: url({chevron}); width: 10px; height: 6px; margin-right: 12px; }}
QComboBox QAbstractItemView {{ background: {MENU_BG}; border: 1px solid {HAIRLINE}; border-radius: 14px; padding: 6px;
    selection-background-color: {HOVER_FILL}; selection-color: {TEXT}; outline: none; }}
QProgressBar {{ border: none; background: {HAIRLINE}; max-height: 2px; min-height: 2px; color: transparent; }}
QProgressBar::chunk {{ background: {INK}; }}
QSlider::groove:horizontal {{ height: 2px; background: {HAIRLINE}; }}
QSlider::sub-page:horizontal {{ background: {INK}; }}
QSlider {{ min-height: 40px; }}
QSlider::handle:horizontal {{ background: {BG}; border: 1px solid {INK}; width: 20px; height: 20px;
    margin: -10px 0; border-radius: 10px; }}
QMenu {{ background: {MENU_BG}; border: 1px solid {HAIRLINE}; border-radius: 16px; padding: 6px; }}
QMenu::item {{ padding: 9px 20px; border-radius: 10px; min-height: 22px; }}
QMenu::item:disabled {{ color: {SUBTLE}; }}
QMenu::item:selected {{ background: {menu_hover}; color: {TEXT}; }}
QMenu::separator {{ height: 1px; background: {HAIRLINE}; margin: 6px 10px; }}
QMessageBox {{ background: {MENU_BG}; }}
"""


@contextlib.contextmanager
def repolishing():
    """Wrap every style-sheet change that walks existing widgets (app.setStyleSheet, widget.setStyleSheet, setFont).

    Qt takes a list of raw widget pointers and repolishes them one by one, running Python code on the way (event
    filters, the tooltip hooks). If Python's cyclic garbage collector runs inside that code and collects a window an
    earlier test or screen left in a reference cycle, Qt deletes its widgets while the walk still holds their pointers:
    a use-after-free (a segmentation fault; "access violation" on Windows) in `apply`, seen when
    tests/test_explore_flows_help_settings.py was followed by tests/test_intro.py in one process. So the collector
    is paused for the walk (it is not needed: a pause of a few milliseconds) and resumes as it was."""
    was = gc.isenabled()
    gc.disable()
    try:
        yield
    finally:
        if was:
            gc.enable()


def apply(app, mode: str | None = None) -> None:
    load_fonts()
    _set_constants(mode or saved_mode())
    with repolishing():
        app.setFont(ui_font(13))
        app.setStyleSheet(stylesheet())
    from . import apptip  # every tooltip of the app is drawn on the app's glass (apptip.py), not by the system

    apptip.install(app)


class ScopedStyle(QObject):
    """The theme switch without the app-wide repolish (owner notes 2026-12-14, item 11).

    `QApplication.setStyleSheet` repolishes every widget of the process: 185-240 ms on the main thread, during which
    the click sound, the waves and every animation stood still. Here the sheet lives on a handful of ROOTS instead
    (the nav, the header, each page, each sheet: `roots()`, children of `stage`), because a sheet set on a widget
    repolishes only that widget's subtree. A switch restyles the roots on screen at once and marks the hidden ones
    stale; a stale root takes the new sheet the moment it is shown (its Show event), before its first painted frame.
    The app-wide sheet from `apply()` stays under them untouched (the first look at start-up); a root's own sheet
    overrides it rule for rule, and a root's earlier own sheet (`_dsh_base`, e.g. a scroll area's transparent
    background) is kept after the theme's, so it still wins. While the window is not shown there is nothing to be
    lazy about: every root is restyled at once (a grab() of a hidden window must look right)."""

    def __init__(self, stage: QWidget, roots) -> None:
        super().__init__(stage)
        self._stage, self._roots = stage, roots
        self._sheet = ""
        self._active = False  # false until the first switch: before that the app-wide sheet is right
        stage.installEventFilter(self)

    def switch(self, mode: str) -> None:
        """Make `mode` current (constants and sheet), and restyle the roots: visible now, hidden on their next Show."""
        _set_constants(mode)
        self._sheet, self._active = stylesheet(), True
        lazy = self._stage.isVisible()
        with repolishing():
            for root in self._roots():
                self._style(root, lazy)

    def _style(self, root: QWidget, lazy: bool = True) -> None:
        if not lazy or root.isVisible():
            self._set(root)
        else:
            if not getattr(root, "_dsh_hooked", False):
                root._dsh_hooked = True
                root.installEventFilter(self)
            root._dsh_stale = True

    def _set(self, root: QWidget) -> None:
        if not hasattr(root, "_dsh_base"):
            root._dsh_base = root.styleSheet()
        root._dsh_stale = False
        root.setStyleSheet(self._sheet + root._dsh_base)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        kind = event.type()
        if kind == QEvent.Type.Show and getattr(obj, "_dsh_stale", False):
            with repolishing():
                self._set(obj)
        elif kind == QEvent.Type.ChildPolished and obj is self._stage and self._active:
            child = event.child()  # a root made after the first switch (it was styled by the start-up sheet)
            if isinstance(child, QWidget) and not child.isWindow() and not hasattr(child, "_dsh_base"):
                self._style(child, lazy=self._stage.isVisible())
        return False
