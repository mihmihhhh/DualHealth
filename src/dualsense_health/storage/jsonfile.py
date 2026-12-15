"""Small JSON files in the data folder (settings, controllers, calibration snapshots and log), done safely:

- writes are atomic and durable (temp file + fsync + os.replace), so a crash, a full disk or a power cut never leaves
  half a file; every write also refreshes `<name>.bak`, the last good copy that a damaged file falls back to;
- a file that isn't a JSON object (torn by another tool, edited by hand) is moved aside as `<name>.corrupt-<time>`
  instead of being silently overwritten by the next save, so nothing is lost and the app still starts;
- Windows: a file another process has open can't be replaced, and one being replaced can't be opened, for a moment
  (PermissionError: "Access is denied" / a sharing violation). The app and the background tracker share settings.json
  (the tracker reads it every second since §99), so both sides wait briefly and try again (§103). Measured before the
  fix: 1,748 of 2,466 saves failed against a reader in a loop.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

BUSY_TRIES = 40  # Windows only: up to about a second in all, for a file another process holds for a moment
BUSY_WAIT_S = 0.025


def _busy_retry(action):
    """Run `action`; on Windows, a PermissionError (the file is held by another process for a moment) is retried. A
    real permission problem (read-only folder) still raises, after about a second. Elsewhere it raises at once."""
    tries = BUSY_TRIES if os.name == "nt" else 1
    for attempt in range(tries):
        try:
            return action()
        except PermissionError:
            if attempt == tries - 1:
                raise
            time.sleep(BUSY_WAIT_S)


def _parse(path: Path) -> dict | None:
    """The file's object; None when there is no file; _UNUSABLE when there is one but it isn't a JSON object."""
    try:
        raw = _busy_retry(path.read_bytes)  # busy (being replaced): wait, never mistake it for a missing file
    except OSError:
        return None
    try:
        data = json.loads(_decode(raw))
    except ValueError:  # includes a file that is neither UTF-8 nor cp1252: kept aside like any damaged file
        data = None
    return data if isinstance(data, dict) else _UNUSABLE


def _decode(raw: bytes) -> str:
    """UTF-8 on every system (a Notepad edit may add a BOM, §71). A hand edit saved as Notepad's "ANSI" (cp1252, e.g.
    a nickname "João") used to crash the app at start (§80): read it the old Windows way rather than lose the edit;
    the next save writes UTF-8. Raises UnicodeDecodeError (a ValueError) when it is neither."""
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252")


_UNUSABLE: dict = {}  # identity marker: "there is a file, but it isn't a JSON object"


def _backup(path: Path) -> Path:
    return path.with_name(path.name + ".bak")


def read_dict(path: Path) -> dict:
    """The file's object, or {} when it's missing or unusable (an unusable one is kept aside, never overwritten).
    A damaged file falls back to the last good copy (`<name>.bak`, refreshed by every write), so one torn write or a
    bad hand edit never resets everything to defaults."""
    data = _parse(path)
    if data is not None and data is not _UNUSABLE:
        return data
    if data is _UNUSABLE:
        try:
            os.replace(path, path.with_name(f"{path.name}.corrupt-{int(time.time())}"))
        except OSError:
            pass
    # damaged (now moved aside) or missing: the last good copy, then the newest daily backup, before any defaults
    for copy in (_backup(path), _daily(path)):
        good = _parse(copy) if copy is not None else None
        if good is not None and good is not _UNUSABLE:
            return dict(good)
    return {}


def _daily(path: Path) -> Path | None:
    """The newest daily backup of this file (storage/backup.py), the last resort before defaults."""
    from . import backup

    try:
        return backup.latest(path.parent, path.name)
    except OSError:
        return None


def _write_atomic(path: Path, text: str) -> None:
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")  # per process: the app and the tracker never share one
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())  # on disk before the rename, so a power cut can't leave an empty file behind
        _busy_retry(lambda: os.replace(tmp, path))  # the reader lets go within milliseconds
    except OSError:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def write_dict(path: Path, data: dict) -> None:
    """Atomic, durable write, then the same content as the last good copy. Raises OSError (full disk, read-only
    folder): callers decide whether that matters."""
    text = json.dumps(data, indent=2)
    _write_atomic(path, text)
    try:
        _write_atomic(_backup(path), text)
    except OSError:
        pass  # the main file is saved; the copy is only a safety net
