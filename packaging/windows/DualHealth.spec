# PyInstaller spec: DualHealth for Windows, onedir (WINDOWS_HANDOVER §6.2, PROJECT_NOTES §71).
# Build with tools/windows/build.ps1 (it runs: uv run --group packaging pyinstaller <this file>).
from pathlib import Path

from PyInstaller.utils.hooks import collect_dynamic_libs, collect_submodules

ROOT = Path(SPECPATH).resolve().parents[1]
PKG = ROOT / "src" / "dualsense_health"

# The 3D viewer loads these two; the other .glb files in assets/model are earlier versions kept for the 3D session.
MODELS_KEPT = {"dualsense.glb", "dualsense_sdf_v0.glb", "CREDITS.md"}


def package_files():
    """Every non-Python file of the package (fonts, icons, the 3D viewer's web files, native/), same layout."""
    out = []
    for f in sorted(PKG.rglob("*")):
        if not f.is_file() or "__pycache__" in f.parts or f.suffix in (".py", ".pyc"):
            continue
        rel = f.relative_to(PKG)
        if rel.parts[:3] == ("ui", "assets", "model") and f.name not in MODELS_KEPT:
            continue
        out.append((str(f), str(Path("dualsense_health") / rel.parent)))
    return out


def not_a_demo(name: str) -> bool:
    return not name.startswith("dualsense_health.ui.view3d.demo")  # recording tools, not part of the app


a = Analysis(
    [str(Path(SPECPATH) / "dualhealth_entry.py")],
    pathex=[str(ROOT / "src")],
    binaries=collect_dynamic_libs("sdl2dll"),  # SDL2.dll for the games check (pysdl2-dll)
    datas=package_files(),
    # pages, the tracker and the games checker are imported lazily (by role or by page): list them all
    hiddenimports=collect_submodules("dualsense_health", filter=not_a_demo) + ["sdl2", "sdl2dll", "hid"],
    excludes=["tkinter", "matplotlib", "IPython", "pytest", "AppKit", "Foundation", "GameController", "objc"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="DualHealth",
    console=False,  # a windowed app: no console window, also for --tracker at login
    icon=str(PKG / "ui" / "assets" / "brand" / "app_icon.ico"),  # built by tools/make_app_icon.py
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="DualHealth", upx=False)
