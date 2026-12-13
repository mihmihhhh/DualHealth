"""Traps found in the Windows phase (§70 onwards). They run on every system; the bugs showed only on Windows."""

from __future__ import annotations

import os
import subprocess
import sys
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


def test_platform_check_runs_with_piped_output():
    out = subprocess.run([sys.executable, str(ROOT / "tools" / "platform_check.py")], capture_output=True,
                         env=_plain_env(), cwd=ROOT, timeout=120)
    text = out.stdout.decode("utf-8", errors="replace") + out.stderr.decode("utf-8", errors="replace")
    assert "UnicodeEncodeError" not in text
    assert "check crashed" not in text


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
