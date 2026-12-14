"""Traps for the Xbox translator (§86): things that would only show up in a game, on the Mac, or under load.
All run on any system with fakes; the real driver is exercised by tools/xbox_translator_stress.py."""

from __future__ import annotations

import ctypes
import random
import subprocess
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path

import pytest

from dualsense_health.protocol.constants import Hat
from dualsense_health.protocol.input_report import Buttons
from dualsense_health.translator import notice, vigem, xusb
from dualsense_health.translator.engine import RUMBLE_HZ, Translator

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def scratch(monkeypatch, tmp_path):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))


class State:
    def __init__(self, lx=128, ly=128, rx=128, ry=128, l2=0, r2=0, **pressed):
        self.left_x, self.left_y, self.right_x, self.right_y, self.l2, self.r2 = lx, ly, rx, ry, l2, r2
        hat = pressed.pop("hat", Hat.RELEASED)
        self.buttons = replace(Buttons(), hat=hat, **pressed)


# ------------------------------------------------------------------------------------------ the Mac must not break
def test_the_app_still_starts_on_a_mac():
    """translator/ is imported by the main window on every system. ctypes.WinDLL and WINFUNCTYPE exist only on
    Windows: touching them at import time would crash the Mac app at start. Import everything with them gone and
    sys.platform = darwin, in a fresh process."""
    code = (
        "import ctypes, sys\n"
        "for n in ('WinDLL', 'WINFUNCTYPE', 'windll', 'oledll', 'OleDLL'):\n"
        "    if hasattr(ctypes, n): delattr(ctypes, n)\n"
        "sys.platform = 'darwin'\n"
        "import dualsense_health.translator.app, dualsense_health.translator.vigem as v\n"
        "import dualsense_health.translator.notice as n\n"
        "assert n.status()[0] == 'unsupported', n.status()\n"
        "assert v.driver_installed() is False\n"
        "try:\n"
        "    v.library()\n"
        "except v.VigemError as e:\n"
        "    print('refused:', e)\n"
        "import dualsense_health.ui.main_window\n"
        "print('ok')\n"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120, cwd=ROOT)
    assert out.returncode == 0 and "ok" in out.stdout, out.stderr[-2000:]
    assert "Windows" in out.stdout


def test_on_a_mac_the_app_translator_refuses_politely(monkeypatch):
    pytest.importorskip("PySide6")
    from dualsense_health.translator.app import AppTranslator

    hub = _qt_hub()
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(vigem, "_lib", None)
    notice.accept()
    tr = AppTranslator(hub)  # the real factory: VirtualPad.open → library() → refuses off Windows
    ok, why = tr.set_enabled(True)
    assert not ok and "Windows" in why and not tr.engine.running and tr.engine.feed not in hub._listeners
    tr.shutdown()


# ------------------------------------------------------------------------------------------ every input, every combo
MAPPED = [name for name, _ in xusb.BUTTONS]
ORACLE = {"cross": 0x1000, "circle": 0x2000, "square": 0x4000, "triangle": 0x8000, "l1": 0x0100, "r1": 0x0200,
          "l3": 0x0040, "r3": 0x0080, "options": 0x0010, "create": 0x0020, "touchpad": 0x0020, "ps": 0x0400}
DPAD = {Hat.N: 0x1, Hat.NE: 0x9, Hat.E: 0x8, Hat.SE: 0xA, Hat.S: 0x2, Hat.SW: 0x6, Hat.W: 0x4, Hat.NW: 0x5,
        Hat.RELEASED: 0}


def test_every_button_combination_with_every_dpad_direction():
    """4096 button combinations × 9 D-pad states, against a table written from Microsoft's XINPUT_GAMEPAD values
    (not from xusb's own constants), plus Mute held throughout half of them: it must never leak into a bit."""
    names = list(ORACLE)
    for mask in range(1 << len(names)):
        pressed = {n: bool(mask >> i & 1) for i, n in enumerate(names)}
        want = 0
        for n, on in pressed.items():
            want |= ORACLE[n] if on else 0
        for hat, bits in DPAD.items():
            got = xusb.buttons(replace(Buttons(), hat=hat, mute=bool(mask & 1), **pressed))
            assert got == want | bits, (pressed, hat)


