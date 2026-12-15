"""Every licence text the packaged app must carry, for the PyInstaller spec (§84).

    uv run python tools/collect_licenses.py        list what would be bundled, and anything missing

The spec calls `datas()`: [(source file, folder inside the app)], all under `licenses/`:
- DualHealth's own LICENSE, THIRD_PARTY_NOTICES.md and CREDITS.md;
- the LGPL-3.0 / GPL-3.0 texts in licenses/ (Qt's terms; PySide6's wheel ships only a commercial-licence note);
- each runtime dependency's licence files, from its installed package metadata (so they match the version built);
- Python's own licence, and PyInstaller's (its bootloader is in the .exe) when the packaging group is installed.
Files that already ship inside the package (libopus, fonts, three.js, the 3D model) are bundled with it.
"""

from __future__ import annotations

import importlib.metadata as md
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OWN = ("LICENSE", "THIRD_PARTY_NOTICES.md", "CREDITS.md")
TEXTS = ("LGPL-3.0.txt", "GPL-3.0.txt")
DEPENDENCIES = ("PySide6", "PySide6_Essentials", "PySide6_Addons", "shiboken6", "hidapi", "numpy", "sounddevice",
                "psutil", "pefile", "PySDL2", "pysdl2-dll")
OPTIONAL = ("pyinstaller",  # only installed with `uv sync --group packaging`
            "pyobjc-core", "pyobjc-framework-Cocoa", "pyobjc-framework-GameController")  # macOS only
MARKS = ("licen", "copying", "notice", "readme-sdl")


def _dist_files(name: str) -> list[Path]:
    dist = md.distribution(name)
    out = []
    for f in dist.files or []:
        low = str(f).lower()
        if ".dist-info" in low and any(m in low for m in MARKS):
            p = Path(dist.locate_file(f))
            if p.is_file():
                out.append(p)
    return out


def datas() -> list[tuple[str, str]]:
    out = [(str(ROOT / f), "licenses") for f in OWN]
    out += [(str(ROOT / "licenses" / f), "licenses") for f in TEXTS]
    for name in DEPENDENCIES + OPTIONAL:
        try:
            files = _dist_files(name)
        except md.PackageNotFoundError:
            if name in OPTIONAL:
                continue
            raise
        for p in files:
            rel = p.relative_to(next(a for a in p.parents if a.name.endswith(".dist-info")))
            out.append((str(p), str(Path("licenses") / name / rel.parent)))
    py = Path(sys.base_prefix) / "LICENSE.txt"
    if py.is_file():
        out.append((str(py), str(Path("licenses") / "Python")))
    return out


def missing() -> list[str]:
    """What should be there and isn't (a dependency with no licence file is worth a look)."""
    gone = [f for f in OWN if not (ROOT / f).is_file()] + [f for f in TEXTS if not (ROOT / "licenses" / f).is_file()]
    for name in DEPENDENCIES:
        try:
            if not _dist_files(name):
                gone.append(f"{name}: no licence file in its package")
        except md.PackageNotFoundError:
            gone.append(f"{name}: not installed")
    return gone


if __name__ == "__main__":
    for src, dest in datas():
        print(f"{dest:40} {Path(src).name}")
    gaps = missing()
    print("\nmissing:", ", ".join(gaps) if gaps else "nothing")
    sys.exit(1 if gaps else 0)
