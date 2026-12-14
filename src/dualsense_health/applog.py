"""Local error log and crash safety (§84). The packaged app has no console (`console=False`): without this, an error
in a click handler or a background thread vanished and all a person could say was "it closed".

- One small rotating log per role in <data dir>/logs (app.log, tracker.log, …): errors, warnings and crashes with
  their traceback. It never leaves the computer; nothing reads it but a person (Settings ▸ open the data folder).
- Unhandled exceptions (main thread and other threads) are logged with their traceback.
- A native crash (Qt, a driver) leaves its Python stack in crash-<role>.log via faulthandler.
- On a fatal exception the controller is made safe first (`on_fatal`): rumble and trigger effects stop at once instead
  of buzzing ~5 s or staying stiff (LIMITATIONS: "If the app crashes…").
- Without a console, stray prints to stderr go to the log instead of nowhere.

`setup()` never raises: logging must never be the reason the app doesn't start.
"""

from __future__ import annotations

import atexit
import faulthandler
import logging
import sys
import threading
from collections.abc import Callable
from logging.handlers import RotatingFileHandler
from pathlib import Path

MAX_BYTES = 512 * 1024  # per file; 3 old files kept: at most ~2 MB a role
BACKUPS = 3
FORMAT = "%(asctime)s %(process)d %(threadName)s %(levelname)s %(name)s: %(message)s"
QT_REPEAT_MAX = 5  # the same Qt warning is logged this many times, then once more as "repeated"

log = logging.getLogger("dualhealth")
_fatal: list[Callable[[], None]] = []
_state: dict = {"role": "", "crash_file": None, "set_up": False, "safe_done": False}


def log_dir() -> Path:
    from .storage.paths import data_dir

    d = data_dir() / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def log_file(role: str = "app") -> Path:
    return log_dir() / f"{role}.log"


def on_fatal(fn: Callable[[], None]) -> None:
    """Register something that makes the controller safe; run once if the process dies from an error."""
    _fatal.append(fn)


def make_safe() -> None:
    """Run the safety callbacks once (crash or exit). Each one is isolated: a failing one never stops the rest."""
    if _state["safe_done"]:
        return
    _state["safe_done"] = True
    for fn in _fatal:
        try:
            fn()
        except Exception:  # noqa: BLE001 - best effort while dying
            log.debug("safety callback failed", exc_info=True)


class _StreamToLog:
    """stderr for a process without a console: lines go to the log instead of nowhere."""

    def __init__(self, level: int) -> None:
        self.level = level
        self._buf = ""

    def write(self, text: str) -> int:
        self._buf += text
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            if line.strip():
                log.log(self.level, line.rstrip())
        return len(text)

    def flush(self) -> None:
        pass

    def isatty(self) -> bool:
        return False


def _excepthook(exc_type, exc, tb) -> None:
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc, tb)
        return
    log.critical("unhandled error", exc_info=(exc_type, exc, tb))
    if not _qt_loop_running():  # outside Qt's event loop an unhandled error ends the process: make it safe first
        make_safe()


def _thread_excepthook(args) -> None:
    if args.exc_type is SystemExit:
        return
    log.error("unhandled error in thread %s", getattr(args.thread, "name", "?"),
              exc_info=(args.exc_type, args.exc_value, args.exc_traceback))


def _qt_loop_running() -> bool:
    """Inside Qt's event loop an error in a slot is reported and the app carries on (PySide6)."""
    try:
        from PySide6.QtCore import QCoreApplication, QThread

        app = QCoreApplication.instance()
        return app is not None and QThread.currentThread() is app.thread() and _state.get("loop", False)
    except Exception:  # noqa: BLE001
        return False


def loop_started(running: bool = True) -> None:
    """main() says when Qt's event loop runs (errors inside it don't end the process)."""
    _state["loop"] = running


def install_qt_messages() -> None:
    """Qt's own warnings into the log, without letting one repeated warning fill it."""
    try:
        from PySide6.QtCore import QtMsgType, qInstallMessageHandler
    except Exception:  # noqa: BLE001
        return
    seen: dict[str, int] = {}
    levels = {QtMsgType.QtDebugMsg: logging.DEBUG, QtMsgType.QtInfoMsg: logging.INFO,
              QtMsgType.QtWarningMsg: logging.WARNING, QtMsgType.QtCriticalMsg: logging.ERROR,
              QtMsgType.QtFatalMsg: logging.CRITICAL}

    def handler(kind, _context, message) -> None:
        n = seen.get(message, 0) + 1
        seen[message] = n
        if n <= QT_REPEAT_MAX:
            log.log(levels.get(kind, logging.WARNING), "Qt: %s", message)
        elif n == QT_REPEAT_MAX + 1:
            log.log(levels.get(kind, logging.WARNING), "Qt: %s (repeated; no longer logged)", message)

    qInstallMessageHandler(handler)


def setup(role: str = "app") -> Path | None:
    """Start the log for this process. Returns the log file, or None if it couldn't be opened. Never raises."""
    if _state["set_up"]:
        return log_file(_state["role"])
    try:
        path = log_file(role)
        handler = RotatingFileHandler(path, maxBytes=MAX_BYTES, backupCount=BACKUPS, encoding="utf-8", delay=True)
        handler.setFormatter(logging.Formatter(FORMAT))
        log.addHandler(handler)
        log.setLevel(logging.INFO)
        log.propagate = False
        _state.update(role=role, set_up=True, safe_done=False)
        sys.excepthook = _excepthook
        threading.excepthook = _thread_excepthook
        if sys.stderr is None:  # windowed build: no console
            sys.stderr = _StreamToLog(logging.WARNING)
        try:
            crash = open(log_dir() / f"crash-{role}.log", "a", encoding="utf-8")  # noqa: SIM115 - open for life
            faulthandler.enable(file=crash)
            _state["crash_file"] = crash
        except (OSError, RuntimeError, ValueError):
            pass
        atexit.register(make_safe)
        from . import __version__

        log.info("%s started, version %s, %s, Python %s", role, __version__, sys.platform, sys.version.split()[0])
        return path
    except Exception:  # noqa: BLE001 - the app must start even if its log can't
        return None


def close() -> None:
    """Close the log files (Windows can't delete an open file: the uninstaller removing the data folder)."""
    for h in list(log.handlers):
        log.removeHandler(h)
        h.close()
    if _state.get("crash_file"):
        try:
            faulthandler.disable()
            _state["crash_file"].close()
        except Exception:  # noqa: BLE001
            pass
        _state["crash_file"] = None
    _state["set_up"] = False  # setup() may open them again (after a wipe)


def reset_for_tests() -> None:
    """Undo setup (tests only)."""
    close()
    sys.excepthook = sys.__excepthook__
    threading.excepthook = threading.__excepthook__
    _fatal.clear()
    _state.update(role="", crash_file=None, set_up=False, safe_done=False, loop=False)


__all__ = ["install_qt_messages", "log", "log_dir", "log_file", "loop_started", "make_safe", "on_fatal", "setup"]
