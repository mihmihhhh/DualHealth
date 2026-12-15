# PyInstaller spec: DualHealth for macOS, onedir, wrapped in DualHealth.app (PROJECT_NOTES: packaging, item 16).
# Build with tools/macos/build.sh (it runs: uv run --group packaging pyinstaller <this file>), then makes the .dmg.
#
# Flavours (the hook for DualHealth Lite, not built yet):
#     DSH_BUNDLE=full  (default)  the app with the 3D controller: QtWebEngine, the web viewer, the 2K model
#     DSH_BUNDLE=lite             no 3D view: drops QtWebEngine, QtWebChannel, the viewer's web files and the model.
#                                 The app's own 3D page must then show its "no 3D" state (Lite work, see
#                                 docs/RELEASE_MAC.md "DualHealth Lite"); the name/identifier below also change.
import os
import re
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).resolve().parents[1]
PKG = ROOT / "src" / "dualsense_health"
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "packaging"))
from bundle_data import WINDOWS_ONLY_SUFFIXES, not_a_demo, package_files  # noqa: E402 - the one list both OSes use
from collect_licenses import datas as licence_files  # noqa: E402 - every licence text the app must carry (§84)

VERSION = re.search(r'__version__ = "([^"]+)"', (PKG / "__init__.py").read_text(encoding="utf-8")).group(1)
FLAVOUR = os.environ.get("DSH_BUNDLE", "full")
assert FLAVOUR in ("full", "lite"), f"DSH_BUNDLE must be full or lite, not {FLAVOUR!r}"
LITE = FLAVOUR == "lite"
APP_NAME = "DualHealth Lite" if LITE else "DualHealth"
BUNDLE_ID = "app.dualhealth.DualHealthLite" if LITE else "app.dualhealth.DualHealth"
# What the bundle really needs, measured with `vtool -show-build` over its Mach-O files (tests/test_bundle_macos.py
# rechecks the number against the Info.plist). The Qt frameworks are built for macOS 14.
MIN_MACOS = "14.0"

# ------------------------------------------------------------------------------------------------ what goes in
# Qt modules the app never imports. Listing them keeps PyInstaller from pulling in their frameworks (Qt is most of
# the bundle's size). QtWebEngine* and QtWebChannel are the 3D viewer; QtPdf/QtQuick* come with WebEngine (kept).
UNUSED_QT = [
    "Qt3DAnimation", "Qt3DCore", "Qt3DExtras", "Qt3DInput", "Qt3DLogic", "Qt3DRender", "QtBluetooth", "QtCanvasPainter",
    "QtCharts", "QtConcurrent", "QtDataVisualization", "QtDBus", "QtDesigner", "QtGraphs", "QtGraphsWidgets",
    "QtHelp", "QtHttpServer", "QtLocation", "QtMultimedia", "QtMultimediaWidgets", "QtNetworkAuth", "QtNfc",
    "QtQuick3D", "QtRemoteObjects", "QtScxml", "QtSensors", "QtSerialBus", "QtSerialPort",
    "QtSpatialAudio", "QtSql", "QtStateMachine", "QtSvgWidgets", "QtTest", "QtTextToSpeech", "QtUiTools",
    "QtWebSockets", "QtWebView", "QtXml", "QtAxContainer",
]
WEB_QT = ["QtWebEngineCore", "QtWebEngineWidgets", "QtWebEngineQuick", "QtWebChannel", "QtQuickWidgets", "QtPdf",
          "QtPdfWidgets", "QtPositioning", "QtQml", "QtQuick", "QtOpenGL", "QtOpenGLWidgets"]
EXCLUDES = ["tkinter", "matplotlib", "IPython", "pytest", "pefile", "winreg"] + [f"PySide6.{m}" for m in UNUSED_QT]
if LITE:
    EXCLUDES += [f"PySide6.{m}" for m in WEB_QT]

NATIVE_SKIP = WINDOWS_ONLY_SUFFIXES  # ViGEmClient.dll, libopus-0.dll: Windows files; the Mac ships libopus.dylib below
LITE_SKIPPED_DIRS = (("ui", "view3d", "web"), ("ui", "assets", "model"))


def data_files():
    out = package_files(PKG, skip_suffixes=NATIVE_SKIP)
    if LITE:
        out = [(src, dest) for src, dest in out
               if not any(tuple(Path(src).relative_to(PKG).parts[:len(d)]) == d for d in LITE_SKIPPED_DIRS)]
    return out + licence_files()


def sdl2():
    """pysdl2-dll ships SDL2 as a framework, which PyInstaller's dynamic-lib collector skips: add the library itself
    as sdl2dll/dll/libSDL2.dylib, one of the names pysdl2 looks for in sdl2dll.get_dllpath() (the games check)."""
    import sdl2dll

    lib = Path(sdl2dll.get_dllpath()) / "SDL2.framework" / "Versions" / "A" / "SDL2"
    assert lib.is_file(), f"SDL2 not found in pysdl2-dll: {lib}"
    return [("sdl2dll/dll/libSDL2.dylib", str(lib.resolve()), "BINARY")]


def libopus():
    """libopus for the speaker over Bluetooth (BSD-3, text in native/LICENSE-opus.txt). Not on a stock Mac, so the app
    carries it: from DSH_LIBOPUS, else Homebrew (`brew install opus`). Found by haptics/bt_audio.py in native/."""
    for c in (os.environ.get("DSH_LIBOPUS"), "/opt/homebrew/lib/libopus.0.dylib", "/usr/local/lib/libopus.0.dylib"):
        if c and Path(c).resolve().is_file():
            return [(str(Path(c).resolve()), "dualsense_health/native")]
    print("WARNING: no libopus (brew install opus, or DSH_LIBOPUS=...): the speaker over Bluetooth will say so.")
    return []


