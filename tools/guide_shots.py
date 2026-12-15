"""The in-app guide's screenshots and their annotation spec, made from the real app (simulated controller).

    uv run python tools/guide_shots.py                    # both editions, both themes (the full app's Overview too)
    uv run python tools/guide_shots.py --edition lite     # one edition
    uv run python tools/guide_shots.py --only sticks      # one shot (repeatable)
    uv run python tools/guide_shots.py --no-overview      # leave out the Overview (the only shot taken on screen)

Writes, under src/dualsense_health/ui/assets/guide/:
    <edition>/<theme>/<shot>.webp   the page at 1280 x 820, saved ~960 px wide (no drawing on it)
    <edition>/spec.json             where the guide draws its circles, arrows and numbers: relative coordinates, found by
                                    asking the real widgets where they are, so the spec follows the UI when it changes
The pages are shot offscreen. The Overview is the exception: its 3D view is a native surface, so it is a short screen grab
of a real window (it flashes up for about ten seconds), like tools/readme_shots.py.
Compatibility is a Windows-only page: on a Mac it is shot from the same page, added to the window for the picture. Run the
tool on Windows to get the page as it looks there. A scratch data folder is used (never the real one), with sample history.
Re-run after any UI change the guide shows; tests/test_guide.py checks the files, the spec and that every mark is on its
picture.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "src" / "dualsense_health" / "ui" / "assets" / "guide"
SIZE = (1280, 820)
STORE_W = 960
QUALITY = 82
SIM_ID = "00:00:5E:00:53:01"  # sim/device.py's documentation-range address
THEMES = ("dark", "light")
SHARED_PAGE = {"checkup": "Overview", "reset": "Settings"}  # shots that borrow another's picture: whose page is it
PAD = 8  # px: how far a ring stands off what it circles


def spawn(edition: str, extra: list[str]) -> int:
    env = dict(os.environ, DSH_EDITION=edition)
    return subprocess.run([sys.executable, __file__, "--edition", edition, *extra], env=env, check=False).returncode


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--edition", choices=("full", "lite", "both"), default="both")
    ap.add_argument("--only", action="append", default=[], help="shot key (repeatable)")
    ap.add_argument("--no-overview", action="store_true")
    ap.add_argument("--overview-only", action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args()
    extra = [a for k in args.only for a in ("--only", k)] + (["--no-overview"] if args.no_overview else [])
    if args.edition == "both":
        rc = spawn("full", extra) or spawn("lite", extra)
        sys.exit(rc)
    if args.overview_only:
        os.environ["QT_QPA_PLATFORM"] = "cocoa" if sys.platform == "darwin" else "windows"
    os.environ["DSH_EDITION"] = args.edition
    os.environ["DSH_REDUCED_MOTION"] = "1"
    os.environ["DSH_SILENT"] = "1"
    os.environ["DSH_DATA_DIR"] = tempfile.mkdtemp(prefix="dsh-guide-")
    db = Path(os.environ["DSH_DATA_DIR"]) / "history.sqlite"
    subprocess.run([sys.executable, str(ROOT / "tools" / "seed_history.py"), str(db), "--fresh", "--id", SIM_ID],
                   check=True, env=os.environ.copy(), stdout=subprocess.DEVNULL)
    run(args)
    if args.edition == "full" and not args.overview_only and not args.no_overview:
        subprocess.run([sys.executable, __file__, "--edition", "full", "--overview-only", *extra], check=False,
                       env=dict(os.environ))


# --------------------------------------------------------------------------------------------------------- helpers
def run(args) -> None:
    from PySide6.QtCore import QPoint, QRect, Qt
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtWidgets import QWidget

    if args.overview_only:
        import dualsense_health.ui.view3d.widget  # noqa: F401  (registers the 3D view's scheme before the app)
    from dualsense_health import edition
    from dualsense_health.monitor import settings
    from dualsense_health.sim.driver import AppDriver
    from dualsense_health.ui.design import Pill

    lite = edition.lite()
    settings.save("intro", False)
    settings.save("welcome_seen", 99)
    ed = edition.name()
    spec_path = ASSETS / ed / "spec.json"
    spec = json.loads(spec_path.read_text())["shots"] if spec_path.exists() else {}

    class Ctx:
        d = None
        size = SIZE

        def rect(self, w: QWidget) -> QRect:
            return QRect(w.mapTo(self.d.window, QPoint(0, 0)), w.size())

        def pill(self, page, text: str) -> QWidget:
            for b in page.actions.findChildren(Pill):
                if b.text().split("  ")[0] == text:
                    return b
            raise LookupError(text)

        def menu_item(self, menu, index: int) -> QRect:
            act = [a for a in menu.actions() if not a.isSeparator()][index]
            return QRect(self.d.window.mapFromGlobal(menu.pos()) + menu.actionGeometry(act).topLeft(),
                         menu.actionGeometry(act).size())

        def grab(self, popups=()) -> QImage:
            """The window, with the open menus painted on top where they are (a menu is its own window)."""
            pm = self.d.window.grab()
            p = QPainter(pm)
            for m in popups:
                if m is not None and m.isVisible():
                    p.drawPixmap(self.d.window.mapFromGlobal(m.pos()), m.grab())
            p.end()
            return pm.toImage()

    ctx = Ctx()
    from dualsense_health.ui import main_window as _mw

    PAGES_NOW = _mw.PAGES  # the page list as it is on this computer (the compat window changes it for its own life)

    def ring(n, r: QRect, pad: int = PAD, badge=None) -> dict:
        r = r.adjusted(-pad, -pad, pad, pad)
        m = {"kind": "ring", "n": n, "rect": [r.x(), r.y(), r.width(), r.height()]}
        if badge:
            m["badge"] = list(badge)
        return m

    def arrow(a, b, bend=0.25) -> dict:
        return {"kind": "arrow", "from": list(a), "to": list(b), "bend": bend}

    def top_mid(r: QRect, pad: int = PAD):
        return (r.center().x(), r.top() - pad)

    def bottom_mid(r: QRect, pad: int = PAD):
        return (r.center().x(), r.bottom() + pad)

    # ---- each shot: (page, prepare, marks); `prepare` returns the popups to paint, `marks` is in window pixels
    def sticks(d):
        pg = d.page("Sticks")
        d.pump(1.0)
        pg.fix_btn.click()
        d.pump(0.6)
        return pg, [pg.fix_btn.menu_]

    def sticks_marks(pg):
        return [ring(1, ctx.rect(pg.rest_btn)), ring(2, ctx.rect(pg.fix_btn)),
                ring(3, ctx.menu_item(pg.fix_btn.menu_, 0), pad=4)]

    def buttons(d):
        pg = d.page("Buttons")
        d.pump(1.0)
        return pg, []

    def buttons_marks(pg):
        c = ctx.rect(pg.ctrl)
        draw = QRect(c.center().x() - 270, c.top() + 12, 540, 330)
        btn, rst = ctx.rect(pg.bounce_btn), ctx.rect(ctx.pill(pg, "Reset"))
        return [ring(1, btn), ring(2, draw, pad=0, badge=(draw.left() + 2, draw.top() + 10)), ring(3, rst),
                arrow((btn.center().x() + 40, btn.top() - PAD - 2), (draw.right() - 50, draw.bottom() + 6), 0.3)]

    def triggers(d):
        pg = d.page("Triggers")
        d.pump(1.0)
        return pg, []

    def triggers_marks(pg):
        eff = ctx.rect(pg.preset).united(ctx.rect(pg.target))
        return [ring(1, eff), ring(2, ctx.rect(pg.range_btn)), ring(3, ctx.rect(pg.motor_btn))]

    def haptics(d):
        pg = d.page("Haptics")
        d.pump(1.0)
        pg.feel_btn.click()
        d.pump(0.6)
        return pg, [pg.feel_btn.menu_]

    def haptics_marks(pg):
        feel = ctx.rect(pg.feel_btn)
        hd = ctx.menu_item(pg.feel_btn.menu_, 3)  # the first HD pattern, after the three rumbles
        return [ring(1, ctx.rect(pg.check_btn)), ring(2, feel), ring(3, hd, pad=3),
                arrow((feel.left() - PAD - 4, feel.top() - 10), (hd.left() - 8, hd.center().y()), -0.3)]

    def sound(d):
        pg = d.page("Sound & light")
        d.pump(1.0)
        pg.lights_btn.click()
        d.pump(0.6)
        menu = pg.lights_btn.menu_
        sub = menu.actions()[0].menu()
        if sub is not None:
            sub.popup(menu.pos() + menu.actionGeometry(menu.actions()[0]).topRight())
        d.pump(0.5)
        return pg, [menu, sub]

    def sound_marks(pg):
        lights = ctx.rect(pg.lights_btn)
        item = ctx.menu_item(pg.lights_btn.menu_, 0)
        return [ring(1, ctx.rect(pg.bar_row)), ring(2, lights), ring(4, ctx.rect(pg.audio_btn)),
                ring(3, item, pad=3, badge=(item.left() - 4, item.top() + 2)),
                arrow((lights.right() + PAD + 6, lights.top() - 6), (item.right() + 150, item.center().y()), 0.35)]

    def history(d):
        pg = d.page("History")
        d.pump(1.5)
        return pg, []

    def history_marks(pg):
        f = ctx.rect(pg.inner)
        findings = QRect(f.left(), f.top() + 44, 548, 454)
        return [ring(1, ctx.rect(pg.conclusion), pad=6),
                ring(2, findings, pad=0, badge=(findings.left() + 4, findings.top())),
                ring(3, ctx.rect(pg.issues), pad=4), ring(4, ctx.rect(pg.export_btn))]

    def settings_page(d):
        pg = d.page("Settings")
        d.pump(1.0)
        return pg, []

    def settings_marks(pg):
        trk = ctx.rect(pg.track_row)
        return [ring(1, QRect(trk.left(), trk.top() + 10, trk.width(), 76), pad=4),
                ring(2, ctx.rect(pg.lang_menu)), ring(3, ctx.rect(pg.cues_row), pad=4)]

    def reset_marks(pg):
        note = ctx.rect(pg.switch_note)
        return [ring(1, ctx.rect(pg.turn_off_btn)),
                ring(2, note, pad=6, badge=(note.left() - 24, note.top() + 8))]  # the number outside, off the text

    def reset_crop(pg) -> QRect:
        """Only the "Your controller" rows, at full size: the picture is a close-up, not the whole page."""
        box = ctx.rect(pg.edit_controller).united(ctx.rect(pg.turn_off_btn)).united(ctx.rect(pg.switch_note))
        box = box.united(ctx.rect(pg.controller_sub))
        return box.adjusted(-60, -10, 34, 12)

    def compat(d):
        from dualsense_health.ui import main_window as mw

        idx = mw.PAGES.index(mw.XBOX)
        d.window.nav.select(idx)
        d.pump(1.5)
        return d.window.pages[idx], []

    def compat_marks(pg):
        return [ring(1, ctx.rect(pg.xbox_row), pad=4), ring(2, ctx.rect(pg.kind_row), pad=4),
                ring(3, ctx.rect(pg.hide_row), pad=4)]

    def checkup(d):
        pg = d.page("Checkup")
        d.pump(2.5)  # the chips need a few seconds of stick readings
        return pg, []

    def checkup_marks(pg):
        return [ring(1, ctx.rect(pg.checkup_btn)), ring(2, ctx.rect(pg.check_btn))]

    def overview(d):
        pg = d.page("Overview")
        d.pump(5.0)  # the 3D view loads
        return pg, []

    def overview_marks(pg):
        w, h = SIZE
        hero = QRect(int(w * 0.30), int(h * 0.15), int(w * 0.40), int(h * 0.50))
        return [ring(1, hero, pad=0, badge=(hero.left() + 24, hero.top() + 24)), ring(2, ctx.rect(pg.hero.controls)),
                ring(3, ctx.rect(pg.chips_w), pad=4)]

    def overview_checkup_marks(pg):
        return [ring(1, ctx.rect(pg.checkup_btn)), ring(2, ctx.rect(pg.check_btn))]

    def compat_driver(mode: str):
        from dualsense_health.ui import main_window as mw

        mw.PAGES = (*PAGES_NOW, mw.XBOX)[:-3] + (mw.XBOX, *PAGES_NOW[-2:])  # as on Windows: after History, before Help
        d = AppDriver("offset", mode=mode, size=SIZE)
        d.pump(2.0)
        return d

    plan: dict[str, tuple] = {}  # (prepare, marks, shares-another's-picture, crop: a close-up at full size)
    if args.overview_only:
        plan["overview"] = (overview, overview_marks, None)
        plan["checkup"] = (None, overview_checkup_marks, "overview")
    else:
        if lite:
            plan["checkup"] = (checkup, checkup_marks, None)
        plan.update({"sticks": (sticks, sticks_marks, None), "buttons": (buttons, buttons_marks, None),
                     "triggers": (triggers, triggers_marks, None), "haptics": (haptics, haptics_marks, None),
                     "sound": (sound, sound_marks, None), "history": (history, history_marks, None),
                     "settings": (settings_page, settings_marks, None), "compat": (compat, compat_marks, None),
                     "reset": (settings_page, reset_marks, None, reset_crop)})
    only = set(args.only)
    plan = {k: v for k, v in plan.items() if not only or k in only}

    if not plan:
        return
    found: dict[str, dict[str, list[dict]]] = {}  # shot -> theme -> marks (pixels of the picture, as shot)
    sizes: dict[str, tuple[int, int]] = {}  # a close-up's size in px; the others are the whole window

    def shift(m: dict, origin) -> dict:
        """The mark in a close-up's own pixels (a mark may then lie outside it: the check below says so)."""
        ox, oy = origin
        o = dict(m)
        if "rect" in o:
            x, y, w, h = o["rect"]
            o["rect"] = [x - ox, y - oy, w, h]
        for k in ("badge", "from", "to", "at"):
            if k in o:
                o[k] = [o[k][0] - ox, o[k][1] - oy]
        return o

    for mode in THEMES:
        d = ctx.d = AppDriver("offset", mode=mode, size=SIZE)
        if args.overview_only:
            w = d.window
            w.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
            w.move(60, 30)
            w.show()
            w.raise_()
        d.pump(2.5)
        # first the shots that have a picture of their own, then the ones that borrow another's (their marks only)
        order = sorted(plan.items(), key=lambda kv: (kv[0] == "compat", kv[1][2] is not None))
        for key, (prepare, marks_fn, shares, *more) in order:
            crop_fn = more[0] if more else None
            if key == "compat" and sys.platform != "win32":
                d.close()  # the Windows-only page: a window made with it in the page list, last (see the docstring)
                d = ctx.d = compat_driver(mode)
            if shares is None:
                pg, popups = prepare(d)
                if args.overview_only:
                    g = d.window.geometry()
                    img = d.window.screen().grabWindow(0, g.x(), g.y(), g.width(), g.height()).toImage()
                else:
                    img = ctx.grab(popups)
                logical_w = img.width() / (img.devicePixelRatio() or 1)
                marks = marks_fn(pg)
                origin = (0, 0)
                if crop_fn is not None:
                    box = crop_fn(pg).intersected(QRect(0, 0, *SIZE))
                    img, origin = img.copy(box), (box.x(), box.y())
                    sizes[key] = (box.width(), box.height())
                found.setdefault(key, {})[mode] = [shift(m, origin) for m in marks]
                out = ASSETS / ed / mode / f"{key}.webp"
                out.parent.mkdir(parents=True, exist_ok=True)
                small = img if img.width() <= STORE_W else img.scaledToWidth(
                    STORE_W, Qt.TransformationMode.SmoothTransformation)
                small.save(str(out), "WEBP", QUALITY)
                assert abs(logical_w - SIZE[0]) < 2, f"{key}: shot is {logical_w} px wide, not {SIZE[0]}"
                for m in popups:
                    if m is not None:
                        m.close()
                d.pump(0.3)
                print(f"  {ed}/{mode}/{key}: {out.stat().st_size // 1024} KB")
            else:
                found.setdefault(key, {})[mode] = marks_fn(d.page(SHARED_PAGE[key]))
        d.close()
        _mw.PAGES = PAGES_NOW

    def rel(m: dict, size) -> dict:
        w, h = size
        o = dict(m)
        for k in ("rect",):
            if k in o:
                x, y, ww, hh = o[k]
                o[k] = [round(x / w, 4), round(y / h, 4), round(ww / w, 4), round(hh / h, 4)]
        for k in ("badge", "from", "to", "at"):
            if k in o:
                o[k] = [round(o[k][0] / w, 4), round(o[k][1] / h, 4)]
        return o

    for key, (_p, _m, shares, *_more) in plan.items():
        by_theme = found[key]
        dark = by_theme.get("dark") or next(iter(by_theme.values()))
        for mode, marks in by_theme.items():  # the two themes lay the page out the same; say so if they don't
            for a, b in zip(dark, marks, strict=False):
                if json.dumps(a, sort_keys=True) != json.dumps(b, sort_keys=True):
                    print(f"  note: {key}: {mode} differs from dark ({a} / {b})")
                    break
        entry: dict = {"marks": [rel(m, sizes.get(key, SIZE)) for m in dark]}
        if shares:
            entry = {"image": shares, **entry}
        spec[key] = entry
    spec_path.parent.mkdir(parents=True, exist_ok=True)
    spec_path.write_text(json.dumps({"version": 1, "shots": spec}, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print("spec:", spec_path.relative_to(ROOT))


if __name__ == "__main__":
    main()
