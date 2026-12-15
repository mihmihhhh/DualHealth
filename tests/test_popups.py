"""Pop-ups that appear on their own (the health note, the first-use light hint, a passing toast): they wait for the
intro and a calm moment, come one at a time, and sit clear of the controls (ui/popups.py, owner 2026-12-15)."""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QRect  # noqa: E402

from dualsense_health.health.notices import Notice  # noqa: E402
from dualsense_health.ui import popups  # noqa: E402

CID = "00:00:5E:00:53:01"
NEWS = [Notice("right", "watch", "Right stick drift is getting worse"),
        Notice("phantom", "bad", "Circle pressed itself")]


@pytest.fixture(autouse=True)
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    return tmp_path


@pytest.fixture
def quick(monkeypatch):
    """A short calm moment and gap, so the rules can be watched in a fraction of a second."""
    monkeypatch.setattr(popups, "CALM_MS", 600)
    monkeypatch.setattr(popups, "GAP_MS", 300)
    monkeypatch.setattr(popups, "PUMP_MS", 50)


def pump(seconds: float) -> None:
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.003)


# ---------------------------------------------------------------------------------------------- the queue itself
def test_nothing_shows_while_blocked_nor_before_the_calm_moment(quick):
    state = {"blocked": True, "shown": 0}
    pump(0)
    q = popups.PopupQueue(lambda: state["blocked"])
    q.offer("notice", lambda: state.update(shown=state["shown"] + 1), lambda: False, popups.NOTICE)
    pump(1.0)
    assert state["shown"] == 0, "blocked (the intro is playing): not a thing"
    state["blocked"] = False  # the intro is over
    pump(0.35)
    assert state["shown"] == 0, "not straight after it: the calm moment first"
    pump(0.7)
    assert state["shown"] == 1
    pump(0.5)
    assert state["shown"] == 1, "once"


def test_every_moment_in_the_way_restarts_the_calm(quick):
    state = {"blocked": False, "shown": 0}
    pump(0)
    q = popups.PopupQueue(lambda: state["blocked"])
    q.offer("notice", lambda: state.update(shown=state["shown"] + 1), lambda: False, popups.NOTICE)
    pump(0.4)
    state["blocked"] = True  # a sheet opens before the calm moment was up
    pump(0.5)
    state["blocked"] = False  # ...and closes: the calm starts again from here
    pump(0.4)
    assert state["shown"] == 0
    pump(0.5)
    assert state["shown"] == 1


def test_two_unprompted_popups_never_show_at_once_and_the_note_goes_first(quick):
    on = {"note": False, "hint": False}
    log = []
    pump(0)

    def show(name):
        def inner():
            assert not any(on.values()), f"{name} appeared over another pop-up"
            on[name] = True
            log.append((name, time.monotonic()))
        return inner

    q = popups.PopupQueue(lambda: False)
    q.offer("light-hint", show("hint"), lambda: on["hint"], popups.LIGHT_HINT)  # offered FIRST...
    q.offer("notice", show("note"), lambda: on["note"], popups.NOTICE)  # ...but the note outranks it
    pump(1.2)
    assert [n for n, _t in log] == ["note"], "the hint waits while the note is up"
    on["note"] = False  # the note is put away
    left = time.monotonic()
    pump(0.1)
    assert len(log) == 1, "and then a gap, not at once"
    pump(0.7)
    assert [n for n, _t in log] == ["note", "hint"]
    assert log[1][1] - left >= popups.GAP_MS / 1000 - 0.05


def test_a_resident_note_stops_holding_the_queue_after_a_while(quick):
    shown = []
    pump(0)
    q = popups.PopupQueue(lambda: False)
    q.offer("notice", lambda: shown.append("note"), lambda: True, popups.NOTICE, hold_s=0.5)  # on screen for good
    q.offer("hint", lambda: shown.append("hint"), lambda: False, popups.LIGHT_HINT)
    pump(1.0)
    assert shown == ["note"]
    pump(1.2)
    assert shown == ["note", "hint"], "the note is a line under the menu by now; the hint may come"


def test_a_newer_offer_replaces_the_waiting_one(quick):
    shown = []
    pump(0)
    q = popups.PopupQueue(lambda: True)
    q.offer("notice", lambda: shown.append("old"), lambda: False, popups.NOTICE)
    q.offer("notice", lambda: shown.append("new"), lambda: False, popups.NOTICE)  # the 30-minute recheck
    assert q.pending() == ["notice"]


