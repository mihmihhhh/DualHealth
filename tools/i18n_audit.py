"""Fit audit for the language pack: does every language fit every screen, and is anything left untranslated?

    uv run python tools/i18n_audit.py --lang de [--size 1280x820] [--json out.json] [--shots DIR] [--views a,b] [--mode dark|light] [--seeded]
    uv run python tools/i18n_audit.py --lang pseudo          # untranslated-text finder (see below)
    uv run python tools/i18n_audit.py --list                 # the view names

One process = one language at one window size (the language is fixed per process: module-level text is translated
when the module is imported). For every view (page, sheet, menu, dialog) it checks, in the dark theme:

  clipped      a label whose text needs more room than it has (heightForWidth / sizeHint vs its real size)
  painted      text drawn by custom widgets (pills, chips, nav, charts) that is wider/taller than the rect it is drawn
               in or leaves its widget (QPainter.drawText is hooked and each widget is rendered on its own)
  overlap      two text items of different widgets whose ink rectangles intersect
  offwindow    a text item outside the window (outside scroll areas)
  scrolls      a page that scrolls although it does not in English (Settings must never scroll)

Issues are reported with a stable key (view, kind, widget path), so a test can compare a language with English: only
issues English does not have count (the English UI has a few deliberate ones).

--lang pseudo: every translated string is wrapped in ⟦ ⟧; any visible text with real words and no ⟦ is untranslated.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("DSH_NO_3D", "1")
os.environ.setdefault("DSH_SILENT", "1")
os.environ.setdefault("DSH_NO_HIDHIDE", "1")
os.environ["DSH_REDUCED_MOTION"] = "1"

_ap = argparse.ArgumentParser()
_ap.add_argument("--lang", default="en")
_ap.add_argument("--size", default="1280x820")
_ap.add_argument("--json")
_ap.add_argument("--shots")
_ap.add_argument("--views")
_ap.add_argument("--list", action="store_true")
_ap.add_argument("--mode", default="dark", choices=("dark", "light"))
_ap.add_argument("--seeded", action="store_true", help="a month of recorded history + known issues (History with data)")
_ap.add_argument(
    "--wide", type=float, default=0.0,
    help="headroom check: every font this many percent larger (pixel sizes in style sheets and ui_font), a stand-in "
    "for Windows' Segoe UI and script fonts, which are wider and taller than the Mac's",
)
_ap.add_argument(
    "--script-wide", action="store_true",
    help="per-script width stand-in (SCRIPT_WIDTH: Bengali 1.6x, Arabic 1.3x, ...): letters spaced out by the script's "
    "factor, heights unchanged. The PC measured these with the real Windows fonts; the brief's numbers are the truth",
)
ARGS = _ap.parse_args()
# how much wider Windows' fonts draw a script than the Mac's stand-in measures, from the PC's own measurements
# (item 9 of the Windows notes: Bengali "Turn off controller" 224 px where the Mac measures ~140; Arabic 165 where 127)
SCRIPT_WIDTH = {"bn": 1.6, "ar": 1.3, "hi": 1.3}
os.environ["DSH_LANGUAGE"] = ARGS.lang
os.environ["DSH_DATA_DIR"] = tempfile.mkdtemp(prefix="dsh-i18n-audit-")
# never the owner's real iCloud Drive / OneDrive: the Backup & sync sheet looks for them under this scratch "home"
_CLOUD_HOME = tempfile.mkdtemp(prefix="dsh-i18n-cloud-")
os.environ["DSH_CLOUD_HOME"] = _CLOUD_HOME

from PySide6.QtCore import QPoint, QRect, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QFontMetrics, QPainter, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox, QScrollArea, QWidget  # noqa: E402

from dualsense_health import i18n  # noqa: E402
from dualsense_health.monitor import settings  # noqa: E402

settings.save("intro", False)
settings.save("welcome_seen", 99)
settings.save("language", ARGS.lang if ARGS.lang in i18n.LANGUAGES else "system")

if ARGS.wide:  # before any widget exists: every pixel font size grows by the factor (widths and heights both)
    from PySide6.QtWidgets import QApplication as _QA

    from dualsense_health.ui import theme as _theme

    _k = 1.0 + ARGS.wide / 100.0
    _px = re.compile(r"(font-size:\s*)(\d+(?:\.\d+)?)px")
    _grow = lambda css: _px.sub(lambda m: f"{m.group(1)}{round(float(m.group(2)) * _k)}px", css)  # noqa: E731
    _ui_font = _theme.ui_font
    _theme.ui_font = lambda size=13, *a, **kw: _ui_font(size * _k, *a, **kw)
    _qa_set, _w_set = _QA.setStyleSheet, QWidget.setStyleSheet
    _QA.setStyleSheet = lambda self, css: _qa_set(self, _grow(css))
    QWidget.setStyleSheet = lambda self, css: _w_set(self, _grow(css))

if ARGS.script_wide and ARGS.lang in SCRIPT_WIDTH:  # widths only: heights stay (a real script font is wide, not tall)
    from PySide6.QtGui import QFont as _QF

    from dualsense_health.ui import theme as _theme2

    _pct = round(SCRIPT_WIDTH[ARGS.lang] * 100)
    _ui_font2 = _theme2.ui_font

    def _wide_font(*a, **kw):
        f = _ui_font2(*a, **kw)
        f.setLetterSpacing(_QF.SpacingType.PercentageSpacing, _pct)
        return f

    _theme2.ui_font = _wide_font
    from dualsense_health.ui import design as _design

    _design.script_width = lambda text: 1.0  # the stand-in is the width here: Pill's own Windows pad would count twice
    _qapp = QApplication.instance() or QApplication([])  # the driver reuses it
    _app_font = QApplication.font()
    _app_font.setLetterSpacing(_QF.SpacingType.PercentageSpacing, _pct)
    QApplication.setFont(_app_font)

from dualsense_health.sim.driver import AppDriver  # noqa: E402

if ARGS.seeded:  # the simulator's controller with 30 days of history and a few known issues, before the window opens
    sys.path.insert(0, str(Path(__file__).parent))
    import seed_history  # noqa: E402

    from dualsense_health.health import issues as _issues  # noqa: E402
    from dualsense_health.storage.history import HistoryStore  # noqa: E402
    from dualsense_health.storage.paths import data_dir  # noqa: E402

    _CID = "00:00:5E:00:53:01"
    seed_history.seed(data_dir() / "history.sqlite", _CID, 30)
    _st = HistoryStore(data_dir() / "history.sqlite")
    _ago = lambda d: time.time() - d * 86400.0  # noqa: E731
    _issues.note(_st, _CID, "button:l1:bounce", "bad", "L1 is bouncing", "13 in 627", "tracking", _ago(12))
    _issues.note(_st, _CID, "button:l1:bounce", "bad", "L1 is bouncing", "", "buttons_test", _ago(2))
    _issues.note(_st, _CID, "trigger:l2", "watch", "L2 doesn't travel fully", "", "triggers_test", _ago(5))
    _issues.note(_st, _CID, "stick:left:drift", "watch", "Left stick rests off centre", "", "sticks_test", _ago(20))
    _issues.note(_st, _CID, "stick:right:range", "watch", "Right stick doesn't reach the edge", "", "sticks_test", _ago(30))
    _issues.passed(_st, _CID, "stick:right:range", "calibration", "", _ago(24))
    _issues.note(_st, _CID, "stick:right:range", "watch", "Right stick doesn't reach the edge", "", "sticks_test", _ago(10))
    _issues.passed(_st, _CID, "stick:right:range", "sticks_test", "", _ago(6))
    _st.close()
import dualsense_health.sim.driver as _drv  # noqa: E402
import dualsense_health.ui.main_window as _mw  # noqa: E402

if _mw.XBOX not in _mw.PAGES:  # the audit is the Windows window: the Compatibility page is in the list, before Help
    _pages = list(_mw.PAGES)
    _pages.insert(_pages.index("Help"), _mw.XBOX)
    _mw.PAGES = _drv.PAGES = tuple(_pages)
PAGES = _mw.PAGES

W, H = (int(v) for v in ARGS.size.split("x"))
PSEUDO = ARGS.lang == "pseudo"
TOL = 1  # px of slack for rounding

# ------------------------------------------------------------------------------------------------ painted text
_current: list = [None]  # the widget being rendered on its own
_painted: list[dict] = []
_orig_draw = QPainter.drawText


def _record(p: QPainter, args: tuple) -> None:
    w = _current[0]
    if w is None:
        return
    try:
        t = p.transform()
        if abs(t.m12()) > 1e-3 or abs(t.m21()) > 1e-3:
            return  # rotated text (a vertical axis label): not measured
        fm = QFontMetrics(p.font())
        text = flags = rect = None
        a = list(args)
        if a and isinstance(a[0], (QRectF, QRect)) and len(a) >= 3 and isinstance(a[2], str):
            rect, flags, text = QRectF(a[0]), int(a[1].value if hasattr(a[1], "value") else a[1]), a[2]
        elif a and isinstance(a[0], (QRectF, QRect)) and len(a) >= 2 and isinstance(a[1], str):
            rect, flags, text = QRectF(a[0]), 0, a[1]
        elif len(a) == 6 and isinstance(a[5], str):
            rect, flags, text = (
                QRectF(a[0], a[1], a[2], a[3]),
                int(a[4].value if hasattr(a[4], "value") else a[4]),
                a[5],
            )
        elif len(a) == 3 and isinstance(a[2], str) and isinstance(a[0], int):
            ink = QRectF(a[0], a[1] - fm.ascent(), fm.horizontalAdvance(a[2]), fm.height())
            _painted.append(dict(w=w, text=a[2], ink=t.mapRect(ink), room=None, fm=fm))
            return
        elif len(a) == 2 and isinstance(a[1], str):
            pt = a[0]
            ink = QRectF(pt.x(), pt.y() - fm.ascent(), fm.horizontalAdvance(a[1]), fm.height())
            _painted.append(dict(w=w, text=a[1], ink=t.mapRect(ink), room=None, fm=fm))
            return
        if text is None or not text.strip():
            return
        if p.layoutDirection() == Qt.LayoutDirection.RightToLeft and not flags & 0x10:  # Qt flips Left/Right itself
            hb = flags & 0xF
            if hb in (0, 1, 2):
                flags = (flags & ~0xF) | (1 if hb == 2 else 2)
        wrap = bool(flags & int(Qt.TextFlag.TextWordWrap.value))
        bound = QRectF(fm.boundingRect(rect.toRect(), flags, text))
        if not wrap and "\n" not in text:
            # an unwrapped single line is as wide as its advance (boundingRect with a rect clips to nothing)
            adv = fm.horizontalAdvance(text)
            al = flags & 0x7
            x = (
                rect.left()
                if al & 1 or not al & 0x6 and not al & 4
                else rect.right() - adv
                if al & 2
                else rect.center().x() - adv / 2
            )
            if flags & int(Qt.AlignmentFlag.AlignHCenter.value):
                x = rect.center().x() - adv / 2
            elif flags & int(Qt.AlignmentFlag.AlignRight.value):
                x = rect.right() - adv
            else:
                x = rect.left()
            bound = QRectF(x, bound.top(), adv, bound.height())
        _painted.append(dict(w=w, text=text, ink=t.mapRect(bound), room=t.mapRect(rect), fm=fm, wrap=wrap))
    except Exception:  # noqa: BLE001 - an exotic overload must not stop the audit
        return


def _hooked(self, *args):
    _record(self, args)
    return _orig_draw(self, *args)


QPainter.drawText = _hooked

# a modal QMessageBox is captured instead of blocking
_boxes: list = []


def _fake_exec(self):
    _boxes.append(self)
    self.show()
    return 0


QMessageBox.exec = _fake_exec

# ------------------------------------------------------------------------------------------------ collecting


def wpath(w: QWidget, root: QWidget) -> str:
    parts = []
    while w is not None and w is not root:
        p = w.parentWidget()
        idx = p.children().index(w) if p is not None and w in p.children() else 0
        parts.append(f"{type(w).__name__}[{w.objectName() or idx}]")
        w = p
    return "/".join(reversed(parts)) or type(root).__name__


def in_scroll(w: QWidget, root: QWidget) -> bool:
    p = w.parentWidget()
    while p is not None and p is not root:
        if isinstance(p, QScrollArea):
            return True
        p = p.parentWidget()
    return False


def scroll_clip(w: QWidget, window: QWidget) -> QRect | None:
    """The part of the window a widget inside a scroll area can actually show (its viewport), None outside any."""
    p = w.parentWidget()
    while p is not None:
        if isinstance(p, QScrollArea):
            vp = p.viewport()
            return QRect(vp.mapTo(window, QPoint(0, 0)), vp.size())
        p = p.parentWidget()
    return None


def descendants(root: QWidget):
    for w in root.findChildren(QWidget):
        if w.isVisibleTo(root) and w.isVisible() and w.width() > 0 and w.height() > 0:
            yield w


def render_alone(w: QWidget) -> None:
    pm = QPixmap(max(1, w.width()), max(1, w.height()))
    _current[0] = w
    try:
        w.render(pm, QPoint(), w.rect(), QWidget.RenderFlag.DrawWindowBackground)
    finally:
        _current[0] = None


def label_ink(lab: QLabel) -> QRect:
    sh = lab.sizeHint()
    r = lab.contentsRect()
    wd = min(r.width(), sh.width())
    ht = min(r.height(), sh.height())
    al = lab.alignment()
    x = r.left()
    if al & Qt.AlignmentFlag.AlignHCenter:
        x = r.left() + (r.width() - wd) // 2
    elif al & Qt.AlignmentFlag.AlignRight:
        x = r.right() - wd + 1
    y = r.top()
    if al & Qt.AlignmentFlag.AlignVCenter:
        y = r.top() + (r.height() - ht) // 2
    elif al & Qt.AlignmentFlag.AlignBottom:
        y = r.bottom() - ht + 1
    return QRect(x, y, wd, ht)


def audit_root(view: str, root: QWidget, window: QWidget, issues: list, texts: list, only: QWidget | None = None):
    """Run every check on the visible widgets under `root`. `only`: restrict to the subtree of a sheet."""
    items = []  # (widget, ink rect in window coordinates, text, kind)
    scope = only or root
    _painted.clear()
    for w in [scope, *descendants(scope)]:
        render_alone(w)
    for w in [scope, *descendants(scope)]:
        if isinstance(w, QLabel) and w.text().strip() and w.isVisible():
            text = re.sub(r"<[^>]+>", " ", w.text()) if w.textFormat() != Qt.TextFormat.PlainText else w.text()
            texts.append((view, text))
            ww, hh = w.width(), w.height()
            if w.wordWrap():
                need = w.heightForWidth(ww) if w.hasHeightForWidth() else w.sizeHint().height()
                bad = need > hh + TOL
                detail = f"needs {need}px, has {hh}px at {ww}px wide"
            else:
                sh = w.sizeHint()
                bad = sh.width() > ww + TOL or sh.height() > hh + TOL
                detail = f"needs {sh.width()}x{sh.height()}, has {ww}x{hh}"
            if bad:
                issues.append(
                    dict(view=view, kind="clipped", path=wpath(w, window), text=text.strip()[:70], detail=detail)
                )
            tl = w.mapTo(window, QPoint(0, 0))
            ink = label_ink(w)
            items.append((w, QRect(tl + ink.topLeft(), ink.size()), text, "label"))
    for rec in _painted:
        w = rec["w"]
        ink: QRectF = rec["ink"]
        texts.append((view, rec["text"]))
        room = rec["room"]
        bad = False
        detail = ""
        if room is not None:
            if ink.width() > room.width() + TOL or ink.height() > room.height() + (TOL if rec.get("wrap") else 6):
                bad = True
                detail = f"needs {ink.width():.0f}x{ink.height():.0f}, room {room.width():.0f}x{room.height():.0f}"
        wr = QRectF(0, 0, w.width(), w.height())
        if (
            ink.left() < wr.left() - TOL
            or ink.right() > wr.right() + TOL
            or ink.top() < wr.top() - 3
            or ink.bottom() > wr.bottom() + 3
        ):
            bad = True
            detail = (
                detail
                or f"ink {ink.x():.0f},{ink.y():.0f},{ink.width():.0f}x{ink.height():.0f} leaves the "
                f"{w.width()}x{w.height()} widget"
            )
        if bad:
            issues.append(
                dict(view=view, kind="painted", path=wpath(w, window), text=rec["text"].strip()[:70], detail=detail)
            )
        tl = w.mapTo(window, QPoint(0, 0))
        items.append(
            (
                w,
                QRect(int(tl.x() + ink.x()), int(tl.y() + ink.y()), int(ink.width()), int(ink.height())),
                rec["text"],
                "painted",
            )
        )
    # overlaps between the ink of different widgets (text scrolled out of its viewport is not on screen: clipped to it)
    clips = [scroll_clip(it[0], window) for it in items]
    for i in range(len(items)):
        wi, ri, ti, _ = items[i]
        if clips[i] is not None:
            ri = ri.intersected(clips[i])
        for j in range(i + 1, len(items)):
            wj, rj, tj, _ = items[j]
            if wi is wj:
                continue
            if clips[j] is not None:
                rj = rj.intersected(clips[j])
            x = ri.intersected(rj)
            if x.width() >= 3 and x.height() >= 3:
                issues.append(
                    dict(
                        view=view,
                        kind="overlap",
                        path=wpath(wi, window) + " x " + wpath(wj, window),
                        text=f"{ti.strip()[:30]} | {tj.strip()[:30]}",
                        detail=f"{x.width()}x{x.height()} px",
                    )
                )
    # off the window
    win = window.rect().adjusted(-TOL, -TOL, TOL, TOL)
    for w, ink, text, _kind in items:
        if in_scroll(w, root) or not text.strip():
            continue
        if not win.contains(ink):
            issues.append(
                dict(
                    view=view,
                    kind="offwindow",
                    path=wpath(w, window),
                    text=text.strip()[:70],
                    detail=f"{ink.x()},{ink.y()},{ink.width()}x{ink.height()} in {window.width()}x{window.height()}",
                )
            )


# ------------------------------------------------------------------------------------------------ the views
class Audit:
    def __init__(self) -> None:
        self.d = AppDriver("healthy", mode=ARGS.mode, size=(W, H))
        self.w = self.d.window
        self.issues: list[dict] = []
        self.texts: list[tuple[str, str]] = []
        self.scrolls: dict[str, bool] = {}
        self.scroll_px: dict[str, int] = {}
        self.shots = Path(ARGS.shots).expanduser() if ARGS.shots else None
        self.d.pump(0.6)

    def settle(self, s: float = 0.35) -> None:
        self.d.pump(s)

    def shot(self, name: str) -> None:
        if self.shots:
            self.shots.mkdir(parents=True, exist_ok=True)
            self.w.grab().save(str(self.shots / f"{name}.png"))

    def check(self, view: str, only: QWidget | None = None) -> None:
        self.settle(0.25)
        audit_root(view, self.w, self.w, self.issues, self.texts, only)
        self.shot(view.replace(" ", "_").replace("/", "-").replace(":", "-"))

    def page(self, name: str) -> QWidget:
        page = self.d.page(name)
        self.settle(0.5)
        return page

    def scroll_state(self, view: str, page: QWidget) -> None:
        sa = page.parentWidget()
        while sa is not None and not isinstance(sa, QScrollArea):
            sa = sa.parentWidget()
        if sa is not None:
            self.scrolls[view] = sa.verticalScrollBar().maximum() > 0
            self.scroll_px[view] = sa.verticalScrollBar().maximum()

    # -------------------------------------------------------------------------------------- one view each
    def v_pages(self):
        for name in PAGES:
            page = self.page(name)
            self.scroll_state(f"page:{name}", page)
            self.check(f"page:{name}")

    def v_xbox_states(self):
        """The Compatibility page with a live translator: running, HidHide missing / hidden / waiting for a replug."""
        import types

        from dualsense_health.translator import notice

        page = self.page(_mw.XBOX)
        changed = types.SimpleNamespace(connect=lambda fn: None, emit=lambda: None)
        real_wanted, real_kind = notice.hide_wanted, notice.kind
        real_tr = getattr(self.w, "translator", None)
        try:
            for name, running, status, hide, wanted in (
                ("missing", True, ("running", notice.RUNNING + " (player 1)."), ("not_installed", notice.HIDE_NOT_INSTALLED), False),
                ("hidden", True, ("running", notice.RUNNING + " (player 1)."), ("hidden", notice.HIDE_ON), True),
                ("replug", True, ("running", notice.RUNNING + " (player 1)."), ("replug", notice.HIDE_REPLUG), True),
                ("blocked", True, ("running", notice.RUNNING + " (player 1)."), ("error", notice.HIDE_BLOCKED_US), True),
                ("nodriver", False, ("no_driver", notice.NO_DRIVER), ("off", notice.HIDE_OFF), False),
                ("ps4", True, ("running", notice.RUNNING_PS4), ("not_installed", notice.HIDE_NOT_INSTALLED), False),
                ("ps4-hidden", True, ("running", notice.RUNNING_PS4), ("hidden", notice.HIDE_ON), True),
                ("ps4-off", False, ("ready", notice.READY), ("off", notice.HIDE_OFF), False),
            ):
                notice.kind = lambda cfg=None, n=name: notice.PLAYSTATION if n.startswith("ps4") else notice.XBOX
                notice.hide_wanted = lambda cfg=None, w=wanted: w
                self.w.translator = types.SimpleNamespace(
                    changed=changed, engine=types.SimpleNamespace(running=running), status=lambda s=status: s,
                    hide_status=lambda h=hide: h, set_hide=lambda on: None, set_enabled=lambda on: None)
                page.refresh()
                self.settle(0.2)
                self.scroll_state(f"xbox:{name}", page)
                self.check(f"xbox:{name}", page)
        finally:
            notice.hide_wanted, notice.kind = real_wanted, real_kind
            self.w.translator = real_tr
            page.refresh()

    def v_page_menu(self):
        self.page("Overview")
        self.w.nav.toggle()
        self.settle(0.6)
        self.check("menu:pages", self.w.menu_panel)
        self.w.nav.toggle()
        self.settle(0.4)

    def v_language_menu(self):
        page = self.page("Settings")
        page.lang_menu.toggle()
        self.settle(0.6)
        self.check("menu:language", page.lang_menu.panel)
        page.lang_menu.toggle()
        self.settle(0.4)

    def v_running(self):
        """Each test page after its first (main) action: the instruction and live lines are the long ones."""
        for name in PAGES[1:7]:
            page = self.page(name)
            acts = getattr(page, "actions", None)
            pills = (
                [b for b in acts.findChildren(QWidget) if type(b).__name__ == "Pill" and b.isEnabled()] if acts else []
            )
            if pills:
                pills[0].click()
                self.settle(0.8)
                self.check(f"running:{name}")
                self.w.on_back()
                self.settle(0.4)

    def v_history(self):
        page = self.page("History")
        self.check("history")
        sw = getattr(page, "switch", None)
        for tab in ("known issues", "issues"):
            if sw is not None and hasattr(sw, "select"):
                try:
                    sw.select(tab)
                    self.settle(0.5)
                    self.check("history:known-issues")
                    break
                except Exception:  # noqa: BLE001
                    pass

    def v_history_data(self):
        """History with a month of data: charts, the period chips, the export button and the Known issues list."""
        page = self.page("History")
        t0 = time.time()
        while time.time() - t0 < 6 and (getattr(page, "summary", None) is None or page.summary.empty):
            self.settle(0.3)
        self.settle(0.6)
        self.scroll_state("page:History(data)", page)
        for key in ("7d", "30d", "all"):
            sw = getattr(page, "switch", None)
            if sw is not None and key in getattr(sw, "pills", {}):
                sw.select(key)
                self.settle(0.8)
                self.check(f"history-data:{key}")
        for i, row in enumerate(getattr(getattr(page, "issues", None), "rows", [])[:3]):
            try:
                row.toggle() if hasattr(row, "toggle") else row.mousePressEvent(None)
            except Exception:  # noqa: BLE001
                continue
            self.settle(0.4)
            self.check(f"history-data:issue{i}")

    def v_help(self):
        page = self.page("Help")
        self.check("help")
        qs = page.findChildren(QWidget)
        for i, q in enumerate(w for w in qs if type(w).__name__ == "Question"):
            try:
                q.toggle() if hasattr(q, "toggle") else q.mousePressEvent(None)
            except Exception:  # noqa: BLE001
                continue
            self.settle(0.3)
            self.check(f"help:question{i}")
            try:
                q.toggle() if hasattr(q, "toggle") else q.mousePressEvent(None)
            except Exception:  # noqa: BLE001
                pass
            self.settle(0.2)

    def v_sheets(self):
        self.page("Overview")
        self.w.show_welcome(force=True)
        self.settle(0.9)
        self.check("sheet:welcome", self.w.welcome)
        self.w.welcome.got_it()
        self.settle(0.8)
        self.w.show_about()
        self.settle(0.9)
        self.check("sheet:about", self.w.about_sheet)
        self.w.on_back()
        self.settle(0.8)
        self.w.ask_registration(force=True)
        self.settle(0.9)
        self.check("sheet:register", self.w.register)
        self.w.on_back()
        self.settle(0.8)

    def v_backup(self):
        """Settings ▸ Your data ▸ Backup & sync…: no cloud folder, the folder found with a last backup, a long path."""
        from pathlib import Path as _P

        from dualsense_health.monitor import settings

        self.page("Settings")
        sheet = self.w.backup_sheet
        icloud = _P(_CLOUD_HOME) / "Library" / "Mobile Documents" / "com~apple~CloudDocs"
        for state in ("none", "found", "long"):
            if state == "found":
                icloud.mkdir(parents=True, exist_ok=True)
                settings.save("cloud_backup", True)
                settings.save("cloud_backup_last", time.time())
            if state == "long":
                far = _P(_CLOUD_HOME) / ("a-long-folder-name-" * 6) / "another-long-name" / "DualHealth"
                far.mkdir(parents=True, exist_ok=True)
                settings.save("cloud_backup_folder", str(far))
            self.w.show_backup()
            self.settle(0.9)
            sheet.say(i18n.tr("Your backup is still downloading from iCloud. Try again in a moment."))
            self.check(f"sheet:backup:{state}", sheet)
            self.w.on_back()
            self.settle(0.8)
        settings.save("cloud_backup", False)
        settings.save("cloud_backup_folder", "")

    def v_update_notice(self):
        """The optional update line (Version X is out · Download), over the page."""
        self.page("Overview")
        self.w.notice.show_update("0.1.14")
        self.settle(0.6)
        self.check("notice:update")
        self.w.notice.dismiss(acknowledge=False)
        self.settle(0.5)

    def v_guide(self):
        """Settings ▸ Guide: the list of topics, then every topic (the full guide or the Lite one)."""
        from pathlib import Path as _P

        self.page("Settings")
        self.w.show_guide()
        self.settle(0.9)
        self.check("guide:list", self.w.guide_sheet)
        g = self.w.guide_sheet
        for n, t in enumerate(list(g.topics)):
            g._go(n, animate=False)
            self.settle(0.6)
            self.check(f"guide:{t.key}", g)
        g.close_sheet()
        self.settle(0.8)
        _ = _P

    def v_other_edition(self):
        """Mac: the sheet that offers to move the other edition's .app to the Bin (both states)."""
        from pathlib import Path as _P

        self.page("Overview")
        sheet = self.w.other_sheet
        for running in (False, True):
            sheet.open_for(_P("/Applications/DualHealth Lite.app"), self.w._veil_rect(), running=running)
            self.settle(0.9)
            self.check(f"sheet:other_edition:{'open' if running else 'idle'}", sheet)
            sheet.hide()
            self.settle(0.3)

    def v_translator(self):
        from dualsense_health.translator import notice

        real = notice.requirements
        notice.requirements = lambda: [
            {"key": k, "name": n, "why": why, "url": u, "installed": False, "required": k == "vigembus"}
            for k, n, why, u in notice.NEEDS
        ]
        real_platform = sys.platform
        try:
            sys.platform = "win32"
            self.w.ask_translator()
        finally:
            sys.platform = real_platform
        self.settle(0.9)
        if hasattr(self.w, "translator_sheet"):
            self.check("sheet:translator", self.w.translator_sheet)
            self.w.on_back()
            self.settle(0.8)
        notice.requirements = real

    def v_closewin(self):
        """Closing the window while the translator is on (item 18): the question with its two or three answers."""
        import types

        page = self.page("Overview")
        real = getattr(self.w, "translator", None)
        try:
            for name, keep in (("keep", True), ("anyway", False)):
                _boxes.clear()
                self.w.translator = types.SimpleNamespace(
                    close_needs_asking=lambda: True, can_keep_running=lambda k=keep: k, close_anyway=lambda: None,
                    keep_running_after_close=lambda: True, changed=types.SimpleNamespace(connect=lambda fn: None),
                    shutdown=lambda: None)
                self.w._close_allowed()
                for n, box in enumerate(list(_boxes)):
                    self.settle(0.3)
                    box.adjustSize()
                    audit_root(f"closewin:{name}", box, box, self.issues, self.texts, None)
                    self.shot(f"closewin_{name}")
                    box.close()
        finally:
            self.w.translator = real
            _boxes.clear()
        _ = page

    def v_cue_menus(self):
        """The light-cue row at the end of Fix / More / Feel: the list must stay a sensible width in every language."""
        for name, button in (("Sticks", "fix_btn"), ("Buttons", "more"), ("Triggers", "more"), ("Haptics", "feel_btn"),
                             ("Touch & motion", "more")):
            if name not in PAGES:
                continue
            page = self.page(name)
            btn = getattr(page, button, None)
            menu = getattr(btn, "menu_", None)
            if menu is None:
                continue
            menu.aboutToShow.emit()
            width = menu.sizeHint().width()
            if width > 340 or width > self.w.width() * 0.45:
                fm = menu.fontMetrics()  # name the widest row: it is not always the cue row that sets the width
                widest = max((a for a in menu.actions() if not a.isSeparator()), key=lambda a: fm.horizontalAdvance(a.text()))
                self.issues.append(dict(view=f"cue:{name}", kind="menuwide", path="", text=menu.actions()[-1].text()[:60],
                                        detail=f"{width} px; widest row: {widest.text()[:50]}"))
            self.texts.append((f"cue:{name}", menu.actions()[-1].text()))
            self.texts.append((f"cue:{name}", menu.actions()[-1].toolTip()))

    def v_confirms(self):
        page = self.page("Settings")
        _boxes.clear()
        page._delete_everything()
        page._delete_history()
        from dualsense_health.storage import snapshot as _snap
        from dualsense_health.ui import backup_flow as _flow
        from dualsense_health.ui.design import ask as _ask

        _ask(self.w, i18n.tr("Restore from backup?"),
             _flow.question_text(_snap.Manifest(1, "0.1.14", "full", "2026-12-16T10:00:00+00:00", "macOS", "x")),
             i18n.tr("Restore"), i18n.tr("Not now"))
        for n, box in enumerate(list(_boxes)):
            self.settle(0.3)
            box.adjustSize()
            audit_root(f"confirm:{n}", box, box, self.issues, self.texts, None)
            self.shot(f"confirm_{n}")
            box.close()
        _boxes.clear()

    def v_toast(self):
        self.page("Overview")
        self.w.toast(i18n.tr("Saved. Restart to apply."), 3)
        self.settle(0.6)
        self.check("toast")

    def run(self, names: list[str] | None) -> dict:
        for name in (names if ARGS.seeded else VIEWS):
            if names and name not in names:
                continue
            t0 = time.time()
            try:
                getattr(self, f"v_{name}")()
            except Exception as e:  # noqa: BLE001
                self.issues.append(
                    dict(view=name, kind="error", path="", text=f"{type(e).__name__}: {e}"[:120], detail="")
                )
            print(f"  view {name}: {time.time() - t0:.1f}s", file=sys.stderr)
        return {
            "lang": ARGS.lang,
            "size": ARGS.size,
            "issues": self.issues,
            "scrolls": self.scrolls, "scroll_px": self.scroll_px,
            "texts": [] if not PSEUDO else self.texts,
        }


