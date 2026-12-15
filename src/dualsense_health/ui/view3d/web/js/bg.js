// The page's own background: the app's stage colour and its slow wave lines (the PS3 menu's ribbon), centred in the window
// behind the controller. The same ribbon as every other page (ui/waves.py, ui/ambient.py draw it there in Qt).
//
// Why here and not behind the view: the 3D view sits UNDER the app's UI (so the menus, the opening titles and the glass
// are drawn over the controller), and in that stacking order the layer under a web view is an opaque base, not the app's
// stage. So the page brings its own.
//
// How it moves at the display rate and stays cheap: each layer of lines is drawn ONCE into a canvas (on load / resize /
// theme) whose pattern repeats every PERIOD px, and the motion is a Web Animations `transform` of that finished layer:
// the compositor slides a texture one sub-pixel step per display frame, with no JS, no raster and no WebGL per frame.
// Two layers (different periods, speeds and directions) cross each other slowly, so the ribbon shimmers instead of
// scrolling rigidly. It holds still while the camera moves (every frame is the controller's), while the page is hidden,
// while nobody is there (the app says "engaged": a presented web frame costs ~0.65 % of a core per frame per second), and
// with reduced motion (one still frame).
const SPEED = 9; // px per second of the first layer (the second runs a little slower, the other way) = ui/waves.py
// The opening whip (ui/waves.py clock()): the shared wave clock runs fast for the first second and eases down to the
// slow motion, clock(t) = t + EXTRA * (1 - e^(-t/TAU)). After ~12 TAU only a constant phase offset is left, so the
// compositor's linear animations below are exact from then on; the opening titles hand over to this page 4 s in.
const WHIP_PX = 320; // = waves.WHIP_PX
const WHIP_TAU = 0.45; // s = waves.WHIP_TAU
const WHIP_EXTRA_S = WHIP_PX / SPEED;
export function warp(ms) { // app clock ms -> phase ms
  const t = ms / 1000;
  return (t <= 0 ? t : t + WHIP_EXTRA_S * (1 - Math.exp(-t / WHIP_TAU))) * 1000;
}
const BAND = 0.56; // height of the wave band as a fraction of the window
const CENTRE = 0.5; // where its middle sits, as a fraction of the window's height: the same on every page (ui/waves.py)
const INK = { dark: [243, 244, 246], light: [11, 11, 12] }; // theme.TEXT
const ALPHA = { dark: { base: 0.07, spread: 0.012 }, light: { base: 0.036, spread: 0.006 } }; // = waves.ALPHA
const BG = { dark: "#000000", light: "#ffffff" }; // theme.BG
const LINES = 9;
// layer = which lines it holds, its period as a fraction of the window width, speed multiplier (sign = direction)
const LAYERS = [{ lines: [0, 2, 4, 6, 8], per: 0.5, speed: 1.0 }, { lines: [1, 3, 5, 7], per: 0.37, speed: -0.62 }];