# ---------------------------------------------------------------------------------------------- in the real window
@pytest.fixture
def window(data, monkeypatch):
    sys.path.insert(0, str(Path(__file__).parents[1] / "tools"))
    from seed_history import seed

    from dualsense_health.sim.driver import AppDriver
    from dualsense_health.ui import notice as notice_mod

    seed(data / "history.sqlite", CID, 30)
    monkeypatch.setattr(notice_mod, "FIRST_CHECK_MS", 100)
    made = []

    def make(size=(1280, 820)):
        d = AppDriver("healthy", size=size)
        made.append(d)
        return d

    yield make
    for d in made:
        d.close()


def test_the_first_health_note_cannot_show_before_the_intro_is_over_and_a_calm_moment_has_passed(window, quick):
    d = window()
    w = d.window
    w._intro_due, w._intro_over = True, False  # the opening titles are playing
    bar = w.notice
    w.notices.found.emit(CID, NEWS)  # the analysis is done long before the titles are
    d.pump(1.5)
    assert not bar.isVisible(), "the note must not open over the intro"
    w._intro_over = True  # the titles are gone
    d.pump(0.3)
    assert not bar.isVisible(), "nor straight after it"
    d.pump(1.2)
    assert bar.isVisible() and bar.text == NEWS[0].title


def test_the_real_start_up_check_waits_for_the_calm_moment_too(window, quick):
    """FIRST_CHECK_MS (patched to 0.1 s here) is only when the history is READ; the note shows after the calm."""
    start = time.monotonic()
    d = window()
    bar = d.window.notice
    first = None
    end = start + 30  # the bloom (~2 s), the calm moment and the analysis, on a machine that may be loaded
    while time.monotonic() < end:
        d.pump(0.05)
        if bar.isVisible():
            first = time.monotonic() - start
            break
    assert first is not None, "the seeded history has news: it must come"
    assert first >= popups.CALM_MS / 1000 - 0.1, first


def test_a_sheet_in_the_way_holds_the_note_back_until_it_is_closed_and_calm(window, quick):
    d = window()
    w = d.window
    w.show_about()
    d.pump(0.3)
    assert w.about_sheet.isVisible()
    w.notices.found.emit(CID, NEWS)
    d.pump(1.5)
    assert not w.notice.isVisible(), "never over a sheet"
    w.about_sheet.hide()
    d.pump(0.3)
    assert not w.notice.isVisible()
    d.pump(1.2)
    assert w.notice.isVisible()


def test_the_note_and_the_light_hint_come_one_at_a_time(window, quick, monkeypatch):
    from dualsense_health.ui import main_window
    monkeypatch.setattr(main_window, "NOTICE_HOLD_S", 1.0)  # the note counts as "up" for one second here
    d = window()
    w = d.window
    page = d.page("Overview")
    d.pump(0.3)
    hero = page.hero
    with_view_controls(d, hero)
    hero._hint_armed = True
    hero._show_light_hint()  # nobody asked for it: it is offered, not shown
    w.notices.found.emit(CID, NEWS)
    note_at = hint_at = None
    end = time.monotonic() + 6.0
    while time.monotonic() < end and hint_at is None:
        d.pump(0.03)
        if note_at is None and w.notice.isVisible():
            note_at = time.monotonic()
        if hero._hint.visible():
            hint_at = time.monotonic()
        if note_at is None:
            assert not hero._hint.visible(), "the health note goes first"
    assert note_at is not None and hint_at is not None
    assert hint_at - note_at >= 1.0 + popups.GAP_MS / 1000 - 0.1, "the hint waits for the note's time and a gap"


def with_view_controls(d, hero) -> None:
    """The corner controls only exist with the web view; build them the way the 3D view's arrival does."""
    from dualsense_health.ui.widgets.hero3d import ViewControls
    from tests.test_overview_hero import attach_fake

    attach_fake(hero).ready.emit({})
    d.pump(0.3)
    hero.controls = ViewControls(hero._stage())
    hero._chrome = True
    hero._sync_controls()
    d.window.activateWindow()
    d.pump(0.3)


# ---------------------------------------------------------------------------------------------- where they sit
def _global(widget) -> QRect:
    return QRect(widget.mapToGlobal(widget.rect().topLeft()), widget.size())


