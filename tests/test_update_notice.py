"""The optional update notice (update_notice.py, issue #5, v0.1.4): "Tell me when a new version is out".

OFF by default (then no request is ever made); on: at most one request a day; ONE discreet line for a newer version,
once per version, through the pop-up queue; offline and every other answer are silent. Every request here is faked or
goes to a localhost server: nothing leaves the machine."""

from __future__ import annotations

import http.server
import json
import threading
import time

import pytest
from PySide6.QtWidgets import QApplication

from dualsense_health import __version__, update_check, update_notice
from dualsense_health.monitor import settings
from dualsense_health.update_notice import DAY_S, UpdateNotice

NOW = 1_800_000_000.0


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("DSH_UPDATE_URL", raising=False)
    update_check.reset_for_tests()
    yield QApplication.instance() or QApplication([])
    update_check.reset_for_tests()


@pytest.fixture
def requests(monkeypatch):
    """Every request the app would make (UpdateCheck.check), with the answer it gets."""
    class Seen(list):
        by: list = []  # which checker made each request

        def mine(self, notice) -> int:
            """The requests made by one UpdateNotice (a window from an earlier test may still have a timer)."""
            return sum(1 for c in self.by if c is notice._checker)

    seen = Seen()
    seen.by = []
    answer = {"body": json.dumps({"tag_name": "v9.9.9"}).encode()}

    def fake(self):
        seen.append(update_check.url())
        seen.by.append(self)
        self.finish(answer["body"])

    monkeypatch.setattr(update_check.UpdateCheck, "check", fake)
    return seen, answer


def test_off_by_default_and_no_request_is_ever_made(app, requests):
    seen, _answer = requests
    assert settings.DEFAULTS["update_notice"] is False and not update_notice.wanted()
    n = UpdateNotice()
    found = []
    n.found.connect(found.append)
    for i in range(5):
        assert n.check_if_due(NOW + i * 10 * DAY_S) is False
    assert seen == [] and found == [] and n._checker is None
    assert settings.load()["update_notice_last"] == 0.0  # not even a note that it looked


def test_on_means_at_most_one_request_a_day(app, requests):
    seen, _answer = requests
    settings.save("update_notice", True)
    n = UpdateNotice()
    assert n.check_if_due(NOW) is True and len(seen) == 1
    for dt in (0, 60, 3600, DAY_S - 1):  # restarts, the hourly timer, "an hour later": all the same day
        assert n.check_if_due(NOW + dt) is False
    assert len(seen) == 1
    assert n.check_if_due(NOW + DAY_S) is True and len(seen) == 2  # a day later: one more
    assert n.check_if_due(NOW + DAY_S + 5) is False and len(seen) == 2


def test_a_second_run_of_the_app_the_same_day_asks_nothing(app, requests):
    seen, _answer = requests
    settings.save("update_notice", True)
    UpdateNotice().check_if_due(NOW)
    UpdateNotice().check_if_due(NOW + 120)  # a fresh object, as after a restart: the time is on disk
    assert len(seen) == 1


def test_the_time_is_written_before_the_request_so_a_failed_day_is_not_retried(app, monkeypatch):
    settings.save("update_notice", True)
    calls = []
    monkeypatch.setattr(update_check.UpdateCheck, "check",
                        lambda self: (calls.append(1), self._set(update_check.FAILED)))
    n = UpdateNotice()
    assert n.check_if_due(NOW) and not n.check_if_due(NOW + 3600)
    assert len(calls) == 1 and settings.load()["update_notice_last"] == NOW


def test_a_clock_set_back_does_not_block_it_for_days(app, requests):
    settings.save("update_notice", True)
    settings.save("update_notice_last", NOW + 30 * DAY_S)
    assert update_notice.due(settings.load(), NOW)


def test_a_newer_version_is_announced_once_and_only_once_per_version(app, requests):
    seen, answer = requests
    settings.save("update_notice", True)
    n = UpdateNotice()
    found = []
    n.found.connect(found.append)
    n.check_if_due(NOW)
    assert found == ["9.9.9"]
    update_notice.mark_shown("9.9.9")  # the window does this when it puts the line up
    n.check_if_due(NOW + DAY_S)  # next day, same newer version
    assert found == ["9.9.9"] and len(seen) == 2
    answer["body"] = json.dumps({"tag_name": "v9.9.10"}).encode()  # a still newer one is news again
    n.check_if_due(NOW + 2 * DAY_S)
    assert found == ["9.9.9", "9.9.10"]


@pytest.mark.parametrize("body", [json.dumps({"tag_name": f"v{__version__}"}).encode(),
                                  json.dumps({"tag_name": "v0.0.1"}).encode(),
                                  json.dumps({"tag_name": "hd-textures-v1"}).encode(), b"not json", b"",
                                  json.dumps({"nothing": 1}).encode()])
def test_up_to_date_and_odd_answers_say_nothing(app, requests, body):
    _seen, answer = requests
    answer["body"] = body
    settings.save("update_notice", True)
    n = UpdateNotice()
    found = []
    n.found.connect(found.append)
    n.check_if_due(NOW)
    assert found == []


def test_switched_off_while_the_answer_is_on_its_way_says_nothing(app, monkeypatch):
    settings.save("update_notice", True)
    held = []
    monkeypatch.setattr(update_check.UpdateCheck, "check", lambda self: held.append(self))
    n = UpdateNotice()
    found = []
    n.found.connect(found.append)
    n.check_if_due(NOW)
    settings.save("update_notice", False)
    held[0].finish(json.dumps({"tag_name": "v9.9.9"}).encode())
    assert found == []


