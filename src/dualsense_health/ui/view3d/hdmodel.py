"""The optional high-detail model ("High-detail textures", Settings > This app).

The app ships the controller with 2K textures (10 MB). The same model with the original 4K textures is a separate 17 MB
file that the user can fetch ONCE, on purpose, from the project's GitHub release; it then lives in the app's data
folder and the 3D viewer serves it instead of the bundled one (widget.model_file()). Nothing is downloaded unless the
user switches the row on; switching it off removes the file again and the viewer goes back to the bundled model.

Safety of the download: HTTPS only, one fixed URL (HD_URL), the bytes are streamed to a ".part" file next to the final
one and only a file whose SHA-256 is the one written below (HD_SHA256) is moved into place. A timeout, an offline
machine, a missing release, a full disk or a wrong checksum each leave the standard model in use and say so calmly.
Nothing blocks the UI: the download runs on Qt's network thread (QNetworkAccessManager), progress is a signal.

Tests and development only: DSH_HD_URL points the download at another URL (file://, http://localhost); DSH_HD_SHA256
then replaces the checksum (without DSH_HD_URL the shipped constants are always used, and the URL must be https://).
"""

from __future__ import annotations

import errno
import hashlib
import os
import shutil
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from ...i18n import tr
from ...monitor import settings
from ...storage.paths import data_dir

SETTING = "hd_textures"

# Where the 4K model is published: a release asset of the project repo. The owner uploads the file
# assets/model-hd/dualsense_4k.glb to a release tagged "hd-textures-v1" (see docs/HD_TEXTURES.md); until then the
# download says the file isn't published yet. HTTPS only (DSH_HD_URL, for tests, is the one exception).
HD_URL = "https://github.com/mihmihhhh/DualHealth/releases/download/hd-textures-v1/dualsense_4k.glb"
HD_SHA256 = "2375ad280b7afc695792e32d1cfcc2068e6dd05a4d3a4d5e92fa894569a120ce"  # of assets/model-hd/dualsense_4k.glb
HD_BYTES = 17_222_456  # its size: the free-space check, and a cheap "still the real file" test of what is on disk
HD_NAME = "dualsense_4k.glb"
TIMEOUT_MS = 20_000  # no data for this long = stalled
# The row's numbers (measured 2026-12-14: file 17.2 MB; decoded textures 106 -> 219 MB; the whole process tree +230 MB
# in the Overview, +300 MB in the bare viewer: tools/presented_bench.py, tools/startup_bench.py)
ROW_TEXT = tr("Sharper grip texture up close. A 17 MB download from GitHub.")  # one line: Settings must fit 1280 x 820
ROW_TIP = tr("Downloads one 17 MB file from GitHub, once, when you switch this on, and uses about 250 MB more "
             "memory. Nothing is downloaded unless you switch it on; switching it off removes the file.")


def hd_dir() -> Path:
    return data_dir() / "models"


def hd_path() -> Path:
    return hd_dir() / HD_NAME


def hd_ready() -> bool:
    """The verified file is there. (It is only ever moved into place after its checksum matched; the size check
    catches a file someone replaced or cut short since.)"""
    p = hd_path()
    try:
        return p.is_file() and (p.stat().st_size == HD_BYTES or bool(os.environ.get("DSH_HD_URL")))
    except OSError:
        return False


def hd_wanted() -> bool:
    """What the viewer should serve: the setting is on AND the verified file exists."""
    try:
        return bool(settings.load().get(SETTING)) and hd_ready()
    except Exception:  # noqa: BLE001 (a settings problem must never stop the 3D view: it just uses the bundled model)
        return False


def _source() -> tuple[str, str, bool]:
    """(url, sha256, dev) for this run."""
    dev = os.environ.get("DSH_HD_URL", "")
    if dev:
        return dev, os.environ.get("DSH_HD_SHA256", HD_SHA256).lower(), True
    return HD_URL, HD_SHA256, False


