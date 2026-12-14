# PyInstaller spec: DualHealth for Windows, onedir (WINDOWS_HANDOVER §6.2, PROJECT_NOTES §71).
# Build with tools/windows/build.ps1 (it runs: uv run --group packaging pyinstaller <this file>).
import re
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_dynamic_libs, collect_submodules
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo,
)

ROOT = Path(SPECPATH).resolve().parents[1]
PKG = ROOT / "src" / "dualsense_health"
sys.path.insert(0, str(ROOT / "tools"))
from collect_licenses import datas as licence_files  # noqa: E402 - every licence text the app must carry (§84)

sys.path.insert(0, str(ROOT / "packaging"))
from bundle_data import MODELS_KEPT, not_a_demo, package_files as _package_files  # noqa: E402,F401 - shared with macOS

VERSION = re.search(r'__version__ = "([^"]+)"', (PKG / "__init__.py").read_text(encoding="utf-8")).group(1)


def version_info():
    """Explorer ▸ Properties ▸ Details: name, version, copyright (the exe had none)."""
    nums = tuple(int(x) for x in (VERSION.split(".") + ["0"] * 4)[:4])
    strings = [StringStruct("CompanyName", "DualHealth"), StringStruct("FileDescription", "DualHealth"),
               StringStruct("FileVersion", VERSION), StringStruct("InternalName", "DualHealth"),
               StringStruct("LegalCopyright", "Copyright (c) 2026 M. MIT License."),
               StringStruct("OriginalFilename", "DualHealth.exe"), StringStruct("ProductName", "DualHealth"),
               StringStruct("ProductVersion", VERSION)]
    return VSVersionInfo(ffi=FixedFileInfo(filevers=nums, prodvers=nums),
                         kids=[StringFileInfo([StringTable("040904B0", strings)]),
                               VarFileInfo([VarStruct("Translation", [0x0409, 1200])])])


a = Analysis(
    [str(Path(SPECPATH) / "dualhealth_entry.py")],
    pathex=[str(ROOT / "src")],
    binaries=collect_dynamic_libs("sdl2dll"),  # SDL2.dll for the games check (pysdl2-dll)
    datas=_package_files(PKG) + licence_files(),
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
    version=version_info(),
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="DualHealth", upx=False)
