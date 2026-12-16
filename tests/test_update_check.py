"""The "Check for updates" button (update_check.py, ui/update_button.py): only when pressed, never at startup, one fixed
HTTPS address, nothing about the person sent, and a calm answer in every case. Every request here is local (a
localhost server through DSH_UPDATE_URL) or faked: nothing leaves the machine."""

from __future__ import annotations

import http.server
import json
import re
import threading
import time
from pathlib import Path

import pytest
from PySide6.QtNetwork import QNetworkRequest
from PySide6.QtWidgets import QApplication

from dualsense_health import __version__, update_check
from dualsense_health.update_check import FAILED, IDLE, LATEST, NEWER, UpdateCheck

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "dualsense_health"


@pytest.fixture
def check(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("DSH_UPDATE_URL", raising=False)
    update_check.reset_for_tests()
    inst = UpdateCheck.instance()
    inst.app = app
    yield inst
    update_check.reset_for_tests()


def wait(app, cond, seconds=8.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end and not cond():
        app.processEvents()
        time.sleep(0.005)
    return cond()


def reply(tag) -> bytes:
    return json.dumps({"tag_name": tag, "name": "x"}).encode()


class Server:
    """A local stand-in for api.github.com: one canned answer; keeps what it was asked."""

    def __init__(self, status=200, body=b"", delay=0.0):
        self.status, self.body, self.delay, self.seen = status, body, delay, []
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                outer.seen.append((self.path, dict(self.headers)))
                time.sleep(outer.delay)
                self.send_response(outer.status)
                self.send_header("Content-Length", str(len(outer.body)))
                self.end_headers()
                try:
                    self.wfile.write(outer.body)
                except OSError:
                    pass

            def log_message(self, *a):
                pass

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}/latest"

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


@pytest.fixture
def server():
    made = []

    def make(**kw):
        s = Server(**kw)
        made.append(s)
        return s

    yield make
    for s in made:
        s.close()


# ------------------------------------------------------------------------------------------ the comparison
@pytest.mark.parametrize("text,want", [("v0.1.3", (0, 1, 3)), ("0.1.3", (0, 1, 3)), ("V1.0", (1, 0)),
                                       (" v2.10.4 ", (2, 10, 4)), ("hd-textures-v1", None), ("v0.2.0-rc1", None),
                                       ("", None), (None, None), ("v1.", None), ("latest", None),
                                       ("v1.2.3.4.5", None)])
def test_parse_version(text, want):
    assert update_check.parse_version(text) == want


def test_versions_compare_as_numbers_not_text():
    p = update_check.parse_version
    assert update_check.is_newer(p("v0.10.0"), p("0.9.0"))  # "0.10" is later than "0.9", as text it isn't
    assert update_check.is_newer(p("0.1.10"), p("0.1.9"))
    assert update_check.is_newer(p("1.0.0"), p("0.99.99"))
    assert not update_check.is_newer(p("0.1.3"), p("0.1.3"))
    assert not update_check.is_newer(p("0.1.2"), p("0.1.3"))
    assert not update_check.is_newer(p("1.0"), p("1.0.0")) and not update_check.is_newer(p("1.0.0"), p("1.0"))
    assert update_check.is_newer(p("1.0.1"), p("1.0"))


# ------------------------------------------------------------------------------------------ the three answers
def test_nothing_has_been_checked_until_asked(check):
    assert check.state() == IDLE and check.message() == "" and check._nam is None and check._reply is None


def test_the_latest_version_says_so(check):
    check.finish(reply(f"v{__version__}"))
    assert check.state() == LATEST
    assert check.message() == f"You have the latest version ({__version__})."
    check.finish(reply("v0.0.1"))  # an older release is not "out": still the latest for this person
    assert check.state() == LATEST


def test_a_newer_version_is_named(check):
    check.finish(reply("v9.8.7"))
    assert check.state() == NEWER and check.version == "9.8.7"
    assert check.message() == "Version 9.8.7 is out."


@pytest.mark.parametrize("data", [b"", b"not json", b"[]", b"{}", reply("hd-textures-v1"), reply(None), reply(7),
                                  b"\xff\xfe"])
def test_anything_unexpected_is_a_calm_could_not_check(check, data):
    check.finish(data)
    assert check.state() == FAILED and check.message() == "Couldn't check. Try again later."


# ------------------------------------------------------------------------------------------ the real request
def test_a_real_reply_through_the_network_layer(check, server, monkeypatch):
    s = server(body=reply("v9.9.9"))
    monkeypatch.setenv("DSH_UPDATE_URL", s.url)
    seen = []
    check.changed.connect(lambda: seen.append(check.state()))
    check.check()
    assert check.state() == update_check.CHECKING and check.message() == "Checking…"
    assert wait(check.app, lambda: check.state() != update_check.CHECKING)
    assert check.state() == NEWER and check.version == "9.9.9" and seen == ["checking", "newer"]
    assert len(s.seen) == 1  # exactly one request
    path, headers = s.seen[0]
    assert path == "/latest" and headers.get("User-Agent") == "DualHealth"  # a generic client name
    assert not {"Cookie", "Authorization", "Referer"} & set(headers)  # nothing that identifies the person
    s.body = reply(f"v{__version__}")  # the same version: the latest
    check.check()
    assert wait(check.app, lambda: check.state() == LATEST)


@pytest.mark.parametrize("status", [404, 403, 500])
def test_an_http_error_is_a_calm_could_not_check(check, server, monkeypatch, status):
    monkeypatch.setenv("DSH_UPDATE_URL", server(status=status, body=b'{"message":"x"}').url)
    check.check()
    assert wait(check.app, lambda: check.state() == FAILED)
    assert check.message() == "Couldn't check. Try again later."


def test_offline_is_a_calm_could_not_check(check, monkeypatch):
    import socket

    with socket.socket() as sock:  # a port nobody listens on
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    monkeypatch.setenv("DSH_UPDATE_URL", f"http://127.0.0.1:{port}/latest")
    check.check()
    assert wait(check.app, lambda: check.state() == FAILED)
    assert check.message() == "Couldn't check. Try again later."


def test_a_stalled_server_times_out(check, server, monkeypatch):
    monkeypatch.setattr(update_check, "TIMEOUT_MS", 300)
    monkeypatch.setenv("DSH_UPDATE_URL", server(body=reply("v9.9.9"), delay=3.0).url)
    t0 = time.monotonic()
    check.check()
    assert wait(check.app, lambda: check.state() == FAILED, seconds=4.0)
    assert time.monotonic() - t0 < 3.0


def test_the_shipped_timeout_is_short():
    assert 1_000 <= update_check.TIMEOUT_MS <= 10_000


def test_a_second_press_while_one_is_out_does_nothing(check, server, monkeypatch):
    s = server(body=reply("v9.9.9"), delay=0.4)
    monkeypatch.setenv("DSH_UPDATE_URL", s.url)
    check.check()
    check.check()
    assert wait(check.app, lambda: check.state() == NEWER)
    time.sleep(0.2)
    assert len(s.seen) == 1


# ------------------------------------------------------------------------------------------ one fixed HTTPS address
def test_the_address_is_https_and_fixed(check):
    assert update_check.CHECK_URL == "https://api.github.com/repos/mihmihhhh/DualHealth/releases/latest"
    assert update_check.DOWNLOAD_URL == "https://github.com/mihmihhhh/DualHealth/releases/latest"
    assert update_check.url() == update_check.CHECK_URL  # no override set: the fixed address, nothing else


def test_the_real_request_goes_to_the_fixed_address_with_a_generic_name(check, monkeypatch):
    """The request the app would send, caught before it leaves."""
    sent = []

    class FakeNam:
        def __init__(self, *_a):
            pass

        def get(self, req):
            sent.append(req)
            raise RuntimeError("stop: nothing is sent in a test")

    monkeypatch.setattr(update_check, "QNetworkAccessManager", FakeNam)
    with pytest.raises(RuntimeError):
        check.check()
    (req,) = sent
    assert req.url().toString() == update_check.CHECK_URL and req.url().scheme() == "https"
    assert req.header(QNetworkRequest.KnownHeaders.UserAgentHeader) == "DualHealth"
    assert req.transferTimeout() == update_check.TIMEOUT_MS
    assert {bytes(h).lower() for h in req.rawHeaderList()} <= {b"user-agent", b"accept"}  # no cookie, no id


def test_download_opens_the_release_page_and_downloads_nothing(check, monkeypatch):
    from PySide6.QtGui import QDesktopServices

    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda u: opened.append(u.toString()) or True)
    update_check.open_download()
    assert opened == [update_check.DOWNLOAD_URL]