def _controls(w, hero) -> dict:
    from dualsense_health.ui.design import Pill

    page = w.pages[0]
    found = {
        "navigation pill": _global(w.nav),
        "theme button": _global(w.theme_btn),
        "brand and battery line": _global(w.brand_w),
        "colour swatches": _global(hero.swatches),
        "view controls (light buttons, camera menu)": _global(hero.controls),
        "status chips": _global(page.chips_w),
    }
    for k, pill in enumerate(p for p in page.findChildren(Pill) if p.isVisible()):
        found[f"bottom pill {k}"] = _global(pill)
    return found


@pytest.mark.parametrize("size", [(1280, 820), (900, 600)])
@pytest.mark.parametrize("lang", ["en", "de", "ar"])
def test_popups_on_the_overview_sit_clear_of_the_controls_and_each_other(window, lang, size):
    from dualsense_health import i18n

    i18n.set_language(lang)
    try:
        d = window(size)
        w = d.window
        page = d.page("Overview")
        d.pump(0.4)
        hero = page.hero
        with_view_controls(d, hero)
        assert hero.controls is not None and hero.controls.isVisible(), "the view controls are up"
        w.notice.show_notices(CID, NEWS)
        w.toast("Saved the report")
        hero._hint_armed = True
        assert hero._show_light_hint_now() is True
        d.pump(0.6)
        assert w.notice.isVisible() and hero._hint.visible() and w.toast_pill.isVisible()
        shown = {"health note": _global(w.notice), "light hint": hero._hint.win.geometry(),
                 "toast": _global(w.toast_pill)}
        window_rect = _global(w)
        for name, r in shown.items():
            assert window_rect.contains(r), (name, r, window_rect)  # inside the window, never past an edge
            assert r.left() - window_rect.left() >= 8 and window_rect.right() - r.right() >= 8, (name, r)
        controls = _controls(w, hero)
        for pname, pr in shown.items():
            for cname, cr in controls.items():
                if pname == "light hint" and cname.startswith("view controls"):
                    assert pr.bottom() < cr.top(), "the hint sits above its button, not on it"
                    continue
                assert not pr.intersects(cr), (lang, size, pname, pr, cname, cr)
        names = list(shown)
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                if {a, b} == {"light hint", "toast"}:
                    continue  # never up together (the queue); forced here for the other rules only
                assert not shown[a].intersects(shown[b]), (a, b)
    finally:
        i18n.set_language("en")


def test_the_note_stays_centred_and_in_its_row_after_a_resize(window, quick):
    d = window((1280, 820))
    w = d.window
    w.notice.show_notices(CID, NEWS)
    d.pump(0.4)
    for size in ((900, 600), (1500, 900), (1100, 700)):
        w.resize(*size)
        d.pump(0.5)
        r = _global(w.notice)
        stage = _global(w.stage)
        assert abs(r.center().x() - stage.center().x()) <= 2, (size, r, stage)
        slot = _global(w.notice_slot)
        assert r.top() >= slot.top() - 1 and r.bottom() <= slot.bottom() + 1, (size, r, slot)


@pytest.mark.parametrize("size", [(1280, 820), (900, 600)])
def test_the_note_and_the_toast_sit_clear_of_the_chrome_on_every_page(window, size):
    from dualsense_health.ui.main_window import PAGES

    d = window(size)
    w = d.window
    w.notice.show_notices(CID, NEWS)
    for name in PAGES:
        d.page(name)
        d.pump(0.25)
        w.toast("Saved the report")
        d.pump(0.25)
        win = _global(w)
        note, toast = _global(w.notice), _global(w.toast_pill)
        for what, r in (("note", note), ("toast", toast)):
            assert win.contains(r), (name, what, r)
            assert r.left() - win.left() >= 8 and win.right() - r.right() >= 8, (name, what, r)
        for cname in ("nav", "theme_btn", "brand_w"):
            assert not note.intersects(_global(getattr(w, cname))), (name, "note", cname)
        assert not toast.intersects(note), name
        if w.actions.isVisible():
            for pill in w.actions.currentWidget().findChildren(type(w.pages[0].checkup_btn)):
                if pill.isVisible():
                    assert not toast.intersects(_global(pill)), (name, "toast on a bottom pill")
