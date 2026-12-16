"""One backup file that moves between computers: `DualHealth-backup.zip` (issue #2, v0.1.4).

    manifest.json   format, app version and edition, created_at (UTC), the OS, a random install
                    id. No name, no hostname.
    history.sqlite  a consistent copy (SQLite's online backup API), never the live file
    *.json          settings, controllers, calibrations and the rest of the per-user files in the data folder

Rules (owner, 2026-12-16):
- The live history is NEVER put in a cloud folder (the app and the tracker write it all the time, and a sync client
  would copy half a write). Only these snapshots go there, written to `<name>.tmp` in the same folder and renamed, so a
  sync client never sees half a file.
- Off by default. When on, the process that makes the daily backup (storage/backup.py) also writes the snapshot, on a
  worker thread, and never raises. "Back up now" does it at once.
- The same zip is what Export / Import reads and writes, and what Restore reads from a cloud folder.
- Restore checks the file first (manifest, known format, no path that leaves the folder, SQLite integrity_check) and
  changes nothing if anything is wrong. It keeps what is on this computer as a safety copy (a zip of the same kind) in
  backups/safety/, stops the background tracker, replaces the files, then starts the tracker again if it was on.
- The newest snapshot wins. Two histories are never merged.
- Where the cloud folders are is ONE function (`detect`), which takes the home folder, the environment and the system
  as arguments, so tests point it at a scratch folder. DSH_CLOUD_HOME stands in for the home folder (tests, tools):
  without it the real home is used.
"""

from __future__ import annotations

import contextlib
import json
import os
import platform
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import zipfile
import zlib
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from .. import __version__
from . import jsonfile

FORMAT = 1
ZIP_NAME = "DualHealth-backup.zip"
OTHER_NAME = "DualHealth-backup-other-computer.zip"  # the file a different computer's snapshot was moved to
FOLDER = "DualHealth"
MANIFEST = "manifest.json"
HISTORY = "history.sqlite"
APP_ID = "DualHealth"

# settings that belong to THIS computer: a restore keeps what is here
LOCAL_KEYS = ("cloud_backup", "cloud_backup_folder", "cloud_backup_last", "restore_offered", "background_tracking",
              "hd_textures", "xbox_translator", "xbox_translator_accepted", "xbox_translator_hide",
              "xbox_translator_kind", "update_notice", "update_notice_last", "update_notice_seen")
SKIP_DIRS = ("logs", "cache", "models", "backups", "simulated")  # never in a snapshot
SKIP_NAMES = {"install_id", "tracker.pid", "app.lock", "app-window.lock", "turned_off.json", "hidhide_journal.json",
              "translator_state.json", "translator_local.lock", "translator_handover.json"}
SKIP_PARTS = (".tmp", ".bak", ".corrupt-", ".lock", "-wal", "-shm", "-journal")
SAFETY_KEEP = 3
MAX_UNPACKED = 2 * 1024**3  # a history of years is a few MB: more than this is not one
DOWNLOAD_WAIT_S = 30.0


class BadBackup(Exception):
    """The file is not a usable DualHealth backup. `text` is what the person is told (already translated)."""

    def __init__(self, text: str) -> None:
        super().__init__(text)
        self.text = text


def _bad() -> BadBackup:
    from ..i18n import tr

    return BadBackup(tr("That file isn't a DualHealth backup."))


# ------------------------------------------------------------------------------------------------ install id
def install_id(data: Path) -> str:
    """Made once, kept in its own file (not in settings: a restore must not bring another computer's id)."""
    f = data / "install_id"
    try:
        text = f.read_text(encoding="utf-8").strip()
        if len(text) >= 16:
            return text
    except OSError:
        pass
    text = uuid.uuid4().hex
    try:
        f.write_text(text, encoding="utf-8")
    except OSError:
        pass
    return text


# ------------------------------------------------------------------------------------------------ the snapshot
@dataclass(frozen=True)
class Manifest:
    format: int
    app_version: str
    edition: str
    created_at: str  # ISO 8601, UTC
    os: str
    install_id: str

    @property
    def created(self) -> float:
        try:
            return datetime.fromisoformat(self.created_at).timestamp()
        except ValueError:
            return 0.0


def _edition() -> str:
    from .. import edition

    return "lite" if edition.lite() else "full"


def _os_name() -> str:
    return {"darwin": "macOS", "win32": "Windows"}.get(sys.platform, platform.system() or "other")


