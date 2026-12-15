"""Does the Overview remember its colour, light and camera view across a restart? (round 4)

    uv run python tools/overview_restart_check.py [out_dir]

Runs the app twice on a scratch data folder: run 1 picks a colour, moves the light and flies to a view; run 2 starts
fresh and reports what came back (the settings file, the swatch, the light and view the 3D page is actually on) and saves
a shot. Exit code 1 when anything differs.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def run_child(phase: str, data: str, out: str) -> dict:
    env = {**os.environ, "DSH_DATA_DIR": data, "DSH_SILENT": "1", "QT_QPA_PLATFORM": "cocoa", "DSH_WAVE_ENGAGE_S": "5"}
    r = subprocess.run([sys.executable, __file__, "--child", phase, out], env=env, capture_output=True, text=True,
                       timeout=120)
    lines = [ln for ln in r.stdout.splitlines() if ln.startswith("RESULT ")]
    return json.loads(lines[-1][7:]) if lines else {"error": r.stderr[-400:]}


def child(phase: str, out: str) -> None:
    import time

    from PySide6.QtWidgets import QApplication

    import dualsense_health.ui.view3d.widget  # noqa: F401
    from dualsense_health.monitor import settings
    from dualsense_health.ui import theme
    from dualsense_health.ui.main_window import MainWindow

    app = QApplication([])
    theme.apply(app, "dark")
    win = MainWindow(simulate="offset")
    win.resize(1280, 820)
    win.show()

    def pump(s: float) -> None:
        end = time.monotonic() + s
        while time.monotonic() < end:
            app.processEvents()
            time.sleep(0.005)

    pump(12)
    hero, view = win.hero, win.hero.view
    probe: dict = {}

    def ask(js: str, key: str) -> None:
        view.page().runJavaScript(js, 0, lambda r: probe.__setitem__(key, r))

    if phase == "set":
        hero.set_colourway("cosmic_red")
        view.set_studio_light(azimuth=-30.0, elevation=40.0)
        view.set_preset("left_grip")
        pump(3)
    else:
        ask("JSON.stringify(dsh.studioLight())", "light_js")
        ask("JSON.stringify(dsh.colourwayStats())", "colour_js")
        ask("JSON.stringify(dsh.camera ? dsh.camera() : null)", "camera_js")
        pump(2)
        win.grab().save(str(Path(out) / "restart-run2.png"))
    res = {"phase": phase, "settings": {k: settings.load().get(k) for k in ("controller_colour", "studio_light", "camera_view")},
           "swatch": hero.swatches.current, "controls_current": hero.controls.current if hero.controls else None,
           "controls_light": hero.controls.light if hero.controls else None, "probe": probe}
    print("RESULT " + json.dumps(res), flush=True)
    os._exit(0)


if __name__ == "__main__":
    if "--child" in sys.argv:
        child(sys.argv[sys.argv.index("--child") + 1], sys.argv[-1])
        raise SystemExit
    out = sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp(prefix="dsh-restart-")
    Path(out).mkdir(parents=True, exist_ok=True)
    data = tempfile.mkdtemp(prefix="dsh-restart-data-")
    a, b = run_child("set", data, out), run_child("read", data, out)
    print(json.dumps({"run1": a, "run2": b}, indent=1))
    ok = (b.get("swatch") == "cosmic_red" and b.get("controls_current") == "left_grip"
          and (b.get("settings") or {}).get("studio_light", {}).get("azimuth") == -30.0
          and b.get("controls_light") == "custom")
    print("PERSISTS" if ok else "DIFFERS")
    raise SystemExit(0 if ok else 1)