a = Analysis(
    [str(Path(SPECPATH) / "dualhealth_entry.py")],
    pathex=[str(ROOT / "src")],
    binaries=libopus(),
    datas=data_files(),
    # pages, the tracker and the games checker are imported lazily (by role or by page): list them all.
    # The Mac-only parts (App Nap, theme, GameController check) use pyobjc, so unlike Windows it is bundled.
    hiddenimports=collect_submodules("dualsense_health", filter=not_a_demo)
    + ["sdl2", "sdl2dll", "hid", "objc", "Foundation", "AppKit", "GameController", "CoreFoundation"],
    excludes=EXCLUDES,
    noarchive=False,
)


# Qt frameworks and plug-ins PyInstaller's PySide6 hook collects whole (it follows the QML modules) that nothing the
# app uses links against. The app is widgets + the web view; see tests/test_bundle_macos.py for what must stay.
DROP_QT = re.compile(
    r"/Qt/lib/(Qt3D|QtQuick3D|QtCharts|QtGraphs|QtDataVisualization|QtLabs|QtMultimedia|QtLocation|QtQuickControls2|"
    r"QtQuickDialogs2|QtQuickTest|QtQuickTimeline|QtQuickEffects|QtQuickLayouts|QtQuickShapes|QtQuickTemplates2|"
    r"QtQuickVectorImage|QtQuickParticles|QtShaderTools|QtSensors|QtRemoteObjects|QtSql|QtTest|QtTextToSpeech|"
    r"QtWebSockets|QtWebView|QtXml|QtScxml|QtStateMachine|QtSerial|QtSpatialAudio|QtNfc|QtBluetooth|QtHelp|QtDesigner|"
    r"QtHttpServer|QtNetworkAuth|QtUiTools|QtVirtualKeyboard|QtQmlLocalStorage|QtQmlXmlListModel|QtQmlDesignSupport|"
    r"QtPositioningQuick|QtPdf|QtSvgWidgets|QtWebEngineQuick|QtMultimediaQuick|QtCanvasPainter|QtVectorGraphics|"
    r"QtConcurrent|QtQmlCore|QtQmlNetwork|QtQmlLocalStorage)"
    r"|/Qt/plugins/(qmltooling|position|multimedia|sqldrivers|renderers|geometryloaders|sceneparsers|"
    r"texttospeech|virtualkeyboard|designer|scxmldatamodel|sensors|canbus|assetimporters)/"
)


def lean(entry) -> bool:
    """Drop what Qt ships but a local app never reads: translations (the app has its own catalogs), QML modules,
    unused Qt frameworks (DROP_QT) and every Chromium UI locale but en-US (a page loaded from disk needs none)."""
    dest = entry[0].replace("\\", "/")
    # a SYMLINK entry (PyInstaller's top-level link to a library) names its target in entry[1]: drop it with its target
    if dest.lower().endswith(".dll"):  # e.g. sounddevice's Windows PortAudio: its Mac library stays
        return False
    if DROP_QT.search(dest) or (len(entry) > 2 and entry[2] == "SYMLINK" and DROP_QT.search(str(entry[1]))):
        return False
    if "/translations/" in dest and dest.endswith(".qm"):
        return False
    if "qtwebengine_locales/" in dest and not dest.endswith("en-US.pak"):
        return False
    if "/Qt/qml/" in dest:  # QML modules: the app is all widgets, QtWebEngine's pages are plain HTML
        return False
    return True


a.datas = [d for d in a.datas if lean(d)]
a.binaries = [b for b in a.binaries if lean(b)]
a.binaries += sdl2()
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="DualHealth",  # the executable inside the bundle: Contents/MacOS/DualHealth (login item, --tracker)
    console=False,  # a windowed app: no Terminal, also for --tracker at login
    upx=False,
    target_arch="arm64",  # the venv's Python is arm64 only (not universal2); build.sh reports the real arch
)
coll = COLLECT(exe, a.binaries, a.datas, name="DualHealth", upx=False)
app = BUNDLE(
    coll,
    name=f"{APP_NAME}.app",
    icon=str(ROOT / "packaging" / "macos" / "DualHealth.icns"),  # built by tools/make_app_icon.py
    bundle_identifier=BUNDLE_ID,
    version=VERSION,
    info_plist={
        "CFBundleName": APP_NAME,
        "CFBundleDisplayName": APP_NAME,
        "CFBundleExecutable": "DualHealth",
        "CFBundleShortVersionString": VERSION,
        "CFBundleVersion": VERSION,
        "CFBundlePackageType": "APPL",
        "LSMinimumSystemVersion": MIN_MACOS,
        "LSApplicationCategoryType": "public.app-category.utilities",
        "NSHighResolutionCapable": True,
        "NSSupportsAutomaticGraphicsSwitching": True,
        "NSHumanReadableCopyright": "Copyright (c) 2026 M. MIT License.",
        # Shown by macOS the first time DualHealth talks to a controller over Bluetooth. Plain words.
        "NSBluetoothAlwaysUsageDescription":
            "DualHealth talks to your DualSense controller over Bluetooth to read its sticks, buttons and battery.",
        "NSBluetoothPeripheralUsageDescription":
            "DualHealth talks to your DualSense controller over Bluetooth to read its sticks, buttons and battery.",
        # There is no Info.plist key for Input Monitoring: macOS asks by itself the first time an app reads a game
        # controller's reports (System Settings > Privacy & Security > Input Monitoring). Nothing is recorded:
        # DualHealth reads only the controller, never the keyboard or mouse.
    },
)
