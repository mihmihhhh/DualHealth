"""The Mac screens of the Windows hand-over §4 (§84): the welcome notice, Settings ▸ About, Settings ▸ Your data ▸
Delete everything and Open logs. The logic (about.py, storage/wipe.py, applog.py) has its own tests; these check that
the screens show it, say it, and call it. Every window runs on a scratch data folder, never the real one."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QTimer, QUrl  # noqa: E402
from PySide6.QtGui import QDesktopServices  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox  # noqa: E402

from dualsense_health import about, applog  # noqa: E402
from dualsense_health.storage import wipe  # noqa: E402
from dualsense_health.ui.pages import settings_page  # noqa: E402


@pytest.fixture
def drive(monkeypatch, tmp_path):
    """A simulated window on its own empty data folder; `welcome=True` lets the notice appear (the simulator skips
    it unless asked, like the registration)."""
    opened = []

    def make(welcome: bool = False, **env):
        monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
        monkeypatch.setenv("DSH_REDUCED_MOTION", "1")
        if welcome:
            monkeypatch.setenv("DSH_WELCOME", "1")
        for k, v in env.items():
            monkeypatch.setenv(k, v)
        from dualsense_health.sim.driver import AppDriver

        d = AppDriver("healthy", size=(1280, 820))
        opened.append(d)
        return d

    yield make
    for d in opened:
        d.close()


def wait(d, cond, seconds: float = 8.0) -> bool:
    import time

    end = time.monotonic() + seconds
    while time.monotonic() < end:
        d.pump(0.1)
        if cond():
            return True
    return cond()


def texts(widget) -> list[str]:
    return [lab.text() for lab in widget.findChildren(QLabel)]


# ------------------------------------------------------------------------------------------------ welcome
def test_welcome_shows_with_the_exact_words_then_never_again(drive, tmp_path):
    assert about.welcome_due()
    d = drive(welcome=True)
    w = d.window
    assert wait(d, w.welcome.isVisible)
    shown = texts(w.welcome)
    for words in (about.WELCOME_TITLE, about.WELCOME_LEAD, about.WELCOME_FOOT,
                  *(p.title for p in about.WELCOME_POINTS), *(p.text for p in about.WELCOME_POINTS)):
        assert words in shown, words  # verbatim: the tests of about.py check these are true
    assert w.welcome.button.text() == about.WELCOME_BUTTON and w.welcome.button.hasFocus()
    assert not w.nav.isEnabled() and not w.actions.isVisible()  # the app behind waits, like under the registration
    w.welcome.button.click()
    assert wait(d, lambda: not w.welcome.isVisible())
    assert not about.welcome_due()
    d.close()
    d2 = drive(welcome=True)  # the next launch
    d2.pump(3.0)
    assert not d2.window.welcome.isVisible() and not d2.window._welcome_pending


def test_closing_the_welcome_without_got_it_keeps_it_due(drive):
    d = drive(welcome=True)
    assert wait(d, d.window.welcome.isVisible)
    d.window.on_back()  # ○ / Esc: out of the way, but not acknowledged
    assert wait(d, lambda: not d.window.welcome.isVisible())
    assert about.welcome_due()


def test_the_welcome_comes_before_the_registration(drive):
    d = drive(welcome=True, DSH_REGISTER="1")
    w = d.window
    assert wait(d, w.welcome.isVisible)
    d.pump(1.5)
    assert not w.register.isVisible(), "the controller is registered after the notice, not over it"
    w.welcome.got_it()
    assert wait(d, lambda: w.register.isVisible())
    assert not w.welcome.isVisible()


def test_no_welcome_in_the_simulator_unless_asked(drive):
    d = drive()
    d.pump(3.0)
    assert not d.window.welcome.isVisible()


# ------------------------------------------------------------------------------------------------ About
def test_about_rows_and_links(drive, monkeypatch):
    d = drive()
    page = d.page("Settings")
    assert page.about_btn.text() == "About" and page.actions is not None
    page.about_btn.click()
    sheet = d.window.about_sheet
    assert wait(d, sheet.isVisible)
    assert list(sheet.rows) == [k for k, _ in about.facts()]  # Version, System, Data folder, Logs, Licence, Trademarks
    for k, v in about.facts():
        row = sheet.rows[k]
        assert (row.full_text() if hasattr(row, "full_text") else row.text()) == v
    assert [sheet.welcome_btn.text(), sheet.licences_btn.text(), sheet.copy_btn.text()] == [
        "Read the welcome again", "Open licences", "Copy for a bug report"]

    sheet.copy_btn.click()  # the version and the system, nothing personal; a quiet confirmation
    assert QApplication.clipboard().text() == about.support_text()
    assert "Copied" in sheet.note.text()

    urls = []
    monkeypatch.setattr(QDesktopServices, "openUrl", staticmethod(lambda u: urls.append(u) or True))
    sheet.licences_btn.click()
    assert urls == [QUrl.fromLocalFile(str(about.licences_dir()))]

    monkeypatch.setattr(about, "licences_dir", lambda: None)  # not found: it says so, opens nothing
    sheet.licences_btn.click()
    assert len(urls) == 1 and "licence" in sheet.note.text().lower()


def test_read_the_welcome_again_reopens_the_notice(drive):
    d = drive()
    d.page("Settings")
    w = d.window
    w.show_about()
    assert wait(d, w.about_sheet.isVisible)
    w.about_sheet.welcome_btn.click()
    assert wait(d, w.welcome.isVisible)
    assert not w.about_sheet.isVisible()
    w.welcome.got_it()
    assert wait(d, lambda: not w.welcome.isVisible())
    assert w.actions.isVisible() and w.nav.isEnabled()  # the page is back


def test_about_closes_with_done_and_back(drive):
    d = drive()
    w = d.window
    w.show_about()
    assert wait(d, w.about_sheet.isVisible)
    w.on_back()
    assert wait(d, lambda: not w.about_sheet.isVisible())
    assert w.nav.isEnabled()


# ------------------------------------------------------------------------------------------------ Your data
def test_open_logs_opens_the_log_folder(drive, monkeypatch):
    d = drive()
    page = d.page("Settings")
    urls = []
    monkeypatch.setattr(QDesktopServices, "openUrl", staticmethod(lambda u: urls.append(u) or True))
    page.open_logs_btn.click()
    assert urls == [QUrl.fromLocalFile(str(applog.log_dir()))]


def test_delete_everything_asks_with_keep_as_the_default(drive, monkeypatch):
    d = drive()
    page = d.page("Settings")
    called = []
    monkeypatch.setattr(wipe, "everything", lambda store=None: called.append(store) or wipe.WipeResult())
    seen = {}

    def inspect():
        box = QApplication.activeModalWidget()
        assert isinstance(box, QMessageBox)
        seen["default"] = box.defaultButton().text()
        seen["escape"] = box.escapeButton().text()
        seen["text"] = box.text() + " " + box.informativeText()
        box.reject()  # Esc

    QTimer.singleShot(400, inspect)
    page.delete_everything_btn.click()
    assert seen["default"] == "Keep" and seen["escape"] == "Keep"
    for part in ("history", "names", "calibrations", "Restore", "settings", "logs", "backups",
                 "stay on the controller"):
        assert part in seen["text"], part
    assert called == [], "asking is not deleting"


def test_delete_everything_calls_the_wipe_only_when_confirmed(drive, monkeypatch):
    d = drive()
    page = d.page("Settings")
    calls, asked = [], []
    monkeypatch.setattr(wipe, "everything", lambda store=None: calls.append(store) or wipe.WipeResult())
    monkeypatch.setattr(settings_page, "ask", lambda *a: asked.append(a) or False)
    page.delete_everything_btn.click()
    assert calls == [] and asked[0][3:] == ("Delete everything", "Keep")
    monkeypatch.setattr(settings_page, "ask", lambda *a: True)
    page.delete_everything_btn.click()
    assert calls == [d.hub._store]  # the app's own open history is handed over
    assert "Everything deleted" in page.status.text()


def test_delete_everything_for_real_on_a_scratch_folder(drive, monkeypatch, tmp_path):
    from dualsense_health.monitor import control, settings
    from dualsense_health.storage.paths import data_dir

    d = drive()
    assert str(data_dir()).startswith(str(tmp_path)), "never the real data folder"
    monkeypatch.setattr(control, "stop", lambda **_k: None)  # no real tracker or login entry here
    page = d.page("Settings")
    page.sounds.set_on(False, emit=True)
    (data_dir() / "controllers.json").write_text("{}", encoding="utf-8")
    assert not settings.load()["sounds"]
    monkeypatch.setattr(settings_page, "ask", lambda *a: True)
    page.delete_everything_btn.click()
    assert "controllers.json" not in wipe.leftover()
    assert about.welcome_due() and settings.load()["sounds"]  # first-launch state again
    assert page.sounds.on and not page.track.on  # the switches show it