def _manifest(data: Path, now: float | None) -> dict:
    when = datetime.fromtimestamp(now if now is not None else time.time(), UTC)
    return {"app": APP_ID, "format": FORMAT, "app_version": __version__, "edition": _edition(),
            "created_at": when.isoformat(timespec="seconds"), "os": _os_name(), "install_id": install_id(data)}


def user_files(data: Path) -> list[Path]:
    """The per-user files of the data folder that go into a snapshot: top level only, no history (it is copied with
    the backup API), no logs, caches, models, backups, locks, process files or leftovers of a damaged file."""
    out = []
    try:
        entries = sorted(data.iterdir())
    except OSError:
        return []
    for p in entries:
        if not p.is_file() or p.is_symlink() or p.name == HISTORY or p.name in SKIP_NAMES:
            continue
        if p.name.startswith(".") or any(part in p.name for part in SKIP_PARTS):
            continue
        out.append(p)
    return out


def _copy_history(src: Path, dest: Path) -> bool:
    """A consistent copy of the live history. False when there is none."""
    if not src.is_file():
        return False
    live = sqlite3.connect(src, timeout=10)
    try:
        out = sqlite3.connect(dest)
        try:
            live.backup(out)
        finally:
            out.close()
    finally:
        live.close()
    return True


def build(data: Path, dest: Path, now: float | None = None) -> Path:
    """Write the snapshot of `data` to `dest`, atomically (`<dest>.tmp` beside it, then a rename). Raises OSError or
    sqlite3.Error; the callers that must never raise catch them."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".tmp")
    try:
        with tempfile.TemporaryDirectory(prefix="dsh-snap-") as scratch:
            hist = Path(scratch) / HISTORY
            has_history = _copy_history(data / HISTORY, hist)
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr(MANIFEST, json.dumps(_manifest(data, now), indent=1))
                if has_history:
                    z.write(hist, HISTORY)
                for p in user_files(data):
                    try:
                        z.write(p, p.name)
                    except OSError:  # a file the tracker is replacing this moment: the next snapshot has it
                        continue
        os.replace(tmp, dest)
    finally:
        with contextlib.suppress(OSError):
            tmp.unlink()
    return dest


# ------------------------------------------------------------------------------------------------ reading one
@dataclass
class Staged:
    """A backup read and checked, unpacked into a scratch folder (in the data folder: the same disk, so the final
    step is a rename). `cleanup()` removes it."""

    manifest: Manifest
    folder: Path
    files: list[str] = field(default_factory=list)

    def cleanup(self) -> None:
        shutil.rmtree(self.folder, ignore_errors=True)


def _manifest_of(z: zipfile.ZipFile) -> Manifest:
    from ..i18n import tr

    try:
        m = json.loads(z.read(MANIFEST).decode("utf-8"))
        fmt = int(m["format"])
        if m.get("app") != APP_ID:
            raise _bad()
    except (KeyError, ValueError, TypeError, UnicodeDecodeError) as exc:
        raise _bad() from exc
    if fmt > FORMAT or fmt < 1:
        raise BadBackup(tr("That backup is from a newer DualHealth. Update the app first."))
    return Manifest(fmt, str(m.get("app_version", "")), str(m.get("edition", "")), str(m.get("created_at", "")),
                    str(m.get("os", "")), str(m.get("install_id", "")))


def _safe_name(info: zipfile.ZipInfo) -> bool:
    """Flat files only: no folders, no path that can leave the data folder, no links, nothing hidden."""
    n = info.filename
    if (not n or n.endswith("/") or "/" in n or "\\" in n or "\x00" in n or ":" in n or n.startswith(".")
            or n in ("..", ".")):
        return False
    mode = info.external_attr >> 16
    return not (mode and (stat.S_ISLNK(mode) or stat.S_ISDIR(mode)))


def inspect(path: Path) -> Manifest:
    """Read only the manifest (after checking the file's layout). Raises BadBackup."""
    try:
        with zipfile.ZipFile(path) as z:
            _check_layout(z)
            return _manifest_of(z)
    except (zipfile.BadZipFile, OSError, NotImplementedError, RuntimeError, zlib.error) as exc:
        raise _bad() from exc


def _check_layout(z: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
    infos = z.infolist()
    names = [i.filename for i in infos]
    if len(set(names)) != len(names) or MANIFEST not in names:
        raise _bad()
    if not all(_safe_name(i) for i in infos) or sum(i.file_size for i in infos) > MAX_UNPACKED:
        raise _bad()
    return infos


def prepare(path: Path, data: Path) -> Staged:
    """Read the backup fully and check it: layout, manifest, format, the history's integrity, the JSON files. Nothing
    in `data` changes. Raises BadBackup."""
    folder = Path(tempfile.mkdtemp(prefix=".restore-", dir=data))
    try:
        with zipfile.ZipFile(path) as z:
            infos = _check_layout(z)
            manifest = _manifest_of(z)
            files = []
            for info in infos:
                if info.filename == MANIFEST:
                    continue
                with z.open(info) as src, open(folder / info.filename, "wb") as out:
                    shutil.copyfileobj(src, out)
                files.append(info.filename)
        if HISTORY not in files:
            raise _bad()
        _check_history(folder / HISTORY)
        for name in files:
            if name.endswith(".json"):
                try:
                    obj = json.loads(jsonfile._decode((folder / name).read_bytes()))
                except ValueError as exc:
                    raise _bad() from exc
                if not isinstance(obj, dict):
                    raise _bad()
        return Staged(manifest, folder, files)
    except BadBackup:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    except (zipfile.BadZipFile, OSError, NotImplementedError, RuntimeError, zlib.error) as exc:
        shutil.rmtree(folder, ignore_errors=True)
        raise _bad() from exc


def _check_history(path: Path) -> None:
    try:
        db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            ok = db.execute("PRAGMA integrity_check").fetchone()
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        finally:
            db.close()
    except sqlite3.Error as exc:
        raise _bad() from exc
    if not ok or ok[0] != "ok" or not {"minutes", "sessions", "controllers"} <= tables:
        raise _bad()


# ------------------------------------------------------------------------------------------------ restoring
class RestoreFailed(Exception):
    """Something went wrong after the safety copy was made: some files may already be replaced (the safety copy has
    what was here). A failure before that raises its own error and changes nothing."""


@dataclass
class Restored:
    manifest: Manifest
    safety: Path | None
    tracker_was_on: bool


def _stamp() -> str:
    return time.strftime("%Y%m%d-%H%M%S")


def safety_copy(data: Path) -> Path | None:
    """What is on this computer now, as a zip of the same kind (so Import can bring it back): backups/safety/."""
    folder = data / "backups" / "safety"
    dest = build(data, folder / f"DualHealth-before-restore-{_stamp()}.zip")
    old = sorted(folder.glob("DualHealth-before-restore-*.zip"), reverse=True)
    for p in old[SAFETY_KEEP:]:
        with contextlib.suppress(OSError):
            p.unlink()
    return dest


def apply(staged: Staged, data: Path, control=None, store=None) -> Restored:
    """Replace this computer's files with the staged backup. The caller has asked the person. Steps: the safety copy
    first (a failure stops here, nothing changed); the tracker stopped; the history poured into the open database in
    place (the app and the tracker hold it open: replacing the file under them would lose what they write next); the
    other files replaced; the tracker started again if it was on. `control` is monitor/control (a fake in tests)."""
    if control is None:
        from ..monitor import control as real

        control = real
    was_tracking = bool(jsonfile.read_dict(data / "settings.json").get("background_tracking"))
    was_running = bool(control.running_pid())
    try:
        safety = safety_copy(data)
    except Exception:  # it can't be made: then nothing has changed, and nothing is replaced
        staged.cleanup()
        raise
    try:
        control.halt()
        if store is not None:
            store.close()
        _pour_history(staged.folder / HISTORY, data / HISTORY)
        for name in staged.files:
            if name == HISTORY:
                continue
            src, dst = staged.folder / name, data / name
            if name == "settings.json":
                _write_settings(src, dst)
            elif name.endswith(".json"):
                jsonfile.write_dict(dst, json.loads(jsonfile._decode(src.read_bytes())))
            else:
                os.replace(src, dst)
    except Exception as exc:
        raise RestoreFailed(str(exc)) from exc
    finally:
        staged.cleanup()
        if was_tracking:
            with contextlib.suppress(Exception):
                control.start()
        elif was_running:
            with contextlib.suppress(Exception):
                control.start_for_translator()
    return Restored(staged.manifest, safety, was_tracking or was_running)


def _write_settings(src: Path, dst: Path) -> None:
    restored = json.loads(jsonfile._decode(src.read_bytes()))
    here = jsonfile.read_dict(dst)
    for key in LOCAL_KEYS:
        if key in here:
            restored[key] = here[key]
        else:
            restored.pop(key, None)
    jsonfile.write_dict(dst, restored)


def _pour_history(src: Path, dst: Path) -> None:
    """The restored history becomes the content of the live database, in place (SQLite's backup API, the same way the
    wipe empties it in place). A first computer with no database yet just gets the file."""
    if not dst.exists():
        os.replace(src, dst)
        return
    out = sqlite3.connect(dst, timeout=15)
    try:
        inp = sqlite3.connect(src)
        try:
            inp.backup(out)
        finally:
            inp.close()
        out.execute("PRAGMA journal_mode=WAL")
    finally:
        out.close()


# ------------------------------------------------------------------------------------------------ cloud folders
@dataclass(frozen=True)
class Cloud:
    kind: str  # "icloud" | "onedrive" | "folder"
    root: Path  # the synced folder itself

    @property
    def folder(self) -> Path:
        """Where the snapshot goes: a DualHealth folder inside it."""
        return self.root if self.root.name == FOLDER else self.root / FOLDER


def cloud_home() -> Path:
    return Path(os.environ["DSH_CLOUD_HOME"]) if os.environ.get("DSH_CLOUD_HOME") else Path.home()


def detect(home: Path | None = None, env: dict | None = None, system: str | None = None) -> list[Cloud]:
    """The synced folders that exist on this computer, most likely first. Looks only; creates nothing. Mac: iCloud
    Drive, then OneDrive. Windows: OneDrive (OneDrive, OneDriveConsumer, OneDriveCommercial), then iCloud for Windows
    (%USERPROFILE%\\iCloudDrive)."""
    home = cloud_home() if home is None else home
    env = os.environ if env is None else env
    system = sys.platform if system is None else system
    found: list[Cloud] = []

    def add(kind: str, p: Path | str | None) -> None:
        if not p:
            return
        path = Path(p)
        if path.is_dir() and all(path != c.root for c in found):
            found.append(Cloud(kind, path))

    icloud = [home / "Library" / "Mobile Documents" / "com~apple~CloudDocs"] if system == "darwin" else \
        [Path(env.get("USERPROFILE") or home) / "iCloudDrive"] if system == "win32" else []
    onedrive = [env.get(k) for k in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial")] if system == "win32" else \
        sorted((home / "Library" / "CloudStorage").glob("OneDrive*")) if system == "darwin" else []
    order = (("onedrive", onedrive), ("icloud", icloud)) if system == "win32" else \
        (("icloud", icloud), ("onedrive", onedrive))
    for kind, paths in order:
        for p in paths:
            add(kind, p)
    return found


def chosen(data: Path, home: Path | None = None, env: dict | None = None, system: str | None = None) -> Cloud | None:
    """The folder this computer backs up to: the one the person chose, else the first detected."""
    picked = str(jsonfile.read_dict(data / "settings.json").get("cloud_backup_folder") or "")
    if picked:
        for c in detect(home, env, system):
            if str(c.root) == picked:
                return c
        return Cloud("folder", Path(picked))
    found = detect(home, env, system)
    return found[0] if found else None


def enabled(data: Path) -> bool:
    return bool(jsonfile.read_dict(data / "settings.json").get("cloud_backup", False))


def candidates(folder: Path) -> list[Path]:
    """Backups in a folder, newest first by the date inside them (a sync client may touch file times). A file that
    isn't a DualHealth backup is skipped."""
    out: list[tuple[float, Path]] = []
    try:
        names = [p for p in folder.glob("DualHealth-backup*.zip") if p.is_file()]
    except OSError:
        return []
    for p in names:
        try:
            out.append((inspect(p).created, p))
        except BadBackup:
            continue
    return [p for _t, p in sorted(out, reverse=True)]


def placeholders(folder: Path) -> list[Path]:
    """Mac iCloud files not on this computer yet: `.DualHealth-backup.zip.icloud` -> DualHealth-backup.zip."""
    try:
        return sorted(folder / p.name[1:-len(".icloud")] for p in folder.glob(".DualHealth-backup*.zip.icloud"))
    except OSError:
        return []


def download_placeholder(path: Path, wait_s: float = DOWNLOAD_WAIT_S, run=subprocess.run, sleep=time.sleep,
                         clock=time.monotonic) -> bool:
    """Ask iCloud for a file that is only a placeholder (`brctl download`) and wait for it. True once it is here."""
    hidden = path.with_name("." + path.name + ".icloud")
    try:
        run(["brctl", "download", str(path)], capture_output=True, timeout=20)
        if not path.exists():
            run(["brctl", "download", str(hidden)], capture_output=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return False
    end = clock() + wait_s
    while clock() < end:
        if path.is_file():
            return True
        sleep(0.5)
    return path.is_file()


def find_backup(folder: Path, wait_s: float = DOWNLOAD_WAIT_S, **kw) -> tuple[Path | None, bool]:
    """(newest backup in the folder, still downloading). A placeholder is downloaded first, up to wait_s."""
    pending = [p for p in placeholders(folder) if not p.exists()]
    for p in pending:
        download_placeholder(p, wait_s, **kw)
    found = candidates(folder)
    still = any(not p.exists() for p in placeholders(folder))
    return (found[0] if found else None), (still and not found)


# ------------------------------------------------------------------------------------------------ writing to the cloud
def write_cloud(data: Path, cloud: Cloud | None = None, now: float | None = None) -> Path:
    """The snapshot into the cloud folder. A different computer's snapshot already there is kept under another name
    (not overwritten): the newest still wins on restore, but nothing is lost. Raises OSError."""
    cloud = cloud or chosen(data)
    if cloud is None or not cloud.root.is_dir():
        raise FileNotFoundError("no cloud folder")
    dest = cloud.folder / ZIP_NAME
    if dest.is_file():
        try:
            if inspect(dest).install_id != install_id(data):
                os.replace(dest, cloud.folder / OTHER_NAME)
        except BadBackup:
            pass
    build(data, dest, now)
    return dest


def note_last(data: Path, now: float | None = None) -> None:
    s = jsonfile.read_dict(data / "settings.json")
    s["cloud_backup_last"] = now if now is not None else time.time()
    jsonfile.write_dict(data / "settings.json", s)


_busy = threading.Lock()


def after_daily_backup(data: Path, wait: bool = False, now: float | None = None) -> threading.Thread | None:
    """Called right after the daily backup by whoever made it. Off by default: then this does nothing at all. On: the
    snapshot is written on a worker thread. Never raises and never blocks the caller (wait=True is for tests)."""
    try:
        if not enabled(data):
            return None
    except Exception:  # noqa: BLE001
        return None

    def work() -> None:
        if not _busy.acquire(blocking=False):
            return
        try:
            write_cloud(data, now=now)
            note_last(data, now)
        except Exception:  # noqa: BLE001 - a backup that can't be made is tried again tomorrow, never an error
            pass
        finally:
            _busy.release()

    t = threading.Thread(target=work, name="dualhealth-snapshot", daemon=True)
    t.start()
    if wait:
        t.join()
    return t


# ------------------------------------------------------------------------------------------------ a new computer
def is_empty(data: Path) -> bool:
    """No history yet: nothing to lose by restoring (and the only time the app offers it by itself). A session or a
    battery run that has only just begun (the controller connected a moment ago) is not history: recorded minutes and
    events are."""
    f = data / HISTORY
    if not f.is_file():
        return True
    try:
        db = sqlite3.connect(f"file:{f}?mode=ro", uri=True, timeout=5)
        try:
            for table in ("minutes", "events"):
                try:
                    if db.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone():  # noqa: S608 - fixed names
                        return False
                except sqlite3.OperationalError:  # no such table: a fresh file
                    continue
        finally:
            db.close()
    except sqlite3.Error:
        return False
    return True


def offer(data: Path, home: Path | None = None, env: dict | None = None, system: str | None = None
          ) -> tuple[Path, Manifest] | None:
    """On a computer with no history: a backup from ANOTHER install in a cloud folder, if there is one, and it has not
    been offered before. Looks only at folders that exist (the one chosen, or those detected). Nothing is changed."""
    settings = jsonfile.read_dict(data / "settings.json")
    if settings.get("restore_offered") or not is_empty(data):
        return None
    clouds = detect(home, env, system)
    picked = str(settings.get("cloud_backup_folder") or "")
    if picked and all(str(c.root) != picked for c in clouds):
        clouds.append(Cloud("folder", Path(picked)))
    mine = install_id(data)
    best: tuple[Path, Manifest] | None = None
    for c in clouds:
        for p in candidates(c.folder):
            try:
                m = inspect(p)
            except BadBackup:
                continue
            if m.install_id != mine and (best is None or m.created > best[1].created):
                best = (p, m)
    return best


def mark_offered(data: Path) -> None:
    s = jsonfile.read_dict(data / "settings.json")
    s["restore_offered"] = True
    jsonfile.write_dict(data / "settings.json", s)
