"""Lights v5 + studio light evidence (PROJECT_NOTES §32.9): `demo --lights-shots DIR`.

Same cameras and payloads for any viewer version, so a run before and after a change gives exact before/after
pairs. Studio-light shots are skipped on a viewer without `set_studio_light` (the "before" run)."""

from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtWidgets import QApplication

from dualsense_health.protocol.output_report import OutputState
from dualsense_health.ui.view3d.state import build_payload

LIGHT_CAMS: dict[str, tuple[tuple[float, float, float], tuple[float, float, float]]] = {
    "lb_front": ((0.0, 0.165, 0.125), (0.0, 0.016, -0.022)),  # both lightbars, the player's eye (photo 16)
    "lb_corner": ((-0.075, 0.085, 0.01), (-0.03, 0.019, -0.036)),  # = feedback create_corner
    "mute_macro": ((0.03, 0.07, 0.07), (0.0, 0.017, 0.008)),
    "hero": ((0.112, 0.16, 0.218), (0.0, -0.006, 0.003)),  # the "studio" camera preset, 25 % closer
    "player_leds_macro": ((0.0, 0.07, 0.035), (0.0, 0.022, -0.016)),
    "mute_front": ((0.0, 0.2, 0.17), (0.0, 0.005, 0.0)),  # whole face: mute vs lightbar vs LEDs (photo 11)
}
PURPLE = (140, 0, 255)
BLUE = (0, 0, 255)
SHEET_COLOURWAYS = ("white", "midnight_black", "sterling_silver", "anniversary_30th")


def run_lights_shots(app: QApplication, outdir: Path) -> int:
    from .demo import DemoWindow, _dispose, colourway_sheet, js, simulate, snap, wait

    outdir.mkdir(parents=True, exist_ok=True)
    win = DemoWindow(theme="dark", run_sim=False)
    errors: list[str] = []
    page_log = win.view.page()._log

    def log(m: str) -> None:
        if m.startswith("js ") and ("Error" in m or "Warning" in m):
            errors.append(m)
        page_log(m)

    win.view.page()._log = log
    win.show()
    v = win.view
    if not wait(app, 60, lambda: v.is_ready):
        print("viewer never became ready", flush=True)
        return 1
    v.set_idle(False)
    studio = hasattr(v, "set_studio_light")
    W, H = 1200, 800
    rest, _ = simulate(25.0)

    def push(lightbar=BLUE, leds=0b00100, mute=1) -> None:
        v.push(build_payload(rest, OutputState(lightbar=lightbar, player_leds=leds, mute_led=mute), theme="dark"))

    def cam(name: str) -> None:
        pos, target = LIGHT_CAMS[name]
        v.run("camera", pos=list(pos), target=list(target))
        wait(app, 0.35)

    def shot(name: str, w: int = W, h: int = H) -> Path:
        p = outdir / f"{name}.png"
        snap(v, app, w, h, p, "#000000")
        return p

    def colourway(name: str) -> None:
        v.set_colourway(name, instant=True)
        wait(app, 0.7)

    if studio:
        v.set_studio_light(preset="studio")
        wait(app, 0.8)
    # 1. lightbar on white, purple + blue
    colourway("white")
    for cname, col in (("purple", PURPLE), ("blue", BLUE)):
        push(lightbar=col, leds=0b00100, mute=0)
        wait(app, 0.6)
        for c in ("lb_front", "lb_corner"):
            cam(c)
            shot(f"lightbar_{cname}_{c}_white")
    # 2. mute on white + Midnight Black (+ the whole face for relative levels)
    for cw in ("white", "midnight_black"):
        colourway(cw)
        push(lightbar=BLUE, leds=0b00100, mute=1)
        wait(app, 0.6)
        cam("mute_macro")
        shot(f"mute_on_{cw}")
        cam("mute_front")
        shot(f"face_lights_{cw}")
    # 3. player LEDs (three lit) on white + black
    for cw in ("white", "midnight_black"):
        colourway(cw)
        push(lightbar=BLUE, leds=0b01110, mute=0)
        wait(app, 0.6)
        cam("player_leds_macro")
        shot(f"player_leds_{cw}")
    # 4. lighting presets across colourways (hero camera)
    push(lightbar=BLUE, leds=0b00100, mute=0)
    presets = ("studio", "dramatic", "soft", "top") if studio else ("current",)
    rows = []
    for cw in SHEET_COLOURWAYS:
        colourway(cw)
        for pr in presets:
            if studio:
                v.set_studio_light(preset=pr)
                wait(app, 0.9)
            cam("hero")
            wait(app, 0.2)
            rows.append((f"{cw} · {pr}", [shot(f"preset_{cw}_{pr}", 900, 600)]))
    colourway_sheet(rows, outdir / "presets_sheet.jpg", cols=len(presets), cell_w=400)
    if studio:
        v.set_studio_light(preset="studio")
        wait(app, 0.5)
    colourway("white")
    if studio:  # the env re-bake a light change costs (CPU submit + GPU, synchronised with a 1-px readPixels)
        cost = js(v, app, """(() => { const st = dsh._debug.studio, r = dsh._debug.renderer, gl = r.getContext();
          const px = new Uint8Array(4), ms = [];
          for (let i = 0; i < 25; i++) { const t0 = performance.now(); st.bake();
            gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, px); ms.push(performance.now() - t0); }
          ms.sort((a, b) => a - b);
          return JSON.stringify({ n: ms.length, median_ms: +ms[12].toFixed(2), p90_ms: +ms[22].toFixed(2),
                                  max_ms: +ms[24].toFixed(2) }); })()""")
        (outdir / "bake_cost.json").write_text(cost or "null")
        print("bake cost:", cost, flush=True)
    (outdir / "js_errors.json").write_text(json.dumps(errors))
    _dispose(app, win)
    print("lights shots done; js errors/warnings:", len(errors), flush=True)
    return 1 if errors else 0


