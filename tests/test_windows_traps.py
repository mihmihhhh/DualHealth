"""Traps found in the Windows phase (§70 onwards). They run on every system; the bugs showed only on Windows."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _plain_env() -> dict[str, str]:
    """The environment of a user typing `uv run python …`: no UTF-8 overrides (CI sets PYTHONUTF8=1, which hid this)."""
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONUTF8", "PYTHONIOENCODING")}
    env["PYTHONUTF8"] = "0"
    return env


def test_symbols_print_when_output_goes_to_a_pipe():
    """Windows used cp1252 for piped output, so `print('✓')` crashed every tool run with `| tail` or `> file`."""
    code = "import dualsense_health; print('\\u2713 \\u2717 \\u00b7 \\u2026')"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, env=_plain_env(), timeout=60)
    assert out.returncode == 0, out.stderr.decode(errors="replace")
    assert out.stdout.decode("utf-8").strip() == "✓ ✗ · …"


def test_platform_check_runs_with_piped_output(tmp_path):
    env = dict(_plain_env(), DSH_DATA_DIR=str(tmp_path))  # never the real data folder, controller or login entry
    out = subprocess.run([sys.executable, str(ROOT / "tools" / "platform_check.py"), "--no-hardware"],
                         capture_output=True, env=env, cwd=ROOT, timeout=120)
    text = out.stdout.decode("utf-8", errors="replace") + out.stderr.decode("utf-8", errors="replace")
    assert "UnicodeEncodeError" not in text
    assert "check crashed" not in text
    assert text.count("skipped (--no-hardware)") == 2 and str(tmp_path) in text


# ------------------------------------------------------------------------------------------ reduce motion (§70)
class _FakeUser32:
    def __init__(self, animate: int, ok: int = 1):
        self.animate, self.ok, self.asked = animate, ok, None

    def SystemParametersInfoW(self, action, _param, pvparam, _winini):  # noqa: N802 - the Win32 name
        self.asked = action
        pvparam._obj.value = self.animate
        return self.ok


def test_reduce_motion_follows_show_animations():
    from dualsense_health.ui import theme

    off = _FakeUser32(animate=0)
    assert theme.windows_reduce_motion(off) is True
    assert off.asked == theme.SPI_GETCLIENTAREAANIMATION
    assert theme.windows_reduce_motion(_FakeUser32(animate=1)) is False


def test_reduce_motion_unknown_means_animate():
    from dualsense_health.ui import theme

    assert theme.windows_reduce_motion(_FakeUser32(animate=0, ok=0)) is False  # the call failed

    class Broken:
        def SystemParametersInfoW(self, *a):  # noqa: N802
            raise OSError("no user32")

    assert theme.windows_reduce_motion(Broken()) is False


@pytest.mark.real_os_motion
@pytest.mark.skipif(sys.platform != "win32", reason="the real Windows call")
def test_reduce_motion_real_windows_call_answers():
    from dualsense_health.ui import theme

    assert theme.os_reduce_motion() in (True, False)


# ------------------------------------------------------------------------------------------ Unix-only modules (§70)
UNIX_ONLY = {"resource", "fcntl", "termios", "pwd", "grp"}


def test_no_unix_only_module_at_the_top_of_tools_or_the_app():
    """background_bench imported `resource` at the top, so it couldn't start on Windows."""
    import ast

    files = [*sorted((ROOT / "tools").glob("*.py")), *sorted((ROOT / "src" / "dualsense_health").rglob("*.py"))]
    bad = []
    for f in files:
        for node in ast.parse(f.read_text(encoding="utf-8")).body:  # top level only: guarded imports are fine
            names = ([a.name for a in node.names] if isinstance(node, ast.Import)
                     else [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
            bad += [f"{f.relative_to(ROOT)}: {n}" for n in names if n.split(".")[0] in UNIX_ONLY]
    assert not bad, bad


# ------------------------------------------------------------------------------------------ wording (§70)
def test_mic_blocked_names_the_right_settings_path():
    from dualsense_health.diagnostics.audio import mic_blocked_text

    win10 = mic_blocked_text("win32", 19045)
    win11 = mic_blocked_text("win32", 22631)
    assert "Windows" in win10 and "macOS" not in win10
    assert "Settings › Privacy › Microphone" in win10 and "Allow desktop apps" in win10
    assert "Privacy & security › Microphone" in win11 and "Let desktop apps" in win11
    assert "macOS" in mic_blocked_text("darwin")
    assert "macOS" not in mic_blocked_text("linux") and "Windows" not in mic_blocked_text("linux")


def test_mic_blocked_on_this_system_names_this_system():
    from dualsense_health.diagnostics import audio

    if sys.platform == "win32":
        assert "Windows" in audio.MIC_BLOCKED
    elif sys.platform == "darwin":
        assert "macOS" in audio.MIC_BLOCKED


# ------------------------------------------------------------------------------------------ audio devices (§70)
# The owner's Windows 10 PC (Portuguese names), as PortAudio listed it with the controller on USB.
HOSTAPIS = [{"name": "MME"}, {"name": "Windows DirectSound"}, {"name": "Windows WASAPI"}, {"name": "Windows WDM-KS"}]


def _dev(name, api, out=0, inp=0):
    return {"name": name, "hostapi": api, "max_output_channels": out, "max_input_channels": inp}


PC_DEVICES = [
    _dev("Mapeador de som da Microsoft - Output", 0, out=2),
    _dev("Auscultadores com Microfone (Du", 0, inp=2),  # MME cut the name: "DualSense" is gone
    _dev("Altifalantes (Realtek(R) Audio)", 0, out=2),
    _dev("Altifalantes (DualSense Wireles", 0, out=4),
    _dev("Auscultadores com Microfone (DualSense Wireless Controller)", 1, inp=2),
    _dev("Altifalantes (DualSense Wireless Controller)", 1, out=4),
    _dev("Altifalantes (DualSense Wireless Controller)", 2, out=4),
    _dev("Auscultadores com Microfone (DualSense Wireless Controller)", 2, inp=2),
    _dev("Altifalantes (DualSense Wireless Controller)", 3, out=4),
    _dev("Auscultadores com Microfone (DualSense Wireless Controller)", 3, inp=2),
]


def test_windows_prefers_wasapi_and_keeps_mic_and_speaker_on_one_host_api():
    from dualsense_health.haptics import audio as hd

    out = hd.ranked_devices(PC_DEVICES, HOSTAPIS, "max_output_channels", 4)
    assert [HOSTAPIS[PC_DEVICES[i]["hostapi"]]["name"] for i in out][:3] == \
        ["Windows WASAPI", "Windows DirectSound", "MME"]
    for out_dev in out:  # whichever output opens, the mic comes from the same host API when it has one
        api = hd.hostapi_name(PC_DEVICES[out_dev], HOSTAPIS)
        mic = hd.ranked_devices(PC_DEVICES, HOSTAPIS, "max_input_channels", 1, same_api_as=api)[0]
        if api != "MME":  # MME's mic lost "DualSense" from its name: no MME mic to pair with
            assert hd.hostapi_name(PC_DEVICES[mic], HOSTAPIS) == api


def test_macos_order_is_unchanged():
    from dualsense_health.haptics import audio as hd

    mac = [_dev("MacBook Speakers", 0, out=2), _dev("DualSense Wireless Controller", 0, out=4, inp=2)]
    assert hd.ranked_devices(mac, [{"name": "Core Audio"}], "max_output_channels", 4) == [1]
    assert hd.ranked_devices(mac, [{"name": "Core Audio"}], "max_input_channels", 1) == [1]


def test_pick_falls_back_when_wasapi_refuses_the_rate(monkeypatch):
    """WASAPI shared mode only opens at the mixer's rate: if it refuses 48 kHz, the next host API is used."""
    from dualsense_health.haptics import audio as hd

    class FakeSd:
        @staticmethod
        def query_devices():
            return PC_DEVICES

        @staticmethod
        def query_hostapis():
            return HOSTAPIS

        @staticmethod
        def check_output_settings(device, channels, samplerate):
            if PC_DEVICES[device]["hostapi"] == 2:
                raise ValueError("Invalid sample rate")

        check_input_settings = check_output_settings

    monkeypatch.setattr(hd, "sd", FakeSd)
    monkeypatch.setattr(sys, "platform", "win32")
    out = hd.pick_device("max_output_channels", 4, 4)
    assert hd.hostapi_name(PC_DEVICES[out], HOSTAPIS) == "Windows DirectSound"
    mic = hd.pick_device("max_input_channels", 1, 2, same_api_as_device=out)
    assert hd.hostapi_name(PC_DEVICES[mic], HOSTAPIS) == "Windows DirectSound"


def test_mic_error_hint_never_says_macos_on_windows(monkeypatch):
    from dualsense_health.diagnostics import audio

    assert "Privacy & Security" in audio.mic_blocked_text("darwin")  # the Mac text is unchanged
    if sys.platform == "win32":
        assert "macOS" not in audio.mic_settings_hint() and "Microphone" in audio.mic_settings_hint()


# ------------------------------------------------------------------------------------------ libopus (§70)
def test_opus_is_looked_for_in_the_native_folder_first(monkeypatch, tmp_path):
    from dualsense_health.haptics import bt_audio

    (tmp_path / "opus.dll").write_bytes(b"MZ")
    monkeypatch.setattr(bt_audio, "NATIVE_DIR", tmp_path)
    found = bt_audio._opus_candidates("win32")
    assert found[0] == str(tmp_path / "opus.dll")
    assert "opus.dll" not in found  # never a bare name: Python 3.8+ doesn't search PATH for it


def test_opus_beside_a_frozen_exe(monkeypatch, tmp_path):
    from dualsense_health.haptics import bt_audio

    app = tmp_path / "DualHealth"
    app.mkdir()
    (app / "opus.dll").write_bytes(b"MZ")
    monkeypatch.setattr(bt_audio, "NATIVE_DIR", tmp_path / "nothing-here")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(app / "DualHealth.exe"))
    assert bt_audio._opus_candidates("win32")[0] == str(app / "opus.dll")


def test_opus_missing_text_fits_the_system():
    from dualsense_health.haptics import bt_audio

    assert "brew" not in bt_audio.opus_missing_text("win32") and "libopus-0.dll" in bt_audio.opus_missing_text("win32")


def test_every_opus_message_names_the_file_we_ship():
    """The build script and two messages still asked for "opus.dll" after libopus-0.dll was shipped (§80)."""
    from dualsense_health.haptics import bt_audio

    shipped = "libopus-0.dll"
    assert bt_audio.WINDOWS_OPUS[0] == shipped and (bt_audio.NATIVE_DIR / shipped).is_file()
    assert shipped in (ROOT / "tools" / "windows" / "build.ps1").read_text(encoding="utf-8")
    assert "WINDOWS_OPUS[0]" in (ROOT / "tools" / "platform_check.py").read_text(encoding="utf-8")
    both = bt_audio.NATIVE_DIR
    assert bt_audio._opus_candidates("win32")[0] == str(both / shipped)
    assert "brew install opus" in bt_audio.opus_missing_text("darwin")


# ------------------------------------------------------------------------------------------ 4K restart (§70)
def test_scale_restart_on_windows_waits_for_a_child(monkeypatch):
    """os.execv on Windows returned to the shell at once and split paths with spaces: a child process instead."""
    import subprocess

    import pytest as _pytest

    from dualsense_health.ui import main_window

    calls = []
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(sys, "executable", r"C:\Program Files\DualHealth\python.exe")
    monkeypatch.setattr(sys, "orig_argv", ["python", "-m", "dualsense_health"])
    monkeypatch.setattr(subprocess, "call", lambda argv: calls.append(argv) or 3)
    monkeypatch.setattr(os, "execv", lambda *a: _pytest.fail("execv on Windows"))
    monkeypatch.setenv("QT_SCALE_FACTOR", "x")  # recorded, so the value set below is undone after the test
    monkeypatch.delenv("QT_SCALE_FACTOR")
    with _pytest.raises(SystemExit) as ended:
        main_window.restart_with_scale(2.0)
    assert ended.value.code == 3  # the child's exit code is passed on
    assert calls == [[r"C:\Program Files\DualHealth\python.exe", "-m", "dualsense_health"]]  # one argument, spaces kept
    assert os.environ["QT_SCALE_FACTOR"] == "2"


def test_scale_restart_elsewhere_replaces_the_process(monkeypatch):
    from dualsense_health.ui import main_window

    seen = []
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(sys, "orig_argv", ["python", "-m", "dualsense_health"])
    monkeypatch.setattr(os, "execv", lambda exe, argv: seen.append(argv))
    monkeypatch.setenv("QT_SCALE_FACTOR", "x")  # recorded, so the value set below is undone after the test
    monkeypatch.delenv("QT_SCALE_FACTOR")
    main_window.restart_with_scale(1.5)
    assert seen and seen[0][1:] == ["-m", "dualsense_health"] and os.environ["QT_SCALE_FACTOR"] == "1.5"


def test_scale_factor_does_not_leak_into_later_tests():
    assert "QT_SCALE_FACTOR" not in os.environ


# ------------------------------------------------------------------------------------------ wording sweep (§71)
MAC_NOTES = (  # the table's notes on the Mac; "Windows is tested next." went at release (Windows is measured: §78, §81)
    "USB is the best connection: more updates a second, faster answers, full HD haptics and sound. It is also "
    "the one to use for keeping a calibration. Bluetooth is fine for everything else.\n\n"
    "Over Bluetooth this Mac sends the controller only a little data a second, so HD haptics are slightly "
    "patchy. The speaker plays, but the app's sound tests use the cable.")


def test_table_notes_keep_the_mac_text_on_the_mac():
    from dualsense_health.ui.pages import connection_compare as cc

    assert cc.notes_text("darwin") == MAC_NOTES
    win = cc.notes_text("win32")
    assert "this Mac" not in win and "tested next" not in win and "to be measured" not in win
    assert "On Windows they come through in full" in win


def test_windows_columns_hold_only_measured_facts():
    """Every Windows cell was measured on Windows 10 (§78 USB, §81 Bluetooth: ~690 reports/s, every check passed, HD
    haptics skip nothing), is a physical fact, or says "tested once" (the Bluetooth speaker; the app's own sound tests
    use the cable). No cell is left as "to be measured"."""
    from dualsense_health.ui.pages import connection_compare as cc

    measured = {("Updates a second", 3): "250", ("Updates a second", 4): "~690"}
    facts = {("Charges while you play", 3): cc.YES, ("Charges while you play", 4): cc.NO,
             ("Keep a calibration", 4): "cable",  # cable-only by choice on every system (§47)
             ("Speaker and mic", 4): "speaker: tested once"}  # §81: tools/bt_speaker_demo.py, heard by the owner
    for what, *values in cc.ROWS:
        for col in (3, 4):
            v = values[col - 1]
            assert v == measured.get((what, col), facts.get((what, col), cc.YES)), (what, col, v)


def test_faq_answers_fit_the_system(monkeypatch):
    from dualsense_health.ui.pages import faq

    monkeypatch.setattr(sys, "platform", "darwin")
    assert faq.by_system("mac", "win") == "mac"
    monkeypatch.setattr(sys, "platform", "win32")
    assert faq.by_system("mac", "win") == "win"


def test_no_windows_reader_is_told_about_this_mac():
    if sys.platform != "win32":
        return
    from dualsense_health.ui.pages import faq

    text = " ".join(a for _q, a in faq.QA if a)
    assert "this Mac" not in text and "Windows is tested next" not in text


def test_empty_game_folder_names_this_systems_programs(tmp_path, monkeypatch):
    from dualsense_health.diagnostics import game_support as gs

    (tmp_path / "Game").mkdir()
    monkeypatch.setattr(sys, "platform", "win32")
    assert ".exe)" in gs.scan(tmp_path / "Game").detail and ".app" not in gs.scan(tmp_path / "Game").detail
    monkeypatch.setattr(sys, "platform", "darwin")
    assert ".app)" in gs.scan(tmp_path / "Game").detail


# ------------------------------------------------------------------------------------------ 7E data safety (§71)
def test_damaged_files_come_back_end_to_end():
    """The whole 7E check in real app processes: make, damage settings/controllers/history, reopen (scratch folder).
    Windows refuses to move an open file, which once kept a damaged history from being restored (§69)."""
    out = subprocess.run([sys.executable, str(ROOT / "tools" / "data_safety_check.py")], capture_output=True,
                         cwd=ROOT, timeout=600)
    text = out.stdout.decode("utf-8", errors="replace")
    assert out.returncode == 0, text + out.stderr.decode("utf-8", errors="replace")
    assert text.count("✓") == 6


# ------------------------------------------------------------------------------------------ the Mac is unchanged (§71)
def test_mac_audio_pick_is_the_first_match_with_no_open_check(monkeypatch):
    from dualsense_health.haptics import audio as hd

    mac = [_dev("MacBook Speakers", 0, out=2), _dev("DualSense Wireless Controller", 0, out=4, inp=2),
           _dev("DualSense Wireless Controller", 0, out=4, inp=2)]

    class FakeSd:
        query_devices = staticmethod(lambda: mac)
        query_hostapis = staticmethod(lambda: [{"name": "Core Audio"}])

        @staticmethod
        def check_output_settings(**_k):
            raise AssertionError("the Mac never ran this check")

        check_input_settings = check_output_settings

    monkeypatch.setattr(hd, "sd", FakeSd)
    monkeypatch.setattr(sys, "platform", "darwin")
    assert hd.pick_device("max_output_channels", 4, 4) == 1
    assert hd.pick_device("max_input_channels", 1, 2, same_api_as_device=1) == 1


def test_mac_texts_are_word_for_word_the_old_ones(tmp_path, monkeypatch):
    from dualsense_health.diagnostics import audio
    from dualsense_health.diagnostics import game_support as gs

    assert audio.mic_blocked_text("darwin") == (
        "No signal at all. macOS may be blocking the microphone (System Settings › Privacy & Security › "
        "Microphone), or the controller's microphone is switched off.")
    assert audio.mic_settings_hint("darwin") == "On macOS check System Settings › Privacy & Security › Microphone."
    (tmp_path / "Game").mkdir()
    monkeypatch.setattr(sys, "platform", "darwin")
    assert gs.scan(tmp_path / "Game").detail == "Point this at the game's install folder (or its .exe / .app)."


def test_utf8_switch_is_windows_only(monkeypatch):
    import io

    import dualsense_health

    stream = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", stream)
    monkeypatch.setattr(sys, "platform", "darwin")
    dualsense_health._utf8_output()
    assert stream.encoding == "cp1252"
    monkeypatch.setattr(sys, "platform", "win32")
    dualsense_health._utf8_output()
    assert stream.encoding.lower().replace("-", "") == "utf8"


# ------------------------------------------------------------------------------------------ symbols and keys (§71)
def test_shortcut_text_uses_each_platforms_names():
    from dualsense_health.ui.keys import key_text

    assert key_text("Ctrl+M turns all sound off or on.", "darwin") == "⌘M turns all sound off or on."
    assert key_text("Ctrl+1–8 pages · Ctrl+, Settings", "darwin") == "⌘1–8 pages · ⌘, Settings"
    assert key_text("Ctrl+M turns all sound off or on.", "win32") == "Ctrl+M turns all sound off or on."
    assert key_text("Ctrl+1–8 pages", "linux") == "Ctrl+1–8 pages"


def test_no_playstation_symbols_as_text_and_hints_name_this_systems_keys():
    """The app's fonts have no ✕ ○ □ △ (off-screen Windows drew boxes): every visible text says Cross, Circle…"""
    from PySide6.QtWidgets import QAbstractButton, QLabel

    from dualsense_health.sim.driver import AppDriver
    from dualsense_health.ui.keys import key_text
    from dualsense_health.ui.main_window import PAGES

    d = AppDriver("healthy", size=(1280, 820))
    try:
        d.wait_connected()
        found = []
        for name in PAGES:
            page = d.page(name)
            for w in page.findChildren(QLabel) + page.findChildren(QAbstractButton):
                for text in (w.text(), w.toolTip()):
                    if any(s in text for s in "✕○□△"):
                        found.append((name, text[:60]))
        assert not found, found
        help_hint = d.page("Help").hint.text()
        assert "Cross selects · Circle goes back" in help_hint
        assert key_text("Ctrl+1–9 pages") in help_hint
        assert key_text("Ctrl+M") in d.page("Settings").hint.text()
    finally:
        d.close()


# ------------------------------------------------------------------------------------------ app: log off (§71)
def _msg(message: int, wparam: int):
    from ctypes import addressof, wintypes

    m = wintypes.MSG()
    m.message, m.wParam = message, wparam
    return m, addressof(m)


def test_app_filter_acts_only_on_a_real_session_end():
    from dualsense_health.monitor.session_end import WM_ENDSESSION, WM_QUERYENDSESSION
    from dualsense_health.ui.session_end import EndSessionFilter

    calls = []
    f = EndSessionFilter(lambda: calls.append(1))
    for message, wparam in ((WM_QUERYENDSESSION, 0), (WM_ENDSESSION, 0), (0x0200, 1)):
        keep, ptr = _msg(message, wparam)
        assert f.nativeEventFilter(b"windows_generic_MSG", ptr) == (False, 0)
    assert calls == []
    keep, ptr = _msg(WM_ENDSESSION, 1)
    f.nativeEventFilter(b"windows_generic_MSG", ptr)
    f.nativeEventFilter(b"windows_generic_MSG", ptr)
    assert calls == [1]  # once, and Qt still carries on (False)


def test_session_end_runs_the_normal_close_once(monkeypatch):
    from PySide6.QtWidgets import QApplication

    from dualsense_health.monitor.session_end import WM_ENDSESSION
    from dualsense_health.sim.driver import AppDriver
    from dualsense_health.ui import session_end

    d = AppDriver("healthy", size=(1280, 820))
    d.wait_connected()
    w = d.window
    f = w._session_filter or session_end.install(QApplication.instance(), w.shutdown_once, platform="win32")
    closes = []
    real = w.hub.shutdown
    monkeypatch.setattr(w.hub, "shutdown", lambda: (closes.append(1), real()))
    keep, ptr = _msg(WM_ENDSESSION, 1)
    f.nativeEventFilter(b"windows_generic_MSG", ptr)
    assert w._shut_down and closes == [1]
    assert w.hub.reader is None or not w.hub.reader._thread.is_alive()  # reading stopped, recorder closed
    w._quitting()  # aboutToQuit afterwards: nothing twice
    d.close()  # and the window closing: nothing twice
    assert closes == [1]


# ------------------------------------------------------------------------------------------ hand-edited JSON (§71)
def test_a_hand_edited_utf8_file_with_a_bom_reads_on_every_system(tmp_path):
    """Windows reads text as cp1252 by default: a settings or controllers file edited in Notepad (UTF-8, maybe with
    a BOM, an accent in a nickname) was "damaged", moved aside and replaced by the backup."""
    import json

    from dualsense_health.storage import jsonfile

    p = tmp_path / "controllers.json"
    p.write_bytes("﻿".encode() + json.dumps({"nick": "Comando do João ✓"}, ensure_ascii=False).encode("utf-8"))
    assert jsonfile.read_dict(p) == {"nick": "Comando do João ✓"}
    assert not list(tmp_path.glob("*.corrupt-*"))  # read as it is, not treated as damaged


# ------------------------------------------------------------------------------------------ navigation texts (3a3889d)
def test_help_texts_say_only_the_dpad_moves_the_focus():
    """Main: the sticks never navigate any more (they moved the focus on test pages). The texts must say so."""
    import inspect

    from dualsense_health.ui.pages import faq, settings_page

    answer = dict(faq.QA)["Can I use the app with the controller?"]
    assert "D-pad moves" in answer and "left stick" not in answer.lower()
    row = inspect.getsource(settings_page).split('"Use the controller here"', 1)[1].split("self.pad", 1)[0]
    assert "D-pad moves" in row and "stick" not in row.lower()


# ------------------------------------------------------------------------------------------ audio threads (§78)
class _FakeOle32:
    def __init__(self, hr=0):
        self.hr, self.calls = hr, []

    def CoInitializeEx(self, _reserved, mode):  # noqa: N802 - the Win32 name
        self.calls.append(("init", mode))
        return self.hr

    def CoUninitialize(self):  # noqa: N802
        self.calls.append(("uninit",))


def test_audio_thread_sets_up_com_on_windows_only():
    from dualsense_health.haptics.audio import COINIT_APARTMENTTHREADED, audio_thread

    ole = _FakeOle32()
    with audio_thread("win32", ole):
        assert ole.calls == [("init", COINIT_APARTMENTTHREADED)]
    assert ole.calls[-1] == ("uninit",)
    mac = _FakeOle32()
    with audio_thread("darwin", mac):
        pass
    assert mac.calls == []


def test_audio_thread_balances_com_exactly():
    from dualsense_health.haptics.audio import audio_thread

    already = _FakeOle32(hr=1)  # S_FALSE: already set up on this thread, still needs its uninit
    with audio_thread("win32", already):
        pass
    assert already.calls[-1] == ("uninit",)
    other_mode = _FakeOle32(hr=-2147417850)  # RPC_E_CHANGED_MODE: not ours to undo
    with pytest.raises(RuntimeError), audio_thread("win32", other_mode):
        raise RuntimeError("the stream failed")
    assert other_mode.calls == [("init", 2)]


def test_the_loopback_worker_runs_inside_audio_thread(monkeypatch):
    """The speaker → mic check plays and records on a worker thread: that's where WASAPI needed COM."""
    import contextlib
    import threading

    from dualsense_health.diagnostics import audio
    from dualsense_health.haptics import audio as hd

    sys.path.insert(0, str(ROOT / "tests"))
    from test_audio_lights import FakeBackend, FakeHub

    inside = []
    active = threading.local()

    @contextlib.contextmanager
    def fake_audio_thread():
        active.on = True
        try:
            yield
        finally:
            active.on = False

    class Probe(FakeBackend):
        def play_and_record(self, *a):
            inside.append((threading.current_thread() is not threading.main_thread(), getattr(active, "on", False)))
            return super().play_and_record(*a)

    monkeypatch.setattr(hd, "audio_thread", fake_audio_thread)
    t = audio.AudioTester(FakeHub(), Probe())
    t.start_loopback().wait(5)
    t.finish()
    assert inside == [(True, True)]  # on the worker, inside the COM scope


@pytest.mark.skipif(sys.platform != "win32", reason="real WASAPI")
def test_a_wasapi_stream_starts_from_a_worker_thread():
    """Silent: zeros on the first WASAPI output device found. Failed with 'Unanticipated host error' before."""
    import threading

    import numpy as np

    sd = pytest.importorskip("sounddevice")
    from dualsense_health.haptics.audio import audio_thread

    apis = sd.query_hostapis()
    outs = [i for i, d in enumerate(sd.query_devices())
            if apis[d["hostapi"]]["name"] == "Windows WASAPI" and d["max_output_channels"] >= 2]
    if not outs:
        pytest.skip("no WASAPI output device on this machine")
    d = sd.query_devices(outs[0])
    result = []

    def work():
        try:
            with audio_thread():  # sd.play starts a callback stream like playrec (a blocking write never failed)
                ch = int(d["max_output_channels"])
                sd.play(np.zeros((4800, ch), dtype=np.float32), int(d["default_samplerate"]), device=outs[0],
                        blocking=True)
            result.append("ok")
        except Exception as exc:  # noqa: BLE001
            result.append(str(exc))

    th = threading.Thread(target=work)
    th.start()
    th.join(10)
    assert result == ["ok"]


# ------------------------------------------------------------------------------------------ libopus (§79)
OPUS_DLL_SHA256 = "e602e0f79080e988df0ab1c9ce2ec9c11325c3d808fbae3230ad1cfd4942acc4"


def test_shipped_opus_dll_is_the_checked_one():
    """native/libopus-0.dll is MSYS2's opus 1.6.1 build, unmodified: a changed file must be re-checked on purpose."""
    import hashlib

    from dualsense_health.haptics.bt_audio import NATIVE_DIR

    dll = NATIVE_DIR / "libopus-0.dll"
    assert hashlib.sha256(dll.read_bytes()).hexdigest() == OPUS_DLL_SHA256
    assert (NATIVE_DIR / "LICENSE-opus.txt").read_text(encoding="utf-8").startswith("Copyright")


@pytest.mark.skipif(sys.platform != "win32", reason="the Windows DLL")
def test_windows_finds_and_loads_the_shipped_opus():
    import ctypes

    from dualsense_health.haptics import bt_audio

    assert bt_audio._opus_candidates("win32")[0].endswith("libopus-0.dll")
    lib = bt_audio._libopus()
    assert lib is not None
    lib.opus_get_version_string.restype = ctypes.c_char_p
    assert lib.opus_get_version_string().decode().startswith("libopus 1.6")


def test_the_packaged_app_carries_opus_and_its_licence():
    """The shared package_files() (packaging/bundle_data.py, used by the Windows spec) must take native/ along."""
    import importlib.util

    spec_text = (ROOT / "packaging" / "windows" / "DualHealth.spec").read_text(encoding="utf-8")
    assert "package_files" in spec_text  # the Windows spec takes its list from the shared module
    spec = importlib.util.spec_from_file_location("bundle_data", ROOT / "packaging" / "bundle_data.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    shipped = {Path(src).name: dest for src, dest in mod.package_files(ROOT / "src" / "dualsense_health")}
    assert shipped["libopus-0.dll"].replace("\\", "/") == "dualsense_health/native"
    assert "LICENSE-opus.txt" in shipped


# ------------------------------------------------------------------------------------------ hand-edited files (§80)
@pytest.mark.parametrize("raw, expected", [
    ('{"nick": "Comando do João"}'.encode("cp1252"), {"nick": "Comando do João"}),  # Notepad "ANSI"
    ("﻿" + '{"nick": "Ação ✓"}', {"nick": "Ação ✓"}),  # UTF-8 with BOM
    ('{"nick": "Ação"}'.encode(), {"nick": "Ação"}),
])
def test_hand_edited_json_in_any_notepad_encoding_opens_as_written(tmp_path, raw, expected):
    """An ANSI file crashed the app and the tracker at start (UnicodeDecodeError escaped read_dict)."""
    from dualsense_health.storage import jsonfile

    p = tmp_path / "controllers.json"
    p.write_bytes(raw.encode("utf-8") if isinstance(raw, str) else raw)
    assert jsonfile.read_dict(p) == expected
    jsonfile.write_dict(p, jsonfile.read_dict(p))
    assert json_utf8(p) == expected  # saved back as UTF-8


def json_utf8(p):
    import json

    return json.loads(p.read_bytes().decode("utf-8"))


@pytest.mark.parametrize("raw", [b"\x81\x8d\x8f\x90\x9d" * 10, b"\xff\xfe{\x00}\x00", b'{"half": "wri', b"\x00" * 64])
def test_unreadable_json_is_kept_aside_and_the_backup_used(tmp_path, raw):
    """Bytes that are neither UTF-8 nor cp1252, UTF-16 from Notepad, a torn write, zeros: never a crash."""
    from dualsense_health.storage import jsonfile

    p = tmp_path / "settings.json"
    jsonfile.write_dict(p, {"theme": "light"})  # also writes the .bak
    p.write_bytes(raw)
    assert jsonfile.read_dict(p) == {"theme": "light"}
    assert list(tmp_path.glob("settings.json.corrupt-*"))


def test_settings_and_notices_survive_an_ansi_file(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    from dualsense_health.health import notices
    from dualsense_health.monitor import settings

    (tmp_path / "settings.json").write_bytes('{"background_tracking": false, "x": "ç"}'.encode("cp1252"))
    (tmp_path / "notices.json").write_bytes('{"k": "ã"}'.encode("cp1252"))
    assert settings.load()["background_tracking"] is False
    assert notices._load() == {"k": "ã"}


# ------------------------------------------------------------------------------------------ quit hook (§80)
def test_quit_hook_is_windows_only():
    """aboutToQuit → the tidy close was asked for Windows only; the Mac's quit path must not change."""
    from dualsense_health.ui.main_window import MainWindow

    class FakeSignal:
        def __init__(self):
            self.slots = []

        def connect(self, slot):
            self.slots.append(slot)

    class FakeApp:
        aboutToQuit = FakeSignal()

    class Probe:
        _quitting = object()
        hook_quit = MainWindow.hook_quit

    app = FakeApp()
    assert Probe().hook_quit(app, platform="darwin") is False and app.aboutToQuit.slots == []
    assert Probe().hook_quit(app, platform="linux") is False and app.aboutToQuit.slots == []
    assert Probe().hook_quit(app, platform="win32") is True and len(app.aboutToQuit.slots) == 1
    assert Probe().hook_quit(None, platform="win32") is False


# ------------------------------------------------------------------------------------------ stale sound list (§80)
class _ListSd:
    """PortAudio as seen after a controller restart: the old list refuses, a re-read finds it (or not yet)."""

    def __init__(self, *, stale=True, back_after_refresh=True):
        self.stale, self.back = stale, back_after_refresh
        self.refreshes = 0
        self.listed = True

    def query_devices(self, i=None):
        devs = [{"name": "Altifalantes (DualSense Wireless Controller)", "hostapi": 0, "max_output_channels": 4,
                 "max_input_channels": 0}] if self.listed else []
        return devs if i is None else devs[i]

    def query_hostapis(self):
        return [{"name": "Windows WASAPI"}]

    def check_output_settings(self, **_k):
        if self.stale:
            raise ValueError("Unanticipated host error")

    check_input_settings = check_output_settings

    def stop(self):
        pass

    def _terminate(self):
        self.refreshes += 1
        self.listed = False

    def _initialize(self):
        self.listed = self.back
        self.stale = not self.back


@pytest.fixture
def stale_audio(monkeypatch):
    from dualsense_health.haptics import audio as hd

    monkeypatch.setattr(hd, "_stale_since", None)
    monkeypatch.setattr(hd, "_hooks", [])
    monkeypatch.setattr(sys, "platform", "win32")
    return hd


def test_reconnect_on_windows_rereads_a_stale_sound_list(stale_audio, monkeypatch):
    """After Undo/Cancel/a replug every sound test failed until the app restarted (§80)."""
    hd = stale_audio
    fake = _ListSd()
    monkeypatch.setattr(hd, "sd", fake)
    hd.devices_changed("win32")
    assert hd.pick_device("max_output_channels", 4, 4) == 0
    assert fake.refreshes == 1 and hd._stale_since is None


def test_a_good_list_is_not_reread(stale_audio, monkeypatch):
    """No re-read (and no pause in the app's music) when the list still works."""
    hd = stale_audio
    fake = _ListSd(stale=False)
    monkeypatch.setattr(hd, "sd", fake)
    hd.devices_changed("win32")
    hd.pick_device("max_output_channels", 4, 4)
    assert fake.refreshes == 0 and hd._stale_since is None


def test_mac_never_marks_the_list_stale(stale_audio, monkeypatch):
    hd = stale_audio
    assert hd.REREAD_ON == {"win32"}  # one flag; the Mac session switches darwin on after testing a replug
    hd.devices_changed("darwin")
    assert hd._stale_since is None and not hd.starting()


def test_the_reread_works_on_any_system_once_switched_on(stale_audio, monkeypatch):
    hd = stale_audio
    fake = _ListSd()
    monkeypatch.setattr(hd, "sd", fake)
    monkeypatch.setattr(hd, "REREAD_ON", frozenset({"win32", "darwin"}))
    monkeypatch.setattr(sys, "platform", "darwin")
    hd.devices_changed("darwin")
    assert hd.pick_device("max_output_channels", 4, 4) == 0 and fake.refreshes == 1


def test_sound_still_starting_is_said_and_retried(stale_audio, monkeypatch):
    """Windows brings the controller's sound back 8–12 s after the controller: say so, and look again next time."""
    hd = stale_audio
    from dualsense_health.diagnostics import audio

    fake = _ListSd(back_after_refresh=False)
    monkeypatch.setattr(hd, "sd", fake)
    hd.devices_changed("win32")
    assert hd.find_device() is None and hd.starting()
    sys.path.insert(0, str(ROOT / "tests"))
    from test_audio_lights import FakeHub

    t = audio.AudioTester(FakeHub(), audio.SoundDeviceBackend())
    assert t.unavailable_reason() == audio.SOUND_STARTING
    fake.back = True  # Windows has it back now
    assert hd.find_device() == 0 and not hd.starting() and fake.refreshes == 3


def test_giving_up_after_the_wait_reports_it_missing(stale_audio, monkeypatch):
    hd = stale_audio
    fake = _ListSd(back_after_refresh=False)
    monkeypatch.setattr(hd, "sd", fake)
    monkeypatch.setattr(hd, "_stale_since", hd.time.monotonic() - hd.STARTING_S - 1)
    assert hd.find_device() is None and hd._stale_since is None and not hd.starting()


def test_the_apps_music_pauses_and_resumes_around_a_reread(stale_audio, monkeypatch):
    hd = stale_audio
    from dualsense_health.sound.mixer import Player

    calls = []
    p = Player()
    p._stream = object()
    monkeypatch.setattr(p, "shutdown", lambda: (calls.append("closed"), setattr(p, "_stream", None)))
    monkeypatch.setattr(p, "_open", lambda: calls.append("reopened"))
    hd.on_refresh(p._before_refresh, p._after_refresh)  # a second registration (Player() did the first): harmless
    monkeypatch.setattr(hd, "sd", _ListSd())
    hd.refresh_devices()
    assert calls == ["closed", "reopened"]
    q = Player()  # a closed window's player: skipped, never reopened
    del q
    import gc

    gc.collect()
    calls.clear()
    p._stream = object()  # playing again
    hd.refresh_devices()
    assert calls == ["closed", "reopened"]  # only the live one


def test_only_a_real_usb_connect_marks_the_list(monkeypatch, tmp_path):
    """The simulator never triggers a re-read (it would close real streams in tests)."""
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    from dualsense_health.haptics import audio as hd
    from dualsense_health.sim.driver import AppDriver

    marks = []
    monkeypatch.setattr(hd, "devices_changed", lambda *a: marks.append(1))
    d = AppDriver("healthy")
    d.close()
    assert marks == []


# ------------------------------------------------------------------------------ Windows' sound defaults (§81)
def test_switched_roles_and_words():
    from dualsense_health.diagnostics import windows_audio as wa

    read = lambda: {"speaker": "Altifalantes (Realtek(R) Audio)",  # noqa: E731
                    "microphone": "Auscultadores com Microfone (DualSense Wireless Controller)",
                    "calls speaker": "Altifalantes (DualSense Wireless Controller)", "calls microphone": ""}
    roles = wa.switched_to_controller(read)
    assert roles == ["microphone", "calls speaker"]
    assert "your PC's microphone" in wa.switched_text(roles)
    assert "for calls" in wa.switched_text(["calls speaker"])
    assert wa.switched_text([]) == ""
    assert wa.switched_to_controller(lambda: {}) == []


def test_default_devices_reads_windows_without_raising():
    from dualsense_health.diagnostics import windows_audio as wa

    got = wa.default_devices()
    if sys.platform != "win32":
        assert got == {}
        return
    assert set(got) == set(wa.ROLES) and all(isinstance(v, str) for v in got.values())
    assert got["speaker"]  # this PC has speakers


def test_the_app_says_it_once_and_again_only_when_it_changes(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    from dualsense_health.sim.driver import AppDriver
    from dualsense_health.ui import popups

    # the note is an unprompted pop-up: it waits its turn in the queue (ui/popups.py), so shorten the quiet times
    monkeypatch.setattr(popups, "CALM_MS", 100)
    monkeypatch.setattr(popups, "GAP_MS", 50)
    monkeypatch.setattr(popups, "PUMP_MS", 30)
    d = AppDriver("healthy")
    try:
        w, shown = d.window, []
        monkeypatch.setattr(w, "toast", lambda text, s=4.0: shown.append(text))

        def said(n: int) -> None:  # wait (up to 20 s: the UI must have bloomed in first) until n have been shown
            end = time.monotonic() + 20
            while time.monotonic() < end and len(shown) < n:
                d.pump(0.1)
            d.pump(0.3)  # and a little longer: nothing more may arrive

        mic = {"speaker": "Realtek", "microphone": "DualSense Wireless Controller"}
        assert w.check_sound_defaults(lambda: mic)
        said(1)
        assert len(shown) == 1
        assert w.check_sound_defaults(lambda: mic) == ""  # a restart or replug: not again
        both = {"speaker": "DualSense Wireless Controller", "microphone": "DualSense Wireless Controller"}
        assert "speaker and microphone" in w.check_sound_defaults(lambda: both)
        said(2)
        assert w.check_sound_defaults(lambda: {"speaker": "Realtek"}) == ""  # put back: nothing to say
        d.pump(0.5)
        assert len(shown) == 2
    finally:
        d.close()


def test_the_simulator_never_reads_windows_sound(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    from dualsense_health.diagnostics import windows_audio as wa
    from dualsense_health.sim.driver import AppDriver
    from dualsense_health.ui import main_window

    reads = []
    monkeypatch.setattr(wa, "default_devices", lambda: reads.append(1) or {})
    monkeypatch.setattr(main_window, "SOUND_DEFAULTS_DELAY_MS", 0)
    d = AppDriver("healthy")
    try:
        d.pump(0.3)
        assert reads == []
    finally:
        d.close()


# ------------------------------------------------------------------------------------------ pairing sticks (§81)
def test_pairing_steps_say_how_to_make_it_stick():
    """A fresh pairing is stored only by a normal power-off; a restart before that sent the controller back to the
    Mac, blinking forever on the PC (§81)."""
    from dualsense_health.troubleshoot.connection import pairing_steps

    text = pairing_steps()
    assert "4. Turn it off once (hold PS 10 seconds), then press PS" in text
    assert "only to the last computer it was paired with" in text


def test_undo_hint_says_what_to_do_when_it_keeps_blinking():
    from dualsense_health.ui.pages.calibrate_card import NOT_BACK_TEXT

    assert "keeps blinking" in NOT_BACK_TEXT and "pair it again" in NOT_BACK_TEXT


def test_faq_says_we_work_with_steam_input_and_dsx_not_replace_them():
    from dualsense_health.ui.pages import faq

    qa = dict(faq.QA)
    assert "Does it work with Steam Input, DSX or DS4Windows?" in qa
    assert qa["Does it work with Steam Input, DSX or DS4Windows?"].startswith("Yes.")
    assert not any("replace" in q.lower() for q in qa)
    text = " ".join(a for a in qa.values() if a)
    assert "hasn't been measured yet" not in text and "hasn't been tried yet" not in text


# ------------------------------------------------------------------------------------------ tracker window (§81)
def test_tracker_starts_without_a_console_window_flag():
    from dualsense_health.monitor import control

    flags = control.windows_flags()
    assert flags & 0x08000000  # CREATE_NO_WINDOW
    assert not flags & 0x00000008  # never DETACHED_PROCESS: it made the venv's real Python open a NEW console window


@pytest.mark.skipif(sys.platform != "win32", reason="Windows consoles")
def test_a_python_started_like_the_tracker_shows_no_window(tmp_path):
    """The real thing: the venv launcher with the tracker's flags, then look for a visible console window owned by the
    launcher or the real Python it starts (the owner closed that black window and the tracker died)."""
    import ctypes
    import ctypes.wintypes as w
    import subprocess
    import time

    import psutil

    from dualsense_health.monitor import control

    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(8)"], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=control.windows_flags())
    try:
        time.sleep(2.5)
        family = {p.pid} | {c.pid for c in psutil.Process(p.pid).children(recursive=True)}
        u, visible = ctypes.windll.user32, []

        @ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        def each(h, _):
            pid = w.DWORD()
            u.GetWindowThreadProcessId(h, ctypes.byref(pid))
            if pid.value in family and u.IsWindowVisible(h):
                visible.append(h)
            return True

        u.EnumWindows(each, 0)
        assert visible == []
    finally:
        for c in psutil.Process(p.pid).children(recursive=True):
            c.kill()
        p.kill()


def test_internal_check_ignores_fast_bluetooth_pauses():
    """The internal check's Bluetooth unwrap had the same flaw as History's (§81)."""
    from dualsense_health.diagnostics.internals import RestSample, link_check

    samples, seq, ts = [], 0, 0
    for i in range(2000):
        ts += 3738 * (20 if i % 50 == 49 else 1)
        seq = (seq + 1) % 16
        samples.append(RestSample(seq, ts, (0, 0, 1), (0, 0, 0), (0, 8192, 0), (0, 0, 0), (128,) * 4, (0, 0), 0))
    check = link_check(samples, usb=False)
    assert check.verdict == "good" and check.metrics.get("lost_pct", 0) == 0, (check.verdict, check.result)
    samples, seq, ts = [], 0, 0
    for i in range(2000):  # a real 200 ms dropout still shows
        lost = 160 if i == 1000 else 0
        ts += 3738 * (1 + lost)
        seq = (seq + 1 + lost) % 16
        samples.append(RestSample(seq, ts, (0, 0, 1), (0, 0, 0), (0, 8192, 0), (0, 0, 0), (128,) * 4, (0, 0), 0))
    assert link_check(samples, usb=False).verdict != "good"


# ------------------------------------------------------------------------------------- app icon (owner, 2026-12-13)
def test_app_icon_is_set_on_windows_only():
    from dualsense_health.ui import windows_icon

    class FakeApp:
        icon = None

        def setWindowIcon(self, icon):  # noqa: N802
            self.icon = icon

    mac = FakeApp()
    assert windows_icon.apply(mac, platform="darwin") is False and mac.icon is None  # the Mac: its bundle's icon


def test_the_icon_file_has_every_taskbar_size():
    from PySide6.QtGui import QGuiApplication, QIcon

    from dualsense_health.ui import windows_icon

    QGuiApplication.instance() or QGuiApplication([])
    sizes = {s.width() for s in QIcon(str(windows_icon.ICON)).availableSizes()}
    assert {16, 20, 24, 32, 40, 48, 64, 256} <= sizes


def test_the_installed_app_uses_the_icon():
    spec = (Path(__file__).parent.parent / "packaging" / "windows" / "DualHealth.spec").read_text(encoding="utf-8")
    assert 'icon=str(PKG / "ui" / "assets" / "brand" / "app_icon.ico")' in spec


# ------------------------------------------------------------------------------------------------ §83
BT_PATH = (b"\\\\?\\HID#{00001124-0000-1000-8000-00805f9b34fb}_VID&0002054c_PID&0ce6#8&90d16e6&5&0000#"
           b"{4d1e55b2-f16f-11cf-88cb-001111000030}")
USB_PATH = b"\\\\?\\HID#VID_054C&PID_0CE6&MI_03#9&2a2b3c4d&0&0000#{4d1e55b2-f16f-11cf-88cb-001111000030}"


def test_unknown_bus_on_a_bluetooth_path_is_bluetooth():
    """Windows answered bus type 0 ("unknown") right after the owner's controller reconnected over Bluetooth
    (2026-12-14 00:52): the tracker took it for USB, never asked for the full report, and mis-read a whole match."""
    from dualsense_health.device import transport_of
    from dualsense_health.protocol.constants import Transport

    assert transport_of({"bus_type": 0, "path": BT_PATH}) is Transport.BLUETOOTH
    assert transport_of({"bus_type": 0, "path": BT_PATH.decode()}) is Transport.BLUETOOTH
    assert transport_of({"bus_type": 0, "path": USB_PATH}) is Transport.USB
    assert transport_of({"bus_type": 1, "path": BT_PATH}) is Transport.USB  # a known bus always wins
    assert transport_of({"bus_type": 2, "path": USB_PATH}) is Transport.BLUETOOTH
    assert transport_of({"path": USB_PATH}) is Transport.USB


def test_tracker_asks_for_the_full_report_when_windows_says_unknown(monkeypatch, tmp_path):
    from dualsense_health.monitor import tracker as tr

    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    asked = []

    class Dev:
        def open_path(self, _p):
            pass

        def set_nonblocking(self, _v):
            pass

        def get_feature_report(self, rid, size):
            asked.append(rid)
            if rid == 0x09:
                return bytes([0x09, 0x7F, 0x36, 0x11, 0x22, 0x33, 0x44]) + bytes(13)
            return bytes(size)

        def close(self):
            pass

    monkeypatch.setattr(tr.hid, "enumerate", lambda vid: [{"product_id": 0x0CE6, "usage": 5, "usage_page": 1,
                                                           "bus_type": 0, "path": BT_PATH}])
    monkeypatch.setattr(tr.hid, "device", Dev)
    t = tr.Tracker()
    try:
        assert t._open()
        assert 0x05 in asked, "the full Bluetooth report was never asked for"
    finally:
        t._close()


def test_platform_check_reads_unknown_bus_from_the_path(monkeypatch):
    import hid

    from dualsense_health.diagnostics import system_detect as sd

    monkeypatch.setattr(hid, "enumerate", lambda vid: [{"product_id": 0x0CE6, "bus_type": 0, "path": BT_PATH,
                                                        "interface_number": 0}])
    assert sd.check_hid()[1] == "bluetooth"
