"""Does this game need the Xbox translator, and HidHide? (§89–90) The game scanner's answer, with traps for what
fooled it on the owner's real games: the Steamworks SDK naming the DualSense in every Steam game, built-in browsers,
anti-cheat folders, and an encrypted store program judged from a helper file."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from dualsense_health.diagnostics import game_support as gs
from tests.pe_builder import build_pe

K32 = {"kernel32.dll": ["ExitProcess"]}
XI = {"xinput1_4.dll": ["XInputGetState"], **K32}
DI = {"dinput8.dll": ["DirectInput8Create"], **K32}
TRANSLATOR = {"needed", "not_needed", "optional", "unknown"}
HIDHIDE = {"not_needed", "if_translator_on", "maybe", "unknown"}  # never "needed": files can't prove it


@pytest.fixture
def windows(monkeypatch):
    monkeypatch.setattr(gs.sys, "platform", "win32")


def game(tmp_path: Path, files: dict[str, bytes], name: str = "Game") -> Path:
    root = tmp_path / name
    for rel, data in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    return root


def sealed_exe() -> bytes:
    """A big main program pefile can't read: what an encrypted store copy looks like."""
    return b"MZ" + os.urandom(64) + b"\0" * (gs.SEALED_MIN_BYTES + 1024)


CASES = [  # (files, verdict, translator, hidhide)
    ({"game.exe": build_pe(XI)}, "xinput", "needed", "not_needed"),  # the pirated-copy case: Xbox only
    ({"game.exe": build_pe({**XI, **DI})}, "xinput", "needed", "maybe"),
    ({"game.exe": build_pe(XI), "SDL2.dll": build_pe(K32, b"SDL version 2.0.10", dll=True)}, "xinput", "needed",
     "maybe"),
    ({"game.exe": build_pe(K32, b"Windows.Gaming.Input")}, "xinput", "needed", "not_needed"),
    ({"game.exe": build_pe(DI)}, "dinput", "optional", "maybe"),  # DirectInput is often just keyboard/mouse
    ({"game.exe": build_pe(K32), "SDL2.dll": build_pe(K32, b"SDL version 2.30.1", dll=True)}, "native",
     "not_needed", "if_translator_on"),
    ({"game.exe": build_pe(XI, b"DualSense")}, "native", "not_needed", "if_translator_on"),
    ({"game.exe": build_pe(XI, b"ISteamInput")}, "steam", "not_needed", "if_translator_on"),
    ({"game.exe": build_pe({"gameinput.dll": ["GameInputCreate"]})}, "native", "not_needed", "if_translator_on"),
    ({"game.exe": build_pe(K32)}, "unknown", "unknown", "unknown"),
]


@pytest.mark.parametrize("files, verdict, translator, hidhide", CASES)
def test_each_kind_of_game_gets_both_answers(tmp_path, windows, files, verdict, translator, hidhide):
    rep = gs.scan(game(tmp_path, files))
    assert (rep.verdict, rep.translator, rep.hidhide) == (verdict, translator, hidhide), rep.evidence
    assert rep.advice.startswith("Xbox translator:") and "HidHide" in rep.advice


@pytest.mark.parametrize("files, verdict, translator, hidhide", CASES)
def test_the_answers_never_contradict_each_other(tmp_path, windows, files, verdict, translator, hidhide):
    rep = gs.scan(game(tmp_path, files))
    assert rep.translator in TRANSLATOR and rep.hidhide in HIDHIDE
    if rep.translator == "not_needed":  # HidHide can only matter if you turn the translator on anyway
        assert rep.hidhide == "if_translator_on"
    if rep.verdict == "xinput" and "steam_game" not in rep.found:  # never sees the DualSense: HidHide never *needed*
        assert rep.translator == "needed" and rep.hidhide in ("not_needed", "maybe")


def test_xbox_only_steam_game_needs_no_translator(tmp_path, windows):
    """eFootball (owner, 2026-12-14): Xbox-only, but started from Steam, Steam Input already translates it."""
    rep = gs.scan(game(tmp_path, {"game.exe": build_pe(XI), "steam_api64.dll": build_pe(K32, dll=True)}))
    assert rep.verdict == "xinput" and rep.translator == "not_needed"
    assert "Steam Input already" in rep.advice and "outside Steam" in rep.advice and "Don't use both" in rep.advice
    assert "Xbox translator" not in rep.tip  # tip and advice agree