export function initBackground({ theme, offsetS = 0, epochS = 0, reduced = () => false, paused = () => false }) {
  const host = document.getElementById("bg");
  // The app's wave clock (t = 0 at app start). The app passes the wall-clock moment of t = 0 (epochS) so the phase is
  // right whenever this page finishes loading (the opening titles draw the same lines in Qt and hand over to these ones
  // at the same phase); without it, offsetS = the app's clock when the page was created.
  const t0 = performance.now() - offsetS * 1000;
  const clockMs = () => (epochS > 0 ? Date.now() - epochS * 1000 : performance.now() - t0);
  let mode = theme(), w = 0, h = 0, centre = CENTRE, shown = false, running = false, engaged = true;
  const layers = LAYERS.map((spec) => {
    const canvas = document.createElement("canvas");
    canvas.className = "bgl";
    host.appendChild(canvas);
    return { spec, canvas, ctx: canvas.getContext("2d"), period: 1, anim: null };
  });

  function layout() {
    const bh = Math.ceil(h * BAND);
    host.style.height = bh + "px";
    host.style.top = Math.round(h * centre - bh / 2) + "px";
  }
  function drawLayer(L) { // the still pattern: thin lines, each a sum of two integer-cycle sines over PERIOD px
    const dpr = Math.min(window.devicePixelRatio || 1, 2), { canvas, ctx, spec } = L;
    L.period = Math.max(240, Math.round(w * spec.per));
    const bh = Math.ceil(h * BAND), cw = L.period * 3; // 3 periods: the window plus one to slide through
    canvas.width = Math.round(cw * dpr); canvas.height = Math.round(bh * dpr);
    canvas.style.width = cw + "px"; canvas.style.height = bh + "px";
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, cw, bh);
    const [r, g, b] = INK[mode], A = ALPHA[mode];
    ctx.lineWidth = 1;
    for (const k of spec.lines) {
      const amp = h * (0.03 + 0.0075 * k), ph = k * 0.62;
      ctx.beginPath();
      for (let s = 0; s <= cw; s += 8) {
        const u = (s / L.period) * 2 * Math.PI;
        const y = bh / 2 + (k - LINES / 2) * 3.2 + amp * Math.sin(u + ph) + amp * 0.45 * Math.sin(2 * u - ph * 1.7);
        if (s === 0) ctx.moveTo(s, y); else ctx.lineTo(s, y);
      }
      ctx.strokeStyle = `rgba(${r},${g},${b},${A.base + A.spread * Math.sin(k * 1.3)})`;
      ctx.stroke();
    }
  }
  function rebuild() { // (re)create the compositor animations for the current periods
    for (const L of layers) {
      if (L.anim) { L.anim.cancel(); L.anim = null; }
      const p = L.period, dir = Math.sign(L.spec.speed), dur = (p / (SPEED * Math.abs(L.spec.speed))) * 1000;
      const a = dir > 0 ? 0 : -p, b = dir > 0 ? -p : 0; // one period, then it repeats seamlessly
      L.canvas.style.transform = `translate3d(${a}px,0,0)`;
      if (typeof L.canvas.animate !== "function") continue;
      L.anim = L.canvas.animate([{ transform: `translate3d(${a}px,0,0)` }, { transform: `translate3d(${b}px,0,0)` }],
                                { duration: dur, iterations: Infinity, easing: "linear" });
      L.anim.currentTime = warp(reduced() ? 40000 : clockMs()) % dur;
      L.anim.pause();
    }
    sync();
  }
  function sync() { // play or hold, never schedule anything: the animations run on the compositor
    const go = shown && engaged && !paused() && !document.hidden && !reduced();
    if (go === running) return;
    running = go;
    for (const L of layers) if (L.anim) go ? L.anim.play() : L.anim.pause();
  }
  function draw() { for (const L of layers) drawLayer(L); layout(); rebuild(); }
  function size() { w = Math.max(1, window.innerWidth); h = Math.max(1, window.innerHeight); draw(); }
  let rt = 0;
  window.addEventListener("resize", () => { clearTimeout(rt); rt = setTimeout(() => { running = false; size(); }, 120); });
  document.addEventListener("visibilitychange", sync);
  size();
  return {
    setTheme(m) {
      m = m === "light" ? "light" : "dark";
      document.documentElement.style.setProperty("--bg", BG[m]);
      if (m !== mode) { mode = m; running = false; draw(); }
    },
    setCentre(cy) { centre = Math.max(0.2, Math.min(0.8, cy)); layout(); }, // (unused: the ribbon is centred in the window on every page)
    fadeIn(seconds) { // the lines appear (the opening titles hand over to them: `seconds` = how long the fade takes)
      if (seconds !== undefined) host.style.setProperty("--bgfade", Math.max(0.01, seconds) + "s"); // (a hand-off: at once)
      for (const L of layers) if (L.anim && !running && !reduced()) L.anim.currentTime = warp(clockMs()) % L.anim.effect.getTiming().duration;
      shown = true; host.classList.add("on"); sync(); // (re-phased to the app's clock just before it first plays)
    },
    setEngaged(on) { engaged = !!on; sync(); }, // the app: someone is there / nobody for a while
    pause() { sync(); }, resume() { sync(); }, // while the camera moves: every frame is the controller's
    redraw() { running = false; draw(); },
    get running() { return running; },
  };
}
