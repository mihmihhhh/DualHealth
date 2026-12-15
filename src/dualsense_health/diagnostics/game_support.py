"""Will this game work with a DualSense? (§45) A prediction from the game's own files, never by running or changing it.

Games reach controllers through a handful of libraries, and which ones a game ships with or links against says a lot:

    native     works with a DualSense as-is: PlayStation's own PC library (libScePad, PlayStation Studios ports),
               SDL 2.0.14+ or SDL 3 bundled, macOS GameController.framework, Microsoft GameInput (DualSense support
               since its v2: haptics, later gyro; triggers only if the game added them), or the game names the
               DualSense itself
    steam      Steam Input API: Steam translates any controller for it (glyphs, triggers via Steam)
    xinput     Xbox-only (XInput): needs a translator (Steam Input when launched from Steam, DSX, DS4Windows)
    dinput     DirectInput / raw HID: the controller is seen, but buttons are often mapped oddly

Limits, said plainly: a game can load its input library at runtime under any name, and a launcher folder may hold
several programs, so the verdict is "likely", with the evidence shown. Read-only: files are opened, never changed.
"""

from __future__ import annotations

import importlib.util
import mmap
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from ..i18n import mark, tr

MAX_FILES = 400  # a big game folder: enough to find the input libraries, never a multi-minute scan
MAX_DEPTH = 5
SCAN_BYTES = 256 * 1024 * 1024  # per file, for the text search (a 2 GB pack file is data, not code)
BINARY_SUFFIXES = {".exe", ".dll", ".dylib", ".so"}

XINPUT_DLLS = {"xinput1_1.dll", "xinput1_2.dll", "xinput1_3.dll", "xinput1_4.dll", "xinput9_1_0.dll"}
DINPUT_DLLS = {"dinput.dll", "dinput8.dll"}
SDL_FILES = {"sdl2.dll": 2, "sdl3.dll": 3, "libsdl2-2.0.0.dylib": 2, "libsdl3.0.dylib": 3, "libsdl2.dylib": 2,
             "libsdl3.dylib": 3, "libsdl2-2.0.so.0": 2, "libsdl3.so.0": 3}
MARKERS = {  # text inside binaries
    b"libScePad": "scepad", b"scePadOpen": "scepad", b"ScePad": "scepad",
    b"DualSense": "dualsense", b"PS5 Controller": "dualsense",
    b"ISteamInput": "steam_input", b"SteamInput0": "steam_input",
    b"Windows.Gaming.Input": "wgi", b"GameInputCreate": "gameinput",
    b"GCExtendedGamepad": "gcframework", b"GCController": "gcframework",
}
# Files that ship inside games but aren't the game's controller code (found on the owner's real games, §90): the
# Steamworks SDK names the DualSense and Steam Input in *every* Steam game; built-in browsers use controller APIs for
# web pages; anti-cheat, crash reporters and online SDKs aren't the game. Only "is it a Steam game" is taken from them.
NOT_THE_GAME = {
    "steam_api.dll", "steam_api64.dll", "libsteam_api.dylib", "libsteam_api.so", "steamworks.net.dll",
    "steamworks_x64.dll", "steamworks.dll",
    "com.rlabrecque.steamworks.net.dll", "facepunch.steamworks.win64.dll", "facepunch.steamworks.win32.dll",
    "libcef.dll", "awesomium.dll", "cefsharp.dll", "cefsharp.core.dll", "cefsharp.core.runtime.dll",
    "eossdk-win64-shipping.dll", "eossdk-win32-shipping.dll", "unitycrashhandler64.exe", "unitycrashhandler32.exe",
    "crashreportclient.exe", "crashpad_handler.exe", "start_protected_game.exe", "easyanticheat_eos_setup.exe",
    "easyanticheat_setup.exe",
}
NOT_THE_GAME_DIRS = {"easyanticheat", "battleye", "_commonredist", "redist", "redistributables", "directx"}
SEALED_MIN_BYTES = 8 * 1024 * 1024  # a main program this big that can't be read is encrypted (store copy protection)
_SDL_VERSION = re.compile(rb"SDL[_ ]?(?:version|Version)?[^0-9]{0,8}(2\.\d{1,2}\.\d{1,2}|3\.\d{1,2}\.\d{1,2})")


