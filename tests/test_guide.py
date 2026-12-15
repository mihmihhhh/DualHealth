"""The in-app guide (Settings ▸ Guide, Help ▸ How to use DualHealth): that it opens from both places, that every
topic has its screenshot for both themes and both editions with every mark on its picture, Back / Next / Esc, the
mirrored layout, that Settings still fits, and the wording the owner asked for (where the Create button is)."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

ROOT = Path(__file__).resolve().parents[1]
CREATE = "Create (the small button left of the touchpad)"


@pytest.fixture
def d(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DSH_SILENT", "1")
    from dualsense_health.sim.driver import AppDriver

    drv = AppDriver("healthy", size=(1280, 820))
    yield drv
    drv.close()


# ------------------------------------------------------------------------------------------------ the topics, the files
def test_overview_is_in_the_full_guide_only_and_compatibility_only_on_windows():
    from dualsense_health.ui.guide.topics import topics

    full_win = [t.key for t in topics(lite=False, platform="win32")]
    full_mac = [t.key for t in topics(lite=False, platform="darwin")]
    lite_win = [t.key for t in topics(lite=True, platform="win32")]
    lite_mac = [t.key for t in topics(lite=True, platform="darwin")]
    assert full_win[0] == "overview" and "overview" in full_mac
    assert "overview" not in lite_win and "overview" not in lite_mac
    assert "compat" in full_win and "compat" in lite_win
    assert "compat" not in full_mac and "compat" not in lite_mac
    for keys in (full_win, lite_win):
        assert keys[-1] == "reset" and {"checkup", "sticks", "buttons", "triggers", "haptics", "sound", "history",
                                        "settings"} <= set(keys)


@pytest.mark.parametrize("ed", ["full", "lite"])
@pytest.mark.parametrize("mode", ["dark", "light"])
def test_every_topic_has_a_real_screenshot(ed, mode):
    from PySide6.QtGui import QImage

    from dualsense_health.ui.guide import spec
    from dualsense_health.ui.guide.topics import topics

    for t in topics(lite=(ed == "lite"), platform="win32"):
        for shot in t.shots:
            if shot == "controller":
                continue
            path = spec.image_path(spec.image_name(shot, ed), mode, ed)
            assert path.exists() and path.stat().st_size > 2000, f"{ed}/{mode}/{shot}: no picture at {path}"
            img = QImage(str(path))
            assert not img.isNull() and img.width() <= spec.SHOT_W, f"{path} must load and stay compact"
            assert img.height() / img.width() < 1.0, "a page, not a column"


def test_the_screenshots_stay_small():
    """The whole set ships in the app: well under 5 MB."""
    from dualsense_health.ui.guide import spec

    total = sum(f.stat().st_size for f in spec.ROOT.rglob("*") if f.is_file())
    assert 0 < total < 5 * 1024 * 1024


@pytest.mark.parametrize("ed", ["full", "lite"])
def test_every_mark_is_inside_its_picture_and_matches_a_step(ed):
    from dualsense_health.ui.guide import art, spec
    from dualsense_health.ui.guide.topics import topics

    for t in topics(lite=(ed == "lite"), platform="win32"):
        numbers: set[int] = set()
        for shot in t.shots:
            marks = art.art_marks() if shot == "controller" else spec.marks(shot, ed)
            assert marks, f"{ed}/{shot}: no annotations in the spec"
            for m in marks:
                assert m["kind"] in ("ring", "arrow", "badge")
                for x, y in spec.points(m):
                    assert 0.0 <= x <= 1.0 and 0.0 <= y <= 1.0, f"{ed}/{shot}: {m} leaves the picture"
                if "n" in m:
                    numbers.add(m["n"])
        in_steps = {n for n, _ in t.steps if n}
        assert numbers == in_steps, f"{ed}/{t.key}: badges {numbers} vs numbered steps {in_steps}"


def test_the_shots_share_pictures_only_where_the_spec_says_so():
    from dualsense_health.ui.guide import spec

    assert spec.image_name("checkup", "full") == "overview", "the full app's Checkup starts on the Overview"
    assert spec.image_name("checkup", "lite") == "checkup", "Lite has a Checkup page of its own"
    assert spec.image_name("sticks", "full") == "sticks"


# ------------------------------------------------------------------------------------------------ opening, keys
def test_the_guide_opens_from_settings_and_from_help(d):
    g = d.window.guide_sheet
    assert not g.isVisible()
    page = d.page("Settings")
    assert page.guide_btn.text() == "Guide" and page.guide_btn.isVisible()
    page.guide_btn.click()
    d.pump(0.6)
    assert g.isVisible() and g.index == -1 and len(g.rows) == len(g.topics) > 8
    g.close_sheet()
    d.pump(1.0)
    assert not g.isVisible()

    help_page = d.page("Help")
    assert help_page.guide_row.title == "How to use DualHealth"
    tops = [help_page.guide_row.y()] + [row.y() for row, _c in help_page._rows]
    assert tops[0] == min(tops), "the guide is the first entry of the Help list"
    help_page.guide_row.clicked.emit()
    d.pump(0.6)
    assert g.isVisible() and g.index == -1


def test_back_next_and_escape(d):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    d.window.show_guide()
    d.pump(0.5)
    g = d.window.guide_sheet
    keys = [t.key for t in g.topics]
    QTest.keyClick(g, Qt.Key.Key_Right)  # from the list: the first topic
    d.pump(0.3)
    assert g.index == 0 and g.current().key == keys[0]
    g.next_btn.click()
    d.pump(0.3)
    assert g.index == 1
    QTest.keyClick(g, Qt.Key.Key_Left)
    d.pump(0.3)
    assert g.index == 0 and g.back_btn.isEnabled()
    g.back_btn.click()  # from the first topic: the list
    d.pump(0.3)
    assert g.index == -1
    g.rows[3].clicked.emit()
    d.pump(0.3)
    assert g.index == 3 and g.title.text() == g.topics[3].title
    g.topics_btn.click()
    d.pump(0.3)
    assert g.index == -1
    g.goto(keys[-1])
    d.pump(0.3)
    assert g.next_btn.text() == "Done"
    QTest.keyClick(g, Qt.Key.Key_Escape)
    d.pump(1.0)
    assert not g.isVisible()
    d.window.show_guide(topic="sticks")  # straight to one topic
    d.pump(0.5)
    assert g.current().key == "sticks"
    g.next_btn.click()
    d.pump(0.3)
    g.close_sheet()
    d.pump(1.0)


def test_every_topic_screen_shows_its_pictures_and_steps(d):
    d.window.show_guide()
    d.pump(0.4)
    g = d.window.guide_sheet
    for i, t in enumerate(g.topics):
        g._go(i)
        d.pump(0.1)
        assert g.title.text() == t.title and len(g.step_rows) == len(t.steps)
        assert len(g.figures) == len(t.shots)
        for fig in g.figures:
            assert fig.width() >= 300 and fig.height() > 100
            assert fig.grab().toImage().pixel(fig.width() // 2, fig.height() // 2) is not None
        assert g.fig_col.geometry().bottom() <= g.page.height() and g.page.geometry().bottom() <= g.height()
    g.close_sheet()
    d.pump(1.0)


# ------------------------------------------------------------------------------------------------ mirrored layout
def test_the_layout_mirrors_in_a_right_to_left_window_but_the_pictures_do_not(d):
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtTest import QTest

    from dualsense_health.ui.guide import art

    d.window.show_guide()
    d.pump(0.4)
    g = d.window.guide_sheet
    g._go(2)
    d.pump(0.3)
    ltr = (g.fig_col.mapTo(g, g.fig_col.rect().topLeft()).x(), g.steps_col.mapTo(g, g.steps_col.rect().topLeft()).x())
    assert ltr[0] < ltr[1], "left to right: the pictures first, the steps after"
    g.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
    d.pump(0.3)
    g._go(2)
    d.pump(0.3)
    rtl = (g.fig_col.mapTo(g, g.fig_col.rect().topLeft()).x(), g.steps_col.mapTo(g, g.steps_col.rect().topLeft()).x())
    assert rtl[0] > rtl[1], "right to left: the pictures on the right, the steps on the left"
    back_x = g.back_btn.mapTo(g, g.back_btn.rect().topLeft()).x()
    next_x = g.next_btn.mapTo(g, g.next_btn.rect().topLeft()).x()
    assert next_x < back_x, "Back on the right, Next on the left"
    QTest.keyClick(g, Qt.Key.Key_Left)  # Left goes on in a mirrored window
    d.pump(0.3)
    assert g.index == 3
    QTest.keyClick(g, Qt.Key.Key_Right)
    d.pump(0.3)
    assert g.index == 2
    # the screenshots are pictures of the app as it looks in English: a mirrored window never flips them, the marks stay
    assert all(not f.mirrored for f in g.figures)
    rect = QRectF(0, 0, 1000, 640)
    mark = {"kind": "ring", "n": 1, "rect": [0.1, 0.2, 0.3, 0.1]}
    assert art.ring_rect(rect, mark).left() == pytest.approx(100)
    assert art.ring_rect(rect, mark, mirrored=True).left() == pytest.approx(600), "a picture taken mirrored flips them"
    g.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
    g.close_sheet()
    d.pump(1.0)


# ------------------------------------------------------------------------------------------------ Settings still fits
def test_settings_still_fits_without_scrolling_with_the_guide_pill(d):
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QScrollArea

    page = d.page("Settings")
    d.pump(0.8)
    sa = page.parentWidget()
    while sa is not None and not isinstance(sa, QScrollArea):
        sa = sa.parentWidget()
    assert sa is not None and sa.verticalScrollBar().maximum() == 0, "Settings must not scroll at 1280 x 820"
    a = page.guide_btn.mapTo(d.window, QPoint(0, 0))
    b = page.about_btn.mapTo(d.window, QPoint(0, 0))
    assert page.guide_btn.isVisible() and page.about_btn.isVisible()
    assert abs(a.y() - b.y()) < 3, "Guide sits beside About"
    assert a.x() + page.guide_btn.width() <= b.x() or b.x() + page.about_btn.width() <= a.x()
    assert 0 <= a.y() and a.y() + page.guide_btn.height() <= d.window.height()


# ------------------------------------------------------------------------------------------------ wording
def test_the_faq_has_the_turn_off_another_device_and_reset_answer(d):
    from dualsense_health.ui.pages import faq

    entry = [(q, a) for q, a in faq.QA if q == "Turning it off, using it with another device, and a full reset"]
    assert len(entry) == 1
    answer = entry[0][1]
    for part in ("hold PS for 10 seconds", "Settings ▸ Your controller ▸ Turn off controller",
                 "reconnects to the last device it was paired with", CREATE, "until the light bar flashes quickly",
                 "DualSense Wireless Controller", "small hole on the back", "SONY lettering", "5 seconds",
                 "USB cable and press PS"):
        assert part in answer, part
    page = d.page("Help")
    assert any(qw.text_ == entry[0][0] for qw, _aw in page.faq.items), "and it is listed in Help ▸ Questions"


def test_every_mention_of_create_says_where_it_is(d):
    from dualsense_health.diagnostics import system_detect  # noqa: F401  (the source is read below)
    from dualsense_health.troubleshoot import connection
    from dualsense_health.ui.guide.topics import topics
    from dualsense_health.ui.pages import faq, settings_page

    texts = [connection.pairing_steps(), settings_page.SWITCH_NOTE]
    texts += [a for _q, a in faq.QA if a]
    for lite in (False, True):
        for t in topics(lite=lite, platform="win32"):
            texts += [t.lead, t.note, *(s for _n, s in t.steps)]
    src = (ROOT / "src" / "dualsense_health" / "diagnostics" / "system_detect.py").read_text(encoding="utf-8")
    texts += re.findall(r'"([^"\n]*hold Create[^"\n]*)"', src)
    mentions = [t for t in texts if re.search(r"\bCreate\b", t)]
    assert len(mentions) >= 5, "the pairing steps, the Settings note, the guide, two Help answers"
    for t in mentions:
        for m in re.finditer(r"\bCreate\b", t):
            assert t[m.start():].startswith(CREATE), f"'Create' without its place in: {t[:90]}"
    assert CREATE in connection.pairing_steps() and CREATE in settings_page.SWITCH_NOTE


def test_the_lights_menu_names_its_tests_so_they_differ_from_the_pickers(d):
    page = d.page("Sound & light")
    menu = page.lights_btn.menu_
    texts = [a.text() for a in menu.actions() if not a.isSeparator()]
    assert {"Player lights", "Mute light"} <= set(texts), "the setters"
    assert {"Test side lights", "Test player lights", "Test mute light"} <= set(texts), "the tests say so"
    assert "Player LEDs" not in texts and "Mute LED" not in texts


def test_the_guide_in_lite_has_no_overview_and_its_own_pictures(tmp_path):
    script = textwrap.dedent('''
        import json
        from dualsense_health.sim.driver import AppDriver
        from dualsense_health.ui.guide import art, spec
        d = AppDriver("healthy", size=(1280, 820))
        d.window.show_guide(); d.pump(0.4)
        g = d.window.guide_sheet
        out = {"keys": [t.key for t in g.topics], "ok": []}
        for mode in ("dark", "light"):
            for t in g.topics:
                for shot in t.shots:
                    if shot != "controller":
                        out["ok"].append(not art.shot_image(shot, mode).isNull())
        out["dir"] = spec.edition_dir().name
        print(json.dumps(out))
    ''')
    env = dict(os.environ, DSH_EDITION="lite", QT_QPA_PLATFORM="offscreen", DSH_SILENT="1", DSH_LANGUAGE="en",
               DSH_DATA_DIR=str(tmp_path), DSH_NO_HIDHIDE="1")
    env.pop("DSH_NO_3D", None)
    proc = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, env=env, cwd=ROOT,
                          timeout=180)
    lines = [ln for ln in proc.stdout.splitlines() if ln.startswith("{")]
    assert proc.returncode == 0 and lines, proc.stderr[-1200:]
    out = json.loads(lines[-1])
    assert out["dir"] == "lite" and "overview" not in out["keys"] and out["keys"][0] == "checkup"
    assert out["ok"] and all(out["ok"])


def test_the_guide_stays_short():
    """Not a manual: at most three numbered steps a screen, a step is one or two sentences, and the details are a
    click away in Help (the More in Help button)."""
    from dualsense_health.ui.guide.topics import topics

    for lite in (False, True):
        for t in topics(lite=lite, platform="win32"):
            numbered = [text for n, text in t.steps if n]
            assert 1 <= len(numbered) <= 3, f"{t.key}: {len(numbered)} numbered steps"
            for text in numbered:
                assert len(re.findall(r"[.!?](?:\s|$)", text)) <= 2, f"{t.key}: too long: {text}"
                assert len(text) <= 190, f"{t.key}: {len(text)} characters: {text}"


def test_every_topic_screen_links_to_help(d):
    d.window.show_guide(topic="sticks")
    d.pump(0.5)
    g = d.window.guide_sheet
    assert g.help_btn.text() == "More in Help"
    g.help_btn.click()
    d.pump(1.0)
    assert not g.isVisible() and d.window.current_page_name() == "Help"
