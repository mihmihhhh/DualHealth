"""DualSenseView3D: the live 3D DualSense (three.js in a QWebEngineView), fed over a QWebChannel.

Everything is served from the package by a private URL scheme (dsh3d://app/...): the HTML/JS, the vendored three.js,
the GLB (from ui/assets/model/) and Qt's own qwebchannel.js. Nothing touches the network or the disk cache.

Typical use (phase 3 wires this into the Overview page; see view3d/__init__.py for the integration notes):

    view = DualSenseView3D(theme="dark")
    view.failed.connect(lambda why: ...)            # WebGL/model problem -> show OrbitView instead
    hub.state.connect(lambda s: view.update_from(s, hub.output, hub.info.calibration if hub.info else None))
    hub.disconnected.connect(lambda _r: view.set_live(False))

The renderer only draws when something changes (see web/js/main.js), so a resting controller costs ~nothing.
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import QBuffer, QByteArray, QEvent, QFile, QIODevice, QObject, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QColor, QDesktopServices, QImage
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import (
    QWebEnginePage,
    QWebEngineProfile,
    QWebEngineSettings,
    QWebEngineUrlRequestJob,
    QWebEngineUrlScheme,
    QWebEngineUrlSchemeHandler,
)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QWidget

from ...i18n import mark
from . import MODEL_CREDIT_LINKS
from .state import StateAdapter, encode, rest_payload, studio_light_settings

SCHEME = b"dsh3d"
HOST = "app"
WEB_DIR = Path(__file__).resolve().parent / "web"
MODEL_PATH = Path(__file__).resolve().parents[1] / "assets" / "model" / "dualsense.glb"
COLOURWAY_DIR = WEB_DIR / "colourways"
DEFAULT_COLOURWAY = "white"


def _aa_param(antialias: bool | str) -> str:
    """True = canvas MSAA (the old path), False = none, "rt" = 4x MSAA render target + one copy (the default at 1x)."""
    if isinstance(antialias, str):
        if antialias not in ("rt", "1", "0"):
            raise ValueError(f"antialias must be a bool or 'rt', not {antialias!r}")
        return antialias
    return str(int(bool(antialias)))


# The official colourways in release order (PROJECT_NOTES §32.8); any other preset file sorts after them.
COLOURWAY_ORDER = ("white", "midnight_black", "cosmic_red", "starlight_blue", "galactic_purple", "nova_pink",
                   "sterling_silver", "volcanic_red", "cobalt_blue", "anniversary_30th")  # fmt: skip


def colourways() -> list[str]:
    """Colourway presets shipped in web/colourways/*.json (PROJECT_NOTES §32.5, §32.8): white (the default) first,
    then the official colourways in release order."""
    names = {p.stem for p in COLOURWAY_DIR.glob("*.json")}
    rank = {n: i for i, n in enumerate(COLOURWAY_ORDER)}
    return sorted(names, key=lambda n: (rank.get(n, len(rank)), n))
PRESETS = ("front", "back", "top", "left_grip", "right_grip", "sticks", "studio", "bottom", "side", "left_trigger",
           "right_trigger", "macro_buttons", "macro_sticks")  # fmt: skip
# the small set the Overview offers (the pill inside the view, js/camera.js VIEW_SET); "front" is home
VIEWS = ("front", "back", "top", "left_grip", "right_grip", "sticks")
HOME_VIEW = "front"
VIEW_LABELS = {"front": mark("Front"), "back": mark("Back"), "top": mark("Top"), "left_grip": mark("Left grip"),
               "right_grip": mark("Right grip"), "sticks": mark("Sticks"), "free": mark("Free view")}
BEHIND_FPS = 20  # frame cap while another app is in front but the window is visible (§95)
DISCARD_AFTER_MS = 5 * 60 * 1000  # AWAY this long: release the page and its GPU memory
STAGE_BG = {"dark": "#000000", "light": "#FFFFFF"}  # = ui/theme.py PALETTES[mode]["BG"] (a test holds them equal)

_MIME = {
    ".html": b"text/html",
    ".js": b"text/javascript",
    ".json": b"application/json",
    ".glb": b"model/gltf-binary",
    ".png": b"image/png",
    ".svg": b"image/svg+xml",
    ".css": b"text/css",
}


def register_scheme() -> bool:
    """Register dsh3d:// once. Qt wants this before the first QtWebEngine object exists (ideally before the
    QApplication); importing this module does it, so import view3d early. Safe to call again."""
    if QWebEngineUrlScheme.schemeByName(SCHEME).name() == SCHEME:
        return True
    s = QWebEngineUrlScheme(SCHEME)
    s.setSyntax(QWebEngineUrlScheme.Syntax.Host)
    s.setFlags(
        QWebEngineUrlScheme.Flag.SecureScheme
        | QWebEngineUrlScheme.Flag.LocalScheme
        | QWebEngineUrlScheme.Flag.LocalAccessAllowed
        | QWebEngineUrlScheme.Flag.CorsEnabled
        | QWebEngineUrlScheme.Flag.FetchApiAllowed
    )
    QWebEngineUrlScheme.registerScheme(s)
    return True


register_scheme()


def model_file() -> Path:
    """The model the viewer serves: the verified high-detail download when the user switched it on (hdmodel), else the
    one in the bundle (2K textures)."""
    from . import hdmodel

    return hdmodel.hd_path() if hdmodel.hd_wanted() else MODEL_PATH


def resolve(path: str) -> Path | None:
    """URL path → file, confined to web/ (plus the model). None for anything else (no traversal)."""
    if path == "/model/dualsense.glb":
        p = model_file()
        # dev/evidence only (demo.py before/after shots): serve another GLB from the model folder instead
        alt = os.environ.get("DUALSENSE3D_MODEL", "")
        if alt and path == "/model/dualsense.glb":
            q = MODEL_PATH.with_name(Path(alt).name)
            # fail CLOSED: an override that is not a .glb inside the model folder must never fall back to the
            # installed model (that silently rendered the wrong model as evidence, s29)
            return q if q.is_file() and q.suffix == ".glb" else None
        return p if p.is_file() else (MODEL_PATH if MODEL_PATH.is_file() else None)
    try:
        p = (WEB_DIR / path.lstrip("/")).resolve()
    except (OSError, ValueError):
        return None
    if not p.is_relative_to(WEB_DIR) or not p.is_file():
        return None
    return p


class _SchemeHandler(QWebEngineUrlSchemeHandler):
    def requestStarted(self, job: QWebEngineUrlRequestJob) -> None:  # noqa: N802
        url = job.requestUrl()
        path = url.path()
        if url.host() != HOST:
            job.fail(QWebEngineUrlRequestJob.Error.UrlNotFound)
            return
        if path == "/qwebchannel.js":  # ships inside Qt
            f = QFile(":/qtwebchannel/qwebchannel.js", job)
            if f.open(QIODevice.OpenModeFlag.ReadOnly):
                job.reply(b"text/javascript", f)
            else:
                job.fail(QWebEngineUrlRequestJob.Error.UrlNotFound)
            return
        p = resolve(path)
        if p is None:
            job.fail(QWebEngineUrlRequestJob.Error.UrlNotFound)
            return
        mime = _MIME.get(p.suffix.lower(), b"application/octet-stream")
        if p.stat().st_size > 1 << 20:  # big files (the GLB) stream from disk
            f = QFile(str(p), job)
            if not f.open(QIODevice.OpenModeFlag.ReadOnly):
                job.fail(QWebEngineUrlRequestJob.Error.RequestFailed)
                return
            job.reply(mime, f)
            return
        buf = QBuffer(job)
        buf.setData(QByteArray(p.read_bytes()))
        buf.open(QIODevice.OpenModeFlag.ReadOnly)
        job.reply(mime, buf)


_profile: QWebEngineProfile | None = None
_handler: _SchemeHandler | None = None


def _get_profile() -> QWebEngineProfile:
    """One private, off-the-record profile for every 3D view (no cookies, no disk cache)."""
    global _profile, _handler
    if _profile is None:
        from PySide6.QtCore import QCoreApplication

        # no storage name = off the record; owned by the application so it outlives every page (Qt warns otherwise)
        _profile = QWebEngineProfile(QCoreApplication.instance())
        _handler = _SchemeHandler(_profile)
        _profile.installUrlSchemeHandler(SCHEME, _handler)
    return _profile


class _Bridge(QObject):
    state = Signal(str)  # Python -> JS: payload JSON
    command = Signal(str)  # Python -> JS: {"cmd": ..., ...}
    event = Signal(str)  # JS -> Python (re-emitted on the view)

    @Slot(str)
    def jsEvent(self, msg: str) -> None:  # noqa: N802 - called from JS
        self.event.emit(msg)


class _Page(QWebEnginePage):
    def __init__(self, profile: QWebEngineProfile, parent: QObject, log: Callable[[str], None]) -> None:
        super().__init__(profile, parent)
        self._log = log

    def javaScriptConsoleMessage(self, level, message, line, source):  # noqa: N802
        if level != QWebEnginePage.JavaScriptConsoleMessageLevel.InfoMessageLevel:
            self._log(f"js {level.name}: {message} ({source.rsplit('/', 1)[-1]}:{line})")

    def acceptNavigationRequest(self, url, nav_type, is_main_frame):  # noqa: N802
        # the viewer never navigates anywhere else (no links, no drag-and-drop loads)
        return url.scheme() == SCHEME.decode() and url.host() == HOST


def available() -> tuple[bool, str]:
    """Cheap pre-check for the fallback decision (OrbitView). The final word is the view's ready/failed signal."""
    if os.environ.get("DSH_NO_3D") == "1":
        return False, "3D view turned off (DSH_NO_3D=1)"
    if not MODEL_PATH.is_file():
        return False, f"model missing: {MODEL_PATH.name}"
    if not (WEB_DIR / "viewer.html").is_file():
        return False, "viewer files missing"
    return True, ""


class DualSenseView3D(QWebEngineView):
    """The 3D controller. Transparent: whatever is behind it (the ambient stage) shows through."""

    ready = Signal(dict)  # model loaded and first frame drawn: {three, triangles, gpu, loadMs, fields, presets}
    failed = Signal(str)  # WebGL unavailable or the model failed to load -> use the 2D fallback
    jsEvent = Signal(dict)  # every other event from the page
    # the studio light moved: set_studio_light() or the user's Option-drag on the view (source "api" / "drag").
    # dict = studio_light_settings() keys + "source"; save it and hand it back with set_studio_light(**saved)
    studioLightChanged = Signal(dict)  # noqa: N815 (Qt signal naming)
    # the camera's preset ("front", ...) or "free" once a drag / zoom moved it
    viewChanged = Signal(str)  # noqa: N815
    # 0 = home framing .. 1 = zoomed right in (the UI around it steps back)
    zoomChanged = Signal(float)  # noqa: N815
    # a drag / fly-to / glide is running (the page's wave lines pause)
    movingChanged = Signal(bool)  # noqa: N815
    # the page came back after reload_model() (a different model file): `ready` is NOT emitted again for it
    reloaded = Signal(dict)

    def __init__(
        self,
        parent=None,
        *,
        theme: str = "dark",
        reduced_motion: bool | None = None,
        idle: bool = True,
        tilt: bool = True,
        auto_rotate: bool = False,
        antialias: bool | str | None = None,
        reveal: bool = False,
        clock_offset: float = 0.0,
        wave_epoch: float = 0.0,
        log: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(parent)
        if reduced_motion is None:
            reduced_motion = os.environ.get("DSH_REDUCED_MOTION") == "1"
        self.adapter = StateAdapter(theme=theme, tilt_enabled=tilt)
        self.is_ready = False
        self.info: dict[str, Any] = {}
        self._log = log or (lambda m: None)
        self._last_json: str | None = None
        self._paused = False
        self._away = False  # activity() says nobody can see the window (set_activity)
        self._throttled = False  # BEHIND another app: a lower frame cap (set_activity)
        self._discarded = False  # AWAY for long: the page and its GPU memory are released until the window is back
        self._discard_timer = QTimer(self, singleShot=True, interval=DISCARD_AFTER_MS)
        self._discard_timer.setTimerType(Qt.TimerType.VeryCoarseTimer)
        self._discard_timer.timeout.connect(self._discard)
        self._settings: dict[str, dict[str, Any]] = {}  # last value of each setting, replayed after a reload
        self._studio: dict[str, Any] = studio_light_settings()

        page = _Page(_get_profile(), self, self._log)
        # Opaque, in the stage's colour: the view sits UNDER the app's UI (so menus, the opening titles and the glass
        # draw over the controller), and the layer beneath a web view in that stacking order is an opaque base, not
        # the app's stage. The page paints the wave lines itself (web/js/bg.js).
        page.setBackgroundColor(QColor(STAGE_BG.get(theme, STAGE_BG["dark"])))
        s = page.settings()
        s.setAttribute(QWebEngineSettings.WebAttribute.WebGLEnabled, True)
        s.setAttribute(QWebEngineSettings.WebAttribute.Accelerated2dCanvasEnabled, True)
        s.setAttribute(QWebEngineSettings.WebAttribute.ShowScrollBars, False)
        s.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False)
        s.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, False)
        s.setAttribute(QWebEngineSettings.WebAttribute.PluginsEnabled, False)
        s.setAttribute(QWebEngineSettings.WebAttribute.PdfViewerEnabled, False)
        self.setPage(page)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.setStyleSheet("background: transparent")
        self.setAcceptDrops(False)

        self._bridge = _Bridge(self)
        self._bridge.event.connect(self._on_js_event)
        self._channel = QWebChannel(page)
        self._channel.registerObject("bridge", self._bridge)
        page.setWebChannel(self._channel)
        page.renderProcessTerminated.connect(self._on_crash)

        self._theme = theme
        # antialias None = auto: 4x MSAA render target at 1x, off on a Retina canvas (PROJECT_NOTES §32.5)
        q = (f"theme={theme}&rm={int(bool(reduced_motion))}&idle={int(idle)}&tilt={int(tilt)}"
             f"&autorotate={int(auto_rotate)}&reveal={int(bool(reveal))}&t0={clock_offset:.2f}&wt0={wave_epoch:.3f}"
             + ("" if antialias is None else f"&aa={_aa_param(antialias)}"))
        self._query = q
        self._reloading = False
        self.load(QUrl(f"dsh3d://{HOST}/viewer.html?{q}"))
        self._watched = None
        self.unstack()
        from .hdmodel import HdTextures

        HdTextures.instance().changed.connect(self.reload_model)  # the High-detail textures row (Settings)

    def reload_model(self) -> None:
        """Load the page again so it fetches the model that resolve() serves now (the high-detail textures were
        switched on or off). The camera, colourway, light and the rest come back by themselves (_settings)."""
        if not self.is_ready or self._reloading:
            return
        self._reloading = True
        self.is_ready = False
        self.load(QUrl(f"dsh3d://{HOST}/viewer.html?{self._query.replace('&reveal=1', '&reveal=0')}"))

    # ------------------------------------------------------------------------------------------- state
    def push(self, payload: dict[str, Any] | None) -> None:
        """Send one payload (dict from view3d.state). Identical payloads are dropped.

        Each payload goes out stamped with the time it was built ("t", ms, monotonic): the page interpolates sticks
        and triggers between samples on THEIR timeline, so bursts or gaps in the bridge never show as jerks."""
        if payload is None:
            return
        s = encode(payload)
        if s == self._last_json:
            return
        self._last_json = s
        if self.is_ready and not self._paused:
            self._bridge.state.emit(f'{s[:-1]},"t":{time.monotonic() * 1000:.1f}}}')

    def update_from(self, state, output=None, calibration=None, light_anim: bool | None = None) -> bool:
        """ControllerState (+ OutputState, MotionCalibration) → payload → page. True if something was sent.
        light_anim: True while a light profile animates (lights.profiles): the page shows each frame as-is."""
        if light_anim is not None:
            self.adapter.light_anim = bool(light_anim)
        p = self.adapter.feed(state, output, calibration=calibration)
        if p is None:
            return False
        self.push(p)
        return True

    def set_live(self, live: bool) -> None:
        """live=False: controller gone. Parts settle to rest, lights fade out."""
        if not live:
            self.adapter.reset()
            self.push(rest_payload(self.adapter.theme))

    # ------------------------------------------------------------------------------------------- commands
    def _cmd(self, cmd: str, remember: bool = True, **kw: Any) -> None:
        if remember:
            self._settings[cmd] = kw
        if self.is_ready:
            self._bridge.command.emit(json.dumps({"cmd": cmd, **kw}))

    def set_preset(self, name: str, animate: bool = True) -> None:
        """Camera preset with a 0.6 s eased fly-to: front (home), back, top, left_grip, right_grip, sticks (the
        Overview's set, VIEWS) and studio, bottom, side, left_trigger, right_trigger, macro_buttons, macro_sticks."""
        if name not in PRESETS:
            raise ValueError(f"unknown preset {name!r}")
        self._cmd("preset", remember=False, name=name, animate=animate)

    def unstack(self) -> None:
        """Let the widgets above this view be drawn above it. QtWebEngine marks its inner surface WA_AlwaysStackOnTop,
        which puts the page over EVERY sibling widget: the Overview's page menu opened underneath the controller. With
        the flag off the view stacks like any widget (verified on screen with QScreen.grabWindow). Re-applied when the
        page is ready, because the engine may recreate its surface."""
        for w in [self.focusProxy(), *self.findChildren(QWidget)]:
            if w is not None and w is not self:
                w.setAttribute(Qt.WidgetAttribute.WA_AlwaysStackOnTop, False)
        self.setAttribute(Qt.WidgetAttribute.WA_AlwaysStackOnTop, False)

    def reveal(self, seconds: float = 1.4) -> None:
        """The opening: a view made with reveal=True is invisible until this; then it eases in (opacity + a short glide
        of the camera). Without reveal=True it is a no-op."""
        self._cmd("reveal", remember=False, seconds=float(seconds))

    def fade_away(self, on: bool, seconds: float = 0.35) -> None:
        """Fade the controller out (on=True) or back in: the app calls it as the Overview is left / entered, and hides
        the view once the fade is done (a hidden view is paused)."""
        self._cmd("away", remember=False, on=bool(on), seconds=float(seconds))

    def set_frame(self, x: float, y: float, w: float, h: float, fill: float = 0.8, instant: bool = False) -> None:
        """Where the controller sits: centred in this rectangle (px of the view), filling `fill` of it. Used while the
        check results need the room; `set_frame_full()` puts it back centred in the whole view."""
        self._cmd("frame", x=float(x), y=float(y), w=float(w), h=float(h), fill=float(fill), instant=bool(instant))

    def set_frame_full(self, instant: bool = False, max_h: float = 0.0) -> None:
        """Centred in the whole view; `max_h` (px) caps the controller's height (0 = no cap)."""
        self._cmd("frame", full=True, instant=bool(instant), maxH=float(max_h))

    def reset_view(self) -> None:
        """Back to the straight front view (a 0.7 s eased fly-to)."""
        self._cmd("preset", remember=False, name=HOME_VIEW, animate=True, seconds=0.7)

    def set_theme(self, mode: str) -> None:
        self.adapter.theme = mode
        self._theme = mode
        self.page().setBackgroundColor(QColor(STAGE_BG.get(mode, STAGE_BG["dark"])))
        self._cmd("theme", mode=mode)

    def set_reduced_motion(self, on: bool) -> None:
        self._cmd("reducedMotion", on=on)

    def set_idle(self, on: bool) -> None:
        self._cmd("idle", on=on)

    def set_auto_rotate(self, on: bool) -> None:
        self._cmd("autoRotate", on=on)

    def set_tilt_enabled(self, on: bool) -> None:
        self.adapter.tilt_enabled = on
        self._cmd("tilt", on=on)

    def recenter_tilt(self) -> None:
        """The way the controller is held right now becomes 'level'."""
        self._cmd("recenterTilt", remember=False)

    def set_highlight(self, strength: float) -> None:
        """Test-mode tint on pressed parts (0 = off, the default: motion only)."""
        self._cmd("highlight", strength=float(strength))

    def set_max_fps(self, fps: int) -> None:
        """Cap for full-rate animation (default 60 = display rate). 30 roughly halves the active CPU cost
        (measured: PROJECT_NOTES §32.3); slow ambient motion is always 15 fps and a still view draws nothing."""
        self._cmd("maxFps", fps=int(fps))

    def set_mechanism(self, on: bool) -> None:
        """Reveal the adaptive-trigger mechanism: the motor arms (or zone markers when the model has no arms) and
        the zone scale, drawn through the shell. Off by default."""
        self._cmd("mechanism", on=on)

    def set_trigger_fx(self, on: bool) -> None:
        """Adaptive-trigger visuals (resistance band, break kick, buzz). On by default; they only show while an
        effect is active."""
        self._cmd("triggerFx", on=on)

    def set_credit(self, mode: str) -> None:
        """Model credit in the corner: "button" (default: a small i that opens the CC-BY credit), "line" (the short
        credit always visible) or "hidden" (only where the same credit is shown elsewhere, e.g. an About page)."""
        if mode not in ("button", "line", "hidden"):
            raise ValueError(f"unknown credit mode {mode!r}")
        self._cmd("credit", mode=mode)

    def set_colourway(self, colourway: str | dict[str, Any], instant: bool = False) -> None:
        """Switch the controller's colourway live: a preset name (web/colourways/<name>.json, see `colourways()`)
        or a preset dict with the same schema. Colours ease over ~0.3 s; new shader variants compile off-screen
        before the swap. Remembered across a page reload."""
        if isinstance(colourway, str):
            if colourway not in colourways():
                raise ValueError(f"unknown colourway {colourway!r} (have: {', '.join(colourways())})")
            self._cmd("colourway", name=colourway, instant=bool(instant))
        elif isinstance(colourway, dict):
            self._cmd("colourway", preset=colourway, instant=bool(instant))
        else:
            raise TypeError("colourway must be a preset name or a preset dict")

    def set_studio_light(
        self,
        azimuth: float | None = None,
        elevation: float | None = None,
        intensity: float | None = None,
        warmth: float | None = None,
        preset: str | None = None,
        instant: bool = False,
    ) -> dict[str, Any]:
        """Move the studio key light (PROJECT_NOTES §32.9): a preset ("studio" default, "dramatic", "soft", "top")
        and/or explicit values on top of it. Angles in degrees (azimuth 0 = from the player's side, +90 = from the
        right; elevation 5-90), intensity 0-2 (1 = the preset's level), warmth -1 cool .. +1 warm. Eases ~0.3 s
        (instant=True: no ease). The user can also Option/Alt-drag on the view; either way `studioLightChanged`
        reports the new settings and `studio_light()` returns them. Remembered across a page reload."""
        base = preset if preset is not None else self._studio.get("preset", "studio")
        if preset is None and all(v is None for v in (azimuth, elevation, intensity, warmth)):
            preset = base
        keys = ("azimuth", "elevation", "intensity", "warmth")
        cur = {} if preset is not None else {k: self._studio[k] for k in keys}
        given = {k: v for k, v in (("azimuth", azimuth), ("elevation", elevation), ("intensity", intensity),
                                   ("warmth", warmth)) if v is not None}
        s = studio_light_settings(preset=base, **{**cur, **given})
        self._studio = s
        self._cmd("studioLight", **s, instant=bool(instant))
        return dict(s)

    def studio_light(self) -> dict[str, Any]:
        """The studio light's current settings (after the last set_studio_light or the user's last drag)."""
        return dict(self._studio)

    def set_activity(self, level: str) -> None:
        """Follow ui/activity.py (§95). front: full rate. behind (visible, another app in front): the page keeps
        drawing but at BEHIND_FPS at most. away (minimised, hidden, covered, another Space): nothing is drawn and no
        state is pushed; after DISCARD_AFTER_MS the page and its WebGL memory are released altogether."""
        self._away = level == "away"
        if self._away:
            self.set_paused(True)
            self._discard_timer.start()
            return
        self._discard_timer.stop()
        throttle = level == "behind"
        if throttle != self._throttled:
            self._throttled = throttle
            self._apply_fps_cap()
        if self._discarded and self.isVisible():  # hidden on another page: it comes back when it is shown
            self._restore()
        if self.isVisible() and not self._minimised():
            self.set_paused(False)

    def _apply_fps_cap(self) -> None:
        fps = BEHIND_FPS if self._throttled else self._settings.get("maxFps", {}).get("fps", 60)
        self._cmd("maxFps", remember=False, fps=int(fps))
        self._cmd("calm", remember=False, on=self._throttled)  # the wave lines are a compositor animation: hold them

    def _discard(self) -> None:
        """Minimised or covered for minutes: free the renderer process (about 400 MB). Coming back reloads the page."""
        if not self._away or self._discarded or not self.is_ready:
            return
        self._discarded = True
        self.is_ready = False
        self.page().setLifecycleState(QWebEnginePage.LifecycleState.Discarded)
        self._log("3D view released while the window is away")

    def _restore(self) -> None:
        self._discarded = False
        self._reloading = True  # `reloaded`, not a second `ready`: the opening has long been played
        self.page().setLifecycleState(QWebEnginePage.LifecycleState.Active)
        self.load(QUrl(f"dsh3d://{HOST}/viewer.html?{self._query.replace('&reveal=1', '&reveal=0')}"))

    def set_paused(self, on: bool) -> None:
        self._paused = on
        self._cmd("paused", remember=False, on=on)
        if not on and self._last_json and self.is_ready:
            self._bridge.state.emit(self._last_json)  # catch up with what happened while hidden

    def run(self, cmd: str, **kw: Any) -> None:
        """Any page command (see web/js/main.js `command`), e.g. run('idleNow')."""
        self._cmd(cmd, remember=False, **kw)

    # ------------------------------------------------------------------------------------------- queries
    def snapshot(self, width: int, height: int, callback: Callable[[QImage], None]) -> None:
        """Render one frame at width×height (transparent background) and hand back a QImage."""

        def done(url: str | None) -> None:
            img = QImage()
            if url and url.startswith("data:image/png;base64,"):
                img.loadFromData(QByteArray.fromBase64(url.split(",", 1)[1].encode()), "PNG")
            callback(img)

        js = f"window.dsh && dsh.ready ? dsh.snapshot({int(width)}, {int(height)}) : null"
        self.page().runJavaScript(js, 0, done)

    def stats(self, callback: Callable[[dict], None], reset: bool = False) -> None:
        """Renderer counters since the last reset: frames, fps, avgRenderMs, drawCalls, triangles, ..."""
        js = f"window.dsh && dsh.ready ? JSON.stringify(dsh.stats({str(reset).lower()})) : null"
        self.page().runJavaScript(js, 0, lambda s: callback(json.loads(s) if s else {}))

    # ------------------------------------------------------------------------------------------- events
    def _on_js_event(self, msg: str) -> None:
        try:
            ev = json.loads(msg)
        except ValueError:
            return
        kind = ev.get("kind")
        if kind == "ready":
            self.is_ready = True
            self.info = ev
            for cmd, kw in self._settings.items():  # settings changed before the page was ready
                self._bridge.command.emit(json.dumps({"cmd": cmd, **kw}))
            if self._throttled:
                self._apply_fps_cap()
            if self._paused:
                self._bridge.command.emit(json.dumps({"cmd": "paused", "on": True}))
            elif self._last_json:
                self._bridge.state.emit(self._last_json)
            # compile the shipped colourways' shader variants in the background (no hitch on a first switch, §32.8)
            self._bridge.command.emit(json.dumps({"cmd": "colourwayPrepare", "names": colourways()}))
            self._log(f"3D ready: {ev.get('triangles')} tris, three r{ev.get('three')}, {ev.get('gpu')}, "
                      f"load {ev.get('loadMs')} ms")
            self.unstack()
            if self._reloading:
                self._reloading = False
                self.reloaded.emit(ev)
            else:
                self.ready.emit(ev)
        elif kind == "view":
            self.viewChanged.emit(str(ev.get("name", "free")))
        elif kind == "zoom":
            self.zoomChanged.emit(float(ev.get("level", 0.0)))
        elif kind == "moving":
            self.movingChanged.emit(bool(ev.get("on")))
        elif kind == "studioLight":
            try:
                s = studio_light_settings(**{k: ev.get(k) for k in ("azimuth", "elevation", "intensity", "warmth",
                                                                     "preset")})
            except (TypeError, ValueError):
                return
            self._studio = s
            if ev.get("source") == "drag":  # a reload restores where the user put it
                self._settings["studioLight"] = {**s, "instant": True}
            self.studioLightChanged.emit({**s, "source": ev.get("source", "api")})
            self.jsEvent.emit(ev)
        elif kind == "error":
            self._log(f"3D failed: {ev.get('code')}: {ev.get('message')}")
            self.failed.emit(f"{ev.get('code')}: {ev.get('message')}")
        elif kind == "openUrl":
            # the credit links; the page itself never navigates. Only the known credit URLs are opened.
            url = ev.get("url")
            if url in MODEL_CREDIT_LINKS.values():
                QDesktopServices.openUrl(QUrl(url))
            self.jsEvent.emit(ev)
        else:
            self.jsEvent.emit(ev)

    def _on_crash(self, status, code) -> None:
        if self._discarded:  # we released it ourselves: not a failure
            return
        self.is_ready = False
        self.failed.emit(f"renderer process ended ({status.name}, {code})")

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        self._watch_window()
        if self._discarded and not self._away:
            self._restore()
        if self._paused and not self._minimised() and not self._away:
            self.set_paused(False)

    def hideEvent(self, e) -> None:  # noqa: N802
        super().hideEvent(e)
        if not self._paused:
            self.set_paused(True)

    def _minimised(self) -> bool:
        w = self.window()
        return bool(w and w.windowState() & Qt.WindowState.WindowMinimized)

    def _watch_window(self) -> None:
        w = self.window()
        if w is not None and w is not self and w is not self._watched:
            if self._watched is not None:
                self._watched.removeEventFilter(self)
            w.installEventFilter(self)
            self._watched = w

    def eventFilter(self, obj, ev) -> bool:  # noqa: N802
        if obj is self._watched and ev.type() == QEvent.Type.WindowStateChange:
            want = self._away or self._minimised() or not self.isVisible()
            if want != self._paused:
                self.set_paused(want)
        return False


def gpu_surface_anchor(window):
    """A hidden 1x1 QQuickWidget on `window`, made before its first show so Qt prepares the window for GPU composition
    from the start and does not tear it down when this view arrives (main_window.prepare_3d_surface). Lives here, not in
    main_window, because Lite leaves this module (and QtQuickWidgets) out of its build. None without Qt Quick."""
    try:
        from PySide6.QtQuickWidgets import QQuickWidget
    except Exception:  # noqa: BLE001 - no Qt Quick: there is no 3D view to make room for either
        return None
    anchor = QQuickWidget(window)
    anchor.setObjectName("gpu_surface_anchor")
    anchor.setGeometry(0, 0, 1, 1)
    anchor.hide()
    return anchor


__all__ = [
    "COLOURWAY_DIR",
    "DEFAULT_COLOURWAY",
    "MODEL_PATH",
    "HOME_VIEW",
    "PRESETS",
    "STAGE_BG",
    "VIEWS",
    "VIEW_LABELS",
    "WEB_DIR",
    "DualSenseView3D",
    "available",
    "colourways",
    "register_scheme",
    "resolve",
]