def test_a_garbage_dpad_value_presses_nothing():
    for hat in range(9, 16):  # a damaged report can carry 9–15
        assert xusb.buttons(replace(Buttons(), hat=hat)) == 0


def test_every_stick_and_trigger_value_fits_the_xbox_report():
    """All 256 values on every axis: inside int16/uint8, monotonic, centre exactly 0, Y up = positive."""
    for v in range(256):
        r = xusb.from_state(State(lx=v, ly=v, rx=v, ry=v, l2=v, r2=v))
        assert -32768 <= r.lx <= 32767 and -32768 <= r.ly <= 32767 and r.left_trigger == r.right_trigger == v
        assert r.lx == r.rx and r.ly == r.ry
    assert xusb.from_state(State(ly=0)).ly > 0 and xusb.from_state(State(ly=255)).ly < 0
    ys = [xusb.axis(v, flip=True) for v in range(256)]
    assert ys == sorted(ys, reverse=True)
    for bad in (-5, 300, 10_000):  # out-of-range input is clamped, never wraps around
        r = xusb.from_state(State(lx=bad, l2=bad))
        assert -32768 <= r.lx <= 32767 and 0 <= r.left_trigger <= 255


def test_the_report_layout_matches_the_driver():
    """XUSB_REPORT is 12 bytes: u16 buttons, u8 LT, u8 RT, s16 LX LY RX RY (XInput's XINPUT_GAMEPAD)."""
    r = vigem.XUSB_REPORT
    assert ctypes.sizeof(r) == 12
    assert [(n, getattr(r, n).offset) for n, _ in r._fields_] == [
        ("wButtons", 0), ("bLeftTrigger", 2), ("bRightTrigger", 3), ("sThumbLX", 4), ("sThumbLY", 6),
        ("sThumbRX", 8), ("sThumbRY", 10)]
    packed = vigem.XUSB_REPORT(0xF00F, 255, 1, -32768, 32767, -1, 0)
    assert bytes(packed) == bytes.fromhex("0ff0ff01" "0080" "ff7f" "ffff" "0000")


# ------------------------------------------------------------------------------------------ the engine under load
class FakePad:
    def __init__(self, on_rumble=None):
        self.on_rumble = on_rumble
        self.sent = []
        self.is_open = True
        self._lock = threading.Lock()
        self.after_close = 0

    def update(self, r):
        with self._lock:
            if not self.is_open:
                self.after_close += 1
                return False
            if not self.sent or self.sent[-1] != r:
                self.sent.append(r)
            return True

    def player(self):
        return 1

    def close(self):
        with self._lock:
            self.is_open = False


def _engine():
    pads, rumble = [], []

    def factory(on_rumble):
        pads.append(FakePad(on_rumble))
        return pads[-1]

    return Translator(send_rumble=lambda a, b: rumble.append((a, b)), pad_factory=factory), pads, rumble


def test_a_game_hammering_rumble_is_sent_at_most_rumble_hz_and_the_last_value_wins():
    """A game can ask for rumble every frame or faster. Over Bluetooth, that many output reports could jam the
    link: one simulated second of 10 000 requests must give at most RUMBLE_HZ (+1) sends, ending on the last."""
    t, pads, rumble = _engine()
    t.start()
    rng = random.Random(7)
    now = 100.0
    for i in range(10_000):
        pads[0].on_rumble(rng.randrange(256), rng.randrange(256))
        if i % 10 == 0:
            now += 0.001
            t.pump(now)
    pads[0].on_rumble(33, 44)
    t.pump(now + 1)
    assert len(rumble) <= RUMBLE_HZ + 2 and rumble[-1] == (33, 44)
    assert t.rumble_events == 10_001


