"""High-detail textures: the optional 4K model (ui/view3d/hdmodel.py, Settings > This app).

Off by default; a good download is checked (SHA-256) and switches the model; anything else (a bad checksum, offline, a
stall, no file published, a full disk, an insecure address) leaves the bundled 2K model in use; switching off removes
the file. Every download here is local (file:// or a localhost socket through DSH_HD_URL): nothing leaves the machine.
"""

from __future__ import annotations

import hashlib
import socket
import threading
import time

import pytest
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from dualsense_health.monitor import settings
from dualsense_health.ui.view3d import hdmodel, widget

FAKE = b"glTF-fake-high-detail-model" * 4096  # ~110 KB: stands in for the 17 MB file


@pytest.fixture
def hd(tmp_path, monkeypatch):
    """A fresh singleton on a scratch data folder, pointed at a local fake file through the dev override."""
    app = QApplication.instance() or QApplication([])
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path / "data"))
    src = tmp_path / "remote.glb"
    src.write_bytes(FAKE)
    monkeypatch.setenv("DSH_HD_URL", src.as_uri())
    monkeypatch.setenv("DSH_HD_SHA256", hashlib.sha256(FAKE).hexdigest())
    hdmodel.reset_for_tests()
    inst = hdmodel.HdTextures.instance()
    inst.app = app
    inst.seen = []
    inst.changed.connect(lambda: inst.seen.append("changed"))
    yield inst
    hdmodel.reset_for_tests()


