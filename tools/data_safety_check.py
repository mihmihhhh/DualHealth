"""WINDOWS_HANDOVER 7E: damage the saved files by hand and check the app brings them back (§59, §71).

Usage: uv run python tools/data_safety_check.py [--keep]     (--keep: leave the scratch folder to look at)

Always a NEW scratch data folder (never your real one; it refuses any other) and the simulator; silent, off-screen.
Each step is its own app process, like real restarts:
  1. make    the app runs on the simulator with settings, a registered controller and history; it closes tidily
             (history written, today's backup folder made)
  2. damage  settings.json, controllers.json and history.sqlite are overwritten with garbage
  3. reopen  the app starts again: every file must come back with its content, the damaged ones kept aside
Prints a table and exits 1 if anything didn't come back.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import dualsense_health  # noqa: F401  (UTF-8 output on Windows, §70)

SIM_MAC = "00:00:5E:00:53:01"  # the simulator's controller
NICK = "White pad (data safety check)"


def _guard(data: Path) -> None:
    if not data.name.startswith("dsh-safety-") or Path(tempfile.gettempdir()).resolve() not in data.resolve().parents:
        sys.exit(f"refusing to run on {data}: only a fresh scratch folder made by this tool")


def _counts(db: Path) -> dict[str, int]:
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        return {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("sessions", "minutes", "events")}
    finally:
        con.close()


def _run_app(seconds: float) -> None:
    from dualsense_health.sim.driver import AppDriver

    d = AppDriver("healthy", size=(1280, 820))
    d.wait_connected()
    d.pump(seconds)
    d.close()  # the tidy close: the recorder flushes its minute and the day's backup is made


def step_make(data: Path) -> dict:
    from dualsense_health.monitor import settings
    from dualsense_health.storage import registry

    settings.save("theme", "light")
    settings.save("music", False)
    settings.save("sound_volume", 0.37)
    registry.save(SIM_MAC, registry.Registration(model_code="CFI-ZCT1W", model_source="user", nickname=NICK,
                                                 registered=time.time()))
    _run_app(4.0)
    day = time.strftime("%Y-%m-%d")
    folder = data / "backups" / day
    return {"history": _counts(data / "history.sqlite"),
            "backup_folder": str(folder) if folder.is_dir() else None,
            "backup_files": sorted(p.name for p in folder.iterdir()) if folder.is_dir() else []}


def step_damage(data: Path) -> dict:
    (data / "settings.json").write_text('{"theme": "li', encoding="utf-8")  # cut off mid-write
    (data / "controllers.json").write_bytes(b"\x00" * 64)  # zeroed by a power cut
    with open(data / "history.sqlite", "r+b") as f:  # the header and the first pages overwritten
        f.write(os.urandom(8192))
    return {"damaged": ["settings.json", "controllers.json", "history.sqlite"]}


def step_reopen(data: Path) -> dict:
    _run_app(2.0)
    from dualsense_health.monitor import settings
    from dualsense_health.storage import registry

    cfg = settings.load()
    reg = registry.get(SIM_MAC)
    return {"settings": {k: cfg.get(k) for k in ("theme", "music", "sound_volume")},
            "nickname": reg.nickname if reg else None,
            "history": _counts(data / "history.sqlite"),
            "kept_aside": sorted(p.name for p in data.iterdir() if ".corrupt-" in p.name)}


STEPS = {"make": step_make, "damage": step_damage, "reopen": step_reopen}


def child(step: str) -> None:
    data = Path(os.environ["DSH_DATA_DIR"])
    _guard(data)
    print(json.dumps(STEPS[step](data)))


def main() -> int:
    data = Path(tempfile.mkdtemp(prefix="dsh-safety-"))
    env = {**os.environ, "DSH_DATA_DIR": str(data), "DSH_SILENT": "1", "QT_QPA_PLATFORM": "offscreen"}
    print(f"scratch data folder: {data}")
    out = {}
    for step in STEPS:
        r = subprocess.run([sys.executable, __file__, "--step", step], env=env, capture_output=True, text=True,
                           encoding="utf-8", timeout=180)
        if r.returncode:
            print(r.stdout, r.stderr)
            return 1
        out[step] = json.loads(r.stdout.strip().splitlines()[-1])
        print(f"{step}: {json.dumps(out[step], ensure_ascii=False)}")
    made, back = out["make"], out["reopen"]
    checks = [
        ("daily backup folder made", bool(made["backup_folder"]) and "history.sqlite" in made["backup_files"]),
        ("backup holds settings.json + controllers.json",
         {"settings.json", "controllers.json"} <= set(made["backup_files"])),
        ("settings came back (theme, music, volume)",
         back["settings"] == {"theme": "light", "music": False, "sound_volume": 0.37}),
        ("registered controller came back", back["nickname"] == NICK),
        ("history came back from the backup", back["history"]["minutes"] >= made["history"]["minutes"] > 0
         and back["history"]["sessions"] >= made["history"]["sessions"]),
        ("damaged files kept aside, never deleted",
         all(any(k.startswith(n) for k in back["kept_aside"]) for n in ("settings.json", "controllers.json",
                                                                        "history.sqlite"))),
    ]
    print()
    for name, ok in checks:
        print(f"  {'✓' if ok else '✗'} {name}")
    good = all(ok for _n, ok in checks)
    if good and "--keep" not in sys.argv:
        shutil.rmtree(data, ignore_errors=True)  # a clean pass leaves nothing behind; a failure keeps it to look at
    return 0 if good else 1


if __name__ == "__main__":
    if "--step" in sys.argv:
        child(sys.argv[sys.argv.index("--step") + 1])
    else:
        sys.exit(main())