@dataclass
class Report:
    path: str
    verdict: str = "unknown"  # native | steam | xinput | dinput | unknown
    title: str = ""
    detail: str = ""
    tip: str = ""
    evidence: list[str] = field(default_factory=list)
    files_scanned: int = 0
    found: set[str] = field(default_factory=set)
    sdl_version: tuple[int, ...] | None = None
    translator: str = ""  # Windows: needed | not_needed | optional | unknown (see _advice)
    hidhide: str = ""  # Windows: not_needed | if_translator_on | maybe | needed | unknown
    advice: str = ""  # Windows: the two answers in words

    def to_dict(self) -> dict:
        return {"path": self.path, "verdict": self.verdict, "title": self.title, "detail": self.detail,
                "tip": self.tip, "evidence": self.evidence, "files_scanned": self.files_scanned,
                "translator": self.translator, "hidhide": self.hidhide, "advice": self.advice}


# ------------------------------------------------------------------------------------------------ collect
def _binaries(root: Path) -> list[Path]:
    if root.is_file():
        return [root]
    out: list[Path] = []
    base = len(root.parts)
    for p in sorted(root.rglob("*")):
        if len(out) >= MAX_FILES:
            break
        if len(p.parts) - base > MAX_DEPTH or not p.is_file() or p.is_symlink():
            continue
        name = p.name.lower()
        is_mac_exec = "/Contents/MacOS/" in str(p) or ".framework/" in str(p)
        if p.suffix.lower() in BINARY_SUFFIXES or name in SDL_FILES or is_mac_exec:
            if ".framework/" in str(p) and ("/Headers/" in str(p) or "/Resources/" in str(p) or "/_CodeSignature/"
                                            in str(p)):
                continue  # a framework's headers and resources aren't programs
            out.append(p)
    return out


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


_HAVE_PEFILE = importlib.util.find_spec("pefile") is not None  # without importing it


def _pe_imports(path: Path) -> set[str] | None:
    """Imported DLL names (lower case) of a Windows program/library; None when it isn't one."""
    try:
        import pefile
    except ImportError:
        return None
    try:
        pe = pefile.PE(str(path), fast_load=True)
    except Exception:  # noqa: BLE001 - not a PE, unreadable (pefile raises a bare Exception for that), truncated
        return None
    try:
        pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"],
                                               pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT"]])
        names = {e.dll.decode(errors="replace").lower() for e in getattr(pe, "DIRECTORY_ENTRY_IMPORT", [])}
        names |= {e.dll.decode(errors="replace").lower() for e in getattr(pe, "DIRECTORY_ENTRY_DELAY_IMPORT", [])}
        return names
    except Exception:  # noqa: BLE001 - a damaged or packed file: no imports, keep scanning the rest
        return set()
    finally:
        pe.close()