# error keys -> what the row says (calm, sentence case, no blame)
MESSAGES = {
    "offline": tr("Couldn't reach GitHub. Check your connection and try again."),
    "timeout": tr("The download stalled, so it was stopped. The standard textures stay on."),
    "missing": tr("The sharper textures aren't published yet. The standard textures stay on."),
    "http": tr("GitHub didn't send the file. The standard textures stay on."),
    "badcheck": tr("The download didn't pass its check, so it was thrown away. The standard textures stay on."),
    "nospace": tr("Not enough free space for the download. The standard textures stay on."),
    "write": tr("Couldn't save the download. The standard textures stay on."),
    "insecure": tr("The download address isn't secure, so nothing was fetched."),
}


class HdTextures(QObject):
    """One per app (HdTextures.instance()). The Settings row drives it; the 3D viewers listen to `changed`."""

    changed = Signal()  # the file the viewer should serve changed: reload the model
    progress = Signal(int, int)  # bytes received, total (0 = unknown)
    stateChanged = Signal()  # state / error changed: the row re-reads state() and message()

    _instance: HdTextures | None = None

    @classmethod
    def instance(cls) -> HdTextures:
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def __init__(self) -> None:
        super().__init__()
        self._nam = QNetworkAccessManager(self)
        self._reply: QNetworkReply | None = None
        self._file = None
        self._hash = None
        self._part: Path | None = None
        self._got = 0
        self._total = 0
        self._aborting = False
        self._error = ""
        self._state = "on" if hd_wanted() else "off"

    # ------------------------------------------------------------------------------------------- state
    def state(self) -> str:
        """"off", "downloading", "on" or "error" (an error leaves the setting off)."""
        return self._state

    def error_key(self) -> str:
        return self._error

    def message(self) -> str:
        """The row's status line for the current state ("" while off: the row shows its explanation)."""
        if self._state == "downloading":
            if self._total > 0:
                return tr("Downloading… {pct} %", pct=min(100, 100 * self._got // self._total))
            return tr("Downloading…") if not self._got else tr("Downloading… {mb:.0f} MB", mb=self._got / 1e6)
        if self._state == "on":
            return tr("On. Uses about 250 MB more memory.")
        if self._state == "error":
            return MESSAGES.get(self._error, MESSAGES["http"])
        return ""

    def _set(self, state: str, error: str = "") -> None:
        self._state, self._error = state, error
        self.stateChanged.emit()

    # ------------------------------------------------------------------------------------------- user actions
    def enable(self) -> None:
        """The user switched the row on. Already downloaded: use it. Otherwise download, check, then use it."""
        if self._state == "downloading":
            return
        if hd_ready():
            settings.save(SETTING, True)
            self._set("on")
            self.changed.emit()
            return
        self._start()

    def disable(self) -> None:
        """The user switched the row off: stop any download, remove the file, back to the bundled model."""
        was_on = self._state == "on"
        self._cancel()
        settings.save(SETTING, False)
        self._remove_files()
        self._set("off")
        if was_on:
            self.changed.emit()

    # ------------------------------------------------------------------------------------------- the download
    def _start(self) -> None:
        url, _sha, dev = _source()
        if not dev and not url.startswith("https://"):
            self._set("error", "insecure")
            return
        d = hd_dir()
        try:
            d.mkdir(parents=True, exist_ok=True)
            if not dev and shutil.disk_usage(d).free < HD_BYTES * 2:  # the .part file + room to breathe
                self._set("error", "nospace")
                return
            self._part = d / (HD_NAME + ".part")
            self._file = open(self._part, "wb")  # noqa: SIM115 (closed in _finish)
        except OSError as e:
            self._set("error", "nospace" if e.errno == errno.ENOSPC else "write")
            return
        self._hash = hashlib.sha256()
        self._got = self._total = 0
        self._aborting = False
        req = QNetworkRequest(QUrl(url))
        req.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                         QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy)  # https -> https only
        req.setTransferTimeout(TIMEOUT_MS)
        req.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, "DualHealth")  # a generic client name, nothing else
        self._set("downloading")
        reply = self._nam.get(req)
        self._reply = reply
        reply.readyRead.connect(lambda r=reply: self._on_data(r))
        reply.downloadProgress.connect(self._on_progress)
        reply.finished.connect(lambda r=reply: self._on_finished(r))

    def _on_progress(self, got: int, total: int) -> None:
        self._got, self._total = got, max(0, total)
        self.progress.emit(self._got, self._total)
        self.stateChanged.emit()

    def _on_data(self, reply: QNetworkReply) -> None:
        if reply is not self._reply or self._file is None:
            return
        data = bytes(reply.readAll())
        try:
            self._file.write(data)
        except OSError as e:
            self._fail("nospace" if e.errno == errno.ENOSPC else "write")
            return
        self._hash.update(data)

    def _on_finished(self, reply: QNetworkReply) -> None:
        if reply is not self._reply:
            reply.deleteLater()
            return
        self._on_data(reply)  # whatever is left
        err = reply.error()
        status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        self._reply = None
        reply.deleteLater()
        if self._aborting or self._file is None:
            return
        N = QNetworkReply.NetworkError
        if err != N.NoError:
            if err in (N.TimeoutError, N.OperationCanceledError):
                key = "timeout"
            elif err == N.ContentNotFoundError or status == 404:
                key = "missing"
            elif err in (N.HostNotFoundError, N.ConnectionRefusedError, N.RemoteHostClosedError,
                         N.NetworkSessionFailedError, N.TemporaryNetworkFailureError, N.UnknownNetworkError,
                         N.ProxyConnectionRefusedError, N.ProxyNotFoundError, N.SslHandshakeFailedError,
                         N.ProtocolUnknownError):
                key = "offline"
            else:
                key = "http"
            self._fail(key)
            return
        if status is not None and int(status) != 200:
            self._fail("missing" if int(status) == 404 else "http")
            return
        self._finish()

    def _finish(self) -> None:
        _url, sha, dev = _source()
        part, final = self._part, hd_path()
        try:
            self._file.close()
        except OSError:
            self._fail("write")
            return
        self._file = None
        if self._hash.hexdigest() != sha:
            self._fail("badcheck")
            return
        try:
            os.replace(part, final)
        except OSError:
            self._fail("write")
            return
        settings.save(SETTING, True)
        self._set("on")
        self.changed.emit()

    def _fail(self, key: str) -> None:
        """Stop, throw the partial file away, leave the standard model on and the setting off."""
        r, self._reply = self._reply, None
        self._aborting = True
        if r is not None:
            r.abort()
            r.deleteLater()
        self._close_part()
        settings.save(SETTING, False)
        self._set("error", key)

    def _cancel(self) -> None:
        r, self._reply = self._reply, None
        self._aborting = True
        if r is not None:
            r.abort()
            r.deleteLater()
        self._close_part()

    def _close_part(self) -> None:
        f, self._file = self._file, None
        if f is not None:
            try:
                f.close()
            except OSError:
                pass
        if self._part is not None:
            self._part.unlink(missing_ok=True)

    @staticmethod
    def _remove_files() -> None:
        for p in (hd_path(), hd_path().with_name(HD_NAME + ".part")):
            try:
                p.unlink(missing_ok=True)
            except OSError:
                pass

    # ------------------------------------------------------------------------------------------- housekeeping
    def refresh(self) -> None:
        """Re-read the world (a data wipe, a file removed by hand): off if the file is gone."""
        if self._state == "downloading":
            return
        want = hd_wanted()
        if want != (self._state == "on"):
            self._set("on" if want else "off")
            self.changed.emit()


def reset_for_tests() -> None:
    """Drop the singleton (tests build a fresh one per scratch data folder)."""
    inst, HdTextures._instance = HdTextures._instance, None
    if inst is not None:
        inst._cancel()
        QTimer.singleShot(0, inst.deleteLater)
