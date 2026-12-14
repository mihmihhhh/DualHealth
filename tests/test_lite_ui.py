"""DualHealth Lite, the window: no Overview, the first page, shortcuts, the chips, the Checkup, the light pickers, the
name, and that none of it needs QtWebEngine.

The page list is fixed when `ui.main_window` is imported, so each scenario runs in a fresh interpreter with
DSH_EDITION=lite and the web engine made unimportable (a None entry in sys.modules makes `import` raise). The scripts
print one JSON line; the tests below read it. Two interpreters in all (the window; the opening titles), shared by every
test in the module.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

ROOT = Path(__file__).resolve().parents[1]

PRELUDE = '''
import json, os, sys, time
BLOCKED = ["PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick", "PySide6.QtWebChannel",
           "PySide6.QtQuickWidgets", "PySide6.QtPdf", "PySide6.QtPdfWidgets", "PySide6.QtQml", "PySide6.QtQuick",
           "PySide6.QtOpenGL", "PySide6.QtOpenGLWidgets", "PySide6.QtPositioning"]
for m in BLOCKED:
    sys.modules[m] = None  # `import PySide6.QtWebEngineCore` now raises ImportError, as in a bundle that left it out
out = {}
'''


def run_lite(script: str, tmp_path: Path, timeout: int = 180, intro: bool = False) -> dict:
    env = dict(os.environ, DSH_EDITION="lite", QT_QPA_PLATFORM="offscreen", DSH_SILENT="1", DSH_LANGUAGE="en",
               DSH_DATA_DIR=str(tmp_path), DSH_NO_HIDHIDE="1", DSH_REDUCED_MOTION="0")
    env.pop("DSH_NO_3D", None)  # Lite must not need the "no 3D" switch the other tests set
    if intro:
        env["DSH_INTRO"] = "1"
    proc = subprocess.run([sys.executable, "-c", PRELUDE + textwrap.dedent(script)], capture_output=True, text=True,
                          env=env, cwd=ROOT, timeout=timeout)
    lines = [ln for ln in proc.stdout.splitlines() if ln.startswith("{")]
    assert proc.returncode == 0 and lines, f"exit {proc.returncode}\n{proc.stderr[-1500:]}\n{proc.stdout[-500:]}"
    return json.loads(lines[-1])


WINDOW_SCRIPT = '''
from dualsense_health.sim.driver import AppDriver
from PySide6.QtGui import QShortcut
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt

# the whole app imports without the web engine, except the two modules Lite does not ship
import importlib, pkgutil
import dualsense_health
LEFT_OUT = {"dualsense_health.ui.view3d.widget", "dualsense_health.ui.widgets.hero3d"}
failed = []
for mod in pkgutil.walk_packages(dualsense_health.__path__, "dualsense_health."):
    n = mod.name
    if n in LEFT_OUT or n.startswith("dualsense_health.ui.view3d.demo") or n.endswith("__main__"):
        continue
    try:
        importlib.import_module(n)
    except Exception as exc:
        failed.append(f"{n}: {type(exc).__name__}: {exc}")
out["import_failures"] = failed

d = AppDriver("offset", size=(1280, 820))
w = d.window
from dualsense_health.ui import main_window as mw
out["pages"] = list(mw.PAGES)
out["menu"] = list(w.nav.all_items)
out["cycle"] = list(w.nav.items)
out["first_page"] = w.current_page_name()
out["title"] = w.windowTitle()
out["brand_tip"] = w.title.toolTip()
out["hero_has_view"] = getattr(w.hero, "view", None) is not None
out["no_overview_widget"] = not any(type(p).__name__ == "ControllerHero" for p in w.findChildren(type(w.dashboard)))

# Ctrl+1 .. Ctrl+9: each opens the page at that place of the list without the Overview
shortcuts = {s.key().toString(): s for s in w.findChildren(QShortcut)}
d.page("Settings")
shortcuts["Ctrl+1"].activated.emit()
d.pump(0.3)
out["ctrl1"] = w.current_page_name()
shortcuts["Ctrl+9"].activated.emit()
d.pump(0.3)
out["ctrl9"] = w.current_page_name()
shortcuts["Ctrl+,"].activated.emit()
d.pump(0.3)
out["ctrl_comma"] = w.current_page_name()
out["numbered"] = sorted(k for k in shortcuts if k.startswith("Ctrl+") and k[5:].isdigit())

# L1 / R1 cycling (the controller): never lands on an Overview; from Help/Settings R1 -> first, L1 -> last section
w.go("Help")
out["r1_from_help"] = w.neighbour(+1)
out["l1_from_help"] = w.neighbour(-1)
w.go(w.nav.items[-1])
out["r1_from_last"] = w.neighbour(+1)
w.go(w.nav.items[0])
out["l1_from_first"] = w.neighbour(-1)
steps = []
d.page(w.nav.items[0])
for _ in range(len(w.nav.items)):
    w.step_page(+1)
    d.pump(0.05)
    steps.append(w.current_page_name())
out["r1_walk"] = steps

# the Checkup page: the status chips, Checkup and Internals only
page = d.page("Checkup")
d.pump(5.0)  # the chips need a few seconds of stick readings, the signal a few seconds of reports
out["checkup_page_is_dashboard"] = page is w.dashboard
out["chips"] = [page.chip_sticks.text(), page.chip_calib.text(), page.chip_link.text()]
out["chips_visible"] = [page.chip_sticks.isVisible(), page.chip_calib.isVisible(), page.chip_link.isVisible()]
out["buttons"] = [page.checkup_btn.text(), page.check_btn.text()]
out["buttons_visible"] = [page.checkup_btn.isVisible(), page.check_btn.isVisible()]
page.checkup_btn.click()
d.pump(1.5)
out["checkup_running"] = bool(page.checkup.running)
page.checkup_btn.click()  # Stop
d.pump(1.0)
out["checkup_stopped"] = not page.checkup.running
page.close_results()
page.check_btn.click()  # Internals only
end = time.monotonic() + 14
while time.monotonic() < end and not page.results.isVisible():
    d.pump(0.3)
out["internals_results_shown"] = page.results.isVisible()
out["internals_rows"] = page.results_lay.count()
page.close_results()

# the chip's click-through goes to a page that exists in Lite
page.chip_sticks.clicked.emit()
d.pump(0.3)
out["chip_target"] = w.current_page_name()

# Sound & light: the light bar row, the player lights and the mute light
sl = d.page("Sound & light")
d.pump(0.5)
out["bar_row"] = len(sl.bar_row.keys())
out["player_choices"] = [a.text() for a in sl.player_menu.actions()]
out["mute_choices"] = [a.text() for a in sl.mute_menu.actions()]
sl.player_menu.actions()[2].trigger()  # Player 2
d.pump(0.3)
out["player_leds_after_pick"] = d.hub.output.player_leds
sl.mute_menu.actions()[1].trigger()  # On
d.pump(0.3)
out["mute_led_after_pick"] = d.hub.output.mute_led
sl.player_menu.aboutToShow.emit()
out["player_ticked"] = [a.text() for a in sl.player_menu.actions() if a.isChecked()]
sl.bar_row._choose(sl.bar_row.keys().index("red"))
d.pump(0.3)
out["bar_after_pick"] = list(d.hub.output.lightbar)

# Settings: no high-detail-textures row; About says Lite
st = d.page("Settings")
d.pump(0.5)
from PySide6.QtWidgets import QLabel
texts = " | ".join(lb.text() for lb in st.findChildren(QLabel) if lb.isVisible())
out["settings_has_hd_row"] = "High-detail textures" in texts
out["settings_hd_row_visible"] = st.hd_row.isVisible()
w.show_about()
d.pump(0.6)
out["about_title"] = w.about_sheet.title.text()
out["about_rows"] = list(w.about_sheet.rows.keys())
from dualsense_health import about
out["about_app_name"] = about.APP_NAME
out["support_text"] = about.support_text()
out["welcome_title"] = about.WELCOME_TITLE

# the Help questions speak of this edition
from dualsense_health.ui.pages import faq
qs = [q for q, _a in faq.QA]
out["faq_overview"] = any("Overview" in q or "Overview" in (a or "") for q, a in faq.QA)
out["faq_has_checkup_q"] = "What does the Checkup page show?" in qs

out["web_engine_loaded"] = sorted(n for n, m in sys.modules.items() if m is not None
                                  and (n.startswith("PySide6.QtWebEngine") or n == "PySide6.QtWebChannel"))
out["viewer_loaded"] = [n for n in ("dualsense_health.ui.view3d.widget", "dualsense_health.ui.widgets.hero3d")
                        if n in sys.modules]
d.close()
print(json.dumps(out))
'''

INTRO_SCRIPT = '''
from PySide6.QtWidgets import QApplication
from dualsense_health.ui import theme
from dualsense_health.ui.main_window import MainWindow
app = QApplication([])
theme.apply(app)
w = MainWindow(simulate="healthy")
w.resize(1000, 640)
w.show()
out["intro_due"] = bool(w._intro_due)
seen = {"intro": False}
t0 = time.monotonic()
bloomed_at = None
gone_at = None
while time.monotonic() - t0 < 30:
    app.processEvents()
    if getattr(w, "intro", None) is not None:
        seen["intro"] = True
    if w._chrome_in and bloomed_at is None:
        bloomed_at = time.monotonic() - t0
    if seen["intro"] and getattr(w, "intro", None) is None and gone_at is None:
        gone_at = time.monotonic() - t0
    if bloomed_at is not None and gone_at is not None and time.monotonic() - t0 > max(bloomed_at, gone_at) + 3.5:
        break
    time.sleep(0.01)
out["intro_shown"] = seen["intro"]
out["bloomed_at"] = bloomed_at
out["intro_gone_at"] = gone_at
out["chrome_in"] = bool(w._chrome_in)
out["opacity_effects_left"] = sum(1 for x in w._bloom_targets if x.graphicsEffect() is not None)
out["page"] = w.current_page_name()
out["web_engine_loaded"] = sorted(n for n, m in sys.modules.items()
                                  if m is not None and n.startswith("PySide6.QtWebEngine"))
w.close()
print(json.dumps(out))
'''


@pytest.fixture(scope="module")
def window(tmp_path_factory) -> dict:
    return run_lite(WINDOW_SCRIPT, tmp_path_factory.mktemp("lite-window"), timeout=240)


@pytest.fixture(scope="module")
def intro(tmp_path_factory) -> dict:
    return run_lite(INTRO_SCRIPT, tmp_path_factory.mktemp("lite-intro"), timeout=120, intro=True)


# ------------------------------------------------------------------------------------------ pages and shortcuts
def test_there_is_no_overview_anywhere(window):
    assert "Overview" not in window["pages"] and "Overview" not in window["menu"]
    assert window["menu"] == window["pages"], "the page menu lists the pages in the same order"
    assert not window["hero_has_view"] and window["no_overview_widget"]


def test_lite_opens_on_sticks_the_first_page_of_the_list(window):
    assert window["first_page"] == "Sticks" == window["pages"][0]


def test_checkup_is_a_page_in_the_menu_and_the_cycle(window):
    assert "Checkup" in window["menu"] and "Checkup" in window["cycle"]
    assert window["checkup_page_is_dashboard"]


def test_ctrl_1_opens_the_first_remaining_page_and_ctrl_9_help(window):
    assert window["ctrl1"] == "Sticks"
    assert window["ctrl9"] == "Help"
    assert window["ctrl_comma"] == "Settings"
    assert window["numbered"] == [f"Ctrl+{n}" for n in range(1, 10)]


def test_l1_r1_cycle_the_sections_without_an_overview(window):
    cycle = window["cycle"]
    assert window["r1_from_help"] == cycle[0] == "Sticks"
    assert window["l1_from_help"] == cycle[-1]
    assert window["r1_from_last"] == cycle[0] and window["l1_from_first"] == cycle[-1]
    assert window["r1_walk"] == [*cycle[1:], cycle[0]]


# ------------------------------------------------------------------------------------------ the Overview's features
def test_the_status_chips_are_shown_with_their_words(window):
    assert all(window["chips_visible"])
    sticks, calibration, signal = window["chips"]
    assert "Sticks" in sticks, "the stick chip says whether they rest at the centre"
    assert calibration, "the calibration chip says whether one is saved"
    assert signal.startswith("Signal"), "the connection chip says how the reports arrive"


def test_checkup_and_internals_only_are_reachable_and_work(window):
    assert window["buttons"] == ["Checkup", "Internals only"] and all(window["buttons_visible"])
    assert window["checkup_running"] and window["checkup_stopped"], "Checkup starts and Stop stops it"
    assert window["internals_results_shown"] and window["internals_rows"] >= 2, "Internals only lists its results"
    assert window["chip_target"] == "Sticks", "a chip leads on to the page that fixes it"


def test_the_light_bar_player_lights_and_mute_light_can_be_picked_on_sound_and_light(window):
    assert window["bar_row"] >= 8
    assert window["player_choices"] == ["Off", "Player 1", "Player 2", "Player 3", "Player 4", "All five"]
    assert window["mute_choices"] == ["Off", "On"]
    assert window["player_leds_after_pick"] == 0b01010
    assert window["mute_led_after_pick"] == 1
    assert window["player_ticked"] == ["Player 2"], "the one in use is ticked"
    assert window["bar_after_pick"] == [255, 0, 0], "a light-bar colour from the row reaches the controller"


def test_the_help_questions_speak_of_the_checkup_page_not_the_overview(window):
    assert window["faq_has_checkup_q"] and not window["faq_overview"]


# ------------------------------------------------------------------------------------------ names
def test_the_window_brand_about_and_welcome_say_lite(window):
    assert window["title"].startswith("DualHealth Lite")
    assert window["brand_tip"] == "DualHealth Lite"
    assert window["about_title"] == "About DualHealth Lite" and window["about_app_name"] == "DualHealth Lite"
    assert "Edition" in window["about_rows"] and "Version" in window["about_rows"]
    assert window["welcome_title"] == "Welcome to DualHealth Lite"
    assert "Edition: Lite: the same app, without the 3D controller." in window["support_text"]


def test_settings_has_no_3d_only_row(window):
    assert not window["settings_has_hd_row"] and not window["settings_hd_row_visible"]


# ------------------------------------------------------------------------------------------ no web engine
def test_the_whole_app_imports_and_runs_with_the_web_engine_unimportable(window):
    assert window["import_failures"] == []
    assert window["web_engine_loaded"] == [], "nothing Lite does touched QtWebEngine"
    assert window["viewer_loaded"] == [], "neither the viewer widget nor the Overview's hero was imported"


# ------------------------------------------------------------------------------------------ the opening
def test_the_ui_blooms_in_straight_after_the_intro_without_a_3d_page(intro):
    assert intro["intro_due"] and intro["intro_shown"], "the opening titles and waves still play"
    assert intro["bloomed_at"] is not None, "the UI came in"
    assert intro["intro_gone_at"] is not None and intro["intro_gone_at"] < 20
    # no wait for a controller entrance: the bloom starts as the titles thin out, never seconds after they are gone
    assert intro["bloomed_at"] <= intro["intro_gone_at"] + 1.0, intro
    assert intro["opacity_effects_left"] == 0, "every piece finished fading in"
    assert intro["page"] == "Sticks"
    assert intro["web_engine_loaded"] == []
