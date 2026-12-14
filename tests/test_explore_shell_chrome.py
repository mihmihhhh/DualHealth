"""UX explore 2026-12-13, shell part: centred action row, centred page menu, one queued pill for the hold cue and
the toast, L1/R1 from Help/Settings, the veil, the registration sheet, neutral accent, auto-scale."""

from __future__ import annotations

import sys

import pytest

pytest.importorskip("PySide6")


@pytest.fixture
def make(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    from dualsense_health.sim.driver import AppDriver
    from dualsense_health.ui.activity import FRONT, activity

    made = []

    def build(size=(1280, 820), scenario="healthy", mode="dark"):
        d = AppDriver(scenario, mode=mode, size=size)
        activity().force(FRONT)
        made.append(d)
        return d

    yield build
    for d in made:
        d.close()


# ---------------------------------------------------------------------------------------------------- #3 actions
@pytest.mark.parametrize("size", [(930, 600), (1280, 820), (1920, 1080)])
def test_action_row_is_centred_on_every_page(make, size):
    from dualsense_health.ui.design import Pill
    from dualsense_health.ui.main_window import PAGES

    d = make(size)
    w = d.window
    ys = set()
    for name in PAGES:
        d.page(name)
        d.pump(0.25)
        pills = [b for b in w.actions.currentWidget().findChildren(Pill) if b.isVisible()]
        ys.add(w.actions.mapTo(w.stage, w.actions.rect().topLeft()).y())
        if not pills:
            continue
        left = min(b.mapTo(w.stage, b.rect().topLeft()).x() for b in pills)
        right = max(b.mapTo(w.stage, b.rect().topRight()).x() for b in pills)
        # macOS fonts make the Overview's pills a few px asymmetric at the smallest window (4 px at 930 px wide today)
        tol = 2 if sys.platform == "win32" else 6
        assert abs((left + right) / 2 - w.stage.width() / 2) <= tol, (name, left, right, w.stage.width())
    assert len(ys) == 1, ys  # the row never moves when the page changes


# ---------------------------------------------------------------------------------------------------- #4 page menu
def test_menu_label_is_centred_in_the_pill(make):
    from PySide6.QtGui import QFontMetrics

    from dualsense_health.ui import theme
    from dualsense_health.ui.page_menu import CHEVRON_W

    d = make()
    nav = d.window.nav
    fm = QFontMetrics(theme.label_font(11))
    # the widest name fits between the two reserved chevron widths, so short names are centred, not left-aligned
    assert nav.width() >= max(fm.horizontalAdvance(t.upper()) for t in nav.all_items) + 2 * CHEVRON_W
    d.pump(0.2)
    img = nav.grab().toImage()
    mid = img.width() // 2
    cols = [x for x in range(CHEVRON_W, img.width() - CHEVRON_W)  # text is opaque, the pill's glass is ~6 %
            if any(img.pixelColor(x, y).alpha() > 100 for y in range(10, img.height() - 10))]
    assert cols, "label not drawn"
    assert abs((cols[0] + cols[-1]) / 2 - mid) <= 3


def test_open_list_is_centred_and_solid(make):
    d = make()
    w = d.window
    w.nav.toggle()
    d.pump(0.5)
    img = w.stage.grab().toImage()
    pr = w.menu_panel._panel_rect()
    seen = 0
    for i, r in w.menu_panel._rows():
        row_y = int(r.center().y())
        xs = [x for x in range(int(r.left()) + 4, int(r.right()) - 4)
              if any(img.pixelColor(x, y).lightness() > 90 for y in range(row_y - 5, row_y + 6))]
        if not xs:
            continue
        seen += 1
        assert abs((xs[0] + xs[-1]) / 2 - pr.center().x()) <= 14, (w.nav.all_items[i], xs[0], xs[-1])
    assert seen >= 8


# ---------------------------------------------------------------------------------------------------- #15 one pill
def test_one_pill_for_cue_and_toast(make):
    d = make((930, 600))
    w = d.window
    assert w.toast_pill is w.hold_hint
    d.page("Buttons")
    w.toast("Saved the report", 6.0)
    d.pump(0.4)
    assert w.hold_hint.text == "Saved the report"
    w.hold_hint.show_hold("r1", "Triggers", 0.4)  # the cue wins while held …
    d.pump(0.2)
    assert w.hold_hint.text == "Keep holding R1 for Triggers"
    w.toast("Another message", 6.0)  # … and a new toast waits
    assert w.hold_hint.text == "Keep holding R1 for Triggers"
    w.hold_hint.dismiss()  # … then the waiting toast resumes
    d.pump(0.2)
    assert w.hold_hint.text == "Another message" and w.hold_hint.isVisible()


def test_pill_sits_above_the_actions_and_inside_the_stage(make):
    d = make((930, 600))
    w = d.window
    w.toast("Saved my-report-2026-12-13.html to your Documents", 6.0)
    d.pump(0.5)
    pill, acts = w.hold_hint.geometry(), w.actions.geometry()
    assert pill.bottom() < acts.top()
    assert pill.left() >= 0 and pill.right() <= w.stage.width()
    assert abs(pill.center().x() - w.stage.width() / 2) <= 1


# ---------------------------------------------------------------------------------------------------- #20 / #21
def test_ctrl_9_is_help_and_ctrl_comma_is_settings(make):
    from PySide6.QtGui import QShortcut

    d = make()
    w = d.window
    keys = {s.key().toString() for s in w.findChildren(QShortcut)}
    assert {f"Ctrl+{i}" for i in range(1, 10)} <= keys and "Ctrl+," in keys
    nine = next(s for s in w.findChildren(QShortcut) if s.key().toString() == "Ctrl+9")
    nine.activated.emit()  # the shortcut itself: Compatibility (Windows) takes no number, so Help stays Ctrl+9
    d.pump(0.5)
    assert w.current_page_name() == "Help"


@pytest.mark.parametrize("start", ["Help", "Settings"])
def test_l1_r1_from_help_or_settings(make, start):
    d = make()
    w = d.window
    d.page(start)
    from dualsense_health.ui.main_window import CORNER, PAGES

    last = [p for p in PAGES if p not in CORNER][-1]  # History on a Mac, Compatibility on Windows
    assert w.neighbour(-1) == last and w.neighbour(+1) == "Overview"
    w.step_page(-1)
    d.pump(0.4)
    assert w.current_page_name() == last
    d.page(start)
    w.step_page(+1)
    d.pump(0.4)
    assert w.current_page_name() == "Overview"


# ---------------------------------------------------------------------------------------------------- #24 veil
def test_veil_hides_the_page_and_its_actions(make):
    from dualsense_health.ui.hub import OTHER_PAD_TEXT
    from dualsense_health.ui.offline import VEIL_OPACITY

    assert VEIL_OPACITY >= 0.96
    d = make((930, 600))
    w = d.window
    d.page("Sticks")
    d.hub._try_connect = lambda: None
    d.sim.unplug()
    d.pump(2.0)
    assert w.offline.isVisible() and not w.actions.isVisible()
    d.page("Help")  # Help stays usable: its row is back
    d.pump(0.7)
    assert not w.offline.isVisible() and w.actions.isVisible()
    d.page("Sticks")
    d.pump(0.7)
    d.hub.other_pad = "DualShock 4 (PS4)"
    d.hub.error.emit(OTHER_PAD_TEXT.format(family="PS4"))
    d.pump(0.2)
    assert w.subtitle.text() == "DualShock 4 found"
    assert w.subtitle.fontMetrics().horizontalAdvance(w.subtitle.text()) <= w.brand_w.width()


# ---------------------------------------------------------------------------------------------------- #25 sheet
def test_registration_sheet_hides_the_page_and_blocks_the_menu(make):
    d = make((930, 600))
    w = d.window
    w.ask_registration(force=True)
    d.pump(1.0)
    assert w.register.isVisible() and not w.actions.isVisible()
    assert not w.nav.isEnabled()
    w.nav.toggle()  # a click or Options on the controller does nothing under the sheet
    assert not w.nav.is_open()
    w._shortcut_page(2)
    d.pump(0.3)
    assert w.current_page_name() == "Overview"
    w.register.skip()
    d.pump(1.2)
    assert w.nav.isEnabled() and w.actions.isVisible()


# ---------------------------------------------------------------------------------------------------- #8 neutral
@pytest.mark.parametrize("mode", ["dark", "light"])
def test_accent_is_neutral(mode):
    from dualsense_health.ui import theme

    a = theme.PALETTES[mode]["ACCENT"].lstrip("#")
    r, g, b = (int(a[i:i + 2], 16) for i in (0, 2, 4))
    assert max(r, g, b) - min(r, g, b) <= 8, a  # no blue
    assert theme.PALETTES[mode]["ACCENT"] == theme.PALETTES[mode]["INK"]
    assert theme.PALETTES[mode]["GOOD"] != theme.PALETTES[mode]["ACCENT"]  # status colours stay colours


def test_focus_stays_visible_on_a_solid_pill(make):
    from PySide6.QtCore import Qt

    from dualsense_health.ui.design import Pill

    d = make()
    focused, plain = Pill("Check"), Pill("Check")
    for k, pill in enumerate((focused, plain)):
        pill.setParent(d.window.stage)
        pill.move(20, 200 + 100 * k)
        pill.show()
    focused.setFocus(Qt.FocusReason.TabFocusReason)
    d.pump(0.2)
    assert focused.grab().toImage() != plain.grab().toImage()


# ---------------------------------------------------------------------------------------------------- #32 scale
def test_auto_scale_starts_lower_but_never_doubles_the_os_scale():
    from dualsense_health.ui import main_window as mw

    class Geo:
        def __init__(self, w, h):
            self._w, self._h = w, h

        def width(self):
            return self._w

        def height(self):
            return self._h

    class Screen:
        def __init__(self, w, h, dpr):
            self.g, self.dpr = Geo(w, h), dpr

        def availableGeometry(self):  # noqa: N802
            return self.g

        def devicePixelRatio(self):  # noqa: N802
            return self.dpr

    class App:
        def __init__(self, w, h, dpr=1.0):
            self.s = Screen(w, h, dpr)

        def primaryScreen(self):  # noqa: N802
            return self.s

    f = mw.auto_scale_factor
    assert f(App(1920, 1040)) == 1.0 and f(App(1366, 728)) == 1.0
    assert f(App(2560, 1400)) == 1.25  # QHD at 100 %: captions no longer 10–12 px
    assert f(App(3840, 2120)) == 1.5 and f(App(5120, 2840)) == 2.0
    # Windows 4K at 125–200 %: the OS already scaled the layout, so never scale twice
    for logical, dpr in ((3072, 1.25), (2560, 1.5), (2194, 1.75), (1920, 2.0)):
        assert f(App(logical, round(logical * 9 / 16) - 40, dpr)) == 1.0
    assert f(App(2560, 1400, 2.0)) == 1.0  # a Retina Mac at 2560 × 1440 points
