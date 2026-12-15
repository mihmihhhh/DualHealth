"""Does a game see one controller or two while the Xbox translator runs, with and without HidHide? (§89)

Hands off; USB or Bluetooth. This process (DualHealth's Python, on HidHide's allowed list once hiding) runs the
translator from the real DualSense. A *game stand-in* sees through a copy of Python under another name, so HidHide
treats it like any game. In each phase it counts what a game finds:
  - XInput pads (Xbox-only games),
  - DualSense HID devices it can open (DirectInput / raw-HID / native-DualSense games, Steam Input),
  - SDL game controllers with SDL's defaults (many engines; SDL reads a DualSense directly through HIDAPI).
Phases: translator off · on, no hiding · on, hidden · shown again. Scratch data folder; HidHide only if installed.

    uv run python tools/hidhide_need_check.py [scratch_dir]
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).parent))

VIEW = r'''
import ctypes, json, os, sys
sys.path[:0] = sys.argv[1:3]
out = {"image": sys.executable}
class XS(ctypes.Structure):
    _fields_ = [("pkt", ctypes.c_uint32), ("b", ctypes.c_uint16), ("lt", ctypes.c_uint8), ("rt", ctypes.c_uint8),
                ("lx", ctypes.c_int16), ("ly", ctypes.c_int16), ("rx", ctypes.c_int16), ("ry", ctypes.c_int16)]
xi = ctypes.WinDLL("xinput1_4")
out["xinput"] = sum(1 for i in range(4) if xi.XInputGetState(i, ctypes.byref(XS())) == 0)
import hid
ds = [d for d in hid.enumerate(0x054C, 0) if d["product_id"] in (0x0CE6, 0x0DF2) and d.get("usage") == 5]
opened = 0
for d in ds:
    try:
        h = hid.device(); h.open_path(d["path"]); h.close(); opened += 1
    except OSError:
        pass
out["dualsense_listed"], out["dualsense_opened"] = len(ds), opened
from dualsense_health.diagnostics.system_detect import _sdl
sdl2 = _sdl()
import time
for _ in range(20):
    sdl2.SDL_PumpEvents(); time.sleep(0.05)
names = []
for i in range(sdl2.SDL_NumJoysticks()):
    if sdl2.SDL_IsGameController(i):
        names.append((sdl2.SDL_GameControllerNameForIndex(i) or b"?").decode(errors="replace"))
out["sdl"] = names
sdl2.SDL_Quit()
print(json.dumps(out))
'''


def game_python(scratch: Path) -> Path:
    """A copy of the real interpreter under another folder: a program HidHide hasn't been told about."""
    import psutil

    real = Path(psutil.Process().exe()).parent
    dst = scratch / "game_stand_in"
    if not (dst / "python.exe").exists():
        shutil.copytree(real, dst, dirs_exist_ok=True)
    return dst / "python.exe"


def game_view(py: Path, scratch: Path) -> dict:
    script = scratch / "game_view.py"
    script.write_text(VIEW, encoding="utf-8")
    site = next(p for p in sys.path if p.endswith("site-packages"))
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "VIRTUAL_ENV", "SDL_"))}
    r = subprocess.run([str(py), "-I", str(script), str(ROOT / "src"), site], capture_output=True, text=True,
                       env=env, timeout=60, creationflags=0x08000000)
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"error": (r.stderr or r.stdout)[-400:]}


def main() -> int:
    from _bt_common import bt_session, say

    from dualsense_health.monitor import lease
    from dualsense_health.translator import hidhide
    from dualsense_health.translator.engine import Translator

    scratch = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.mkdtemp(prefix="hh_need_"))
    scratch.mkdir(parents=True, exist_ok=True)
    py = game_python(scratch)
    steam = any(p.name().lower() == "steam.exe" for p in __import__("psutil").process_iter())
    say(f"game stand-in: {py}; Steam running: {steam}; HidHide installed: {hidhide.installed()}")
    rows = []

    def phase(name: str) -> None:
        time.sleep(1.0)
        v = game_view(py, scratch)
        rows.append((name, v))
        say(f"{name:<22} {json.dumps(v)}")

    phase("translator off")
    lease.app_claims()
    cloak = None
    try:
        with bt_session(require_bt=False) as link:
            say(f"controller on {link.transport.name}")
            tr = Translator(send_rumble=lambda *_: None)
            from dualsense_health.protocol.input_report import ReportError, parse_input_report

            def feed(data: bytes) -> None:
                try:
                    tr.feed(parse_input_report(data))
                except ReportError:
                    pass

            link.on_report = feed
            tr.start()
            phase("on, not hidden")
            if hidhide.installed():
                cloak = hidhide.Cloak(data=scratch / "data")
                hid_ids = cloak.hide(hidhide.dualsense_ids())
                pend = hidhide.not_attached(hid_ids)
                say(f"hidden {hid_ids}; DualHealth still sees it: {hidhide.can_still_see()}; not attached: {pend}")
                phase("on, hidden")
                cloak.show()
                cloak = None
                phase("on, shown again")
            tr.stop()
    finally:
        if cloak is not None:
            cloak.show()
        lease.app_releases()
    phase("translator off again")

    say("\nWhat a game sees (XInput pads | DualSense it can open | SDL controllers):")
    for name, v in rows:
        if "error" in v:
            say(f"  {name:<22} ERROR {v['error']}")
            continue
        say(f"  {name:<22} {v['xinput']} | {v['dualsense_opened']} | {len(v['sdl'])} {v['sdl']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
