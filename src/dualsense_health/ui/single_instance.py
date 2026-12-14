"""One app window at a time (§84). Two windows would both record History and could both run tests or calibrations
on the same controller. A second launch hands over to the first instead: the open window comes to the front, and the
new process quits.

How: a lock file in the data folder (QLockFile: a crashed app's lock is recognised as stale by its PID) and a local
socket named after the data folder, for "show yourself". Local to this computer and this user; nothing on a network.
The simulator (`--simulate`) is exempt: it never touches a real controller.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable

from PySide6.QtCore import QLockFile, QObject
from PySide6.QtNetwork import QLocalServer, QLocalSocket

SHOW = b"show"
WAIT_MS = 500


def server_name() -> str:
    """Per user and per data folder (tests and tools use their own folder, so they never meet the real app)."""
    from ..storage.paths import data_dir

    digest = hashlib.sha1(str(data_dir().resolve()).lower().encode()).hexdigest()[:12]
    return f"DualHealth-{digest}"


def ask_first_to_show(name: str | None = None) -> bool:
    """Tell the running instance to come to the front. True if one answered."""
    sock = QLocalSocket()
    sock.connectToServer(name or server_name())
    if not sock.waitForConnected(WAIT_MS):
        return False
    sock.write(SHOW)
    sock.flush()
    sock.waitForBytesWritten(WAIT_MS)
    sock.disconnectFromServer()
    return True


class Guard(QObject):
    """Held for the life of the first instance. Call `on_show(fn)` once the window exists."""

    def __init__(self, lock: QLockFile, name: str) -> None:
        super().__init__()
        self._lock = lock
        self._show: Callable[[], None] | None = None
        self._pending = False
        QLocalServer.removeServer(name)  # a crashed instance can leave its socket name behind (Unix)
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)  # this user only
        self.server.newConnection.connect(self._incoming)
        self.server.listen(name)

    def on_show(self, fn: Callable[[], None]) -> None:
        self._show = fn
        if self._pending:
            self._pending = False
            fn()

    def _incoming(self) -> None:
        """Read the few bytes there and then, and close: no callbacks left on a socket Qt deletes later (they
        crashed a later event loop with an access violation in the test run)."""
        while self.server.hasPendingConnections():
            sock = self.server.nextPendingConnection()
            if sock.bytesAvailable() or sock.waitForReadyRead(WAIT_MS):
                self._read(sock)
            sock.abort()
            sock.deleteLater()

    def _read(self, sock: QLocalSocket) -> None:
        if bytes(sock.readAll()).startswith(SHOW):
            if self._show is not None:
                self._show()
            else:
                self._pending = True

    def release(self) -> None:
        self.server.newConnection.disconnect(self._incoming)
        self.server.close()
        self._lock.unlock()


def claim(lock_path=None, name: str | None = None) -> Guard | None:
    """The Guard if this is the only app window; None if another one runs (it has been asked to come forward)."""
    from ..storage.paths import data_dir

    lock = QLockFile(str(lock_path or data_dir() / "app-window.lock"))
    lock.setStaleLockTime(0)  # never "stale by age": only a dead owner (PID) frees it
    if not lock.tryLock(WAIT_MS):
        lock.removeStaleLockFile()
        if not lock.tryLock(WAIT_MS):
            ask_first_to_show(name)
            return None
    return Guard(lock, name or server_name())


def bring_to_front(window) -> None:
    """Restore if minimised, then raise. Windows may only flash the taskbar button: that's its focus rule."""
    if window.isMinimized():
        window.showNormal()
    window.show()
    window.raise_()
    window.activateWindow()


__all__ = ["Guard", "bring_to_front", "claim", "server_name"]
