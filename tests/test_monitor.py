"""Background tracker: settings, the app lease, and the lean report parser (no controller needed)."""

from __future__ import annotations

import os
import subprocess
import sys

import pytest

from dualsense_health.protocol.encode import RawInput, encode_usb


@pytest.fixture(autouse=True)
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_DATA_DIR", str(tmp_path))
    return tmp_path


def test_settings_default_off_and_roundtrip(data):
    from dualsense_health.monitor import settings

    assert settings.load()["background_tracking"] is False  # off until the user turns it on
    settings.save("background_tracking", True)
    assert settings.load()["background_tracking"] is True
    assert settings.load()["reduced_motion"] is False  # other keys keep defaults
    assert not list(data.glob("*.tmp"))


def test_settings_corrupt_file_falls_back(data):
    from dualsense_health.monitor import settings

    (data / "settings.json").write_text("{not json")
    assert settings.load() == settings.DEFAULTS


def test_lease_live_dead_and_release(data):
    from dualsense_health.monitor import lease

    assert not lease.app_is_open()
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        (data / "app.lock").write_text(str(child.pid))
        assert lease.app_is_open()  # another live process holds it
    finally:
        child.kill()
        child.wait()
    assert not lease.app_is_open()  # stale lock from a crashed app doesn't block tracking
    lease.app_claims()
    assert not lease.app_is_open()  # our own claim never blocks ourselves
    lease.app_releases()
    assert not (data / "app.lock").exists()


def _feed(tracker, values: list[RawInput], start_seq: int = 0, skip: set[int] = frozenset(), t0: float = 1000.0):
    """Feed reports 4 ms apart in device time and wall time, like a USB controller at 250 Hz."""
    for i, v in enumerate(values):
        if i in skip:
            continue
        rep = encode_usb(v, (start_seq + i) % 256, int(i * 0.004 * 3e6))
        tracker._feed(rep, 1, now=t0 + i * 0.004)


def _tracker(data):
    from dualsense_health.monitor.tracker import Tracker
    from dualsense_health.storage.history import HistoryStore

    t = Tracker(HistoryStore(data / "history.sqlite"))
    t.cid, t.product_id = "AA:BB:CC:DD:EE:FF", 0x0CE6
    return t


def test_tracker_records_presses_drops_and_rest_into_history(data):
    t = _tracker(data)
    idle = RawInput(left=(128, 131), right=(127, 129), battery_level=7, charging=2)
    press = RawInput(left=(128, 131), right=(127, 129), buttons={"cross", "r1"}, battery_level=7, charging=2)
    seq = [idle] * 400 + [press] * 10 + [idle] * 40 + [press] * 5 + [idle] * 400
    _feed(t, seq, start_seq=250, skip={470, 471})  # wraps past 255 and drops two reports
    t._close()
    mins = t.store.minutes(t.cid)
    assert len(mins) == 1
    d = mins[0][1]
    assert d["reports"] == len(seq) - 2 and d["dropped"] == 2
    assert d["presses"] == {"cross": 2, "r1": 2}
    assert (d["rest"][0]["x"], d["rest"][0]["y"]) == (128, 131) and (d["rest"][1]["x"], d["rest"][1]["y"]) == (127, 129)
    assert d["battery"] == 7 and d["charging"] == 2 and d["transport"] == "usb"
    assert t.store.controllers()[0]["id"] == t.cid


def test_tracker_dpad_is_not_a_press_storm(data):
    t = _tracker(data)
    _feed(t, [RawInput(buttons={"dpad_up"})] * 5 + [RawInput()] * 5)
    assert sum(t.recorder.m.presses.values()) <= 1


def test_tracker_close_without_reports_writes_nothing(data):
    t = _tracker(data)
    t._close()
    assert t.store.minutes(t.cid) == [] and t.store.controllers() == []


def test_tracker_handover_keeps_the_battery_run_open(data):
    """App opens → the tracker steps aside with handover=True, so the app can continue the same battery run."""
    t = _tracker(data)
    _feed(t, [RawInput(battery_level=6, charging=0)] * 300)
    t._close(handover=True)
    assert t.recorder is None
    assert t.store.open_run(t.cid) is not None