# ------------------------------------------------------------------------------------------ never on its own
def test_nothing_is_checked_at_startup(tmp_path, monkeypatch):
    """Building the whole window (Settings and About included) sends nothing and starts no network object."""
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DSH_REDUCED_MOTION", "1")
    update_check.reset_for_tests()
    sent = []
    monkeypatch.setattr(update_check.QNetworkAccessManager, "get", lambda self, req: sent.append(req))
    from dualsense_health.sim.driver import AppDriver

    d = AppDriver("healthy", size=(1280, 820))
    try:
        d.page("Settings")
        d.pump(0.5)
        d.window.show_about()
        d.pump(0.5)
        inst = UpdateCheck.instance()
        assert inst.state() == IDLE and inst._nam is None and not sent
    finally:
        d.close()
        update_check.reset_for_tests()


def test_only_the_button_and_the_optional_notice_ask():
    """check() is called from two places: the button's handler, and update_notice.py, which does nothing unless the
    person switched on "Tell me when a new version is out" (tests/test_update_notice.py): no other timer, startup
    hook or background poll."""
    callers = []
    for p in SRC.rglob("*.py"):
        text = p.read_text(encoding="utf-8")
        if re.search(r"\.check\(\)", text) and "update_check" in text:
            callers.append(p.relative_to(SRC).as_posix())
    assert sorted(callers) == ["ui/update_button.py", "update_notice.py"]
    assert "QTimer" not in (SRC / "update_check.py").read_text(encoding="utf-8")