def test_the_same_rumble_asked_again_is_not_resent():
    t, pads, rumble = _engine()
    t.start()
    for k in range(50):
        pads[0].on_rumble(120, 0)
        t.pump(10.0 + k)
    assert rumble == [(120, 0)]


def test_rumble_never_comes_from_the_drivers_thread():
    t, pads, rumble = _engine()
    t.start()
    th = threading.Thread(target=lambda: [pads[0].on_rumble(9, 9) for _ in range(1000)])
    th.start()
    th.join()
    assert rumble == []  # only pump() (the window's thread) sends
    t.pump(50.0)
    assert rumble == [(9, 9)]


def test_rumble_after_stop_is_ignored():
    t, pads, rumble = _engine()
    t.start()
    pads[0].on_rumble(200, 200)
    t.pump(1.0)
    t.stop()
    pads[0].on_rumble(255, 255)  # a late callback from the driver
    t.pump(9.0)
    assert rumble == [(200, 200), (0, 0)]


def test_feed_rumble_pump_and_stop_racing_never_break():
    """Reader thread at full Bluetooth rate, the driver's thread hammering rumble, the window thread pumping, then
    stop in the middle of it all: no exception, the pad ends closed and neutral, the last rumble sent is off."""
    t, pads, rumble = _engine()
    t.start()
    stop = threading.Event()
    errors = []

    def run(fn):
        try:
            while not stop.is_set():
                fn()
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    rng = random.Random(1)
    states = [State(lx=rng.randrange(256), cross=bool(rng.randrange(2)), r2=rng.randrange(256)) for _ in range(64)]
    feeder = threading.Thread(target=run, args=(lambda: t.feed(rng.choice(states)),))
    rumbler = threading.Thread(target=run, args=(lambda: pads[0].on_rumble(rng.randrange(256), 0),))
    feeder.start()
    rumbler.start()
    end = time.monotonic() + 0.6
    while time.monotonic() < end:
        t.pump()
        time.sleep(0.002)
    t.stop()
    time.sleep(0.05)
    stop.set()
    feeder.join()
    rumbler.join()
    assert not errors
    assert not pads[0].is_open and pads[0].sent[-1] == xusb.XusbReport()
    assert rumble[-1] == (0, 0) and t.reports > 100


def test_a_controller_that_freezes_mid_stick_lets_go_in_time():
    """Bluetooth drops without a disconnect message: reports just stop. Within STALE_S + one pump the game
    must see a neutral pad; when reports return, the game gets the real state again."""
    t, pads, _ = _engine()
    t.start()
    t.feed(State(lx=0, ly=0, cross=True), 10.0)
    for k in range(1, 40):
        t.pump(10.0 + k * 0.015)
    assert pads[0].sent[-1] == xusb.XusbReport()
    t.feed(State(lx=0), 11.0)
    assert pads[0].sent[-1].lx == -32768


def test_start_stop_a_hundred_times_leaves_nothing_plugged_in():
    t, pads, _ = _engine()
    for _ in range(100):
        t.start()
        t.feed(State(cross=True))
        t.stop()
    assert len(pads) == 100 and not any(p.is_open for p in pads)


# ------------------------------------------------------------------------------------------ the driver binding
class FakeLib:
    """ViGEmClient's calls, scripted; counts what was allocated and freed."""

    def __init__(self, connect=vigem.ERROR_NONE, add=vigem.ERROR_NONE, register=vigem.ERROR_NONE):
        self.codes = {"vigem_connect": connect, "vigem_target_add": add,
                      "vigem_target_x360_register_notification": register}
        self.calls = []
        self.updates = []
        self.live = {"client": 0, "target": 0}

    def __getattr__(self, name):
        def call(*args):
            self.calls.append(name)
            if name == "vigem_alloc":
                self.live["client"] += 1
                return 1
            if name == "vigem_target_x360_alloc":
                self.live["target"] += 1
                return 2
            if name == "vigem_free":
                self.live["client"] -= 1
            if name == "vigem_target_free":
                self.live["target"] -= 1
            if name == "vigem_target_x360_update":
                self.updates.append(bytes(args[2]))
            return self.codes.get(name, vigem.ERROR_NONE)

        return call