def test_the_same_xbox_only_game_outside_steam_needs_it(tmp_path, windows):
    rep = gs.scan(game(tmp_path, {"game.exe": build_pe(XI)}))
    assert rep.translator == "needed" and rep.hidhide == "not_needed" and "Steam" not in rep.advice


# ------------------------------------------------------------------------------------------ traps from real games
def test_the_steamworks_sdk_naming_the_dualsense_doesnt_make_a_game_native(tmp_path, windows):
    """eFootball and Gekishin Squadra read 'native' only because steam_api.dll names the DualSense (2026-12-14)."""
    sdk = build_pe(K32, b"DualSense PS5 Controller ISteamInput SteamInput006 libScePad", dll=True)
    for sdk_name in ("steam_api64.dll", "steam_api.dll", "com.rlabrecque.steamworks.net.dll", "Steamworks_x64.dll",
                     "Facepunch.Steamworks.Win64.dll"):
        root = game(tmp_path, {"game.exe": build_pe(XI), sdk_name: sdk}, name=sdk_name)
        rep = gs.scan(root)
        assert rep.verdict == "xinput", (sdk_name, rep.evidence)  # not "native": the SDK isn't the game


def test_a_built_in_browser_is_not_the_games_controller_code(tmp_path, windows):
    """Garry's Mod: libcef (Chromium) and Awesomium use Windows.Gaming.Input / XInput for web pages."""
    rep = gs.scan(game(tmp_path, {"game.exe": build_pe(DI), "bin/libcef.dll": build_pe(XI, b"Windows.Gaming.Input",
                                                                                           dll=True),
                                  "bin/Awesomium.dll": build_pe(XI, dll=True)}))
    assert rep.verdict == "dinput", rep.evidence
    assert not any("libcef" in e or "Awesomium" in e for e in rep.evidence)


def test_anti_cheat_and_redistributable_folders_are_skipped(tmp_path, windows):
    rep = gs.scan(game(tmp_path, {"game.exe": build_pe(XI),
                                  "EasyAntiCheat/eac.dll": build_pe(K32, b"DualSense", dll=True),
                                  "_CommonRedist/DirectX/dxsetup.exe": build_pe(DI)}))
    assert (rep.verdict, rep.hidhide) == ("xinput", "not_needed"), rep.evidence


def test_an_encrypted_store_program_is_not_judged_from_a_helper(tmp_path, windows):
    """Forza Horizon 6 (Xbox app): the main program can't be read, a small helper uses DirectInput. That said
    'HidHide needed'; the honest answer is 'can't tell'."""
    root = game(tmp_path, {"ForzaHorizon6.exe": sealed_exe(), "tm_api_lib_x64.dll": build_pe(DI, dll=True),
                           "MicrosoftGame.Config": b"<Game/>"})
    rep = gs.scan(root)
    assert rep.verdict == "unknown" and rep.title == "Can't read the game's program"
    assert (rep.translator, rep.hidhide) == ("unknown", "unknown")
    assert "Xbox app" in rep.tip and any("encrypted" in e for e in rep.evidence)


def test_an_encrypted_program_doesnt_hide_strong_evidence(tmp_path, windows):
    rep = gs.scan(game(tmp_path, {"game.exe": sealed_exe(), "SDL3.dll": build_pe(K32, dll=True)}))
    assert rep.verdict == "native" and rep.translator == "not_needed"


def test_a_small_unreadable_file_is_just_skipped(tmp_path, windows):
    rep = gs.scan(game(tmp_path, {"game.exe": build_pe(XI), "tool.exe": b"MZ garbage"}))
    assert "sealed" not in rep.found and rep.verdict == "xinput"