# ------------------------------------------------------------------------------------------ the buttons
def test_the_pill_walks_through_the_states(check, monkeypatch):
    from PySide6.QtGui import QDesktopServices

    from dualsense_health.ui.update_button import UpdateButton

    btn = UpdateButton()
    assert btn.text() == "Check for updates" and btn.isEnabled()
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda u: opened.append(u.toString()) or True)
    sent = []
    monkeypatch.setattr(UpdateCheck, "check", lambda self: sent.append(1))
    btn.click()
    assert sent == [1] and not opened  # the press asks; it opens nothing
    check._set(update_check.CHECKING)
    assert btn.text() == "Checking…" and not btn.isEnabled()
    check.finish(reply(f"v{__version__}"))
    assert btn.text() == "Check for updates" and btn.isEnabled()
    check.finish(reply("v9.9.9"))
    assert btn.text() == "Download" and btn.isEnabled()
    btn.click()
    assert opened == [update_check.DOWNLOAD_URL] and sent == [1]  # Download opens the page, no second check
    check.finish(b"nope")
    assert btn.text() == "Check for updates"


def test_settings_and_about_show_the_answer(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DSH_REDUCED_MOTION", "1")
    update_check.reset_for_tests()
    from dualsense_health.sim.driver import AppDriver

    d = AppDriver("healthy", size=(1280, 820))
    try:
        page = d.page("Settings")
        w = d.window
        toasts = []
        monkeypatch.setattr(w, "toast", lambda text, seconds=4.0: toasts.append(text))
        inst = UpdateCheck.instance()
        assert page.update_btn.text() == "Check for updates"
        assert page.update_btn.parentWidget() is page.actions  # next to Guide and About
        inst.finish(reply("v9.9.9"))
        assert toasts == ["Version 9.9.9 is out."] and page.update_btn.text() == "Download"
        inst.finish(reply(f"v{__version__}"))
        inst.finish(b"x")
        assert toasts[1:] == [f"You have the latest version ({__version__}).", "Couldn't check. Try again later."]
        w.show_about()
        d.pump(0.3)
        sheet = w.about_sheet
        assert sheet.update_status.text() == "Couldn't check. Try again later."
        inst.finish(reply("v9.9.9"))
        assert sheet.update_status.text() == "Version 9.9.9 is out." and sheet.update_btn.text() == "Download"
    finally:
        d.close()
        update_check.reset_for_tests()
