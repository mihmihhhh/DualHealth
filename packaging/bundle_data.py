"""What every packaged build (Windows, macOS; full and Lite) carries from the package folder: one list, so they never drift.

The PyInstaller specs import this (they run it as plain Python); tests/test_bundle_macos.py, test_launch.py and
test_lite_edition.py read it too. No PyInstaller import here, so it also runs in a normal test.

DualHealth Lite is the same code without the 3D controller: the build leaves out QtWebEngine, the viewer's web files, the
3D model and the two modules that need them (the viewer widget and the Overview's hero). The edition itself is the
`edition.txt` marker the build writes (dualsense_health/edition.py reads it).
"""

from __future__ import annotations

from pathlib import Path

# The 3D viewer loads these two; the other .glb files in assets/model are earlier versions kept for the 3D session.
MODELS_KEPT = {"dualsense.glb", "CREDITS.md"}
# Windows-only native files (the ViGEm client and the Windows libopus build): never shipped in a Mac bundle.
WINDOWS_ONLY_SUFFIXES = (".dll", ".exe")


# Lite: folders of the package it does not ship (relative to the package folder), the Qt modules only the 3D viewer
# needs, and the Python modules that import them (nothing else in Lite does: tests/test_lite_edition.py holds that).
LITE_SKIPPED_DIRS = (("ui", "view3d", "web"), ("ui", "assets", "model"))
WEB_QT = ("QtWebEngineCore", "QtWebEngineWidgets", "QtWebEngineQuick", "QtWebChannel", "QtQuickWidgets", "QtPdf",
          "QtPdfWidgets", "QtPositioning", "QtQml", "QtQuick", "QtOpenGL", "QtOpenGLWidgets")
LITE_PY_EXCLUDED = ("dualsense_health.ui.view3d.widget", "dualsense_health.ui.widgets.hero3d")


def qt_excludes(lite: bool) -> list[str]:
    """PySide6 modules the build must not pull in (Lite: the whole web stack). The full build's own list of unused Qt
    modules stays in the spec; this is what the edition adds."""
    return [f"PySide6.{m}" for m in WEB_QT] + list(LITE_PY_EXCLUDED) if lite else []


def hidden_import_ok(name: str, lite: bool) -> bool:
    """collect_submodules filter: the app's modules to bundle (the demos never; in Lite not the 3D ones)."""
    return not_a_demo(name) and not (lite and name in LITE_PY_EXCLUDED)


def edition_marker(build_dir: Path, lite: bool) -> tuple[str, str]:
    """Write edition.txt ("lite" / "full") into build_dir and return its (source, destination) for the data list."""
    build_dir.mkdir(parents=True, exist_ok=True)
    f = build_dir / "edition.txt"
    f.write_text("lite\n" if lite else "full\n", encoding="utf-8")
    return str(f), "dualsense_health"


def package_files(pkg: Path, skip_suffixes: tuple[str, ...] = (), lite: bool = False) -> list[tuple[str, str]]:
    """Every non-Python file of the package (fonts, icons, the 3D viewer's web files, native/), same layout. Lite:
    without the viewer's web files and the model. Each edition keeps only its own guide screenshots."""
    out = []
    for f in sorted(pkg.rglob("*")):
        if not f.is_file() or "__pycache__" in f.parts or f.suffix in (".py", ".pyc") or f.suffix in skip_suffixes:
            continue
        rel = f.relative_to(pkg)
        if rel.parts[:3] == ("ui", "assets", "model") and f.name not in MODELS_KEPT:
            continue
        if lite and any(rel.parts[: len(d)] == d for d in LITE_SKIPPED_DIRS):
            continue
        if rel.parts[:4] == ("ui", "assets", "guide", "full" if lite else "lite"):
            continue  # the guide's screenshots: each edition ships its own, not the other's
        out.append((str(f), str(Path("dualsense_health") / rel.parent)))
    return out


def not_a_demo(name: str) -> bool:
    return not name.startswith("dualsense_health.ui.view3d.demo")  # recording tools, not part of the app