def test_tracker_exits_when_switched_off(data):
    """With the setting off the process must quit at once, never touching the controller."""
    env = {**os.environ, "DSH_DATA_DIR": str(data)}
    r = subprocess.run([sys.executable, "-m", "dualsense_health.monitor"], env=env, timeout=10)
    assert r.returncode == 0


def test_autostart_enable_disable_roundtrip(data, tmp_path, monkeypatch):
    """The Settings switch also registers/removes a login start (macOS plist / Linux .desktop here)."""
    import plistlib
    import sys

    from dualsense_health.monitor import autostart

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.delenv("DSH_SIMULATED", raising=False)
    assert not autostart.is_enabled()
    assert autostart.enable() and autostart.is_enabled()
    if sys.platform == "darwin":
        pl = plistlib.loads(autostart._plist_path().read_bytes())
        assert pl["ProgramArguments"][1:] == ["-m", "dualsense_health.monitor"] and pl["RunAtLoad"] is True
        assert pl["EnvironmentVariables"] == {"DSH_DATA_DIR": str(data)}  # same settings + history at login
        assert str(autostart._plist_path()).startswith(str(home))
    if sys.platform == "win32":  # a scratch key (conftest), never the real Run key
        import winreg

        assert autostart.WIN_RUN_KEY != r"Software\Microsoft\Windows\CurrentVersion\Run"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, autostart.WIN_RUN_KEY) as k:
            cmd, _ = winreg.QueryValueEx(k, autostart.WIN_VALUE)
        assert "pythonw.exe" in cmd.lower()  # no console window at login
        assert cmd.split('" ', 1)[-1].startswith("-m dualsense_health.monitor") or " -m dualsense_health.monitor" in cmd
        assert f'--data-dir "{data}"' in cmd  # same settings + history at login
    autostart.disable()
    assert not autostart.is_enabled()
    autostart.disable()  # idempotent


def test_autostart_never_registers_the_simulator(data, tmp_path, monkeypatch):
    from dualsense_health.monitor import autostart

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / ".config"))
    monkeypatch.setenv("DSH_SIMULATED", "1")
    assert autostart.enable() is False and not autostart.is_enabled()


def test_second_tracker_exits_while_one_runs(data):
    """A login start and an app start must never both hold the controller."""
    from dualsense_health.monitor import control, settings

    settings.save("background_tracking", True)
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        # pretend `child` is a running tracker
        control.pidfile().write_text(str(child.pid))
        import psutil

        orig = psutil.Process.cmdline
        psutil.Process.cmdline = lambda self: ["python", "-m", "dualsense_health.monitor"]
        try:
            from dualsense_health.monitor.tracker import claim_single_instance

            assert claim_single_instance() is False
        finally:
            psutil.Process.cmdline = orig
    finally:
        child.kill()
        child.wait()
    from dualsense_health.monitor.tracker import claim_single_instance

    assert claim_single_instance() is True  # stale pid: this one takes over
    assert control.pidfile().read_text() == str(os.getpid())


# ------------------------------------------------------------------------------------------ graceful stop (§70)
POLITE = """import pathlib, sys, time
from dualsense_health.monitor import settings
while settings.load()["background_tracking"]:
    time.sleep(0.2)
time.sleep(0.3)  # saving the last minute
pathlib.Path(sys.argv[1]).write_text("saved")
"""


def _fake_tracker(monkeypatch, data, script: str, *args: str):
    from dualsense_health.monitor import autostart, control, settings

    settings.save("background_tracking", True)
    monkeypatch.setattr(autostart, "disable", lambda: None)  # never touch the real login item
    child = subprocess.Popen([sys.executable, "-c", script, *args], env={**os.environ, "DSH_DATA_DIR": str(data)})
    monkeypatch.setattr(control, "running_pid", lambda: child.pid)
    return control, child


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only: elsewhere terminate() is SIGTERM, already graceful")
def test_stop_lets_a_working_tracker_save_and_exit(data, monkeypatch):
    """Windows' terminate() kills on the spot: a tracker holding the controller must be let to save its minute."""
    marker = data / "saved.txt"
    control, child = _fake_tracker(monkeypatch, data, POLITE, str(marker))
    try:
        control.stop()
        assert child.wait(timeout=5) == 0  # exited by itself, not terminated
        assert marker.read_text() == "saved"
    finally:
        child.kill()


