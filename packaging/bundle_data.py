"""What every packaged build (Windows, macOS) carries from the package folder: one list, so the two never drift.

The PyInstaller specs import this (they run it as plain Python); tests/test_bundle_macos.py and test_launch.py read it
too. No PyInstaller import here, so it also runs in a normal test.
"""

from __future__ import annotations

from pathlib import Path

# The 3D viewer loads these two; the other .glb files in assets/model are earlier versions kept for the 3D session.
MODELS_KEPT = {"dualsense.glb", "CREDITS.md"}
# Windows-only native files (the ViGEm client and the Windows libopus build): never shipped in a Mac bundle.
WINDOWS_ONLY_SUFFIXES = (".dll", ".exe")


def package_files(pkg: Path, skip_suffixes: tuple[str, ...] = ()) -> list[tuple[str, str]]:
    """Every non-Python file of the package (fonts, icons, the 3D viewer's web files, native/), same layout."""
    out = []
    for f in sorted(pkg.rglob("*")):
        if not f.is_file() or "__pycache__" in f.parts or f.suffix in (".py", ".pyc") or f.suffix in skip_suffixes:
            continue
        rel = f.relative_to(pkg)
        if rel.parts[:3] == ("ui", "assets", "model") and f.name not in MODELS_KEPT:
            continue
        out.append((str(f), str(Path("dualsense_health") / rel.parent)))
    return out


def not_a_demo(name: str) -> bool:
    return not name.startswith("dualsense_health.ui.view3d.demo")  # recording tools, not part of the app