VIEWS = [
    "pages",
    "xbox_states",
    "page_menu",
    "language_menu",
    "running",
    "history",
    "help",
    "sheets",
    "backup",
    "update_notice",
    "guide",
    "other_edition",
    "translator",
    "confirms",
    "closewin",
    "cue_menus",
    "toast",
]

_WORDS = re.compile(r"[A-Za-z]{3,}")
_OK_WORDS = {
    "DualHealth",
    "DualSense",
    "PlayStation",
    "Xbox",
    "Steam",
    "HidHide",
    "ViGEmBus",
    "Bluetooth",
    "USB",
    "Windows",
    "macOS",
    "Mac",
    "Create",
    "Options",
    "Dual",
    "Health",
    "SST",
    "Hind",
    "ms",
    "Hz",
    "mm",
    "kHz",
    "dB",
    "pad",
    "Cross",
    "Circle",
    "Square",
    "Triangle",
}


def untranslated(texts: list[tuple[str, str]]) -> list[dict]:
    """Visible text with real words and no ⟦ marker = not routed through tr()."""
    seen, out = set(), []
    for view, text in texts:
        t = text.strip()
        if not t or "⟦" in t:
            continue
        words = [w for w in _WORDS.findall(t) if w not in _OK_WORDS]
        if words and (view, t) not in seen:
            seen.add((view, t))
            out.append(dict(view=view, kind="untranslated", path="", text=t[:90], detail=" ".join(words[:4])))
    return out


def main() -> None:
    if ARGS.list:
        print(" ".join(VIEWS))
        return
    a = Audit()
    names = ARGS.views.split(",") if ARGS.views else (["history_data"] if ARGS.seeded else None)
    result = a.run(names)
    if PSEUDO:
        result["issues"] += untranslated(result.pop("texts"))
    else:
        result.pop("texts", None)
    if ARGS.json:
        Path(ARGS.json).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    for view, v in result["scrolls"].items():  # a page that needs the scroll bar (English is the baseline: see --size)
        if v:
            result["issues"].append(dict(view=view, kind="scrolls", path="", text="",
                                         detail=f"{result['scroll_px'][view]} px"))
    if ARGS.json:
        Path(ARGS.json).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    kinds: dict[str, int] = {}
    for i in result["issues"]:
        kinds[i["kind"]] = kinds.get(i["kind"], 0) + 1
    print(
        f"{ARGS.lang} {ARGS.size}: {len(result['issues'])} issues {kinds}; scrolling pages: "
        f"{[(k, result['scroll_px'][k]) for k, v in result['scrolls'].items() if v]}",
        flush=True,
    )


if __name__ == "__main__":
    QApplication.instance()
    main()
    os._exit(0)
