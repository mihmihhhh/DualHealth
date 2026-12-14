"""Controller light profiles evidence (PROJECT_NOTES §32.18): `demo --light-profiles-record MP4` (canvas-only film
cycling the presets and modes, the engine driving every frame exactly as the app will) and
`demo --light-profiles-shots DIR` (player-LED presets x brightness levels, one labelled sheet). Both print the
model's triangle count and the viewer's frame rate per light state (static must be ~0 fps, animated = the profile's
send rate)."""

from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtWidgets import QApplication

from dualsense_health.lights.profiles import PRESETS, LightProfile, frame_rate_hint, with_mode

FACE_CAM = ((0.0, 0.2, 0.17), (0.0, 0.005, 0.0))  # whole face: lightbar, player LEDs, mute (= demo_lights mute_front)
LED_CAM = ((0.0, 0.07, 0.035), (0.0, 0.022, -0.016))  # = demo_lights player_leds_macro
PURPLE = LightProfile().with_(name="purple", lightbar={"colours": [[140, 0, 255]]})


def _mode_reel() -> list[tuple[str, LightProfile, float]]:
    reel = [(n, p, 2.6 if p.lightbar.mode != "cycle" else 4.0) for n, p in PRESETS.items()]
    for mode, kw in (("breathe", {"speed": 0.5, "floor": 0.05}), ("pulse", {"speed": 1.0}),
                     ("blink", {"speed": 2.0, "duty": 0.5}),
                     ("cycle", {"colours": [[140, 0, 255], [0, 200, 255], [255, 0, 120]], "speed": 0.4}),
                     ("fade_out", {"speed": 0.6})):
        reel.append((f"purple {mode}", with_mode(PURPLE, mode).with_(lightbar=kw), 2.6))
    reel.append(("LED sweep", PURPLE.with_(player_leds={"mode": "sweep", "speed": 0.8}), 2.6))
    reel.append(("LED blink", PURPLE.with_(player_leds={"mode": "blink", "mask": 0b11111, "speed": 2.0}), 2.0))
    for b in ("high", "medium", "low"):
        reel.append((f"LEDs {b}", PURPLE.with_(player_leds={"mode": "all_on", "brightness": b}), 1.3))
    reel.append(("mute pulse", PURPLE.with_(mute_led="pulse"), 2.4))
    return reel


def _open(app: QApplication, size: tuple[int, int]):
    from .demo import DemoWindow, js, wait

    win = DemoWindow(run_sim=False)
    win.resize(*size)
    win.show()
    v = win.view
    if not wait(app, 60, lambda: v.is_ready):
        print("viewer never became ready", flush=True)
        return None, None
    v.set_idle(False)
    tris = js(v, app, "JSON.stringify((() => { let t = 0; dsh._debug.model.traverse((o) => { if (o.isMesh) "
                      "t += (o.geometry.index ? o.geometry.index.count : o.geometry.attributes.position.count) / 3; });"
                      " return Math.round(t); })())")
    print(f"model triangles: {tris}", flush=True)
    return win, v


def _fps(app, v, profile, seconds: float, win) -> dict:
    from .demo import js, wait

    win.set_light_profile(profile)
    wait(app, 0.6)
    js(v, app, "JSON.stringify(dsh.stats(true))")
    wait(app, seconds)
    s = json.loads(js(v, app, "JSON.stringify(dsh.stats(false))") or "{}")
    return {"profile": profile.name, "mode": profile.lightbar.mode, "send_hz": frame_rate_hint(profile),
            "fps": s.get("fps"), "frames": s.get("frames"), "seconds": s.get("seconds")}


