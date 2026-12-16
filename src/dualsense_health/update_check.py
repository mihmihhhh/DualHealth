"""The "Check for updates" button (Settings, About). The app's second optional network action, next to the High-detail
textures download (ui/view3d/hdmodel.py).

What it does, and nothing else: only when the person presses the button, ONE HTTPS GET of the project's latest release
(CHECK_URL), read as JSON; the tag ("v0.1.4") is compared with this app's version, number by number. Nothing about the
person or the computer is sent: a generic client name ("DualHealth"), no cookies, no ID. It never runs at startup or
in the background (the only caller is the button). It never downloads or installs anything: "Download" opens the
release page in the browser (DOWNLOAD_URL, a fixed address: the reply is never followed to another one).

Dev and tests only: DSH_UPDATE_URL points the check at another URL (http://localhost); without it the fixed HTTPS
address above is the only one that is ever used.
"""

from __future__ import annotations

import json
import os
import re

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from . import __version__
from .i18n import tr

CHECK_URL = "https://api.github.com/repos/mihmihhhh/DualHealth/releases/latest"
DOWNLOAD_URL = "https://github.com/mihmihhhh/DualHealth/releases/latest"
TIMEOUT_MS = 8_000  # short: a slow network is "couldn't check", not a wait
MAX_BYTES = 512 * 1024  # the reply is a small JSON; anything bigger isn't one

IDLE, CHECKING, LATEST, NEWER, FAILED = "idle", "checking", "latest", "newer", "error"


def parse_version(text: object) -> tuple[int, ...] | None:
    """"v0.1.4" / "0.1.4" -> (0, 1, 4). Anything that isn't plain dotted numbers (a tag such as "hd-textures-v1", a
    pre-release "0.2.0-rc1") -> None: that is not a version this app can compare."""
    m = re.fullmatch(r"[vV]?(\d+(?:\.\d+){0,3})", text.strip()) if isinstance(text, str) else None
    return tuple(int(p) for p in m.group(1).split(".")) if m else None


def is_newer(remote: tuple[int, ...], local: tuple[int, ...]) -> bool:
    """Numeric, with missing parts counted as 0: 0.10.0 is newer than 0.9.0, and 1.0 equals 1.0.0."""
    n = max(len(remote), len(local))
    pad = lambda v: v + (0,) * (n - len(v))  # noqa: E731
    return pad(remote) > pad(local)


def pretty(version: tuple[int, ...]) -> str:
    return ".".join(str(p) for p in version)


def url() -> str:
    """The address of this run: the fixed HTTPS one (DSH_UPDATE_URL is for tests and development)."""
    return os.environ.get("DSH_UPDATE_URL") or CHECK_URL


class UpdateCheck(QObject):
    """One per app (UpdateCheck.instance()). The buttons call check(); they listen to `changed`."""

    changed = Signal()  # state / version changed: re-read state() and message()

    _instance: UpdateCheck | None = None

    @classmethod
    def instance(cls) -> UpdateCheck:
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def __init__(self) -> None:
        super().__init__()
        self._nam: QNetworkAccessManager | None = None  # made on the first press: nothing exists until then
        self._reply: QNetworkReply | None = None
        self._state = IDLE
        self.version = ""  # the newer version, when there is one

    # ------------------------------------------------------------------------------------------- state
    def state(self) -> str:
        return self._state

    def message(self) -> str:
        """The result in the app's own words ("" before the first check)."""
        if self._state == LATEST:
            return tr("You have the latest version ({version}).", version=__version__)
        if self._state == NEWER:
            return tr("Version {version} is out.", version=self.version)
        if self._state == FAILED:
            return tr("Couldn't check. Try again later.")
        if self._state == CHECKING:
            return tr("Checking…")
        return ""

    def _set(self, state: str, version: str = "") -> None:
        self._state, self.version = state, version
        self.changed.emit()

    # ------------------------------------------------------------------------------------------- the check
    def check(self) -> None:
        """The person pressed "Check for updates": one GET. A second press while one is out does nothing."""
        if self._state == CHECKING:
            return
        address = url()
        if not address.startswith("https://") and not os.environ.get("DSH_UPDATE_URL"):
            self._set(FAILED)
            return
        if self._nam is None:
            self._nam = QNetworkAccessManager(self)
        req = QNetworkRequest(QUrl(address))
        req.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                         QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy)  # https -> https only
        req.setTransferTimeout(TIMEOUT_MS)
        req.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, "DualHealth")  # a generic client name, nothing else
        req.setRawHeader(b"Accept", b"application/vnd.github+json")
        self._set(CHECKING)
        reply = self._nam.get(req)
        self._reply = reply
        reply.finished.connect(lambda r=reply: self._on_finished(r))

    def _on_finished(self, reply: QNetworkReply) -> None:
        if reply is not self._reply:
            reply.deleteLater()
            return
        self._reply = None
        status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        ok = reply.error() == QNetworkReply.NetworkError.NoError and (status is None or int(status) == 200)
        data = bytes(reply.readAll()) if ok else b""
        reply.deleteLater()
        if not ok or len(data) > MAX_BYTES:
            self._set(FAILED)
            return
        self.finish(data)

    def finish(self, data: bytes) -> None:
        """Read the reply: its tag against this app's version. Anything unexpected is "couldn't check", no guess."""
        try:
            tag = json.loads(data.decode("utf-8")).get("tag_name")
        except (ValueError, AttributeError, UnicodeDecodeError):
            self._set(FAILED)
            return
        remote, local = parse_version(tag), parse_version(__version__)
        if remote is None or local is None:
            self._set(FAILED)
        elif is_newer(remote, local):
            self._set(NEWER, pretty(remote))
        else:
            self._set(LATEST)


def open_download() -> None:
    """"Download": the release page in the browser. The app itself downloads and installs nothing."""
    from PySide6.QtGui import QDesktopServices

    QDesktopServices.openUrl(QUrl(DOWNLOAD_URL))


_RETIRED: list[UpdateCheck] = []  # a manager deleted with requests in flight crashes Qt: these stay for the process


def keep_alive(checker: UpdateCheck) -> UpdateCheck:
    """The optional notice (update_notice.py) makes its own checker: it must outlive its owner for the same reason."""
    _RETIRED.append(checker)
    return checker


def reset_for_tests() -> None:
    inst, UpdateCheck._instance = UpdateCheck._instance, None
    if inst is not None:
        if inst._reply is not None:
            inst._reply.abort()
        _RETIRED.append(inst)