def test_stop_from_the_open_app_does_not_wait(data, monkeypatch):
    """The app holds the controller, so the tracker is idle: end it at once, the window must not freeze."""
    import time

    from dualsense_health.monitor import lease

    control, child = _fake_tracker(monkeypatch, data, "import time; time.sleep(60)")
    lease.app_claims()
    try:
        t0 = time.monotonic()
        control.stop()
        assert time.monotonic() - t0 < 2.0
        assert child.poll() is not None
    finally:
        lease.app_releases()
        child.kill()


def test_mac_stop_is_unchanged_terminate_at_once(data, monkeypatch):
    """Gated to Windows (§71): on the Mac stop() terminates at once, as before, even with no app open."""
    import time

    control, child = _fake_tracker(monkeypatch, data, "import time; time.sleep(60)")
    monkeypatch.setattr(control.sys, "platform", "darwin")
    try:
        t0 = time.monotonic()
        control.stop()
        assert time.monotonic() - t0 < 2.0 and child.poll() is not None
    finally:
        child.kill()


def test_stop_ends_a_tracker_that_never_exits(data, monkeypatch):
    control, child = _fake_tracker(monkeypatch, data, "import time; time.sleep(60)")
    monkeypatch.setattr(control.sys, "platform", "win32")
    try:
        control.stop(grace_s=0.5)
        assert child.poll() is not None
    finally:
        child.kill()


def test_lease_counts_its_own_lock_only_when_asked(data):
    from dualsense_health.monitor import lease

    lease.app_claims()
    try:
        assert lease.app_is_open() is False  # the tracker's view: its own pid is never "the app"
        assert lease.app_is_open(include_self=True) is True
    finally:
        lease.app_releases()


# ------------------------------------------------------------------------------------------ power throttling (§71)
class _FakeKernel32:
    def __init__(self, ok=1):
        self.ok, self.calls = ok, []

    def GetCurrentProcess(self):  # noqa: N802 - the Win32 name
        return -1

    def SetProcessInformation(self, handle, cls, state, size):  # noqa: N802
        s = state._obj
        self.calls.append((handle, cls, s.Version, s.ControlMask, s.StateMask, size))
        return self.ok


def test_tracker_opts_out_of_execution_speed_throttling(monkeypatch):
    from dualsense_health.monitor import power

    monkeypatch.delenv("DSH_ALLOW_THROTTLING", raising=False)
    k = _FakeKernel32()
    assert power.opt_out_of_throttling(k, platform="win32") is True
    assert k.calls == [(-1, power.PROCESS_POWER_THROTTLING, 1, power.PROCESS_POWER_THROTTLING_EXECUTION_SPEED, 0, 12)]


def test_throttling_opt_out_is_guarded(monkeypatch):
    from dualsense_health.monitor import power

    monkeypatch.delenv("DSH_ALLOW_THROTTLING", raising=False)
    k = _FakeKernel32()
    assert power.opt_out_of_throttling(k, platform="darwin") is False and not k.calls  # Windows only
    assert power.opt_out_of_throttling(_FakeKernel32(ok=0), platform="win32") is False  # old Windows says no
    monkeypatch.setenv("DSH_ALLOW_THROTTLING", "1")  # the 7D comparison run
    assert power.opt_out_of_throttling(k, platform="win32") is False and not k.calls


@pytest.mark.skipif(sys.platform != "win32", reason="the real Windows call")
def test_throttling_opt_out_real_call(monkeypatch):
    from dualsense_health.monitor import power

    monkeypatch.delenv("DSH_ALLOW_THROTTLING", raising=False)
    assert power.opt_out_of_throttling() is True  # Windows 10 1709+ / 11 accept it