def run_profiles_record(app: QApplication, out_mp4: Path, size: tuple[int, int] = (1024, 640)) -> int:
    import base64
    import shutil
    import subprocess

    from .demo import _REC_START, _dispose, js, wait

    win, v = _open(app, size)
    if win is None:
        return 1
    pos, target = FACE_CAM
    v.run("camera", pos=list(pos), target=list(target))
    # perf first (no recorder running: it reads every frame back and would skew the numbers)
    perf = [_fps(app, v, PRESETS["ps5_default"], 3.0, win), _fps(app, v, PRESETS["charging"], 4.0, win),
            _fps(app, v, PRESETS["sunset"], 4.0, win), _fps(app, v, PRESETS["pairing"], 4.0, win),
            _fps(app, v, PRESETS["low_battery"], 4.0, win)]
    for p in perf:
        print(f"perf {p['profile']:>12} {p['mode']:>8}: send {p['send_hz']:>4} Hz -> viewer {p['fps']} fps "
              f"({p['frames']} frames / {p['seconds']} s)", flush=True)
    win.set_light_profile(PRESETS["stealth"])
    wait(app, 0.8)
    js(v, app, "JSON.stringify(dsh.frameStats(true))")
    mime = js(v, app, _REC_START)
    reel = _mode_reel()
    for name, prof, secs in reel:
        win.set_light_profile(prof.with_(name=name.replace(" ", "_")[:64]))
        js(v, app, f"window.__lbl && (window.__lbl.textContent = {json.dumps(name)}); 1")
        wait(app, secs)
    fs = json.loads(js(v, app, "JSON.stringify(dsh.frameStats(true))") or "{}")
    js(v, app, "window.__rec.stop(); 1")
    wait(app, 30, lambda: bool(js(v, app, "window.__vid ? 1 : 0", 2.0)))
    n = int(js(v, app, "window.__vid.length") or 0)
    parts = [js(v, app, f"window.__vid.slice({i}, {i + 4_000_000})", 20.0) or "" for i in range(0, n, 4_000_000)]
    raw = base64.b64decode("".join(parts))
    _dispose(app, win)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    webm = out_mp4.with_suffix(".webm")
    webm.write_bytes(raw)
    print(f"recorded {len(raw) / 1e6:.1f} MB {mime}; {fs.get('fpsWhileAnimating')} fps while animating, "
          f"p99 {fs.get('p99')} ms, dropped {fs.get('dropped')}", flush=True)
    meta = {"mime": mime, "frame_stats": fs, "perf": perf,
            "reel": [{"name": n_, "seconds": s_, "profile": p_.to_dict()} for n_, p_, s_ in reel]}
    out_mp4.with_suffix(".json").write_text(json.dumps(meta, indent=1))
    ff = shutil.which("ffmpeg")
    if not ff:
        print("ffmpeg not found: kept", webm, flush=True)
        return 0
    r = subprocess.run([ff, "-y", "-loglevel", "error", "-i", str(webm), "-vf", "fps=60", "-c:v", "libx264",
                        "-pix_fmt", "yuv420p", "-crf", "18", "-preset", "medium", "-movflags", "+faststart",
                        str(out_mp4)], capture_output=True, text=True)
    if r.returncode != 0:
        print("ffmpeg failed:", r.stderr[-400:], flush=True)
        return 1
    webm.unlink()
    print("saved", out_mp4, flush=True)
    return 0


def run_profiles_shots(app: QApplication, outdir: Path) -> int:
    """Player-LED presets (Player 1-4, all on, off) at high, plus Player 4 / all on at medium and low."""
    from .demo import _dispose, contact_sheet, snap, wait

    outdir.mkdir(parents=True, exist_ok=True)
    win, v = _open(app, (900, 560))
    if win is None:
        return 1
    pos, target = LED_CAM
    v.run("camera", pos=list(pos), target=list(target))
    base = PRESETS["focus"].with_(lightbar={"brightness": 0.6})
    shots: list[tuple[str, LightProfile]] = []
    for n in (1, 2, 3, 4):
        shots.append((f"p{n}_player{n}_high", base.with_(player_leds={"mode": "player", "player": n})))
    shots.append(("p5_all_on_high", base.with_(player_leds={"mode": "all_on"})))
    shots.append(("p6_off", base.with_(player_leds={"mode": "off"})))
    for b in ("medium", "low"):
        shots.append((f"b_player4_{b}", base.with_(player_leds={"mode": "player", "player": 4, "brightness": b})))
        shots.append((f"b_all_on_{b}", base.with_(player_leds={"mode": "all_on", "brightness": b})))
    paths = []
    for name, prof in shots:
        win.set_light_profile(prof)
        wait(app, 0.9)  # static profile: one payload, then the 220 ms LED fade settles
        p = outdir / f"{name}.png"
        if snap(v, app, 900, 560, p, "#0b0c0f"):
            paths.append(p)
    _dispose(app, win)
    contact_sheet(paths, outdir / "player_leds_sheet.png", cols=4, thumb_w=400)
    print("saved", outdir / "player_leds_sheet.png", flush=True)
    return 0 if len(paths) == len(shots) else 1