def wait(app, cond, seconds=8.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end and not cond():
        app.processEvents()
        time.sleep(0.005)
    return cond()


def settled(inst):
    return lambda: inst.state() != "downloading"


# ------------------------------------------------------------------------------------------ off by default
def test_off_by_default_and_the_bundled_model_is_served(hd):
    assert settings.DEFAULTS["hd_textures"] is False
    assert settings.load()["hd_textures"] is False
    assert hd.state() == "off" and hd.message() == "" and not hdmodel.hd_wanted()
    assert widget.resolve("/model/dualsense.glb") == widget.MODEL_PATH
    assert not hdmodel.hd_path().exists()


def test_nothing_is_fetched_until_the_user_switches_it_on(hd):
    """Building the object, reading its state and refreshing never open a connection."""
    hd.refresh()
    assert hd._reply is None and hd.state() == "off" and not hdmodel.hd_dir().exists()


# ------------------------------------------------------------------------------------------ a good download
def test_a_good_download_is_verified_and_switches_the_model(hd):
    hd.enable()
    assert hd.state() == "downloading"
    assert wait(hd.app, settled(hd))
    assert hd.state() == "on", hd.error_key()
    assert hdmodel.hd_path().read_bytes() == FAKE
    assert not list(hdmodel.hd_dir().glob("*.part"))
    assert settings.load()["hd_textures"] is True
    assert hd.seen == ["changed"]
    assert widget.resolve("/model/dualsense.glb") == hdmodel.hd_path()  # the viewer serves the HD file now
    assert "250 MB" in hd.message()


def test_progress_is_reported_in_the_status_line(hd):
    got = []
    hd.progress.connect(lambda a, b: got.append((a, b)))
    hd.enable()
    assert hd.message().startswith("Downloading")
    assert wait(hd.app, settled(hd))
    assert got and got[-1][0] == len(FAKE)


def test_switching_on_when_the_file_is_already_there_needs_no_download(hd):
    hd.enable()
    assert wait(hd.app, settled(hd))
    hd.seen.clear()
    settings.save("hd_textures", False)  # e.g. the setting was cleared but the file stayed
    hd._state = "off"
    hd.enable()
    assert hd.state() == "on" and hd._reply is None and hd.seen == ["changed"]


# ------------------------------------------------------------------------------------------ refused downloads
def test_a_bad_checksum_is_rejected_and_leaves_2k(hd, monkeypatch):
    monkeypatch.setenv("DSH_HD_SHA256", "0" * 64)
    hd.enable()
    assert wait(hd.app, settled(hd))
    assert hd.state() == "error" and hd.error_key() == "badcheck"
    assert "didn't pass its check" in hd.message()
    assert not hdmodel.hd_path().exists() and not list(hdmodel.hd_dir().glob("*.part"))
    assert settings.load()["hd_textures"] is False
    assert hd.seen == [] and widget.resolve("/model/dualsense.glb") == widget.MODEL_PATH


def test_a_release_that_is_not_published_says_so(hd, tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_HD_URL", (tmp_path / "nothing-here.glb").as_uri())
    hd.enable()
    assert wait(hd.app, settled(hd))
    assert hd.error_key() == "missing" and "aren't published yet" in hd.message()
    assert settings.load()["hd_textures"] is False and not hdmodel.hd_path().exists()


def test_offline_says_so_and_changes_nothing(hd, monkeypatch):
    with socket.socket() as s:  # a port nothing listens on
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    monkeypatch.setenv("DSH_HD_URL", f"http://127.0.0.1:{port}/dualsense_4k.glb")
    hd.enable()
    assert wait(hd.app, settled(hd))
    assert hd.state() == "error" and hd.error_key() == "offline"
    assert "Couldn't reach GitHub" in hd.message()
    assert settings.load()["hd_textures"] is False and hd.seen == []


def test_a_stalled_download_times_out(hd, monkeypatch):
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    stop = threading.Event()

    def serve():  # sends the headers and then nothing
        srv.settimeout(0.2)
        held = []
        while not stop.is_set():
            try:
                c, _ = srv.accept()
            except OSError:
                continue
            c.recv(4096)
            c.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 999999\r\n\r\nabc")
            held.append(c)
        for c in held:
            c.close()

    t = threading.Thread(target=serve, daemon=True)
    t.start()
    monkeypatch.setenv("DSH_HD_URL", f"http://127.0.0.1:{srv.getsockname()[1]}/x.glb")
    monkeypatch.setattr(hdmodel, "TIMEOUT_MS", 400)
    try:
        hd.enable()
        assert wait(hd.app, settled(hd), 10)
        assert hd.state() == "error" and hd.error_key() == "timeout"
        assert not list(hdmodel.hd_dir().glob("*.part")) and settings.load()["hd_textures"] is False
    finally:
        stop.set()
        t.join(2)
        srv.close()


def test_a_full_disk_is_caught_before_downloading(hd, monkeypatch):
    monkeypatch.delenv("DSH_HD_URL")  # the real path: the shipped URL, the free-space check
    monkeypatch.delenv("DSH_HD_SHA256")
    monkeypatch.setattr(hdmodel.shutil, "disk_usage", lambda _p: type("U", (), {"free": 1_000_000})())
    hd.enable()
    assert hd.state() == "error" and hd.error_key() == "nospace" and hd._reply is None
    assert "free space" in hd.message()


def test_in_production_the_address_must_be_https(hd, monkeypatch):
    monkeypatch.delenv("DSH_HD_URL")
    monkeypatch.delenv("DSH_HD_SHA256")
    assert hdmodel.HD_URL.startswith("https://")  # the shipped constant
    monkeypatch.setattr(hdmodel, "HD_URL", "http://example.invalid/dualsense_4k.glb")
    hd.enable()
    assert hd.error_key() == "insecure" and hd._reply is None


def test_the_shipped_checksum_is_the_4k_file_in_the_repo():
    from pathlib import Path

    f = Path(__file__).resolve().parents[1] / "assets" / "model-hd" / hdmodel.HD_NAME
    data = f.read_bytes()
    assert hashlib.sha256(data).hexdigest() == hdmodel.HD_SHA256 and len(data) == hdmodel.HD_BYTES


# ------------------------------------------------------------------------------------------ switching off, resolve()
def test_switching_off_removes_the_file_and_goes_back_to_2k(hd):
    hd.enable()
    assert wait(hd.app, settled(hd))
    hd.seen.clear()
    hd.disable()
    assert hd.state() == "off" and not hdmodel.hd_path().exists()
    assert settings.load()["hd_textures"] is False and hd.seen == ["changed"]
    assert widget.resolve("/model/dualsense.glb") == widget.MODEL_PATH


def test_switching_off_in_the_middle_of_a_download_cancels_it(hd):
    hd.enable()
    hd.disable()
    assert wait(hd.app, lambda: hd._reply is None)
    hd.app.processEvents()
    assert hd.state() == "off" and not hdmodel.hd_path().exists() and not list(hdmodel.hd_dir().glob("*.part"))


def test_resolve_serves_hd_only_when_the_setting_is_on_and_the_file_exists(hd, monkeypatch):
    monkeypatch.delenv("DSH_HD_URL")
    monkeypatch.delenv("DSH_HD_SHA256")
    hdmodel.hd_dir().mkdir(parents=True)
    # setting on, no file -> the bundle
    settings.save("hd_textures", True)
    assert widget.resolve("/model/dualsense.glb") == widget.MODEL_PATH
    # file of the right size, setting off -> the bundle
    with open(hdmodel.hd_path(), "wb") as f:
        f.truncate(hdmodel.HD_BYTES)
    settings.save("hd_textures", False)
    assert widget.resolve("/model/dualsense.glb") == widget.MODEL_PATH
    # both -> the HD file
    settings.save("hd_textures", True)
    assert widget.resolve("/model/dualsense.glb") == hdmodel.hd_path()
    # a file of the wrong size (cut short, replaced by hand) is not trusted
    with open(hdmodel.hd_path(), "wb") as f:
        f.write(b"short")
    assert widget.resolve("/model/dualsense.glb") == widget.MODEL_PATH
    assert widget.resolve("/model/other.glb") is None  # nothing else is ever served from the data folder


# ------------------------------------------------------------------------------------------ the Settings row
class Hub(QObject):
    info = None
    ds = None
    connected = Signal(object)
    disconnected = Signal(object)


def test_the_settings_row_drives_it_and_shows_the_status(hd, monkeypatch):
    from dualsense_health.ui.pages.settings_page import SettingsPage

    page = SettingsPage(Hub(), lambda *_: None, lambda *_: None)
    try:
        assert page.hd.on is False and "17 MB" in page.hd_row.sub.text() and "GitHub" in hdmodel.ROW_TEXT
        page.hd.set_on(True, emit=True)  # the person flips it
        assert hd.state() == "downloading"
        assert wait(hd.app, settled(hd))
        assert page.hd.on is True and "250 MB more memory" in page.hd_row.sub.accessibleDescription()
        page.hd.set_on(False, emit=True)
        assert page.hd.on is False and hd.state() == "off"
        # a failed download puts the switch back off and says why
        monkeypatch.setenv("DSH_HD_SHA256", "f" * 64)
        page.hd.set_on(True, emit=True)
        assert wait(hd.app, settled(hd))
        assert page.hd.on is False and "didn't pass its check" in page.hd_row.sub.accessibleDescription()
    finally:
        page.shutdown()