def test_tracker_main_opts_out_before_running(data, monkeypatch):
    from dualsense_health.monitor import power, settings, tracker

    settings.save("background_tracking", True)
    order = []
    monkeypatch.setattr(tracker, "claim_single_instance", lambda: True)
    monkeypatch.setattr(power, "opt_out_of_throttling", lambda: order.append("opt-out"))
    monkeypatch.setattr(tracker.Tracker, "__init__", lambda self: None)
    monkeypatch.setattr(tracker.Tracker, "run", lambda self: order.append("run"))
    tracker.main([])
    assert order == ["opt-out", "run"]


# ------------------------------------------------------------------------------------------ watchdog (§71)
class _FakeDev:
    """A HID handle: `reports` are returned one per read, then silence (an empty read after the timeout)."""

    def __init__(self, reports=()):
        self.reports, self.closed = list(reports), False

    def read(self, size, timeout_ms):
        if self.reports:
            return list(self.reports.pop(0))
        import time

        time.sleep(min(timeout_ms, 20) / 1000)
        return []

    def close(self):
        self.closed = True


def _open_with(t, dev):
    import time

    t.dev, t._last_report = dev, time.monotonic()


def test_watchdog_reopens_a_silent_controller(data, monkeypatch):
    """Open but nothing arrives (the half-working link, a quiet handle after resume): close, so the loop reopens."""
    import time

    from dualsense_health.monitor import tracker as tr

    monkeypatch.setattr(tr, "NO_DATA_S", 0.15)
    t = _tracker(data)
    dev = _FakeDev()
    _open_with(t, dev)
    t._drain(time.monotonic() + 1.0)
    assert dev.closed and t.dev is None and t.watchdog_reopens == 1
    assert t.store.minutes(t.cid) == [] and t.store.controllers() == []  # a silent link writes nothing


def test_watchdog_never_trips_while_reports_flow(data, monkeypatch):
    import time

    from dualsense_health.monitor import tracker as tr

    monkeypatch.setattr(tr, "NO_DATA_S", 0.15)
    t = _tracker(data)
    reports = [encode_usb(RawInput(), i % 256, int(i * 0.004 * 3e6)) for i in range(200)]

    class Steady(_FakeDev):
        def read(self, size, timeout_ms):
            time.sleep(0.004)
            return list(self.reports.pop(0)) if self.reports else []

    dev = Steady(reports)
    _open_with(t, dev)
    t._drain(time.monotonic() + 0.6)
    # > 10, not > 50: a 4 ms sleep takes ~25 ms on GitHub's virtual Macs; the point is that reports flowed
    assert not dev.closed and t.watchdog_reopens == 0 and t.recorder.m.reports > 10
    t._close()


def test_watchdog_counts_short_reports_as_silence(data, monkeypatch):
    """A Bluetooth link stuck on the short 0x01 report carries no sticks or battery: reopen (re-reads 0x05)."""
    import time

    from dualsense_health.monitor import tracker as tr

    monkeypatch.setattr(tr, "NO_DATA_S", 0.15)
    t = _tracker(data)

    class Short(_FakeDev):
        def read(self, size, timeout_ms):
            time.sleep(0.015)
            return [0x01] + [0x80] * 9  # the short Bluetooth report

    dev = Short()
    _open_with(t, dev)
    t._drain(time.monotonic() + 1.0)
    assert dev.closed and t.watchdog_reopens == 1


def test_run_loop_reopens_after_the_watchdog(data, monkeypatch):
    from dualsense_health.monitor import lease, settings
    from dualsense_health.monitor import tracker as tr

    monkeypatch.setattr(tr, "NO_DATA_S", 0.1)
    monkeypatch.setattr(tr, "CHECK_S", 0.05)
    monkeypatch.setattr(lease, "app_is_open", lambda **_k: False)
    settings.save("background_tracking", True)
    t = _tracker(data)
    opens = []

    def fake_open():
        opens.append(1)
        if len(opens) >= 3:
            settings.save("background_tracking", False)  # enough: let the loop end
        _open_with(t, _FakeDev())
        return True

    monkeypatch.setattr(t, "_open", fake_open)
    t.run()
    assert len(opens) >= 3 and t.watchdog_reopens >= 2


