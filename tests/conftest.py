import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

os.environ.setdefault("DSH_SILENT", "1")  # tests never play sounds on the computer
# never a real window: a test that creates the QApplication before importing the simulator driver got the real
# desktop platform, where an inactive window ignores focus moves (a test-order failure, 2026-12-13)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# the Overview keeps its 2D orbit: no web engine per test window (tests/test_overview_hero.py fakes the 3D view)
os.environ.setdefault("DSH_NO_3D", "1")
# and never read or write the owner's real data folder (settings, theme, history), even a test that forgets to
os.environ.setdefault("DSH_DATA_DIR", tempfile.mkdtemp(prefix="dsh-tests-"))
# and never the real HidHide: a test must never hide the owner's controller from their games (translator/hidhide.py)
os.environ["DSH_NO_HIDHIDE"] = "1"
# and never the owner's real iCloud Drive or OneDrive: cloud folders are looked for under this empty scratch "home"
# (storage/snapshot.py cloud_home); a test that wants a cloud folder builds one inside it or passes its own
os.environ["DSH_CLOUD_HOME"] = tempfile.mkdtemp(prefix="dsh-cloud-home-")
# tests read English unless they say otherwise: never the language of the machine they run on
os.environ.setdefault("DSH_LANGUAGE", "en")

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def usb_idle_reports() -> list[bytes]:
    data = (FIXTURES / "usb_idle.bin").read_bytes()
    return [data[i : i + 64] for i in range(0, len(data), 64)]


@pytest.fixture
def fixture_bytes():
    return lambda name: (FIXTURES / name).read_bytes()


# Never the real login item. On the Mac a test points HOME at a scratch folder; on Windows the Run key is the real
# registry, so every test session writes to a scratch key instead, removed afterwards (§70).
TEST_RUN_KEY = r"Software\DualSenseHealthTests\Run"


@pytest.fixture(autouse=True, scope="session")
def _no_real_login_item():
    from dualsense_health.monitor import autostart

    real = autostart.WIN_RUN_KEY
    autostart.WIN_RUN_KEY = TEST_RUN_KEY
    yield
    autostart.WIN_RUN_KEY = real
    if sys.platform == "win32":
        import winreg

        for key in (TEST_RUN_KEY, r"Software\DualSenseHealthTests"):
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
            except OSError:
                pass


# Never a real background tracker. Since the tracker runs the translator (§99), switching the translator on in a test
# made the app launch a real `python -m dualsense_health.monitor` that nobody stopped: a full Windows run left 40 of
# them behind, each opening the real controller (§103). The app's own launch now raises here, which the app already
# treats as "no tracker could be started" (the window keeps the translator itself). Tests that need a tracker use a
# fake link, or patch `control.subprocess.Popen` themselves (they still can: this stands in for the module).
class _NoRealTracker:
    def __getattr__(self, name):
        return getattr(subprocess, name)

    @staticmethod
    def Popen(*_a, **_k):  # noqa: N802 - stands in for subprocess.Popen
        raise RuntimeError("tests never start a real background tracker (tests/conftest.py)")


@pytest.fixture(autouse=True)
def _no_real_tracker(monkeypatch):
    from dualsense_health.monitor import control

    monkeypatch.setattr(control, "subprocess", _NoRealTracker())


# A Checkup / internal check a test started and never stopped keeps running on the shared QApplication's timers and
# worker threads, and finishes during a LATER test, writing its findings into that test's data folder (the flaky
# test_issues_pages::test_a_retest_is_not_a_finding: "checkup:internals" found, 2026-12-14). So every runner made during
# a test is stopped when the test ends.
_RUNNERS: list = []
_RUNNER_PATCHED = False


def _track_runners() -> None:
    global _RUNNER_PATCHED
    if _RUNNER_PATCHED:
        return
    import weakref

    from dualsense_health.ui.checkup import CheckupRunner
    from dualsense_health.ui.internal_check import InternalCheckRunner

    for cls in (CheckupRunner, InternalCheckRunner):
        original = cls.__init__

        def tracked(self, *a, _original=original, **k):
            _original(self, *a, **k)
            _RUNNERS.append(weakref.ref(self))

        cls.__init__ = tracked
    _RUNNER_PATCHED = True


def _reset_activity() -> None:
    """The app's activity (front / behind / away) is a process-wide singleton: a test that forces another state and
    does not put it back made the next tests start "away" (test_mac_optimising's presence-poll test, order-dependent).
    """
    from dualsense_health.ui import activity as act

    act.activity().force(act.FRONT)


@pytest.fixture(autouse=True)
def _no_checkup_outlives_its_test():
    try:
        _track_runners()
        _reset_activity()
    except ImportError:  # no PySide6 here: no runners either
        yield
        return
    yield
    try:
        _reset_activity()
    except Exception:  # noqa: BLE001
        pass
    for ref in _RUNNERS:
        runner = ref()
        if runner is not None:
            try:
                runner.stop()
            except Exception:  # noqa: BLE001 - already deleted with its window, or nothing running
                pass
    _RUNNERS.clear()


@pytest.fixture(autouse=True)
def _system_does_not_ask_for_reduced_motion(request, monkeypatch):
    """The system's Reduce motion always wins in the app, so a machine that asks for it (GitHub's Windows runners have
    "Show animations" off) would lock the Settings switch in every test. Tests pretend the system doesn't ask, unless
    marked real_os_motion; tests about the rule set it themselves."""
    if "real_os_motion" in request.keywords:
        return
    try:
        from dualsense_health.ui import theme
    except ImportError:  # no PySide6 here
        return
    monkeypatch.setattr(theme, "os_reduce_motion", lambda: False)


@pytest.fixture(autouse=True)
def _english_by_default():
    """Every test starts in English (a test that switches language must not leak it into the next one)."""
    from dualsense_health import i18n

    i18n.set_language(os.environ.get("DSH_LANGUAGE", "en"))
    yield
    i18n.set_language(os.environ.get("DSH_LANGUAGE", "en"))