@pytest.fixture
def fake_lib(monkeypatch):
    def make(**codes):
        lib = FakeLib(**codes)
        monkeypatch.setattr(vigem, "library", lambda: lib)
        monkeypatch.setattr(vigem, "driver_installed", lambda: True)
        monkeypatch.setattr(vigem, "PLUG_RETRY_S", 0)
        if "register" in codes:  # needs a callback type; CFUNCTYPE stands in off Windows
            monkeypatch.setattr(vigem, "rumble_callback_type", lambda: ctypes.CFUNCTYPE(
                None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ubyte, ctypes.c_ubyte, ctypes.c_ubyte,
                ctypes.c_void_p))
        return lib

    return make


@pytest.mark.parametrize("fail", [{"connect": 0xE0000001}, {"add": 0xE0000002}, {"add": vigem.NOT_PLUGGED_IN},
                                  {"register": 0xE000000B}])
def test_every_failure_while_plugging_in_frees_everything(fake_lib, fail):
    lib = fake_lib(**fail)
    with pytest.raises(vigem.VigemError) as e:
        vigem.VirtualPad.open(on_rumble=lambda a, b: None)
    assert lib.live == {"client": 0, "target": 0}, lib.calls
    assert "0x" not in str(e.value) or "register" in fail  # known errors are plain words


def test_without_the_driver_it_says_so_and_never_loads_anything(monkeypatch):
    monkeypatch.setattr(vigem, "driver_installed", lambda: False)
    monkeypatch.setattr(vigem, "library", lambda: FakeLib())
    with pytest.raises(vigem.VigemError, match="isn't installed"):
        vigem.VirtualPad.open()


def test_close_twice_and_update_after_close(fake_lib):
    lib = fake_lib()
    pad = vigem.VirtualPad.open()
    assert pad.update(xusb.XusbReport(buttons=xusb.A))
    pad.close()
    pad.close()
    assert not pad.update(xusb.XusbReport(buttons=xusb.B))
    assert lib.live == {"client": 0, "target": 0} and lib.calls.count("vigem_target_remove") == 1
    assert lib.updates == [bytes(vigem.XUSB_REPORT(xusb.A, 0, 0, 0, 0, 0, 0))]


def test_a_crashing_rumble_handler_never_reaches_the_driver(fake_lib):
    fake_lib(register=vigem.ERROR_NONE)
    pad = vigem.VirtualPad.open(on_rumble=lambda a, b: 1 / 0)
    assert pad._callback is not None  # kept alive for the driver
    pad._callback(None, None, 10, 20, 0, None)  # the driver calling in: must not raise
    pad.close()


# ------------------------------------------------------------------------------------------ games that only speak Xbox
@pytest.mark.parametrize("dll", ["xinput1_1.dll", "xinput1_2.dll", "XInput1_3.dll", "xinput1_4.dll",
                                 "xinput9_1_0.dll"])
@pytest.mark.parametrize("on_steam", [False, True])
def test_every_xbox_only_game_is_pointed_at_the_translator(tmp_path, dll, on_steam):
    """Whatever XInput version a game links (old DirectX-era games use 1_3 or 9_1_0), and whether it runs through
    Steam or not (a game outside Steam can't use Steam Input), the scanner names the Xbox translator."""
    from dualsense_health.diagnostics import game_support as gs
    from tests.pe_builder import build_pe

    root = tmp_path / "Game"
    root.mkdir()
    (root / "game.exe").write_bytes(build_pe({dll: ["XInputGetState"], "kernel32.dll": ["ExitProcess"]}))
    if on_steam:
        (root / "steam_api64.dll").write_bytes(build_pe({"kernel32.dll": ["ExitProcess"]}, dll=True))
    rep = gs.scan(root)
    assert rep.verdict == "xinput"
    if on_steam:  # Steam Input already translates it (owner, 2026-12-14, eFootball): no translator advised
        assert "Steam Input (on by default)" in rep.tip and "Xbox translator" not in rep.tip
    else:  # outside Steam nothing else translates: the scanner names DualHealth's translator
        assert "Xbox translator" in rep.tip