def test_offline_is_silent_through_the_real_network_layer(app):
    """No server there at all: a refused connection is not a notice, not an error, not a toast."""
    settings.save("update_notice", True)

    class Quiet(http.server.BaseHTTPRequestHandler):
        pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), Quiet)
    port = srv.server_address[1]
    srv.server_close()  # nothing listens on that port now
    import os

    os.environ["DSH_UPDATE_URL"] = f"http://127.0.0.1:{port}/x"
    try:
        n = UpdateNotice()
        found = []
        n.found.connect(found.append)
        assert n.check_if_due(NOW)
        end = time.monotonic() + 8
        while n._checker.state() == update_check.CHECKING and time.monotonic() < end:
            app.processEvents()
            time.sleep(0.005)
        assert n._checker.state() == update_check.FAILED and found == []
    finally:
        del os.environ["DSH_UPDATE_URL"]


def test_a_real_reply_through_the_network_layer_announces_the_version(app):
    settings.save("update_notice", True)
    hits = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            hits.append((self.path, dict(self.headers)))
            body = json.dumps({"tag_name": "v9.9.9"}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    import os

    os.environ["DSH_UPDATE_URL"] = f"http://127.0.0.1:{srv.server_address[1]}/latest"
    try:
        n = UpdateNotice()
        found = []
        n.found.connect(found.append)
        n.check_if_due(NOW)
        end = time.monotonic() + 8
        while not found and time.monotonic() < end:
            app.processEvents()
            time.sleep(0.005)
        assert found == ["9.9.9"] and len(hits) == 1
        assert hits[0][1].get("User-Agent") == "DualHealth"  # a generic client name, nothing about the person
        assert not any(k.lower() in ("cookie", "authorization") for k in hits[0][1])
    finally:
        del os.environ["DSH_UPDATE_URL"]
        srv.shutdown()


def test_the_notice_never_downloads_or_installs(app):
    import re
    from pathlib import Path

    text = (Path(update_notice.__file__)).read_text(encoding="utf-8")
    assert not re.search(r"^\s*(import|from)\s+(subprocess|urllib|requests|shutil|zipfile)\b", text, re.M)
    assert "open_download" not in text  # only the window's Download action opens the release page


# ------------------------------------------------------------------------------------------ in the window
@pytest.fixture
def window(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DSH_REDUCED_MOTION", "1")
    update_check.reset_for_tests()
    from dualsense_health.sim.driver import AppDriver
    from dualsense_health.ui import popups

    monkeypatch.setattr(popups, "CALM_MS", 50)
    monkeypatch.setattr(popups, "GAP_MS", 50)
    monkeypatch.setattr(popups, "PUMP_MS", 30)
    d = AppDriver("healthy", size=(1280, 820))
    d.window._arrived = True
    yield d
    d.close()
    update_check.reset_for_tests()


def test_building_the_window_asks_nothing_and_the_switch_is_off(window, monkeypatch):
    w = window.window
    assert w.about_sheet.notice_switch.on is False
    w.show_about()
    window.pump(0.3)
    assert w.about_sheet.notice_switch.on is False and w.about_sheet.notice_label.text() == \
        "Tell me when a new version is out"
    assert settings.load()["update_notice"] is False and w.update_notice._checker is None


def test_the_switch_saves_and_a_newer_version_shows_one_discreet_line_with_download(window, requests, monkeypatch):
    seen, _answer = requests
    w = window.window
    opened = []
    monkeypatch.setattr(update_check, "open_download", lambda: opened.append(1))
    w.show_about()
    window.pump(0.3)
    w.about_sheet.notice_switch.set_on(True, emit=True)  # the person switches it on
    assert settings.load()["update_notice"] is True
    w.about_sheet.close_sheet()
    window.pump(0.4)
    end = time.monotonic() + 6
    while not w.notice.isVisible() and time.monotonic() < end:  # 1.5 s after the switch, then the queue's calm moment
        window.pump(0.1)
    assert w.notice.isVisible() and w.notice.kind == "update"
    assert w.notice.text == "Version 9.9.9 is out." and seen.mine(w.update_notice) == 1
    assert settings.load()["update_notice_seen"] == "9.9.9"
    w.notice.activate()  # Download
    assert opened == [1] and not w.notice.shown
    window.pump(0.4)
    assert not w.notice.isVisible()
    # the same version never comes back, even a day later
    w.update_notice.check_if_due(time.time() + 2 * DAY_S)
    window.pump(0.6)
    assert not w.notice.isVisible() and seen.mine(w.update_notice) == 2


def test_a_health_note_on_show_is_never_covered_by_the_update_line(window, requests):
    w = window.window
    from dualsense_health.health.notices import Notice

    w.notice.show_notices("AA", [Notice("right", "watch", "Right stick drift is getting worse")])
    window.pump(0.4)  # it has faded in
    assert w.notice.kind == "health" and w.notice.isVisible()
    assert w.notice.show_update("9.9.9") is False and w.notice.text.startswith("Right stick")
    w.notice.dismiss(acknowledge=False)
    window.pump(0.4)
    assert w.notice.show_update("9.9.9") is True and w.notice.kind == "update"
    # and the health check finding nothing does not take the update line away
    w.notice.show_notices("AA", [])
    assert w.notice.isVisible() and w.notice.kind == "update"


def test_the_update_line_has_a_download_zone_that_fits_its_word(window):
    w = window.window
    w.notice.show_update("1.2.3")
    view, close = w.notice._zones_ltr()
    assert view.width() >= 56 and view.right() <= close.left() + 1 and view.left() > 30
    assert w.notice.accessibleName().startswith("New version")