def _macho_links(path: Path) -> set[str]:
    if sys.platform != "darwin":
        return set()
    try:
        out = subprocess.run(["otool", "-L", str(path)], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return set()
    return {line.strip().split(" (")[0].lower() for line in out.splitlines()[1:] if line.strip()}


def _sdl_major(path: Path) -> int | None:
    """2 or 3 when this file is an SDL library (Windows/Linux file names, or a Mac SDL2/SDL3 framework binary)."""
    name = path.name.lower()
    if name in SDL_FILES:
        return SDL_FILES[name]
    if name in ("sdl2", "sdl3") and ".framework/" in str(path):
        return int(name[-1])
    return None


def _sdl_version(path: Path) -> tuple[int, ...] | None:
    """The library's own version: Windows version resource, or a Mac framework's Info.plist."""
    if path.suffix.lower() == ".dll":
        try:
            import pefile

            pe = pefile.PE(str(path), fast_load=True)
            pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_RESOURCE"]])
            fixed = getattr(pe, "VS_FIXEDFILEINFO", None)
            pe.close()
            if fixed:
                ms, ls = fixed[0].FileVersionMS, fixed[0].FileVersionLS
                return ms >> 16, ms & 0xFFFF, ls >> 16
        except Exception:  # noqa: BLE001 - fall back to the text search
            return None
    if ".framework/" in str(path):
        import plistlib

        for plist in (path.parent / "Resources" / "Info.plist", path.parent / "Info.plist"):
            try:
                v = plistlib.loads(plist.read_bytes()).get("CFBundleShortVersionString", "")
                return tuple(int(x) for x in v.split(".")[:3])
            except (OSError, ValueError, plistlib.InvalidFileException):
                continue
    return None


def _strings(path: Path) -> tuple[set[str], tuple[int, ...] | None]:
    """Search the file in place (memory-mapped, nothing copied): a 1 GB game binary costs a page-cache read."""
    found: set[str] = set()
    version = None
    try:
        with open(path, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m:
            end = min(len(m), SCAN_BYTES)
            for needle, key in MARKERS.items():
                if key not in found and m.find(needle, 0, end) != -1:
                    found.add(key)
            if _sdl_major(path):
                mv = _SDL_VERSION.search(m, 0, end)
                if mv:
                    version = tuple(int(x) for x in mv.group(1).split(b"."))
    except (OSError, ValueError):  # empty or unreadable file
        pass
    return found, version


# ------------------------------------------------------------------------------------------------ judge
def scan(path: str | Path) -> Report:
    root = Path(path).expanduser()
    rep = Report(str(root))
    parts = [x.lower() for x in root.parts]
    if "steamapps" in parts or (root.is_dir() and (root / "steam_appid.txt").exists()):
        rep.found.add("steam_game")
    if "xboxgames" in parts or "windowsapps" in parts or (root.is_dir() and (root / "MicrosoftGame.Config").exists()):
        rep.found.add("xbox_app")
    if not root.exists():
        rep.title, rep.detail = tr("Not found"), tr("That file or folder doesn't exist.")
        return rep
    files = _binaries(root)
    rep.files_scanned = len(files)
    for f in files:
        name = f.name.lower()
        major = _sdl_major(f)
        if major:
            rep.found.add(f"sdl{major}")
            v = _sdl_version(f)
            if v:
                rep.sdl_version = v
            rep.evidence.append(tr("bundles {name} {version}", name=f.name, version=".".join(map(str, v))) if v
                                else tr("bundles {name}", name=f.name))
        if name.startswith("libscepad") or name == "scepad.dll":
            rep.found.add("scepad")
            rep.evidence.append(tr("bundles {name} (PlayStation's own controller library)", name=f.name))
        if name in ("steam_api.dll", "steam_api64.dll", "libsteam_api.dylib", "libsteam_api.so"):
            rep.found.add("steam_game")
        inside = f.parent.relative_to(root).parts if root.is_dir() else ()  # folders above the game don't count
        if name in NOT_THE_GAME or NOT_THE_GAME_DIRS & {x.lower() for x in inside}:
            continue
        if name == "unity.inputsystem.dll":  # Unity's newer Input System has a DualSense layout
            rep.found.add("unity_input")
            rep.evidence.append(tr("uses Unity's Input System (knows the DualSense)"))
        if name.startswith("rewired_core") or name == "rewired_windows.dll":
            rep.found.add("rewired")
            rep.evidence.append(tr("uses Rewired (supports PlayStation controllers)"))
        imports = _pe_imports(f)
        if (imports is None and f.suffix.lower() == ".exe" and _HAVE_PEFILE and _size(f) >= SEALED_MIN_BYTES
                and not major):
            rep.found.add("sealed")
            rep.evidence.append(tr("{name} is encrypted (store copy protection): its controller code can't be read",
                                   name=f.name))
        if imports:
            if imports & XINPUT_DLLS:
                rep.found.add("xinput")
                rep.evidence.append(tr("{name} uses XInput ({dlls})", name=f.name,
                                       dlls=", ".join(sorted(imports & XINPUT_DLLS))))
            if imports & DINPUT_DLLS:
                rep.found.add("dinput")
                rep.evidence.append(tr("{name} uses DirectInput", name=f.name))
            if "gameinput.dll" in imports:
                rep.found.add("gameinput")
            if {"sdl2.dll", "sdl3.dll"} & imports:
                rep.found.add("sdl3" if "sdl3.dll" in imports else "sdl2")
        if not major and (f.suffix == "" or ".framework/" in str(f) or f.suffix == ".dylib"):
            links = _macho_links(f)
            if any("gamecontroller.framework" in x for x in links):
                rep.found.add("gcframework")
                rep.evidence.append(tr("{name} links Apple's GameController framework", name=f.name))
            if any("sdl3" in x for x in links):
                rep.found.add("sdl3")
            elif any("sdl2" in x for x in links):
                rep.found.add("sdl2")
        markers, version = _strings(f)
        if major:  # SDL itself names the DualSense and uses Apple's layer: that's SDL's support, not the game's own
            markers -= {"dualsense", "scepad", "gcframework", "wgi", "gameinput"}
        for key in markers - rep.found:
            label = {"dualsense": tr("{name} names the DualSense", name=f.name),
                     "scepad": tr("{name} calls PlayStation's pad library", name=f.name),
                     "steam_input": tr("{name} uses the Steam Input API", name=f.name),
                     "wgi": tr("{name} uses Windows.Gaming.Input", name=f.name),
                     "gameinput": tr("{name} uses Microsoft GameInput", name=f.name),
                     "gcframework": tr("{name} uses Apple's GameController", name=f.name)}.get(key)
            if label:
                rep.evidence.append(label)
        rep.found |= markers
        if version and rep.sdl_version is None:
            rep.sdl_version = version
            rep.evidence.append(tr("SDL {version}", version=".".join(map(str, version))))
    _verdict(rep)
    return rep


def _verdict(rep: Report) -> None:
    f = rep.found
    sdl_ok = "sdl3" in f or ("sdl2" in f and (rep.sdl_version is None or rep.sdl_version >= (2, 0, 14)))
    old_sdl = "sdl2" in f and rep.sdl_version is not None and rep.sdl_version < (2, 0, 14)
    if not rep.files_scanned:
        rep.verdict, rep.title = "unknown", tr("No programs found here")
        rep.detail = (tr("Point this at the game's install folder (or its .exe).") if sys.platform == "win32" else
                      tr("Point this at the game's install folder (or its .exe / .app)."))  # Mac wording unchanged
        return
    if {"scepad", "dualsense"} & f:
        rep.verdict, rep.title = "native", tr("Made for PlayStation controllers")
        rep.detail = tr("The game talks to the DualSense itself: buttons, prompts and usually its triggers and "
                        "haptics.")
        rep.tip = tr("Plug it in before launching. If Steam is running, Steam Input can stay off for this game.")
    elif sdl_ok or "gcframework" in f or "unity_input" in f or "rewired" in f:
        rep.verdict, rep.title = "native", tr("Works with a DualSense as-is")
        via = ("SDL" if sdl_ok else tr("Apple's GameController") if "gcframework" in f
               else tr("Unity's Input System") if "unity_input" in f else "Rewired")
        rep.detail = tr("It reads controllers through {via}, which knows the DualSense: buttons and PlayStation "
                        "prompts (if the game has them). Adaptive triggers only if the game added them.", via=via)
        rep.tip = tr("If it isn't picked up, run 'Does this computer see it?' in DualHealth first.")
    elif "gameinput" in f:
        rep.verdict, rep.title = "native", tr("Works with a DualSense as-is")
        rep.detail = tr("It uses Microsoft GameInput, which knows the DualSense (buttons; haptics and motion when "
                        "the game uses them). Needs Windows 10 or later.")
        rep.tip = tr("If it isn't picked up, update Windows, then run 'Does this computer see it?' in DualHealth.")
    elif "steam_input" in f:
        rep.verdict, rep.title = "steam", tr("Works through Steam")
        rep.detail = tr("It uses Steam Input, which translates any controller, the DualSense included.")
        rep.tip = tr("Launch it from Steam with the controller connected.")
    elif "xinput" in f or "wgi" in f:
        rep.verdict, rep.title = "xinput", tr("Xbox controllers only")
        rep.detail = (tr("It speaks the Xbox controller language (XInput), which a DualSense doesn't speak by "
                         "itself (it ships an SDL too old to know the DualSense).") if old_sdl else
                      tr("It speaks the Xbox controller language (XInput), which a DualSense doesn't speak by "
                         "itself."))
        rep.tip = (tr("Start it from Steam: Steam Input (on by default) turns the DualSense into an Xbox controller "
                      "for it. Expect Xbox button prompts.") if "steam_game" in f else
                   tr("On Windows, turn on DualHealth's Xbox translator (Compatibility page), or use DSX or "
                      "DS4Windows. Expect Xbox button prompts."))
    elif old_sdl:
        v = ".".join(map(str, rep.sdl_version))
        rep.verdict, rep.title = "dinput", tr("Generic controllers: buttons may be mixed up")
        rep.detail = tr("It ships SDL {version}, older than 2.0.14, the first version that knows the DualSense: "
                        "it's seen as a generic controller.", version=v)
        rep.tip = tr("Use Steam Input (add it as a non-Steam game if needed) for a correct layout and prompts.")
    elif "dinput" in f:
        rep.verdict, rep.title = "dinput", tr("Generic controllers: buttons may be mixed up")
        rep.detail = tr("It uses DirectInput: the DualSense is seen, but the button layout is often wrong.")
        rep.tip = tr("Use Steam Input or DSX for a correct layout, or remap the buttons in the game's settings.")
    else:
        rep.verdict, rep.title = "unknown", tr("No controller support found")
        rep.detail = tr("Nothing in these files reads a controller. It may load it at runtime, live in another "
                        "folder, or be keyboard-and-mouse only.")
        rep.tip = tr("Check the game's store page for 'Controller support', or try it through Steam Input.")
    if "sealed" in f and rep.verdict in ("xinput", "dinput", "unknown"):  # judged from helper files only
        rep.verdict, rep.title = "unknown", tr("Can't read the game's program")
        rep.detail = tr("Its main program is encrypted (store copy protection), so its files can't say how it reads "
                        "controllers.")
        rep.tip = (tr("Xbox app games are made for Xbox controllers; many also accept a DualSense (through "
                      "Microsoft GameInput). Try it without the translator first.") if "xbox_app" in f else
                   tr("Try it with the controller connected; if the DualSense is ignored, Steam Input or a "
                      "translator will help."))
    if "steam_game" in f and rep.verdict in ("dinput", "unknown"):
        rep.tip += " " + tr("It's a Steam game, so Steam Input is the easy route.")
    _advice(rep, old_sdl)


# The Xbox translator and HidHide, per game (§89, measured). The translator is for games that only read Xbox
# controllers. HidHide only matters when something reads the DualSense *as well* as the translator's Xbox pad: the
# game itself (native, SDL, DirectInput) or Steam Input. An Xbox-only game can't see the DualSense, so it never
# needs HidHide. Windows only: the Mac has no translator.
ADVICE = {
    "xinput": ("needed", "not_needed",
               mark("Xbox translator: needed, because this game only understands Xbox controllers. HidHide: not "
                    "needed.")),
    "native": ("not_needed", "if_translator_on",
               mark("Xbox translator: not needed, this game already understands the DualSense. HidHide: not "
                    "needed.")),
    "steam": ("not_needed", "if_translator_on",
              mark("Xbox translator: not needed, Steam Input already handles the DualSense. HidHide: not needed.")),
    "dinput": ("optional", "maybe",
               mark("Xbox translator: optional, it fixes mixed-up buttons. HidHide: only if the game then shows two "
                    "controllers.")),
    "unknown": ("unknown", "unknown",
                mark("Xbox translator: maybe. The files can't tell: if the game ignores the DualSense, try it. "
                     "HidHide: only if the game then shows two controllers.")),
}


# Said whenever HidHide might matter: reading files can't prove a game sees two controllers (owner, 2026-12-14), so
# the scan never claims HidHide is *needed*; "maybe" at most, with this caveat.
HIDHIDE_CAVEAT = mark("That's rare, and this check can't be sure.")


def _advice(rep: Report, old_sdl: bool = False) -> None:
    if sys.platform != "win32" or not rep.files_scanned:
        return
    rep.translator, rep.hidhide, rep.advice = ADVICE.get(rep.verdict, ADVICE["unknown"])
    rep.advice = tr(rep.advice)
    _xinput_details(rep, old_sdl)
    if rep.hidhide in ("maybe", "unknown"):
        rep.advice += " " + tr(HIDHIDE_CAVEAT)


def _xinput_details(rep: Report, old_sdl: bool) -> None:
    if rep.verdict != "xinput":
        return
    if "dinput" in rep.found or old_sdl:  # it may also see the DualSense as a generic controller
        rep.hidhide = "maybe"
        rep.advice = tr("Xbox translator: needed, because this game only understands Xbox controllers. HidHide: "
                        "only if the game shows two controllers.")
    if "steam_game" in rep.found:  # Steam Input (on by default for PlayStation pads) already translates it (owner)
        rep.translator, rep.hidhide = "not_needed", "if_translator_on"
        rep.advice = tr("Xbox translator: not needed from Steam, Steam Input already does it. Only outside Steam "
                        "(or with Steam Input off) does it need the translator. Don't use both: that gives two "
                        "controllers. HidHide: not needed.")


def main(argv: list[str] | None = None) -> None:
    import json

    args = sys.argv[1:] if argv is None else argv
    for p in args:
        print(json.dumps(scan(p).to_dict(), indent=2))


if __name__ == "__main__":
    main()