def test_the_computer_check_names_the_translator():
    src = (ROOT / "src/dualsense_health/diagnostics/system_detect.py").read_text(encoding="utf-8")
    assert src.count("DualHealth's Xbox translator") == 2


# ------------------------------------------------------------------------------------------ the owner's rules
def test_a_new_notice_version_asks_again(monkeypatch):
    notice.accept()
    assert notice.accepted()
    monkeypatch.setattr(notice, "NOTICE_VERSION", notice.NOTICE_VERSION + 1)
    assert not notice.accepted()


def test_the_notice_warns_about_anti_cheat_and_drivers():
    text = " ".join(a + " " + b for a, b in notice.POINTS).lower()
    assert "anti-cheat" in text and "never installs" in text and "nothing is sent" in text


def test_the_vendored_library_is_the_one_we_checked():
    import hashlib

    dll = ROOT / "src/dualsense_health/native/ViGEmClient.dll"
    assert hashlib.sha256(dll.read_bytes()).hexdigest() == (
        "2bf0cb1d809039573c922737d298a1653d4dbc61408060ff45a9bcfde82e97d2")
    assert dll.read_bytes()[:2] == b"MZ"
    lic = (ROOT / "src/dualsense_health/native/LICENSE-ViGEmClient.txt").read_text(encoding="utf-8")
    assert "MIT" in lic


def test_the_translator_is_in_the_windows_build():
    spec = next((ROOT / "packaging").rglob("*.spec"), None) or next(ROOT.glob("*.spec"), None)
    assert spec is not None
    text = spec.read_text(encoding="utf-8")
    assert "native" in text  # the native/ folder (opus, ViGEmClient) ships with the app


# ------------------------------------------------------------------------------------------ helpers
def _qt_hub():
    from PySide6.QtCore import QObject, Signal
    from PySide6.QtWidgets import QApplication

    from dualsense_health.protocol.output_report import OutputState

    QApplication.instance() or QApplication([])

    class Hub(QObject):
        connected = Signal(object)
        disconnected = Signal(str)

        def __init__(self):
            super().__init__()
            self._listeners, self.output, self.ds, self.simulate = [], OutputState(), object(), None

        def add_listener(self, fn):
            self._listeners.append(fn)

        def remove_listener(self, fn):
            self._listeners = [f for f in self._listeners if f != fn]  # ==: a bound method is a new object each time

        def send(self, s):
            self.output = s
            return True

    return Hub()




def test_unplugging_never_frees_what_the_drivers_rumble_thread_still_reads(fake_lib, monkeypatch):
    """The Bluetooth stress test crashed (access violation) while unplugging and replugging: ViGEmClient's rumble
    listener thread outlives unregister and reads the target (and calls the callback) after it. With a listener,
    the target is never freed and the callback stays referenced; the client still goes."""
    monkeypatch.setattr(vigem, "UNPLUG_SETTLE_S", 0)
    monkeypatch.setattr(vigem, "_KEEP_ALIVE", [])
    lib = fake_lib(register=vigem.ERROR_NONE)
    for _ in range(3):
        pad = vigem.VirtualPad.open(on_rumble=lambda a, b: None)
        cb = pad._callback
        pad.close()
        assert (cb, 2) in vigem._KEEP_ALIVE
    assert "vigem_target_free" not in lib.calls and lib.live["client"] == 0
    calls = [c for c in lib.calls if c in ("vigem_target_x360_unregister_notification", "vigem_target_remove")]
    assert calls[:2] == ["vigem_target_x360_unregister_notification", "vigem_target_remove"]
