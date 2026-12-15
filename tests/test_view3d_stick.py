"""The Overview's 3D sticks reach their full lean at full deflection (owner note, 2026-12-14: "not doing the full
motion"). Runs the real web/js/stick.js under node (tests/js/stick_range.mjs). Found: a raw 0 (hard left / up) was read
as "no data" and drawn as the centre, and the lean was capped at the model's 15 degrees (a video's clamp) where a real
DualSense stick leans about 22-25."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "src/dualsense_health/ui/view3d/web"


@pytest.fixture(scope="module")
def report(tmp_path_factory) -> dict:
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    tmp = tmp_path_factory.mktemp("stick")
    (tmp / "js").mkdir()
    shutil.copy(WEB / "js/stick.js", tmp / "js/stick.js")
    shutil.copy(ROOT / "tests/js/stick_range.mjs", tmp / "run.mjs")
    r = subprocess.run([node, str(tmp / "run.mjs")], capture_output=True, text=True, timeout=60, cwd=tmp)
    assert r.returncode == 0, r.stderr[-1500:]
    return json.loads(r.stdout)


def test_full_lean_is_in_the_real_range(report):
    assert 22 <= report["max"] <= 25  # a real DualSense stick leans ~22-25 degrees from centre


def test_every_edge_of_the_gate_reaches_the_full_lean(report):
    lean, full = report["lean"], report["max"]
    for side in ("left", "right", "up", "down", "corner", "corner0"):
        assert lean[side] == pytest.approx(full, abs=1e-6), side  # a raw 0 is NOT the centre
    assert lean["centre"] == 0
    assert lean["half"] == pytest.approx(full * 64 / 127, abs=1e-6)  # linear in between: no hidden easing
    assert 0 < lean["tiny"] < 0.2  # no dead zone in the picture (the app's own deadzone is a test setting)


def test_raw_zero_and_the_ends_are_exact(report):
    u = report["unit"]
    assert u["zero"] == -1 and u["full"] == 1 and u["c"] == 0  # 0 -> -1.008 is clamped, not short, not centre
    assert u["one"] == pytest.approx(-1.0, abs=1e-9)
    assert u["over"] == 1 and u["under"] == -1
    assert u["missing"] == 0 and u["nan"] == 0  # only a missing field means "centre"
    assert u["str"] == 1


def test_the_gate_is_round_and_no_direction_is_weaker(report):
    assert report["gate"] == pytest.approx([2**-0.5, 2**-0.5], abs=1e-5)
    assert all(a == pytest.approx(report["max"], abs=1e-6) for a in report["ring"])


def test_rig_uses_the_shared_mapping():
    js = (WEB / "js/rig.js").read_text(encoding="utf-8")
    assert "stickUnit(" in js and "tiltDegrees(" in js and "STICK_MAX_DEG" in js
    assert "|| 128" not in js  # the old falsy-zero fallback


def test_the_payload_keeps_a_raw_zero():
    from dualsense_health.ui.view3d import state as v3
    from tests.test_view3d_state import make_state

    p = v3.build_payload(make_state(left_x=0, left_y=255, right_x=255, right_y=0))
    assert (p["left_x"], p["left_y"], p["right_x"], p["right_y"]) == (0, 255, 255, 0)
