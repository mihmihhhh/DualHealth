"""Item 14 (owner notes 2026-12-14): `theme.apply` crashed the interpreter (segmentation fault; "access violation" on
Windows) when tests/test_explore_flows_help_settings.py ran before tests/test_intro.py in one process.

Cause: Qt repolishes a snapshot list of raw widget pointers and runs Python code on the way (event filters, tooltip
hooks); an automatic garbage collection inside that code frees an old window that only a reference cycle kept
alive, and Qt walks on into the freed widgets. The fix is `theme.repolishing()` (the collector is paused for the walk).
Both tests run in a child process, so a crash fails the test instead of killing pytest."""

from __future__ import annotations

import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

ROOT = Path(__file__).resolve().parent.parent

# A window that only a reference cycle keeps alive (an earlier test's closed window); an event filter that makes the
# cyclic collector run in the middle of the restyle, as any allocation in Python code does when the threshold is low.
CHILD = textwrap.dedent(
    """
    import gc, os
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PySide6.QtCore import QEvent, QObject
    from PySide6.QtWidgets import QApplication, QLabel, QWidget
    from dualsense_health.ui import theme

    app = QApplication([])
    theme.apply(app, "dark")

    class Junk(QWidget):
        def __init__(self):
            super().__init__()
            self.me = self
            for i in range(300):
                QLabel(f"x{i}", self)

    junk = Junk()
    junk.show()
    app.processEvents()
    del junk
    gc.set_threshold(10**9, 10**9, 10**9)

    class Filter(QObject):
        fired = False

        def eventFilter(self, obj, event):
            if event.type() == QEvent.Type.StyleChange and not Filter.fired:
                Filter.fired = True
                gc.set_threshold(1, 1, 1)
                [[] for _ in range(50)]
            return False

    flt = Filter()
    app.installEventFilter(flt)
    theme.apply(app, "light")
    print("survived", Filter.fired, gc.isenabled())
    """
)


def _run(args: list[str], timeout: int) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, *args], cwd=ROOT, capture_output=True, text=True, timeout=timeout)


def test_apply_survives_a_collection_in_the_middle_of_the_restyle():
    r = _run(["-c", CHILD], 120)
    assert r.returncode == 0, f"exit {r.returncode}\n{r.stderr[-800:]}"
    assert "survived True True" in r.stdout  # the filter ran inside the restyle, and the collector is back on after it


def test_the_two_files_of_the_owner_crash_run_in_one_process():
    """The reported order, one quick test from each (the full files take minutes)."""
    r = _run(
        ["-m", "pytest", "-q", "-x", "-p", "no:cacheprovider",
         "tests/test_explore_flows_help_settings.py", "tests/test_intro.py",
         "-k", "usb_bluetooth or nothing_sweeps or brightness_only or lines_sit_where"],
        600,
    )
    assert r.returncode == 0, f"exit {r.returncode}\n{r.stdout[-800:]}"