# ------------------------------------------------------------------------------------------ platform, shape, UI
def test_no_advice_on_a_mac(tmp_path, monkeypatch):
    monkeypatch.setattr(gs.sys, "platform", "darwin")
    for files, *_ in CASES:
        rep = gs.scan(game(tmp_path, files, name=f"g{abs(hash(str(sorted(files))))}"))
        assert (rep.translator, rep.hidhide, rep.advice) == ("", "", "")


def test_nothing_scanned_means_no_advice(tmp_path, windows):
    rep = gs.scan(tmp_path / "missing")
    assert rep.advice == "" and rep.translator == ""


def test_the_report_carries_the_answers(tmp_path, windows):
    d = gs.scan(game(tmp_path, {"game.exe": build_pe(XI)})).to_dict()
    assert d["translator"] == "needed" and d["hidhide"] == "not_needed" and d["advice"]


def test_the_page_shows_the_advice(tmp_path, windows):
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QObject
    from PySide6.QtWidgets import QApplication, QLabel

    from dualsense_health.ui.pages.games_check import GamesCheck

    _app = QApplication.instance() or QApplication([])
    page = GamesCheck(QObject())
    page._show_game(gs.scan(game(tmp_path, {"game.exe": build_pe(XI)})))
    words = " ".join(lab.text() for lab in page.findChildren(QLabel))
    assert "Xbox translator: needed, because this game only understands Xbox controllers." in words


# ------------------------------------------------------------------------------------------ wording (owner: simple)
JARGON = ("xinput", "directinput", "hidapi", "sdl", "dll", "kernel", "driver stack", "whitelist", "blacklist")


def _all_reports(tmp_path):
    for i, (files, *_rest) in enumerate(CASES):
        yield gs.scan(game(tmp_path, files, name=f"plain{i}"))
        yield gs.scan(game(tmp_path, {**files, "steam_api64.dll": build_pe(K32, dll=True)}, name=f"steam{i}"))


def test_tip_and_advice_never_contradict(tmp_path, windows):
    for rep in _all_reports(tmp_path):
        if rep.translator == "not_needed":  # the tip mustn't send them to the translator the advice says to skip
            assert "Xbox translator" not in rep.tip, (rep.verdict, rep.tip)
        if rep.translator == "needed":
            assert "Steam Input (on by default)" not in rep.tip


def test_advice_is_plain_and_short(tmp_path, windows):
    for rep in _all_reports(tmp_path):
        low = rep.advice.lower()
        assert not any(j in low for j in JARGON), rep.advice
        assert len(rep.advice) <= 220, (len(rep.advice), rep.advice)
        assert low.startswith("xbox translator:") and "hidhide:" in low


def test_the_notice_and_status_lines_are_plain_calm_and_short():
    from dualsense_health.translator import notice

    lines = [notice.LEAD, *(b for _a, b in notice.POINTS), notice.HIDE_NOT_INSTALLED, notice.HIDE_OFF,
             notice.HIDE_WAITING, notice.HIDE_ON, notice.HIDE_REPLUG, notice.HIDE_BLOCKED_US,
             *(why for _k, _n, why, _u in notice.NEEDS)]
    for line in lines:
        assert not any(j in line.lower() for j in JARGON), line
        assert len(line) <= 230, (len(line), line)
    assert "Steam" in notice.LEAD  # Steam games don't need it: said up front
    hide_words = " ".join([notice.HIDE_NOT_INSTALLED, notice.NEEDS[1][2], notice.POINTS[2][1]]).lower()
    assert "optional" in hide_words and "rarely" in hide_words  # HidHide is rare (§90), never presented as needed
    assert "needs hidhide" not in hide_words and "requires hidhide" not in hide_words


def test_hidhide_is_never_claimed_needed_and_doubt_is_said(tmp_path, windows):
    """No false positives (owner): a file scan can't prove two controllers, so it says 'maybe' with a caveat."""
    for rep in _all_reports(tmp_path):
        assert rep.hidhide != "needed" and "HidHide: needed" not in rep.advice
        if rep.hidhide in ("maybe", "unknown"):
            assert rep.advice.endswith(gs.HIDHIDE_CAVEAT), rep.advice
        else:
            assert gs.HIDHIDE_CAVEAT not in rep.advice