# ------------------------------------------------------------------------------------------ log off / shut down (§71)
def test_only_a_real_session_end_counts():
    from dualsense_health.monitor import session_end as se

    assert se.is_session_ending(se.WM_ENDSESSION, 1)
    assert not se.is_session_ending(se.WM_ENDSESSION, 0)  # cancelled by another app
    assert not se.is_session_ending(se.WM_QUERYENDSESSION, 1)  # only asking
    assert se.watch(lambda: None, platform="darwin") is None  # the Mac gets SIGTERM instead


@pytest.mark.skipif(sys.platform != "win32", reason="a real hidden Windows window")
def test_hidden_window_saves_before_windows_ends_the_process():
    import ctypes
    from ctypes import wintypes

    from dualsense_health.monitor import session_end as se

    calls = []
    w = se.watch(lambda: calls.append("saved"))
    assert w is not None and w.hwnd
    send = ctypes.windll.user32.SendMessageW
    send.restype = ctypes.c_ssize_t
    send.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    try:
        assert send(w.hwnd, se.WM_QUERYENDSESSION, 0, 0) == 1 and calls == []  # "may I?": yes, nothing saved yet
        send(w.hwnd, se.WM_ENDSESSION, 0, 0)
        assert calls == []  # the log off was cancelled
        send(w.hwnd, se.WM_ENDSESSION, 1, 0)
        assert calls == ["saved"]  # done before SendMessage returned, i.e. before Windows would end us
        send(w.hwnd, se.WM_ENDSESSION, 1, 0)
        assert calls == ["saved"]  # once
    finally:
        w.stop()
    assert not w._thread.is_alive()


def test_tracker_saves_its_minute_and_keeps_the_battery_run_at_session_end(data, monkeypatch):
    import threading
    import time

    from dualsense_health.monitor import lease, settings

    monkeypatch.setattr(lease, "app_is_open", lambda **_k: False)
    settings.save("background_tracking", True)
    t = _tracker(data)
    n = [0]

    class Streaming(_FakeDev):
        def read(self, size, timeout_ms):
            time.sleep(0.004)
            n[0] += 1
            return list(encode_usb(RawInput(battery_level=6, charging=0), n[0] % 256, int(n[0] * 0.004 * 3e6)))

    monkeypatch.setattr(t, "_open", lambda: _open_with(t, Streaming()) or True)
    saved = []
    windows = threading.Timer(0.6, lambda: saved.append(t.end_session()))  # Windows' message, on another thread
    windows.start()
    t0 = time.monotonic()
    t.run()  # the main loop, in the main thread as in the real tracker
    took = time.monotonic() - t0
    windows.join(10)  # its answer, however busy the machine (was a fixed 50 ms sleep, §80)
    assert saved == [True] and took < 3.0
    mins = t.store.minutes(t.cid)
    assert len(mins) == 1 and mins[0][1]["reports"] > 10  # the minute was written (> 10: slow sleeps on CI Macs)
    assert t.store.open_run(t.cid) is not None  # handover: the next holder continues the same battery run


def test_tracker_end_session_is_quick_when_idle(data, monkeypatch):
    """No controller (sleeping 3 s between looks): the stop must cut the sleep short, Windows won't wait long."""
    import threading
    import time

    from dualsense_health.monitor import lease, settings

    monkeypatch.setattr(lease, "app_is_open", lambda **_k: False)
    settings.save("background_tracking", True)
    t = _tracker(data)
    monkeypatch.setattr(t, "_open", lambda: False)
    took = []
    windows = threading.Timer(0.3, lambda: (s := time.monotonic(), t.end_session(), took.append(time.monotonic() - s)))
    windows.start()
    t.run()
    windows.join(10)
    assert took and took[0] < 0.5