# an Option-drag driven inside the page (synthetic pointer events on the canvas, one per animation frame), so the
# recording shows exactly what a user's drag does: the orb appears, the light follows with the drag ease
_DRAG_JS = """window.__dragDemo = (ms, ax, ay) => new Promise((done) => {
  const c = document.querySelector("canvas"), r = c.getBoundingClientRect();
  const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
  const ev = (type, x, y) => c.dispatchEvent(new PointerEvent(type, { altKey: true, button: 0, buttons: 1,
    clientX: x, clientY: y, pointerId: 7, bubbles: true, cancelable: true }));
  ev("pointerdown", cx, cy);
  const t0 = performance.now();
  const step = () => {
    const t = Math.min(1, (performance.now() - t0) / ms);
    const x = cx + ax * Math.sin(2 * Math.PI * t), y = cy - ay * Math.sin(Math.PI * t);
    ev("pointermove", x, y);
    if (t < 1) requestAnimationFrame(step); else { ev("pointerup", x, y); done(1); }
  };
  requestAnimationFrame(step);
}); 1"""


def run_lights_record(app: QApplication, out_mp4: Path, size: tuple[int, int] = (1024, 640)) -> int:
    """Canvas-only film of the v5 lights + the studio light: lightbar colour change, player-LED fades, mute on +
    pulse, an Option-drag of the light (orb visible), the presets (L), then Midnight Black with a second drag."""
    import base64
    import shutil
    import subprocess

    from .demo import _REC_START, DemoWindow, _dispose, js, simulate, wait

    win = DemoWindow(run_sim=False)
    win.resize(*size)
    win.show()
    v = win.view
    if not wait(app, 60, lambda: v.is_ready):
        print("viewer never became ready", flush=True)
        return 1
    v.set_idle(False)
    rest, _ = simulate(25.0)

    def push(lightbar=BLUE, leds=0b00100, mute=1) -> None:
        v.push(build_payload(rest, OutputState(lightbar=lightbar, player_leds=leds, mute_led=mute), theme="dark"))

    pos, target = LIGHT_CAMS["hero"]
    v.run("camera", pos=list(pos), target=list(target))
    v.set_studio_light(preset="studio", instant=True)
    push()
    wait(app, 1.0)
    js(v, app, _DRAG_JS)
    js(v, app, "JSON.stringify(dsh.frameStats(true))")
    mime = js(v, app, _REC_START)
    wait(app, 1.5)
    push(lightbar=PURPLE, leds=0b01110, mute=1)          # colour + LED fades
    wait(app, 1.8)
    push(lightbar=PURPLE, leds=0b01110, mute=2)          # mute pulse
    wait(app, 3.4)
    js(v, app, "window.__dragDemo(5200, 330, 150).then(() => window.__dragDone = 1); 1")
    wait(app, 9, lambda: bool(js(v, app, "window.__dragDone ? 1 : 0", 2.0)))
    wait(app, 0.8)
    for name in ("dramatic", "soft", "top", "studio"):
        win.set_studio_light(name)
        wait(app, 1.6)
    win.set_colourway("midnight_black")
    push(lightbar=BLUE, leds=0b00100, mute=1)
    wait(app, 1.2)
    js(v, app, "window.__dragDone = 0; window.__dragDemo(4000, -280, 120).then(() => window.__dragDone = 1); 1")
    wait(app, 7, lambda: bool(js(v, app, "window.__dragDone ? 1 : 0", 2.0)))
    wait(app, 1.2)
    fs = json.loads(js(v, app, "JSON.stringify(dsh.frameStats(true))") or "{}")
    info = json.loads(js(v, app, "JSON.stringify(dsh.info().studioBakes)") or "{}")
    js(v, app, "window.__rec.stop(); 1")
    wait(app, 20, lambda: bool(js(v, app, "window.__vid ? 1 : 0", 2.0)))
    n = int(js(v, app, "window.__vid.length") or 0)
    parts = [js(v, app, f"window.__vid.slice({i}, {i + 4_000_000})", 20.0) or "" for i in range(0, n, 4_000_000)]
    raw = base64.b64decode("".join(parts))
    _dispose(app, win)
    webm = out_mp4.with_suffix(".webm")
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    webm.write_bytes(raw)
    print(f"recorded {len(raw) / 1e6:.1f} MB {mime}; while recording: {fs.get('fpsWhileAnimating')} fps, "
          f"p99 {fs.get('p99')} ms, dropped {fs.get('dropped')}; env bakes {info}", flush=True)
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
    out_mp4.with_suffix(".json").write_text(json.dumps({"mime": mime, "frame_stats": fs, "env_bakes": info}, indent=1))
    print("saved", out_mp4, flush=True)
    return 0
