"""Traps found in the Windows phase (§70 onwards). They run on every system; the bugs showed only on Windows."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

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