# ------------------------------------------------------------------------------------------ launcher pid (§80)
def test_tracker_started_through_a_launcher_still_runs(data, monkeypatch):
    """Windows venv: control.start() records the launcher's pid; the real tracker is its child and must not see
    "another tracker already running" (it quit at once when started from the app)."""
    import os

    from dualsense_health.monitor import control, tracker

    monkeypatch.setattr(control, "running_pid", lambda: os.getppid())
    assert tracker.claim_single_instance() is True
    assert control.pidfile().read_text().strip() == str(os.getpid())  # the real tracker's pid from now on


def test_a_different_tracker_still_blocks(data, monkeypatch):
    import os

    from dualsense_health.monitor import control, tracker

    other = next(p for p in (os.getpid() + 4, os.getpid() + 8, 999_999) if p not in (os.getpid(), os.getppid()))
    monkeypatch.setattr(control, "running_pid", lambda: other)
    assert tracker.claim_single_instance() is False



def test_session_watcher_stop_never_raises():
    """It runs in the tracker's cleanup: a handle with its high bit set (ctypes ArgumentError with untyped calls), a
    thread that never started, or no user32 at all (macOS) must not raise out of it (§80)."""
    from dualsense_health.monitor import session_end as se

    w = se.Watcher(lambda: None)
    w.hwnd = 0xFFFFFFFF80001234  # sign-extended HWND
    w.stop()  # thread never started, a handle that isn't a window
    w.hwnd = 0
    w.stop()


@pytest.mark.skipif(sys.platform != "win32", reason="a real hidden Windows window")
def test_session_watcher_stop_closes_a_real_window_and_its_thread():
    from dualsense_health.monitor import session_end as se

    w = se.watch(lambda: None)
    assert w is not None and w._thread.is_alive()
    w.stop()
    assert not w._thread.is_alive() and w.hwnd == 0


# ------------------------------------------------------------------------------------------ tracker.log (§81)
def test_tracker_log_says_why_it_did_not_start(data, monkeypatch):
    """A tracker started by the Settings switch quietly ended on the owner's PC and left no trace: now it writes a
    line for every start, skip and stop beside its pidfile."""
    import os

    from dualsense_health.monitor import control, settings, tracker

    settings.save("background_tracking", False)
    tracker.main([])
    settings.save("background_tracking", True)
    monkeypatch.setattr(control, "running_pid", lambda: os.getpid() + 999999)
    tracker.main([])
    log = control.pidfile().with_name("tracker.log").read_text(encoding="utf-8")
    assert "not started: background tracking is off" in log
    assert "not started: another tracker is running" in log


def test_tracker_log_records_a_crash_and_a_normal_stop(data, monkeypatch):
    import pytest

    from dualsense_health.monitor import control, lease, settings, tracker

    monkeypatch.setattr(lease, "app_is_open", lambda **_k: False)
    monkeypatch.setattr(control, "running_pid", lambda: None)
    settings.save("background_tracking", True)

    def boom(self):
        raise RuntimeError("hid gone")

    monkeypatch.setattr(tracker.Tracker, "run", boom)
    with pytest.raises(RuntimeError):
        tracker.main([])
    monkeypatch.setattr(tracker.Tracker, "run", lambda self: None)
    tracker.main([])
    log = control.pidfile().with_name("tracker.log").read_text(encoding="utf-8").splitlines()
    assert any("started" in x for x in log)
    assert any("stopped by an error: RuntimeError: hid gone" in x for x in log)
    assert log[-1].endswith("stopped normally")


def test_tracker_log_keeps_only_the_last_lines(data):
    from dualsense_health.monitor import control, tracker

    for i in range(tracker.LOG_KEEP + 30):
        tracker.note(f"line {i}")
    lines = control.pidfile().with_name("tracker.log").read_text(encoding="utf-8").splitlines()
    assert len(lines) == tracker.LOG_KEEP and lines[-1].endswith(f"line {tracker.LOG_KEEP + 29}")
